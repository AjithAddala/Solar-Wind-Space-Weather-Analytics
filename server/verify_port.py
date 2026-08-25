"""Diff the FastAPI port (api.py) against the original Flask API (app.py).

Start both first, in two terminals:
    python server\\app.py                                   :5000  (Flask)
    python -m uvicorn api:app --port 5001 --app-dir server  :5001  (FastAPI)

Then:
    python server\\verify_port.py

Two differences are expected and asserted rather than flagged:

  * The storm catalog's `Z` suffix is gone (fixed on purpose; every endpoint
    now emits the same ISO format). The comparison strips it from the Flask
    side before diffing.
  * `end` is now inclusive of the whole end day. For /api/data the Flask side
    is queried the way fetchWindow.js did it (end + 1 day, then trimmed), so
    the two should match exactly. For the aggregate endpoints there is no way
    to ask Flask for the same window, so those are reported as a bounded
    difference instead of an equality check.
"""
import sys

import requests

OLD = 'http://127.0.0.1:5000'
NEW = 'http://127.0.0.1:5001'

PASS, FAIL = 0, 0


def get(base, path, **params):
    r = requests.get(base + path, params=params, timeout=300)
    r.raise_for_status()
    return r.json()


def check(name, ok, detail=''):
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f'  PASS  {name}')
    else:
        FAIL += 1
        print(f'  FAIL  {name}')
        if detail:
            print(f'        {detail}')


def first_diff(a, b, path='$'):
    """Human-readable location of the first structural difference."""
    if type(a) is not type(b) and not (isinstance(a, (int, float)) and isinstance(b, (int, float))):
        return f'{path}: type {type(a).__name__} vs {type(b).__name__}'
    if isinstance(a, list):
        if len(a) != len(b):
            return f'{path}: length {len(a)} vs {len(b)}'
        for i, (x, y) in enumerate(zip(a, b)):
            d = first_diff(x, y, f'{path}[{i}]')
            if d:
                return d
        return None
    if isinstance(a, dict):
        if a.keys() != b.keys():
            return (f'{path}: keys differ — only-old {sorted(set(a) - set(b))}, '
                    f'only-new {sorted(set(b) - set(a))}')
        for k in a:
            d = first_diff(a[k], b[k], f'{path}.{k}')
            if d:
                return d
        return None
    if a != b:
        return f'{path}: {a!r} vs {b!r}'
    return None


def next_day(d):
    from datetime import date, timedelta
    y, m, dd = map(int, d.split('-'))
    return (date(y, m, dd) + timedelta(days=1)).isoformat()


def strip_z(s):
    return s[:-1] if isinstance(s, str) and s.endswith('Z') else s


def main():
    try:
        requests.get(OLD + '/api/range', timeout=10)
    except Exception as e:
        sys.exit(f'Flask (old) not reachable on {OLD}: {e}')
    try:
        requests.get(NEW + '/api/range', timeout=10)
    except Exception as e:
        sys.exit(f'FastAPI (new) not reachable on {NEW}: {e}')

    print('\n/api/range')
    check('identical', first_diff(get(OLD, '/api/range'), get(NEW, '/api/range')) is None,
          first_diff(get(OLD, '/api/range'), get(NEW, '/api/range')) or '')

    print('\n/api/storms (legacy)')
    o, n = get(OLD, '/api/storms'), get(NEW, '/api/storms')
    check(f'identical ({len(n)} runs)', first_diff(o, n) is None, first_diff(o, n) or '')

    print('\n/api/orbital/storms (Z suffix stripped from the old side)')
    o, n = get(OLD, '/api/orbital/storms'), get(NEW, '/api/orbital/storms')
    o_norm = [{k: strip_z(v) for k, v in s.items()} for s in o]
    check(f'identical ({len(n)} storms)', first_diff(o_norm, n) is None, first_diff(o_norm, n) or '')
    check('new side has no Z suffixes',
          not any(str(v).endswith('Z') for s in n for v in s.values()))
    check('old side did have Z suffixes (so the fix is real)',
          any(str(v).endswith('Z') for s in o for v in s.values()))

    print('\n/api/seasonal (no params — precomputed)')
    o, n = get(OLD, '/api/seasonal'), get(NEW, '/api/seasonal')
    check('identical', first_diff(o, n) is None, first_diff(o, n) or '')

    print('\n/api/escalation_flow (no params — precomputed)')
    o, n = get(OLD, '/api/escalation_flow'), get(NEW, '/api/escalation_flow')
    check(f'identical ({len(n)} rows)', first_diff(o, n) is None, first_diff(o, n) or '')

    print('\n/api/data (old queried via the fetchWindow.js workaround)')
    for start, end in [('2003-10-25', '2003-11-10'),
                       ('2003-01-01', '2003-12-31'),
                       ('2015-03-14', '2015-03-22'),
                       ('1995-01-01', '1995-01-02')]:
        o = get(OLD, '/api/data', start=start, end=next_day(end))
        cutoff = end + 'T23:59:59'
        o = [r for r in o if r['datetime'] <= cutoff]
        n = get(NEW, '/api/data', start=start, end=end)
        d = first_diff(o, n)
        check(f'{start} -> {end} ({len(n):,} rows)', d is None, d or '')

    print('\n/api/data default params')
    o = get(OLD, '/api/data')
    n = get(NEW, '/api/data')
    # Defaults are 2003-10-25 -> 2003-11-10; new includes the whole of Nov 10.
    check('new is a superset of old, extra rows are all on the end day',
          n[:len(o)] == o and all(r['datetime'].startswith('2003-11-10') for r in n[len(o):]),
          f'old {len(o)} rows, new {len(n)} rows (+{len(n) - len(o)})')

    print('\nEnd-day inclusivity (the fix)')
    n = get(NEW, '/api/data', start='2003-11-10', end='2003-11-10')
    check('single-day query returns 24 hourly rows', len(n) == 24, f'got {len(n)}')
    check('last row is 23:00', n and n[-1]['datetime'] == '2003-11-10T23:00:00',
          n[-1]['datetime'] if n else 'empty')
    o = get(OLD, '/api/data', start='2003-11-10', end='2003-11-10')
    check('old returned only 1 row for the same query (the bug)', len(o) == 1, f'got {len(o)}')
    n_hour = get(NEW, '/api/data', start='2003-11-10', end='2003-11-10T06:00:00')
    check('explicit end time still honoured exactly (7 rows, 00:00-06:00)',
          len(n_hour) == 7 and n_hour[-1]['datetime'] == '2003-11-10T06:00:00',
          f'{len(n_hour)} rows, last {n_hour[-1]["datetime"] if n_hour else "-"}')

    print('\nParameterized aggregates (bounded difference, not equality)')
    for path, key in [('/api/seasonal', 'n'), ('/api/escalation_flow', 'count')]:
        start, end = '2003-01-01', '2003-12-31'
        o_tight = get(OLD, path, start=start, end=end)
        o_wide = get(OLD, path, start=start, end=next_day(end))
        n = get(NEW, path, start=start, end=end)
        tot = lambda rows: sum(r[key] for r in rows)
        ok = tot(o_tight) <= tot(n) <= tot(o_wide)
        check(f'{path} total {key} sits between old(end) and old(end+1d)', ok,
              f'old(end)={tot(o_tight):,}  new={tot(n):,}  old(end+1d)={tot(o_wide):,}')
        # The new window should be exactly old(end+1d) minus the midnight hour
        # of the following day.
        extra = get(NEW, '/api/data', start=next_day(end), end=next_day(end))
        boundary = 1 if extra else 0
        check(f'{path} total {key} == old(end+1d) - {boundary} boundary hour',
              tot(n) == tot(o_wide) - boundary,
              f'new={tot(n):,}  old(end+1d)={tot(o_wide):,}')

    print(f'\n{PASS} passed, {FAIL} failed')
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
