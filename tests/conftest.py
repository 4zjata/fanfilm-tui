"""Bootstrap środowiska FanFilm dla testów.

Importuje `tui.environment` (jedyne miejsce, które zna układ sys.path
i mocki Kodi), a następnie przywraca stdout/stderr, które environment
przekierowuje do pliku logu — pytest musi widzieć własne strumienie.
"""
import os
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

# Never read or overwrite the user's Kodi/TUI profile during tests.
_test_profile = tempfile.TemporaryDirectory(prefix='fanfilm-tests-')
os.environ['FF_PROFILE_DIR'] = _test_profile.name

_orig_stdout, _orig_stderr = sys.stdout, sys.stderr
import tui.environment  # noqa: F401,E402  — MUSI być pierwsze (sys.path + mocki Kodi)
sys.stdout, sys.stderr = _orig_stdout, _orig_stderr
