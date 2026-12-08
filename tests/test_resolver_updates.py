"""Resolver fixtures cover current payloads and retained legacy URLs."""
import json
from types import SimpleNamespace

import pytest
from resolveurl.plugins.vidneo import VidneoResolver
from resolveurl.resolver import ResolverError
from lib.ff import resolve_utils
from lib.resolvers import swish


def test_vidneo_current_payload_and_subtitles(monkeypatch):
    resolver = VidneoResolver()
    payload = {'src': '/hls/abc/master.m3u8', 'subtitleTracks': [
        {'label': 'Polski', 'vttPath': '/subs/pl.vtt'}, {'label': None}]}
    html = json.dumps(payload).replace('"', '\\"') + ']}]'
    monkeypatch.setattr(resolver.net, 'http_GET', lambda *a, **kw: SimpleNamespace(content=html))
    url, subtitles = resolver.get_media_url('vidneo.cc', 'abc', subs=True)
    assert url.startswith('https://vidneo.cc/hls/abc/master.m3u8|')
    assert subtitles == {'Polski': 'https://vidneo.cc/api/subs/pl.vtt'}
    assert resolver.get_host_and_id('https://vidneo.cc/abc') == ('vidneo.cc', 'abc')
    assert resolver.get_host_and_id('https://vidneo.cc/e/abc') == ('vidneo.cc', 'abc')


def test_vidneo_legacy_hls_payload(monkeypatch):
    resolver = VidneoResolver()
    monkeypatch.setattr(resolver.net, 'http_GET', lambda *a, **kw: SimpleNamespace(content='/hls/abc/master.m3u8'))
    assert resolver.get_media_url('vidneo.cc', 'abc').startswith('https://vidneo.cc/hls/abc/master.m3u8|')
    monkeypatch.setattr(resolver.net, 'http_GET', lambda *a, **kw: SimpleNamespace(content='invalid payload'))
    with pytest.raises(ResolverError):
        resolver.get_media_url('vidneo.cc', 'abc')


def test_legacy_swish_entry_point_uses_updated_resolver(monkeypatch):
    calls = []
    monkeypatch.setattr(swish, 'resolve_swish', lambda *args: calls.append(args) or 'https://vscdn.xyz/master.m3u8')
    assert resolve_utils.resolve_swish('abc') == 'https://vscdn.xyz/master.m3u8'
    assert calls == [('abc', 'https://stream.vidapi.xyz/')]
