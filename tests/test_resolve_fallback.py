# -*- coding: utf-8 -*-
"""
Unit tests for resolve auto-fallback (Etap D).

`resolve_first_working` is the pure core of the "always resolves" behaviour: it
walks an ordered candidate list and returns the first source that resolves, so a
dead link transparently falls through to the next best source.
"""

import types

from tui.helpers import resolve_first_working


class _FakeSource:
    def __init__(self, provider):
        self.provider = provider
        self.ffitem = object()


class _FakeSF:
    """Stub `sources` whose resolve_source returns a scripted sequence."""

    def __init__(self, results):
        self._results = list(results)
        self._i = 0
        self.getconstants_calls = 0

    def getConstants(self, *, ffitem):
        self.getconstants_calls += 1

    def resolve_source(self, source):
        r = self._results[self._i]
        self._i += 1
        if isinstance(r, Exception):
            raise r
        return r


def test_returns_first_working_after_failures():
    sf = _FakeSF([None, None, "http://ok"])
    cands = [_FakeSource("a"), _FakeSource("b"), _FakeSource("c")]
    resolved, chosen, attempts = resolve_first_working(sf, cands)
    assert resolved == "http://ok"
    assert chosen is cands[2]
    assert attempts == 3


def test_first_source_wins_immediately():
    sf = _FakeSF(["http://first"])
    cands = [_FakeSource("a"), _FakeSource("b")]
    resolved, chosen, attempts = resolve_first_working(sf, cands)
    assert resolved == "http://first"
    assert chosen is cands[0]
    assert attempts == 1


def test_all_fail_returns_none():
    sf = _FakeSF([None, None, None])
    cands = [_FakeSource("a"), _FakeSource("b"), _FakeSource("c")]
    resolved, chosen, attempts = resolve_first_working(sf, cands)
    assert resolved is None
    assert chosen is None
    assert attempts == 3


def test_exception_is_treated_as_failure():
    sf = _FakeSF([RuntimeError("boom"), "http://ok"])
    cands = [_FakeSource("a"), _FakeSource("b")]
    resolved, chosen, attempts = resolve_first_working(sf, cands)
    assert resolved == "http://ok"
    assert chosen is cands[1]


def test_max_attempts_caps_iteration():
    sf = _FakeSF([None, None, "http://ok"])  # would succeed on 3rd
    cands = [_FakeSource(str(i)) for i in range(5)]
    resolved, chosen, attempts = resolve_first_working(sf, cands, max_attempts=2)
    assert resolved is None
    assert attempts == 2


def test_progress_callback_and_cancellation():
    calls = []
    sf = _FakeSF([None, None, "http://ok"])
    cands = [_FakeSource("a"), _FakeSource("b"), _FakeSource("c")]

    # cancel before the 2nd attempt
    state = {"n": 0}

    def is_cancelled():
        state["n"] += 1
        return state["n"] > 1

    resolved, chosen, attempts = resolve_first_working(
        sf, cands, on_progress=lambda i, n, s: calls.append((i, n, s.provider)),
        is_cancelled=is_cancelled,
    )
    assert resolved is None  # cancelled
    assert calls[0] == (1, 3, "a")


def test_empty_candidates():
    sf = _FakeSF([])
    resolved, chosen, attempts = resolve_first_working(sf, [])
    assert resolved is None and chosen is None and attempts == 0
