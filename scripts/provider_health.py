#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
FanFilm provider-health harness.

Runs every provider against a few well-known titles and reports, per provider:
status, #sources, elapsed time, and (optionally) how many sampled sources
actually resolve. This is the data that drives which providers to fix / sync
from upstream (see the reliability plan, Etap B → C).

Usage:
    python scripts/provider_health.py                    # all titles, orchestrated
    python scripts/provider_health.py --titles movie     # just the movie
    python scripts/provider_health.py --only filman      # one provider, verbose, synchronous
    python scripts/provider_health.py --resolve 1         # also try resolving 1 source/provider
    python scripts/provider_health.py --all-providers     # ignore provider.* enable settings
    python scripts/provider_health.py --json report.json  # machine-readable dump

It is a report, not a gate: exit code is always 0. Resolve sampling makes real
requests to hosters — keep --resolve small (1-2).
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

# --- bootstrap (mirror tests/conftest.py) --------------------------------------
REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
# tui.environment rewrites sys.argv to Kodi's (plugin://…, handle, query), so grab
# our real CLI args before importing it.
_CLI_ARGV = sys.argv[1:]
_orig_stdout, _orig_stderr = sys.stdout, sys.stderr
import tui.environment  # noqa: E402,F401  — MUST be first (sys.path + Kodi mocks)
# environment redirects std streams to the log file; restore them so the table
# actually reaches the terminal.
sys.stdout, sys.stderr = _orig_stdout, _orig_stderr

from lib.defs import MediaRef, VideoIds  # noqa: E402
from lib.ff.info import ffinfo  # noqa: E402
from lib.ff.sources import sources  # noqa: E402
from lib.ff.settings import settings  # noqa: E402


# --- canonical titles ----------------------------------------------------------
# (name, kind, builder-args). Popular, widely-indexed titles that "should" work.
TITLES = {
    "movie": {"label": "The Dark Knight (2008)", "tmdb": 155},
    "episode": {"label": "Breaking Bad S01E01", "tmdb": 1396, "season": 1, "episode": 1},
    "anime": {"label": "Frieren S01E01", "anilist": 154587, "season": 1, "episode": 1},
}


def _build_movie_item(tmdb: int):
    return ffinfo.get_item(MediaRef("movie", VideoIds.ffid_from_tmdb_id(int(tmdb))))


def _build_episode_item(tmdb: int, season: int, episode: int):
    ref = MediaRef("show", VideoIds.ffid_from_tmdb_id(int(tmdb)), season=season, episode=episode)
    return ffinfo.get_item(ref)


def _build_anime_item(anilist: int, season: int, episode: int):
    from lib.api.anilist import resolve_anilist_to_tmdb

    resolved = resolve_anilist_to_tmdb(anilist, episode)
    if not resolved:
        return None
    tmdb_id, tmdb_season, tmdb_episode, _title = resolved
    ref = MediaRef("show", VideoIds.ffid_from_tmdb_id(int(tmdb_id)),
                   season=tmdb_season, episode=tmdb_episode)
    item = ffinfo.get_item(ref)
    if item is None:
        return None
    # native anime path needs the anime keyword + AniList/MAL identity
    item.keywords = ["anime", "210024"]
    if getattr(item, "show_item", None):
        item.show_item.keywords = ["anime", "210024"]
    for attr, value in (("anilist_id", anilist), ("is_anilist", True)):
        setattr(item, attr, value)
        if getattr(item, "show_item", None) is not None and item.show_item is not item:
            setattr(item.show_item, attr, value)
    return item


def _build_query(ffitem):
    """Build the get_sources() query dict from an FFItem (mirrors scraping.py)."""
    vtag = ffitem.getVideoInfoTag()
    itype = "show" if (ffitem.ref.is_episode or ffitem.ref.is_show) else "movie"

    show_item = getattr(ffitem, "show_item", None)
    tvshow_title = vtag.getEnglishTvShowTitle()
    if not tvshow_title and show_item:
        tvshow_title = show_item.title
    if not tvshow_title:
        tvshow_title = ffitem.title

    imdb = vtag.getUniqueID("imdb")
    tmdb = vtag.getUniqueID("tmdb")
    if itype == "show" and show_item:
        show_vtag = show_item.getVideoInfoTag()
        imdb = imdb or show_vtag.getUniqueID("imdb")
        tmdb = tmdb or show_vtag.getUniqueID("tmdb")
    if itype == "show":
        if not tmdb and getattr(ffitem.ref, "tmdb", None):
            tmdb = str(ffitem.ref.tmdb)
        if not imdb and getattr(ffitem.ref, "imdb", None):
            imdb = str(ffitem.ref.imdb)

    return {
        "title": vtag.getEnglishTitle() or vtag.getOriginalTitle() or ffitem.title,
        "localtitle": ffitem.title,
        "originalname": vtag.getOriginalTitle(),
        "year": vtag.getYear() or (show_item.year if show_item else None),
        "imdb": imdb,
        "tmdb": tmdb,
        "season": ffitem.season,
        "episode": ffitem.episode,
        "tvshowtitle": tvshow_title if itype == "show" else "",
        "premiered": str(ffitem.date or ""),
        "ffitem": ffitem,
    }


def _make_item(kind: str):
    spec = TITLES[kind]
    if kind == "movie":
        return spec["label"], _build_movie_item(spec["tmdb"])
    if kind == "episode":
        return spec["label"], _build_episode_item(spec["tmdb"], spec["season"], spec["episode"])
    if kind == "anime":
        return spec["label"], _build_anime_item(spec["anilist"], spec["season"], spec["episode"])
    raise ValueError(kind)


def run_title(kind: str, *, timeout: int, resolve_n: int, force_all: bool, only: str | None):
    """Run one title through the orchestrator and return (label, reports, resolve_stats)."""
    label, ffitem = _make_item(kind)
    if ffitem is None:
        return label, None, {}

    _saved = (sources.SKIP_SOURCE_CACHE, sources.FORCE_ALL_PROVIDERS, sources.DEBUG_SINGLE_PROVIDER)
    sources.SKIP_SOURCE_CACHE = True
    sources.FORCE_ALL_PROVIDERS = force_all
    sources.DEBUG_SINGLE_PROVIDER = only or None

    try:
        sf = sources()
        sf.getConstants(ffitem=ffitem)
        query = _build_query(ffitem)
        try:
            sf.get_sources(**query, progress_dialog=None, timeout=timeout)
        except Exception as exc:  # harness must never crash on one title
            sys.stderr.write(f"[{kind}] get_sources raised: {exc!r}\n")
        reports = dict(sf.provider_reports)
        # Keep the same provider selection while resolving. Restoring force-all
        # before getConstants would drop disabled/fork providers and report
        # their perfectly valid links as resolution failures.
        resolve_stats: dict[str, tuple[int, int]] = {}
        if resolve_n > 0 and sf.sources:
            by_provider: dict[str, list] = {}
            for src in sf.sources:
                by_provider.setdefault(src.provider, []).append(src)
            for prov, srcs in by_provider.items():
                ok = 0
                tried = 0
                for src in srcs[:resolve_n]:
                    tried += 1
                    try:
                        sf.getConstants(ffitem=src.ffitem)
                        if sf.resolve_source(src):
                            ok += 1
                    except Exception:
                        pass
                resolve_stats[prov] = (ok, tried)
    finally:
        # never leave global scrape flags mutated (important for the pytest wrapper)
        sources.SKIP_SOURCE_CACHE, sources.FORCE_ALL_PROVIDERS, sources.DEBUG_SINGLE_PROVIDER = _saved

    return label, reports, resolve_stats


def _print_table(rows, resolve_on: bool):
    try:
        from rich.console import Console
        from rich.table import Table

        console = Console(file=_orig_stdout)
        table = Table(show_lines=False, header_style="bold")
        table.add_column("provider")
        table.add_column("title")
        table.add_column("status")
        table.add_column("#src", justify="right")
        table.add_column("time", justify="right")
        if resolve_on:
            table.add_column("resolve", justify="right")
        table.add_column("error")

        color = {"ok": "green", "empty": "yellow", "error": "red",
                 "timeout": "magenta", "cached": "cyan", "cancelled": "blue",
                 "pending": "dim"}
        for r in rows:
            status = r["status"]
            styled = f"[{color.get(status, 'white')}]{status}[/]"
            cells = [r["provider"], r["title"], styled, str(r["n_sources"]),
                     f"{r['elapsed']:.1f}s"]
            if resolve_on:
                cells.append(r.get("resolve", "-"))
            cells.append((r["error"] or "")[:60])
            table.add_row(*cells)
        console.print(table)
    except Exception:
        # rich missing / TTY-less — fall back to plain text
        for r in rows:
            line = (f"{r['provider']:<28} {r['title']:<22} {r['status']:<9} "
                    f"{r['n_sources']:>3}  {r['elapsed']:>5.1f}s  "
                    f"{r.get('resolve','-') if resolve_on else ''}  {(r['error'] or '')[:60]}")
            _orig_stdout.write(line + "\n")


def main():
    ap = argparse.ArgumentParser(description="FanFilm provider-health harness")
    ap.add_argument("--titles", default="movie,episode,anime",
                    help="comma list subset of: movie,episode,anime")
    ap.add_argument("--only", default=None,
                    help="run a single provider (synchronous, verbose)")
    ap.add_argument("--resolve", type=int, default=0,
                    help="resolve up to N sources per provider (real hoster requests)")
    ap.add_argument("--timeout", type=int, default=None,
                    help="per-title scrape timeout (default: scrapers.timeout.1 setting)")
    ap.add_argument("--all-providers", action="store_true",
                    help="ignore provider.* enable settings")
    ap.add_argument("--json", default=None, help="write machine-readable report to PATH")
    args = ap.parse_args(_CLI_ARGV)

    timeout = args.timeout if args.timeout is not None else settings.getInt("scrapers.timeout.1")
    kinds = [k.strip() for k in args.titles.split(",") if k.strip() in TITLES]

    rows = []
    dump = {}
    for kind in kinds:
        t0 = time.monotonic()
        label, reports, resolve_stats = run_title(
            kind, timeout=timeout, resolve_n=args.resolve,
            force_all=args.all_providers, only=args.only,
        )
        elapsed = time.monotonic() - t0
        _orig_stderr.write(f"[{kind}] {label}: done in {elapsed:.1f}s "
                           f"({len(reports) if reports else 0} providers)\n")
        if reports is None:
            rows.append({"provider": "(item build failed)", "title": label,
                         "status": "error", "n_sources": 0, "elapsed": 0.0,
                         "error": "could not build FFItem"})
            continue
        dump[kind] = {}
        for name, rep in sorted(reports.items()):
            row = {
                "provider": name,
                "title": kind,
                "status": rep.status,
                "n_sources": rep.n_sources,
                "elapsed": rep.elapsed,
                "error": rep.error,
            }
            if args.resolve > 0:
                ok, tried = resolve_stats.get(name, (0, 0))
                row["resolve"] = f"{ok}/{tried}" if tried else "-"
            rows.append(row)
            dump[kind][name] = {k: v for k, v in row.items() if k not in ("provider", "title")}

    # sort worst-first within the table: error > timeout > empty > cached/ok
    order = {"error": 0, "timeout": 1, "empty": 2, "pending": 3, "cancelled": 4, "cached": 5, "ok": 6}
    rows.sort(key=lambda r: (order.get(r["status"], 9), r["title"], r["provider"]))
    _print_table(rows, resolve_on=args.resolve > 0)

    if args.json:
        import json
        Path(args.json).write_text(json.dumps(dump, indent=2, ensure_ascii=False), encoding="utf-8")
        _orig_stderr.write(f"wrote {args.json}\n")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
