#!/usr/bin/env python3
"""Fake posting days through the publisher, with no Instagram calls and no real video (REELS_PUBLISH_FAKE=1).

  python3 tests/test_publish.py      (from the repo root; works in a temp folder)

Checks: only the ramp's blocks get planned; every slot publishes once at its time; a second tick posts nothing twice;
a refused trial falls back to a regular reel and the next Monday tries a trial again; 48 h winners and the morning
message.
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
FAILS = []


def check(ok, what):
    print('%s %s' % ('PASS' if ok else 'FAIL', what))
    if not ok:
        FAILS.append(what)


def main():
    tmp = Path(tempfile.mkdtemp(prefix='reels-os-pub-'))
    try:
        cfg = json.loads((KIT / 'reels' / 'templates' / 'config.example.json').read_text())
        cfg['ramp']['start_date'] = '2027-01-04'
        cfg['ramp']['ask_status'] = False
        cfg['notify']['method'] = 'none'
        (tmp / 'config.json').write_text(json.dumps(cfg))
        posts = tmp / 'posts'
        env = dict(os.environ, REELS_PROJECT=str(tmp), REELS_OS_ROOT=str(tmp), REELS_POSTS_DIR=str(posts), REELS_PUBLISH_FAKE='1')

        def run(tool, *args, extra=None):
            e = dict(env, **(extra or {}))
            r = subprocess.run([sys.executable, str(TOOLS / tool)] + list(args), env=e, capture_output=True, text=True)
            if r.returncode:
                raise SystemExit('%s %s failed:\n%s%s' % (tool, args, r.stdout, r.stderr))
            return r.stdout

        def film(day):
            groups = []
            for n, exp, spots in ((1, False, ('facetime', 'camera')), (2, True, ('experiment',))):
                folder = posts / day / ('reel-%d' % n)
                (folder / 'burned').mkdir(parents=True, exist_ok=True)
                hooks = [{'say': 'Spoken hook %d' % k, 'text_box': 'Text line %d for reel %d' % (k, n), 'lever': 'story'} for k in range(1, 5)]
                (folder / 'post.json').write_text(json.dumps({'reel': n, 'script': 'experiment' if exp else '1', 'experiment': exp,
                                                             'title': 'Test script %d' % n, 'hooks': hooks}))
                for spot in spots:
                    files = []
                    for k in range(1, 5):
                        f = folder / 'burned' / ('%s-hook-%d.mp4' % (spot, k))
                        f.write_bytes(b'fake video')
                        files.append(str(f.relative_to(tmp)))
                    block = 3 if exp else (1 if spot == 'facetime' else 4)
                    groups.append({'block': block, 'script': 'experiment' if exp else '1', 'spot': spot,
                                   'group': 'script-%d-%s' % (n, spot), 'files': files, 'cover_ms': 1500})
            g = posts / day / 'groups.json'
            g.write_text(json.dumps(groups))
            return g

        def day_of_ticks(day, extra=None):
            t = datetime.datetime.fromisoformat(day + 'T03:45:00')
            while t.hour < 22:
                run('reels_publish.py', 'tick', '--now', t.isoformat(), extra=extra)
                t += datetime.timedelta(minutes=15)

        g = film('2027-01-03')
        out = run('reels_publish.py', 'plan', '--date', '2027-01-04', '--groups', str(g))
        sched = json.loads((posts / '2027-01-04' / 'schedule.json').read_text())
        check(len(sched['slots']) == 4 and sched['ramp']['blocks'] == [1], 'step 1 plans 4 slots in block 1 only (%s)' % out.strip())
        check(len(sched.get('unused', [])) == 2, 'the other groups are kept as unused, not posted')
        day_of_ticks('2027-01-04')
        sched = json.loads((posts / '2027-01-04' / 'schedule.json').read_text())
        st = [s['status'] for s in sched['slots']]
        check(st == ['published'] * 4, 'all 4 published (%s)' % st)
        check(all(s['kind'] == 'trial' for s in sched['slots']), 'posted as trial reels')
        times = [s['published_at'][11:16] for s in sched['slots']]
        check(times == ['06:00', '07:00', '08:00', '09:00'], 'published at the slot times %s' % times)
        before = json.dumps(sched['slots'])
        run('reels_publish.py', 'tick', '--now', '2027-01-04T09:05:00')
        check(json.dumps(json.loads((posts / '2027-01-04' / 'schedule.json').read_text())['slots']) == before, 'a later tick posts nothing twice')

        g = film('2027-01-04')
        run('reels_publish.py', 'plan', '--date', '2027-01-05', '--groups', str(g))
        day_of_ticks('2027-01-05', extra={'REELS_FAKE_NO_TRIALS': '1'})
        sched = json.loads((posts / '2027-01-05' / 'schedule.json').read_text())
        kinds = [s['kind'] for s in sched['slots']]
        acct = json.loads((posts / 'account.json').read_text())
        check(kinds == ['regular'] * 4 and acct['trials'] is False, 'no trial option: posted as regular reels, account marked (%s)' % kinds)
        check(all(s['status'] == 'published' for s in sched['slots']), 'regular reels still all published')
        for d in ('2027-01-06', '2027-01-07', '2027-01-08', '2027-01-09', '2027-01-10'):
            prev = (datetime.date.fromisoformat(d) - datetime.timedelta(days=1)).isoformat()
            g = film(prev)
            run('reels_publish.py', 'plan', '--date', d, '--groups', str(g))
        day_of_ticks('2027-01-06')
        s6 = json.loads((posts / '2027-01-06' / 'schedule.json').read_text())
        check([s['kind'] for s in s6['slots']] == ['regular'] * 4, 'the next day stays on regular reels (not a retry day)')
        g = film('2027-01-10')
        run('reels_publish.py', 'plan', '--date', '2027-01-11', '--groups', str(g))
        day_of_ticks('2027-01-11')
        s11 = json.loads((posts / '2027-01-11' / 'schedule.json').read_text())
        acct = json.loads((posts / 'account.json').read_text())
        check(s11['ramp']['step'] == 2 and len(s11['slots']) == 8, 'week 2: 8 slots (blocks 1 and 4)')
        check(s11['slots'][0]['kind'] == 'trial' and acct['trials'] is True, 'Monday retry: a trial was accepted, trials back on')

        g = film('2027-01-11')
        run('reels_publish.py', 'plan', '--date', '2027-01-12', '--groups', str(g))
        run('reels_publish.py', 'tick', '--now', '2027-01-12T03:45:00')
        run('reels_publish.py', 'tick', '--now', '2027-01-12T09:30:00')
        s12 = json.loads((posts / '2027-01-12' / 'schedule.json').read_text())
        check(all(s['status'] == 'missed' for s in s12['slots'][:4]), 'slots with no tick at their time are marked missed, not posted late')

        fake = {}
        for s in json.loads((posts / '2027-01-04' / 'schedule.json').read_text())['slots']:
            fake[s['media_id']] = {'views': 100 * s['slot'], 'reach': 90, 'ig_reels_avg_watch_time': 4000, 'shares': 1}
        fpath = tmp / 'fake-insights.json'
        fpath.write_text(json.dumps(fake))
        out = run('reels_winners.py', 'due', '--now', '2027-01-06T10:00:00', extra={'REELS_FAKE_INSIGHTS': str(fpath)})
        w = json.loads((posts / '2027-01-04' / 'winners.json').read_text())
        check(w.get('complete') and w['winners']['script-1']['hook'] == 4, '48 h winners: hook 4 had the most views (%s)' % out.strip().splitlines()[:1])
        out = run('morning.py', '--date', '2027-01-06', '--now', '2027-01-06T07:00:00')
        check('Share to followers' in out and 'Ramp:' in out, 'morning message lists winners and the ramp')
        check('Film today' in out, 'morning message says what to film')
        print(out)
    finally:
        shutil.rmtree(str(tmp), ignore_errors=True)
    if FAILS:
        print('%d FAILED' % len(FAILS))
        sys.exit(1)
    print('ALL PASS')


if __name__ == '__main__':
    main()
