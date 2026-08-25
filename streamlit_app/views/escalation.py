"""Threat Escalation Flow — port of src/components/ThreatEscalation.jsx.

The same three stages — driver type → Bz direction → storm outcome — over
every hour in the loaded range. The React version hand-built SVG ribbons
because d3-sankey wasn't wanted; Plotly has a real Sankey trace, so the
layout work disappears and only the model-building survives the port.

Follows the Date Range only, like Seasonal Pattern.
"""
from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

import theme
from api_client import ApiError, fetch_escalation_flow
from theme import SW_TYPE_COLOR, SW_TYPE_LABEL, SW_TYPES

SOUTH_COLOR = {False: '#4F8CFF', True: '#f87171'}
SOUTH_LABEL = {False: 'Northward Bz', True: 'Southward Bz'}
STORM_COLOR = {False: '#43D9C8', True: '#FF5B54'}
STORM_LABEL = {False: 'Quiet hour', True: 'Storm hour'}


def _hex_to_rgba(h: str, alpha: float) -> str:
    h = h.lstrip('#')
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return f'rgba({r},{g},{b},{alpha})'


def build_model(flow: list[dict]) -> dict | None:
    """Node values and link values for the three columns."""
    total = sum(f['count'] for f in flow)
    if not total:
        return None

    def s(pred):
        return sum(f['count'] for f in flow if pred(f))

    nodes, index = [], {}

    def add(node_id, label, color, value):
        index[node_id] = len(nodes)
        nodes.append(dict(id=node_id, label=label, color=color, value=value))

    for t in SW_TYPES:
        v = s(lambda f, t=t: f['sw_type'] == t)
        if v > 0:
            add(f'sw:{t}', SW_TYPE_LABEL[t], SW_TYPE_COLOR[t], v)
    for b in (False, True):
        add(f'south:{b}', SOUTH_LABEL[b], SOUTH_COLOR[b],
            s(lambda f, b=b: f['bz_southward'] == b))
    for b in (False, True):
        add(f'storm:{b}', STORM_LABEL[b], STORM_COLOR[b],
            s(lambda f, b=b: f['storm_flag'] == b))

    links = []
    for t in SW_TYPES:
        for b in (False, True):
            v = s(lambda f, t=t, b=b: f['sw_type'] == t and f['bz_southward'] == b)
            if v > 0:
                links.append((f'sw:{t}', f'south:{b}', v, SW_TYPE_COLOR[t]))
    for b in (False, True):
        for st_ in (False, True):
            v = s(lambda f, b=b, st_=st_: f['bz_southward'] == b and f['storm_flag'] == st_)
            if v > 0:
                links.append((f'south:{b}', f'storm:{st_}', v, SOUTH_COLOR[b]))

    # Storm rate by driver, marginal over Bz sign.
    storm_rate = {}
    for t in SW_TYPES:
        tot = s(lambda f, t=t: f['sw_type'] == t)
        if tot > 0:
            stormed = s(lambda f, t=t: f['sw_type'] == t and f['storm_flag'])
            storm_rate[t] = round(100 * stormed / tot)

    return dict(nodes=nodes, index=index, links=links, total=total, storm_rate=storm_rate)


def render(start: str, end: str, height: int = 420) -> None:
    st.markdown("<p class='sw-panel-title'>Threat Escalation Flow</p>",
                unsafe_allow_html=True)
    st.markdown("<p class='sw-panel-sub'>driver → Bz direction → storm outcome</p>",
                unsafe_allow_html=True)

    try:
        flow = fetch_escalation_flow(start, end)
    except ApiError as e:
        st.error(f'Could not load escalation data: {e}')
        return

    model = build_model(flow)
    if model is None:
        st.warning('No hours in this range.')
        return

    total = model['total']
    idx = model['index']

    fig = go.Figure(go.Sankey(
        arrangement='snap',
        node=dict(
            label=[f"{n['label']}  {100 * n['value'] / total:.1f}%" for n in model['nodes']],
            color=[n['color'] for n in model['nodes']],
            pad=18, thickness=18,
            line=dict(color=theme.BG, width=0),
            customdata=[f"{n['value']:,} hours ({100 * n['value'] / total:.1f}%)"
                        for n in model['nodes']],
            hovertemplate='<b>%{label}</b><br>%{customdata}<extra></extra>',
        ),
        link=dict(
            source=[idx[a] for a, _, _, _ in model['links']],
            target=[idx[b] for _, b, _, _ in model['links']],
            value=[v for _, _, v, _ in model['links']],
            color=[_hex_to_rgba(c, 0.28) for _, _, _, c in model['links']],
            customdata=[f"{v:,} hours ({100 * v / total:.1f}%)"
                        for _, _, v, _ in model['links']],
            hovertemplate='%{source.label} → %{target.label}<br>%{customdata}<extra></extra>',
        ),
    ))

    fig.update_layout(**theme.plotly_layout(
        height=height, margin=dict(l=14, r=14, t=14, b=14),
        font=dict(family=theme.MONO, size=13, color=theme.TEXT),
    ))

    st.plotly_chart(fig, width='stretch', key='escalation_chart',
                    config={'displayModeBar': False})

    rate = ' · '.join(
        f"<b style='color:{SW_TYPE_COLOR[t]}'>{SW_TYPE_LABEL[t]} {model['storm_rate'][t]}%</b>"
        for t in SW_TYPES if t in model['storm_rate'])
    st.markdown(f"<span class='sw-note'>Storm rate by driver: {rate}</span>",
                unsafe_allow_html=True)
