"""Proces-globalny stan aplikacji.

- Współdzielony magazyn właściwości okien per window-id. W Kodi
  `Window(10000)` to trwały, globalny worek właściwości; mock tworzył ZA
  KAŻDYM RAZEM świeży obiekt z pustym dict, przez co sygnalizacja
  downloadera (flagi aktywności/przerwania) nigdy nie propagowała.
- Globalny sygnał zamknięcia aplikacji (odpowiednik abortRequested Kodi).
"""
from __future__ import annotations

import threading
from collections import defaultdict
from typing import Dict

_lock = threading.RLock()
_window_properties: Dict[int, Dict[str, str]] = defaultdict(dict)

#: Globalny event zamknięcia — ustawiany przy wyjściu aplikacji.
abort_event = threading.Event()


def window_properties(window_id: int) -> Dict[str, str]:
    """Zwróć WSPÓLNY słownik właściwości danego okna (Kodi: Window(id))."""
    with _lock:
        return _window_properties[window_id]


def request_abort() -> None:
    """Zażądaj zamknięcia (odpowiednik zamykania Kodi)."""
    abort_event.set()


def abort_requested() -> bool:
    return abort_event.is_set()


def wait_for_abort(timeout: float | None = None) -> bool:
    """Czekaj na zamknięcie; True gdy zażądano zamknięcia."""
    return abort_event.wait(timeout) if timeout is not None else abort_event.wait()
