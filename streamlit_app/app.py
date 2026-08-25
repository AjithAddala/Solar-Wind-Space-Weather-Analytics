"""Solar Wind & Space Weather Analytics — Streamlit front end.

Port of the React 19 + D3 dashboard. Same five linked views, same shared
state, reading server/api.py instead of server/app.py.

    streamlit run streamlit_app/app.py

Requires the FastAPI backend on port 5001 (override with SW_API_BASE).
"""
from __future__ import annotations

import sys
from pathlib import Path

# `streamlit run streamlit_app/app.py` puts this directory on sys.path, but
# not when the app is launched from elsewhere, so make it explicit.
sys.path.insert(0, str(Path(__file__).parent))

import streamlit as st

st.set_page_config(page_title='Solar Wind & Space Weather Analytics',
                   page_icon='🛰', layout='wide',
                   initial_sidebar_state='expanded')

import api_client  # noqa: E402
import filters  # noqa: E402
import sidebar  # noqa: E402
import state  # noqa: E402
import theme  # noqa: E402
from api_client import ApiError  # noqa: E402
from views import escalation, orbital, phase_space, seasonal, timeseries  # noqa: E402

# Spacious layout (the default): each panel gets the width its shape actually
# needs. Orbital and Time Series are wide by nature — the canvas puts the Sun
# at the left edge and Earth at 58% across, and a date axis is unreadable in a
# quarter-width column. Phase Space and Seasonal are square-ish, so they pair
# up. Threat Escalation needs horizontal room for three Sankey stages.
SPACIOUS_H = dict(orbital=680, phase=660, seasonal=660, timeseries=560, escalation=520)

# Compact grid: the original React layout, five panels in two rows.
COMPACT_H = dict(orbital=700, phase=620, seasonal=620, timeseries=420, escalation=420)

FOCUS_H = 820


def main() -> None:
    st.markdown(theme.PAGE_CSS, unsafe_allow_html=True)
    state.init_state()

    try:
        catalog = api_client.fetch_storm_catalog()
    except ApiError as e:
        st.error(f'API error: {e}\n\nIs the FastAPI server running on '
                 f'`{api_client.API_BASE}`?  Start it with:\n\n'
                 '`python -m uvicorn api:app --port 5001 --app-dir server`')
        st.stop()
        return

    f = state.current_filters()

    # Switching resolution changes the timestamp format, so any lasso
    # selection stops referring to real rows — drop it (App.jsx did the same).
    if st.session_state.sel_res != f['resolution']:
        state.clear_points()
        st.session_state.sel_res = f['resolution']

    visible_catalog = filters.visible_storm_catalog(catalog, f)
    sidebar.render(catalog, visible_catalog)

    start, end = state.iso(st.session_state.start), state.iso(st.session_state.end)
    try:
        with st.spinner(f'Loading {start} → {end}…'):
            data = api_client.fetch_window(start, end)
    except ApiError as e:
        st.error(f'API error: {e}')
        st.stop()
        return

    # Global filters apply to Time Series and Phase Space only. Seasonal and
    # Threat Escalation follow the Date Range alone — they are server-side
    # aggregates over the loaded window.
    filtered = filters.resolve(data, f, catalog)

    _header(data, filtered, start, end, f)

    layout = st.session_state.focus
    if layout == state.LAYOUT_SPACIOUS:
        _render_spacious(filtered, visible_catalog, start, end)
    elif layout == state.LAYOUT_COMPACT:
        _render_compact(filtered, visible_catalog, start, end)
    else:
        _render_one(layout, filtered, visible_catalog, start, end)


def _render_spacious(filtered, visible_catalog, start: str, end: str) -> None:
    """One panel per row, except the two square ones, which pair up."""
    h = SPACIOUS_H

    orbital.render(height=h['orbital'])
    st.divider()

    timeseries.render(filtered, visible_catalog, height=h['timeseries'])
    st.divider()

    cols = st.columns(2, gap='large')
    with cols[0]:
        phase_space.render(filtered, height=h['phase'])
    with cols[1]:
        seasonal.render(start, end, height=h['seasonal'])
    st.divider()

    escalation.render(start, end, height=h['escalation'])


def _render_compact(filtered, visible_catalog, start: str, end: str) -> None:
    """The original React grid: orbital/phase/seasonal above, the other two below."""
    h = COMPACT_H

    top = st.columns([2, 1, 1], gap='small')
    with top[0]:
        orbital.render(height=h['orbital'])
    with top[1]:
        phase_space.render(filtered, height=h['phase'])
    with top[2]:
        seasonal.render(start, end, height=h['seasonal'])

    bottom = st.columns(2, gap='small')
    with bottom[0]:
        timeseries.render(filtered, visible_catalog, height=h['timeseries'])
    with bottom[1]:
        escalation.render(start, end, height=h['escalation'])


def _render_one(panel: str, filtered, visible_catalog, start: str, end: str) -> None:
    if panel == 'Orbital Simulator':
        orbital.render(height=FOCUS_H)
    elif panel == 'Phase Space':
        phase_space.render(filtered, height=FOCUS_H)
    elif panel == 'Seasonal':
        seasonal.render(start, end, height=FOCUS_H)
    elif panel == 'Time Series':
        timeseries.render(filtered, visible_catalog, height=FOCUS_H)
    elif panel == 'Threat Escalation':
        escalation.render(start, end, height=FOCUS_H)


def _header(data, filtered, start: str, end: str, f: dict) -> None:
    c1, c2 = st.columns([3, 2])
    c1.markdown(
        "<h3 style='margin:0'>Solar Wind &amp; Space Weather Analytics</h3>",
        unsafe_allow_html=True)
    n_raw, n_shown = len(data), len(filtered) if filtered is not None else 0
    sel = len(st.session_state.selected_points)
    bits = [f'{n_raw:,} records', f'{start} → {end}', f"{f['resolution']}"]
    if f['resolution'] == 'daily':
        bits.append(f'{n_shown:,} plotted points')
    if sel:
        bits.append(f'◈ {sel} lassoed')
    c2.markdown(f"<div style='text-align:right' class='sw-note'>{' · '.join(bits)}</div>",
                unsafe_allow_html=True)


main()
