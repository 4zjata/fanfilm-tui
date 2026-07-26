"""Szim `pyxbmct` — atrapa GUI (dawniej mockowane w tui/environment.py).

Kod okien pyxbmct (downloader `MyAddon`) nie jest renderowany poza Kodi;
klasy istnieją tylko po to, by importy i konstrukcje nie rzucały.
"""
from typing import Any


class _Base:
    def __init__(self, *args: Any, **kwargs: Any) -> None: ...

    def __getattr__(self, name: str) -> Any:  # dowolna metoda GUI = no-op
        def _noop(*args: Any, **kwargs: Any) -> None: ...
        return _noop


class AddonDialogWindow(_Base): ...


class AddonFullWindow(_Base): ...


class BlankRightList(_Base): ...


class Button(_Base): ...


class Label(_Base): ...


class TextBox(_Base): ...


class Image(_Base): ...


class List(_Base): ...


class Slider(_Base): ...


class Edit(_Base): ...


class RadioButton(_Base): ...


ALIGN_LEFT = 0
ALIGN_RIGHT = 1
ALIGN_CENTER_X = 2
ALIGN_CENTER_Y = 4
ALIGN_CENTER = 6
ALIGN_TRUNCATED = 8
ALIGN_JUSTIFIED = 10
