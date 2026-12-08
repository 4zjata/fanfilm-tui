# Pobieranie i odtwarzanie

> Deep-dive. Kontekst: [`README.md`](README.md). Wejście z UI: `tui/screens/{download,stream}.py`.

---

## 1. Pobieranie — architektura (dwa tory)

Rozwiązany URL trafia do `download(...)` (`lib/ff/downloader.py`). Rozgałęzia się:

- **HLS/`.m3u8` i DASH/`.mpd`** → `_perform_hls_download` — preferuje **yt-dlp** (`-N 16` fragmentów równolegle),
  fallback **ffmpeg** (flagi `-reconnect*`). Czytnik stdout używa kolejki, by anulowanie
  działało także podczas ciszy procesu; procesy są kończone i reapowane. Wynik zawiera
  fragmenty audio i wideo w MP4; końcowy rozmiar w SQLite i trackerze pochodzi z pliku.
- **Zwykły plik HTTP** → **`lib/ff/http_download.py`** (silnik `HttpDownloadEngine`) — nowy, odporny.

### HttpDownloadEngine (`lib/ff/http_download.py`) — czysty, testowalny
Bezzależnościowy od xbmc/SQLite; sterowany callbackami. Kluczowe cechy:
- **Auto-resume/retry:** na zerwaniu łączy się ponownie z `Range: bytes={offset}-` od bieżącego
  offsetu; retry z backoffem; „broken" dopiero po wyczerpaniu prób (`download.retry_count`, dom. 8).
  Licznik błędów **resetuje się po ≥1 MiB** nowych bajtów (długie flaky pobrania przeżywają).
- **Serwer ignoruje Range** (200 zamiast 206) → truncate + restart (cap `restart_cap`).
- **Wygasły URL** (403/404/410/416) → hook `re_resolve_cb` (może zwrócić świeży URL), inaczej clean broken.
- **Segmentacja:** gdy `download.segments>1` (dom. 4) i serwer wspiera Range i plik ≥32 MiB —
  N równoległych połączeń na jeden plik (preallokacja + seek-write), z auto-fallbackiem do 1 połączenia.
  Szybsze na hostach dławiących pojedyncze połączenie.
- **Disk-full** (ENOSPC/EDQUOT) → broken bez retry. **Cancel** → stopped.
- Segmenty zapisują atomowy checkpoint `.segments.json`; zakończenie wymaga wszystkich
  zakresów. Fallback sekwencyjny następuje dopiero po zatrzymaniu writerów.
- Zwraca `DownloadResult(status ∈ {finished, stopped, broken}, bytes_done, total, error, attempts)`.

Wpięcie: `downloader._perform_download` buduje `DownloadConfig` z ustawień, tworzy silnik z callbackami:
`progress_cb`→`update(...)`, `cancel_cb`→`_should_cancel_download`, `retry_cb`→stan „retrying".

> **Kolejność except w `run()` ma znaczenie:** `requests` rzuca wyjątki dziedziczące po `OSError`,
> więc `except _RETRYABLE` MUSI być **przed** `except OSError` (disk-full), inaczej retryowalne dropy
> zostałyby pochłonięte jako „nie-disk-full". Jest test na to.

Testy: `tests/test_http_download.py` — lokalny „flaky" `ThreadingHTTPServer` (drop w połowie,
ignorowanie Range, 403, brak Content-Length, disk-full, cancel, segmenty). Bez markera `network`.

## 2. Stan pobierań (SQLite + tracker)

- **DB kolejki:** `download_manager` (SQLite, `control.downloadsFile`) — schemat w `MyAddon.prepareDatabase`.
  Trzyma nazwę, rozmiar, pobrane, stan, url, dest, `id_downloading`.
- **Cancel/stop:** przez property okna — `xbmcgui.Window(10000).setProperty(id_downloading, 'break')`
  (shim → `lib/native/state.py`, globalny bag). `_should_cancel_download` to czyta.
- **Postęp do UI:** downloader woła module-level `update(fileName, percentage, downloaded, state, speed)`.
  `tui/trackers.py::setup_downloader_mocking` rejestruje `custom_dl_update` jako listener
  postępu. SQLite oraz in-process `DownloadProgressTracker` (`dl_tracker`) otrzymują te
  same stany i liczbę bajtów. Auto-potwierdza dialogi
  (`_confirm_download`→True, `_handle_existing_file`→"continue").
- **Współbieżność:** `BoundedSemaphore(download.max_concurrent)` (dom. 3) — limit równoległych pobrań.

## 3. Season download worker (`tui/trackers.py`)

`start_season_download(episodes)` → wątek `_season_download_worker`:
- Kolejkuje odcinki, utrzymuje `max_concurrent` równoległych.
- Dla każdego odcinka **sam scrapuje i rozwiązuje** (`sources().get_sources` + pętla `resolve_source`
  z capem `resolve.fallback.max_attempts`), potem `download(..., blocking=False)`.
- Slot zwalnia się gdy stan ∈ {finished, broken, stopped} lub `percentage=="100%"` — **nie emituj
  `"100%"` ze stanem nie-terminalnym** (zepsułoby księgowanie slotów).

## 4. Odtwarzanie (streaming)

`tui/screens/stream.py::StreamScreen` (worker `@work(thread=True)`):
1. `resolve_first_working(sf, kandydaci)` — pierwszy działający URL (fallback po martwych).
2. **Magnet** → P2P: `tui/qbittorrent.py` (qBittorrent WebUI) albo `webtorrent-cli`; buforuje do progu
   (`torrent.buffering_threshold`), potem odpala mpv. Silnik wybiera `torrent.engine`.
3. **Zwykły URL** → `tui/helpers.py::play_in_mpv(url, title, start_time)` — mpv z gniazdem IPC
   (postęp na żywo, Discord RPC, Up-Next, zapis postępu lokalnie przez `save_local_progress`).

qBittorrent: `tui/qbittorrent.py` (login, add_torrent, get_torrent_info/files, set_file_priorities,
apply_seeding_limits). Konfiguracja: `qbittorrent.url/username/password` (auto-czyta `~/.config/qBittorrent/*.conf`).

## 5. Ekrany pobierań

- `tui/screens/download.py::DownloadScreen` — rozwiązuje (z pętlą kandydatów + opcjonalny filtr
  polskiej ścieżki audio przez `probe_media_streams`/ffprobe), woła `download(..., blocking=True)`.
  `escape` = anuluj (callback `cancel_cb` dociera do HTTP/HLS/DASH; `re_resolve_cb` odświeża URL HTTP).
- `tui/screens/downloads.py::DownloadsScreen` — lista aktywnych/historii (DataTable, odświeżanie 1s),
  odtwarza historię SQLite do `dl_tracker`. Zadania przerwane restartem są `stopped`.
  Klawisze `s`/`c` zatrzymują/wznawiają wybrany transfer; wznowienie pracuje poza wątkiem UI.

## 6. Ustawienia istotne dla pobierania/odtwarzania

`download.segments` (4), `download.retry_count` (8), `download.max_concurrent` (3),
`download.movie.path`/`tv.download.path` (dom. `./downloads`), `download.downinfo`,
`torrent.engine` (qbittorrent/webtorrent), `torrent.buffering_threshold`, `qbittorrent.*`,
`resolve.fallback.max_attempts` (5).
