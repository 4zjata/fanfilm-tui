"""Kontrakt frameworku providerów źródeł.

Offline: ładuje WSZYSTKIE moduły providerów przez scan_source_modules —
to ćwiczy cały framework (importy, instancjacja, interfejs klasy source)
bez sieci. Padnie, jeśli odsprzęganie od Kodi zepsuje któregokolwiek
scrapera.
"""
from lib.sources import scan_source_modules


def test_scan_source_modules_loads_providers():
    mods = scan_source_modules(ffitem=None)
    assert len(mods) >= 50, f'oczekiwano >=50 providerów, jest {len(mods)}'
    groups = {m.group for m in mods}
    assert {'en', 'pl', 'xx'} <= groups


def test_providers_implement_interface():
    mods = scan_source_modules(ffitem=None)
    for mod in mods:
        provider = mod.provider
        assert callable(getattr(provider, 'sources', None)), mod.name
        assert callable(getattr(provider, 'resolve', None)), mod.name
        has_movie = callable(getattr(provider, 'movie', None))
        has_tv = callable(getattr(provider, 'tvshow', None))
        assert has_movie or has_tv, f'{mod.name}: brak movie() i tvshow()'
