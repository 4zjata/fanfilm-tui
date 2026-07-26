"""Natywny sink logowania (zastępuje `xbmc.log`).

Pisze do pliku wskazanego przez FF_LOG_PATH; opcjonalny callback pozwala
frontendowi (TUI/dev) przechwytywać logi na żywo.
"""
from __future__ import annotations

import os
import sys
import time
from typing import Callable, Optional

LOGDEBUG = 0
LOGINFO = 1
LOGWARNING = 2
LOGERROR = 3
LOGFATAL = 4
LOGNONE = 5

_LEVEL_NAMES = {0: 'DEBUG', 1: 'INFO', 2: 'WARNING', 3: 'ERROR', 4: 'FATAL'}

_print_log_cb: Optional[Callable[[str, int], None]] = None


def set_log_callback(cb: Optional[Callable[[str, int], None]]) -> None:
    """Zarejestruj callback obserwujący logi (np. panel dev w TUI)."""
    global _print_log_cb
    _print_log_cb = cb


def log(msg: str, level: int = LOGDEBUG) -> None:
    if _print_log_cb:
        try:
            _print_log_cb(msg, level)
        except Exception:
            pass
    try:
        log_path = os.environ.get('FF_LOG_PATH', 'fanfilm_tui.log')
        with open(log_path, 'a', encoding='utf-8') as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}][{_LEVEL_NAMES.get(level, '?')}] {msg}\n")
    except Exception:
        pass
    print(msg, file=sys.stderr)
