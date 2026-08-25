"""Checks that filters.py reproduces globalFilters.js semantics.

The JS worked row-by-row; this works column-wise. These pin the behaviours
that a vectorized rewrite is most likely to get wrong.
"""
import pandas as pd
import pytest

from filters import (
    aggregate_daily,
    apply_global_filters,
    default_filters,
    row_severity,
    visible_storm_catalog,
)

CATALOG = [
    {'id': 1, 'start': '2003-10-29T07:00:00', 'end': '2003-10-30T02:00:00',
     'intensity': 'severe'},
    {'id': 2, 'start': '2003-11-20T09:00:00', 'end': '2003-11-21T00:00:00',
     'intensity': 'intense'},
]


def frame(times, **cols):
    return pd.DataFrame({'datetime': times, **cols})


def test_row_severity_marks_inclusive_endpoints():
    df = frame(['2003-10-29T06:00:00',   # before
                '2003-10-29T07:00:00',   # exactly the start
                '2003-10-29T18:00:00',   # inside
                '2003-10-30T02:00:00',   # exactly the end
                '2003-10-30T03:00:00'])  # after
    sev = row_severity(df['datetime'], CATALOG)
    assert list(sev) == ['quiet', 'severe', 'severe', 'severe', 'quiet']


def test_row_severity_tolerates_the_old_z_suffix():
    z_catalog = [{**CATALOG[0], 'start': '2003-10-29T07:00:00Z',
                  'end': '2003-10-30T02:00:00Z'}]
    sev = row_severity(pd.Series(['2003-10-29T18:00:00']), z_catalog)
    assert list(sev) == ['severe']


def test_unchecked_severity_nulls_plotted_fields_but_keeps_the_row():
    df = frame(['2003-10-29T18:00:00', '2003-10-31T18:00:00'],
               flow_speed_kms=[1500.0, 400.0], storm_flag=[1, 0])
    f = default_filters()
    f['severity']['severe'] = False
    out = apply_global_filters(df, f, CATALOG)

    assert len(out) == 2, 'filtering must never drop rows — gaps have to stay gaps'
    # NaN is pandas' null in a float column, and is what Plotly renders as a gap.
    assert pd.isna(out['flow_speed_kms'][0])
    assert out['storm_flag'][0] == 0, 'storm shading must not outlive the nulled data'
    assert out['flow_speed_kms'][1] == 400.0


def test_out_of_range_values_are_nulled_field_by_field():
    df = frame(['2003-06-01T00:00:00'] * 3,
               flow_speed_kms=[300.0, 900.0, 500.0],
               proton_density_ncc=[5.0, 5.0, 5.0])
    f = default_filters()
    f['speed'] = [400, 800]
    out = apply_global_filters(df, f, CATALOG)

    assert pd.isna(out['flow_speed_kms'][0])     # below
    assert pd.isna(out['flow_speed_kms'][1])     # above
    assert out['flow_speed_kms'][2] == 500.0     # inside
    # A speed filter must not touch a different column.
    assert list(out['proton_density_ncc']) == [5.0, 5.0, 5.0]


def test_reversed_bounds_are_normalized():
    df = frame(['2003-06-01T00:00:00'], flow_speed_kms=[500.0])
    f = default_filters()
    f['speed'] = [800, 400]
    assert apply_global_filters(df, f, CATALOG)['flow_speed_kms'][0] == 500.0


def test_aggregate_daily_uses_mean_max_min_per_field():
    df = frame(['2003-10-29T00:00:00', '2003-10-29T01:00:00', '2003-10-30T00:00:00'],
               flow_speed_kms=[400.0, 600.0, 300.0],
               kp=[3.0, 7.0, 2.0],
               dst_omni=[-50.0, -350.0, -20.0],
               storm_flag=[0, 1, 0])
    out = aggregate_daily(df)

    assert list(out['datetime']) == ['2003-10-29T00:00:00', '2003-10-30T00:00:00']
    assert out['flow_speed_kms'][0] == 500.0     # mean
    assert out['kp'][0] == 7.0                   # max
    assert out['dst_omni'][0] == -350.0          # min
    assert out['storm_flag'][0] == 1             # max


def test_aggregate_daily_skips_nulls_and_yields_nan_when_all_null():
    df = frame(['2003-10-29T00:00:00', '2003-10-29T01:00:00'],
               flow_speed_kms=[None, 600.0],
               proton_density_ncc=[None, None],
               kp=[1.0, 2.0], dst_omni=[-10.0, -20.0], storm_flag=[0, 0])
    out = aggregate_daily(df)
    assert out['flow_speed_kms'][0] == 600.0
    assert pd.isna(out['proton_density_ncc'][0])


def test_aggregate_daily_drops_the_columns_the_js_dropped():
    df = frame(['2003-10-29T00:00:00'],
               flow_speed_kms=[400.0], kp=[3.0], dst_omni=[-50.0], storm_flag=[0],
               sw_type=['cme_ejecta'], bz_norm=[0.5])
    out = aggregate_daily(df)
    assert 'sw_type' not in out.columns
    assert 'bz_norm' not in out.columns


@pytest.mark.parametrize('off, expected_ids', [
    ('severe', [2]),
    ('intense', [1]),
])
def test_visible_catalog_narrows_with_the_severity_checkboxes(off, expected_ids):
    f = default_filters()
    f['severity'][off] = False
    assert [s['id'] for s in visible_storm_catalog(CATALOG, f)] == expected_ids


def test_quiet_only_empties_the_storm_catalog():
    f = default_filters()
    for k in ('moderate', 'intense', 'severe'):
        f['severity'][k] = False
    assert visible_storm_catalog(CATALOG, f) == []
