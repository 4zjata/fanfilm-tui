"""Kontrakt scrapera end-to-end (sieciowy): 1×pl (docchi) i 1×en (seadex).

Asercje celowo luźne (strony się zmieniają): sprawdzamy kształt wyników,
nie konkretne treści. Stały tytuł: Frieren (MAL 52991 / AniList 154587),
zakończone, dobrze zindeksowane anime.
"""
import pytest

pytestmark = pytest.mark.network


class _FakeFFItem:
    mal_id = 52991
    anilist_id = 154587
    is_anilist = True
    season = '1'
    episode = '1'
    # is_anime() wymaga const.sources.check_anime ('anime') w keywords
    keywords = ['anime']

    def __init__(self):
        self.show_item = self


def _assert_sources_shape(items):
    assert isinstance(items, list)
    for it in items:
        assert 'url' in it and it['url'], it
        assert 'quality' in it, it


def test_docchi_chain():
    from lib.defs import MediaRef, VideoIds
    from lib.ff.info import ffinfo
    from lib.sources.pl.docchi import source as docchi_source
    p = docchi_source()
    # Kitsu's cour mapping needs dates and absolute episode numbering from a
    # real episode, as provided by the TUI (Frieren's TMDB series is 209867).
    p.ffitem = ffinfo.get_item(MediaRef('show', VideoIds.ffid_from_tmdb_id(209867), season=1, episode=1))
    assert p.ffitem is not None and p.ffitem.show_item is not None
    url = p.tvshow('', '', 'Sousou no Frieren', 'Frieren: Beyond Journey\'s End', [], '2023')
    assert url, 'docchi.tvshow nie znalazł serii'
    ep = p.episode(url, '', '', '', '', '1', '1')
    assert ep, 'docchi.episode nie znalazł odcinka'
    _assert_sources_shape(p.sources(ep, [], []))


def test_seadex_chain():
    from lib.sources.en.seadex import source as seadex_source
    p = seadex_source()
    p.ffitem = _FakeFFItem()
    url = p.tvshow('', '', 'Sousou no Frieren', 'Frieren: Beyond Journey\'s End', [], '2023')
    assert url, 'seadex.tvshow nie zwrócił uchwytu'
    ep = p.episode(url, '', '', '', '', '1', '1')
    assert ep, 'seadex.episode nie zwrócił uchwytu'
    _assert_sources_shape(p.sources(ep, [], []))
