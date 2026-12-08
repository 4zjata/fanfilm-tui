import sys
from textual import work
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Label, ProgressBar

from lib.ff.settings import settings
from lib.ff.sources import sources
from lib.ff.downloader import download
from tui.trackers import dl_tracker

class DownloadScreen(Screen):
    BINDINGS = [
        ("escape", "cancel_download", "Anuluj"),
    ]

    def __init__(self, sources_list, queue):
        super().__init__()
        self.sources_list = sources_list if isinstance(sources_list, list) else [sources_list]
        self.source = self.sources_list[0]
        self.queue = queue
        self.current_idx = 0
        self.timer = None
        self.cancelled = False

    def action_cancel_download(self) -> None:
        self.cancelled = True
        self.notify("Anulowano pobieranie", severity="warning")
        if self.timer:
            self.timer.stop()
        self.app.pop_screen()

    def on_unmount(self):
        self.cancelled = True
        if self.timer:
            self.timer.stop()

    def compose(self) -> ComposeResult:
        with Vertical(id="download-pane"):
            yield Label(f"Rozpoczynanie pobierania...", id="dl-title")
            yield ProgressBar(total=100, id="dl-bar")
            yield Label("", id="dl-stats")
            if len(self.queue) > 1:
                yield Label(f"Sezon: Odcinek {self.current_idx + 1} z {len(self.queue)}", id="dl-queue-title")
                yield ProgressBar(total=len(self.queue), id="dl-queue-bar")

    def on_mount(self) -> None:
        ffitem = self.source.ffitem
        if ffitem.ref.is_episode:
            dname = f"{ffitem.vtag.getTvShowTitle() or ffitem.title} S{ffitem.season:02d}E{ffitem.episode:02d}"
        else:
            dname = ffitem.title
        dl_tracker.set_state(
            filename=f"{dname} (rozwiązywanie...)",
            percent=5,
            state="starting",
            speed="0"
        )
        self.timer = self.set_interval(0.1, self.update_ui)
        self.start_download()

    @work(thread=True)
    def start_download(self):
        try:
            from lib.ff.downloader import probe_media_streams
            lang_pref = settings.getString("providers.lang")
            
            resolved = None
            chosen_source = None
            fallback_resolved = None
            fallback_source = None

            try:
                max_attempts = settings.getInt("resolve.fallback.max_attempts") or 5
            except Exception:
                max_attempts = 5
            candidates = self.sources_list[:max_attempts]
            n = len(candidates)

            for idx, source in enumerate(candidates):
                if self.cancelled:
                    return
                self.source = source
                ffitem = source.ffitem
                if ffitem.ref.is_episode:
                    dname_base = f"{ffitem.vtag.getTvShowTitle() or ffitem.title} S{ffitem.season:02d}E{ffitem.episode:02d}"
                else:
                    dname_base = ffitem.title
                dl_tracker.set_state(filename=f"{dname_base} (źródło {idx + 1}/{n}: {source.provider}...)")
                
                sf = sources()
                sf.getConstants(ffitem=source.ffitem)
                resolved_url = sf.resolve_source(source)
                if not resolved_url:
                    continue
                
                if fallback_resolved is None:
                    fallback_resolved = resolved_url
                    fallback_source = source
                
                if lang_pref == "Polish":
                    url_only = resolved_url.split("|")[0] if isinstance(resolved_url, str) else resolved_url[0].split("|")[0]
                    headers = None
                    if isinstance(resolved_url, str) and "|" in resolved_url:
                        from urllib.parse import parse_qsl
                        try:
                            headers = dict(parse_qsl(resolved_url.rsplit("|", 1)[1]))
                        except:
                            pass
                    
                    streams = probe_media_streams(url_only, headers)
                    
                    if streams:
                        has_pl = False
                        audio_streams = [s for s in streams if s.get("codec_type") == "audio"]
                        sub_streams = [s for s in streams if s.get("codec_type") in ("subtitle", "subtitles")]
                        
                        for s in audio_streams:
                            lang = s.get("tags", {}).get("language", "").lower()
                            title = s.get("tags", {}).get("title", "").lower()
                            if lang in ("pol", "pl", "polski", "pl_pl") or any(w in title for w in ("pl", "lektor", "dubbing", "polski", "polish")):
                                has_pl = True
                                break
                        
                        if not has_pl:
                            for s in sub_streams:
                                lang = s.get("tags", {}).get("language", "").lower()
                                title = s.get("tags", {}).get("title", "").lower()
                                if lang in ("pol", "pl", "polski", "pl_pl") or any(w in title for w in ("pl", "napisy", "polski", "polish")):
                                    has_pl = True
                                    break
                                    
                        if not has_pl:
                            print(f"DEBUG: Skipping source {source.provider} because it lacks Polish tracks")
                            continue
                
                resolved = resolved_url
                chosen_source = source
                break
                
            if not resolved and fallback_resolved:
                resolved = fallback_resolved
                chosen_source = fallback_source
                self.source = chosen_source
                
            if resolved and not self.cancelled:
                ffitem = chosen_source.ffitem
                year = ffitem.year
                if ffitem.ref.is_episode:
                    show_item = ffitem.show_item
                    if show_item and show_item.vtag.getYear():
                        year = int(show_item.vtag.getYear())
                    dname = f"{ffitem.vtag.getTvShowTitle() or ffitem.title}.S{ffitem.season:02d}E{ffitem.episode:02d}"
                else:
                    dname = ffitem.title

                image = ffitem.getArt("poster")

                info_content = chosen_source.get('info', '').strip()
                daudio_type = next((t for t in ['Lektor', 'Dubbing', 'Napisy'] if t in info_content), '')
                dlanguage = chosen_source.get('language', '').upper()
                dquality = chosen_source.get('quality', '')
                dinfo2 = chosen_source.get('info2', '')
                if settings.getBool('download.downinfo'):
                    downinfo = f'{daudio_type} | {dlanguage} | {dquality} | {dinfo2}'
                else:
                    downinfo = ''
                is_season_download = len(self.queue) > 1 and ffitem.ref.is_episode
                try:
                    from const import const
                    is_debug_mode = const.debug.enabled or settings.getString("tui.advanced_mode") == "true"
                except:
                    is_debug_mode = settings.getString("tui.advanced_mode") == "true"

                def refresh_source():
                    if self.cancelled:
                        return None
                    fresh = sources()
                    fresh.getConstants(ffitem=chosen_source.ffitem)
                    return fresh.resolve_source(chosen_source)

                download(dname, year, image, downinfo, resolved, is_season_download=is_season_download, is_debug_mode=is_debug_mode, blocking=True,
                         cancel_cb=lambda: self.cancelled, re_resolve_cb=refresh_source)
        except Exception as e:
            print(f"Error in start_download: {e}", file=sys.stderr)
            import traceback
            traceback.print_exc(file=sys.stderr)
        # If the user cancelled we already popped the screen; don't advance the queue.
        if not self.cancelled:
            self.app.call_from_thread(self.download_finished)

    def update_ui(self):
        status = dl_tracker.get_current_status()
        if status['state'] == "starting":
            dl_tracker.increment_percent()
            status['percent'] = dl_tracker.get_current_status()['percent']
            
        self.query_one("#dl-title", Label).update(f"Plik: {status['filename']}")
        self.query_one("#dl-bar", ProgressBar).progress = status['percent']
        speed_str = ""
        eta_str = ""
        if status['state'] == "running" and status['speed']:
            speed_val = str(status['speed']).strip()
            if "x" in speed_val.lower():
                speed_str = f" | Prędkość: {speed_val}"
            elif speed_val and speed_val not in ("0", "0.0", "0.00"):
                speed_str = f" | Prędkość: {speed_val} MB/s"
            
            eta = status['eta']
            if eta:
                eta_str = f" | Pozostało: {eta}"
        self.query_one("#dl-stats", Label).update(f"Stan: {status['state']}{speed_str}{eta_str}")
        if len(self.queue) > 1:
            self.query_one("#dl-queue-bar", ProgressBar).progress = self.current_idx

    def download_finished(self):
        if self.timer: self.timer.stop()
        self.current_idx += 1
        if self.current_idx < len(self.queue):
            item = self.queue[self.current_idx]
            from tui.screens.scraping import ScrapingScreen
            self.app.switch_screen(ScrapingScreen(item, self.queue[self.current_idx:], is_season=True))
        else:
            self.app.pop_screen()
