# FanFilm-TUI — przewodnik dla LLM (czytaj to najpierw)

> Cel tego pliku: zastąpić „przeczytaj cały kod źródłowy i zapoznaj się z projektem".
> Po przeczytaniu tego pliku masz model mentalny całości i wiesz, gdzie czego szukać.
> Deep-dive'y (ładuj tylko gdy potrzebujesz danego podsystemu):
> - [`scraping-and-resolve.md`](scraping-and-resolve.md) — jak znajdowane i rozwiązywane są źródła (serce projektu)
> - [`adding-a-provider.md`](adding-a-provider.md) — **playbook: dodaj nowe źródło** (user daje link → jak napisać providera); §10 = **dodanie resolvera hosta** (plugin resolveurl, gdy mpv mówi „Unsupported URL")
> - [`downloading-and-streaming.md`](downloading-and-streaming.md) — pobieranie i odtwarzanie
> - [`tui-and-flows.md`](tui-and-flows.md) — ekrany TUI i przepływy użytkownika
>
> Pokrewne, istniejące: [`../cloudflare_bypass_guide.md`](../cloudflare_bypass_guide.md) — mechanizm cf_clearance.
>
> **Częsty scenariusz:** user wkleja link i mówi „chcę to źródło w FanFilm" → wczytaj
> [`adding-a-provider.md`](adding-a-provider.md) (+ w razie potrzeby `scraping-and-resolve.md`).

---

## 1. Czym jest ten projekt (jednym akapitem)

FanFilm to **scraper filmów i seriali** — pierwotnie wtyczka do **Kodi** (`plugin.video.fanfilm`),
którą **odsprzęgnięto od Kodi** i opakowano we **własne TUI oparte o Textual**. Aplikacja:
wyszukuje tytuł (TMDB/AniList) → uruchamia dziesiątki **providerów-scraperów** równolegle →
zbiera „źródła" (linki) → **rozwiązuje** wybrane źródło do grywalnego URL-a → **odtwarza** (mpv,
qBittorrent dla torrentów) lub **pobiera**. Wszystko w terminalu.

Nie ma tu backendu ani bazy „serwerowej" — to aplikacja lokalna, jednoprocesowa. Stan trzymany
in-process i w kilku plikach SQLite (cache, kolejka pobierań, postęp oglądania).

---

## 2. Dwie warstwy (najważniejsza rzecz do zrozumienia)

Repo ma **dwie współistniejące warstwy**:

```
fanfilm-tui/
├── tui/                              ← NOWA warstwa: aplikacja Textual (interfejs)
│   ├── app.py                        ← FanFilmApp(App) — root, on_mount, ustawienia, crash-guard
│   ├── environment.py                ← BOOTSTRAP (sys.path, mocki Kodi, FAKE=True) — importowany PIERWSZY
│   ├── screens/                      ← ekrany: home, scraping, source_select, stream, download, ...
│   ├── trackers.py                   ← monkeypatch downloadera + DownloadProgressTracker + season worker
│   ├── helpers.py                    ← rate_source, play_in_mpv, resolve_first_working, progress DB
│   ├── server.py                     ← CloudflareServer (port 8663) — odbiera cookie z userscriptu
│   └── qbittorrent.py, discord_rpc.py
│
└── plugin.video/plugin.video.fanfilm/  ← STARY addon (rdzeń logiki, wciąż na sys.path)
    ├── lib/ff/                       ← rdzeń: sources.py (orkiestrator), downloader.py, resolve_utils, ...
    ├── lib/sources/{pl,en,xx}/       ← ~68 providerów-scraperów (jeden plik = jeden lub kilka serwisów)
    ├── lib/native/                   ← WARSTWA NATYWNA zastępująca Kodi (kodi_shim, vfs, state, ...)
    ├── lib/3rd/                      ← wendorowane libki (resolveurl z ~100 resolverami hostingów)
    ├── lib/api/                      ← klienty API (anilist, justwatch, ...)
    ├── const.py                      ← wielka konfiguracja/stałe (const.*)
    └── resources/settings.xml        ← definicje ustawień + wartości domyślne
```

**Reguła:** logika scrapowania/pobierania/rozwiązywania żyje w **starym addonie** (`lib/ff`,
`lib/sources`). TUI (`tui/`) to tylko interfejs, który tę logikę **wywołuje**. Gdy naprawiasz
„skąd biorą się źródła" — idziesz do `lib/`. Gdy naprawiasz „jak wygląda ekran" — do `tui/`.

### Odsprzęganie od Kodi
Kodi udostępniał moduły `xbmc`, `xbmcgui`, `xbmcvfs`, `xbmcaddon`, `xbmcplugin`. Kod addonu wciąż
ich używa, ale zamiast prawdziwego Kodi dostaje **shim** z `lib/native/kodi_shim/` (podstawiany gdy
`lib.FAKE = True`). Dlatego widząc w scraperze `import xbmcgui` — to nie błąd; to działa przez shim.
`lib/native/` zawiera: `kodi_shim/` (fałszywe xbmc*), `vfs.py` (pliki), `state.py` (globalny bag
właściwości okna — odpowiednik `Window(10000).setProperty`), `dialogs.py`, `log.py`, `compat.py`
(łatki kompatybilności aplikowane w bootstrapie).

Pozostałości po Kodi (puste/szczątkowe): `lib/windows` (puste), `lib/indexers`, `lib/service` —
można ignorować.

---

## 3. Bootstrap — jak apka wstaje (i pułapka stdout)

Punkt wejścia: **`fanfilm_tui.py`** → `main()`:
```python
import tui.environment   # MUSI być pierwsze
from tui.app import FanFilmApp
FanFilmApp().run()
```

`tui/environment.py` robi (w tej kolejności):
1. Dodaje repo root + `plugin.video/plugin.video.fanfilm` do `sys.path`.
2. **Przekierowuje `sys.stdout`/`sys.stderr` do pliku `fanfilm_tui.log`** (bo Textual zajmuje terminal).
3. `import lib; lib.FAKE = True` → podstawia natywną platformę zamiast Kodi.
4. `from lib.native import compat; compat.apply()` — łatki.
5. Ustawia `threading.excepthook`/`sys.excepthook` → logują do fflog (crashe wątków nie psują ekranu).

> **PUŁAPKA #1 (najczęstsza przy debugowaniu):** po `import tui.environment` **`print()` NIE
> pojawia się w terminalu** — leci do `fanfilm_tui.log`. W skryptach diagnostycznych rób
> `sys.stderr = sys.__stderr__` po imporcie, albo pisz do własnego pliku. Wszystkie testy/skrypty
> w repo bootstrapują przez `tui.environment` (patrz `tests/conftest.py`, `scripts/provider_health.py`).

---

## 4. Systemy przekrojowe (musisz je znać)

| System | Gdzie | Uwagi |
|---|---|---|
| **Ustawienia** | `lib/ff/settings.py` (`settings` singleton) + `resources/settings.xml` | Typowane gettery `getString/getBool/getInt/getNumber`. Domyślne czytane z `settings.xml`. TUI seeduje część w `FanFilmApp.setup_settings` (`tui/app.py`). Persist do pliku profilu przez fake `xbmcaddon`. |
| **Stałe/konfiguracja** | `const.py` (`from const import const`) | Ogromny obiekt `const.*` (np. `const.sources_dialog.*`, `const.tune.service.web_server.*`, `const.dev.sources.force_all_sources`). |
| **Logowanie** | `lib/ff/log_utils.py` (`fflog`, `fflog_exc`) | Wszystko idzie do `fanfilm_tui.log`. `fflog_exc()` loguje bieżący wyjątek; działa też jako dekorator `@fflog_exc`. **Nie** pisz surowo do `fanfilm_tui.log` — używaj `fflog`. |
| **Cache** | `lib/ff/cache.py` (SQLite generyczny) + `lib/ff/requests.py` (`netcache` HTTP na dysku) + w `sources.py` tabele `rel_src`/`rel_url` (wyniki scrapowania, 60 min) | `enableSourceCache` włącza cache wyników. Harness bypassuje przez `sources.SKIP_SOURCE_CACHE`. |
| **HTTP** | `lib/ff/requests.py` (`requests.Session` wrapper z cache), `lib/ff/client.py` | Providery robią `from lib.ff import requests`. |
| **cf_clearance / Cloudflare** | `tui/server.py` (port 8663) + `web/mod/fanfilm.user.js` + mapa `const.tune.service.web_server.cookies` | Userscript w przeglądarce łapie cookie → POST na 8663 → `settings.set`. Patrz sekcja 7 i `cloudflare_bypass_guide.md`. |
| **Metadane** | `lib/ff/info.py` (`ffinfo.get_item`), `lib/ff/item.py` (`FFItem`), `lib/ff/tmdb.py`, `lib/ff/trakt.py`, `lib/api/anilist.py` | `FFItem` to uniwersalny obiekt medium (ma `.ref`, `.ids`, `.getVideoInfoTag()`, `.show_item`). |

### FFItem i MediaRef (pojawiają się wszędzie)
- `MediaRef(type, ffid, season=, episode=)` — identyfikator medium. **Uwaga:** `ffid` to NIE surowe
  TMDB id — musi przejść przez `VideoIds.ffid_from_tmdb_id(tmdb)` (zakres 100_000_000+). Surowe małe
  id jest interpretowane jako Kodi DBID → `get_item` zwraca `None`.
- `FFItem = ffinfo.get_item(ref)` — pobiera metadane (sieć: TMDB). Dla odcinka `item.show_item` to serial.
- `vtag = item.getVideoInfoTag()` → `.getEnglishTitle()`, `.getUniqueID('tmdb'|'imdb')`, `.getYear()`,
  `.getEnglishTvShowTitle()` itd.

---

## 5. Ścieżka „od tytułu do odtworzenia" (end-to-end, skrót)

```
HomeScreen (wybór tytułu, TMDB/AniList)
   └─> ScrapingScreen: buduje `query` z FFItem, tworzy sources(), woła get_sources(**query)
          └─> sources.get_sources()  [lib/ff/sources.py — ORKIESTRATOR]
                 • filtruje providery (język, włączone, typ)
                 • odpala 1 wątek na provider (workers.Thread), deadline = scrapers.timeout.1
                 • każdy provider: movie()/tvshow()+episode() → sources() → lista SourceItem
                 • zbiera, deduplikuje, filtruje, sortuje, koloruje etykiety
                 • zapisuje ProviderReport per provider (status/liczba/czas/błąd)
   └─> SourceSelectScreen: tabela źródeł; Enter=stream, d=download
          └─> StreamScreen / DownloadScreen:
                 resolve_first_working(sf, kandydaci)  [tui/helpers.py]
                    └─> sf.resolve_source(src)  [lib/ff/sources.py]
                           • provider.resolve(url) → URL (część providerów = pass-through)
                           • jeśli nie 'direct' → resolveurl.HostedMediaFile(url).resolve()
                           • jeśli debrid → debrid.resolver(url, d)
                    └─> pierwszy działający URL wygrywa (reszta = fallback)
          └─> play_in_mpv(url)  albo  download(url) → HttpDownloadEngine
```

Szczegóły: [`scraping-and-resolve.md`](scraping-and-resolve.md), [`downloading-and-streaming.md`](downloading-and-streaming.md).

---

## 6. Providery (lib/sources/{pl,en,xx})

- **~68 plików**, wykrywane automatycznie przez `scan_source_modules()` (`lib/sources/__init__.py`).
  Grupa = folder języka: `pl`, `en`, `xx` (platformowe/osobiste: plex, jellyfin, iptv, archive.org...).
- Provider to klasa `source`/`Provider` (albo funkcja `register(sources, group)`) implementująca:
  `movie(...)`, `tvshow(...)`+`episode(...)`, `sources(url, hostDict, hostprDict)`, `resolve(url)`.
- Kontrakt i szczegóły: [`scraping-and-resolve.md`](scraping-and-resolve.md).
- **Gating** (dlaczego provider bywa „pusty"):
  - **Cloudflare** — potrzebuje `*.cookies_cf` (+ pasujący `*.user_agent`) via userscript: cda-hd,
    zaluknij, obejrzyj/filmyonline, vidlink, cdahd, megacloud, netmirror.
  - **Konto** — potrzebuje `*.username`/`*.password`: filman, cda, shinden, tb7_xt7, rapideo.
  - **Geo/serwer** — czasem host po prostu martwy lub blokuje IP.
- **Upstream:** ten sam kod jest utrzymywany jako paczka Kodi w repo `fanfilm-pl/repository.fanfilm`
  (sklonowane lokalnie w `repository.fanfilm-main/`). Scrapery są niemal Kodi-agnostyczne, więc fixy
  z upstream portuje się per-plik (patrz „Jak zsynchronizować providera" w sekcji 8).

---

## 7. Cloudflare / cf_clearance (mechanizm w skrócie)

Część serwisów jest za Cloudflare — zwykłe requesty dostają 403. Rozwiązanie (wbudowane):
1. TUI startuje **CloudflareServer na porcie 8663** (`tui/server.py`, z `FanFilmApp.on_mount`).
2. Użytkownik instaluje **userscript** `web/mod/fanfilm.user.js` (serwowany pod `http://localhost:8663`).
3. Userscript (@match na CF-hosty) łapie `cf_clearance` + `user_agent` z prawdziwej przeglądarki
   (gdzie CF przepuściło) i **POST-uje** na `127.0.0.1:8663/cookies`.
4. Serwer mapuje cookie → ustawienie wg `const.tune.service.web_server.cookies` i robi `settings.set`.
5. Provider czyta cookie przez `source_utils.setting_cookie('zaluknij.cookies_cf', 'cf_clearance')`.

`cf_clearance` jest związany z IP+UA i krótkotrwały → automat headless NIE przechodzi CF (dlatego
userscript w realnej przeglądarce). Pełny opis: [`../cloudflare_bypass_guide.md`](../cloudflare_bypass_guide.md).

---

## 8. Konwencje pracy i częste zadania

### Uruchamianie / testy
- **Python: `.venv/bin/python`** (repo używa Pythona 3.13 z `.venv`; systemowy jest inny).
- Testy: `.venv/bin/python -m pytest tests/ -m "not network"` (offline; ~59 testów).
  Sieciowe: bez `-m` lub `-m network` (marker `network` w `pyproject.toml`).
- Uruchomienie apki: `fanfilm-tui` (console-script) lub `python fanfilm_tui.py` (wymaga terminala/TTY).
- Audyt providerów: `.venv/bin/python scripts/provider_health.py --all-providers --titles movie --resolve 1`
  (patrz `--help`; tryby `--only <provider>`, `--json`).

### Pułapki (pamiętaj)
1. **stdout przekierowany** po `import tui.environment` (patrz sekcja 3).
2. **ffid ≠ tmdb id** — używaj `VideoIds.ffid_from_tmdb_id` (sekcja 4).
3. **`import xbmc*` w kodzie to OK** — działa przez shim `lib/native/kodi_shim`.
4. **Wyjątki w providerach są łapane wyżej** (`@fflog_exc`, `except` w orkiestratorze) — provider
   rzucający = 0 źródeł + `ProviderReport(status='error')`, nie crash. Sprawdzaj `sf.provider_reports`.
5. **Nie pisz surowo do `fanfilm_tui.log`** — używaj `fflog`.

### Jak dodać/zsynchronizować providera z upstream
Upstream: `repository.fanfilm-main/` (lub pobierz paczkę `plugin.video.fanfilm-<wersja>.zip`).
1. Porównaj: `diff <(grep -hE '^(import|from)' UPSTREAM) <(grep ... LOCAL)` + policz `xbmc*` refy.
2. Jeśli 0 różnic w imporcie i 0 (lub tylko shimowane) `xbmc*` → **bezpieczna podmiana** pliku.
3. Uwaga na rozjazd ścieżek: upstream importuje resolvery z `lib.resolvers.cloudnestra/swish`,
   a u nas są **skonsolidowane w `lib.ff.resolve_utils`** — popraw import po podmianie.
4. Zachowaj lokalne dodatki (nasze providery spoza upstream: torrentio, seadex, vidlink, playimdb...)
   i lokalne funkcje w `source_utils.py`.
5. Zweryfikuj: import providera + `provider_health.py --only <name>` (przed/po).

### Jak zweryfikować zmianę „na żywo"
Najtaniej: `scripts/provider_health.py` (real scrape). Do rozwiązywania: `sf.resolve_source(src)`.
Do pobierania: silnik ma testy na lokalnym flaky-serwerze (`tests/test_http_download.py`).

---

## 9. Mapa „gdzie co naprawić" (szybki indeks)

| Chcę zmienić… | Idź do |
|---|---|
| Skąd biorą się źródła / dlaczego provider pusty | `lib/ff/sources.py` (orkiestrator), `lib/sources/<grupa>/<provider>.py` |
| Jak link jest rozwiązywany do grywalnego URL | `sources.resolve_source` (`lib/ff/sources.py`), `lib/ff/resolve_utils.py`, `lib/ff/debrid.py`, `lib/3rd/resolveurl/` |
| Kolejność/filtrowanie/etykiety źródeł | `sources.sourcesFilter` (`lib/ff/sources.py`), `tui/helpers.py::rate_source` |
| Pobieranie (retry/resume/szybkość) | `lib/ff/http_download.py`, `lib/ff/downloader.py` |
| Odtwarzanie / torrenty | `tui/screens/stream.py`, `tui/helpers.py::play_in_mpv`, `tui/qbittorrent.py` |
| Ekrany/nawigacja TUI | `tui/screens/*.py`, `tui/app.py` |
| Ustawienia (nowy klucz) | `resources/settings.xml` + `tui/app.py::setup_settings` + `tui/screens/settings.py` |
| Cloudflare/cookie | `tui/server.py`, `web/mod/fanfilm.user.js`, `const.py` (`web_server.cookies`) |
| Metadane/wyszukiwanie | `lib/ff/info.py`, `lib/ff/tmdb.py`, `lib/api/anilist.py`, `tui/screens/home.py` |

---

## 10. Stan i historia (kontekst)

- Gałąź robocza: `decouple-kodi` (odsprzęganie od Kodi, Stage 0–7; niezmergowane do `master`).
- Przeszła duża sesja „reliability": instrumentacja scraperów (ProviderReport), harness zdrowia,
  auto-fallback rozwiązywania, utwardzony silnik pobierania (resume/retry/segmenty), globalny
  crash-guard, i **sync ~30 scraperów z upstream 2026.07.23.1**. Szczegóły w commit-log
  (`feat(sources)/feat(downloader)/feat(tui)`).
- Testy pisane pod te podsystemy: `tests/test_{scrape_report,filman_episode_lookup,provider_health,
  resolve_fallback,http_download,crash_guard}.py`.
