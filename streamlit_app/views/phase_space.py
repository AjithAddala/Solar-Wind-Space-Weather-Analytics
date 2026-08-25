"""Phase Space — port of src/components/V2.jsx.

Proton density (log x) vs flow speed (linear y), with marginal histograms on
both axes: density binned in log space, speed in linear space. Points are
colored by |B|, Bz (diverging, signed) or Kp.

Lasso or box selection propagates to Time Series through
st.session_state.selected_points, and drives the same summary card.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

import state
import theme

N_BINS_X = 22
N_BINS_Y = 20

CHANNELS = {
    'imf_mag_scalar_nT': dict(short='|B|', label='|B| (nT)', kind='seq'),
    'bz_gsm_nT': dict(short='Bz', label='Bz (nT)', kind='div'),
    'kp': dict(short='Kp', label='Kp', kind='seq'),
}


def _log_nice(lo: float, hi: float) -> tuple[float, float]:
    """d3's .nice() on a log scale — snap out to enclosing powers of ten."""
    lo = max(0.05, lo if np.isfinite(lo) else 0.1)
    hi = max(1.0, hi if np.isfinite(hi) else 50.0)
    return 10 ** math.floor(math.log10(lo)), 10 ** math.ceil(math.log10(hi))


def _color_spec(ch_key: str, values: pd.Series) -> dict:
    ch = CHANNELS[ch_key]
    if ch['kind'] == 'div':
        ext = [values.min(), values.max()]
        max_abs = max(abs(ext[0] or 0), abs(ext[1] or 0)) or 15
        # Negative Bz (southward) -> red, positive (northward) -> blue.
        return dict(colorscale='RdBu', cmin=-max_abs, cmax=max_abs)
    if ch_key == 'kp':
        return dict(colorscale='Viridis', cmin=0, cmax=9)
    return dict(colorscale='Viridis',
                cmin=float(values.min()) if values.notna().any() else 0,
                cmax=float(values.max()) if values.notna().any() else 1)


def render(data: pd.DataFrame, height: int = 620) -> None:
    st.markdown("<p class='sw-panel-title'>Phase Space</p>", unsafe_allow_html=True)
    ch_key = st.radio('Color by', list(CHANNELS), horizontal=True, index=1,
                      format_func=lambda k: CHANNELS[k]['short'],
                      key='ps_channel', label_visibility='collapsed')

    if data is None or data.empty:
        st.info('No records in this date range — adjust Date Range in the sidebar.')
        return

    df = data.copy()
    for c in ('flow_speed_kms', 'proton_density_ncc', ch_key):
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors='coerce')
    df = df[df['flow_speed_kms'].notna() & df['proton_density_ncc'].notna()
            & (df['proton_density_ncc'] > 0)]

    if df.empty:
        st.warning('No data matches the current filters in this range.')
        return

    x_lo, x_hi = _log_nice(df['proton_density_ncc'].min(), df['proton_density_ncc'].max())
    y_lo = max(150.0, float(df['flow_speed_kms'].min()) - 30)
    y_hi = float(df['flow_speed_kms'].max()) + 30

    fig = make_subplots(
        rows=2, cols=2, column_widths=[0.84, 0.16], row_heights=[0.16, 0.84],
        shared_xaxes=True, shared_yaxes=True,
        horizontal_spacing=0.012, vertical_spacing=0.015,
        specs=[[{}, None], [{}, {}]],
    )

    # --- marginals -----------------------------------------------------------
    # Density binned in log space, so the bars line up with the log x axis.
    log_edges = np.linspace(math.log10(x_lo), math.log10(x_hi), N_BINS_X + 1)
    counts, _ = np.histogram(np.log10(df['proton_density_ncc']), bins=log_edges)
    fig.add_trace(go.Bar(
        x=10 ** ((log_edges[:-1] + log_edges[1:]) / 2), y=counts,
        width=np.diff(log_edges), marker_color='#60a5fa', opacity=0.6,
        showlegend=False, hovertemplate='%{y} hours<extra></extra>',
    ), row=1, col=1)

    y_edges = np.linspace(y_lo, y_hi, N_BINS_Y + 1)
    y_counts, _ = np.histogram(df['flow_speed_kms'], bins=y_edges)
    fig.add_trace(go.Bar(
        y=(y_edges[:-1] + y_edges[1:]) / 2, x=y_counts, orientation='h',
        width=np.diff(y_edges), marker_color='#4ade80', opacity=0.6,
        showlegend=False, hovertemplate='%{x} hours<extra></extra>',
    ), row=2, col=2)

    # --- scatter -------------------------------------------------------------
    sel = set(st.session_state.selected_points)
    has_sel = bool(sel)
    is_sel = df['datetime'].isin(sel).to_numpy()
    color_vals = df[ch_key] if ch_key in df.columns else pd.Series(np.nan, index=df.index)

    fig.add_trace(go.Scattergl(
        x=df['proton_density_ncc'], y=df['flow_speed_kms'], mode='markers',
        customdata=df['datetime'].to_numpy(),
        marker=dict(
            size=7, color=color_vals,
            opacity=0.75,
            line=dict(width=np.where(is_sel, 1.6, 0.0),
                      color=theme.TEXT),
            colorbar=dict(title=dict(text=CHANNELS[ch_key]['label'],
                                     font=dict(size=12, color=theme.DIM)),
                          thickness=13, len=0.62, y=0.41, yanchor='middle',
                          tickfont=dict(size=11, color=theme.DIM),
                          outlinewidth=0),
            **_color_spec(ch_key, color_vals),
        ),
        selected=dict(marker=dict(opacity=0.95)),
        unselected=dict(marker=dict(opacity=0.2 if has_sel else 0.75)),
        showlegend=False,
        hovertemplate=('%{customdata}<br>Density %{x:.2f} n/cc<br>'
                       'Speed %{y:.1f} km/s<extra></extra>'),
    ), row=2, col=1)

    # The selected storm's hours get a green ring.
    storm = st.session_state.selected_storm
    if storm:
        in_storm = (df['datetime'] >= storm['start']) & (df['datetime'] <= storm['end'])
        if in_storm.any():
            sdf = df[in_storm]
            fig.add_trace(go.Scattergl(
                x=sdf['proton_density_ncc'], y=sdf['flow_speed_kms'], mode='markers',
                marker=dict(size=11, color='rgba(0,0,0,0)',
                            line=dict(width=1.4, color=theme.AURORA)),
                showlegend=False, hoverinfo='skip',
            ), row=2, col=1)

    # Hour cursor, drawn in-plot on the matching sample.
    ph = state.playhead()
    cursor = df[df['datetime'] == ph]
    if len(cursor):
        fig.add_trace(go.Scattergl(
            x=cursor['proton_density_ncc'], y=cursor['flow_speed_kms'], mode='markers',
            marker=dict(size=18, color='rgba(0,0,0,0)',
                        line=dict(width=2.5, color=theme.SLOW)),
            showlegend=False, hoverinfo='skip',
        ), row=2, col=1)

    fig.update_xaxes(type='log', range=[math.log10(x_lo), math.log10(x_hi)],
                     row=2, col=1, title_text='Proton Density (n/cc, log)',
                     title_font=dict(size=12.5, color=theme.DIM), **theme.axis_style())
    fig.update_xaxes(type='log', showticklabels=False, row=1, col=1, **theme.axis_style())
    fig.update_yaxes(range=[y_lo, y_hi], row=2, col=1,
                     title_text='Solar Wind Speed (km/s)',
                     title_font=dict(size=12.5, color=theme.DIM), **theme.axis_style())
    fig.update_yaxes(showticklabels=False, row=2, col=2, **theme.axis_style())
    fig.update_xaxes(showticklabels=False, row=2, col=2, **theme.axis_style())
    fig.update_yaxes(showticklabels=False, row=1, col=1, **theme.axis_style())

    fig.update_layout(**theme.plotly_layout(
        height=height, dragmode='lasso', bargap=0.04,
        margin=dict(l=68, r=16, t=10, b=56),
    ))

    # The nonce in the key is what lets "Clear selection" actually stick —
    # see state.clear_points.
    ev = st.plotly_chart(fig, width='stretch',
                         key=f'ps_chart_{st.session_state.ps_nonce}',
                         on_select='rerun', selection_mode=('lasso', 'box'),
                         config={'displayModeBar': False})

    _handle_selection(ev)
    _summary_card(data)


def _handle_selection(ev) -> None:
    """Lasso/box selection becomes the app-wide selectedPoints list.

    Acts on the *transition*, not on the current value. An untouched chart
    reports an empty selection every rerun, so comparing against
    selected_points directly would clear any selection set from elsewhere
    and fire a redundant rerun on first load. Comparing against the last
    selection this handler processed distinguishes "never touched" from
    "user clicked empty space to clear".
    """
    if ev is None:
        return
    pts = (ev.get('selection') or {}).get('points')
    if pts is None:
        return
    # Only the scatter carries customdata; marginal bars never contribute.
    picked = [p['customdata'] for p in pts if p.get('customdata') is not None]
    picked = [p[0] if isinstance(p, (list, tuple)) else p for p in picked]

    if picked == st.session_state.ps_last_picked:
        return
    st.session_state.ps_last_picked = picked
    st.session_state.selected_points = picked
    st.rerun()


def _summary_card(data: pd.DataFrame) -> None:
    sel = st.session_state.selected_points
    if not sel:
        st.markdown("<span class='sw-note'>Drag a lasso to select points — "
                    "the selection carries over to Time Series.</span>",
                    unsafe_allow_html=True)
        return

    rows = data[data['datetime'].isin(set(sel))]
    if rows.empty:
        return

    num = lambda k: pd.to_numeric(rows[k], errors='coerce') if k in rows.columns \
        else pd.Series(dtype=float)
    fmt = lambda v, d: '—' if pd.isna(v) else f'{v:.{d}f}'

    bz = num('bz_gsm_nT')
    storm = pd.to_numeric(rows.get('storm_flag', 0), errors='coerce').fillna(0)
    times = sorted(rows['datetime'])

    st.markdown(
        f"<div class='sw-card'>"
        f"<span class='hd'>◈ {len(rows)} points selected</span><br>"
        f"Speed mean <b>{fmt(num('flow_speed_kms').mean(), 0)}</b> km/s · "
        f"Density mean <b>{fmt(num('proton_density_ncc').mean(), 1)}</b> n/cc<br>"
        f"Bz mean <b>{fmt(bz.mean(), 1)}</b> · min <b>{fmt(bz.min(), 1)}</b> nT<br>"
        f"Kp mean <b>{fmt(num('kp').mean(), 1)}</b> · "
        f"storm hours <b>{round(100 * (storm > 0).sum() / len(rows))}%</b><br>"
        f"<span style='color:{theme.FAINT}'>{times[0][:16].replace('T', ' ')} → "
        f"{times[-1][:16].replace('T', ' ')}</span></div>",
        unsafe_allow_html=True)
