"""Orbital Exposure Simulator — port of src/components/V5.jsx.

The physics runs here in Python; the canvas scene is embedded as a custom
component (components/orbital_scene.html) because requestAnimationFrame has
no equivalent in Streamlit's rerun model. Python picks the hour's row,
handles the +/-6 h gap fallback, computes the Shue r0/alpha via shue.py and
the per-shell exposure scores, then hands the whole frame to the canvas as
JSON. The JS only draws.

Exposure score per shell (weighted *_norm columns; safe < 0.34 <= elevated
< 0.62 <= danger):
    GEO    0.55*mpFactor + 0.30*ae_n  + 0.15*imf_n
    MEO    0.45*clamp(-Dst/250) + 0.35*ae_n + 0.20*speed_n
    LEO    0.45*ae_n + 0.35*Kp/9 + 0.20*density_n
    Polar  0.50*ae_n + 0.30*(1 - bz_n) + 0.20*speed_n
with mpFactor = clamp((9 - r0) / 2.4).
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Optional

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

import state
from api_client import ApiError, fetch_day
from shue import flaring_alpha, magnetopause_r0

SCENE_HTML = Path(__file__).parent.parent / 'components' / 'orbital_scene.html'

RE = {'LEO': 1.0627, 'Polar': 1.1334, 'MEO': 4.1683, 'GEO': 6.6107}
ORBITS = ['LEO', 'Polar', 'MEO', 'GEO']
T_SAFE, T_DANGER = 0.34, 0.62
GAP_SEARCH_HOURS = 6

# Fields the canvas reads out of the row.
ROW_FIELDS = ['bz_gsm_nT', 'flow_speed_kms', 'proton_density_ncc', 'ae_index_nT',
              'dst_omni', 'kp', 'pdyn_computed_nPa',
              'ae_norm', 'imf_norm', 'speed_norm', 'density_norm', 'bz_norm']


def _ok(v) -> bool:
    """JS `v != null && Number.isFinite(v)`."""
    if v is None:
        return False
    try:
        return math.isfinite(float(v))
    except (TypeError, ValueError):
        return False


def _nz(v, default: float) -> float:
    """JS `v ?? default` — but NaN counts as missing here, since a NaN read
    from the API is the same 'no measurement' the JS saw as null."""
    return default if not _ok(v) else float(v)


def _clamp01(v: float) -> float:
    return max(0.0, min(1.0, v))


def level(v: float) -> str:
    return 'safe' if v < T_SAFE else 'warn' if v < T_DANGER else 'danger'


def row_valid(row: Optional[dict]) -> bool:
    """A row is usable only if Bz, a positive Pdyn, and AE are all present."""
    if row is None:
        return False
    return (_ok(row.get('bz_gsm_nT'))
            and _ok(row.get('pdyn_computed_nPa'))
            and float(row['pdyn_computed_nPa']) > 0
            and _ok(row.get('ae_norm')))


def build_frame(day: dict[int, dict], sim_hour: int) -> dict:
    """The hour's row plus magnetopause and exposure scores.

    Falls back to the nearest valid hour within +/-6 h when the requested
    hour is unusable (instrument saturation), preferring earlier hours at
    each distance exactly as V5 did. With nothing usable in the window it
    reports noData and the caller draws a dashed default boundary.
    """
    row = day.get(sim_hour)
    used_hour, fallback = sim_hour, False

    if not row_valid(row):
        for d in range(1, GAP_SEARCH_HOURS + 1):
            if row_valid(row):
                break
            if row_valid(day.get(sim_hour - d)):
                row, used_hour, fallback = day[sim_hour - d], sim_hour - d, True
            elif row_valid(day.get(sim_hour + d)):
                row, used_hour, fallback = day[sim_hour + d], sim_hour + d, True

    if not row_valid(row):
        return dict(row=None, usedHour=None, fallback=False, noData=True, scores=None,
                    mp=dict(r0=magnetopause_r0(0, 2), alpha=flaring_alpha(0, 2)))

    bz, pdyn = float(row['bz_gsm_nT']), float(row['pdyn_computed_nPa'])
    r0 = magnetopause_r0(bz, pdyn)
    alpha = flaring_alpha(bz, pdyn)
    mp_factor = _clamp01((9 - r0) / 2.4)
    ae_n = float(row['ae_norm'])

    scores = {
        'GEO': 0.55 * mp_factor + 0.30 * ae_n + 0.15 * _nz(row.get('imf_norm'), 0),
        'MEO': (0.45 * _clamp01(-_nz(row.get('dst_omni'), 0) / 250)
                + 0.35 * ae_n + 0.20 * _nz(row.get('speed_norm'), 0)),
        'LEO': (0.45 * ae_n + 0.35 * _nz(row.get('kp'), 0) / 9
                + 0.20 * _nz(row.get('density_norm'), 0)),
        'Polar': (0.50 * ae_n + 0.30 * (1 - _nz(row.get('bz_norm'), 0.5))
                  + 0.20 * _nz(row.get('speed_norm'), 0)),
    }

    clean = {k: (float(row[k]) if _ok(row.get(k)) else None) for k in ROW_FIELDS}
    return dict(row=clean, usedHour=used_hour, fallback=fallback, noData=False,
                scores=scores, mp=dict(r0=r0, alpha=alpha))


def _day_by_hour(df: pd.DataFrame) -> dict[int, dict]:
    """Index the day's rows by UT hour.

    V5 indexed the array positionally; keying on the timestamp's hour is the
    same thing for this dataset (it has no missing hours) and stays correct
    if that ever stops being true.
    """
    if df is None or df.empty:
        return {}
    out = {}
    for rec in df.to_dict('records'):
        out[int(str(rec['datetime'])[11:13])] = rec
    return out


def render(height: int = 700) -> None:
    st.markdown("<p class='sw-panel-title'>Orbital Exposure Simulator</p>",
                unsafe_allow_html=True)
    sim_date = state.iso(st.session_state.sim_date)
    st.markdown(
        f"<p class='sw-panel-sub'>{sim_date} · {st.session_state.sim_hour:02d}:00 UT — "
        f"true-scale LEO/Polar/MEO/GEO shells, full Shue magnetopause "
        f"(set date &amp; hour in the sidebar)</p>", unsafe_allow_html=True)

    try:
        day_df = fetch_day(sim_date)
    except ApiError as e:
        st.error(f'Could not load {sim_date}: {e}')
        return

    frame = build_frame(_day_by_hour(day_df), int(st.session_state.sim_hour))
    payload = json.dumps({'frame': frame, 'date': sim_date,
                          'hour': int(st.session_state.sim_hour)},
                         allow_nan=False)

    html = SCENE_HTML.read_text(encoding='utf-8').replace('__PAYLOAD__', payload)
    components.html(html, height=height, scrolling=False)
