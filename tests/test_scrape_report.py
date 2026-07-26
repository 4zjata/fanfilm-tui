# -*- coding: utf-8 -*-
"""
Unit tests for the per-provider scrape report instrumentation (Etap A.1).

These lock in the contract the TUI ScraperStatusScreen and the provider-health
harness rely on: every provider run leaves a ProviderReport with a status, and a
raising provider is recorded as an error (with traceback) instead of being
silently swallowed by `except Exception: pass`.
"""

from lib.ff.sources import sources
from lib.ff.scrape_report import ProviderReport


def test_provider_report_set_error_captures_repr_and_traceback():
    r = ProviderReport("x")
    try:
        raise ValueError("boom")
    except Exception as exc:
        r.set_error(exc)
    assert r.status == "error"
    assert "boom" in r.error
    assert r.traceback and "ValueError" in r.traceback


def test_record_provider_creates_entry():
    sf = sources()
    sf._record_provider("prov", status="ok", n_sources=2, elapsed=1.25)
    r = sf.provider_reports["prov"]
    assert r.status == "ok"
    assert r.n_sources == 2
    assert r.elapsed == 1.25


def test_record_provider_empty_status():
    sf = sources()
    sf._record_provider("prov", status="empty", n_sources=0)
    assert sf.provider_reports["prov"].status == "empty"
    assert sf.provider_reports["prov"].n_sources == 0


def test_record_provider_error_wins_over_status():
    sf = sources()
    try:
        raise RuntimeError("kaboom")
    except Exception as exc:
        # A concurrent 'empty'/'ok' status must not mask an actual exception.
        sf._record_provider("prov", status="ok", error=exc)
    r = sf.provider_reports["prov"]
    assert r.status == "error"
    assert "kaboom" in r.error


def test_record_provider_updates_in_place():
    sf = sources()
    sf._record_provider("prov", status="pending")
    sf._record_provider("prov", elapsed=3.0)
    sf._record_provider("prov", status="ok", n_sources=5)
    r = sf.provider_reports["prov"]
    assert r.status == "ok"
    assert r.elapsed == 3.0
    assert r.n_sources == 5
    # same object updated, not replaced
    assert len(sf.provider_reports) == 1
