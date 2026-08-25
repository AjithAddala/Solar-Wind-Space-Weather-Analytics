"""Hand-computed checks on the Shue (1998) port.

Three cases, each worked out by hand from the published formulas rather than
from the JS implementation, so this catches a transcription error in either
one. A fourth test runs the actual shue.js through node when it is available,
which pins the two implementations together directly.
"""
import math
import shutil
import subprocess

import pytest

from shue import flaring_alpha, magnetopause_r0, shue_radius

REPO_SHUE_JS = 'src/utils/shue.js'


# --- Case 1: the analytically exact one ------------------------------------
# Bz = -8.14 nT, Pdyn = 1.0 nPa.
#   tanh(0.184 * (-8.14 + 8.14)) = tanh(0)   = 0        -> r0 = 10.22 * 1 = 10.22
#   1 ** (-1/6.6)                            = 1
#   alpha = (0.58 - 0.007 * -8.14) * (1 + 0.024 * ln 1)
#         = (0.58 + 0.05698) * 1            = 0.63698
# No transcendental leftovers, so this one is exact to machine precision.

def test_case1_exact_zero_crossing():
    assert magnetopause_r0(-8.14, 1.0) == pytest.approx(10.22, rel=1e-12)
    assert flaring_alpha(-8.14, 1.0) == pytest.approx(0.63698, rel=1e-12)


# --- Case 2: the no-data default (Bz 0 nT, Pdyn 2 nPa) ---------------------
# Used by V5's fallback boundary, so it is worth pinning exactly.
#   0.184 * (0 + 8.14)  = 1.49776
#   tanh(1.49776)       = 0.9047430...
#   10.22 + 1.29 * 0.9047430  = 11.3871185
#   2 ** (-1/6.6) = e ** (-0.1515152 * ln 2) = e ** -0.1050223 = 0.9003046
#   r0    = 11.3871185 * 0.9003046 = 10.2518730
#   alpha = 0.58 * (1 + 0.024 * ln 2) = 0.58 * 1.0166355 = 0.5896486

def test_case2_default_quiet_conditions():
    assert magnetopause_r0(0.0, 2.0) == pytest.approx(10.2518730, rel=1e-7)
    assert flaring_alpha(0.0, 2.0) == pytest.approx(0.5896486, rel=1e-7)


# --- Case 3: severe storm compression --------------------------------------
# Bz = -20 nT, Pdyn = 10 nPa — the regime the README describes, where the
# boundary sweeps inside GEO (6.6107 Re).
#   0.184 * (-20 + 8.14) = -2.18224
#   tanh(-2.18224)       = -0.9748772...
#   10.22 + 1.29 * -0.9748772 = 8.9624084
#   10 ** (-1/6.6) = e ** (-0.1515152 * ln 10) = e ** -0.3488765 = 0.7054800
#   r0    = 8.9624084 * 0.7054800 = 6.3228021
#   alpha = (0.58 + 0.14) * (1 + 0.024 * ln 10) = 0.72 * 1.0552620 = 0.7597887

def test_case3_severe_storm_compresses_inside_geo():
    r0 = magnetopause_r0(-20.0, 10.0)
    assert r0 == pytest.approx(6.3228021, rel=1e-7)
    assert flaring_alpha(-20.0, 10.0) == pytest.approx(0.7597887, rel=1e-7)
    assert r0 < 6.6107, 'severe storm should push the magnetopause inside GEO'


# --- r(theta) ---------------------------------------------------------------

def test_radius_at_subsolar_point_is_r0():
    # theta = 0 -> (2 / (1 + 1)) ** alpha = 1 ** alpha = 1
    assert shue_radius(0.0, 10.22, 0.63698) == pytest.approx(10.22, rel=1e-12)


def test_radius_at_terminator():
    # theta = pi/2 -> (2 / (1 + 0)) ** alpha = 2 ** 0.63698
    #              = e ** (0.63698 * ln 2) = e ** 0.4415174 = 1.5550704
    #   10.22 * 1.5550704 = 15.8928196
    assert shue_radius(math.pi / 2, 10.22, 0.63698) == pytest.approx(15.8928196, rel=1e-7)


def test_radius_flares_monotonically_toward_the_tail():
    r0, alpha = magnetopause_r0(-5.0, 3.0), flaring_alpha(-5.0, 3.0)
    radii = [shue_radius(math.radians(d), r0, alpha) for d in range(0, 160, 10)]
    assert all(b > a for a, b in zip(radii, radii[1:]))


# --- JS `??` / Math.max semantics -------------------------------------------

def test_missing_values_use_the_js_defaults():
    assert magnetopause_r0(None, None) == magnetopause_r0(0.0, 2.0)
    assert flaring_alpha(None, None) == flaring_alpha(0.0, 2.0)


def test_pdyn_is_floored_at_the_epsilon():
    assert magnetopause_r0(0.0, 0.0) == magnetopause_r0(0.0, 0.1)
    assert magnetopause_r0(0.0, -5.0) == magnetopause_r0(0.0, 0.1)


def test_nan_propagates_rather_than_being_floored():
    # JS Math.max(0.1, NaN) is NaN; Python's max(0.1, nan) would return 0.1.
    # A saturated instrument reading must poison the result, not quietly turn
    # into a plausible 0.1 nPa.
    assert math.isnan(magnetopause_r0(0.0, float('nan')))
    assert math.isnan(flaring_alpha(0.0, float('nan')))
    assert math.isnan(magnetopause_r0(float('nan'), 2.0))


# --- Direct equivalence against the original shue.js -------------------------

CASES = [(-8.14, 1.0), (0.0, 2.0), (-20.0, 10.0), (-5.0, 3.0), (12.5, 0.05), (3.3, 47.2)]


@pytest.mark.skipif(shutil.which('node') is None, reason='node not installed')
def test_matches_shue_js_exactly(repo_root):
    # Node's ESM loader rejects a bare Windows path ("protocol 'c:'"), so the
    # import specifier has to be a file:// URL.
    js_path = (repo_root / REPO_SHUE_JS).as_uri()
    cases_js = ','.join(f'[{bz},{pdyn}]' for bz, pdyn in CASES)
    script = f"""
      import {{ magnetopauseR0, flaringAlpha, shueRadius }} from '{js_path}';
      const out = [{cases_js}].map(([bz, p]) => {{
        const r0 = magnetopauseR0(bz, p), a = flaringAlpha(bz, p);
        return [r0, a, shueRadius(Math.PI / 3, r0, a)];
      }});
      console.log(JSON.stringify(out));
    """
    proc = subprocess.run(['node', '--input-type=module', '-e', script],
                          capture_output=True, text=True, cwd=repo_root)
    assert proc.returncode == 0, proc.stderr
    import json
    js = json.loads(proc.stdout)

    for (bz, pdyn), (js_r0, js_alpha, js_radius) in zip(CASES, js):
        r0 = magnetopause_r0(bz, pdyn)
        alpha = flaring_alpha(bz, pdyn)
        assert r0 == pytest.approx(js_r0, rel=1e-15), f'r0 mismatch at Bz={bz} Pdyn={pdyn}'
        assert alpha == pytest.approx(js_alpha, rel=1e-15), f'alpha mismatch at Bz={bz} Pdyn={pdyn}'
        assert shue_radius(math.pi / 3, r0, alpha) == pytest.approx(js_radius, rel=1e-15)
