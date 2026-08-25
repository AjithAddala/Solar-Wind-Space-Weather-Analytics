"""Port of src/hooks/useStormDetail.js — shock-aligned storm windows.

Two storms rarely line up on the calendar in any useful way, so the compare
overlay re-indexes both around the moment the shock actually arrived: the
steepest positive hourly jump in dynamic pressure in the 48 h before the
SYM-H minimum. After this, index 0 is the shock for both storms.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

import numpy as np
import pandas as pd
import streamlit as st

from api_client import fetch_window

DISPLAY_BEFORE = 12   # hours shown before the detected shock
DISPLAY_AFTER = 72    # hours shown after
SHOCK_LOOKBACK = 48   # how far back to search for the steepest Pdyn rise


def _add_days(iso_day: str, days: int) -> str:
    return (date.fromisoformat(iso_day) + timedelta(days=days)).isoformat()


def _strip_z(s: str) -> str:
    return s[:-1] if s.endswith('Z') else s


def find_shock_index(pdyn: np.ndarray, peak_idx: int, lookback: int) -> int:
    """Steepest positive hourly delta-Pdyn at or before peak_idx.

    Hours where either end of the difference is missing are skipped rather
    than treated as zero, so a data gap can't masquerade as a pressure jump.
    """
    best, idx = -np.inf, None
    start = max(1, peak_idx - lookback)
    for i in range(start, peak_idx + 1):
        a, b = pdyn[i - 1], pdyn[i]
        if np.isnan(a) or np.isnan(b):
            continue
        if b - a > best:
            best, idx = b - a, i
    return peak_idx if idx is None else idx


@st.cache_data(show_spinner=False)
def load_storm_detail(storm_id: int, start: str, end: str, peak_time: str) -> Optional[pd.DataFrame]:
    """Fetch a storm's padded window and re-index it so `i` is hours from shock.

    Takes scalars rather than the storm dict so @st.cache_data can hash it.
    """
    rows = fetch_window(_add_days(_strip_z(start)[:10], -1),
                        _add_days(_strip_z(end)[:10], 5))
    if rows.empty:
        return None

    series = rows.reset_index(drop=True).copy()
    series['t'] = pd.to_datetime(series['datetime'])

    peak_raw = _strip_z(peak_time)
    match = series.index[series['datetime'] == peak_raw]
    if len(match):
        peak_idx = int(match[0])
    else:
        peak_idx = int((series['t'] - pd.Timestamp(peak_raw)).abs().values.argmin())

    pdyn = pd.to_numeric(series['pdyn_computed_nPa'], errors='coerce').to_numpy(dtype=float)
    shock_idx = find_shock_index(pdyn, peak_idx, SHOCK_LOOKBACK)

    lo = max(0, shock_idx - DISPLAY_BEFORE)
    hi = min(len(series) - 1, shock_idx + DISPLAY_AFTER)
    windowed = series.iloc[lo:hi + 1].copy()
    windowed['i'] = np.arange(lo, hi + 1) - shock_idx
    return windowed.reset_index(drop=True)


def detail_for(storm: Optional[dict]) -> Optional[pd.DataFrame]:
    if not storm:
        return None
    return load_storm_detail(storm['id'], storm['start'], storm['end'], storm['peak_time'])
