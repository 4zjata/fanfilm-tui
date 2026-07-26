# Scraping i Resolve — jak powstają i rozwiązują się źródła

> Deep-dive. Wymaga kontekstu z [`README.md`](README.md) (dwie warstwy, FFItem, bootstrap).
> Serce projektu: `lib/ff/sources.py` (orkiestrator, ~2600 linii) + `lib/sources/{pl,en,xx}/*.py`.

---

## 1. Rejestr providerów

`lib/sources/__init__.py`:
- `scan_source_modules(ffitem)` skanuje `lib/sources/{pl,en,xx}/*.py` i zwraca listę `SourceModule`.
- Moduł rejestruje się jednym z dwóch sposobów:
  - klasa o nazwie `source` (albo dziedzicząca po `Provider`) na poziomie modułu, LUB
  - funkcja `register(sources: list[SourceModule], group: str)` (gdy plik ma kilka serwisów,
    np. `obejrzyj_filmy.py` rejestruje ObejrzyjTo/FilmyOnlineCc/PremiumsmartEu).
- `SourceModule(name, provider, group)` — `name` to identyfikator providera (np. `'filman'`),
  `group` to `'pl'|'en'|'xx'`.
- `Provider` (baza) daje m.in. atrybuty klasowe: `priority` (kolejność), `language` (lista, np. `['pl']`),
  opcjonalnie `genre_filter`. Provider dostaje `self.ffitem` ustawiane przez orkiestrator.

## 2. Kontrakt providera (metody)

Provider implementuje podzbiór:

```python
def movie(self, imdb, title, localtitle, aliases, year) -> str | list | None
def tvshow(self, imdb, tvdb, tvshowtitle, localtvshowtitle, aliases, year) -> str | None
def episode(self, url, imdb, tvdb, title, premiered, season, episode) -> str | None
def sources(self, url, hostDict, hostprDict, from_cache=False) -> list[SourceItem]
def resolve(self, url, **kw) -> str | None
```

Przepływ dla **filmu**: `movie()` zwraca „uchwyt" (URL strony / id) → `sources(uchwyt)` zwraca listę źródeł.
Dla **odcinka**: `tvshow()` → uchwyt serialu → `episode(uchwyt, ...)` → uchwyt odcinka → `sources()`.

`SourceItem` to `dict` (TypedDict w `lib/sources/__init__.py`) z kluczami m.in.:
`url`, `quality` (`'1080p'`/`'4K'`/`'HD'`/`'SD'`...), `language` (`'pl'`/`'en'`/`'multi'`/`''`),
`source`/`hosting` (nazwa hosta), `direct` (bool — czy URL jest już grywalny, pomija resolveurl),
`debridonly` (bool), `debrid` (nazwa serwisu debrid lub `''`), `info`/`info2`, `filename`, `premium`.

> **`resolve()` bywa pass-through** (`return url`). Wtedy „prawdziwe" rozwiązywanie robi centralnie
> `resolve_source` przez resolveurl/debrid (patrz §5). Część providerów robi w `resolve()` własną
> robotę (odszyfrowanie tokenu, zapytanie API — np. vidlink, megacloud).

## 3. Orkiestrator: `sources.get_sources()`

Wejście: `get_sources(**query)` → `_get_sources(...)`. `query` (budowane w `tui/screens/scraping.py`):
`title, localtitle, originalname, year, imdb, tmdb, season, episode, tvshowtitle, premiered, ffitem`.

Kroki `_get_sources`:
1. **Filtr providerów** (`self.source_mods` z `getConstants`):
   - `is_enabled_by_rules()`, ustawienie `provider.<name>` (włączone przez usera),
   - obecność `movie()` (film) lub `tvshow()` (serial), filtr gatunku, **filtr języka** (`provider.language ∩ getLanguage()`),
   - sort po `provider.priority`.
2. **Seed raportów:** `self.provider_reports = {name: ProviderReport(name) for ...}` (patrz §4).
3. **Wątki:** 1 `workers.Thread` na provider, cel `getMovieSource`/`getEpisodeSource`.
   Deadline = `start + settings.getInt("scrapers.timeout.1")`.
4. **Pętla oczekiwania:** aktualizuje `progress_dialog`; przerwanie przez `progress_dialog.iscanceled()`.
5. **Sprzątanie:** żywe po deadline → `th.stop()` (kooperacyjne — honorowane tam, gdzie kod woła
   `check_thread_cancel()`, m.in. `ff.requests`, `ff.cache`) + `ProviderReport(status='timeout')`.
6. `self.sourcesFilter(ffitem)` — dedup/filtr/sort/etykiety (§6) → `return self.sources`.

`getMovieSource`/`getEpisodeSource` (per provider, w wątku):
- Cache wyników (tabele SQLite `rel_src`/`rel_url`, świeżość 60 min) — chyba że `DEBUG_SINGLE_PROVIDER`,
  `tui.advanced_mode`, albo `sources.SKIP_SOURCE_CACHE`.
- Woła `provider.movie()/tvshow()+episode()` przez `with self._with_calling_provider(call):`
  (loguje wyjątek + zapisuje błąd do raportu), potem `provider.sources()`.
- Dedup w obrębie providera: `json.dumps(src, sort_keys=True, default=str)` (default=str chroni przed
  niesserializowalną meta).
- Wynik → `Source.from_provider_dict(...)` → `self.sources.extend(...)`; zapis `ProviderReport`.

## 4. ProviderReport (instrumentacja — nie ma cichych awarii)

`lib/ff/scrape_report.py`: `@dataclass ProviderReport(name, status, n_sources, elapsed, error, traceback)`.
`status ∈ {pending, ok, empty, error, timeout, cached, cancelled}`.
Wypełniane przez `sources._record_provider(...)` w kluczowych punktach `getMovieSource/getEpisodeSource`.
**Po scrapie czytaj `sf.provider_reports`** żeby wiedzieć, co się stało z każdym providerem
(to zastąpiło stare `except Exception: pass`). TUI pokazuje to w `ScraperStatusScreen`.

## 5. Rozwiązywanie: `sources.resolve_source(item)`

```
resolve_source(item):
  url = provider.resolve(item.url)          # provider-owned (często pass-through)
  if url is None: raise DeadLink            # → None + toast wyżej
  for part in url.split(" , "):             # obsługa stack:// / multi-part
     if part.startswith("plugin://"): keep
     elif item.debrid: part = debrid.resolver(part, d)      # premium debrid
     elif not item.direct:
         hmf = resolveurl.HostedMediaFile(part)
         if hmf.valid_url(): part = hmf.resolve()           # ~100 resolverów hostingów (lib/3rd)
  # m3u8 → ping żywotności (client.request(output="geturl", timeout=20)) gdy brak nagłówków
  return url  # albo None przy DeadLink/wyjątku
```

- **`resolveurl`** (`lib/3rd/resolveurl/`) rozwiązuje setki hostów (voe, filemoon, doodstream...).
  Jeśli `valid_url()` = False (host nieznany), URL przechodzi bez zmian — dlatego bezpośrednie mp4
  (np. z vidlink) zwracają się same.
- **debrid** (`lib/ff/debrid.py`) — cienka nakładka na uniwersalne resolvery resolveurl
  (realdebrid/alldebrid/premiumize...). `debrid.status()` mówi, czy jakiś jest zalogowany.
- **Auto-fallback** (warstwa TUI, `tui/helpers.py::resolve_first_working`): próbuje kolejnych
  źródeł z listy aż któreś się rozwiąże (martwy link → następne źródło). Cap: `resolve.fallback.max_attempts`.
  To kluczowe — pojedyncze źródło często jest martwe, ale drugie/trzecie działa.

## 6. Filtrowanie/sortowanie/etykiety: `sources.sourcesFilter()`

Duża metoda robiąca: globalny dedup `(provider, url)`, filtr wyłączonych hostów, reguł
`const.sources.rules`, słów-wykluczeń, zakresu jakości `hosts.quality.min/max`, CAM, rozmiaru
`source.size.min/max`, języka `source.sound.lang`, kodeków (HDR/DV/AV1/HEVC/3D). Sort: po providerze /
hostingu / rozmiarze / własnej 4-kluczowej kolejności (`hosts.sort`), z pinowaniem
download/library/plex/jellyfin i „on-account" na górę. Buduje kolorowaną etykietę (Kodi-markup) per źródło,
parsuje nazwę pliku przez `PTN.parse`. Limit 2000 pozycji.

`tui/helpers.py::rate_source(source)` — heurystyka punktowa używana przez TUI do sortowania listy
(jakość, seedy dla torrentów, rozmiar). To po tym sortuje `SourceSelectScreen`.

## 7. Gating — czemu provider zwraca 0 (diagnostyka)

1. **Wyłączony** — `provider.<name>` = false (albo odfiltrowany językowo). W harnessie użyj `--all-providers`.
2. **Cloudflare 403** — brak `*.cookies_cf`/`*.user_agent`. Hosty: cda-hd, zaluknij, obejrzyj/filmyonline,
   vidlink, cdahd, megacloud, netmirror. Rozwiązanie: userscript (README §7).
3. **Konto** — brak `*.username`/`*.password`. Providery: filman, cda, shinden, tb7_xt7, rapideo.
   (`filman.is_logged_in()` bez credków → „login: no credentials" → 0.)
4. **Serwer/geo** — host martwy lub blokuje IP; nawet najnowszy kod nic nie znajdzie.
5. **Brak tytułu** — serwis po prostu nie ma danej pozycji (normalne dla anime-only przy filmie itp.).

Rozróżnianie: `ProviderReport.status` (`error` = kod/wyjątek; `empty` = zapytał, 0 wyników;
`timeout` = nie zdążył). Do głębokiej diagnozy: `sources.DEBUG_SINGLE_PROVIDER = '<name>'` (synchronicznie,
bez wątków) i wywołaj `get_sources` — albo `scripts/provider_health.py --only <name>`.

## 8. Przydatne classvary `sources` (do audytu/debugowania)

```python
sources.DEBUG_SINGLE_PROVIDER = 'filman'   # tylko ten provider, synchronicznie, pełny traceback
sources.SKIP_SOURCE_CACHE = True           # omiń 60-min cache wyników (rel_src/rel_url)
sources.FORCE_ALL_PROVIDERS = True         # zignoruj filtr provider.* i języka (testuj wszystkich)
```
Harness (`scripts/provider_health.py`) ustawia je i **przywraca** w `finally` (nie zostawiaj ich zmienionych).

## 9. Shared resolvery i embed-extractory

- `lib/ff/resolve_utils.py` — **skonsolidowane** resolvery: megacloud/vidcloud, cloudnestra/vsembed
  (z rotacją proxy), swish/lookmovie, `build_isa_url` (ISA/HLS), `build_drmff` (DASH+Widevine).
  > Uwaga: upstream trzyma je w `lib/resolvers/cloudnestra.py`/`swish.py` — u nas są tu. Przy syncu
  > providera popraw import `from lib.resolvers.X import ...` → `from lib.ff.resolve_utils import ...`.
- `lib/ff/scrape_sources.py` — legacy embed-extractory (część oznaczona jako martwe/„Blocked");
  bramki `scrape_*` na górze (historycznie z ustawień).
- `lib/ff/source_utils.py` — helpery scraperów: `get_quality`, `append_headers`, `FF_UA`/`DEFAULT_UA`,
  `setting_cookie` (czyta `*.cookies_cf`), `is_anime`, `format_episode_key`, `convert_size`,
  `sources_with_links`, `parse_wrzucaj_sources`/`wrzucaj_embed_sources` (współdzielony parser wrzucaj).

## 10. Nasze providery spoza upstream (nie nadpisuj z upstreamu!)

`torrentio`, `torrentio_anime`, `seadex`, `vidlink`, `vsembed_vidsrc`, `playimdb` — dodane w forku TUI
(nagłówek „Copyright 2026"). Przy synchronizacji z upstream **zostają** (upstream ich nie ma).
