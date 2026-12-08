"""Łatki zgodności środowiska (przeniesione z tui/environment.py).

Wywoływane raz na starcie aplikacji przez `apply()`.
"""
from __future__ import annotations


def apply_py313_requests_patch() -> None:
    """Uzupełnij anotacje requests.models pod get_type_hints w Python 3.13."""
    try:
        import datetime
        import typing

        import requests.adapters
        import requests.cookies
        import requests.models
        requests.models.RequestsCookieJar = requests.cookies.RequestsCookieJar
        requests.models.HTTPAdapter = requests.adapters.HTTPAdapter
        requests.models.Any = typing.Any
        requests.models.Literal = typing.Literal
        requests.models.datetime = datetime
    except Exception:
        pass


def apply() -> None:
    apply_py313_requests_patch()
