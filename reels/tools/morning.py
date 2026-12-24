#!/usr/bin/env python3
"""The morning message: what posts today, the ramp, winners to share, anything that failed, and what to film today.

  python3 tools/morning.py [--date D] [--send]    writes posts/<D>/morning.md and prints it; --send also notifies its first line

Your morning task (workflows/daily.md) runs this and brings the message to you in chat.
"""
import argparse
import datetime
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit_config as kc  # noqa: E402
import notify  # noqa: E402
import ramp  # noqa: E402
import reels  # noqa: E402
import reels_winners  # noqa: E402


def hhmm(iso):
    return iso[11:16]


def build(day):
    d0 = datetime.date.fromisoformat(day)
    yday, tomorrow = (d0 - datetime.timedelta(days=1)).isoformat(), (d0 + datetime.timedelta(days=1)).isoformat()
    out = ['# Reels, %s %s' % (d0.strftime('%A'), day), '']
    sched = kc.read_json(kc.day_dir(day) / 'schedule.json')
    if sched and sched.get('slots'):
        s = sched['slots']
        kinds = {}
        for x in s:
            kinds[x['kind']] = kinds.get(x['kind'], 0) + 1
        out.append('Today: %d reels post on Instagram, first %s, last %s (%s).' % (
            len(s), hhmm(s[0]['at']), hhmm(s[-1]['at']), ', '.join('%d %s' % (v, k) for k, v in sorted(kinds.items()))))
    else:
        try:
            plan = ramp.plan(day, freeze=False)
        except SystemExit:
            plan = {'step': 0}
        if plan.get('step'):
            out.append('Nothing is scheduled for today yet: yesterday\'s clips were not cut or planned. Tell me if you filmed.')
        else:
            out.append('No posting today.')
    out += ramp.status_lines()
    if kc.account().get('trials') is False:
        out.append('No Trial reel option on this account yet: reels post as regular reels, Reels tab only, until a trial is accepted.')
    yd = kc.read_json(kc.day_dir(yday) / 'schedule.json')
    if yd and yd.get('slots'):
        bad = [x for x in yd['slots'] if x['status'] in ('failed', 'missed')]
        ok = sum(1 for x in yd['slots'] if x['status'] == 'published')
        out.append('Yesterday: %d of %d posted.%s' % (ok, len(yd['slots']), (' Not posted: ' + '; '.join(
            'slot %d at %s (%s)' % (x['slot'], hhmm(x['at']), (x.get('error') or x['status'])[:80]) for x in bad[:5])) if bad else ''))
    since = (kc.now() - datetime.timedelta(hours=24)).isoformat(timespec='seconds')
    wins = reels_winners.text(reels_winners.since(since))
    if wins:
        out += ['', wins]
    out += ['', '## Film today (posts %s)' % tomorrow]
    scripts = sorted(kc.day_dir(day).glob('reel-*/post.json'))
    try:
        rec, items = ramp.film(tomorrow)
    except SystemExit:
        rec, items = {'step': 0}, []
    if not items:
        out.append('Nothing to film for tomorrow.')
    by_script = {}
    for i in items:
        by_script.setdefault(i['script'], []).append(i['spot'])
    for script, spots in by_script.items():
        post = None
        for f in scripts:
            d = json.loads(f.read_text())
            if (script == 'experiment' and d.get('experiment')) or (script != 'experiment' and str(d.get('script')) == script):
                post = d
        if post is None:
            out.append('Script %s: not written yet.' % script)
            continue
        left = [k for k, _ in reels.gates(post)]
        if reels.in_teleprompter(post):
            ready = 'in your teleprompter'
        elif not left:
            ready = 'not in your teleprompter yet'
        elif left == ['ok']:
            ready = 'waiting for your OK'
        elif 'check' in left:
            ready = 'not passing the check yet'
        else:
            ready = 'its hooks not audited yet'
        out.append('%s "%s" at %s, %d hooks each, %s.' % ('Experiment' if script == 'experiment' else 'Script %s' % script,
                                                        post.get('title') or 'untitled', ' and '.join(spots),
                                                        len(post.get('hooks') or []), ready))
    notes = [n for n in notify.since(since) if 'winners from' not in n.get('text', '')]
    if notes:
        out += ['', '## Notes since yesterday']
        out += ['- %s %s' % (n['at'][11:16], n['text']) for n in notes[-6:]]
    return '\n'.join(out) + '\n'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--date')
    ap.add_argument('--send', action='store_true')
    ap.add_argument('--now')
    a = ap.parse_args()
    if a.now:
        import os
        os.environ['REELS_NOW'] = a.now
    day = a.date or kc.today()
    text = build(day)
    p = kc.day_dir(day) / 'morning.md'
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    print(text)
    if a.send:
        first = next((l for l in text.splitlines()[1:] if l.strip()), 'Morning reels message ready')
        notify.send(first + ' (full message: posts/%s/morning.md)' % day)


if __name__ == '__main__':
    main()
