#!/usr/bin/env python3
"""48-hour winners: each version is read once it is winners.at_age_h old, and when a posting day is fully read the best
version of each script (both spots) and of the experiment are written down for the morning message (workflows/winners.md).

  python3 tools/reels_winners.py due [--now ISO]          read what is due; write any day that is complete (launchd hourly)
  python3 tools/reels_winners.py day --date D [--read]    that day's winners from the reads so far (--read: read the rest now)
  python3 tools/reels_winners.py text [--since ISO]       the morning lines for winners written since then (default 24 h)

Reads posts/<D>/schedule.json (tools/reels_publish.py) and each version's post.json for its title and hook lever. Writes
the reads into the schedule, posts/<D>/winners.json, and one line per version to posts/hook-results.jsonl.
REELS_FAKE_INSIGHTS=<json file of {media_id: {views, ...}}> replaces the API for tests.
"""
import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit_config as kc  # noqa: E402
import notify  # noqa: E402

METRICS = 'views,reach,ig_reels_avg_watch_time,shares,saved,likes'
RANK_KEYS = {'views': 'views', 'avg_watch_time': 'ig_reels_avg_watch_time', 'shares': 'shares', 'saves': 'saved',
             'likes': 'likes', 'reach': 'reach'}
FILE_RX = re.compile(r'(\d{4}-\d{2}-\d{2})/reel-(\d+)/[^/]+/(?:([A-Za-z0-9_-]+?)-)?hook-(\d+)\.mp4$')
FAKE = None


def api(path):
    c = json.loads(kc.instagram_creds_path().read_text())
    req = urllib.request.Request('https://%s/%s/%s' % (c['host'], c['api_version'], path),
                                 headers={'Authorization': 'Bearer ' + c['access_token']})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            err = json.loads(e.read()).get('error', {})
        except ValueError:
            err = {}
        raise RuntimeError('Instagram API %s: %s' % (err.get('code', e.code), str(err.get('message', 'failed')).replace(c['access_token'], '[REDACTED]')[:200]))


def insights(media_id):
    if FAKE is not None:
        return FAKE.get(media_id, {})
    r = api('%s/insights?metric=%s' % (media_id, METRICS))
    out = {}
    for m in r.get('data', []):
        vals = m.get('values') or [{}]
        out[m['name']] = vals[0].get('value', (m.get('total_value') or {}).get('value'))
    return out


def describe(slot):
    m = FILE_RX.search(str(slot.get('file', '')).replace(os.sep, '/'))
    if not m:
        return {'filmed': None, 'reel': None, 'spot': None, 'hook': None}
    return {'filmed': m.group(1), 'reel': int(m.group(2)), 'spot': m.group(3), 'hook': int(m.group(4))}


def script_info(filmed, reel, hook):
    if not filmed or not reel:
        return {}
    d = kc.read_json(kc.day_dir(filmed) / ('reel-%d' % reel) / 'post.json', {}) or {}
    hooks = d.get('hooks') or []
    h = hooks[hook - 1] if hook and 0 < hook <= len(hooks) else {}
    return {'title': d.get('title'), 'experiment': bool(d.get('experiment')), 'lever': h.get('lever'),
            'text_box': h.get('text_box'), 'say': h.get('say')}


def score(row):
    s = row.get('stats') or {}
    return tuple((s.get(RANK_KEYS.get(k, k)) or 0) for k in kc.get('winners.rank', ['views', 'avg_watch_time', 'shares']))


def rows_for(day, d):
    rows = []
    for slot in d.get('slots', []):
        if not slot.get('media_id') or slot.get('kind') == 'repost' or 'insights_48h' not in slot:
            continue
        desc = describe(slot)
        info = script_info(desc['filmed'], desc['reel'], desc['hook'])
        cat = ('experiment-%s' if info.get('experiment') else 'script-%s') % (desc['reel'] or slot.get('group'))
        rows.append(dict(desc, slot=slot.get('slot'), at=slot.get('at'), media_id=slot['media_id'], kind=slot.get('kind'),
                         permalink=slot.get('permalink'), group=slot.get('group'), category=cat, title=info.get('title'),
                         lever=info.get('lever'), text_box=info.get('text_box'), stats=slot['insights_48h']))
    return rows


def decide(day, rows):
    winners, flags = {}, []
    first_min = int(kc.get('winners.dup_first_min', 200))
    rest_max = int(kc.get('winners.dup_rest_max', 20))
    for cat in sorted(set(r['category'] for r in rows)):
        vs = sorted([r for r in rows if r['category'] == cat], key=score, reverse=True)
        winners[cat] = vs[0]
        for spot in sorted(set(r['spot'] for r in vs if r['spot'])):
            sp = sorted([r for r in vs if r['spot'] == spot], key=lambda r: r['hook'] or 0)
            first = (sp[0]['stats'].get('views') or 0) if sp else 0
            rest = [r['stats'].get('views') or 0 for r in sp[1:]]
            if first >= first_min and rest and max(rest) < rest_max:
                flags.append('%s at %s: hook 1 had %d views, the other hooks under %d. Instagram may be treating them as '
                             'the same video (each version needs its own takes).' % (cat, spot, first, rest_max))
    if rows and all((r['stats'].get('views') or 0) == 0 for r in rows):
        flags.append('Every reel from %s sat at 0 views after 48 h. Check Account Status in the Instagram app.' % day)
    return winners, flags


def write_day(day, d, complete):
    rows = rows_for(day, d)
    winners, flags = decide(day, rows)
    prior = kc.read_json(kc.day_dir(day) / 'winners.json', {}) or {}
    out = {'date': day, 'complete': complete, 'written_at': kc.now().isoformat(timespec='seconds'),
           'winners': winners, 'versions': rows, 'flags': flags, 'logged': prior.get('logged', False)}
    if complete and not out['logged']:
        with (kc.posts_dir() / 'hook-results.jsonl').open('a') as f:
            for r in rows:
                f.write(json.dumps({'date': day, 'title': r['title'], 'reel': r['reel'], 'spot': r['spot'], 'hook': r['hook'],
                                    'lever': r['lever'], 'kind': r['kind'], 'views': r['stats'].get('views'),
                                    'avg_watch_ms': r['stats'].get('ig_reels_avg_watch_time'), 'shares': r['stats'].get('shares'),
                                    'winner': winners.get(r['category']) is r}) + '\n')
        out['logged'] = True
    kc.write_json(kc.day_dir(day) / 'winners.json', out)
    return out


def read_due(now):
    age = timedelta(hours=float(kc.get('winners.at_age_h', 48)))
    done = []
    for sp in sorted(kc.posts_dir().glob('*/schedule.json')):
        day = sp.parent.name
        try:
            if (now.date() - datetime.fromisoformat(day).date()).days > 7:
                continue
        except ValueError:
            continue
        d = kc.read_json(sp)
        changed = False
        posted = [s for s in d.get('slots', []) if s.get('media_id') and s.get('kind') != 'repost']
        for s in posted:
            if 'insights_48h' in s or not s.get('published_at'):
                continue
            if now - datetime.fromisoformat(s['published_at']) >= age:
                try:
                    s['insights_48h'] = insights(s['media_id'])
                    s['read_at'] = now.isoformat(timespec='seconds')
                    changed = True
                except RuntimeError as e:
                    s['insights_error'] = str(e)[:200]
                    changed = True
        if changed:
            kc.write_json(sp, d)
        ended = all(s.get('status') in ('published', 'failed', 'missed') for s in d.get('slots', []))
        if posted and ended and all('insights_48h' in s for s in posted):
            prev = kc.read_json(sp.parent / 'winners.json', {}) or {}
            if not prev.get('complete'):
                out = write_day(day, d, True)
                done.append(out)
                notify.send('48 h winners from %s are ready: %d to share to followers. Details in the morning message.'
                            % (day, len(out['winners'])))
    return done


def text(outs):
    lines = []
    for out in outs:
        if not out.get('winners'):
            continue
        lines.append('Share to followers in the Instagram app (48 h winners from %s):' % out['date'])
        for i, (cat, w) in enumerate(sorted(out['winners'].items()), 1):
            where = 'hook %s%s' % (w['hook'], ', %s' % w['spot'] if w.get('spot') else '')
            lines.append('%d) %s, %s, %s views: %s' % (i, w['title'] or cat, where, (w['stats'] or {}).get('views'), w['permalink']))
        for f in out.get('flags', []):
            lines.append('Note: ' + f)
    return '\n'.join(lines)


def since(iso):
    outs = []
    for wp in sorted(kc.posts_dir().glob('*/winners.json')):
        w = kc.read_json(wp, {}) or {}
        if w.get('complete') and w.get('written_at', '') >= iso:
            outs.append(w)
    return outs


def main():
    global FAKE
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('due')
    s.add_argument('--now')
    s = sub.add_parser('day')
    s.add_argument('--date', required=True)
    s.add_argument('--read', action='store_true')
    s.add_argument('--text', action='store_true')
    s = sub.add_parser('text')
    s.add_argument('--since')
    a = ap.parse_args()
    fake_path = os.environ.get('REELS_FAKE_INSIGHTS')
    FAKE = json.loads(Path(fake_path).read_text()) if fake_path else None
    if a.cmd == 'due':
        if a.now:
            os.environ['REELS_NOW'] = a.now
        outs = read_due(kc.now())
        print(text(outs) or 'nothing complete yet')
    elif a.cmd == 'day':
        sp = kc.day_dir(a.date) / 'schedule.json'
        d = kc.read_json(sp)
        if not d:
            raise SystemExit('no schedule for %s' % a.date)
        if a.read:
            for s_ in d.get('slots', []):
                if s_.get('media_id') and s_.get('kind') != 'repost' and 'insights_48h' not in s_:
                    s_['insights_48h'] = insights(s_['media_id'])
                    s_['read_at'] = kc.now().isoformat(timespec='seconds')
            kc.write_json(sp, d)
        out = write_day(a.date, d, False)
        print(text([out]) if a.text else json.dumps({k: v for k, v in out.items() if k != 'versions'}, indent=1))
    else:
        iso = a.since or (kc.now() - timedelta(hours=24)).isoformat(timespec='seconds')
        print(text(since(iso)) or 'no new winners')


if __name__ == '__main__':
    main()
