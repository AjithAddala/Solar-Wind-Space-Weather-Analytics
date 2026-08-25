"""Time Series — port of src/components/V1.jsx.

Two stacked, independently selectable parameter charts over the loaded range,
with storm intervals washed red, violet ticks for points lassoed in Phase
Space, a shared hover readout of every parameter, an hour cursor, and a
shock-aligned "compare vs" overlay.

Box-dragging the chart proposes a new date range (Apply / Discard) instead of
reloading immediately, matching V1's drag-to-select behaviour.
"""
from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

import state
import theme
from sidebar import sorted_catalog
from storm_detail import detail_for

# Same nine parameters, same colors and defaults (Speed / Dst) as V1.
PARAMS = {
    'flow_speed_kms': dict(label='Speed', unit='km/s', color='#4ade80'),
    'proton_density_ncc': dict(label='Density', unit='n/cc', color='#22d3ee'),
    'bz_gsm_nT': dict(label='Bz', unit='nT', color='#f87171', zeroline=True),
    'pdyn_computed_nPa': dict(label='Pdyn', unit='nPa', color='#fbbf24'),
    'dst_omni': dict(label='Dst', unit='nT', color='#38bdf8', zeroline=True),
    # d3.curveStepAfter — Kp is a 3-hour index, so it holds and steps.
    'kp': dict(label='Kp', unit='', color='#a3e635', shape='hv'),
    'ae_index_nT': dict(label='AE', unit='nT', color='#e879f9'),
    'proton_temp_K': dict(label='Temp', unit='K', color='#94a3b8'),
    'imf_mag_scalar_nT': dict(label='|B|', unit='nT', color='#facc15'),
}
KEYS = list(PARAMS)

# Every parameter listed in the shared hover readout, as V1's tooltip did.
READOUT = [
    ('flow_speed_kms', 'Speed', 'km/s', 1),
    ('proton_density_ncc', 'Density', 'n/cc', 2),
    ('bz_gsm_nT', 'Bz', 'nT', 2),
    ('pdyn_computed_nPa', 'Pdyn', 'nPa', 2),
    ('dst_omni', 'Dst', 'nT', 0),
    ('proton_temp_K', 'Temp', 'K', 0),
    ('kp', 'Kp', '', 1),
]


def storm_intervals(df: pd.DataFrame) -> list[tuple]:
    """Contiguous runs of storm_flag, as (start_t, end_t) pairs."""
    if 'storm_flag' not in df.columns or df.empty:
        return []
    flag = pd.to_numeric(df['storm_flag'], errors='coerce').fillna(0).to_numpy() > 0
    t = df['t'].to_numpy()
    out, in_storm, start = [], False, None
    for i, f in enumerate(flag):
        if f and not in_storm:
            in_storm, start = True, t[i]
        elif not f and in_storm:
            out.append((start, t[i - 1]))
            in_storm = False
    if in_storm:
        out.append((start, t[-1]))
    return out


def _padded_range(values: np.ndarray) -> tuple[float, float]:
    """d3's y-domain: the extent plus 8% headroom (or +/-1 on a flat series)."""
    vals = values[~np.isnan(values)]
    if not len(vals):
        return 0.0, 1.0
    lo, hi = float(vals.min()), float(vals.max())
    pad = (hi - lo) * 0.08 or 1.0
    return lo - pad, hi + pad


def _hover_customdata(df: pd.DataFrame) -> np.ndarray:
    """Pre-format the readout in Python so gaps read as '—', not 'NaN'.

    Plotly's `%{customdata[i]:.1f}` renders a missing value as a literal NaN;
    V1's tooltip printed '--' for the same hour. Formatting here keeps the
    filtered-out gaps legible, which is the whole point of nulling fields
    instead of dropping rows.
    """
    cols = []
    for key, _label, _unit, dp in READOUT:
        vals = (pd.to_numeric(df[key], errors='coerce') if key in df.columns
                else pd.Series(np.nan, index=df.index))
        cols.append(vals.map(lambda v, dp=dp: '—' if pd.isna(v) else f'{v:,.{dp}f}'))
    storm = pd.to_numeric(df.get('storm_flag', 0), errors='coerce').fillna(0) > 0
    cols.append(storm.map({True: '🔴 Yes', False: '🟢 No'}))
    return np.column_stack(cols)


def _readout_template() -> str:
    lines = [f'{label} : %{{customdata[{i}]}}{" " + unit if unit else ""}'
             for i, (_, label, unit, _) in enumerate(READOUT)]
    lines.append(f'<b>Storm</b> : %{{customdata[{len(READOUT)}]}}')
    return '<br>'.join(lines) + '<extra></extra>'


def _apply_pending(s0: date, s1: date) -> None:
    state.apply_range(s0, s1)   # also clears the drag that proposed it


def _discard_pending() -> None:
    st.session_state.draft_start = st.session_state.start
    st.session_state.draft_end = st.session_state.end
    state.clear_drag()


def render(data: pd.DataFrame, catalog: list[dict], height: int = 420) -> None:
    st.markdown("<p class='sw-panel-title'>Time Series</p>", unsafe_allow_html=True)

    c1, c2, c3 = st.columns([1, 1, 1.4])
    top_key = c1.selectbox('Top', KEYS, index=KEYS.index('flow_speed_kms'),
                           format_func=lambda k: PARAMS[k]['label'], key='ts_top')
    bot_key = c2.selectbox('Bottom', KEYS, index=KEYS.index('dst_omni'),
                           format_func=lambda k: PARAMS[k]['label'], key='ts_bottom')

    vis = sorted_catalog(catalog)
    by_id = {s['id']: s for s in vis}
    cmp_id = c3.selectbox(
        'Compare vs', [None] + [s['id'] for s in vis], key='cmp_storm',
        format_func=lambda i: 'No comparison' if i is None
        else f"{by_id[i]['start'][:10]} · {by_id[i]['intensity']} · Dst {round(by_id[i]['peak_dst_nT'])} nT",
        help='Overlay another storm, shock-aligned to the selected storm if there is one',
    )

    if data is None or data.empty:
        st.info('No records in this date range — adjust Date Range in the sidebar.')
        return

    df = data.copy()
    df['t'] = pd.to_datetime(df['datetime'])

    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.07)

    # Storm wash, spanning both rows.
    for s0, s1 in storm_intervals(df):
        fig.add_vrect(x0=s0, x1=s1, fillcolor=theme.DANGER, opacity=0.10,
                      line_width=0, layer='below')

    rows = [(top_key, 1), (bot_key, 2)]
    y_ranges = {}
    cmp_detail = detail_for(by_id.get(cmp_id)) if cmp_id else None
    main_detail = detail_for(st.session_state.selected_storm) if cmp_id else None

    # The comparison is projected onto the main storm's shock time, or onto
    # its own if no main storm is picked — the axis never changes underneath.
    anchor = None
    if cmp_detail is not None:
        self_anchor = cmp_detail.loc[cmp_detail['i'] == 0, 't']
        main_anchor = (main_detail.loc[main_detail['i'] == 0, 't']
                       if main_detail is not None else self_anchor)
        if len(main_anchor):
            anchor = main_anchor.iloc[0]

    customdata = _hover_customdata(df)

    for idx, (key, row) in enumerate(rows):
        p = PARAMS[key]
        y = pd.to_numeric(df.get(key), errors='coerce').to_numpy(dtype=float)

        # The comparison shares this row's y-domain so magnitudes stay comparable.
        pool = y
        if cmp_detail is not None and key in cmp_detail.columns:
            pool = np.concatenate(
                [y, pd.to_numeric(cmp_detail[key], errors='coerce').to_numpy(dtype=float)])
        y_ranges[row] = _padded_range(pool)

        if cmp_detail is not None and anchor is not None and key in cmp_detail.columns:
            fig.add_trace(go.Scatter(
                x=anchor + pd.to_timedelta(cmp_detail['i'], unit='h'),
                y=pd.to_numeric(cmp_detail[key], errors='coerce'),
                mode='lines', name=f"{p['label']} (compare)",
                line=dict(color='#94a3b8', width=1.5, dash='6px,4px', shape=p.get('shape', 'linear')),
                connectgaps=False, showlegend=False,
                hovertemplate=f"compare {p['label']}: %{{y:.2f}}<extra></extra>",
            ), row=row, col=1)

        fig.add_trace(go.Scatter(
            x=df['t'], y=y, mode='lines', name=p['label'],
            line=dict(color=p['color'], width=1.5, shape=p.get('shape', 'linear')),
            connectgaps=False, showlegend=False,
            customdata=customdata if idx == 0 else None,
            # The full parameter readout rides on the top trace; with a unified
            # hover box that reproduces V1's "every parameter at this hour".
            hovertemplate=_readout_template() if idx == 0
            else f"{p['label']} : %{{y:.2f}} {p['unit']}<extra></extra>",
        ), row=row, col=1)

        if p.get('zeroline') and y_ranges[row][0] < 0 < y_ranges[row][1]:
            fig.add_hline(y=0, line=dict(color=theme.HAIRLINE, width=1, dash='dash'),
                          row=row, col=1)

        fig.update_yaxes(title_text=f"{p['label']}" + (f" ({p['unit']})" if p['unit'] else ''),
                         title_font=dict(size=12.5, color=p['color']),
                         range=y_ranges[row], row=row, col=1, **theme.axis_style())

    # Violet ticks for the Phase Space lasso — one trace of None-separated
    # segments per row rather than one shape per point, which would crawl.
    sel = set(st.session_state.selected_points)
    if sel:
        hit = df[df['datetime'].isin(sel)]['t']
        if len(hit):
            for _, row in rows:
                lo, hi = y_ranges[row]
                xs, ys = [], []
                for t in hit:
                    xs += [t, t, None]
                    ys += [lo, hi, None]
                fig.add_trace(go.Scatter(x=xs, y=ys, mode='lines', showlegend=False,
                                         line=dict(color=theme.VIOLET, width=1),
                                         opacity=0.5, hoverinfo='skip'),
                              row=row, col=1)

    # Hour cursor. Built from a raw shape + annotation rather than add_vline:
    # add_vline's annotation helper does integer arithmetic on the x value,
    # which pandas 2 refuses to do on a Timestamp. yref='paper' spans both
    # rows, and the x axes are shared, so one shape covers the whole stack.
    ph = pd.Timestamp(state.playhead())
    if df['t'].iloc[0] <= ph <= df['t'].iloc[-1]:
        fig.add_shape(type='line', x0=ph, x1=ph, y0=0, y1=1,
                      xref='x', yref='paper',
                      line=dict(color=theme.SLOW, width=2))
        fig.add_annotation(x=ph, y=1, xref='x', yref='paper',
                           text=ph.strftime('%d %b %H:00'), showarrow=False,
                           xanchor='left', yanchor='bottom',
                           font=dict(family=theme.MONO, size=12, color=theme.SLOW))

    fig.update_layout(**theme.plotly_layout(
        height=height, hovermode='x unified', dragmode='select',
        margin=dict(l=70, r=24, t=16, b=40),
    ))
    fig.update_xaxes(**theme.axis_style(showspikes=True, spikemode='across',
                                        spikethickness=1, spikecolor=theme.FAINT,
                                        spikedash='solid'))

    # The nonce in the key is what lets Discard actually stick — otherwise
    # the stale box event re-proposes the same range forever.
    ev = st.plotly_chart(fig, width='stretch',
                         key=f'ts_chart_{st.session_state.ts_nonce}',
                         on_select='rerun', selection_mode='box',
                         config={'displayModeBar': False})

    _handle_drag(ev)

    st.markdown(
        "<span class='sw-note'>Drag to propose a date range · red wash = storm hours · "
        "violet ticks = lassoed in Phase Space</span>", unsafe_allow_html=True)


def _handle_drag(ev) -> None:
    """A box drag proposes a range; it is applied only on the Apply button.

    V1 showed the same pending banner rather than reloading straight away,
    because a stray drag reloading a year of data is infuriating.
    """
    box = (ev or {}).get('selection', {}).get('box') or []
    if box and box[0].get('x'):
        xs = [pd.Timestamp(v) for v in box[0]['x']]
        s0, s1 = min(xs).date(), max(xs).date()
        if (s1 - s0).days >= 1 and (s0, s1) != (st.session_state.draft_start,
                                                st.session_state.draft_end):
            st.session_state.draft_start, st.session_state.draft_end = s0, s1
            st.rerun()

    pending = (st.session_state.draft_start != st.session_state.start
               or st.session_state.draft_end != st.session_state.end)
    if pending:
        c1, c2, c3 = st.columns([2.4, 1, 1])
        c1.markdown(
            f"<span class='sw-note'>Pending range "
            f"<b style='color:{theme.TEXT}'>{st.session_state.draft_start} → "
            f"{st.session_state.draft_end}</b></span>", unsafe_allow_html=True)
        c2.button('Apply', key='ts_apply', on_click=_apply_pending,
                  args=(st.session_state.draft_start, st.session_state.draft_end),
                  width='stretch', type='primary')
        c3.button('Discard', key='ts_discard', on_click=_discard_pending,
                  width='stretch')
