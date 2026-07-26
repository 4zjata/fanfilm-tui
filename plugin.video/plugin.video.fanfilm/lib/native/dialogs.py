"""Natywne dialogi z hakiem rejestracji frontendu.

Domyślne zachowanie (bez frontendu) = auto-potwierdzanie, jak dawny
`TUIDialogMock` z tui/environment.py: yesno→True, ok→True, yesnocustom→2.
TUI może zarejestrować własny handler (`register_dialog_handler`), aby
pokazywać prawdziwe modale Textual.
"""
from __future__ import annotations

import threading
from typing import Any, List, Optional, Protocol


class DialogHandler(Protocol):
    """Interfejs frontendu dialogów (implementowany przez TUI)."""

    def yesno(self, heading: str, message: str, nolabel: str = '', yeslabel: str = '') -> bool: ...
    def ok(self, heading: str, message: str) -> bool: ...
    def yesnocustom(self, heading: str, message: str, customlabel: str = '', **kwargs: Any) -> int: ...
    def select(self, heading: str, items: List[Any]) -> int: ...
    def input(self, heading: str, default: str = '') -> str: ...
    def notification(self, heading: str, message: str, icon: str = '', time: int = 0, sound: bool = True) -> None: ...


_handler: Optional[DialogHandler] = None


def register_dialog_handler(handler: Optional[DialogHandler]) -> None:
    """Zarejestruj frontend dialogów (None = wróć do auto-potwierdzania)."""
    global _handler
    _handler = handler


def _call(name: str, default: Any, *args: Any, **kwargs: Any) -> Any:
    if _handler is not None:
        method = getattr(_handler, name, None)
        if method is not None:
            try:
                return method(*args, **kwargs)
            except Exception:
                pass
    return default


class Dialog:
    """Zgodny z xbmcgui.Dialog; deleguje do handlera lub auto-potwierdza."""

    def yesno(self, heading: str, message: str, nolabel: str = '', yeslabel: str = '',
              autoclose: int = 0, defaultbutton: int = 0) -> bool:
        return bool(_call('yesno', True, heading, message, nolabel=nolabel, yeslabel=yeslabel))

    def yesnocustom(self, heading: str, message: str, customlabel: str = '', *args: Any, **kwargs: Any) -> int:
        return int(_call('yesnocustom', 2, heading, message, customlabel=customlabel))

    def ok(self, heading: str, message: str) -> bool:
        return bool(_call('ok', True, heading, message))

    def select(self, heading: str, list: List[Any], autoclose: int = 0, preselect: int = -1, useDetails: bool = False) -> int:  # noqa: A002
        return int(_call('select', -1, heading, list))

    def multiselect(self, heading: str, options: List[Any], autoclose: int = 0,
                    preselect: Optional[List[int]] = None, useDetails: bool = False) -> Optional[List[int]]:
        return None

    def contextmenu(self, list: List[str]) -> int:  # noqa: A002
        return int(_call('select', -1, '', list))

    def input(self, heading: str, defaultt: str = '', type: int = 0, option: int = 0, autoclose: int = 0) -> str:  # noqa: A002
        return str(_call('input', '', heading, defaultt))

    def numeric(self, type: int, heading: str, defaultt: str = '', bHiddenInput: bool = False) -> str:  # noqa: A002
        return str(_call('input', defaultt, heading, defaultt))

    def browse(self, type: int, heading: str, shares: str, mask: str = '', useThumbs: bool = False,  # noqa: A002
               treatAsFolder: bool = False, defaultt: str = '', enableMultiple: bool = False) -> Any:
        return defaultt

    def browseSingle(self, type: int, heading: str, shares: str, mask: str = '', useThumbs: bool = False,  # noqa: A002
                     treatAsFolder: bool = False, defaultt: str = '') -> str:
        return defaultt

    def browseMultiple(self, type: int, heading: str, shares: str, mask: str = '', useThumbs: bool = False,  # noqa: A002
                       treatAsFolder: bool = False, defaultt: str = '') -> List[str]:
        return [defaultt] if defaultt else []

    def notification(self, heading: str, message: str, icon: str = '', time: int = 5000, sound: bool = True) -> None:
        _call('notification', None, heading, message, icon=icon, time=time, sound=sound)

    def textviewer(self, heading: str, text: str, usemono: bool = False) -> None:
        _call('ok', True, heading, text)

    def colorpicker(self, heading: str, selectedcolor: str = '', colorfile: str = '', colorlist: Optional[List[Any]] = None) -> str:
        return selectedcolor


class _DialogProgressBase:
    """Wspólna baza progres-dialogów; stan lokalny + opcjonalny handler."""

    def __init__(self) -> None:
        self._heading = ''
        self._message = ''
        self._percent = 0
        self._closed = False
        self._canceled = threading.Event()

    def create(self, heading: str, message: str = '') -> None:
        self._heading = heading
        self._message = message
        self._closed = False
        self._canceled.clear()

    def close(self) -> None:
        self._closed = True

    def cancel(self) -> None:
        """Frontend może anulować dialog (np. Esc w TUI)."""
        self._canceled.set()


class DialogProgress(_DialogProgressBase):

    def update(self, percent: int, message: str = '') -> None:
        self._percent = percent
        if message:
            self._message = message

    def iscanceled(self) -> bool:
        return self._canceled.is_set() or self._closed


class DialogProgressBG(_DialogProgressBase):

    def deallocating(self) -> None:
        pass

    def update(self, percent: int = 0, heading: str = '', message: str = '') -> None:
        self._percent = percent
        if heading:
            self._heading = heading
        if message:
            self._message = message

    def isFinished(self) -> bool:
        return self._closed
