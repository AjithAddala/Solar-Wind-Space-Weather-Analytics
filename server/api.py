"""FastAPI port of server/app.py.

Same six endpoints, same response shapes and field names as README section 5,
so responses can be diffed against the Flask version (see verify_port.py).
app.py is left in place untouched as the reference implementation.

Two deliberate behavioural differences from Flask, both fixes:

1. `end` is now inclusive of the whole end day (see _inclusive_end).
2. Every endpoint emits timestamps in the same ISO format. The Flask storm
   catalog was the only endpoint appending a `Z` suffix, which forced every
   client comparison through a stripZ() helper.

Run:
    python -m uvicorn api:app --port 5001 --app-dir server
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import Optional

import pandas as pd
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PARQUET_PATH = os.path.join(BASE_DIR, 'omni_processed.parquet')
CSV_PATH = os.path.join(BASE_DIR, 'omni_processed.csv')

# The 19 fields /api/data returns per row, in order. Identical to app.py's COLS.
COLS = [
    'datetime', 'flow_speed_kms', 'proton_density_ncc', 'bz_gsm_nT',
    'pdyn_computed_nPa', 'dst_omni', 'kp', 'storm_flag', 'imf_mag_scalar_nT',
    'ae_index_nT', 'sym_h_nT', 'proton_temp_K', 'sw_type',
    'bz_norm', 'speed_norm', 'density_norm', 'ae_norm', 'pdyn_norm', 'imf_norm',
]

ISO = '%Y-%m-%dT%H:%M:%S'


# ---------------------------------------------------------------- startup state

class Store:
    """Everything loaded or precomputed once at startup."""
    df: pd.DataFrame
    orbital_storms: list['Storm']
    seasonal: list['SeasonalMonth']
    escalation_flow: list['FlowRow']
    source: str


STORE = Store()


def load_frame() -> tuple[pd.DataFrame, str]:
    """Parquet if present (~3x faster, ~1/3 the bytes), CSV otherwise.

    Both paths produce the same frame: parsed datetimes, sorted, index reset —
    /api/storms groups on contiguous index positions, so the reset matters.
    """
    if os.path.exists(PARQUET_PATH):
        frame = pd.read_parquet(PARQUET_PATH)
        frame['datetime'] = pd.to_datetime(frame['datetime'])
        source = PARQUET_PATH
    else:
        frame = pd.read_csv(CSV_PATH, parse_dates=['datetime'])
        source = CSV_PATH
    return frame.sort_values('datetime').reset_index(drop=True), source


@asynccontextmanager
async def lifespan(app: FastAPI):
    STORE.df, STORE.source = load_frame()
    print(f'[api] loaded {len(STORE.df):,} rows from {os.path.basename(STORE.source)}')
    STORE.orbital_storms = build_storm_catalog(STORE.df)
    STORE.seasonal = build_seasonal(STORE.df)
    STORE.escalation_flow = build_escalation_flow(STORE.df)
    print(f'[api] precomputed {len(STORE.orbital_storms)} storms, '
          f'{len(STORE.seasonal)} seasonal months, '
          f'{len(STORE.escalation_flow)} flow rows')
    yield
    STORE.df = pd.DataFrame()


app = FastAPI(title='Solar Wind & Space Weather Analytics API', version='2.0', lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=['*'], allow_credentials=True,
    allow_methods=['*'], allow_headers=['*'],
)


# ------------------------------------------------------------------- range fix

def _inclusive_end(end: str) -> pd.Timestamp:
    """Turn an `end` query param into a timestamp that includes the whole day.

    The Flask version compared `df.datetime <= end` directly, so a bare date
    like `end=2003-11-10` parsed to 2003-11-10 00:00:00 and silently dropped
    the other 23 hours of that day. The client worked around it in
    src/utils/fetchWindow.js by requesting one extra day and trimming the
    result — a hack that every caller had to remember.

    Fixed here instead: a bare date (or an explicit midnight) is extended to
    the last instant of that day, so `end` means "through the end of this
    day". An `end` that carries a real time of day is left exactly as given,
    so callers that want hour precision still get it.
    """
    ts = pd.Timestamp(end)
    if ts == ts.normalize():
        return ts + pd.Timedelta(days=1) - pd.Timedelta(nanoseconds=1)
    return ts


def _range_mask(frame: pd.DataFrame, start: Optional[str], end: Optional[str]) -> pd.Series:
    mask = pd.Series(True, index=frame.index)
    if start is not None:
        mask &= frame['datetime'] >= pd.Timestamp(start)
    if end is not None:
        mask &= frame['datetime'] <= _inclusive_end(end)
    return mask


def _slice(frame: pd.DataFrame, start: Optional[str], end: Optional[str]) -> pd.DataFrame:
    if start is None and end is None:
        return frame
    return frame[_range_mask(frame, start, end)]


def _round(x, nd: int) -> Optional[float]:
    return None if pd.isna(x) else round(float(x), nd)


def _opt_float(x) -> Optional[float]:
    return None if pd.isna(x) else float(x)


# ---------------------------------------------------------------------- models

class DataRow(BaseModel):
    datetime: str
    flow_speed_kms: Optional[float] = None
    proton_density_ncc: Optional[float] = None
    bz_gsm_nT: Optional[float] = None
    pdyn_computed_nPa: Optional[float] = None
    dst_omni: Optional[float] = None
    kp: Optional[float] = None
    storm_flag: Optional[int] = None
    imf_mag_scalar_nT: Optional[float] = None
    ae_index_nT: Optional[float] = None
    sym_h_nT: Optional[float] = None
    proton_temp_K: Optional[float] = None
    sw_type: Optional[str] = None
    bz_norm: Optional[float] = None
    speed_norm: Optional[float] = None
    density_norm: Optional[float] = None
    ae_norm: Optional[float] = None
    pdyn_norm: Optional[float] = None
    imf_norm: Optional[float] = None


class Storm(BaseModel):
    """One entry of the precomputed storm catalog (/api/orbital/storms)."""
    id: int
    start: str
    end: str
    peak_time: str
    peak_dst_nT: float
    duration_hrs: int
    intensity: str
    peak_kp: Optional[float] = None
    peak_speed_kms: Optional[float] = None
    sw_type: Optional[str] = None


class LegacyStorm(BaseModel):
    """One contiguous storm_flag run (/api/storms)."""
    start: str
    end: str
    min_dst: Optional[float] = None
    max_kp: Optional[float] = None


class SeasonalMonth(BaseModel):
    month: int
    meanKp: Optional[float] = None
    meanAE: Optional[float] = None
    meanElectricField: Optional[float] = None
    n: int


class FlowRow(BaseModel):
    sw_type: str
    bz_southward: bool
    storm_flag: bool
    count: int


class DatasetRange(BaseModel):
    min: str
    max: str


# ----------------------------------------------------------- startup aggregates

def build_storm_catalog(frame: pd.DataFrame) -> list[Storm]:
    """Contiguous hourly runs of SYM-H < -50 nT lasting >= 3 h.

    Ported unchanged from app.build_storm_catalog; only the timestamp format
    differs (no `Z` suffix — see module docstring).
    """
    below = frame['sym_h_nT'] < -50
    run_id = (below != below.shift()).cumsum()
    storms: list[Storm] = []
    for _, run in frame[below].groupby(run_id[below]):
        if len(run) < 3:
            continue
        peak = run.loc[run['sym_h_nT'].idxmin()]
        peak_dst = float(run['sym_h_nT'].min())
        storms.append(Storm(
            id=len(storms) + 1,
            start=run['datetime'].iloc[0].strftime(ISO),
            end=run['datetime'].iloc[-1].strftime(ISO),
            peak_time=peak['datetime'].strftime(ISO),
            peak_dst_nT=round(peak_dst, 1),
            duration_hrs=int(len(run)),
            intensity='severe' if peak_dst <= -200 else 'intense' if peak_dst <= -100 else 'moderate',
            peak_kp=_round(peak['kp'], 1),
            peak_speed_kms=_opt_float(peak['flow_speed_kms']),
            sw_type=None if pd.isna(peak['sw_type']) else peak['sw_type'],
        ))
    return storms


def build_seasonal(frame: pd.DataFrame,
                   start: Optional[str] = None,
                   end: Optional[str] = None) -> list[SeasonalMonth]:
    """Mean Kp/AE/electric-field by calendar month (Russell-McPherron effect)."""
    sub_df = _slice(frame, start, end)
    out: list[SeasonalMonth] = []
    for m in range(1, 13):
        sub = sub_df[sub_df['datetime'].dt.month == m]
        out.append(SeasonalMonth(
            month=m,
            meanKp=_round(sub['kp'].mean(), 2),
            meanAE=_round(sub['ae_index_nT'].mean(), 1),
            meanElectricField=_round(sub['electric_field_mVm'].mean(), 3),
            n=int(len(sub)),
        ))
    return out


def build_escalation_flow(frame: pd.DataFrame,
                          start: Optional[str] = None,
                          end: Optional[str] = None) -> list[FlowRow]:
    """Every hour classified by driver type, Bz direction, and storm outcome."""
    sub_df = _slice(frame, start, end)
    grouped = sub_df.groupby(['sw_type', 'bz_southward', 'storm_flag']).size()
    return [
        FlowRow(sw_type=t, bz_southward=bool(south), storm_flag=bool(storm), count=int(count))
        for (t, south, storm), count in grouped.items()
    ]


# ------------------------------------------------------------------- endpoints

@app.get('/api/data', response_model=list[DataRow])
def get_data(start: str = Query('2003-10-25'), end: str = Query('2003-11-10')) -> list[DataRow]:
    """Hourly records in [start, end], inclusive of the whole end day."""
    df = STORE.df
    subset = df.loc[_range_mask(df, start, end), COLS].copy()
    subset['datetime'] = subset['datetime'].dt.strftime(ISO)
    records = subset.astype(object).where(pd.notna(subset), None).to_dict('records')
    return [DataRow(**r) for r in records]


@app.get('/api/orbital/storms', response_model=list[Storm])
def get_orbital_storms() -> list[Storm]:
    """Storm catalog, precomputed at startup."""
    return STORE.orbital_storms


@app.get('/api/seasonal', response_model=list[SeasonalMonth])
def get_seasonal(start: Optional[str] = None, end: Optional[str] = None) -> list[SeasonalMonth]:
    """No params = the precomputed full-dataset aggregate."""
    if start is None and end is None:
        return STORE.seasonal
    return build_seasonal(STORE.df, start, end)


@app.get('/api/escalation_flow', response_model=list[FlowRow])
def get_escalation_flow(start: Optional[str] = None, end: Optional[str] = None) -> list[FlowRow]:
    """No params = the precomputed full-dataset flow."""
    if start is None and end is None:
        return STORE.escalation_flow
    return build_escalation_flow(STORE.df, start, end)


@app.get('/api/storms', response_model=list[LegacyStorm])
def get_storms() -> list[LegacyStorm]:
    """Legacy: contiguous storm_flag runs with min_dst / max_kp."""
    df = STORE.df
    sdf = df[df['storm_flag'] == 1].copy()
    sdf['group'] = (sdf.index.to_series().diff().fillna(1) > 1).cumsum()
    events: list[LegacyStorm] = []
    for _, g in sdf.groupby('group'):
        events.append(LegacyStorm(
            start=g['datetime'].min().strftime(ISO),
            end=g['datetime'].max().strftime(ISO),
            min_dst=_opt_float(g['dst_omni'].min()),
            max_kp=_opt_float(g['kp'].max()),
        ))
    return events


@app.get('/api/range', response_model=DatasetRange)
def get_range() -> DatasetRange:
    df = STORE.df
    return DatasetRange(
        min=df['datetime'].min().strftime(ISO),
        max=df['datetime'].max().strftime(ISO),
    )


if __name__ == '__main__':
    import uvicorn
    uvicorn.run(app, host='127.0.0.1', port=5001)
