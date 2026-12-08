"""Kontrakt frameworku providerów źródeł.

Offline: ładuje WSZYSTKIE moduły providerów przez scan_source_modules —
to ćwiczy cały framework (importy, instancjacja, interfejs klasy source)
bez sieci. Padnie, jeśli odsprzęganie od Kodi zepsuje któregokolwiek
scrapera.
"""
from lib.sources import scan_source_modules, source_load_errors, provider_paths
from lib.ff.item import FFItem
from lib.defs import MediaRef, VideoIds


def test_scan_source_modules_loads_providers():
    item = FFItem(MediaRef('movie', VideoIds.ffid_from_tmdb_id(603)))
    item.title = 'The Matrix'
    mods = scan_source_modules(ffitem=item, strict=True)
    assert source_load_errors() == {}
    assert all(mod.provider.ffitem is item and not mod.provider.canceled for mod in mods)
    assert len(mods) >= 50, f'oczekiwano >=50 providerów, jest {len(mods)}'
    groups = {m.group for m in mods}
    assert {'en', 'pl', 'xx'} <= groups
    names = {mod.name for mod in mods}
    assert {'torrentio', 'torrentio_anime', 'vidlink', 'seadex', 'playimdb'} <= names
    assert 'vsembed_vidsrc' in {path.stem for _, path in provider_paths()}
    assert {'cinesu', 'filmu', 'fluxtv', 'fourkhdhub', 'kisskh', 'moviebox', 'rivestream', 'miorosubs'} <= names
    assert all(mod.group == 'en' for mod in mods if mod.name in {'netmirror', 'moonflix', 'notorrent'})
    assert not names & {'dulo', 'hdmovix', 'nflixtv', 'vidzee', 'desuonline'}


def test_providers_implement_interface():
    mods = scan_source_modules(ffitem=None)
    for mod in mods:
        provider = mod.provider
        assert callable(getattr(provider, 'sources', None)), mod.name
        assert callable(getattr(provider, 'resolve', None)), mod.name
        has_movie = callable(getattr(provider, 'movie', None))
        has_tv = callable(getattr(provider, 'tvshow', None))
        assert has_movie or has_tv, f'{mod.name}: brak movie() i tvshow()'
