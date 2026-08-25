"""Shock detection — the steepest-delta-Pdyn rule from useStormDetail.js."""
import numpy as np

from storm_detail import DISPLAY_AFTER, DISPLAY_BEFORE, SHOCK_LOOKBACK, find_shock_index


def test_window_constants_match_the_js():
    assert (DISPLAY_BEFORE, DISPLAY_AFTER, SHOCK_LOOKBACK) == (12, 72, 48)


def test_picks_the_steepest_positive_jump():
    #      idx: 0    1    2     3     4     5
    pdyn = np.array([2.0, 2.5, 3.0, 12.0, 12.5, 11.0])
    #  biggest single-hour rise is 3.0 -> 12.0, at index 3
    assert find_shock_index(pdyn, peak_idx=5, lookback=48) == 3


def test_ignores_jumps_after_the_peak():
    pdyn = np.array([2.0, 4.0, 2.0, 2.0, 40.0])
    # The 2 -> 40 jump at index 4 is after the SYM-H minimum, so it is not
    # the shock that drove this storm.
    assert find_shock_index(pdyn, peak_idx=2, lookback=48) == 1


def test_respects_the_lookback_window():
    pdyn = np.array([1.0, 50.0] + [2.0] * 8 + [3.0])
    # With a 2 h lookback, the huge early jump is out of range; the only
    # candidate rise is 2.0 -> 3.0 at index 10.
    assert find_shock_index(pdyn, peak_idx=10, lookback=2) == 10


def test_gaps_are_skipped_not_read_as_zero():
    pdyn = np.array([np.nan, 5.0, 5.2, 6.0])
    # nan -> 5.0 at index 1 is not a 5-unit jump; the real winner is
    # 5.2 -> 6.0 at index 3.
    assert find_shock_index(pdyn, peak_idx=3, lookback=48) == 3


def test_falls_back_to_the_peak_when_pdyn_is_entirely_missing():
    pdyn = np.full(10, np.nan)
    assert find_shock_index(pdyn, peak_idx=7, lookback=48) == 7


def test_a_flat_series_still_returns_an_index():
    # Every delta is 0, so the first candidate wins — but it must not be None.
    pdyn = np.full(10, 4.0)
    idx = find_shock_index(pdyn, peak_idx=7, lookback=48)
    assert isinstance(idx, int) and 0 <= idx <= 7
