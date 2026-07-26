# -*- coding: utf-8 -*-
"""
Thin network smoke test around the provider-health harness.

Asserts the *shape* of the report (every scanned provider gets a ProviderReport
with a known status), NOT that any given provider succeeds — provider success is
inherently flaky and is what the harness itself is for. This keeps the harness
from silently rotting.
"""

import importlib.util
from pathlib import Path

import pytest

pytestmark = pytest.mark.network

_HARNESS = Path(__file__).resolve().parent.parent / "scripts" / "provider_health.py"

VALID_STATUSES = {"pending", "ok", "empty", "error", "timeout", "cached", "cancelled"}


def _load_harness():
    spec = importlib.util.spec_from_file_location("provider_health", _HARNESS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_harness_movie_report_shape():
    ph = _load_harness()
    label, reports, _resolve = ph.run_title(
        "movie", timeout=30, resolve_n=0, force_all=True, only=None
    )
    assert reports, f"no provider reports for {label}"
    assert len(reports) > 20, f"expected many providers, got {len(reports)}"
    for name, rep in reports.items():
        assert rep.name == name
        assert rep.status in VALID_STATUSES, f"{name}: bad status {rep.status!r}"
        assert rep.n_sources >= 0
        assert rep.elapsed >= 0.0
    # a globally popular movie should yield sources from at least a couple providers
    with_sources = [r for r in reports.values() if r.n_sources > 0]
    assert with_sources, "no provider returned any source for The Dark Knight"


def test_harness_restores_global_flags():
    ph = _load_harness()
    from lib.ff.sources import sources as sources_cls

    before = (sources_cls.SKIP_SOURCE_CACHE, sources_cls.FORCE_ALL_PROVIDERS,
              sources_cls.DEBUG_SINGLE_PROVIDER)
    ph.run_title("movie", timeout=15, resolve_n=0, force_all=True, only=None)
    after = (sources_cls.SKIP_SOURCE_CACHE, sources_cls.FORCE_ALL_PROVIDERS,
             sources_cls.DEBUG_SINGLE_PROVIDER)
    assert before == after, "harness leaked global scrape flags"
