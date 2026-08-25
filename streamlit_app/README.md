# Streamlit + FastAPI port

A second front end for the same dashboard, built on Streamlit + Plotly and
served by a FastAPI backend. Nothing from the original stack was removed:
`src/` and `server/app.py` still work exactly as before, so the two can be run
side by side and diffed.

| | Original | This port |
|---|---|---|
| Front end | React 19 + D3 v7 (`src/`) | Streamlit + Plotly (`streamlit_app/`) |
| Backend | Flask (`server/app.py`, :5000) | FastAPI (`server/api.py`, :5001) |
| Data | `server/omni_processed.csv` | `server/omni_processed.parquet`, CSV fallback |

`DataPreprocessing/` and `server/omni_processed.csv` are untouched.

---

## 1. Install (Windows / cmd.exe, Anaconda)

```bat
cd /d "%USERPROFILE%\OneDrive\Desktop\Projects\Solar-Wind-Space-Weather-Analytics"
pip install -r server\requirements-api.txt
```

## 2. Build the Parquet file (once)

```bat
python server\convert_to_parquet.py
```

92 MB CSV to 34 MB Parquet; startup load drops from ~1.0 s to ~0.4 s. If the
Parquet is missing, `api.py` falls back to the CSV automatically, so this step
is optional.

## 3. Run — two terminals

```bat
:: Terminal 1 — FastAPI on :5001
python -m uvicorn api:app --port 5001 --app-dir server

:: Terminal 2 — Streamlit on :8501
streamlit run streamlit_app\app.py
```

Open <http://localhost:8501>. Point the app at a different backend with
`set SW_API_BASE=http://127.0.0.1:5001` before launching Streamlit.

Interactive API docs, which the Flask version never had, are at
<http://localhost:5001/docs>.

---

## 4. Verifying the port

### Backend vs the old Flask API

Run both backends, then diff every endpoint:

```bat
:: Terminal 1
python server\app.py
:: Terminal 2
python -m uvicorn api:app --port 5001 --app-dir server
:: Terminal 3
python server\verify_port.py
```

20 checks, all passing. Responses are byte-identical everywhere except the two
places the port deliberately changes — see section 6.

### Unit tests

```bat
python -m pytest streamlit_app\tests -q
```

53 tests. `test_shue.py` checks the magnetopause model against three
hand-computed cases and, when Node is installed, against the real
`src/utils/shue.js` at `rel=1e-15`. `test_orbital.py` checks the exposure
weights against the numbers published in README section 3.1.

### Every view, headless

```bat
python streamlit_app\tools\smoke.py
python streamlit_app\tools\smoke.py "Phase Space"
```

Runs the app through `streamlit.testing.v1.AppTest` for each panel plus 16
variant and interaction cases (storm stepping, presets, zoom/pan, reset,
compare-vs, empty-filter states, the +/-6 h orbital gap fallback).

---

## 5. What is where

```
streamlit_app/
  app.py                  Layout, shared state wiring, the 5-panel grid
  sidebar.py              MenuBar.jsx — range, presets, storm controls, filters
  state.py                App.jsx's useState block, as session state
  filters.py              Port of src/utils/globalFilters.js
  shue.py                 Port of src/utils/shue.js
  storm_detail.py         Port of src/hooks/useStormDetail.js (shock alignment)
  api_client.py           Cached fetches, keyed on the date range
  theme.py                The "space" palette from src/index.css
  views/
    orbital.py            V5 physics; embeds the canvas as a custom component
    timeseries.py         V1
    phase_space.py        V2
    seasonal.py           SeasonalPattern
    escalation.py         ThreatEscalation
  components/
    orbital_scene.html    V5's canvas + rAF code, React wrapper stripped
  tests/                  pytest
  tools/smoke.py          Headless per-view runner

server/
  api.py                  FastAPI port of app.py
  convert_to_parquet.py   CSV -> Parquet
  verify_port.py          Diffs api.py against app.py
  requirements-api.txt
```

---

## 6. Deliberate differences from the Flask API

Both are fixes, and `verify_port.py` asserts them rather than tolerating them.

**`end` is inclusive of the whole end day.** Flask compared
`df.datetime <= end`, so `end=2003-11-10` stopped at midnight and dropped 23
hours. `fetchWindow.js` worked around it by requesting an extra day and
trimming client-side. `server/api.py:_inclusive_end` fixes it at the source:
a bare date now means "through the end of this day", while an `end` carrying a
real time of day is still honoured exactly. The Streamlit client passes ranges
straight through — no workaround.

**One timestamp format everywhere.** The storm catalog was the only endpoint
appending a `Z`, which forced a `stripZ()` helper into three separate client
files. Every endpoint now emits `%Y-%m-%dT%H:%M:%S`.

One consequence worth knowing: for a given `start`/`end`, `/api/seasonal` and
`/api/escalation_flow` now count up to 23 more hours than Flask did. That is
the bug fix, not drift — `verify_port.py` proves the new total is exactly
`old(end + 1 day)` minus the one boundary hour.

---

## 7. Where this version is worse than the React one

Honest list.

1. **No playback.** Deliberately skipped — Streamlit reruns the whole script
   per frame, so an hour-by-hour sweep is unusable. The hour cursor survives as
   a sidebar slider, and still drives all three panels that consumed it.
2. **Every interaction is a server round-trip.** Changing the color channel in
   Phase Space, or the parameter in Time Series, re-runs the script and
   re-sends the figure. D3 mutated the existing SVG. On a full year at hourly
   resolution this is a visible pause; daily resolution (the default) is fine.
3. **The page scrolls.** The React layout was a single non-scrolling screen
   with `h-screen` panels. Streamlit has no viewport-fitting layout, so
   cramming five panels onto one screen only made them unreadable. The
   default is therefore **Spacious** — one panel per row, with Phase Space
   and Seasonal paired since both are square — which trades the one-screen
   overview for legibility. Sidebar → Display → Layout switches to
   **Compact grid** (the original React arrangement) or to a single
   full-width panel, which is what replaces the per-panel ⛶ button.
4. **No shared crosshair across panels.** Plotly's unified hover works within
   one figure, so Time Series still shows every parameter at the hovered hour,
   but hovering Time Series can't highlight the matching point in Phase Space.
   Streamlit gets no hover events, only selection events.
5. **Lasso is coarser.** D3 hit-tested a freehand polygon with
   `d3.polygonContains`. Plotly's lasso is close, but the selection only
   returns on mouse-up and the round-trip means the summary card appears a
   beat later.
6. **Storm shading is `layer='below'` rects, not per-row.** Visually equivalent
   here, but a storm interval can't be styled differently per subplot the way
   the D3 version could.
7. **The Seasonal chart's equinox/solstice month labels are annotations.**
   Plotly has no per-tick font color, so the colored month labels are drawn
   over the tick ring rather than being the ticks. At small panel widths they
   can sit a pixel or two off the tick they belong to.
8. **Orbital shell toggles live inside the canvas iframe**, not with the other
   controls in the sidebar. That is on purpose — routing them through
   Streamlit would restart the animation on every toggle — but it does split
   that panel's controls across two places.

What is *not* worse: the orbital scene itself. It is the same canvas code at
the same frame rate, because it never re-enters Python once drawn.
