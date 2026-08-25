"""Seasonal Pattern — port of src/components/SeasonalPattern.jsx.

Mean geomagnetic activity by calendar month as a radial bar chart, Jan at 12
o'clock going clockwise, with a dashed reference circle at the overall mean.
Equinox months are ringed green and solstice months amber: the equinox bulge
is the Russell-McPherron effect.

Follows the Date Range only — it is a server-side aggregate over the loaded
window, not something the row-level filters touch.
"""
from __future__ import annotations

import numpy as np
import plotly.graph_objects as go
import streamlit as st

import theme
from api_client import ApiError, fetch_seasonal

MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
          'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

METRICS = {
    'meanKp': dict(short='Kp', label='Mean Kp index', unit='', domain=(0, 4)),
    'meanAE': dict(short='AE', label='Mean AE index', unit=' nT', domain=(0, 260)),
    'meanElectricField': dict(short='Ey', label='Mean electric field',
                              unit=' mV/m', domain=(-0.05, 0.12)),
}

EQUINOX = {3, 9}
SOLSTICE = {6, 12}
WEDGE_GAP_DEG = 1.6   # matches the 0.02 rad padding on each side of the d3 arc


def _viridis(t: float) -> str:
    """Sample Plotly's Viridis at t in [0,1] without pulling in a color lib."""
    import plotly.colors as pc
    return pc.sample_colorscale('Viridis', [min(1.0, max(0.0, t))])[0]


def render(start: str, end: str, height: int = 620) -> None:
    st.markdown("<p class='sw-panel-title'>Seasonal Pattern</p>", unsafe_allow_html=True)
    metric_key = st.radio('Metric', list(METRICS), horizontal=True, index=0,
                          format_func=lambda k: METRICS[k]['short'],
                          key='seasonal_metric', label_visibility='collapsed')

    try:
        rows = fetch_seasonal(start, end)
    except ApiError as e:
        st.error(f'Could not load seasonal data: {e}')
        return

    metric = METRICS[metric_key]
    values = [r[metric_key] for r in rows]
    present = [v for v in values if v is not None]
    if not present:
        st.warning('No seasonal data in this range.')
        return

    max_v = max(metric['domain'][1], max(present))
    min_v = min(metric['domain'][0], min(present))
    base = min(0.0, min_v)           # d3's rScale domain floor
    mean_v = float(np.mean(present))

    # Jan at 12 o'clock going clockwise: the angular axis is rotated to 90 deg
    # and reversed, and each wedge is centred on the middle of its month.
    theta = [(m - 0.5) * 30 for m in range(1, 13)]
    colors = [_viridis((v - min_v) / (max_v - min_v)) if v is not None else theme.HAIRLINE
              for v in values]
    outlines = [theme.AURORA if m in EQUINOX else theme.SLOW if m in SOLSTICE else theme.BG
                for m in range(1, 13)]
    widths = [2 if (m in EQUINOX or m in SOLSTICE) else 1 for m in range(1, 13)]

    tags = [' (equinox)' if m in EQUINOX else ' (solstice)' if m in SOLSTICE else ''
            for m in range(1, 13)]
    hover_text = [
        f"<b>{MONTHS[i]}{tags[i]}</b><br>{metric['label']}: "
        f"<b>{'—' if values[i] is None else format(values[i], '.3f')}</b>{metric['unit']}"
        f"<br>{rows[i]['n']:,} hours averaged"
        for i in range(12)
    ]

    fig = go.Figure()
    fig.add_trace(go.Barpolar(
        r=[(0 if v is None else v) - base for v in values],
        base=base,
        theta=theta,
        width=[30 - WEDGE_GAP_DEG] * 12,
        marker=dict(color=colors, line=dict(color=outlines, width=widths)),
        opacity=0.88,
        hovertext=hover_text, hoverinfo='text',
        showlegend=False,
    ))

    # Dashed reference circle at the overall mean.
    ring = np.linspace(0, 360, 181)
    fig.add_trace(go.Scatterpolar(
        r=np.full_like(ring, mean_v), theta=ring, mode='lines',
        line=dict(color=theme.FAINT, width=1, dash='3px,3px'),
        hoverinfo='skip', showlegend=False,
    ))

    tick_colors = [theme.AURORA if m in EQUINOX else theme.SLOW if m in SOLSTICE
                   else theme.DIM for m in range(1, 13)]
    fig.update_layout(**theme.plotly_layout(
        height=height,
        margin=dict(l=44, r=44, t=32, b=32),
        polar=dict(
            bgcolor=theme.PANEL_2,
            hole=0.16,
            radialaxis=dict(range=[base, max_v], showticklabels=True,
                            tickfont=dict(size=10.5, color=theme.FAINT),
                            gridcolor=theme.GRID, linecolor=theme.HAIRLINE,
                            angle=90, tickangle=90),
            angularaxis=dict(
                direction='clockwise', rotation=90,
                tickmode='array', tickvals=theta, ticktext=MONTHS,
                tickfont=dict(family=theme.MONO, size=12.5, color=theme.DIM),
                gridcolor=theme.GRID, linecolor=theme.HAIRLINE,
            ),
        ),
    ))
    # Per-month label colors — Plotly has no per-tick font color, so the
    # equinox/solstice emphasis is added as annotations over the tick ring.
    for i, m in enumerate(range(1, 13)):
        if m in EQUINOX or m in SOLSTICE:
            fig.add_annotation(
                text=f"<b>{MONTHS[i]}</b>", showarrow=False,
                xref='paper', yref='paper',
                x=0.5 + 0.475 * np.sin(np.radians(theta[i])),
                y=0.5 + 0.475 * np.cos(np.radians(theta[i])),
                font=dict(family=theme.MONO, size=12.5, color=tick_colors[i]),
            )

    st.plotly_chart(fig, width='stretch', key='seasonal_chart',
                    config={'displayModeBar': False})

    st.markdown(
        f"<span class='sw-note'>{metric['label']} (wedge color) "
        f"{min_v:.2f}–{max_v:.2f} · "
        f"<span style='color:{theme.AURORA}'>●</span> equinox · "
        f"<span style='color:{theme.SLOW}'>●</span> solstice · "
        f"dashed ring = overall mean {mean_v:.2f}</span>",
        unsafe_allow_html=True)
