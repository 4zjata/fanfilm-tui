# FanFilm TUI

A terminal browser for movies, TV and anime, built with Textual around FanFilm's
scrapers and ResolveURL. Search TMDB/AniList, choose a source, play it in mpv or
queue a download. Kodi is not required.

The integrated upstream releases are **FanFilm 2026.10.03.1** and
**ResolveURL 5.1.213**. Exact commits, checksums and preserved fork providers are
recorded in [upstream.json](upstream.json).

## Install and run

Requires **Python 3.12 or newer** and [uv](https://docs.astral.sh/uv/).
Install **mpv** for playback and **ffmpeg** (including ffprobe) for HLS/DASH downloads,
media inspection and audio processing. yt-dlp is installed as a Python dependency.
A modern terminal is recommended; image support depends on its graphics protocol.

```bash
git clone https://github.com/4zjata/fanfilm-tui.git
cd fanfilm-tui
uv sync --frozen
./run_tui.sh
```

The launcher uses the checked-in dependency lock. You can also run
`uv run --frozen fanfilm-tui`, or install a built wheel with
`python -m pip install dist/fanfilm_tui-0.2.0-py3-none-any.whl` and use `fanfilm-tui`.

```bash
fanfilm-tui --version
fanfilm-tui --profile /path/to/profile --check
fanfilm-tui --profile /path/to/profile
```

`--check` works offline and reports packaged resources, provider/resolver loading,
upstream versions and optional external tools. It does not prove live site access.

## Controls

| Key | Action |
| --- | --- |
| Ctrl+P | Open the navigation menu |
| Enter | Select a title or play the selected source |
| d, on the source list | Download the selected source |
| a / w / t, on the source list | Show all / web / torrent sources |
| s / c, in Downloads | Stop / resume the selected download |
| r, in Downloads | Refresh the list |
| Escape | Go back; cancel the current scrape/transfer screen |
| q | Quit |

Settings include provider language, download directories, torrent engine,
qBittorrent WebUI credentials, theme and Discord presence. Torrent playback needs
qBittorrent with its WebUI enabled, or a separately installed webtorrent-cli.
Downloads retain progress in SQLite; interrupted transfers appear as stopped
and can be resumed. Segmented HTTP downloads also retain a checkpoint beside the
partial file. Keep that checkpoint with the file until completion.

## Profile and browser pairing

`--profile DIR` or `FF_PROFILE_DIR` selects an isolated profile. Otherwise existing
repository/Kodi settings are reused when present, followed by
`${XDG_DATA_HOME:-~/.local/share}/fanfilm`. The profile contains settings, caches,
download history, watch progress and `fanfilm_tui.log`.

For Cloudflare cookies or browser-managed credentials, start the app and open
**http://127.0.0.1:8663/** in a browser on the same machine. Install the userscript
from that local page: it includes the token for this profile. Visit the supported
site in the browser to update its cookies. The bridge listens on loopback and
requires authentication for credential APIs.

See the [browser pairing guide](docs/cloudflare_bypass_guide.md). Some providers
require an account, a browser session or a supported region. Sites and signed
stream URLs can change independently of this repository.

## Development and verification

```bash
uv sync --frozen --extra dev
make check              # Python error checks and JavaScript syntax
make test               # offline tests, including local HTTP transfer tests
make package-check      # build, fresh wheel install, offline CLI/headless UI
make smoke-live         # tests that contact third-party services
```

Tests use temporary profiles and do not read or overwrite your app settings.
CI exercises Python 3.12, 3.13 and 3.14, the offline suite and installed wheels.
To inspect a live provider with a separate profile:

```bash
FF_PROFILE_DIR=/tmp/fanfilm-health uv run --frozen python scripts/provider_health.py \
  --titles movie,episode,anime --all-providers --timeout 20 --resolve 1 \
  --json /tmp/fanfilm-health.json
```

Start with `--only PROVIDER` for a bounded single-provider check. Live reports
record errors, timeouts and sampled resolutions; import counts alone are not a
measure of working streams.

## Maintaining upstream changes

[Upstream maintenance](docs/upstream-maintenance.md) documents a checksummed,
three-way staging workflow that preserves native changes, custom providers and
local removals. `scripts/sync_upstream.py --check` detects a newer addon release;
`--prepare DIR` produces files and a conflict manifest for review.

The [architecture guide](docs/llm/README.md) maps the scraper, resolver, download
and TUI code. The original local recovery notes are preserved in
[recovery-inventory.md](docs/recovery-inventory.md).

## License

GPL-3.0-or-later. Bundled libraries retain their individual licenses; see
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and [licenses](licenses/).
