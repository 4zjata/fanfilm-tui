"""Bootstrap środowiska FanFilm dla testów.

Importuje `tui.environment` (jedyne miejsce, które zna układ sys.path
i mocki Kodi), a następnie przywraca stdout/stderr, które environment
przekierowuje do pliku logu — pytest musi widzieć własne strumienie.
"""
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

_orig_stdout, _orig_stderr = sys.stdout, sys.stderr
import tui.environment  # noqa: F401,E402  — MUSI być pierwsze (sys.path + mocki Kodi)
sys.stdout, sys.stderr = _orig_stdout, _orig_stderr
