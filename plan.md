# FanFilm-TUI — usprawnienie użytkowe: pełna niezawodność scraping / resolve / pobierania + crash-proof TUI

## Kontekst

Gałąź `decouple-kodi` jest czysta — odsprzęganie od Kodi (Stage 0–7) skończone, nic nie jest w toku. Teraz cel jest inny: **doprowadzić aplikację do stanu „używam codziennie bez problemów"**. Konkretne wymagania użytkownika:

- dużo filmów ma dawać dużo wyników, wszystkie źródła (providery) działają jak należy,
- nic nie crashuje, wszystko zawsze się resolvuje (link zawsze znajdzie działające źródło),
- pobierania nie zrywają się w trakcie **niezależnie od źródła**, a samo pobieranie jest tak szybkie jak się da,
- żadnych poważnych glitchy, każda funkcja działa jak należy.

Eksploracja ujawniła cztery klasy problemów, które temu przeczą, plus jeden nowy podejrzany bug:

1. **Ciche awarie scraperów** — `getMovieSource`/`getEpisodeSource` łapią każdy wyjątek w `except Exception: pass` (`sources.py:1237-1240`, `:1464-1467`); crashujący provider daje 0 źródeł bez śladu. Dodatkowo `json.dumps` dedup (`:1205`, `:1433`) potrafi wywalić całą partię źródeł jednego providera na niesserializowalnej wartości.
2. **Prawdopodobny bug tytułu odcinka** — `getEpisodeSource` (`sources.py:1346`) robi `tvshowtitle = title`, co było OK w ścieżce Kodi (`title` = tytuł serialu z `show_item.vtag`), ale ścieżka TUI (`tui/screens/scraping.py:131-143`) buduje `query['title']` z vtag **odcinka**, więc providery dostają tytuł odcinka jako tytuł serialu → słabe wyniki dla odcinków w wielu providerach.
3. **Brak fallbacku przy resolve** — `resolve_source` (`sources.py:2201`) po nieudanym rozwiązaniu zwraca `None` + toast; nie próbuje następnego źródła automatycznie.
4. **Pobieranie zrywa się i nie wznawia** — ścieżka HTTP (`downloader.py` `_download_chunks` 899–988) to pojedyncze połączenie, 1 wątek; na zerwaniu zwraca `"broken"` bez retry i bez auto-resume (`MAX_ERRORS`/`SLEEP_TIME` to martwe stałe). Resume istnieje tylko w nieosiągalnym z TUI GUI pyxbmct. Brak segmentacji = wolno na hostach dławiących pojedyncze połączenie.
5. **Brak globalnego guardu wyjątków w TUI** — nieobsłużony wyjątek w callbacku/timerze ubija aplikację (Textual 8.2.7 `App._handle_exception` zawsze wychodzi).

**Decyzje użytkownika:** martwe/zepsute providery **naprawiamy** (nie wyłączamy domyślnie); pobieranie segmentowe **włączone domyślnie** (`download.segments=4`, auto-fallback do 1 połączenia gdy serwer nie wspiera Range).

### Kluczowe odkrycie: aktywny upstream z gotowymi fixami scraperów

Repo `github.com/fanfilm-pl/repository.fanfilm` (dystrybucja Kodi) jest **aktywnie utrzymywane** — paczka `plugin.video.fanfilm` bumpowana co kilka tygodni, ostatnia **2026.07.23.1** (autor `notoco`). Nasza gałąź bazuje na **2026.05.30.1** — jesteśmy ~2 miesiące w tyle. Changelog upstream w tym oknie to niemal wyłącznie **fixy scraperów**: filman (wyszukiwanie), cda, animezone/shinden, netmirror, videasy, vixsrc, webstreamr, zaluknij, cdahd, rapideo/xt7/tb7, premiumsmart, wrzucaj (resolver) + nowe scrapery (novahd, maxvod, nflixtv, streamimdb, vidzee, yesmovies...).

Porównanie plików (upstream 2026.07.23.1 vs nasz fork), zrobione w scratchu:
- **24 providery różnią się**, **11 nowych** upstream, **6 tylko u nas** (torrentio, torrentio_anime, vidlink, vsembed_vidsrc, seadex, playimdb — **nasze własne dodatki forka**, „Copyright 2026", zachować).
- Scrapery upstream są **praktycznie Kodi-agnostyczne** (0–1 odwołań `xbmc*`; `cda.py` ma 1, już shimowane) i importują tylko `lib.ff.*`, które mamy → **wpinają się drop-in**.
- Współdzielone pliki z realnym 3-way merge: `resolve_utils.py` (~411 zmienionych linii — głównie ulepszenia resolverów upstream), `source_utils.py` (~226), `sources.py` orkiestrator (~207 — miks: nasze odsprzęganie + ich fixy). `scrape_sources.py`, `debrid.py`, `resolveurl/plugins/**` — **identyczne** (nasze aktualne).
- `lib/sources/__init__.py` różni się 1 linią = **nasz** dodatek `filesize_bytes` (zachować).

Dlatego **Etap C to synchronizacja z upstream**, nie rekonstrukcja od zera — dużo szybciej i pewniej. Harness (Etap B) weryfikuje każdy zsynchronizowany provider.

Kolejność: instrumentacja i harness najpierw (dają dane + weryfikują sync), potem **sync scraperów z upstream** (Etap C), utwardzenie resolve + pobierania, na końcu crash guard. Praca rozbita na osobne, testowalne commity.

---

## Etap A — Widoczność awarii scraperów (instrumentacja) + quick wins

**Pliki:** `plugin.video/plugin.video.fanfilm/lib/ff/sources.py`, `tui/screens/scraping.py`, `tui/trackers.py`, `tui/screens/source_select.py`, `tui/screens/download.py`

### A.1 Structured per-provider report (zabija ciche awarie)
- Nowy dataclass `ProviderReport` (nowy moduł `lib/ff/scrape_report.py`, by nie puchł sources.py):
  `name, status ∈ {pending|ok|empty|error|timeout|cached|cancelled}, n_sources, elapsed, error, traceback`.
- `sources.__init__` (`:295`): `self.provider_reports: dict[str, ProviderReport] = {}`; seed po finalnej liście providerów (`:690`).
- `getMovieSource` (`:1065`) i `getEpisodeSource` (`:1242`): mierz `elapsed` w `finally`; ustaw `status` na cached/ok/empty w odpowiednich ścieżkach; **zamień `except Exception: pass` (`:1237-1238`, `:1464-1465`) na `except Exception as exc:`** → `fflog_exc()` + wypełnij `error/traceback`, `status='error'`. `_with_calling_provider` (`:1045-1063`) dodatkowo wypełnia report (łapie typ wyjątku, nawet gdy wyżej ktoś połknie).
- Timeout (`:996-1002`): dla wciąż żywych wątków `status='timeout'`. `ThreadCanceled` (`:1199`, `:1428`): `status='cancelled'`.
- Test offline `tests/test_scrape_report.py`: stub providera rzucającego w `sources()` → `status=='error'` + tekst błędu; stub zwracający 2 itemy → `status=='ok'`, `n_sources==2`.

### A.2 Quick wins (przy okazji, w tych samych plikach)
- **Dedup robustness:** `sources.py:1205` i `:1433` — `json.dumps(..., default=str)` (nieserializowalna meta nie kasuje całej partii).
- **Bug tytułu odcinka (A→duży wpływ na wyniki):** w `tui/screens/scraping.py` `run_scraping`, gdy `itype=='show'`, ustaw `query['title']/localtitle` z **show item** (`show_item.vtag.getEnglishTvShowTitle() / show_item.title`), lustrzane do `_play()` semantyki. Ten sam fix w `tui/trackers.py:_season_download_worker` (budowa query, ~`:319-331`). Zweryfikować harnessem przed/po — liczba źródeł odcinków per provider ma skoczyć.
- **Usuń hardcoded `fanfilm_tui.log` writes:** `sources.py:2291-2295`, `:2303-2307` (w `resolve_source`) — skasuj bloki `open("fanfilm_tui.log","a")`; info już idzie przez `fflog`. W `tui/trackers.py` (`~:210-428`) zamień surowe `open(...log...)` na `fflog`. (Zostaw `tui/environment.py`, `lib/native/log.py`, `lib/fake/xbmc.py` — to zamierzony sink.)
- **Kodi leftovers:** `sources.py:844` `xbmc.Monitor().abortRequested()+sys.exit()` w pętli czekania → `break` pod `progress_dialog.iscanceled()`. `resolve_source` `:2310-2312` `xbmcgui.Dialog().notification` → usuń (TUI odpowiada za feedback).
- **enter double-fire** w `source_select.py`: `enter` jest i Screen BINDING i triggerem `RowSelected` → ryzyko podwójnego `push_screen(StreamScreen)`. Zostaw jeden tor + guard `if isinstance(self.app.screen, StreamScreen): return`.
- **download.py brak anulowania:** dodaj `BINDINGS=[("escape","cancel_download","Anuluj")]` + flaga `self.cancelled` sprawdzana między próbami w `start_download`.
- **filman:** `lib/sources/pl/filman.py:572-594` już naprawiony (dict lookup) — tylko dołóż test offline (epizody >99: s01e999 vs s01e1155), by zablokować regres.

---

## Etap B — Harness zdrowia providerów (dane do napraw)

**Nowy plik:** `scripts/provider_health.py` (bootstrap jak `tests/conftest.py`: `sys.path` + `import tui.environment` pierwszy, potem restore stdout/stderr).

- **Tytuły kanoniczne** (stałe, nadpisywalne CLI): movie The Dark Knight (tmdb 155), episode Breaking Bad S01E01 (tmdb 1396), anime Sousou no Frieren S01E01 (anilist 154587 / tmdb 209867 — jak w `test_scraper_contract.py`). FFItemy przez `ffinfo.get_item(MediaRef(...))` (jak `scraping.py:70-105`, z atrybutami anime).
- **Tryby:**
  - `--all` (domyślny): pełny orkiestrowany `sf.get_sources(**query, progress_dialog=None, timeout=t)` → czyta `sf.provider_reports` (Etap A). Cache 60-min bypass przez nowy classvar `sources.SKIP_SOURCE_CACHE` (czystsze niż nadużywać `tui.advanced_mode`).
  - `--only PROVIDER`: `sources.DEBUG_SINGLE_PROVIDER = name` (`:290`, `:708-714`, `:740-747` — synchronicznie, bez wątków), pełny traceback verbose.
- **Resolve sampling** `--resolve N` (dom. 0): grupuj `sf.sources` po `provider`, do N per provider `sf.resolve_source(src)` → resolved/None/exception + elapsed. Help ostrzega: realne żądania do hosterów, N małe (1–2).
- **Opcje:** `--timeout`, `--titles movie,episode,anime`, `--json PATH` (maszynowy dump do decyzji o naprawach), `--all-providers` (bypass filtra `provider.*` przez nowy `sources.FORCE_ALL_PROVIDERS`). **Output:** tabela `rich` — `provider | group | status | #sources | time | resolve ok/tried | error`.
- **Pytest wrapper** `tests/test_provider_health.py` `@pytest.mark.network @pytest.mark.slow`: cienki wrapper na jeden tytuł + mały podzbiór, asertuje strukturę raportu (nie sukces providera) — harness nie zgnije.

---

## Etap C — Synchronizacja scraperów z upstream 2026.07.23.1 (data-driven)

Nie rekonstruujemy — **portujemy fixy upstream**, weryfikując harnessem (Etap B) przed/po. Źródło: paczka `plugin.video.fanfilm-2026.07.23.1.zip` z `repository.fanfilm/zips/plugin.video.fanfilm/` (pobrana do scratcha; do implementacji pobrać ponownie / dodać jako referencyjny remote).

### C.1 Zaktualizowane providery (24 pliki DIFF) — port per-plik
`lib/sources/{pl,en,xx}/*.py`. Dla każdego różniącego się pliku: wziąć wersję upstream, przepuścić przez check Kodi-refs (grep `xbmc*` — dla >0 podmienić na nasz shim/`lib.native`, dot. głównie `cda.py`), zweryfikować importy (wszystkie `lib.ff.*` już są), odpalić `provider_health.py --only <name>` przed/po. Priorytet wg ruchu: **filman, cda, animezone, shinden, ekinotv, zaluknijcc, obejrzyj_filmy, rapideo/xt7/tb7, netmirror** (PL) + **vixsrc, videasy, webstreamr, multivid, embed2, goojara, onlyflix, streamimdb** (EN).

### C.2 Nowe providery upstream (11) — dodać selektywnie
`pl/lycoris, pl/maxvod, pl/serialevip`, `en/dulo, en/hdmovix, en/megacloudx, en/nflixtv, en/novahd, en/vaplayer, en/vidcore`, `xx/external`. Zweryfikowano: importują tylko `lib.ff.{cleantitle,requests,log_utils,source_utils}` → drop-in. Dodać, potem `provider_health --only <name>` — zostawić te co realnie dają źródła.

### C.3 Współdzielone resolvery — merge, nie nadpisanie
- `lib/ff/resolve_utils.py` (~411 linii różnicy): najpierw zdiffuj, oddziel nasze zmiany odsprzęgania (jeśli są) od ulepszeń upstream (megacloud/vidcloud, cloudnestra/vsembed z rotacją proxy, swish); zaaplikuj ulepszenia upstream zachowując nasze. Odblokowuje wiele providerów naraz — **priorytet**.
- `lib/ff/source_utils.py` (~226 linii): to samo — zawiera `DEFAULT_UA/FF_UA/append_headers/get_quality` używane przez nowe providery, więc musi być zsynchronizowane zanim C.2 zadziała.
- `lib/sources/__init__.py`: zachować nasz `filesize_bytes`, wziąć resztę upstream jeśli się zmieniła.
- `sources.py` orkiestrator (~207 linii): **osobno i ostrożnie** — miks naszego odsprzęgania (usunięty Kodi `_play`, in-process state) i fixów upstream. 3-way diff, cherry-pick tylko fixy scraperów/resolve, nie ruszać naszej ścieżki TUI. Uwaga: konflikt z instrumentacją z Etapu A — robić po A.
- `scrape_sources.py`, `debrid.py`, `resolveurl/plugins/**`: identyczne z upstream — pominąć.

### C.4 scrape_* gates
`scrape_sources.py:207-218` (12× `True # XXX missing setting`) → `settings.getBool("scrape.<name>", True)` z defaultami w `setup_settings`; wyłączanie martwych rodzin embedów bez edycji kodu.

### C.5 Resztki serwerowo-martwe
Providery gdzie po sync harness dalej daje 0 (host martwy po stronie serwera, nie kod) → napraw resolver by **wykrywał i sygnalizował martwy link** (feeds fallback z Etapu D), zamiast zwracać zdechły URL. To już nie „napraw stronę" tylko „nie udawaj że działa".

Każdy port = mały commit z outputem harnessu przed/po. Iteracyjna pętla aż tabela jest „zielona na tyle na ile serwery pozwalają". **Utrzymanie na przyszłość:** dodać `repository.fanfilm` jako referencyjny remote/skrypt, by kolejne bumpy upstream dało się szybko diffować i portować.

---

## Etap D — Resolve zawsze znajduje działające źródło (auto-fallback)

Fallback należy do `StreamScreen` / `DownloadScreen` (mają worker resolve + UI); `SourceSelectScreen` dostarcza uporządkowaną listę kandydatów (już to robi dla downloadu, `source_select.py:354-358`).

- Nowe ustawienie `resolve.fallback.max_attempts` = `"5"` (default w `FanFilmApp.setup_settings`).
- Pomocnik czysty (testowalny bez Textual): `tui/helpers.py::resolve_first_working(sf, candidates, max_attempts, on_progress, is_cancelled)` — pętla `resolve_source`, pierwsza działająca wygrywa, callback postępu `(i/N): provider…`.
- `source_select.py::action_stream_source`: `candidates = [source] + reszta wg bieżącego sortu` → `StreamScreen(candidates)`.
- `stream.py::StreamScreen.start_streaming` (`:53-66`): zamiast pojedynczego resolve — `resolve_first_working(...)` z widocznym „Rozwiązywanie ({i}/{n}): provider…" i toastem „źródło X nie działa — próbuję następne". All-failed → „Żadne z N źródeł nie działa".
- `download.py::start_download` (pętla już jest, `:57-114`) + `_season_download_worker` (`trackers.py:352-360`): dołóż cap `[:max_attempts]`, widoczny licznik `źródło i/N`, check `self.cancelled`.
- Test offline `tests/test_resolve_fallback.py`: stub `resolve_source` = `[None, None, "http://ok"]` → wybrany trzeci, callbacki odpalone.

---

## Etap E — Utwardzone, szybkie pobieranie (resume/retry + segmenty)

**Architektura:** wydzielić czysty, bezzależnościowy silnik HTTP do nowego modułu; `downloader.py` staje się cienkim orkiestratorem (DB, tracker, semafor, notyfikacje). Ścieżka HLS (`_perform_hls_download` 412–639, yt-dlp `-N 16`) i season worker — bez zmian zachowania.

### E.1 Nowy `lib/ff/http_download.py` (stdlib + requests; bez xbmc*/SQLite)
- `DownloadConfig`: `max_retries=8, backoff_base=1, backoff_cap=30, restart_cap=2, chunk_size=1MiB, segments=4, segment_min_size=32MiB, connect_timeout=10, read_timeout=30, verify_tls=False`.
- `DownloadResult`: `status ∈ {finished|stopped|broken}, bytes_done, total, error, attempts`.
- `HttpDownloadEngine(url, dest, headers, expected_size, progress_cb, cancel_cb, re_resolve_cb, retry_cb, config)`:
  - `_make_session()`: własna `Session` per worker, `HTTPAdapter(pool_maxsize=2)`, nagłówki **skopiowane** z inputu + `Accept-Encoding: identity` (naprawia mutację cudzego dict-a w `getResponse` i pułapkę gzip vs Content-Length).
  - `probe()`: `GET Range: bytes=0-0` → `(supports_ranges, size, content_type)`; odrzuca `text/html`/m3u8 (objaw wygasłego tokenizowanego URL-a).
  - `run()`: odporna pętla single-connection zastępująca `_download_chunks`:
    - 206 → weryfikuj `Content-Range` start==offset i total; 200 przy offset>0 → serwer zignorował Range → truncate+restart (licz `restarts`); 403/404/410/416 → `re_resolve_cb()` raz na cykl (nowy URL → kontynuuj, brak → clean `broken("link expired")`); inne 4xx/5xx → error+backoff.
    - stream `iter_content`: zapis `r+b`+`seek(offset)`; `cancel_cb` co chunk → `stopped`; `progress_cb` ≥1s; na `ConnectionError/ChunkedEncodingError/ReadTimeout/ProtocolError/IncompleteRead/socket.timeout` → `errors_since_progress++`, backoff `min(base*2^n, cap)`, retry; **reset licznika po ≥1MiB nowych bajtów** (długie flaky pobierania przeżywają dowolnie wiele odzysków, ale nie zawieszony serwer); `OSError ENOSPC/EDQUOT` → `broken("disk full")` bez retry.
    - koniec streamu: `expected_size>0 && done>=expected` → `finished` (dokładnie, zamiast `>=0.99*full`); krótki odczyt → error+retry; `expected_size==0` (chunked) → finished, non-resumable.
    - `restarts>restart_cap` → `broken`.
  - `run_segmented()`: gdy `segments>1`, `probe()` wspiera Range, `size>=segment_min_size`:
    - prealokacja `open(dest,"wb")+truncate(size)`; sidecar `dest+".ffdl.json"` `{total, segments:[{start,end,done}]}` atomowo (`os.replace`) co kilka s → resumowalne po crashu.
    - N wątków, każdy własna session + `open(dest,"r+b")+seek`, **ta sama pętla retry/backoff/Range** (`_stream_range(...)` współdzielony z `run()`); koordynator sumuje bajty → `progress_cb` 1/s; `cancel_cb` przez `threading.Event`.
    - dowolny segment wyczerpie retry → anuluj resztę, `broken` (sidecar zostaje). Finished → `getsize==size`, skasuj sidecar.
    - **fallback:** setup segmentów zawodzi (brak Range/truncate) → cicho `run()`.

### E.2 Wpięcie w `downloader.py`
- `_perform_download()` (`:812-897`): zostaw DB insert/semafor/property scaffolding; blok `getResponse+xbmcvfs.File+_download_chunks` (`:842-888`) → `HttpDownloadEngine` z: `progress_cb`→`update(...,"running",...)` (nigdy `"100%"` z nie-terminalnym stanem — łamie księgowanie slotów w season worker), `cancel_cb`→`_should_cancel_download`, `re_resolve_cb`→`_make_re_resolver(title)`, `retry_cb`→`update(..., "retrying", "")`. Mapuj `DownloadResult.status` na istniejące ogony finished/stopped/broken. Usuń martwe `MAX_ERRORS/SLEEP_TIME` i `_download_chunks` (grep: nikt inny nie importuje).
- `getResponse()` (`:213-225`): `headers=dict(headers)` przed dodaniem Range (fix mutacji).
- Nowy `resume_download(title, restart=False)` — TUI-owalny zamiennik pyxbmct `_resume_download`: czyta wiersz `download_manager`, `total=os.path.getsize(dest)` (dysk = źródło prawdy; plik przeniesiony → getsize fail → restart od 0), `doDownload(..., total, blocking=False)`. Guard: odmów gdy `id_downloading` ustawione (live).
- Nowy `recover_stale_downloads()` na starcie: `UPDATE download_manager SET state='stopped' WHERE state IN ('running','queued','retrying')` (po crashu procesu zostają widma). Wołane z `setup_downloader_mocking` / `on_mount`.

### E.3 Re-resolve wygasłych URL-i
- Kolumna `orig_url TEXT` w `download_manager` (`prepareDatabase` `:1374-1401` + guarded `ALTER TABLE`; unpacki używają `*_` → wstecznie zgodne). Przekaż `orig_url` (przed `resolveurl.resolve`) do `insertIntoDb` i `_perform_download`.
- `_make_re_resolver(title)`: gdy 403/wygasło i `resolveurl` dostępne → `resolveurl.resolve(orig_url)`; sukces → `UPDATE ...url=?` + zwróć świeży; else `None` (silnik kończy clean `broken`, a zapisany `orig_url` pozwala wznowić nawet dni później). Pełna re-resolucja przez `lib.ff.sources` poza zakresem (DB nie trzyma zapytania scrapera; import cycle) — nota na przyszłość.

### E.4 Unifikacja SQLite/tracker + interaktywny `DownloadsScreen`
- `tui/trackers.py::setup_downloader_mocking`: przechwyć `_orig_db_update = downloader.MyAddon.update` **przed** patchem; `custom_dl_update` najpierw woła `_orig_db_update(...)` (połyka wyjątki DB) potem `dl_tracker.update(...)` — DB znów żyje (dziś zamrożona na „queued"). Season worker bez zmian (`retrying` trzyma wpis w `active_downloads`).
- `tui/screens/downloads.py`: przepisz na interaktywny — merge SQLite (`SELECT ... FROM download_manager`) + `dl_tracker.get_active_downloads()` (ETA z `get_eta_for`). BINDINGS: `s` wznów (broken/stopped → `resume_download` w wątku), `shift+r` od nowa (`restart=True`), `c` anuluj (active → `Window(10000).setProperty(id_downloading,"break")` jak `_stop_download`), `d` usuń (modal potwierdzenia → `remove` + kasacja pliku częściowego + sidecar). Klucz wiersza = filename; refresh 1s.

### E.5 Ustawienia
- `resources/settings.xml` (koło `download.max_concurrent` `:2983`, nowe label ID wg wzoru): `download.retry_count`=8, `download.segments`=**4** (1 wyłącza segmentację). Reszta (backoff, restart_cap, segment_min_size) jako stałe modułu. Czytane w `_perform_download` przy budowie `DownloadConfig` (try/except defaults jak `get_download_semaphore`).

### E.6 Testy `tests/test_http_download.py`
Lokalny `ThreadingHTTPServer` (bez nowych zależności, bez markera `network`), „flaky file server": honoruje/ignoruje Range, zrywa po K bajtach, 403 po 1. żądaniu, brak Content-Length, gzip. Przypadki: drop×3→finished+hash OK+rosnące offsety Range; permanent→broken po `max_retries` (backoff→0 monkeypatch); ignore-Range→truncate+restart→broken po `restart_cap`; 403+`re_resolve_cb`→finished / None→broken; segmented finished+sidecar skasowany, kill mid→sidecar zostaje→drugi run wznawia; ENOSPC→broken 1 próba; cancel→stopped+plik częściowy; gzip→identity wymuszone. Plus integracyjny `resume_download()` na tmp SQLite (transitions queued→running→finished).

---

## Etap F — Globalny crash guard (Textual 8.2.7)

Zweryfikowane w venv: `App._handle_exception` (`app.py:3263`) zawsze wychodzi; woła się z message-pump i failed workerów (`worker.py:384`) → override w `FanFilmApp` to jedyny choke point.

- `tui/app.py::FanFilmApp._handle_exception(self, error)`: log tracebacku przez `fflog`; rate-limit (`deque` — >5 crashy/30s → `super()._handle_exception` realny exit, unika pętli); inaczej `self.notify("Błąd wewnętrzny: … — szczegóły w logu", severity="error")` + połknij. Opcjonalnie: pop wadliwego ekranu.
- Raw wątki (mpv monitor, `workers.Thread` providerów, season worker): `threading.excepthook` w `tui/environment.py` → fflog (nie stderr, który psuje ekran TUI). `sys.excepthook` w `fanfilm_tui.py` → fflog + best-effort print.
- Test `tests/test_crash_guard.py` (Textual `run_test()`/Pilot): akcja rzuca → app żyje + notyfikacja; 6 szybkich błędów → exit path.

---

## Kolejność i rozmiar

| # | Etap | Kluczowe pliki | Rozmiar |
|---|------|----------------|---------|
| A | Instrumentacja + quick wins (dedup, title-swap, log-writes, enter double-fire, download cancel) | sources.py, scraping.py, trackers.py, source_select.py, download.py, +scrape_report.py | M |
| B | Harness zdrowia | scripts/provider_health.py, tests/test_provider_health.py | M |
| C | Sync scraperów z upstream 2026.07.23.1 (24 DIFF + 11 nowych + resolve_utils/source_utils merge) | lib/sources/**, lib/ff/resolve_utils.py, lib/ff/source_utils.py, sources.py | L (rozłożone) |
| D | Resolve auto-fallback | stream.py, download.py, source_select.py, helpers.py | M |
| E | Utwardzone+szybkie pobieranie | http_download.py (new), downloader.py, trackers.py, downloads.py, settings.xml | L |
| F | Crash guard | app.py, environment.py, fanfilm_tui.py | S |

Etapy A, E, F są niezależne i mogą iść równolegle po A; B→C to pętla danych sterująca naprawami; D zależy od A (report) ale nie od C.

## Weryfikacja

**Offline** (`pytest tests/ -m "not network"` musi zostać zielone):
- nowe: `test_scrape_report.py`, `test_resolve_fallback.py`, `test_crash_guard.py`, `test_http_download.py`, filman `_find_in_episodes` (>99 epizodów), dedup z nieserializowalną meta.

**Live** (ręcznie, po kolei):
1. `python scripts/provider_health.py --all --resolve 1` — tabela renderuje; porównaj liczby źródeł odcinków przed/po fixie tytułu (Etap A.2) — oczekiwany skok dla filman/ekinotv/zaluknijcc.
2. Po każdym porcie providera (Etap C): `--only <provider>` przed/po pokazuje wzrost źródeł + udany resolve; nowe providery upstream faktycznie coś zwracają.
3. TUI: scrape The Dark Knight → SourceSelect → `s` pokazuje raport (czerwone wiersze dla błędów); wymuś martwe źródło → obserwuj „próbuję następne (2/5)" i odtworzenie z kolejnego.
4. Pobieranie: duży plik w TUI, wyłącz Wi-Fi na 20s, włącz — stan `retrying`, potem wznowienie od offsetu (log „Postęp" nie resetuje bajtów). Ubij app w trakcie, uruchom, `s` na wierszu → wznawia z dysku.
5. Szybkość: ten sam plik `download.segments=1` vs `4` na hoście dławiącym połączenie — porównaj MB/s; `ffprobe` finalnego pliku (grywalny, poprawny czas).
6. Regres HLS: jedno pobranie m3u8 + season download 2 odcinków (`max_concurrent=1`) — kolejka schodzi, `escape` anuluje.
7. Crash guard: akcja rzucająca (lub test Pilot) → toast, app żyje; traceback w fflog, nic na terminalu.
