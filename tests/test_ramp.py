#!/usr/bin/env python3
"""Six simulated weeks of the ramp in a throwaway project: 4, 8, 12, then a restriction hold, then 16 and 20.

  python3 tests/test_ramp.py      (from the repo root; changes nothing outside a temp folder)

Each evening fixes the posting day two days out (when its scripts get written). Each morning answers "clear" when the
morning message asks for Account Status, except during the simulated restriction.
"""
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
TOOLS = KIT / 'reels' / 'tools'


def main():
    tmp = Path(tempfile.mkdtemp(prefix='reels-os-ramp-'))
    try:
        cfg = json.loads((KIT / 'reels' / 'templates' / 'config.example.json').read_text())
        cfg['ramp']['start_date'] = '2027-01-04'
        (tmp / 'config.json').write_text(json.dumps(cfg))
        env = dict(os.environ, REELS_PROJECT=str(tmp), REELS_OS_ROOT=str(tmp), REELS_POSTS_DIR=str(tmp / 'posts'))

        def ramp(*args, now):
            r = subprocess.run([sys.executable, str(TOOLS / 'ramp.py'), '--now', now] + list(args), env=env,
                               capture_output=True, text=True)
            if r.returncode:
                raise SystemExit(r.stderr)
            return r.stdout

        day = datetime.date(2027, 1, 2)
        restricted = (datetime.date(2027, 1, 20), datetime.date(2027, 1, 27))
        asked = 0
        while day <= datetime.date(2027, 2, 10):
            morning = '%sT07:00:00' % day
            if day == restricted[0]:
                ramp('hold', '--reason', 'test restriction', now=morning)
            elif day == restricted[1]:
                ramp('clear', now=morning)
            elif 'Step up is due' in ramp('status', '--text', now=morning):
                asked += 1
                ramp('clear', now=morning)
            ramp('plan', '--date', (day + datetime.timedelta(days=2)).isoformat(), now='%sT19:00:00' % day)
            day += datetime.timedelta(days=1)
        st = json.loads((tmp / 'posts' / 'ramp.json').read_text())
        got = {d: r['reels'] for d, r in st['days'].items()}
        want = {}
        d = datetime.date(2027, 1, 4)
        while d <= datetime.date(2027, 2, 12):
            iso = d.isoformat()
            want[iso] = 4 if iso < '2027-01-11' else 8 if iso < '2027-01-18' else 12 if iso < '2027-01-29' else 16 if iso < '2027-02-05' else 20
            d += datetime.timedelta(days=1)
        bad = [(k, got.get(k), v) for k, v in sorted(want.items()) if got.get(k) != v]
        blocks = {r['reels']: r['blocks'] for r in st['days'].values()}
        print('steps:', [(h['step'], h['from']) for h in st['history']])
        print('blocks per volume:', json.dumps(blocks, sort_keys=True))
        print('Account Status asked %d times' % asked)
        if bad:
            print('FAIL', bad[:10])
            sys.exit(1)
        assert blocks == {4: [1], 8: [1, 4], 12: [1, 3, 4], 16: [1, 2, 3, 4], 20: [1, 2, 3, 4, 5]}, blocks
        print('PASS: 4, 8, 12, held a week while restricted, then 16 and 20')

        (tmp / 'posts' / 'ramp.json').unlink()
        cfg['ramp']['start_date'] = '2027-03-01'
        (tmp / 'config.json').write_text(json.dumps(cfg))
        day = datetime.date(2027, 2, 27)
        while day <= datetime.date(2027, 3, 14):
            morning = '%sT07:00:00' % day
            if day == datetime.date(2027, 3, 7):
                ramp('hold', '--reason', 'restricted the day before a step up', now=morning)
            elif day == datetime.date(2027, 3, 10):
                ramp('clear', now=morning)
            elif 'Step up is due' in ramp('status', '--text', now=morning):
                ramp('clear', now=morning)
            if day == datetime.date(2027, 3, 6):
                before = json.loads((tmp / 'posts' / 'ramp.json').read_text())['days']
            ramp('plan', '--date', (day + datetime.timedelta(days=2)).isoformat(), now='%sT19:00:00' % day)
            if day == datetime.date(2027, 3, 6):
                fixed = json.loads((tmp / 'posts' / 'ramp.json').read_text())['days']['2027-03-08']
                assert fixed['reels'] == 8, fixed
            day += datetime.timedelta(days=1)
        st = json.loads((tmp / 'posts' / 'ramp.json').read_text())
        got = [(d, r['reels']) for d, r in sorted(st['days'].items())]
        want = [(d, 4 if d < '2027-03-12' else 8) for d, r in sorted(st['days'].items())]
        if got != want:
            print('FAIL hold rollback', got)
            sys.exit(1)
        line = ramp('status', '--text', now='2027-03-10T20:00:00')
        assert 'already set' in line, line
        print('PASS: a restriction the day before a step up rolls the fixed day back to 4; 8 a day starts after the clear')
    finally:
        shutil.rmtree(str(tmp), ignore_errors=True)


if __name__ == '__main__':
    main()
