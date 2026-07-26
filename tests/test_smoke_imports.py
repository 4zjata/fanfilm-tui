"""Smoke: import wszystkich modułów lib, na których opiera się TUI.

To jest tripwire regresji dla każdego etapu odsprzęgania od Kodi —
jeśli którykolwiek etap zepsuje import gorącej ścieżki, ten test padnie.
"""
import importlib

import pytest

TUI_FACING_MODULES = [
    'lib.defs',
    'lib.api.anilist',
    'lib.ff.settings',
    'lib.ff.info',
    'lib.ff.tmdb',
    'lib.ff.sources',
    'lib.ff.source_utils',
    'lib.ff.downloader',
    'lib.service.client',
    'lib.service.fake_client',
]


@pytest.mark.parametrize('module_name', TUI_FACING_MODULES)
def test_import(module_name):
    assert importlib.import_module(module_name) is not None


def test_tui_app_imports():
    """Aplikacja TUI (bez uruchamiania)."""
    from tui.app import FanFilmApp  # noqa: F401
