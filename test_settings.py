import os
import sys
from pathlib import Path
REPO_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(REPO_ROOT / 'plugin.video' / 'plugin.video.fanfilm'))
sys.path.insert(0, str(REPO_ROOT / 'plugin.video' / 'plugin.video.fanfilm' / 'lib'))
os.environ['FF_FAKE'] = '1'
import tui.environment
from lib.ff.settings import settings
print("Docchi enabled:", settings.getBool("provider.docchi"))
print("Seadex enabled:", settings.getBool("provider.seadex"))
