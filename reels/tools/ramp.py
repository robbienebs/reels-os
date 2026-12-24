#!/usr/bin/env python3
"""The ramp: 4, then 8, 12, 16 and 20 reels a day, one step every 7 posting days (workflows/ramp.md).

  python3 tools/ramp.py status [--text]             the step, today's blocks, the next step, any hold (--text: morning lines)
  python3 tools/ramp.py plan --date D [--peek]      the step and blocks for posting day D; fixes D the first time (--peek: don't)
  python3 tools/ramp.py film --date D               what to film the day before posting day D
  python3 tools/ramp.py hold --reason "..."         Account Status shows a restriction: no step up until it is clear
  python3 tools/ramp.py clear                       Account Status is clear (also the answer asked for on step-up days)

Every block is one script read in one spot with 4 hooks, so each step adds one block: steps[] in config.json.
A posting day's step is fixed when its scripts are written (the evening two days before), because filming is the day before.
A step up needs 7 posting days at the current step, no hold, and a "clear" Account Status answer from the last 3 days.
posts/ramp.json is yours (start date, steps, fixed days, holds, answers); updates never touch it.
"""
import argparse
from datetime import date, timedelta

import kit_config as kc

NOW = None
DAY_NAMES = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']
DEFAULT_STEPS = [[1], [1, 4], [1, 3, 4], [1, 2, 3, 4], [1, 2, 3, 4, 5]]


def _today():
    return kc.now(NOW).date()


def _d(s):
    return date.fromisoformat(s) if isinstance(s, str) else s


def state_path():
    return kc.posts_dir() / 'ramp.json'


def blocks():
    out = {}
    for b in kc.get('blocks', []):
        out[int(b['n'])] = {'n': int(b['n']), 'times': list(b['times']), 'script': str(b['script']), 'spot': b['spot']}
    return out


def steps():
    return kc.get('ramp.steps', DEFAULT_STEPS)


def max_step():
    return min(int(kc.get('ramp.max_step', 5)), len(steps()))


def post_days():
    return [d.lower()[:3] for d in kc.get('post_days', DAY_NAMES)]


def is_post_day(d):
    return DAY_NAMES[_d(d).weekday()] in post_days()


def posting_days_between(a, b):
    a, b = _d(a), _d(b)
    n, d = 0, a
    while d < b:
        if is_post_day(d):
            n += 1
        d += timedelta(days=1)
    return n


def load():
    st = kc.read_json(state_path())
    want = kc.get('ramp.start_date') or ''
    if st and want and st.get('start_date') != want and not st.get('days'):
        st = None
    if st:
        return st
    start = want
    s0 = int(kc.get('ramp.start_step', 1))
    return {'start_date': start, 'step': s0, 'since': start, 'history': [{'step': s0, 'from': start}] if start else [],
            'days': {}, 'hold': None, 'checks': []}


def save(st):
    kc.write_json(state_path(), st)


def fresh_clear(st):
    keep = int(kc.get('ramp.status_fresh_days', 3))
    for c in reversed(st.get('checks', [])):
        when = _d(c['at'][:10])
        if (_today() - when).days > keep:
            return False
        return c['answer'] == 'clear'
    return False


def step_due(st, day):
    if not st.get('since') or st['step'] >= max_step():
        return False
    return posting_days_between(st['since'], day) >= int(kc.get('ramp.step_days', 7))


def reels_for(block_list):
    bm = blocks()
    return sum(len(bm[b]['times']) for b in block_list if b in bm)


def plan(day, freeze=True):
    st = load()
    if not st.get('start_date'):
        raise SystemExit('ramp.start_date is not set in config.json (setup 07)')
    if _d(day) < _d(st['start_date']) or not is_post_day(day):
        return {'date': day, 'step': 0, 'blocks': [], 'reels': 0}
    if day in st['days']:
        return st['days'][day]
    step = min(int(st['step']), max_step())
    stepped = False
    if step_due(st, day) and not st.get('hold') and (fresh_clear(st) or not kc.get('ramp.ask_status', True)):
        step += 1
        stepped = True
    bm = blocks()
    chosen = [b for b in steps()[step - 1] if b in bm]
    rec = {'date': day, 'step': step, 'blocks': chosen, 'reels': reels_for(chosen), 'fixed_at': kc.now(NOW).isoformat(timespec='seconds')}
    if stepped:
        rec['stepped_up'] = True
    if freeze:
        if stepped:
            st['step'], st['since'] = step, day
            st.setdefault('history', []).append({'step': step, 'from': day})
        st['days'][day] = rec
        save(st)
    return rec


def film(day):
    rec = plan(day, freeze=False)
    bm = blocks()
    out = []
    for b in rec['blocks']:
        out.append({'block': b, 'script': bm[b]['script'], 'spot': bm[b]['spot'], 'hooks': len(bm[b]['times'])})
    return rec, out


def scripts_needed(day):
    rec, items = film(day)
    mains = sorted({i['script'] for i in items if i['script'] != 'experiment'})
    return {'main': len(mains), 'experiment': any(i['script'] == 'experiment' for i in items), 'items': items, 'step': rec['step']}


def next_step_day(st):
    if st['step'] >= max_step() or not st.get('since'):
        return None
    need = int(kc.get('ramp.step_days', 7))
    d, n = _d(st['since']), 0
    for _ in range(400):
        if n >= need and is_post_day(d):
            return d
        if is_post_day(d):
            n += 1
        d += timedelta(days=1)
    return None


def hold(reason):
    st = load()
    today = _today().isoformat()
    past = [r for d, r in sorted(st['days'].items()) if d <= today]
    first = (st.get('history') or [{'step': int(kc.get('ramp.start_step', 1))}])[0]['step']
    keep = max(1, int(past[-1]['step'] if past else first))
    bm = blocks()
    for d in sorted(st['days']):
        r = st['days'][d]
        if d > today and r['step'] > keep:
            chosen = [b for b in steps()[keep - 1] if b in bm]
            st['days'][d] = {'date': d, 'step': keep, 'blocks': chosen, 'reels': reels_for(chosen),
                             'fixed_at': kc.now(NOW).isoformat(timespec='seconds'), 'held_back': True}
    if int(st['step']) > keep:
        st['history'] = [h for h in st.get('history', []) if h['from'] <= today]
        st['step'] = keep
        st['since'] = next((h['from'] for h in reversed(st['history']) if h['step'] == keep), st.get('since'))
    st['hold'] = {'since': today, 'reason': reason}
    st.setdefault('checks', []).append({'at': kc.now(NOW).isoformat(timespec='seconds'), 'answer': 'restricted', 'note': reason})
    save(st)
    return st


def clear():
    st = load()
    st['hold'] = None
    st.setdefault('checks', []).append({'at': kc.now(NOW).isoformat(timespec='seconds'), 'answer': 'clear'})
    save(st)
    return st


def restart(day):
    old = kc.read_json(state_path())
    if old:
        kc.write_json(kc.posts_dir() / ('ramp-before-%s.json' % kc.today()), old)
    s0 = int(kc.get('ramp.start_step', 1))
    st = {'start_date': day, 'step': s0, 'since': day, 'history': [{'step': s0, 'from': day}], 'days': {}, 'hold': None, 'checks': []}
    save(st)
    return st


def status_lines():
    st = load()
    if not st.get('start_date'):
        return ['Ramp not started: set ramp.start_date in config.json (setup 07).']
    want = kc.get('ramp.start_date')
    if want and want != st['start_date']:
        return ['config.json says the ramp starts %s, but it started %s. To start over from %s: python3 tools/ramp.py restart --date %s'
                % (want, st['start_date'], want, want)]
    today = _today()
    if today < _d(st['start_date']):
        first = st.get('history', [{}])[0].get('step') or int(kc.get('ramp.start_step', 1))
        return ['Ramp starts %s at %d a day.' % (st['start_date'], reels_for(steps()[int(first) - 1]))]
    cur = st['days'].get(today.isoformat()) or plan(today.isoformat(), freeze=False)
    lines = []
    if cur['step']:
        lines.append('Ramp: %d a day today (step %d of %d, blocks %s).' % (cur['reels'], cur['step'], max_step(), ', '.join(str(b) for b in cur['blocks'])))
    else:
        lines.append('No posting today.')
    if st.get('hold'):
        lines.append('On hold since %s (%s): staying at %d a day until Account Status is clear.' % (
            st['hold']['since'], st['hold']['reason'], reels_for(steps()[int(st['step']) - 1])))
        return lines
    ahead = sorted((d, r) for d, r in st['days'].items() if d > today.isoformat() and r['step'] > (cur.get('step') or 0))
    if ahead:
        lines.append('Next: %d a day from %s (already set).' % (ahead[0][1]['reels'], ahead[0][0]))
        return lines
    nxt = next_step_day(st)
    if nxt:
        lines.append('Next: %d a day from %s if Account Status is clear.' % (reels_for(steps()[min(int(st['step']), max_step() - 1)]), nxt.isoformat()))
        freeze_day = today + timedelta(days=2)
        if kc.get('ramp.ask_status', True) and step_due(st, freeze_day.isoformat()) and not fresh_clear(st):
            lines.append('Step up is due: open Instagram, Settings and activity, Account Status, and tell me "clear" or "restricted".')
    elif int(st['step']) >= max_step():
        lines.append('Full volume reached.')
    return lines


def main():
    global NOW
    ap = argparse.ArgumentParser()
    ap.add_argument('--now')
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('status')
    s.add_argument('--text', action='store_true')
    s = sub.add_parser('plan')
    s.add_argument('--date', required=True)
    s.add_argument('--peek', action='store_true')
    s = sub.add_parser('film')
    s.add_argument('--date', required=True)
    s = sub.add_parser('hold')
    s.add_argument('--reason', required=True)
    sub.add_parser('clear')
    s = sub.add_parser('restart')
    s.add_argument('--date', required=True)
    a = ap.parse_args()
    NOW = a.now
    if a.cmd == 'status':
        for line in status_lines():
            print(line)
        if not a.text:
            st = load()
            print('step %s since %s, hold %s, fixed days %d' % (st.get('step'), st.get('since'), st.get('hold'), len(st.get('days', {}))))
    elif a.cmd == 'plan':
        r = plan(a.date, freeze=not a.peek)
        print('%s: step %d, %d reels, blocks %s%s' % (a.date, r['step'], r['reels'], r['blocks'], ' (stepped up)' if r.get('stepped_up') else ''))
    elif a.cmd == 'film':
        rec, items = film(a.date)
        if not items:
            print('Nothing to film for %s.' % a.date)
        for i in items:
            print('block %d: script %s at %s, %d hooks' % (i['block'], i['script'], i['spot'], i['hooks']))
    elif a.cmd == 'hold':
        hold(a.reason)
        print('On hold: %s' % a.reason)
    elif a.cmd == 'restart':
        restart(a.date)
        print('Ramp starts over on %s (the old record is in posts/ramp-before-%s.json).' % (a.date, kc.today()))
    else:
        clear()
        print('Account Status clear.')


if __name__ == '__main__':
    main()
