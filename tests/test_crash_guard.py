# -*- coding: utf-8 -*-
"""
Tests for the global TUI crash guard (Etap F).

FanFilmApp._handle_exception must keep the app alive on a stray exception (log +
toast) instead of Textual's default hard-exit, and only give up on a burst of
crashes. We test the override in isolation with a minimal App so we don't boot
the whole FanFilm UI (servers, Discord RPC, etc.).
"""

import pytest
from tui.app import FanFilmApp


class _GuardedApp(FanFilmApp):
    """Subclass so the real _handle_exception (incl. its super() call) resolves.

    on_mount (servers, Discord RPC, …) never runs because we don't call run().
    """

    def __init__(self):
        super().__init__()
        self.notified = []

    def notify(self, *args, **kwargs):
        self.notified.append((args, kwargs))


def _crash(app, err):
    # Textual's real handler builds a rich traceback from sys.exc_info(), so it
    # must be invoked inside an except block — mirror how the message pump calls it.
    try:
        raise err
    except Exception as e:
        app._handle_exception(e)


def test_single_exception_is_swallowed():
    app = _GuardedApp()
    _crash(app, ValueError("boom"))
    assert app._exception is None
    assert app.notified, "expected a user notification"


def test_burst_of_crashes_falls_through_to_exit():
    app = _GuardedApp()
    import time as _t
    orig = _t.monotonic
    try:
        _t.monotonic = lambda: 100.0  # all crashes in one 30s window
        for _ in range(5):
            _crash(app, ValueError("x"))
        last = ValueError("final")
        _crash(app, last)  # 6th within window → real exit path
    finally:
        _t.monotonic = orig
    assert app._exception is last


def test_recovers_after_window_passes():
    app = _GuardedApp()
    import time as _t
    orig = _t.monotonic
    try:
        t = {"v": 0.0}
        _t.monotonic = lambda: t["v"]
        for _ in range(5):
            _crash(app, ValueError("x"))
        t["v"] = 100.0  # jump past the 30s window
        _crash(app, ValueError("later"))
    finally:
        _t.monotonic = orig
    assert app._exception is None
