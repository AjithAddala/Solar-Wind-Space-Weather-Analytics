"""The "space" palette from src/index.css, plus shared Plotly/CSS defaults.

Same tokens the React panels used, so the two versions look like the same
product. Values are copied verbatim from the Tailwind v4 @theme block.
"""
from __future__ import annotations

BG = '#0A0C10'
PANEL = '#12151C'
PANEL_2 = '#0E1117'
HAIRLINE = '#252B3A'
GRID = '#1E2330'
TEXT = '#E7EAF0'
DIM = '#7C8496'
FAINT = '#4B5265'
VIOLET = '#8B5CF6'
CALM = '#4F8CFF'
DANGER = '#FF5B54'
FAST = '#43D9C8'
SLOW = '#E8A33D'
AURORA = '#5CF2A0'
CME = '#C65FE8'

MONO = "JetBrains Mono, ui-monospace, SFMono-Regular, monospace"
SANS = "Space Grotesk, ui-sans-serif, system-ui, sans-serif"

STORM_WASH = 'rgba(255,91,84,0.10)'

# Driver-type colors and labels — port of src/utils/swType.js.
SW_TYPES = ['slow_stream', 'fast_stream', 'cme_ejecta', 'unknown']
SW_TYPE_COLOR = {
    'slow_stream': '#60a5fa',
    'fast_stream': '#4ade80',
    'cme_ejecta': '#f87171',
    'unknown': '#7C8496',
}
SW_TYPE_LABEL = {
    'slow_stream': 'Slow stream',
    'fast_stream': 'Fast stream',
    'cme_ejecta': 'CME ejecta',
    'unknown': 'Unknown',
}


def plotly_layout(**overrides) -> dict:
    """Layout defaults every panel shares.

    Sized for the spacious layout: the panels are large enough that the
    9-11px type the React panels used (in a cramped one-screen grid) now
    just reads as small.
    """
    layout = dict(
        paper_bgcolor=PANEL_2,
        plot_bgcolor=PANEL_2,
        font=dict(family=MONO, size=13, color=DIM),
        margin=dict(l=68, r=24, t=32, b=44),
        hoverlabel=dict(bgcolor=PANEL, bordercolor=HAIRLINE,
                        font=dict(family=MONO, size=12.5, color=TEXT)),
        legend=dict(font=dict(size=12)),
    )
    layout.update(overrides)
    return layout


def axis_style(**overrides) -> dict:
    style = dict(gridcolor=GRID, zerolinecolor=HAIRLINE, linecolor=HAIRLINE,
                 tickfont=dict(family=MONO, size=11.5, color=DIM))
    style.update(overrides)
    return style


# Page chrome. Streamlit's own theme is set in .streamlit/config.toml; this
# covers the bits config.toml can't reach (panel borders, monospace numerics,
# tighter block padding so five panels fit closer to one screen).
PAGE_CSS = f"""
<style>
  .block-container {{ padding-top: 2.2rem; padding-bottom: 2rem;
                      padding-left: 2.2rem; padding-right: 2.2rem;
                      max-width: 100%; }}
  .sw-panel-title {{ font-family: {SANS}; font-size: 1.25rem; font-weight: 600;
                     color: {TEXT}; margin: 0 0 .2rem 0; letter-spacing: -.01em; }}
  .sw-panel-sub {{ font-family: {MONO}; font-size: 0.78rem; color: {FAINT};
                   margin: 0 0 .5rem 0; }}
  .sw-card {{ font-family: {MONO}; font-size: 0.82rem; color: {DIM};
              background: {PANEL}; border: 1px solid {VIOLET};
              border-radius: 8px; padding: .6rem .85rem; line-height: 1.65; }}
  .sw-card b {{ color: {TEXT}; }}
  .sw-card .hd {{ color: #c4b5fd; font-weight: 600; }}
  .sw-note {{ font-family: {MONO}; font-size: 0.78rem; color: {FAINT}; }}
  .sw-chip {{ font-family: {MONO}; font-size: 0.78rem; padding: .12rem .45rem;
              border-radius: 4px; margin-right: .3rem; white-space: nowrap; }}
  /* Dividers separate the spacious rows — keep them subtle. */
  hr {{ border-color: {HAIRLINE} !important; margin: .6rem 0 1.1rem 0 !important; }}
  div[data-testid="stMetricValue"] {{ font-family: {MONO}; }}
  section[data-testid="stSidebar"] {{ border-right: 1px solid {HAIRLINE}; }}
</style>
"""
