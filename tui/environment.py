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
from pathlib import Path

# --- Environment Setup ---
os.environ['FF_FAKE'] = '1'
os.environ['FF_TUI_ENABLE_CACHE'] = '1'
REPO_ROOT = Path(__file__).resolve().parent.parent

# Save real streams
real_stdout = sys.__stdout__
real_stderr = sys.__stderr__

# Redirect standard output and error to log file
log_path = REPO_ROOT / 'fanfilm_tui.log'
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
sys.path.insert(0, str(ADDON_DIR))

import lib  # noqa: E402  (dokłada lib/3rd i lib/native/kodi_shim do sys.path)
lib.FAKE = True

from lib.native import compat  # noqa: E402
compat.apply()
