# TUI — ekrany i przepływy

> Deep-dive. Kontekst: [`README.md`](README.md). Framework: **Textual** (8.x). Wszystko w `tui/`.

---

## 1. Root aplikacji

`tui/app.py::FanFilmApp(App)`:
- `on_mount`: startuje `CloudflareServer` (port 8663), `setup_settings()` (seeduje domyślne ustawienia
  TUI), motyw, Discord RPC, i montuje `HomeScreen`.
- `setup_settings()`: nadaje domyślne wartości (jeśli puste) dla kluczy `tui.*`, `torrent*`, `qbittorrent.*`,
  `resolve.fallback.max_attempts`, mapuje `providers.lang` → flagi `provider.*`.
- **Crash-guard:** `_handle_exception(error)` — override Textual: loguje + toast + **utrzymuje apkę przy
  życiu** zamiast twardego wyjścia; rate-limit (>5 crashy/30s → realny exit). To sieć bezpieczeństwa
  pod callbackami/timerami/`@work` workerami.
- Bindings globalne: `q` (quit), `ctrl+p` (command palette).

## 2. Wzorzec ekranu

- `tui/screens/base.py::BaseScreen` — lewy panel (lista) + prawy `MetaPanel` (`tui/components/meta_panel.py`,
  plakat + metadane).
- Praca sieciowa/blokująca idzie w **`@work(thread=True)`** workerze; wynik wraca do UI przez
  `self.app.call_from_thread(...)`. Każdy worker ma własny `try/except` z `self.notify(..., severity="error")`.
- Nawigacja: `self.app.push_screen(X)` / `switch_screen(X)` / `pop_screen()`.

## 3. Główne ekrany i przepływ

```
HomeScreen (home.py)  — sidebar/menu, TMDB+AniList: trending/popular/top/genres/seasonal/progress/search,
   │                     infinite scroll, romanizacja tytułów anime
   │  wybór pozycji:
   ├─ film/odcinek  → ScrapingScreen
   ├─ serial        → SeasonScreen (season.py) → EpisodeScreen (episode.py)
   └─ anime         → EpisodeScreen
ScrapingScreen (scraping.py)  — buduje `query` z FFItem (patrz niżej), odpala sources().get_sources()
   │                            w workerze, karmi TUIProgressDialog; wykrywa Cloudflare 403/503
   ├─ advanced_mode → ScraperStatusScreen (scraper_status.py)  — statusy providerów (ProviderReport)
   └─ else          → SourceSelectScreen  (lub DownloadScreen dla sezonu)
SourceSelectScreen (source_select.py)  — DataTable źródeł; zakładki All/Torrents/Web; filtry jakość/język/sort
   │   Enter = stream, d = download
   ├─ Enter → StreamScreen(kandydaci)     — kandydaci = wybrane źródło + reszta wg sortu (auto-fallback)
   └─ d     → DownloadScreen(kandydaci)
StreamScreen (stream.py)   — resolve_first_working → mpv / qBittorrent (patrz downloading-and-streaming.md)
DownloadScreen (download.py)— resolve (pętla kandydatów) → download(blocking=True); escape=anuluj
```

Inne: `settings.py` (SettingsScreen — zakładki Ogólne/Ścieżki/Torrenty/Discord), `downloads.py`
(DownloadsScreen — lista pobierań), `alert.py`/`yesno.py` (modale).

## 4. Budowa `query` (ScrapingScreen → get_sources) — uważaj

W `tui/screens/scraping.py::run_scraping` z `FFItem` powstaje słownik `query`. Kluczowe pola:
- `title` = tytuł **filmu/odcinka** (English/Original), `localtitle` = tytuł w locale.
- `tvshowtitle` = tytuł **serialu** (dla `itype=='show'`) — brany z `show_item`/vtag serialu, NIE z odcinka.
- `imdb`/`tmdb` — dla odcinka fallback do id serialu.
- `ffitem` — cały obiekt (providery go dostają jako `self.ffitem`).

> **Historyczny bug (naprawiony):** `getEpisodeSource` nadpisywał `tvshowtitle = title` (tytułem
> odcinka), przez co `provider.tvshow()` szukał złej nazwy → mało/zero wyników. Jeśli grzebiesz w
> budowie query dla odcinków — pamiętaj: serialowi provider potrzebuje **tytułu serialu**, a
> `episode()` osobno tytułu odcinka.

Ten sam wzorzec query jest w `tui/trackers.py::_season_download_worker` (pobieranie całego sezonu).

## 5. Progress dialog scrapowania

`tui/trackers.py::TUIProgressDialog` implementuje interfejs, którego oczekuje `sources.get_sources`
(`update`, `iscanceled`, `record_status`, `close`). `record_status(provider, status)` zbiera statusy
do pokazania; po scrapie TUI ma też `sf.provider_reports` (typowane `ProviderReport`).

## 6. Ustawienia w TUI

- Definicje + domyślne: `resources/settings.xml`. Odczyt/zapis: `settings` (`lib/ff/settings.py`).
- Edycja z UI: `tui/screens/settings.py`. Seed domyślnych TUI: `FanFilmApp.setup_settings`.
- Dodając ustawienie: wpis w `settings.xml` (+ ewentualnie label id), default w `setup_settings`,
  pole w `SettingsScreen`, odczyt w kodzie przez `settings.getInt/getString/getBool`.

## 7. Uruchomienie / integracje

- Wejście: `fanfilm_tui.py` (console-script `fanfilm-tui`). Wymaga TTY.
- `tui/server.py` — CloudflareServer (cookie z userscriptu, port 8663) + serwuje `web/` (strona z instrukcją).
- `tui/discord_rpc.py` — Discord Rich Presence (opcjonalne).
- `tui/qbittorrent.py` — klient qBittorrent WebUI (torrenty).
