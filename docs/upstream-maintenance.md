# Upstream maintenance

The integrated distribution is FanFilm **2026.10.03.1**, from
`fanfilm-pl/repository.fanfilm` commit
`c2278120cb56e2095ab9fcac243b6478adee6ee3` (2026-11-10).
The three-way baseline is **2026.07.23.1**, retrieved from the archive branch.
ResolveURL is **5.1.213**, commit
`ede98ad5e24124c5c4e63a67651b793442a3cbe6` (2026-11-12).
Exact archive checksums and references are in [upstream.json](../upstream.json).
Verification results and remaining live limitations are recorded in
[verification-2026-11-15.md](verification-2026-11-15.md).

This integration updates 27 existing provider files, adds eight providers, and
moves Netmirror, Moonflix and Notorrent from `xx` to `en`. Dulo, HDMovix, NflixTV,
Vidzee and DesuOnline were retired upstream and removed here. Shared scraper
helpers, settings, translations, APIs and the standalone `lib/resolvers` modules
were integrated as well. ResolveURL received current hoster implementations and
retired obsolete modules. The per-file preparation record is
[upstream-changes.json](upstream-changes.json).

Preserved fork features include Torrentio, Torrentio Anime, SeaDex, Vidlink,
VSEmbed/Vidsrc, PlayIMDb, the MyFeminist resolver, the native Kodi shim, native
downloads, persistent tracking, browser OTP polling, and custom provider settings.
Vidneo retains legacy embed URL matching while adding current JSON/subtitle
handling. Kodi's external provider remains intentionally absent. Native import
paths and credential fallback logic were retained where the fork requires them.

## Checking for updates

```bash
python scripts/sync_upstream.py --check
python scripts/sync_upstream.py --check --upstream-dir /path/to/repository.fanfilm
```

Exit code 2 means the published addon version differs from the recorded version.
Check the distribution's userscript and ResolveURL history separately for
changes between addon releases.

## Preparing another integration

1. Change the `baseline` pin to the currently integrated FanFilm release. Set
   `fanfilm` to the new release's exact commit, version and published SHA256.
   Keep retired release pins on a commit in the upstream archive branch.
2. Pin ResolveURL to the intended commit/version and check out that exact commit.
3. Prepare changes in a fresh directory:

```bash
python scripts/sync_upstream.py --prepare /tmp/fanfilm-next \
  --resolveurl-dir /path/to/ResolveURL
```

The script verifies archive hashes and extraction paths and performs three-way
merges into staging. It preserves local removals and records conflicts and
retirements; it never edits this checkout. Review the manifest and every conflict.
Retired providers with local changes need an explicit decision. The ResolveURL
snapshot is staged separately: compare it with the bundled library, preserve
custom modules, merge local changes, and carry over its addon resources/version.

4. After integration, run `make check`, `make test`, and `make package-check`.
   Run selected live providers with an isolated profile and record account,
   Cloudflare or geographic limitations. Provider imports alone cannot prove
   that a third-party site currently serves playable media.

## Native integration points

Provider imports use fully qualified `lib.sources.<language>.<module>` names.
`source_load_errors()` and `fanfilm-tui --check` expose import/constructor failures.
The TUI invokes Netmirror's maintenance hook on startup and every five minutes;
new OTP codes from the browser bridge are redeemed immediately.

Compatibility entry points in `lib/ff/resolve_utils.py` delegate Swish resolution
to `lib/resolvers/swish.py`. Keep the native shim and profile-based resolver
definition generation when updating shared core files. Settings defaults must
support both attribute-based and child-element Kodi schemas.

`const.sources.local_resolvers` and its `cdefs.py` declaration enable upstream's
custom DoodStream, UPN and Wrzucaj implementations. `getConstants()` adds their
domains and `resolve_source()` tries them before ResolveURL, retaining the
generic fallback when no local stream is found. The CLI diagnostic loads this
registry too and reports import failures separately.

MovieBox's DASH manifests use the media download path alongside HLS; both
backends finish with actual file byte counts. Premium account providers stop
after failed login and return an empty source list when credentials are absent.
