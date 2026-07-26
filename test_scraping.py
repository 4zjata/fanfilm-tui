import sys
import os
import logging

# Set up environment
sys.path.insert(0, os.path.abspath('plugin.video/plugin.video.fanfilm'))
import tui.environment
from lib.ff.info import ffinfo
from lib.defs import MediaRef
from lib.api.anilist import resolve_anilist_to_tmdb, get_anilist_episodes, get_anilist_media_details, FFItem

# Let's mock a TV show item
anilist_id = 151807 # Solo Leveling
print("Fetching anime episodes...")
episodes = get_anilist_episodes(anilist_id)

show_ref = MediaRef('show', anilist_id)
show_item = FFItem(show_ref)
show_item.is_anilist = True
show_item.anilist_id = anilist_id
details = get_anilist_media_details(anilist_id)
if details:
    show_item.title = details.title
print(f"Show title: {show_item.title}")

# Pick episode 1
ep = episodes[0]
ep.show_item = show_item

print(f"Episode: {ep.title}")

# Simulate what ScrapingScreen does
ffitem = ep
if getattr(ffitem, 'is_anilist', False):
    resolved = resolve_anilist_to_tmdb(ffitem.anilist_id, ffitem.episode)
    if resolved:
        tmdb_id, tmdb_season, tmdb_episode, resolved_title = resolved
        tmdb_ref = MediaRef('show', tmdb_id, season=tmdb_season, episode=tmdb_episode)
        real_ffitem = ffinfo.get_item(tmdb_ref)
        if real_ffitem:
            # We copy show_item over since ScrapingScreen uses getattr(ffitem, 'show_item')
            real_ffitem.show_item = ffitem.show_item
            ffitem = real_ffitem
            ffitem.keywords = ['210024']

vtag = ffitem.getVideoInfoTag()
itype = 'show' if (ffitem.ref.is_episode or ffitem.ref.is_show) else 'movie'

show_item = getattr(ffitem, 'show_item', None)
tvshow_title = vtag.getEnglishTvShowTitle()
if not tvshow_title and show_item:
    tvshow_title = show_item.title
if not tvshow_title:
    tvshow_title = ffitem.title

imdb = vtag.getUniqueID('imdb')
tmdb = vtag.getUniqueID('tmdb')
if itype == 'show':
    if show_item:
        show_vtag = show_item.getVideoInfoTag()
        imdb = imdb or show_vtag.getUniqueID('imdb')
        tmdb = tmdb or show_vtag.getUniqueID('tmdb')
    
    # fallback to ref
    if not tmdb and getattr(ffitem, 'ref', None) and getattr(ffitem.ref, 'tmdb', None):
        tmdb = str(ffitem.ref.tmdb)
    if not imdb and getattr(ffitem, 'ref', None) and getattr(ffitem.ref, 'imdb', None):
        imdb = str(ffitem.ref.imdb)

query = {
    'title': vtag.getEnglishTitle() or vtag.getOriginalTitle() or ffitem.title,
    'localtitle': ffitem.title,
    'originalname': vtag.getOriginalTitle(),
    'year': vtag.getYear() or (show_item.year if show_item else None),
    'imdb': imdb,
    'tmdb': tmdb,
    'season': ffitem.season,
    'episode': ffitem.episode,
    'tvshowtitle': tvshow_title if itype == 'show' else '',
    'premiered': str(ffitem.date or ''),
    'ffitem': ffitem,
}

print("QUERY DICT:")
for k, v in query.items():
    print(f"  {k}: {v}")

from lib.ff.sources import sources
sf = sources()
sf.getConstants(ffitem=ffitem)
found = sf.get_sources(**query)
print("FOUND SOURCES:", len(found))
for src in found:
    print(src)
