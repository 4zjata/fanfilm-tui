# -*- coding: utf-8 -*-
"""
Regression lock for filman `_find_in_episodes`.

Filman stores anime as a single season (s01eNNN). Position-based indexing on a
lexicographically-sorted key list is broken for episode numbers >99 (s01e999
sorts *after* s01e1155). The fix uses dict lookup keyed by the absolute episode
number; this test fails if anyone reverts to sort/position indexing.
"""

import types

from lib.sources.pl.filman import source as FilmanSource
from lib.ff import source_utils
from const import const


def _make_ffitem(anime: bool):
    keywords = [const.sources.check_anime] if anime else []
    show_item = types.SimpleNamespace(keywords=keywords)
    return types.SimpleNamespace(show_item=show_item)


def _episodes(n):
    # single-season anime layout s01eNNN, keys built exactly like production
    return [
        (source_utils.format_episode_key(1, i), f"http://filman/ep/{i}")
        for i in range(1, n + 1)
    ]


def test_is_anime_stub_recognised():
    # Guards the test's own premise: the anime stub must read as anime.
    assert source_utils.is_anime(_make_ffitem(anime=True)) is True
    assert source_utils.is_anime(_make_ffitem(anime=False)) is False


def test_anime_absolute_lookup_beyond_99():
    src = FilmanSource()
    src.ffitem = _make_ffitem(anime=True)
    eps = _episodes(1200)
    # TMDB season/episode (s05e12) is absent from filman's s01eNNN map, so the
    # scraper must fall back to the absolute number (999) via dict lookup.
    res = src._find_in_episodes(eps, "Show", "s05e12", 999)
    assert res is not None
    assert res[0] == "http://filman/ep/999", "absolute episode 999 must map to its own url, not a lexicographic neighbour"


def test_anime_absolute_lookup_1155():
    src = FilmanSource()
    src.ffitem = _make_ffitem(anime=True)
    eps = _episodes(1200)
    res = src._find_in_episodes(eps, "Show", "s05e40", 1155)
    assert res is not None
    assert res[0] == "http://filman/ep/1155"


def test_direct_key_lookup_non_anime():
    src = FilmanSource()
    src.ffitem = _make_ffitem(anime=False)
    eps = _episodes(50)
    res = src._find_in_episodes(eps, "Show", "s01e05", 5)
    assert res is not None
    assert res[0] == "http://filman/ep/5"


def test_missing_episode_returns_none():
    src = FilmanSource()
    src.ffitem = _make_ffitem(anime=True)
    eps = _episodes(100)
    res = src._find_in_episodes(eps, "Show", "s05e99", 999)
    assert res is None
