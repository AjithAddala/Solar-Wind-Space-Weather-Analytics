"""Shared session state — the Streamlit equivalent of App.jsx's useState block.

Every mutation here runs from a widget callback, never from the main script
body. Streamlit forbids assigning to a widget-bound key after that widget has
been created during the same run, and callbacks fire before the rerun, so
this is the only safe place to change `draft_start`, `sim_hour`, and friends.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

import streamlit as st

from filters import DEFAULT_FILTERS

# Default range: full year 2003, so Seasonal Pattern / Threat Escalation have
# enough data to be meaningful on first load (same reasoning as App.jsx).
DEFAULT_START = date(2003, 1, 1)
DEFAULT_END = date(2003, 12, 31)
DATASET_START = date(1995, 1, 1)
DATASET_END = date(2025, 12, 31)

MAX_RANGE_DAYS = 365 * 2
MIN_RANGE_DAYS = 2

PRESETS = [
    ('Halloween 2003', date(2003, 10, 25), date(2003, 11, 10)),
    ('St. Patrick 2015', date(2015, 3, 14), date(2015, 3, 22)),
]

PANELS = ['Orbital Simulator', 'Phase Space', 'Seasonal', 'Time Series', 'Threat Escalation']

# Layout modes. Spacious is the default: the compact grid reproduces the React
# screen faithfully, but React had a non-scrolling viewport to justify it and
# Streamlit doesn't, so squeezing Phase Space and Seasonal into quarter-width
# columns just made them hard to read.
LAYOUT_SPACIOUS = 'Spacious — one per row'
LAYOUT_COMPACT = 'Compact grid — all five'
LAYOUT_OPTIONS = [LAYOUT_SPACIOUS, LAYOUT_COMPACT] + PANELS

# Widget-bound keys reset by the Reset button, and their defaults.
_WIDGET_DEFAULTS = {
    'draft_start': DEFAULT_START,
    'draft_end': DEFAULT_END,
    'sev_moderate': True,
    'sev_intense': True,
    'sev_severe': True,
    'f_speed_lo': DEFAULT_FILTERS['speed'][0], 'f_speed_hi': DEFAULT_FILTERS['speed'][1],
    'f_density_lo': DEFAULT_FILTERS['density'][0], 'f_density_hi': DEFAULT_FILTERS['density'][1],
    'f_bz_lo': DEFAULT_FILTERS['bz'][0], 'f_bz_hi': DEFAULT_FILTERS['bz'][1],
    'f_kp_lo': float(DEFAULT_FILTERS['kp'][0]), 'f_kp_hi': float(DEFAULT_FILTERS['kp'][1]),
    'f_dst_lo': DEFAULT_FILTERS['dst'][0], 'f_dst_hi': DEFAULT_FILTERS['dst'][1],
    'resolution': DEFAULT_FILTERS['resolution'],
    'sim_date': DEFAULT_START,
    'sim_hour': 0,
    'jump_storm': None,
    'cmp_storm': None,
    'focus': LAYOUT_SPACIOUS,
}

_PLAIN_DEFAULTS = {
    'start': DEFAULT_START,
    'end': DEFAULT_END,
    'selected_points': [],
    'selected_storm': None,
    # The resolution the lasso was drawn at — hourly and daily timestamps
    # don't refer to the same rows, so a selection can't survive the switch.
    'sel_res': DEFAULT_FILTERS['resolution'],
    # Chart-key nonces. A st.plotly_chart with on_select keeps replaying its
    # last selection event on every rerun, so clearing a selection in Python
    # alone gets instantly undone by the stale event. Bumping the nonce
    # changes the widget key, which is the only way to actually forget it.
    'ps_nonce': 0,
    'ts_nonce': 0,
    # The last selection Phase Space actually processed. An untouched chart
    # reports an empty selection, which is indistinguishable from "the user
    # clicked empty space to clear" unless the transition is tracked.
    'ps_last_picked': [],
}


def init_state() -> None:
    for k, v in {**_WIDGET_DEFAULTS, **_PLAIN_DEFAULTS}.items():
        st.session_state.setdefault(k, v)


def iso(d: date) -> str:
    return d.isoformat()


def current_filters() -> dict:
    """Rebuild the filters dict from the individual widgets each run.

    globalFilters.js took one nested object; Streamlit widgets each own their
    own key, so the object is assembled here instead of stored. `quiet` has
    no checkbox (no storm is ever classified quiet) and stays True, exactly
    as in MenuBar.jsx.
    """
    s = st.session_state
    return {
        'severity': {
            'quiet': True,
            'moderate': s.sev_moderate,
            'intense': s.sev_intense,
            'severe': s.sev_severe,
        },
        'speed': [s.f_speed_lo, s.f_speed_hi],
        'density': [s.f_density_lo, s.f_density_hi],
        'bz': [s.f_bz_lo, s.f_bz_hi],
        'kp': [s.f_kp_lo, s.f_kp_hi],
        'dst': [s.f_dst_lo, s.f_dst_hi],
        'resolution': s.resolution,
    }


def playhead() -> str:
    """The moment the cursor marks in Time Series / Phase Space."""
    return f'{iso(st.session_state.sim_date)}T{st.session_state.sim_hour:02d}:00:00'


def _clamp(d: date) -> date:
    return max(DATASET_START, min(DATASET_END, d))


def clear_points() -> None:
    """Drop the lasso selection *and* the chart event that produced it."""
    st.session_state.selected_points = []
    st.session_state.ps_last_picked = []
    st.session_state.ps_nonce += 1


def clear_drag() -> None:
    """Forget the Time Series box-drag that proposed a pending range."""
    st.session_state.ts_nonce += 1


def apply_range(new_start: date, new_end: date, sync_sim: bool = True) -> None:
    """Change the loaded window. Clears the lasso; syncs the sim date unless told not to."""
    new_start, new_end = _clamp(new_start), _clamp(new_end)
    if new_end < new_start:
        new_start, new_end = new_end, new_start
    s = st.session_state
    s.start, s.end = new_start, new_end
    s.draft_start, s.draft_end = new_start, new_end
    clear_points()
    clear_drag()
    if sync_sim:
        s.sim_date = new_start
        s.sim_hour = 0


def apply_draft() -> None:
    apply_range(st.session_state.draft_start, st.session_state.draft_end)


def preset(start: date, end: date) -> None:
    apply_range(start, end)


def _rescale(new_days: int) -> None:
    """Re-centre the window on its midpoint at the given width."""
    s, e = st.session_state.start, st.session_state.end
    center = s + (e - s) / 2   # date + timedelta is already a date
    apply_range(center - timedelta(days=new_days // 2),
                center + timedelta(days=-(-new_days // 2)))


def zoom_in() -> None:
    days = (st.session_state.end - st.session_state.start).days
    if days <= MIN_RANGE_DAYS:
        return
    _rescale(max(MIN_RANGE_DAYS, days // 2))


def zoom_out() -> None:
    days = (st.session_state.end - st.session_state.start).days
    if days >= MAX_RANGE_DAYS:
        return
    _rescale(min(MAX_RANGE_DAYS, days * 2))


def pan(direction: int) -> None:
    """direction -1 = left, +1 = right. Shifts by a quarter window, clamped."""
    s, e = st.session_state.start, st.session_state.end
    days = (e - s).days
    step = timedelta(days=max(1, days // 4)) * direction
    new_start, new_end = s + step, e + step
    if new_start < DATASET_START:
        new_start, new_end = DATASET_START, DATASET_START + timedelta(days=days)
    if new_end > DATASET_END:
        new_end, new_start = DATASET_END, DATASET_END - timedelta(days=days)
    apply_range(new_start, new_end)


def jump_to_storm(storm: Optional[dict]) -> None:
    """Reframe the window around a storm and anchor every panel to its onset."""
    st.session_state.selected_storm = storm
    if not storm:
        return
    # Anchor to the storm's start, not its peak — the left edge of its shaded
    # band and the labeled date should agree.
    s0 = date.fromisoformat(storm['start'][:10])
    s1 = date.fromisoformat(storm['end'][:10])
    st.session_state.sim_date = s0
    st.session_state.sim_hour = int(storm['start'][11:13])

    if s0 < st.session_state.start or s1 > st.session_state.end:
        apply_range(s0 - timedelta(days=3), s1 + timedelta(days=4), sync_sim=False)


def on_jump_storm_change(catalog: list[dict]) -> None:
    sid = st.session_state.jump_storm
    jump_to_storm(next((s for s in catalog if s['id'] == sid), None))


def step_storm(direction: int, catalog: list[dict]) -> None:
    """Step chronologically through the storms visible under the severity filter."""
    if not catalog:
        return
    sel = st.session_state.selected_storm
    anchor = sel['start'][:10] if sel else iso(st.session_state.start)
    if direction > 0:
        target = next((s for s in catalog if s['start'][:10] > anchor), None)
    else:
        target = next((s for s in reversed(catalog) if s['start'][:10] < anchor), None)
    if target:
        st.session_state.jump_storm = target['id']
        jump_to_storm(target)


def clear_selection() -> None:
    clear_points()


def reset_all() -> None:
    """Restore default filters, range, and panel state."""
    for k, v in _WIDGET_DEFAULTS.items():
        st.session_state[k] = v
    for k, v in _PLAIN_DEFAULTS.items():
        if k in ('ps_nonce', 'ts_nonce'):
            continue   # bumped below — resetting to 0 would reuse a stale key
        st.session_state[k] = list(v) if isinstance(v, list) else v
    clear_points()
    clear_drag()
