"""Headless per-view smoke test — runs app.py through Streamlit's AppTest.

The backend must be up. Runs the whole script for every layout mode and for
each panel in turn (using the Layout selector to isolate one view at a time)
and reports any exception Streamlit caught, so a broken view is attributable
to that view.

    python streamlit_app\\tools\\smoke.py            # every layout + panel
    python streamlit_app\\tools\\smoke.py "Seasonal" # just one
"""
import sys
from datetime import date
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP_DIR))

from streamlit.testing.v1 import AppTest  # noqa: E402

from state import LAYOUT_COMPACT, LAYOUT_SPACIOUS  # noqa: E402

PANELS = [LAYOUT_SPACIOUS, LAYOUT_COMPACT, 'Orbital Simulator', 'Phase Space',
          'Seasonal', 'Time Series', 'Threat Escalation']

# Cases beyond the plain default load, as (label, session-state overrides).
EXTRA_CASES = [
    ('Time Series · hourly', {'focus': 'Time Series', 'resolution': 'hourly'}),
    # sel_res has to move with resolution, or the selection is (correctly)
    # dropped as stale before the view ever draws it.
    ('Time Series · lasso ticks', {'focus': 'Time Series', 'resolution': 'hourly',
                                   'sel_res': 'hourly',
                                   'selected_points': ['2003-01-02T05:00:00',
                                                       '2003-01-02T06:00:00']}),
    ('Phase Space · Kp channel', {'focus': 'Phase Space', 'ps_channel': 'kp'}),
    ('Phase Space · |B| channel', {'focus': 'Phase Space',
                                   'ps_channel': 'imf_mag_scalar_nT'}),
    ('Seasonal · AE', {'focus': 'Seasonal', 'seasonal_metric': 'meanAE'}),
    ('Seasonal · Ey', {'focus': 'Seasonal', 'seasonal_metric': 'meanElectricField'}),
]


def run(label: str, overrides: dict, clicks: tuple[str, ...] = (),
        check=None) -> bool:
    at = AppTest.from_file(str(APP_DIR / 'app.py'), default_timeout=180)
    at.run()
    for k, v in overrides.items():
        at.session_state[k] = v
    if overrides:
        at.run()
    for key in clicks:
        at.button(key=key).click().run()

    if at.exception:
        print(f'  FAIL  {label}')
        for e in at.exception:
            print(f'        {e.type}: {e.message}'.replace('\n', '\n        '))
            if e.stack_trace:
                print('        ' + '        '.join(e.stack_trace[-6:]))
        return False

    errs = [e.value for e in at.error]
    if errs:
        print(f'  FAIL  {label} — st.error: {errs[0][:160]}')
        return False

    if check is not None:
        ok, detail = check(at)
        if not ok:
            print(f'  FAIL  {label} — {detail}')
            return False
        print(f'  PASS  {label} — {detail}')
        return True

    print(f'  PASS  {label}')
    return True


# Interaction cases: (label, overrides, buttons to click, assertion on the app).
def _range_moved(at):
    moved = at.session_state.start != date(2003, 1, 1)
    return moved, f'range now {at.session_state.start} → {at.session_state.end}'


def _storm_picked(at):
    s = at.session_state.selected_storm
    return s is not None, f"storm {s['start'][:10] if s else 'none'}"


def _back_to_defaults(at):
    ok = (at.session_state.start == date(2003, 1, 1)
          and at.session_state.end == date(2003, 12, 31)
          and at.session_state.selected_points == []
          and at.session_state.sev_severe is True)
    return ok, 'defaults restored'


def _nothing_plotted(at):
    warns = [w.value for w in at.warning]
    return bool(warns), f'{len(warns)} empty-state message(s)'


def _selection_cleared(at):
    """Clearing must survive the rerun.

    st.plotly_chart replays its last selection event on every rerun, so
    without a fresh widget key the clear is undone before it is visible.
    """
    ok = at.session_state.selected_points == [] and at.session_state.ps_nonce > 0
    return ok, f'points={at.session_state.selected_points} nonce={at.session_state.ps_nonce}'


def _drag_discarded(at):
    ok = (at.session_state.draft_start == at.session_state.start
          and at.session_state.draft_end == at.session_state.end
          and at.session_state.ts_nonce > 0)
    return ok, f'draft back to {at.session_state.draft_start} nonce={at.session_state.ts_nonce}'


INTERACTIONS = [
    ('Pan right → range moves', {}, ('btn_pan_r',), _range_moved),
    ('Zoom in → range narrows', {}, ('btn_zoom_in',), _range_moved),
    ('Zoom out → range widens', {}, ('btn_zoom_out',), _range_moved),
    ('Preset: Halloween 2003', {}, ('btn_preset_0',), _range_moved),
    ('Preset: St. Patrick 2015', {}, ('btn_preset_1',), _range_moved),
    ('Storm stepper ▶', {}, ('btn_next_storm',), _storm_picked),
    ('Storm stepper ▶ ▶ ◀', {}, ('btn_next_storm', 'btn_next_storm', 'btn_prev_storm'),
     _storm_picked),
    ('Reset after changes',
     {'resolution': 'hourly', 'sev_severe': False,
      'selected_points': ['2003-01-02T05:00:00']}, ('btn_reset',), _back_to_defaults),
    # Storm + comparison drives the shock-aligned overlay in Time Series.
    ('Compare vs (shock-aligned)',
     {'focus': 'Time Series', 'resolution': 'hourly'}, ('btn_next_storm',), None),
    ('Filters null everything out',
     {'focus': 'Phase Space', 'f_speed_lo': 9000, 'f_speed_hi': 9500}, (), _nothing_plotted),
    ('Severity all off',
     {'sev_moderate': False, 'sev_intense': False, 'sev_severe': False}, (), None),
    ('Orbital: known data gap',
     {'focus': 'Orbital Simulator', 'sim_date': date(1995, 1, 1), 'sim_hour': 3}, (), None),
    ('Orbital: Halloween storm peak',
     {'focus': 'Orbital Simulator', 'sim_date': date(2003, 10, 30), 'sim_hour': 0}, (), None),
    ('Clear selection sticks',
     {'resolution': 'hourly', 'sel_res': 'hourly',
      'selected_points': ['2003-01-02T05:00:00', '2003-01-02T06:00:00']},
     ('btn_clear_sel',), _selection_cleared),
    ('Resolution switch drops a stale selection',
     {'resolution': 'hourly', 'sel_res': 'daily',
      'selected_points': ['2003-01-02T05:00:00']}, (), _selection_cleared),
    ('Discard pending range sticks',
     {'draft_start': date(2003, 5, 1), 'draft_end': date(2003, 6, 1),
      'focus': 'Time Series'},
     ('ts_discard',), _drag_discarded),
    ('Apply pending range loads it',
     {'draft_start': date(2003, 5, 1), 'draft_end': date(2003, 6, 1),
      'focus': 'Time Series'},
     ('ts_apply',), _range_moved),
]


def main() -> int:
    wanted = sys.argv[1:] or PANELS
    ok = True
    print('\nPanels')
    for panel in wanted:
        ok &= run(panel, {'focus': panel})

    if not sys.argv[1:]:
        print('\nVariants')
        for label, overrides in EXTRA_CASES:
            ok &= run(label, overrides)

        print('\nInteractions')
        for label, overrides, clicks, check in INTERACTIONS:
            ok &= run(label, overrides, clicks, check)

    print('\nOK' if ok else '\nFAILURES')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
