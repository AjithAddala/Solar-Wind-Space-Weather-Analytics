"""Sidebar — the port of MenuBar.jsx.

Everything the top bar carried, minus playback (skipped: Streamlit's rerun
model makes an hour-by-hour sweep janky). The playback cursor itself survives
as a manual hour slider, which still drives the cursor in Time Series and
Phase Space and the snapshot in the Orbital Simulator.
"""
from __future__ import annotations

import streamlit as st

import state
from state import DATASET_END, DATASET_START, LAYOUT_OPTIONS, PRESETS


def _storm_label(s: dict) -> str:
    return f"{s['start'][:10]} · {s['intensity']} · Dst {round(s['peak_dst_nT'])} nT"


def sorted_catalog(catalog: list[dict]) -> list[dict]:
    """Severe first, then intense, then moderate; deepest Dst first within a tier."""
    rank = {'severe': 0, 'intense': 1, 'moderate': 2}
    return sorted(catalog, key=lambda s: (rank.get(s['intensity'], 3), s['peak_dst_nT']))


def render(catalog: list[dict], visible_catalog: list[dict]) -> None:
    sb = st.sidebar
    sb.markdown('### Solar Wind & Space Weather')
    sb.caption('CS661 · Group 21 · NASA OMNI')

    # ---------------------------------------------------------- date range
    with sb.expander('📅  Date Range', expanded=True):
        st.date_input('Start', key='draft_start',
                      min_value=DATASET_START, max_value=DATASET_END, format='YYYY-MM-DD')
        st.date_input('End', key='draft_end',
                      min_value=DATASET_START, max_value=DATASET_END, format='YYYY-MM-DD')

        pending = (st.session_state.draft_start != st.session_state.start
                   or st.session_state.draft_end != st.session_state.end)
        st.button('Apply' + (' •' if pending else ''), key='btn_apply',
                  on_click=state.apply_draft,
                  width='stretch', type='primary' if pending else 'secondary',
                  help='Load this range into every panel')

        c1, c2, c3, c4 = st.columns(4)
        c1.button('◀', key='btn_pan_l', on_click=state.pan, args=(-1,),
                  help='Pan left', width='stretch')
        c2.button('−', key='btn_zoom_out', on_click=state.zoom_out,
                  help='Zoom out', width='stretch')
        c3.button('+', key='btn_zoom_in', on_click=state.zoom_in,
                  help='Zoom in', width='stretch')
        c4.button('▶', key='btn_pan_r', on_click=state.pan, args=(1,),
                  help='Pan right', width='stretch')

        for i, (label, s0, s1) in enumerate(PRESETS):
            st.button(label, key=f'btn_preset_{i}', on_click=state.preset,
                      args=(s0, s1), width='stretch')

        days = (st.session_state.end - st.session_state.start).days
        st.markdown(
            f"<span class='sw-note'>{st.session_state.start} → {st.session_state.end}"
            f"  ({days} d)</span>", unsafe_allow_html=True)

    # --------------------------------------------------------------- storms
    with sb.expander('⚠  Storms', expanded=True):
        c1, c2 = st.columns(2)
        c1.button('◀ STORM', key='btn_prev_storm', on_click=state.step_storm,
                  args=(-1, visible_catalog), width='stretch',
                  help='Previous cataloged storm')
        c2.button('STORM ▶', key='btn_next_storm', on_click=state.step_storm,
                  args=(1, visible_catalog), width='stretch',
                  help='Next cataloged storm')

        options = [None] + [s['id'] for s in sorted_catalog(visible_catalog)]
        by_id = {s['id']: s for s in visible_catalog}
        st.selectbox(
            'Jump to storm → all panels', options, key='jump_storm',
            format_func=lambda i: '— none —' if i is None else _storm_label(by_id[i]),
            on_change=state.on_jump_storm_change, args=(visible_catalog,),
            help='Reframes the date window around the storm and anchors every panel to its onset',
        )
        sel = st.session_state.selected_storm
        if sel:
            st.markdown(
                f"<span class='sw-note'>peak {sel['peak_time'][:16].replace('T', ' ')} · "
                f"Dst {sel['peak_dst_nT']} nT · {sel['duration_hrs']} h · "
                f"{sel['sw_type'] or 'unknown'}</span>", unsafe_allow_html=True)

    # ------------------------------------------------------------ sim clock
    with sb.expander('🕐  Hour cursor', expanded=True):
        st.date_input('Sim date', key='sim_date',
                      min_value=DATASET_START, max_value=DATASET_END, format='YYYY-MM-DD')
        st.slider('Hour (UT)', 0, 23, key='sim_hour', format='%d:00')
        st.markdown(
            "<span class='sw-note'>Drives the Orbital Simulator snapshot and the "
            "cursor in Time Series / Phase Space.</span>", unsafe_allow_html=True)

    # ------------------------------------------------------------- filters
    with sb.expander('🌬  Solar Wind', expanded=False):
        _range_row('Speed (km/s)', 'f_speed_lo', 'f_speed_hi', step=10)
        _range_row('Density (n/cc)', 'f_density_lo', 'f_density_hi', step=1)
        _range_row('Bz (nT)', 'f_bz_lo', 'f_bz_hi', step=1)

    with sb.expander('🧲  Geomagnetic', expanded=False):
        st.markdown("<span class='sw-note'>STORM SEVERITY</span>", unsafe_allow_html=True)
        c1, c2, c3 = st.columns(3)
        c1.checkbox('Mod', key='sev_moderate', help='Moderate storms')
        c2.checkbox('Int', key='sev_intense', help='Intense storms')
        c3.checkbox('Sev', key='sev_severe', help='Severe storms')
        _range_row('Kp', 'f_kp_lo', 'f_kp_hi', step=0.1)
        _range_row('Dst (nT)', 'f_dst_lo', 'f_dst_hi', step=10)

    # ------------------------------------------------------------ display
    with sb.expander('⚙  Display', expanded=False):
        st.selectbox('Resolution', ['hourly', 'daily'], key='resolution',
                     help='Daily rolls a full year down to ~365 points instead of ~8,760')
        st.selectbox('Layout', LAYOUT_OPTIONS, key='focus',
                     help='Spacious gives every panel its own row. Compact grid is the '
                          'original React arrangement. Picking a single panel blows it '
                          'up full width — the ⛶ button’s replacement.')

    n_sel = len(st.session_state.selected_points)
    if n_sel:
        sb.markdown(
            f"<div class='sw-card'><span class='hd'>◈ {n_sel} pts lassoed</span><br>"
            f"in Phase Space, shown as ticks in Time Series</div>", unsafe_allow_html=True)
        sb.button('Clear selection', key='btn_clear_sel',
                  on_click=state.clear_selection, width='stretch')

    sb.divider()
    sb.button('↺  Reset', key='btn_reset', on_click=state.reset_all, width='stretch',
              help='Restore default filters, range, and panel state')


def _range_row(label: str, lo_key: str, hi_key: str, step) -> None:
    st.markdown(f"<span class='sw-note'>{label}</span>", unsafe_allow_html=True)
    c1, c2 = st.columns(2)
    c1.number_input('min', key=lo_key, step=step, label_visibility='collapsed')
    c2.number_input('max', key=hi_key, step=step, label_visibility='collapsed')
