"""Thin client for server/api.py, with Streamlit caching keyed on the range.

Every fetch is memoized by its arguments, so panning the date range re-fetches
once and all five views read the same cached frame.

Note what is *not* here: the old fetchWindow.js requested one extra day and
trimmed the result client-side, because Flask's `end` filter stopped at
midnight. server/api.py fixes that server-side, so these calls pass the range
straight through.
"""
from __future__ import annotations

import os

import pandas as pd
import requests
import streamlit as st

API_BASE = os.environ.get('SW_API_BASE', 'http://127.0.0.1:5001')
TIMEOUT = 120


class ApiError(RuntimeError):
    """Raised for any non-200 or transport failure, with a readable message."""


def _get(path: str, **params):
    url = f'{API_BASE}{path}'
    try:
        r = requests.get(url, params={k: v for k, v in params.items() if v is not None},
                         timeout=TIMEOUT)
    except requests.RequestException as e:
        raise ApiError(f'could not reach {url} — {e.__class__.__name__}') from e
    if not r.ok:
        raise ApiError(f'HTTP {r.status_code} from {path}')
    return r.json()


@st.cache_data(show_spinner=False)
def fetch_window(start: str, end: str) -> pd.DataFrame:
    """Hourly rows from start through end, inclusive of the whole end day."""
    return pd.DataFrame(_get('/api/data', start=start, end=end))


@st.cache_data(show_spinner=False)
def fetch_day(date_str: str) -> pd.DataFrame:
    """One day's 24 hourly rows — unfiltered, for the orbital simulator."""
    return fetch_window(date_str, date_str)


@st.cache_data(show_spinner=False)
def fetch_storm_catalog() -> list[dict]:
    return _get('/api/orbital/storms')


@st.cache_data(show_spinner=False)
def fetch_seasonal(start: str | None = None, end: str | None = None) -> list[dict]:
    return _get('/api/seasonal', start=start, end=end)


@st.cache_data(show_spinner=False)
def fetch_escalation_flow(start: str | None = None, end: str | None = None) -> list[dict]:
    return _get('/api/escalation_flow', start=start, end=end)


@st.cache_data(show_spinner=False)
def fetch_dataset_range() -> dict:
    return _get('/api/range')
