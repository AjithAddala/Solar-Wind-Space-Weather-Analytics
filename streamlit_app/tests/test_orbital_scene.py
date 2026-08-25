"""The canvas scene is JS in a string, so nothing else type-checks it.

AppTest renders the component as an opaque iframe and never parses its
contents, which means a syntax error in orbital_scene.html would sail past
every other test and only show up as a blank panel in the browser.
"""
import json
import re
import shutil
import subprocess

import pytest

from views.orbital import SCENE_HTML, build_frame
from tests.test_orbital import GOOD, day

HTML = SCENE_HTML.read_text(encoding='utf-8')


def _script_body() -> str:
    m = re.search(r'<script>(.*)</script>', HTML, re.S)
    assert m, 'no <script> block in orbital_scene.html'
    return m.group(1)


def test_template_has_exactly_one_payload_placeholder():
    assert HTML.count('__PAYLOAD__') == 1


def test_rendered_payload_is_valid_json():
    frame = build_frame(day({0: GOOD}), 0)
    payload = json.dumps({'frame': frame, 'date': '2003-10-29', 'hour': 0},
                         allow_nan=False)
    rendered = HTML.replace('__PAYLOAD__', payload)
    assert '__PAYLOAD__' not in rendered
    body = re.search(r'const PAYLOAD = (\{.*?\});', rendered, re.S).group(1)
    assert json.loads(body)['frame']['scores']['GEO'] > 0


@pytest.mark.parametrize('name', [
    'shueRadius', 'viridisRgb', 'drawSun', 'drawEarth', 'drawStars',
    'drawShockRings', 'drawDipoleFieldLines', 'drawSolarWindStreamlines',
    'legendChip', 'buildTopBar',
])
def test_scene_keeps_the_v5_drawing_functions(name):
    assert f'function {name}(' in HTML


def test_scene_reads_shue_params_from_python_rather_than_recomputing_them():
    # r0/alpha must come from shue.py so there is one implementation of the
    # model per process; only r(theta) is evaluated per-pixel in JS.
    assert 'F.mp.r0' in HTML and 'F.mp.alpha' in HTML
    assert 'magnetopauseR0' not in HTML, 'r0 should not be recomputed in JS'
    assert 'flaringAlpha' not in HTML, 'alpha should not be recomputed in JS'


@pytest.mark.skipif(shutil.which('node') is None, reason='node not installed')
def test_scene_javascript_parses(tmp_path):
    frame = build_frame(day({0: GOOD}), 0)
    payload = json.dumps({'frame': frame, 'date': '2003-10-29', 'hour': 0},
                         allow_nan=False)
    js = _script_body().replace('__PAYLOAD__', payload)
    js_file = tmp_path / 'scene.js'
    js_file.write_text(js, encoding='utf-8')

    proc = subprocess.run(['node', '--check', str(js_file)],
                          capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.skipif(shutil.which('node') is None, reason='node not installed')
def test_scene_physics_helpers_agree_with_shue_py(tmp_path):
    """Run the scene's own shueRadius against the Python one."""
    import math
    from shue import shue_radius

    js = _script_body().replace('__PAYLOAD__', '{"frame":{}}')
    # Stop before the DOM work — only the pure helpers are wanted here.
    js = js.split('// ---------------------------------------------------------------- top bar')[0]
    js += """
      const out = [[0, 10.22, 0.63698], [1.0472, 8.5, 0.7], [2.1, 6.32, 0.76]]
        .map(([th, r0, a]) => shueRadius(th, r0, a));
      console.log(JSON.stringify(out));
    """
    js_file = tmp_path / 'helpers.js'
    js_file.write_text(js, encoding='utf-8')
    proc = subprocess.run(['node', str(js_file)], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr

    got = json.loads(proc.stdout)
    expected = [shue_radius(th, r0, a) for th, r0, a in
                [(0, 10.22, 0.63698), (1.0472, 8.5, 0.7), (2.1, 6.32, 0.76)]]
    for g, e in zip(got, expected):
        assert g == pytest.approx(e, rel=1e-15)
    assert not any(math.isnan(v) for v in got)
