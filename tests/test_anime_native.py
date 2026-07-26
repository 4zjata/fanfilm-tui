"""Regres natywnej ścieżki anime: AniList → TMDB → ffinfo.get_item.

To jest łańcuch, który wcześniej padał (`get_item` → None), bo WIP budował
MediaRef z surowym ID TMDB zamiast VideoIds.ffid_from_tmdb_id.
Stały tytuł: Sousou no Frieren (AniList 154587).
"""
import pytest

pytestmark = pytest.mark.network

FRIEREN_ANILIST = 154587


def test_resolve_anilist_to_tmdb_and_get_item():
    from lib.api.anilist import resolve_anilist_to_tmdb
    from lib.defs import MediaRef, VideoIds
    from lib.ff.info import ffinfo

    resolved = resolve_anilist_to_tmdb(FRIEREN_ANILIST, 1)
    assert resolved, 'resolve_anilist_to_tmdb nie zwrócił mapowania'
    tmdb_id, season, episode, title = resolved
    assert int(tmdb_id) > 0
    assert season >= 1 and episode >= 1

    ref = MediaRef('show', VideoIds.ffid_from_tmdb_id(int(tmdb_id)), season=season, episode=episode)
    item = ffinfo.get_item(ref)
    assert item is not None, f'get_item({ref}) zwrócił None'
    assert item.season == season and item.episode == episode

    show = item.show_item
    assert show is not None
    assert 'Frieren' in (show.title or '') or 'Frieren' in (show.getVideoInfoTag().getEnglishTvShowTitle() or '')
