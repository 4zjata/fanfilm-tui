import sys
import os
import ssl
from pathlib import Path

# Disable SSL verification globally to avoid certificate errors on macOS/local environments
try:
    ssl._create_default_https_context = ssl._create_unverified_context
except AttributeError:
    pass

# Patch requests.models annotations for compatibility with Python 3.13 get_type_hints
try:
    import requests.models
    import requests.cookies
    import requests.adapters
    import typing
    import datetime
    requests.models.RequestsCookieJar = requests.cookies.RequestsCookieJar
    requests.models.HTTPAdapter = requests.adapters.HTTPAdapter
    requests.models.Any = typing.Any
    requests.models.Literal = typing.Literal
    requests.models.datetime = datetime
except Exception:
    pass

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
sys.path.insert(0, str(ADDON_DIR / 'lib'))
sys.path.insert(0, str(ADDON_DIR / 'lib' / '3rd'))
sys.path.insert(0, str(ADDON_DIR / 'lib' / 'fake'))

import types
pyxbmct_mock = types.ModuleType('pyxbmct')
class MockBase: pass
pyxbmct_mock.AddonDialogWindow = MockBase
pyxbmct_mock.BlankRightList = MockBase
sys.modules['pyxbmct'] = pyxbmct_mock

import lib
lib.FAKE = True

from lib.service.fake_client import FakeServiceClient
import lib.service.client as service_client_mod
service_client_mod.service_client = FakeServiceClient()

import xbmcgui
class TUIDialogMock:
    def notification(self, *args, **kwargs): pass
    def yesno(self, *args, **kwargs): return True
    def ok(self, *args, **kwargs): return True
    def yesnocustom(self, *args, **kwargs): return 2
xbmcgui.Dialog = lambda: TUIDialogMock()
