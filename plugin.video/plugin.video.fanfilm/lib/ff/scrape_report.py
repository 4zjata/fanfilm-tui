# -*- coding: utf-8 -*-
"""
FanFilm - structured per-provider scrape report.

Kills silent scraper failures: instead of `except Exception: pass` swallowing a
crashing provider (which then contributes zero sources with no visible trace),
every provider run records its outcome here so the TUI (ScraperStatusScreen) and
the health harness (scripts/provider_health.py) can show what actually happened.
"""

from __future__ import annotations

import traceback as _traceback
from dataclasses import dataclass, field
from typing import Optional

#: pending  - seeded, provider not run yet
#: ok       - returned >=1 source
#: empty    - ran cleanly but returned 0 sources
#: error    - raised an exception
#: timeout  - still alive when the scrape deadline hit
#: cached   - results served from the rel_src cache
#: cancelled- ThreadCanceled (user cancelled / abort)
Status = str


@dataclass
class ProviderReport:
    name: str
    status: Status = "pending"
    n_sources: int = 0
    elapsed: float = 0.0
    error: Optional[str] = None       # repr(exc) — short, for the table
    traceback: Optional[str] = None   # full tb — for the advanced screen / harness

    def set_error(self, exc: BaseException) -> None:
        self.status = "error"
        self.error = repr(exc)
        self.traceback = "".join(
            _traceback.format_exception(type(exc), exc, exc.__traceback__)
        )
