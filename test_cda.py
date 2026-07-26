import tui.environment
from lib.sources.pl.cda import source
from lib.ff.source_utils import ShowDataDict

src = source()
show_dict = src.tvshow('', '', 'Steins;Gate', 'Steins;Gate', [], '2011')
with open('test_cda_out.txt', 'w') as f:
    f.write(f"show_dict: {show_dict}\n")
    urls = src.episode(show_dict, '', '', 'Turning Point', '2011-04-06', '1', '1')
    f.write(f"urls: {urls}\n")
