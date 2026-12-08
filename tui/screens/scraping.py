import sys
from textual import work
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Label, ProgressBar

from tui.helpers import rate_source
from tui.trackers import TUIProgressDialog

class ScrapingScreen(Screen):
    BINDINGS = [("escape", "cancel_scraping", "Anuluj")]

    def action_cancel_scraping(self):
        self.dialog.cancelled = True
        self.app.pop_screen()

    def on_unmount(self):
        self.dialog.cancelled = True
        if self.timer:
            self.timer.stop()
    def __init__(self, item, queue=None, is_season=False):
        super().__init__()
        self.item = item
        self.queue = queue or [item]
        self.is_season = is_season or (queue is not None and len(queue) > 1)
        self.dialog = TUIProgressDialog()
        self.timer = None

    def compose(self) -> ComposeResult:
        with Vertical(id="scraping-pane"):
            yield Label(f"Szukanie źródeł: {self.item.title}", id="scrape-title")
            yield ProgressBar(total=100, id="scrape-bar")
            yield Label("Trwa przeszukiwanie...", id="scrape-stats")
            yield Label("", id="scrape-providers")

    def on_mount(self) -> None:
        self.timer = self.set_interval(0.1, self.update_ui)
        self.run_scraping()
        if hasattr(self.app, "discord_rpc") and self.app.discord_rpc:
            if self.item.ref.is_episode:
                show_title = self.item.vtag.getTvShowTitle() or self.item.title
                ep_text = f"Szuka: {self.item.title} - S{self.item.season:02d}E{self.item.episode:02d}"
                state_val = ep_text
                details_val = show_title
            else:
                state_val = "Szuka źródeł"
                details_val = self.item.title
            poster_url = None
            if hasattr(self.item, 'getArt'):
                poster_url = self.item.getArt("poster") or self.item.getArt("tvshow.poster") or self.item.getArt("thumb") or self.item.getArt("landscape")
            self.app.discord_rpc.set_status(state_val, details_val, poster_url=poster_url)

    @work(thread=True)
    def run_scraping(self):
        try:
            from lib.ff.info import ffinfo
            from lib.ff.sources import sources
            
            ffitem = self.item
            if getattr(ffitem, 'is_anilist', False):
                from lib.api.anilist import resolve_anilist_to_tmdb
                if ffitem.ref.is_movie:
                    from lib.api.anilist import _fetch_anizip_mappings
                    anizip = _fetch_anizip_mappings(ffitem.anilist_id)
                    tmdb_id = None
                    if anizip:
                        tmdb_id = (anizip.get('mappings') or {}).get('themoviedb_id')
                    if not tmdb_id:
                        from lib.api.anilist import get_reverse_fribb_index
                        mapped = get_reverse_fribb_index().get(ffitem.anilist_id)
                        if mapped:
                            tmdb_id = mapped['tmdb_id']
                            
                    if tmdb_id:
                        from lib.defs import MediaRef, VideoIds
                        # ffid MUSI być z zakresu TMDB (100_000_000+id) — surowe
                        # ID TMDB jest interpretowane jako Kodi DBID i get_item
                        # zwraca None.
                        tmdb_ref = MediaRef('movie', VideoIds.ffid_from_tmdb_id(int(tmdb_id)))
                        real_ffitem = ffinfo.get_item(tmdb_ref)
                        if real_ffitem:
                            ffitem = real_ffitem
                else:
                    resolved = resolve_anilist_to_tmdb(ffitem.anilist_id, ffitem.episode)
                    if resolved:
                        tmdb_id, tmdb_season, tmdb_episode, resolved_title = resolved
                        from lib.defs import MediaRef, VideoIds
                        # Odcinek = ('show', FFID_SERIALU, season, episode) —
                        # typ 'episode' jest zdenormalizowany (ffid odcinka).
                        tmdb_ref = MediaRef('show', VideoIds.ffid_from_tmdb_id(int(tmdb_id)),
                                            season=tmdb_season, episode=tmdb_episode)
                        real_ffitem = ffinfo.get_item(tmdb_ref)
                        if real_ffitem:
                            ffitem = real_ffitem
            else:
                ffitem = ffinfo.get_item(self.item.ref)
                
            if not ffitem:
                ffitem = self.item
            
            if getattr(self.item, 'is_anilist', False):
                # is_anime() wymaga keyworda 'anime'; '210024' = TMDB keyword id.
                ffitem.keywords = ['anime', '210024']
                if getattr(ffitem, 'show_item', None):
                    ffitem.show_item.keywords = ['anime', '210024']
                # Rozwiązany ffitem TMDB nie ma tożsamości AniList/MAL — bez jej
                # przeniesienia natywna ścieżka providerów (docchi po mal_id,
                # seadex po anilist_id) nigdy się nie uruchamia.
                for attr in ('mal_id', 'anilist_id', 'is_anilist'):
                    value = getattr(self.item, attr, None)
                    if value is not None:
                        setattr(ffitem, attr, value)
                        if getattr(ffitem, 'show_item', None) is not None and ffitem.show_item is not ffitem:
                            setattr(ffitem.show_item, attr, value)
                
            vtag = ffitem.getVideoInfoTag()
            itype = 'show' if (ffitem.ref.is_episode or ffitem.ref.is_show) else 'movie'
            
            show_item = getattr(ffitem, 'show_item', None) or getattr(self.item, 'show_item', None)
            tvshow_title = vtag.getEnglishTvShowTitle()
            if not tvshow_title and show_item:
                tvshow_title = show_item.title
            if not tvshow_title:
                tvshow_title = ffitem.title
                
            imdb = vtag.getUniqueID('imdb')
            tmdb = vtag.getUniqueID('tmdb')
            if itype == 'show':
                if show_item:
                    show_vtag = show_item.getVideoInfoTag()
                    imdb = imdb or show_vtag.getUniqueID('imdb')
                    tmdb = tmdb or show_vtag.getUniqueID('tmdb')
                
                # If still missing, fallback to ref IDs since for episodes ref.id is the show ID
                if not tmdb and getattr(ffitem, 'ref', None) and getattr(ffitem.ref, 'tmdb', None):
                    tmdb = str(ffitem.ref.tmdb)
                if not imdb and getattr(ffitem, 'ref', None) and getattr(ffitem.ref, 'imdb', None):
                    imdb = str(ffitem.ref.imdb)
            
            query = {
                'title': vtag.getEnglishTitle() or vtag.getOriginalTitle() or ffitem.title,
                'localtitle': ffitem.title,
                'originalname': vtag.getOriginalTitle(),
                'year': vtag.getYear() or (show_item.year if show_item else None),
                'imdb': imdb,
                'tmdb': tmdb,
                'season': ffitem.season,
                'episode': ffitem.episode,
                'tvshowtitle': tvshow_title if itype == 'show' else '',
                'premiered': str(ffitem.date or ''),
                'ffitem': ffitem,
            }
            
            from lib.ff.log_utils import fflog
            fflog(f"SCRAPING QUERY: title={query['title']!r} localtitle={query['localtitle']!r} "
                  f"tvshowtitle={query['tvshowtitle']!r} season={query['season']} "
                  f"episode={query['episode']} imdb={query['imdb']} tmdb={query['tmdb']} year={query['year']}")


            sf = sources()
            sf.getConstants(ffitem=ffitem)
            found = sf.get_sources(**query, progress_dialog=self.dialog)
            if self.dialog.cancelled:
                return
            self.app.call_from_thread(self.scraping_finished, sf, found)
        except Exception as e:
            import traceback
            from lib.ff.log_utils import fflog
            fflog(f"Exception during scraping: {e}\n{traceback.format_exc()}")
            self.app.call_from_thread(self.scraping_finished, None, [])

    def update_ui(self):
        bar = self.query_one(ProgressBar)
        bar.progress = self.dialog.percent
        self.query_one("#scrape-stats", Label).update(f"Zakończono: {self.dialog.percent}%")
        
        provs = self.dialog.providers
        if provs:
            prov_text = f"[bold cyan]Aktywne wtyczki ({len(provs)}):[/bold cyan] " + ", ".join(provs[:12])
            if len(provs) > 12:
                prov_text += "..."
            self.query_one("#scrape-providers", Label).update(prov_text)

    def scraping_finished(self, sf, found):
        if self.timer: self.timer.stop()
        
        from lib.ff.settings import settings
        is_advanced = settings.getString("tui.advanced_mode") == "true"
        
        if is_advanced:
            from tui.screens.scraper_status import ScraperStatusScreen
            self.app.switch_screen(ScraperStatusScreen(self.dialog.scraper_statuses, found, self.queue))
        else:
            self.proceed_after_scraping(found)

    def proceed_after_scraping(self, found):
        cf_failed_providers = []
        for name, status in self.dialog.scraper_statuses.items():
            status_lower = str(status).lower()
            if "403" in status_lower or "503" in status_lower or "forbidden" in status_lower or "cloudflare" in status_lower:
                cf_failed_providers.append(name.upper())

        if not found:
            if cf_failed_providers:
                from tui.screens.alert import AlertScreen
                msg = (
                    f"Wykryto blokadę Cloudflare (błąd 403/503) w serwisach: {', '.join(cf_failed_providers)}.\n\n"
                    "Prawdopodobnie wygasło ciasteczko cf_clearance lub zmienił się Twój adres IP.\n\n"
                    "Uruchom przeglądarkę, wejdź na te strony i wyślij nowe ciasteczka do TUI."
                )
                def on_alert_close(_=None):
                    if len(self.queue) > 1:
                        self.queue.pop(0)
                        self.app.switch_screen(ScrapingScreen(self.queue[0], self.queue, is_season=self.is_season))
                    else:
                        self.app.pop_screen()
                self.app.push_screen(AlertScreen(msg), on_alert_close)
            else:
                self.notify("Nie znaleziono żadnych źródeł dla tej pozycji.", severity="warning")
                if len(self.queue) > 1:
                    self.queue.pop(0)
                    self.app.switch_screen(ScrapingScreen(self.queue[0], self.queue, is_season=self.is_season))
                else:
                    self.app.pop_screen()
            return

        if cf_failed_providers:
            self.notify(
                f"Blokada Cloudflare (403/503) w: {', '.join(cf_failed_providers)}. Sprawdź ciasteczka!",
                severity="error",
                timeout=7.0
            )

        found.sort(key=rate_source, reverse=True)
        if self.is_season:
            from tui.screens.download import DownloadScreen
            self.app.switch_screen(DownloadScreen(found, self.queue))
        else:
            from tui.screens.source_select import SourceSelectScreen
            self.app.switch_screen(SourceSelectScreen(found, self.queue))
