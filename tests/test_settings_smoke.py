"""Smoke systemu ustawień (SettingsManager na fake xbmcaddon)."""
from lib.ff.settings import settings


def test_typed_getters_work():
    # Klucze istniejące w resources/settings.xml — odczyt nie może rzucać.
    assert isinstance(settings.getBool('provider.docchi'), bool)
    assert isinstance(settings.getBool('provider.seadex'), bool)


def test_roundtrip_string():
    key = 'tui.theme'
    original = settings.getString(key)
    try:
        settings.setString(key, 'nord')
        assert settings.getString(key) == 'nord'
    finally:
        settings.setString(key, original)
