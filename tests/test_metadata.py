"""Golden path metadanych: ffinfo.get_item dla znanych pozycji TMDB.

Uwaga: ffid w MediaRef NIE jest surowym ID TMDB — musi przejść przez
VideoIds.ffid_from_tmdb_id (zakres TMDB = 100_000_000 + id). Surowe małe
ID jest interpretowane jako Kodi DBID i lookup zwraca None.
"""
import pytest

from lib.defs import MediaRef, VideoIds
from lib.ff.info import ffinfo

pytestmark = pytest.mark.network


def test_get_item_movie():
    """The Matrix (TMDB 603)."""
    ref = MediaRef('movie', VideoIds.ffid_from_tmdb_id(603))
    item = ffinfo.get_item(ref)
    assert item is not None
    assert item.year == 1999
    assert 'Matrix' in (item.title or '')


def test_get_item_show():
    """Breaking Bad (TMDB 1396)."""
    ref = MediaRef('show', VideoIds.ffid_from_tmdb_id(1396))
    item = ffinfo.get_item(ref)
    assert item is not None
    assert item.title == 'Breaking Bad'


def test_get_item_raw_tmdb_id_returns_none():
    """Dokumentacja pułapki: surowe ID TMDB ≠ ffid (to jest bug z WIP)."""
    item = ffinfo.get_item(MediaRef('movie', 603))
    assert item is None
