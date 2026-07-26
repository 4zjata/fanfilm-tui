import tui.environment
from lib.ff.info import ffinfo
from lib.defs import MediaRef
from lib.api.anilist import resolve_anilist_to_tmdb

with open('scratch_output.txt', 'w') as f:
    res = resolve_anilist_to_tmdb(9253, 1)
    f.write(f"resolve_anilist_to_tmdb returned: {res}\n")

    if res:
        tmdb_id, tmdb_season, tmdb_episode, resolved_title = res
        tmdb_ref = MediaRef('show', tmdb_id, season=tmdb_season, episode=tmdb_episode)
        f.write(f"Creating MediaRef: {tmdb_ref}\n")
        real_ffitem = ffinfo.get_item(tmdb_ref)
        if real_ffitem:
            f.write(f"Got FFItem: {real_ffitem.title}\n")
            vtag = real_ffitem.getVideoInfoTag()
            f.write(f"IMDB: {vtag.getUniqueID('imdb')}\n")
            f.write(f"TMDB: {vtag.getUniqueID('tmdb')}\n")
        else:
            f.write("Got None from ffinfo.get_item\n")
