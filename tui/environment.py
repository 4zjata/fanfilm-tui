"""Bootstrap środowiska FanFilm TUI.

MUSI być zaimportowany przed czymkolwiek z `lib.*`:
1. ustawia zmienne środowiskowe trybu natywnego,
2. przekierowuje stdout/stderr do pliku logu (terminal należy do Textual),
3. dodaje katalog addonu do sys.path (`lib/__init__.py` sam dokłada
   `lib/3rd` i `lib/native/kodi_shim`),
4. aplikuje łatki zgodności (SSL, requests pod Py3.13).

Dialogi: lib.native.dialogs domyślnie auto-potwierdza; TUI może
zarejestrować prawdziwe modale przez register_dialog_handler().
Klient usługi: poza Kodi domyślny jest in-process FakeServiceClient
(lib/service/client.py + fake_client.py).
"""
import os
import sys
import argparse
from importlib.resources import files
from pathlib import Path

# --- Environment Setup ---
os.environ['FF_FAKE'] = '1'
os.environ['FF_TUI_ENABLE_CACHE'] = '1'
REPO_ROOT = Path(__file__).resolve().parent.parent
_profile_parser = argparse.ArgumentParser(add_help=False)
_profile_parser.add_argument('-K', '--kodi-path')
_profile_args, _ = _profile_parser.parse_known_args(sys.argv[1:])
_explicit_profile = os.environ.get('FF_PROFILE_DIR') or (_profile_args.kodi_path or '').split(os.pathsep)[0]
if _explicit_profile:
    PROFILE_DIR = Path(_explicit_profile).expanduser().resolve()
else:
    _legacy_profiles = (REPO_ROOT / 'plugin.video', Path.home() / '.kodi')
    PROFILE_DIR = next((p for p in _legacy_profiles if (p / 'userdata/addon_data/plugin.video.fanfilm/settings.xml').is_file()),
                       Path(os.environ.get('XDG_DATA_HOME', Path.home() / '.local/share')) / 'fanfilm')
os.environ['FF_PROFILE_DIR'] = str(PROFILE_DIR)
PROFILE_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
(PROFILE_DIR / 'userdata/addon_data/plugin.video.fanfilm').mkdir(parents=True, exist_ok=True, mode=0o700)

# Save real streams
real_stdout = sys.__stdout__
real_stderr = sys.__stderr__

# Redirect standard output and error to log file
log_path = PROFILE_DIR / 'fanfilm_tui.log'
os.environ['FF_LOG_PATH'] = str(log_path)
try:
    log_file = open(log_path, 'a', encoding='utf-8', buffering=1)
    sys.stdout = log_file
    sys.stderr = log_file
except Exception:
    class DummyWriter:
        def write(self, s): pass
        def flush(self): pass
    sys.stdout = DummyWriter()
    sys.stderr = DummyWriter()

ADDON_DIR = REPO_ROOT / 'plugin.video' / 'plugin.video.fanfilm'
if not ADDON_DIR.is_dir():
    ADDON_DIR = Path(str(files('fanfilm_core')))
sys.path.insert(0, str(ADDON_DIR))

import lib  # noqa: E402  (dokłada lib/3rd i lib/native/kodi_shim do sys.path)
lib.FAKE = True

from lib.native import compat  # noqa: E402
compat.apply()

# Route uncaught exceptions (raw threads + interpreter-level) to the log with a
# full traceback, so a background thread crash (mpv monitor, provider workers,
# season download worker) is recorded instead of vanishing or corrupting the TUI.
try:
    import threading as _threading  # noqa: E402
    import traceback as _tb  # noqa: E402
    from lib.ff.log_utils import fflog as _fflog  # noqa: E402

    def _thread_excepthook(args):
        try:
            _fflog(f"[THREAD-CRASH] {args.exc_type.__name__} in {args.thread.name}: {args.exc_value!r}\n"
                   + "".join(_tb.format_exception(args.exc_type, args.exc_value, args.exc_traceback)))
        except Exception:
            pass

    _threading.excepthook = _thread_excepthook

    _prev_excepthook = sys.excepthook

    def _sys_excepthook(exc_type, exc_value, exc_tb):
        try:
            _fflog(f"[CRASH] {exc_type.__name__}: {exc_value!r}\n"
                   + "".join(_tb.format_exception(exc_type, exc_value, exc_tb)))
        except Exception:
            pass
        try:
            _prev_excepthook(exc_type, exc_value, exc_tb)
        except Exception:
            pass

    sys.excepthook = _sys_excepthook
except Exception:
    pass
