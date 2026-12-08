import lib.ff.downloader as downloader
import threading
from lib.ff.log_utils import fflog

class TUIProgressDialog:
    def __init__(self):
        self.percent = 0
        self.message = ""
        self.providers = []
        self.cancelled = False
        self.finished = False
        self.scraper_statuses = {} # provider_name -> status_str
        
    def update(self, percent, message, providers=None):
        self.percent = percent
        self.message = message
        if providers is not None:
            self.providers = providers
            # Initialize provider status as running if not present
            for p in providers:
                p_name = p.lower()
                if p_name not in self.scraper_statuses:
                    self.scraper_statuses[p_name] = "Przeszukiwanie..."
                    
    def update_time(self, elapsed, total): pass
    def iscanceled(self): return self.cancelled
    def close(self): self.finished = True
    def record_status(self, provider_name, status, is_error=False):
        p_name = provider_name.lower()
        self.scraper_statuses[p_name] = status

class DownloadProgressTracker:
    def __init__(self):
        self.lock = threading.Lock()
        self.filename = ""
        self.percent = 0
        self.state = "starting"
        self.speed = "0"
        self.downloaded = 0.0
        self.finished = False
        self.history = [] # list of dicts: {'filename': str, 'percent': int, 'state': str, 'speed': str}
        self.active_downloads = {} # filename -> dict

    def get_eta_for(self, dl) -> str:
        if dl['state'] != "running" or dl['percent'] <= 0 or dl['percent'] >= 100:
            return ""
        try:
            downloaded = float(dl['downloaded'])
            if downloaded <= 0:
                return ""
            
            speed_str = str(dl['speed']).strip()
            if not speed_str:
                return ""
                
            if "x" in speed_str.lower():
                # HLS download (speed is multiplier)
                speed_val = float(speed_str.lower().replace("x", ""))
                if speed_val <= 0:
                    return ""
                total_video = downloaded * 100.0 / dl['percent']
                remaining_video = total_video - downloaded
                secs = remaining_video / speed_val
            else:
                # HTTP download (speed in MB/s)
                speed_val = float(speed_str)
                if speed_val <= 0:
                    return ""
                total_bytes = downloaded * 100.0 / dl['percent']
                remaining_bytes = total_bytes - downloaded
                secs = remaining_bytes / (speed_val * 1024.0 * 1024.0)
                
            if secs <= 0:
                return ""
                
            m, s = divmod(int(secs), 60)
            h, m = divmod(m, 60)
            if h > 0:
                return f"{h:02d}:{m:02d}:{s:02d}"
            else:
                return f"{m:02d}:{s:02d}"
        except Exception:
            return ""

    def get_eta(self) -> str:
        with self.lock:
            dl = {
                'state': self.state,
                'percent': self.percent,
                'downloaded': self.downloaded,
                'speed': self.speed
            }
            return self.get_eta_for(dl)

    def update(self, fileName, percentage="", downloaded="", state="running", speed=""):
        if not fileName:
            return

        import time
        with self.lock:
            previous = self.active_downloads.get(fileName) or next((x for x in self.history if x['filename'] == fileName), {})
            try:
                percent_val = int(str(percentage).replace("%", ""))
            except (ValueError, TypeError):
                percent_val = previous.get('percent', 0)
            try:
                downloaded_val = float(downloaded)
            except (ValueError, TypeError):
                downloaded_val = previous.get('downloaded', 0.0)
            # Maintain single active properties for backwards compatibility
            self.filename = fileName
            self.state = state
            self.speed = speed
            self.percent = percent_val
            self.downloaded = downloaded_val

            if state in ("finished", "broken", "stopped"):
                self.finished = True
                self.active_downloads.pop(fileName, None)
                
                # Update history immediately for finished files
                existing = next((x for x in self.history if x['filename'] == fileName), None)
                if existing:
                    existing['state'] = state
                    existing['percent'] = max(percent_val, existing.get('percent', 0))
                    existing['speed'] = speed
                    existing['downloaded'] = downloaded_val
                else:
                    self.history.insert(0, {
                        'filename': fileName,
                        'percent': percent_val,
                        'state': state,
                        'speed': speed,
                        'downloaded': downloaded_val,
                    })
            else:
                self.finished = False
                self.history[:] = [x for x in self.history if x['filename'] != fileName]
                self.active_downloads[fileName] = {
                    'filename': fileName,
                    'percent': percent_val,
                    'state': state,
                    'speed': speed,
                    'downloaded': downloaded_val,
                    'last_update': time.time()
                }

    def get_active_downloads(self):
        with self.lock:
            return self.active_downloads.copy()

    def get_history(self):
        with self.lock:
            return self.history.copy()

    def restore_history(self):
        """Restore persisted jobs, treating interrupted processes as stopped."""
        import os
        import xbmcgui
        from lib.ff import control
        if not os.path.isfile(control.downloadsFile):
            return
        downloader.prepareDatabase()
        with downloader.database_connection(control.downloadsFile) as connection:
            rows = connection.execute('SELECT filename, percentage, downloaded, state, speed, id_downloading FROM download_manager ORDER BY rowid DESC LIMIT 200').fetchall()
        for name, percent, downloaded, state, speed, identifier in reversed(rows):
            if name in self.get_active_downloads():
                continue
            if state not in ('finished', 'broken', 'stopped') and not xbmcgui.Window(10000).getProperty(identifier or ''):
                state = 'stopped'
                downloader.update(name, percent, downloaded, state, '')
            self.update(name, percent, downloaded, state, '' if state == 'stopped' else speed)

    def remove_active_download(self, filename):
        with self.lock:
            self.active_downloads.pop(filename, None)

    def get_current_status(self):
        with self.lock:
            dl = {
                'state': self.state,
                'percent': self.percent,
                'downloaded': self.downloaded,
                'speed': self.speed
            }
            eta = self.get_eta_for(dl)
            return {
                'filename': self.filename,
                'percent': self.percent,
                'state': self.state,
                'speed': self.speed,
                'downloaded': self.downloaded,
                'finished': self.finished,
                'eta': eta
            }

    def increment_percent(self):
        with self.lock:
            if self.percent < 90:
                self.percent += 1

    def set_state(self, filename=None, percent=None, state=None, speed=None, downloaded=None):
        with self.lock:
            if filename is not None:
                self.filename = filename
            if percent is not None:
                self.percent = percent
            if state is not None:
                self.state = state
            if speed is not None:
                self.speed = speed
            if downloaded is not None:
                self.downloaded = downloaded

dl_tracker = DownloadProgressTracker()


def custom_dl_update(fileName, percentage="", downloaded="", state="running", speed=""):
    dl_tracker.update(fileName, percentage, downloaded, state, speed)

def setup_downloader_mocking():
    downloader.register_progress_listener(custom_dl_update)
    downloader.MyAddon._confirm_download = lambda filename, content, total: True
    downloader.MyAddon._handle_existing_file = lambda dest, content, resp, url, headers, total: "continue"

# Initialize mocks on module load
setup_downloader_mocking()

def _is_episode_downloaded(show_title, year, season_num, episode_num):
    try:
        import os
        import glob
        from lib.ff import control
        from lib.ff.settings import settings
        from lib.ff.downloader import makeLegalFilename

        tv_path = control.transPath(settings.getString("tv.download.path"))
        if not tv_path or not os.path.exists(tv_path):
            return False

        transtvshowtitle = makeLegalFilename(show_title.strip())
        show_dir = os.path.join(tv_path, f"{transtvshowtitle} ({year})" if year else transtvshowtitle)
        season_dir = os.path.join(show_dir, f"Season {int(season_num)}")

        dirs_to_check = [season_dir, show_dir]
        ep_prefix = f"{transtvshowtitle}.S{int(season_num):02d}E{int(episode_num):02d}"

        video_exts = {"mp4", "mkv", "avi", "ts", "mov", "webm"}
        for sdir in dirs_to_check:
            if not os.path.exists(sdir):
                continue
            for f in os.listdir(sdir):
                if f.startswith(ep_prefix):
                    parts = f.rsplit(".", 1)
                    if len(parts) > 1 and parts[-1].lower() in video_exts:
                        full_path = os.path.join(sdir, f)
                        if os.path.isfile(full_path) and os.path.getsize(full_path) > 1024 * 1024:
                            part_files = glob.glob(f"{full_path}*.part*") + glob.glob(f"{full_path}*.ytdl*")
                            if not part_files and not os.path.exists(full_path + '.segments.json'):
                                if os.path.exists(control.downloadsFile):
                                    with downloader.database_connection(control.downloadsFile) as connection:
                                        row = connection.execute('SELECT state FROM download_manager WHERE dest=?', (full_path,)).fetchone()
                                    if row and row[0] != 'finished':
                                        continue
                                return True
    except Exception as e:
        fflog(f"[SEASON] Error checking existing download for S{season_num}E{episode_num}: {e}")
    return False

def _season_download_worker(episodes):
    import traceback
    fflog("[SEASON] _season_download_worker thread started.")

    try:
        import threading
        import time
        from lib.ff.sources import sources
        from lib.ff.downloader import download
        from tui.helpers import rate_source
        from lib.ff.settings import settings

        queue = list(episodes)
        active_jobs = {} # filename -> True

        max_concurrent = 3
        try:
            val = settings.getInt("download.max_concurrent")
            if val >= 1:
                max_concurrent = val
        except Exception as e:
            fflog(f"[SEASON] failed to read max_concurrent setting: {e}")

        fflog(f"[SEASON] max_concurrent set to {max_concurrent}, queue size: {len(queue)}")

        while queue or active_jobs:
            # Clean up finished jobs
            for filename in list(active_jobs.keys()):
                if filename not in dl_tracker.get_active_downloads():
                    active_jobs.pop(filename, None)
                    fflog(f"[SEASON] Job finished and removed: {filename}")

            # Fill concurrent download slots
            if len(active_jobs) < max_concurrent and queue:
                ep = queue.pop(0)
                
                # Determine names and add fake starting entry for visual feedback
                try:
                    from lib.ff.info import ffinfo
                    ffitem = ffinfo.get_item(ep.ref)
                except:
                    ffitem = None
                if not ffitem:
                    ffitem = ep
                
                try:
                    vtag = ffitem.getVideoInfoTag()
                except:
                    vtag = None

                show_item = getattr(ffitem, 'show_item', None) or getattr(ep, 'show_item', None)
                year = None
                if vtag and vtag.getYear():
                    year = vtag.getYear()
                elif show_item and getattr(show_item, 'year', None):
                    year = show_item.year
                elif getattr(ffitem, 'year', None):
                    year = ffitem.year

                if ffitem.ref.is_episode:
                    ep_num = getattr(ffitem, 'episode', 0)
                    se_num = getattr(ffitem, 'season', 0)
                    show_title = ""
                    if vtag:
                        show_title = vtag.getTvShowTitle() or vtag.getEnglishTvShowTitle()
                    if not show_title and show_item:
                        show_title = getattr(show_item, 'title', '')
                    if not show_title:
                        show_title = getattr(ffitem, 'title', 'Odcinek')
                    dname_base = f"{show_title}.S{se_num:02d}E{ep_num:02d}"
                else:
                    dname_base = getattr(ffitem, 'title', 'Pobieranie')
                    se_num = 0
                    ep_num = 0
                    show_title = dname_base

                # Check if episode is already active in downloader
                active_dls = dl_tracker.get_active_downloads()
                if any(k.startswith(dname_base) for k in active_dls):
                    fflog(f"[SEASON] Episode {dname_base} is already actively downloading, skipping.")
                    continue

                # Check if episode is already downloaded on disk
                if ffitem.ref.is_episode and _is_episode_downloaded(show_title, year, se_num, ep_num):
                    fflog(f"[SEASON] Episode {dname_base} already exists on disk, skipping.")
                    dl_tracker.update(dname_base, percentage="100%", state="finished")
                    continue

                fake_name = f"{dname_base} (szukanie źródeł...)"
                dl_tracker.update(fake_name, percentage="0%", state="starting")
                active_jobs[fake_name] = True

                fflog(f"[SEASON] Processing episode {dname_base} (remaining queue: {len(queue)})")

                try:
                    from lib.defs import MediaRef
                    
                    itype = 'show' if (ffitem.ref.is_episode or ffitem.ref.is_show) else 'movie'
                    show_item = getattr(ffitem, 'show_item', None) or getattr(ep, 'show_item', None)
                    
                    tvshow_title = ""
                    if vtag:
                        tvshow_title = vtag.getEnglishTvShowTitle() or vtag.getTvShowTitle()
                    if not tvshow_title and show_item:
                        tvshow_title = getattr(show_item, 'title', '')
                    if not tvshow_title:
                        tvshow_title = getattr(ffitem, 'title', '')
                        
                    imdb = ""
                    tmdb = ""
                    if vtag:
                        imdb = vtag.getUniqueID('imdb') or ""
                        tmdb = vtag.getUniqueID('tmdb') or ""
                        
                    if itype == 'show':
                        if show_item:
                            try:
                                show_vtag = show_item.getVideoInfoTag()
                                if show_vtag:
                                    imdb = imdb or show_vtag.getUniqueID('imdb')
                                    tmdb = tmdb or show_vtag.getUniqueID('tmdb')
                            except:
                                pass
                        if not tmdb and getattr(ffitem, 'ref', None) and getattr(ffitem.ref, 'tmdb', None):
                            tmdb = str(ffitem.ref.tmdb)
                        if not imdb and getattr(ffitem, 'ref', None) and getattr(ffitem.ref, 'imdb', None):
                            imdb = str(ffitem.ref.imdb)
                    
                    query = {
                        'title': (vtag.getEnglishTitle() or vtag.getOriginalTitle() if vtag else None) or getattr(ffitem, 'title', ''),
                        'localtitle': getattr(ffitem, 'title', ''),
                        'originalname': vtag.getOriginalTitle() if vtag else '',
                        'year': (vtag.getYear() if vtag else None) or getattr(show_item, 'year', None) or getattr(ffitem, 'year', None),
                        'imdb': imdb,
                        'tmdb': tmdb,
                        'season': getattr(ffitem, 'season', None),
                        'episode': getattr(ffitem, 'episode', None),
                        'tvshowtitle': tvshow_title if itype == 'show' else '',
                        'premiered': str(getattr(ffitem, 'date', '') or ''),
                        'ffitem': ffitem,
                    }
                    
                    fflog(f"[SEASON] Scraping query constructed: title={query['title']!r} tvshowtitle={query['tvshowtitle']!r} s={query['season']} e={query['episode']} imdb={query['imdb']} tmdb={query['tmdb']}")

                    sf = sources()
                    sf.getConstants(ffitem=ffitem)

                    fflog("[SEASON] Calling sf.get_sources()...")

                    found = sf.get_sources(**query, progress_dialog=None)

                    fflog(f"[SEASON] sf.get_sources() returned {len(found) if found else 0} sources")

                    if found:
                        found.sort(key=rate_source, reverse=True)

                        try:
                            max_attempts = settings.getInt("resolve.fallback.max_attempts") or 5
                        except Exception:
                            max_attempts = 5
                        resolved_url = None
                        resolved_source = None
                        for source in found[:max_attempts]:
                            sf.getConstants(ffitem=source.ffitem)
                            resolved_url = sf.resolve_source(source)
                            if resolved_url:
                                resolved_source = source
                                break
                            else:
                                fflog(f"[SEASON] Source from {source.provider} failed to resolve, trying next...")

                        fflog(f"[SEASON] resolved_url: {resolved_url[:50] if resolved_url else 'None'}")

                        if resolved_url and resolved_source:
                            source = resolved_source
                            ffitem = source.ffitem
                            year = ffitem.year
                            if ffitem.ref.is_episode:
                                show_item = ffitem.show_item
                                if show_item and show_item.vtag.getYear():
                                    year = int(show_item.vtag.getYear())
                                dname = f"{ffitem.vtag.getTvShowTitle() or ffitem.title}.S{ffitem.season:02d}E{ffitem.episode:02d}"
                            else:
                                dname = ffitem.title
    
                            image = ffitem.getArt("poster")
                            info_content = source.get('info', '').strip()
                            daudio_type = next((t for t in ['Lektor', 'Dubbing', 'Napisy'] if t in info_content), '')
                            dlanguage = source.get('language', '').upper()
                            dquality = source.get('quality', '')
                            dinfo2 = source.get('info2', '')
                            if settings.getBool('download.downinfo'):
                                downinfo = f'{daudio_type} | {dlanguage} | {dquality} | {dinfo2}'
                            else:
                                downinfo = ''
                                
                            fflog(f"[SEASON] Starting download for {dname}...")

                            # Remove fake starting job
                            active_jobs.pop(fake_name, None)
                            dl_tracker.remove_active_download(fake_name)

                            # Start asynchronously in non-blocking mode (blocking=False)
                            download(dname, year, image, downinfo, resolved_url, is_season_download=True, is_debug_mode=True, blocking=False)
                            active_jobs[dname] = True
                            fflog(f"[SEASON] Download started successfully for {dname}")
                        else:
                            fflog(f"[SEASON] Failed to resolve source URL for episode {dname_base}")
                            active_jobs.pop(fake_name, None)
                            dl_tracker.update(fake_name, percentage="0%", state="broken")
                    else:
                        fflog(f"[SEASON] No sources found for episode {dname_base}")
                        active_jobs.pop(fake_name, None)
                        dl_tracker.update(fake_name, percentage="0%", state="broken")
                except Exception as e:
                    fflog(f"[SEASON] Exception in loop iteration: {e}\n{traceback.format_exc()}")
                    active_jobs.pop(fake_name, None)
                    dl_tracker.update(fake_name, percentage="0%", state="broken")

            time.sleep(1.0)
    except Exception as e:
        fflog(f"[SEASON] CRITICAL EXCEPTION in _season_download_worker: {e}\n{traceback.format_exc()}")

def start_season_download(episodes):
    import threading
    fflog(f"[SEASON] start_season_download called with {len(episodes)} episodes.")
    threading.Thread(target=_season_download_worker, args=(episodes,), daemon=True).start()
