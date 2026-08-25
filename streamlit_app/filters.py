"""Port of src/utils/globalFilters.js — severity/range filtering + daily rollup.

Same thresholds, same field lists, same non-destructive semantics: filtering
nulls out-of-range *fields* while keeping every row, so filtered-out periods
show up as genuine gaps in the line charts instead of being bridged.

The JS version worked row-by-row on plain objects; this works column-wise on
a DataFrame because Streamlit is holding one anyway. The observable result is
identical — see tests/test_filters.py.

Where the JS wrote `null`, this writes NaN into numeric columns (pandas has
no other null for float64) and None into object columns. Plotly treats both
as a break in the line, which is the behaviour the whole non-destructive
filtering scheme exists to produce.
"""
from __future__ import annotations

from typing import Any, Optional

import numpy as np
import pandas as pd

# Wide enough to pass every real value in the 1995-2025 dataset through untouched.
DEFAULT_FILTERS: dict[str, Any] = {
    'severity': {'quiet': True, 'moderate': True, 'intense': True, 'severe': True},
    'speed': [0, 2000],
    'density': [0, 200],
    'bz': [-100, 100],
    'kp': [0, 9],
    'dst': [-700, 200],
    'resolution': 'daily',
}

RANGE_FIELDS = [
    ('flow_speed_kms', 'speed'),
    ('proton_density_ncc', 'density'),
    ('bz_gsm_nT', 'bz'),
    ('kp', 'kp'),
    ('dst_omni', 'dst'),
]

# Every plotted field, nulled when a row's severity is unchecked.
PLOTTED_FIELDS = [
    'flow_speed_kms', 'proton_density_ncc', 'bz_gsm_nT', 'kp', 'dst_omni',
    'pdyn_computed_nPa', 'proton_temp_K', 'imf_mag_scalar_nT', 'sw_type',
]

MEAN_FIELDS = [
    'flow_speed_kms', 'proton_density_ncc', 'pdyn_computed_nPa', 'bz_gsm_nT',
    'imf_mag_scalar_nT', 'proton_temp_K', 'ae_index_nT', 'sym_h_nT',
]


def _strip_z(s: str) -> str:
    """Vestigial: server/api.py emits one consistent ISO format everywhere now.

    Kept so the module still behaves correctly if pointed at the old Flask
    API, whose storm catalog was the one endpoint suffixing timestamps with Z.
    """
    return s[:-1] if isinstance(s, str) and s.endswith('Z') else s


def default_filters() -> dict[str, Any]:
    """A fresh deep-ish copy — callers mutate these in Streamlit session state."""
    out = dict(DEFAULT_FILTERS)
    out['severity'] = dict(DEFAULT_FILTERS['severity'])
    for key in ('speed', 'density', 'bz', 'kp', 'dst'):
        out[key] = list(DEFAULT_FILTERS[key])
    return out


def row_severity(datetimes: pd.Series, storm_catalog: Optional[list[dict]]) -> pd.Series:
    """Which cataloged storm (if any) each timestamp falls inside.

    The JS scanned the catalog linearly per row and took the first hit. The
    catalog is chronological and its entries are contiguous SYM-H runs, so
    they never overlap and "first hit" == "the one hit" — which lets this use
    a binary search instead of a 676 x N scan.
    """
    sev = pd.Series('quiet', index=datetimes.index, dtype=object)
    if not storm_catalog:
        return sev

    catalog = sorted(storm_catalog, key=lambda s: _strip_z(s['start']))
    starts = pd.to_datetime([_strip_z(s['start']) for s in catalog]).to_numpy()
    ends = pd.to_datetime([_strip_z(s['end']) for s in catalog]).to_numpy()
    intensities = np.array([s['intensity'] for s in catalog], dtype=object)

    t = pd.to_datetime(datetimes).to_numpy()
    idx = np.searchsorted(starts, t, side='right') - 1
    inside = (idx >= 0) & (t <= ends[np.clip(idx, 0, len(ends) - 1)])
    sev[inside] = intensities[idx[inside]]
    return sev


def apply_global_filters(data: pd.DataFrame,
                         filters: dict,
                         storm_catalog: Optional[list[dict]]) -> pd.DataFrame:
    """Null out-of-range fields, keeping every row."""
    if data is None or data.empty:
        return data

    out = data.copy()
    sev = row_severity(out['datetime'], storm_catalog)
    sev_blocked = sev.map(lambda s: filters['severity'].get(s) is False)

    if sev_blocked.any():
        for field in PLOTTED_FIELDS:
            if field in out.columns:
                out.loc[sev_blocked, field] = None
        # Clear storm_flag too, so storm shading doesn't outlive the nulled data.
        if 'storm_flag' in out.columns:
            out.loc[sev_blocked, 'storm_flag'] = 0

    keep = ~sev_blocked
    for field, key in RANGE_FIELDS:
        if field not in out.columns:
            continue
        # Normalize reversed bounds (min > max), same as the JS.
        lo, hi = min(filters[key]), max(filters[key])
        vals = pd.to_numeric(out[field], errors='coerce')
        out_of_range = keep & (vals.isna() | (vals < lo) | (vals > hi))
        out.loc[out_of_range, field] = None

    return out


def aggregate_daily(rows: pd.DataFrame) -> pd.DataFrame:
    """One row per day, skipping nulls per field.

    Matches the JS column set exactly: datetime, storm_flag, the eight mean
    fields, plus kp (daily max) and dst_omni (daily min). Columns the JS
    dropped — sw_type and the *_norm family — are dropped here too, so the
    daily and hourly frames differ the same way they did before.
    """
    if rows is None or rows.empty:
        return rows

    df = rows.copy()
    day = df['datetime'].astype(str).str.slice(0, 10)

    agg: dict[str, pd.Series] = {}
    for f in MEAN_FIELDS:
        agg[f] = pd.to_numeric(df.get(f), errors='coerce').groupby(day).mean() \
            if f in df.columns else pd.Series(dtype=float)
    agg['kp'] = pd.to_numeric(df.get('kp'), errors='coerce').groupby(day).max()
    agg['dst_omni'] = pd.to_numeric(df.get('dst_omni'), errors='coerce').groupby(day).min()
    agg['storm_flag'] = pd.to_numeric(df.get('storm_flag'), errors='coerce') \
        .groupby(day).max().fillna(0)

    out = pd.DataFrame(agg)
    out.insert(0, 'datetime', out.index.astype(str) + 'T00:00:00')
    return out.reset_index(drop=True)


def resolve(data: pd.DataFrame, filters: dict, storm_catalog: Optional[list[dict]]) -> pd.DataFrame:
    """App.jsx's `filteredData` memo: filter, then roll up if resolution is daily."""
    filtered = apply_global_filters(data, filters, storm_catalog)
    if filters.get('resolution') == 'daily':
        return aggregate_daily(filtered)
    return filtered


def visible_storm_catalog(storm_catalog: Optional[list[dict]], filters: dict) -> list[dict]:
    """The catalog narrowed to the checked severities.

    Every consumer (jump-to-storm list, the storm stepper, the Compare-vs
    picker) sees the same narrowed list. A storm's own intensity is always
    moderate/intense/severe — never "quiet", which is what non-storm hours
    are called — so checking only Quiet correctly empties this list.
    """
    return [s for s in (storm_catalog or []) if filters['severity'].get(s['intensity']) is not False]
