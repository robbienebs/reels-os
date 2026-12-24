#!/usr/bin/env python3
"""The demo creator's two scripts pass the script checker, broken ones fail for the right reasons, and nothing reaches
the teleprompter before the check, the hook audit and the creator's OK on the current words.

  python3 tests/test_scripts.py      (from the repo root; works on copies in a temp folder)
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
DEMO = KIT / 'examples' / 'demo'
FAILS = []


def check(ok, what):
    print('%s %s' % ('PASS' if ok else 'FAIL', what))
    if not ok:
        FAILS.append(what)


def main():
    tmp = Path(tempfile.mkdtemp(prefix='reels-os-scripts-'))
    try:
        shutil.copytree(str(DEMO), str(tmp / 'demo'))
        env = dict(os.environ, REELS_PROJECT=str(tmp / 'demo'), REELS_OS_ROOT=str(tmp / 'demo'))
        day = tmp / 'demo' / 'posts' / '2027-01-03'

        def run(*folders):
            return subprocess.run([sys.executable, str(KIT / 'reels' / 'tools' / 'reels.py'), 'check'] + [str(f) for f in folders],
                                  env=env, capture_output=True, text=True)

        def tool(*args):
            return subprocess.run([sys.executable, str(KIT / 'reels' / 'tools' / 'reels.py')] + [str(a) for a in args],
                                  env=env, capture_output=True, text=True)

        def verdict(name, fails=()):
            v = {'by': 'test reviewer', 'summary': 'test', 'hooks': [
                {'n': n, 'verdict': 'fail' if n in fails else 'pass', 'problems': ['gives the payoff away'] if n in fails else []}
                for n in range(1, 5)]}
            f = tmp / name
            f.write_text(json.dumps(v))
            return f

        def restore(reel):
            shutil.copy(str(DEMO / 'posts' / '2027-01-03' / reel / 'post.json'), str(day / reel / 'post.json'))

        r = run(day / 'reel-1', day / 'reel-2')
        check(r.returncode == 0, 'the demo scripts pass\n' + r.stdout.strip())
        bad = json.loads((day / 'reel-1' / 'post.json').read_text())
        bad['hooks'][1]['text_box'] = 'Why I have a big problem with the weekly meal plan'
        bad['hooks'][2]['lever'] = bad['hooks'][0]['lever']
        bad['hooks'][3]['say'] = 'Watch this before you cook again.'
        bad['hooks'][0]['say'] = ('I used to think busy parents needed a meal plan for every single night of the week, '
                                  'and it turns out I was wrong.')
        bad['body'].append('And honestly \u2014 that is the whole trick.')
        bad['sources'] = []
        (day / 'reel-1' / 'post.json').write_text(json.dumps(bad))
        r = run(day / 'reel-1')
        out = r.stdout
        check(r.returncode == 1, 'a broken script fails')
        for what, needle in (('text line too long', 'text line is'), ('levers repeat', 'different levers'),
                             ('no audience in the spoken line', 'spoken line does not name'), ('empty call-out', 'empty call-out'),
                             ('dash', 'dash'), ('no sources', 'no sources'), ('spoken hook over 20 words', 'less is more')):
            check(needle in out, 'caught: ' + what)
        good = json.loads((DEMO / 'posts' / '2027-01-03' / 'reel-1' / 'post.json').read_text())
        good['hooks'][3]['text_box'] = 'One parent, one Sunday'
        good['body'][4] = 'Three. One sauce you actually like. Not clean eating, just a sauce.'
        (day / 'reel-1' / 'post.json').write_text(json.dumps(good))
        r = run(day / 'reel-1')
        check('never-say' in r.stdout and 'hook 4: the text line does not name' not in r.stdout,
              'a never-say phrase in the body fails; a singular audience word counts')
        orig = json.loads((DEMO / 'posts' / '2027-01-03' / 'reel-1' / 'post.json').read_text())
        orig['hooks'][0]['say'] = bad['hooks'][0]['say']
        orig['hooks'][0]['original'] = True
        (day / 'reel-1' / 'post.json').write_text(json.dumps(orig))
        r = run(day / 'reel-1')
        check('less is more' not in r.stdout, 'their original hook from a past winner is exempt from the spoken length cap')

        restore('reel-1')
        restore('reel-2')
        cfg = json.loads((tmp / 'demo' / 'config.json').read_text())
        cfg['scripts']['teleprompter_order'] = 'filming'
        (tmp / 'demo' / 'config.json').write_text(json.dumps(cfg))
        r = tool('render', day / 'reel-1')
        tp1 = (day / 'reel-1' / 'teleprompter.txt').read_text() if (day / 'reel-1' / 'teleprompter.txt').exists() else ''
        check(r.returncode == 0 and tp1.index('BODY (version 1') < tp1.index('HOOK 2') and tp1.count('CTA (version') == 4,
              'checked, audited and OK\'d: filming order, each hook, its body, its CTA')
        cfg['scripts']['teleprompter_order'] = 'compact'
        (tmp / 'demo' / 'config.json').write_text(json.dumps(cfg))

        r = tool('render', day / 'reel-2')
        check(r.returncode == 1 and not (day / 'reel-2' / 'teleprompter.txt').exists() and 'no OK from the creator' in r.stdout,
              'audited but not OK\'d: render writes no teleprompter text')
        r = tool('uploaded', day / 'reel-2', '--url', 'x')
        tp0 = json.loads((day / 'reel-2' / 'post.json').read_text()).get('teleprompter') or {}
        check(r.returncode != 0 and tp0.get('url') != 'x', 'uploaded refuses before their OK')
        r = tool('approve', day / 'reel-2', '--words', 'Yes, load it')
        r2 = tool('render', day / 'reel-2')
        tp = (day / 'reel-2' / 'teleprompter.txt').read_text() if (day / 'reel-2' / 'teleprompter.txt').exists() else ''
        check(r.returncode == 0 and r2.returncode == 0 and tp.startswith('HOOK 1') and 'BODY' in tp, 'their OK, then render writes the compact teleprompter text')
        r = tool('uploaded', day / 'reel-2', '--url', 'https://example.com/script')
        st = json.loads((day / 'reel-2' / 'post.json').read_text())
        check(r.returncode == 0 and st['status'] == 'in teleprompter', 'uploaded records it once every gate is met')

        st['hooks'][1]['text_box'] = 'Parents, the sad dinner trick'
        (day / 'reel-2' / 'post.json').write_text(json.dumps(st))
        r = tool('render', day / 'reel-2')
        check(r.returncode == 1 and not (day / 'reel-2' / 'teleprompter.txt').exists(), 'an edit after their OK pulls the teleprompter text')
        s = tool('status', '--date', '2027-01-03')
        check('before the teleprompter' in s.stdout and 'teleprompter no' in s.stdout.split('reel-2:')[1].split('\n')[0],
              'status shows what an edited script still needs')
        run(day / 'reel-2')
        r = tool('approve', day / 'reel-2', '--words', 'ok')
        check(r.returncode != 0 and 'no hook audit' in (r.stdout + r.stderr), 'their OK needs a hook audit on the new words first')
        short = json.loads(verdict('short.json').read_text())
        short['hooks'] = short['hooks'][:3]
        (tmp / 'short.json').write_text(json.dumps(short))
        r = tool('audit', day / 'reel-2', '--file', tmp / 'short.json')
        check(r.returncode != 0 and 'grades 3 hooks' in (r.stdout + r.stderr), 'an audit that skips a hook is refused')
        r = tool('audit', day / 'reel-2', '--file', verdict('fail.json', fails=(2,)))
        shown = tool('show', day / 'reel-2').stdout
        blind = tool('show', day / 'reel-2', '--for-audit').stdout
        check(r.returncode == 1 and 'Hook audit: flagged' in shown and 'Hook 2: gives the payoff away' in shown,
              'a failed audit is shown to the creator with its flags')
        check('Hook audit' not in blind and 'Why' not in blind and 'Say: ' in blind and 'Body' in blind,
              'the reviewer gets only the words')

        restore('reel-1')
        cfg['scripts']['need_ok'] = 'new'
        (tmp / 'demo' / 'config.json').write_text(json.dumps(cfg))
        d1 = json.loads((day / 'reel-1' / 'post.json').read_text())
        d1.pop('creator_ok', None)
        (day / 'reel-1' / 'post.json').write_text(json.dumps(d1))
        r = tool('render', day / 'reel-1')
        check(r.returncode == 0, 'need_ok new: a proven re-script the reviewer passed loads without their OK')
        tool('audit', day / 'reel-1', '--file', verdict('fail1.json', fails=(3,)))
        r = tool('render', day / 'reel-1')
        check(r.returncode == 1 and 'no OK from the creator' in r.stdout, 'need_ok new: a flagged re-script still waits for their OK')
        restore('reel-2')
        r = tool('render', day / 'reel-2')
        check(r.returncode == 1, 'need_ok new: a new script still waits for their OK')
    finally:
        shutil.rmtree(str(tmp), ignore_errors=True)
    if FAILS:
        print('%d FAILED' % len(FAILS))
        sys.exit(1)
    print('ALL PASS')


if __name__ == '__main__':
    main()
