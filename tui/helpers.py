import sys
import textwrap
import urllib.request
from PIL import Image
import os
import json
import time

from lib.ff.settings import settings


def resolve_first_working(sf, candidates, *, max_attempts=5, on_progress=None, is_cancelled=None):
    """Resolve the first working source from an ordered candidate list.

    Tries each candidate's resolve_source() in order and returns the first that
    yields a usable URL, so a dead link no longer strands the user — playback /
    download automatically falls through to the next best source.

    Args:
        sf: a `sources` instance (provides getConstants + resolve_source).
        candidates: ordered list of Source objects (best first).
        max_attempts: cap on how many candidates to try.
        on_progress: optional callback(i, n, source) called before each attempt
                     (1-indexed) so the UI can show "trying (i/N): provider…".
        is_cancelled: optional callable() -> bool; if it returns True the loop
                      aborts and returns (None, None, i).

    Returns:
        (resolved_url, chosen_source, attempts_made). resolved_url/chosen_source
        are None when nothing resolved.
    """
    if not candidates:
        return None, None, 0
    n = min(len(candidates), max_attempts)
    attempts = 0
    for i in range(n):
        if is_cancelled is not None and is_cancelled():
            return None, None, attempts
        source = candidates[i]
        attempts = i + 1
        if on_progress is not None:
            try:
                on_progress(attempts, n, source)
            except Exception:
                pass
        try:
            sf.getConstants(ffitem=source.ffitem)
            resolved = sf.resolve_source(source)
        except Exception:
            resolved = None
        if resolved:
            return resolved, source, attempts
    return None, None, attempts

def get_truncated_plot(plot: str, width: int = 40, max_lines: int = 15) -> str:
    lines = textwrap.wrap(plot, width=width)
    if not lines: return "Brak opisu."
    if len(lines) > max_lines:
        return "\n".join(lines[:max_lines-1]) + "\n" + lines[max_lines-1][:width-4] + "..."
    return "\n".join(lines)

class PosterRenderable:
    def __init__(self, url_or_img, width=28):
        self.width = width
        self.ansi_string = ""
        if isinstance(url_or_img, str):
            self.url = url_or_img
            self._load()
        else:
            self.url = None
            self._load_from_image(url_or_img)
        
    def _load(self):
        try:
            req = urllib.request.Request(self.url, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req, timeout=15) as response:
                img = Image.open(response).convert("RGB")
            self._load_from_image(img)
        except Exception:
            self.ansi_string = "[red]Brak obrazka[/red]"

    def _load_from_image(self, img):
        try:
            w = self.width
            h = int((img.height / img.width) * w * 0.5) * 2
            img = img.resize((w, h), Image.Resampling.LANCZOS)
            
            lines = []
            for y in range(0, h, 2):
                line = []
                for x in range(w):
                    r1, g1, b1 = img.getpixel((x, y))
                    r2, g2, b2 = img.getpixel((x, y+1))
                    line.append(f"\033[48;2;{r1};{g1};{b1}m\033[38;2;{r2};{g2};{b2}m▄")
                lines.append("".join(line) + "\033[0m")
            self.ansi_string = "\n".join(lines)
        except Exception:
            self.ansi_string = "[red]Brak obrazka[/red]"
            
    def __rich_console__(self, console, options):
        from rich.ansi import AnsiDecoder
        if self.ansi_string:
            decoder = AnsiDecoder()
            yield from decoder.decode(self.ansi_string)
        else:
            yield ""

def rate_source(source) -> int:
    lang = source.get('language', '').lower()
    info = source.get('info', '').lower()
    score = 0
    
    # Prioritize SeaDex curated releases
    provider = source.get('provider', '').lower()
    if 'seadex' in provider or source.get('source', '').lower() == 'seadex':
        score += 50000
    
    # Read providers language setting
    lang_pref = settings.getString("providers.lang")
    if not lang_pref:
        lang_pref = "Polish+English"
        
    if lang_pref == "Polish":
        # Only Polish is selected. Ensure we prioritize Polish audio tracks (Lektor/Dubbing)
        # and penalize English-only tracks heavily.
        is_pl_audio = ('lektor' in info or 'dubbing' in info or ('pl' in lang and 'napisy' not in info))
        is_pl_sub = ('napisy' in info)
        
        if is_pl_audio:
            score += 10000
        elif is_pl_sub:
            score += 100
        else:
            score -= 10000 # English only / non-Polish
            
    # Base language scoring
    if 'pl' in lang: score += 50
    if 'lektor' in info or 'dubbing' in info: score += 50
    if 'napisy' in info: score += 30
    
    # Quality scoring
    qual = source.get('quality', '').upper()
    if '4K' in qual: score += 40
    elif '1080' in qual: score += 30
    elif '720' in qual: score += 20
    
    # Seed scoring for torrents
    is_torrent = source.get('local') or 'magnet:' in source.get('url', '').lower() or 'torrentio' in source.get('provider', '').lower()
    if is_torrent:
        seeds = None
        # Try getting seeds directly from meta
        meta = getattr(source, 'meta', None)
        if meta and hasattr(meta, 'get'):
            seeds = meta.get('seeds')
        if seeds is None:
            seeds = source.get('seeds')
        if seeds is None and info:
            import re
            match = re.search(r'👤\s*(\d+)', info)
            if match:
                seeds = int(match.group(1))
        
        if seeds is not None:
            # Add up to 200 points based on seeds count to prioritize healthy torrents
            score += min(seeds, 200)
            
    return score

def play_in_mpv(resolved_url, title="", start_time=0):
    try:
        from urllib.parse import parse_qsl
        if not isinstance(resolved_url, str):
            resolved_url = resolved_url[0]
            
        try:
            headers = dict(parse_qsl(resolved_url.rsplit("|", 1)[1]))
        except Exception:
            headers = {}
            
        url = resolved_url.split("|")[0]
        if url.startswith("isa+"):
            url = url[4:]
        
        from tui.external_tools import find_tool
        mpv = find_tool("mpv")
        if not mpv:
            return None
        cmd = [mpv]
        if start_time > 10:
            cmd.append(f"--start={int(start_time)}")

        subtitles = []
        for k, v in headers.items():
            if k.lower() == 'user-agent':
                cmd.append(f"--user-agent={v}")
            elif k.lower() == 'referer':
                cmd.append(f"--referrer={v}")
            elif k.lower() == 'subtitles':
                try:
                    import json
                    subs_list = json.loads(v)
                    if isinstance(subs_list, list):
                        subtitles = subs_list
                except Exception:
                    pass
            else:
                cmd.append(f"--http-header-fields={k}: {v}")

        for sub in subtitles:
            sub_url = sub.get('url')
            if sub_url:
                cmd.append(f"--sub-file={sub_url}")

        if title:
            cmd.append(f"--force-media-title={title}")
            
        lang_pref = settings.getString("providers.lang")
        if lang_pref == "Polish":
            cmd.append("--alang=pol,pl,polski,polish")
            cmd.append("--slang=pol,pl,polski,polish")
            
        cmd.append(url)
        return cmd
    except Exception as e:
        print(f"Error preparing mpv command: {e}", file=sys.stderr)
        return None

def get_db_path():
    from xbmcvfs import translatePath
    userdata = translatePath('special://userdata')
    profile_dir = os.path.join(userdata, 'addon_data', 'plugin.video.fanfilm')
    try:
        os.makedirs(profile_dir, exist_ok=True)
    except:
        pass
    return os.path.join(profile_dir, 'tui_playback.db')

def init_db():
    import sqlite3
    db_path = get_db_path()
    conn = sqlite3.connect(db_path)
    try:
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS playback_progress (
                ref_str TEXT PRIMARY KEY,
                seconds REAL,
                percent REAL,
                title TEXT,
                year INTEGER,
                type TEXT,
                updated_at REAL
            )
        """)
        conn.commit()
    finally:
        conn.close()

def load_local_progress():
    import sqlite3
    init_db()
    db_path = get_db_path()
    progress = {}
    conn = sqlite3.connect(db_path)
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT ref_str, seconds, percent, title, year, type, updated_at FROM playback_progress")
        for row in cursor.fetchall():
            ref_str, seconds, percent, title, year, itype, updated_at = row
            progress[ref_str] = {
                "seconds": seconds,
                "percent": percent,
                "title": title,
                "year": year,
                "type": itype,
                "updated_at": updated_at
            }
    except Exception:
        pass
    finally:
        conn.close()
    return progress

def save_local_progress(ref_str, seconds, percent, title, year, itype, extra_data=None):
    import sqlite3
    init_db()
    db_path = get_db_path()
    try:
        percent = float(percent)
        seconds = float(seconds)
        year = int(year) if year is not None else None
    except (ValueError, TypeError):
        return

    conn = sqlite3.connect(db_path)
    try:
        cursor = conn.cursor()
        if percent >= 85.0:
            cursor.execute("DELETE FROM playback_progress WHERE ref_str = ?", (ref_str,))
        else:
            cursor.execute("""
                REPLACE INTO playback_progress (ref_str, seconds, percent, title, year, type, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (ref_str, seconds, percent, title, year, itype, time.time()))
        conn.commit()
    except Exception:
        pass
    finally:
        conn.close()

def delete_local_progress(ref_str):
    import sqlite3
    db_path = get_db_path()
    conn = sqlite3.connect(db_path)
    try:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM playback_progress WHERE ref_str = ?", (ref_str,))
        conn.commit()
    except Exception:
        pass
    finally:
        conn.close()

def is_latin_only(s: str) -> bool:
    for c in s:
        code = ord(c)
        if not (code <= 0x024F or 0x2000 <= code <= 0x206F or 0x2100 <= code <= 0x218F):
            return False
    return True

def sanitize_title(title: str) -> str:
    if not title:
        return ""
    if not is_latin_only(title):
        try:
            import anyascii
            return anyascii.anyascii(title)
        except Exception:
            pass
    return title
