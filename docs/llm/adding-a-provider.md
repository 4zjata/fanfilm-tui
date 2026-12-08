# Dodawanie nowego providera (scrapera) — playbook

> **Kiedy używać:** user daje link do serwisu i mówi „chcę to źródło w FanFilm".
> Ten plik + [`scraping-and-resolve.md`](scraping-and-resolve.md) wystarczą, żeby napisać providera
> od zera. Nie musisz czytać całego kodu — czytaj wskazane pliki-wzorce.
>
> **Dwa różne zadania** (nie myl):
> - **Provider** (§1–9) — znajduje źródła dla tytułu (scraper serwisu).
> - **Resolver hosta** (§10) — zamienia embed konkretnego hosta na grywalny m3u8/mp4 (plugin resolveurl).
>   Objaw, że go brakuje: `mpv: [ytdl_hook] Unsupported URL: https://<host>/e/<id>`.
>
> **Złota zasada:** znajdź istniejącego providera o podobnym typie serwisu i **skopiuj wzorzec**.
> Nie wymyślaj od nowa. Tabela wzorców w §2.

---

## 0. Zanim napiszesz kod — rozpoznaj serwis (recon)

Ustal **jak serwis oddaje wideo**. Otwórz DevTools/Network w przeglądarce (albo pobierz stronę
`requests`-em / Playwrightem) i odpowiedz na 4 pytania:

1. **Jak wyszukać tytuł?**
   - (A) Serwis przyjmuje **TMDB/IMDB id** wprost (endpoint typu `/api/.../{tmdb_id}`)? → najlepsze, deterministyczne.
   - (B) Trzeba **szukać po tytule** i dopasować po roku/aliasach? → użyj `source_utils.search_queries()` + `cleantitle`.

2. **Skąd bierze się lista wideo (źródeł)?**
   - (A) **JSON API** (endpoint zwraca listę linków/jakości) → najłatwiej (wzorzec: `obejrzyj_filmy`).
   - (B) **HTML** z `<iframe>`/`<a>` do playerów/embedów → parsuj HTML (regex / `dom_parser`).

3. **Czym jest końcowy link (url w SourceItem)?**
   - (A) **Embed znanego hosta** (voe.sx, filemoon, doodstream, streamtape...) → zwróć URL embeda,
     `direct=False`; **resolveurl** go rozwiąże automatycznie (nie piszesz własnego resolve). Sprawdź czy
     host jest wspierany: `lib/3rd/resolveurl/plugins/`.
   - (B) **Bezpośredni plik** `.mp4`/`.m3u8` (czasem z API playera) → zwróć go; jeśli wymaga nagłówków,
     dołącz `|User-Agent=...&Referer=...`. Dla HLS użyj `build_isa_url` (wzorzec: `vidlink`, `vixsrc`).
   - (C) **Magnet/torrent** → `direct=True` lub własna obsługa (wzorzec: `torrentio`).

4. **Czy jest gating?**
   - **Cloudflare** (403/„Just a moment") → potrzebny `cf_clearance` cookie → §6 (userscript).
   - **Logowanie** (konto) → `settings.getString('<name>.username/password')` → §6.
   - Żaden → najprościej.

Zapisz odpowiedzi — one wybierają wzorzec (§2) i wypełniają szkielet (§3).

---

## 1. Grupa i nazwa pliku

- Plik: `plugin.video/plugin.video.fanfilm/lib/sources/<grupa>/<nazwa>.py`.
- Grupa: **`pl`** (serwis polski / z polskim audio), **`en`** (angielski/międzynarodowy),
  **`xx`** (platformy/osobiste: Plex, Jellyfin, IPTV, archive.org).
- `nazwa` = identyfikator providera (np. `nowyserwis`) — pojawi się w ustawieniach jako `provider.nowyserwis`.

## 2. Tabela wzorców — skopiuj właściwego providera

| Twój serwis | Skopiuj wzorzec | Dlaczego |
|---|---|---|
| **JSON API**, szuka po tytule, embedy znanych hostów | `lib/sources/pl/obejrzyj_filmy.py` | czysty klient API + `sources_with_links` + pass-through resolve |
| **JSON API playera**, zwraca m3u8/mp4, custom resolve | `lib/sources/en/vidlink.py` | `resolve()` woła API, buduje URL (`build_isa_url` / mp4+nagłówki) |
| **Przyjmuje TMDB id**, prosty player | `lib/sources/en/vixsrc.py` | dopasowanie po tmdb, `build_isa_url` |
| **HTML z iframe** do znanych hostów | `lib/sources/en/embed2.py`, `lib/sources/pl/zaluknijcc.py` | parsowanie HTML → embed URL → resolveurl |
| **Za Cloudflare** (cookie) | `lib/sources/pl/zaluknijcc.py` (używa `setting_cookie`) | odczyt `*.cookies_cf` + `*.user_agent` |
| **Wymaga konta** (login) | `lib/sources/pl/filman.py` | `username/password`, sesja, `is_logged_in()` |
| **Torrenty (magnet)** | `lib/sources/en/torrentio.py` | Stremio API, `direct`, seedy |
| **Anime** (MAL/AniList) | `lib/sources/pl/docchi.py`, `lib/sources/en/seadex.py` | `source_utils.is_anime`, dopasowanie po anilist/mal |
| **Serwer osobisty** (Plex/Jellyfin/IPTV) | `lib/sources/xx/plex.py`, `xx/jellyfin.py` | konfiguracja z ustawień, `direct=True` |

## 3. Szkielet providera (skopiuj i wypełnij)

Wariant „klasa `source`" (jeden serwis). Dla kilku serwisów w pliku użyj `register()` — patrz
`obejrzyj_filmy.py`.

```python
# -*- coding: utf-8 -*-
"""
FanFilm - źródło: nowyserwis.com
Copyright (C) 2026 :)
"""
from __future__ import annotations
from typing import ClassVar, List, Optional, TYPE_CHECKING
import re

from lib.ff import requests                      # nakładka z cache/sesją (NIE stdlib requests)
from lib.ff.log_utils import fflog, fflog_exc
from lib.ff.source_utils import DEFAULT_UA, get_quality, sources_with_links, setting_cookie
from lib.sources import Provider                 # baza (opcjonalnie; można też zwykłą klasę `source`)

if TYPE_CHECKING:
    from lib.ff.item import FFItem
    from lib.ff.sources import SourceItem
    from lib.sources import SourceTitleAlias


class source(Provider):                          # nazwa MUSI być `source` (autorejestracja)
    priority: ClassVar[int] = 1                  # niższy = wcześniej
    language: ClassVar[List[str]] = ['en']       # ['pl'] / ['en'] / ['pl','en']
    URL: ClassVar[str] = 'https://nowyserwis.com/'

    def __init__(self) -> None:
        self._session: Optional[requests.Session] = None

    @property
    def session(self) -> requests.Session:
        if self._session is None:
            self._session = requests.Session()
            # jeśli Cloudflare: UA MUSI pasować do zapisanego cf_clearance:
            #   from lib.ff.settings import settings
            #   ua = settings.getString('nowyserwis.user_agent').strip(' "\'') or DEFAULT_UA
            ua = DEFAULT_UA
            self._session.headers.update({'User-Agent': ua, 'Referer': self.URL})
            # jeśli Cloudflare:
            # cf = setting_cookie(setting_name='nowyserwis.cookies_cf', cookie_name='cf_clearance')
            # if cf: self._session.cookies.set('cf_clearance', cf)
        return self._session

    # --- WYSZUKANIE ---
    @fflog_exc                                   # łapie wyjątki → None + log (provider nie crashuje)
    def movie(self, imdb, title, localtitle, aliases, year) -> Optional[str]:
        # self.ffitem jest ustawione przez orkiestrator; masz self.ffitem.ids, .getVideoInfoTag()
        tmdb = self.ffitem.ids.get('tmdb')
        # (A) po id:   handle = f"{self.URL}api/movie/{tmdb}"
        # (B) po tytule: szukaj i dopasuj po roku/aliasach (patrz obejrzyj_filmy._obtain_media)
        handle = ...                             # „uchwyt" przekazywany do sources()
        return handle or None

    def tvshow(self, imdb, tvdb, tvshowtitle, localtvshowtitle, aliases, year) -> Optional[str]:
        return '_'                               # jeśli szukasz odcinka bez osobnego kroku serialu

    @fflog_exc
    def episode(self, url, imdb, tvdb, title, premiered, season, episode) -> Optional[str]:
        # zbuduj uchwyt odcinka; użyj self.ffitem.show_item dla danych serialu
        return ...

    # --- LISTA ŹRÓDEŁ ---
    def sources(self, url, hostDict, hostprDict, from_cache=False) -> 'List[SourceItem]':
        if not url:
            return []
        items: list = []
        # pobierz stronę/API dla `url`, wyciągnij linki:
        # for link, q, lang in ...:
        #     items.append({
        #         'source': 'voe',            # nazwa hosta (do etykiety/sortowania)
        #         'quality': get_quality(q),  # '1080p'/'720p'/'4K'/'HD'/'SD'
        #         'language': lang,           # 'pl'/'en'/'multi'/''
        #         'url': link,                # embed znanego hosta LUB bezpośredni plik
        #         'direct': False,            # False → resolveurl spróbuje rozwiązać
        #         'debridonly': False,
        #         'info': '',                 # np. 'lektor'/'napisy'
        #     })
        return list(sources_with_links(items))   # odsiewa puste/zepsute url

    # --- ROZWIĄZANIE (opcjonalne) ---
    def resolve(self, url, **kw) -> Optional[str]:
        return url                               # pass-through: resolveurl/central resolve zrobi resztę
        # Custom (gdy własne API/token): patrz vidlink.resolve — zwróć m3u8/mp4 (z |nagłówkami)
```

## 4. Decyzje w `sources()` — co wpisać w `url`/`direct`

- **Embed znanego hosta** (host jest w `lib/3rd/resolveurl/plugins/`): `url=<embed>`, `direct=False`.
  Nie pisz `resolve()` — zostaw pass-through.
- **Bezpośredni `.mp4`/`.m3u8`**: `url=<link>`, `direct=False` (resolveurl nie ruszy nieznanego hosta,
  URL przejdzie) LUB `direct=True` (gdy pewny, że gotowy). Nagłówki: `url = f"{link}|User-Agent={quote_plus(ua)}&Referer={quote_plus(ref)}"`.
- **HLS wymagające ISA/nagłówków**: w `resolve()` użyj `build_isa_url(playlist, referer=, origin=, ua=, cookie=)`
  (wzorzec: `vidlink`, `vixsrc`).
- **Player z tokenem/szyfrowaniem** (API zwraca linki po odszyfrowaniu): rób to w `resolve()`, nie w `sources()`
  — `sources()` powinno oddać tani „uchwyt", a `resolve()` woła API dopiero dla wybranego źródła
  (wzorzec: `vidlink` koduje `api_part` w url, rozszyfrowuje w resolve).

## 5. Dopasowanie tytułu (gdy szukasz po nazwie)

Nie porównuj surowych stringów. Użyj:
- `from lib.ff import cleantitle` → `cleantitle.get(title)` / `get_simple(title)` (normalizacja).
- `source_utils.search_queries(title, localtitle)` / `search_queries_extended` — warianty zapytań.
- `source_utils.build_alias_list(title, localtitle, aliases, year)` — lista tytułów do dopasowania.
- Filtruj po **roku** (±1) i po `tmdb_id`/`imdb_id` jeśli API je zwraca (najpewniejsze).
- Anime: `source_utils.is_anime(self.ffitem)`, dopasowanie po `self.ffitem.anilist_id`/`.mal_id`
  i `absolute_episode_number()` (wzorzec: `filman._find_in_episodes`, `docchi`).

## 6. Gating: Cloudflare i konta

**Cloudflare (cookie):**
1. W providerze czytaj: `setting_cookie(setting_name='nowyserwis.cookies_cf', cookie_name='cf_clearance')`
   i `settings.getString('nowyserwis.user_agent')` (UA MUSI pasować do cookie).
2. Zarejestruj host w mapie `const.tune.service.web_server.cookies` (`plugin.video/.../const.py`, ~1527):
   ```python
   'nowyserwis.com': {'cf_clearance': 'nowyserwis.cookies_cf', ':user_agent': 'nowyserwis.user_agent'},
   ```
3. Dodaj host do `@match` w `web/mod/fanfilm.user.js` (żeby userscript łapał tam cookie).
   Mechanizm: user instaluje skrypt z lokalnej strony (token profilu), przechodzi CF
   w przeglądarce → userscript POST-uje cookie na :8663 z Bearer → `settings.set`.
   (Szczegóły: [`../cloudflare_bypass_guide.md`](../cloudflare_bypass_guide.md).)

**Konto (login/hasło):**
- Czytaj `settings.getString('nowyserwis.username'/'nowyserwis.password')`; loguj w `session`/`init`;
  zwracaj 0 źródeł gdy brak credków (wzorzec: `filman.is_logged_in()`).

**Ustawienia:** dodaj klucze w `resources/settings.xml` (przy innych `provider.*`/`*.cookies_cf`).
Domyślne `provider.<name>=true` jest zwykle nadawane automatem; jeśli chcesz domyślnie wyłączony —
ustaw w `settings.xml`/`tui/app.py::setup_settings`.

## 7. Testy i weryfikacja (obowiązkowe)

1. **Import + kontrakt** (offline): powinien przejść `tests/test_provider_framework.py` (skanuje wszystkich).
   ```
   .venv/bin/python -c "import tui.environment, sys; sys.stderr=sys.__stderr__; \
     from lib.sources.<grupa>.<nazwa> import source; s=source(); \
     assert hasattr(s,'sources') and hasattr(s,'resolve'); sys.stderr.write('OK\n')"
   ```
2. **Na żywo** (sieć): 
   ```
   .venv/bin/python scripts/provider_health.py --only <nazwa> --all-providers --titles movie --resolve 1
   ```
   Chcesz `status=ok`, `#src>0`, a `resolve` >0/1 (choć 0/1 bywa OK — martwy pierwszy link,
   fallback z Etapu D spróbuje następny). Dla serialu/anime dodaj `--titles episode,anime`.
3. **Jeśli pusto** — zdiagnozuj wg [`scraping-and-resolve.md`](scraping-and-resolve.md) §7
   (CF? konto? zły dopasowany tytuł? serwer martwy?). Użyj `sources.DEBUG_SINGLE_PROVIDER` + własny
   plik logu (pamiętaj o pułapce stdout — README §3).
4. **Sprawdź co produkuje** — wypisz `url`/`source`/`quality` pierwszych źródeł i ręcznie sprawdź,
   czy link jest osiągalny (HTTP 200/206) i czy resolveurl go zna.

## 8. Checklist (odhacz przed „gotowe")

- [ ] Plik w `lib/sources/<grupa>/<nazwa>.py`, klasa `source` (lub `register()`).
- [ ] `movie()` i/lub `tvshow()`+`episode()` zwracają uchwyt; `sources()` zwraca `SourceItem` z `url`+`quality`.
- [ ] `url` jest embedem znanego hosta (resolveurl) LUB bezpośrednim plikiem (+nagłówki); `direct` ustawione poprawnie.
- [ ] `resolve()` = pass-through, chyba że serwis wymaga custom (API/token) → wtedy zwraca grywalny URL.
- [ ] Importy z `lib.ff.*`/`lib.resolvers.*` działają przez bootstrap natywny.
- [ ] `@fflog_exc` na metodach sieciowych (provider nie może crashować orkiestratora).
- [ ] CF? → `setting_cookie` + wpis w `const.web_server.cookies` + `@match` w userscripcie.
- [ ] Konto? → `username/password` z ustawień + klucze w `settings.xml`.
- [ ] `provider_health.py --only <nazwa>` pokazuje źródła; ręczna weryfikacja linku.
- [ ] `.venv/bin/python -m pytest tests/ -m "not network"` dalej zielone.

## 9. Antywzorce (częste błędy)

- ❌ `import requests` (stdlib) — używaj `from lib.ff import requests` (cache/sesja/cancel).
- ❌ Surowe `print()`/zapis do `fanfilm_tui.log` — używaj `fflog`.
- ❌ `KeyError` na `item['quality']` — używaj `item.get('quality') or '1080p'` (inaczej gubisz całą partię).
- ❌ Ciężka praca (odszyfrowanie/API playera) w `sources()` dla KAŻDEGO źródła — rób to w `resolve()`
  tylko dla wybranego.
- ❌ Dopasowanie po surowym tytule — użyj `cleantitle` + rok + id.
- ❌ Zwracanie martwych/niepełnych URL bez `://` — `sources_with_links()` je odsieje, ale lepiej nie generować.
- Zachowuj aktualne importy `lib.resolvers.*` z upstream; są dostępne także w TUI.

---

## 10. Dodanie resolvera hosta (plugin resolveurl)

To **inny przypadek** niż provider. Provider znajduje źródła; **resolver** zamienia link embeda
konkretnego hosta na grywalny strumień (m3u8/mp4). Potrzebujesz go, gdy provider zwraca embed hosta,
którego **resolveurl nie zna** — wtedy surowy URL leci do mpv i dostajesz:

```
[ytdl_hook] ERROR: Unsupported URL: https://<host>/e/<id>
Failed to recognize file format.
```

### Jak to jest spięte
`resolve_source` (`lib/ff/sources.py`) po `provider.resolve()` (często pass-through) woła dla źródeł
nie-`direct`: `resolveurl.HostedMediaFile(url).resolve()`. Jeśli **żaden plugin nie pasuje** →
`valid_url()==False` → URL przechodzi bez zmian → player go nie rozumie. Dodanie pluginu do
`lib/3rd/resolveurl/plugins/` sprawia, że host rozwiązuje się **dla każdego providera** (auto-discovery
skanuje katalog — nic nie trzeba rejestrować).

### Recon: skąd player bierze strumień
Pobierz stronę embeda i znajdź URL strumienia. Typowe warianty:
- **Bezpośrednio w HTML/JS** (m3u8/mp4 w `sources:[...]`, `file:"..."`) → regex.
- **Payload Next.js (RSC)** — `self.__next_f.push([1,"...\"src\":\"/hls/<id>/master.m3u8\"..."])`
  (przykład: **vidneo**). Ścieżka bywa escapowana — szukaj wprost wzorca ścieżki.
- **Spakowany JS** (`eval(function(p,a,c,k,e,d)...)` / JuicyCodes) → rozpakuj (`helpers.unpack` w resolveurl).
- **API playera** (`/api/.../getSources?id=...`, często megacloud/vidcloud clone, zaszyfrowane) →
  odwzoruj żądanie; wzorzec deszyfrowania: `resolve_utils.resolve_megacloud`, plugin `abyss.py`.
- Gdy nic nie widać w HTML — **przechwyć ruch przeglądarką** (Playwright: `page.on("response", ...)`,
  klik play, filtruj `.m3u8`/`getSources`/`/api/`). Tak zdiagnozowano vidneo.

### Szkielet pluginu (`lib/3rd/resolveurl/plugins/<host>.py`)
```python
import re
from resolveurl.lib import helpers
from resolveurl import common
from resolveurl.resolver import ResolveUrl, ResolverError

class NowyHostResolver(ResolveUrl):
    name = 'NowyHost'
    domains = ['nowyhost.cc']
    pattern = r'(?://|\.)(nowyhost\.cc)/(?:e/)?([0-9a-zA-Z]+)'   # → (host, media_id)

    def get_media_url(self, host, media_id):
        web_url = self.get_url(host, media_id)
        headers = {'User-Agent': common.RAND_UA, 'Referer': 'https://nowyhost.cc/'}
        html = self.net.http_GET(web_url, headers=headers).content
        m = re.search(r'(/hls/[a-zA-Z0-9]+/master\.m3u8)', html)   # dopasuj do swojego recon
        if m:
            return 'https://nowyhost.cc' + m.group(1) + helpers.append_headers(headers)
        raise ResolverError('NowyHost: nie znaleziono strumienia')

    def get_url(self, host, media_id):
        return self._default_get_url(host, media_id, template='https://{host}/e/{media_id}')
```

Reguły:
- `pattern` musi łapać URL, który zwraca provider (grupa 1 = host, grupa 2 = media_id).
- `get_url` odtwarza URL embeda z (host, media_id).
- `get_media_url` pobiera stronę (`self.net.http_GET(url, headers).content` = str), wyciąga strumień,
  zwraca `url + helpers.append_headers(headers)` (nagłówki potrzebne przez CDN). `raise ResolverError`
  gdy nie ma. Do rozpakowania spakowanego JS: `helpers.unpack(...)`.
- Prosty wzorzec (host, którego resolveurl domyślnie obsługuje szablonem) = dziedzicz po
  `ResolveGeneric` i nadpisz tylko `get_url` (przykład: `plugins/buzz.py`).

### Weryfikacja
```python
import resolveurl
hmf = resolveurl.HostedMediaFile(url="https://nowyhost.cc/e/<id>", include_disabled=True, include_universal=False)
assert hmf.valid_url()          # plugin dopasowany
print(hmf.resolve())            # → grywalny m3u8/mp4 (+|nagłówki)
```
Potem sprawdź, że zwrócony URL jest osiągalny (HTTP 200/206) i że smoke resolveurl przechodzi:
`.venv/bin/python -m pytest tests/test_resolveurl_smoke.py -q`.

### Przykład z życia: `vidneo.cc`
Gotowy plugin: `lib/3rd/resolveurl/plugins/vidneo.py`. Next.js embed → HLS master w RSC
(`"src":"/hls/<id>/master.m3u8"`) → zwraca `https://vidneo.cc/hls/<id>/master.m3u8|User-Agent&Referer`.
Dodany, bo obejrzyj.to serwuje linki vidneo, a mpv nie umiał ich odtworzyć.
