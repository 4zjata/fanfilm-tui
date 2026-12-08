# Verification: 2026-11-15

FanFilm TUI **0.2.0** was verified on Linux with FanFilm **2026.10.03.1**
and ResolveURL **5.1.213**. Exact upstream commits and archive checksums are
recorded in [upstream.json](../upstream.json); the integration workflow and
preserved fork features are in [upstream-maintenance.md](upstream-maintenance.md).

The integration updates 27 existing providers, adds eight, relocates three,
and includes upstream's shared APIs, helpers, settings and local resolvers.
Native fixes cover settings persistence, provider loading, browser pairing,
download integrity, cancellation, history restoration and installed resources.
DASH downloads now fetch and merge the media fragments. HLS and DASH completion
stores the actual file byte count, and premium providers stop after failed login.

| Python | Offline regressions | Fresh installed wheel |
| --- | --- | --- |
| 3.12.15 | 125 passed; 8 network tests deselected | Passed |
| 3.13.16 | 125 passed; 8 network tests deselected | Passed |
| 3.14.8 | 125 passed; 8 network tests deselected | Passed |

The eight live smoke tests also passed on Python 3.14.8. Python error checks,
both userscripts' JavaScript syntax checks, and `git diff --check` passed.
These results are local; the prepared GitHub Actions workflow has not run yet.
Tests and live probes used isolated profiles.

Fresh wheel checks installed locked dependencies into new environments, ran
the CLI from an empty working directory, and navigated the headless home,
settings and downloads screens. Every environment loaded **76 providers**,
**225 ResolveURL resolvers** and **3 local resolvers** with no loading errors.
Installed package resources remained unchanged after startup and navigation.

Verified wheel: `fanfilm_tui-0.2.0-py3-none-any.whl`.
SHA256: `151468b17edf79d453751fbc3d70cdc0c3e0ce5e753e00dbc09cb05c577638f8`.

Regression coverage includes interrupted and segmented HTTP transfers,
expired URLs and refreshed headers, persistent download state, worker
cancellation across navigation, settings write failures and concurrent writes,
browser authorization/path containment, resolver precedence/fallback, and
checksummed three-way upstream preparation. Synthetic HLS and DASH fixtures
were downloaded through both yt-dlp and ffmpeg; ffprobe confirmed audio and
video tracks, and SQLite and the UI tracker matched the final file sizes.

The live provider snapshot used one title in each category, force-enabled
providers, a 20-second scrape limit, and one resolved candidate per provider
returning sources:

| Title | Providers with sources | Source entries | Sample resolutions |
| --- | ---: | ---: | ---: |
| The Dark Knight | 18 | 564 | 14/18 |
| Breaking Bad S01E01 | 16 | 349 | 11/16 |
| Frieren S01E01 | 15 | 487 | 11/15 |

Overall, **36/49** sampled candidates returned a resolved URL or magnet.
The source counts include torrent results; swarm availability was not checked.
Successful frame decoding was separately confirmed with mpv for:

- MovieBox: The Dark Knight, using its DASH manifest and signed cookie.
- Rivestream: Breaking Bad S01E01, using an HLS playlist.
- Docchi: Frieren S01E01, using an HLS playlist.

MovieBox serves its valid DASH XML as `application/octet-stream`. The original
media probe only recognized HLS and binary containers and misclassified this
response. Parsing the MPD and decoding a frame confirmed working playback.
The local download regressions cover this content type too.

Failed resolution samples remain for Ekino, FourKHDHub, PlayIMDb, VSEmbed,
Obejrzyjto and one Goojara anime candidate. Their root causes are unresolved.
Three additional Rivestream movie candidates returned HTTP 403 or 404, despite
the successful TV playback probe. No authenticated premium accounts were
available; empty/invalid credential handling is covered by offline regressions.
Vendored deprecation warnings and some upstream provider TLS warnings remain.
Full-length playback, authenticated premium downloads and torrent playback
were not verified end to end. These results do not establish universal provider
availability or a literal 10/10 rating.

To repeat the repository and installed-package checks:

```bash
uv sync --frozen --extra dev
make check
make test
make package-check
make smoke-live
```

Live results are a dated snapshot. Recheck the specific provider and title
before investigating a new playback failure; the
[maintenance guide](upstream-maintenance.md) documents the isolated health check
and upstream staging workflow.
