"""Custom upstream resolvers must actually participate in native resolution."""
from types import SimpleNamespace

import pytest

from lib.defs import MediaRef, VideoIds
from lib.ff import sources as sources_module
from lib.ff.item import FFItem
from lib import resolvers
from lib.sources import Source


@pytest.fixture
def selection():
    item = FFItem(MediaRef('movie', VideoIds.ffid_from_tmdb_id(155)))
    source = Source(url='https://wrzucaj.pl/embed/123/v', provider='test', hosting='wrzucaj.pl',
                    ffitem=item, meta={'direct': False})
    core = sources_module.sources()
    core.source_mods = [SimpleNamespace(name='test', provider=SimpleNamespace(resolve=lambda url, **kwargs: url))]
    return core, source


def test_local_resolver_precedes_generic_resolveurl(selection, monkeypatch):
    core, source = selection
    calls = []
    monkeypatch.setattr(resolvers, 'resolve_local', lambda url: calls.append(url) or 'https://cdn.example/video.mp4')
    monkeypatch.setattr(sources_module.resolveurl, 'HostedMediaFile', lambda **kwargs: pytest.fail('generic resolver used despite local success'))
    assert core.resolve_source(source) == 'https://cdn.example/video.mp4'
    assert calls == [source.url]


@pytest.mark.parametrize('enabled', [True, False])
def test_failed_or_disabled_local_resolver_uses_upstream_fallback(selection, monkeypatch, enabled):
    core, source = selection
    calls = []
    monkeypatch.setattr(sources_module, 'const', SimpleNamespace(sources=SimpleNamespace(local_resolvers=enabled)))
    monkeypatch.setattr(resolvers, 'resolve_local', lambda url: calls.append(url))
    hosted = SimpleNamespace(valid_url=lambda: True, resolve=lambda: 'https://cdn.example/fallback.mp4')
    monkeypatch.setattr(sources_module.resolveurl, 'HostedMediaFile', lambda **kwargs: hosted)
    assert core.resolve_source(source) == 'https://cdn.example/fallback.mp4'
    assert calls == ([source.url] if enabled else [])


def test_host_discovery_includes_custom_resolver_domains(monkeypatch):
    item = FFItem(MediaRef('movie', VideoIds.ffid_from_tmdb_id(155)))
    monkeypatch.setattr(resolvers, 'get_local_domains', lambda: ['local.example', 'generic.example'])
    monkeypatch.setattr(sources_module, 'scan_source_modules', lambda **kwargs: [])
    monkeypatch.setattr(sources_module.resolveurl, 'relevant_resolvers', lambda **kwargs: [SimpleNamespace(domains=['generic.example'])])
    core = sources_module.sources()
    core.getConstants(ffitem=item)
    assert core.host_list == ['generic.example', 'local.example']


def test_local_registry_loads_all_current_implementations():
    classes = resolvers.get_resolvers()
    assert {cls.__name__ for cls in classes} == {'DoodStreamResolver', 'UpnResolver', 'WrzucajResolver'}
    assert not resolvers.resolver_load_errors()
