import sys
import os
from pathlib import Path
REPO_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(REPO_ROOT / 'plugin.video' / 'plugin.video.fanfilm'))
sys.path.insert(0, str(REPO_ROOT / 'plugin.video' / 'plugin.video.fanfilm' / 'lib'))
os.environ['FF_FAKE'] = '1'

import tui.environment
from lib.sources.pl.docchi import source as docchi_source
from lib.sources.en.seadex import source as seadex_source
class FakeFFItem:
    def __init__(self):
        self.mal_id = 58000
        self.anilist_id = 174828
        self.is_anilist = True
        self.season = "1"
        self.episode = "1"
        self.keywords = []
        self.show_item = self

ffitem = FakeFFItem()

print("Testing Docchi...")
docchi = docchi_source()
docchi.ffitem = ffitem
url = docchi.tvshow("", "", "Mushoku Tensei III", "Mushoku Tensei III", [], "2026")
print("docchi.tvshow:", url)
ep_url = docchi.episode(url, "", "", "Burn Bright, Mad Dog", "", "1", "1")
print("docchi.episode:", ep_url)
sources = docchi.sources(ep_url, [], [])
print("docchi.sources:", sources)

print("\nTesting Seadex...")
seadex = seadex_source()
seadex.ffitem = ffitem
url = seadex.tvshow("", "", "Mushoku Tensei III", "Mushoku Tensei III", [], "2026")
print("seadex.tvshow:", url)
ep_url = seadex.episode(url, "", "", "Burn Bright, Mad Dog", "", "1", "1")
print("seadex.episode:", ep_url)
sources = seadex.sources(ep_url, [], [])
print("seadex.sources:", sources)
