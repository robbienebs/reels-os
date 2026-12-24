#!/usr/bin/env python3
"""Your proven reels: every past video ranked, the catalog of talking-head winners, re-scripts and reposts (workflows/winners.md).

  python3 tools/winners.py scan              every video post and its insights (Instagram API, reads only), ranked
  python3 tools/winners.py sheets            frame sheets of the winners not tagged yet (look at them, then tag)
  python3 tools/winners.py tag KEY --talking-head yes --repost yes --topic sleep --angle "..."
  python3 tools/winners.py transcribe        word-for-word transcripts of talking-head winners (ElevenLabs, a few cents each)
  python3 tools/winners.py list [--eligible] [--repost] [--n 20]   eligible = re-script now; repost = original due
  python3 tools/winners.py catalog           write library/winners-catalog.md
  python3 tools/winners.py show KEY
  python3 tools/winners.py use KEY --date D --reel N --how rescript|repost
  python3 tools/winners.py tiktok FILE       merge a TikTok export (a JSON list of posts with id, views, posted, desc, url)

A winner is a video post at least library.min_age_days old in the top library.winner_top_pct percent of your videos by
views (and at least library.min_views). A proven topic can be re-scripted library.rescript_days[0] days after it was last
used and is due by rescript_days[1]; a talking-head original can be reposted repost.every_days after it last went up.
index = views over the median of the 20 video posts nearest in time (how far it beat its own era).
"""
import argparse
import datetime
import json
import statistics
import sys
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit_config as kc  # noqa: E402
from reel_cut import FF, FP, run, transcribe  # noqa: E402

FILE = kc.library_dir() / 'winners.json'
CACHE = kc.cache_dir() / 'winners'
RESCRIPT_DAYS, RESCRIPT_DUE = [int(x) for x in kc.get('library.rescript_days', [14, 21])]
REPOST_DAYS = int(kc.get('repost.every_days', 60))
MIN_AGE = int(kc.get('library.min_age_days', 14))
TOP_PCT = float(kc.get('library.winner_top_pct', 10))
MIN_VIEWS = int(kc.get('library.min_views', 0))
NEIGHBORS = 20
FIELDS = ('id,caption,media_type,media_product_type,permalink,timestamp,like_count,comments_count,'
          'is_shared_to_feed,media_url,thumbnail_url')
METRICS = ('reach,views,saved,shares,likes,comments,total_interactions,ig_reels_avg_watch_time',
           'reach,views,saved,shares,likes,comments', 'reach,saved,likes,comments')
KEEP = ('talking_head', 'format', 'kind', 'topic', 'angle', 'pain_point', 'repost', 'transcript', 'duration_s', 'uses',
        'tiktok', 'notes')


def today():
    return kc.now().date()


def creds():
    return json.loads(kc.instagram_creds_path().read_text())


def api(path, params=None):
    c = creds()
    if path.startswith('http'):
        url = path
    else:
        host = c['host'] if c['host'].startswith('http') else 'https://' + c['host']
        url = '%s/%s/%s' % (host.rstrip('/'), c['api_version'], path.lstrip('/'))
        if params:
            url += '?' + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={'Authorization': 'Bearer ' + c['access_token']})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def load():
    if FILE.exists():
        return json.loads(FILE.read_text())
    return {'method': '', 'updated': None, 'winners': {}}


def save(data):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps(data, indent=1, ensure_ascii=False) + '\n')


def key_of(m):
    return m['permalink'].rstrip('/').split('/')[-1]


def insights(m):
    err = ''
    for metrics in METRICS:
        try:
            d = api('%s/insights' % m['id'], {'metric': metrics})
        except urllib.error.HTTPError as e:
            err = e.read().decode('utf-8', 'replace')[:200]
            continue
        out = {}
        for x in d.get('data', []):
            v = (x.get('values') or [{}])[0].get('value')
            if v is None:
                v = (x.get('total_value') or {}).get('value')
            out[x['name']] = v
        return m['id'], out
    return m['id'], {'error': err}


def posted(m):
    ts = datetime.datetime.strptime(m['timestamp'], '%Y-%m-%dT%H:%M:%S%z')
    return ts.astimezone(kc.tz()).date() if kc.tz() else ts.astimezone().date()


def threshold(rows):
    old = sorted([m['insights']['views'] for m in rows if (today() - posted(m)).days >= MIN_AGE], reverse=True)
    if not old:
        return max(MIN_VIEWS, 1)
    k = max(1, int(round(len(old) * TOP_PCT / 100.0)))
    return max(old[k - 1], MIN_VIEWS, 1)


def scan():
    CACHE.mkdir(parents=True, exist_ok=True)
    items = []
    page = api('%s/media' % creds()['account_id'], {'fields': FIELDS, 'limit': 100})
    while True:
        items += page.get('data', [])
        nxt = (page.get('paging') or {}).get('next')
        if not nxt:
            break
        page = api(nxt)
    videos = [m for m in items if m.get('media_type') == 'VIDEO']
    with ThreadPoolExecutor(8) as ex:
        stats = dict(ex.map(insights, videos))
    for m in videos:
        m['insights'] = stats.get(m['id'], {})
    (CACHE / ('ig-videos-%s.json' % today())).write_text(json.dumps(videos, indent=1))
    rows = sorted([m for m in videos if isinstance(m['insights'].get('views'), int)], key=lambda m: m['timestamp'])
    for i, m in enumerate(rows):
        lo = max(0, min(i - NEIGHBORS // 2, len(rows) - NEIGHBORS - 1))
        near = [r['insights']['views'] for r in rows[lo:lo + NEIGHBORS + 1] if r is not m]
        m['index'] = round(m['insights']['views'] / max(statistics.median(near) if near else 1, 1), 2)
    line = threshold(rows)
    data = load()
    data['method'] = ('Instagram API reads of every video post. A winner is %d+ days old with %s+ views (the top %s%% of '
                      'your videos, or library.min_views) on Instagram or TikTok. index = views over the median of the %d '
                      'nearest posts in time.' % (MIN_AGE, format(line, ','), TOP_PCT, NEIGHBORS))
    data['updated'] = kc.now().isoformat(timespec='seconds')
    data['account'] = {'videos': len(videos), 'with_views': len(rows), 'winner_line': line,
                       'median_views': statistics.median([m['insights']['views'] for m in rows]) if rows else 0}
    win = data.setdefault('winners', {})
    added = 0
    for m in rows:
        k = key_of(m)
        tt_views = ((win.get(k) or {}).get('tiktok') or {}).get('views') or 0
        is_win = (today() - posted(m)).days >= MIN_AGE and max(m['insights']['views'], tt_views) >= line
        if not is_win and k not in win:
            continue
        w = win.get(k, {})
        if k not in win:
            added += 1
        ins = m['insights']
        w.update({'ig_id': m['id'], 'permalink': m['permalink'], 'posted': str(posted(m)),
                  'views': ins.get('views'), 'reach': ins.get('reach'), 'saved': ins.get('saved'),
                  'shares': ins.get('shares'), 'likes': ins.get('likes', m.get('like_count')),
                  'comments': ins.get('comments', m.get('comments_count')),
                  'avg_watch_s': round((ins.get('ig_reels_avg_watch_time') or 0) / 1000.0, 1) or None,
                  'index': m['index'], 'on_grid': m.get('is_shared_to_feed'), 'video_url': bool(m.get('media_url')),
                  'caption': m.get('caption') or '', 'winner': is_win})
        for f in KEEP:
            w.setdefault(f, [] if f == 'uses' else None)
        win[k] = w
    data['winners'] = dict(sorted(win.items(), key=lambda kv: -best_views(kv[1])))
    save(data)
    errs = sum(1 for m in videos if 'error' in m['insights'])
    print('%d video posts, %d with views, median %s views; winner line %s; %d winners (%d new); %d insight errors'
          % (len(videos), len(rows), data['account']['median_views'], line, sum(1 for w in win.values() if w['winner']),
             added, errs))


def best_views(w):
    return max(w.get('views') or 0, (w.get('tiktok') or {}).get('views') or 0)


def fresh_url(w):
    d = api(w['ig_id'], {'fields': 'media_url,thumbnail_url'})
    return d.get('media_url'), d.get('thumbnail_url')


def video_file(k, w):
    f = CACHE / 'video' / ('%s.mp4' % k)
    if f.exists() and f.stat().st_size > 0:
        return f
    vid, _ = fresh_url(w)
    if not vid:
        return None
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix('.part')
    with urllib.request.urlopen(vid, timeout=120) as r, open(str(tmp), 'wb') as out:
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            out.write(b)
    tmp.rename(f)
    return f


def _d(x):
    return datetime.date.fromisoformat(x)


def last_posted(w):
    dates = [w['posted']] + [u['date'] for u in w.get('uses') or [] if u.get('how') == 'repost']
    dates += [(w.get(f) or {}).get('posted') for f in ('tiktok', 'tiktok_repost') if (w.get(f) or {}).get('posted')]
    return max(_d(x) for x in dates)


def own_last(w):
    return max(_d(x) for x in [w['posted']] + [u['date'] for u in w.get('uses') or [] if u.get('how') != 'repost'])


def topic_dates(winners):
    out = {}
    for w in winners.values():
        t = w.get('topic')
        if t:
            out[t] = max(out.get(t, datetime.date.min), own_last(w))
    return out


def last_used(w, topics=None):
    d = own_last(w)
    if topics and w.get('topic') in topics:
        d = max(d, topics[w['topic']])
    return d


def eligible(w, topics=None):
    return bool(w.get('winner') and w.get('angle') and (today() - last_used(w, topics)).days >= RESCRIPT_DAYS)


def due(w, topics=None):
    return eligible(w, topics) and (today() - last_used(w, topics)).days >= RESCRIPT_DUE


def repostable(w):
    return bool(w.get('repost') is True and w.get('video_url'))


def repost_due(w):
    return repostable(w) and w.get('winner') and (today() - last_posted(w)).days >= REPOST_DAYS


def sheets(limit):
    from PIL import Image, ImageDraw, ImageFont
    data = load()
    todo = [(k, w) for k, w in data['winners'].items()
            if w.get('winner') and w.get('talking_head') is None and w.get('ig_id')][:limit]
    out_dir = CACHE / 'sheets'
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        font, small = ImageFont.load_default(size=26), ImageFont.load_default(size=18)
    except TypeError:
        font = small = ImageFont.load_default()
    tiles = []
    for k, w in todo:
        frames, thumb = [], None
        try:
            vid = video_file(k, w)
        except Exception as e:
            vid, w['notes'] = None, 'download failed: %s' % str(e)[:120]
        if not vid:
            thumb = fresh_url(w)[1]
        if vid:
            w['notes'] = None
            try:
                dur = float(run([FP, '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(vid)]).stdout)
                w['duration_s'] = round(dur, 1)
                for j, f in enumerate((0.12, 0.5, 0.85)):
                    p = out_dir / ('%s-%d.jpg' % (k, j))
                    run([FF, '-v', 'error', '-y', '-ss', '%.2f' % (dur * f), '-i', str(vid), '-frames:v', '1',
                         '-vf', 'scale=240:-2', str(p)])
                    frames.append(p)
            except Exception as e:
                w['notes'] = 'frames failed: %s' % str(e)[:120]
        if not frames and thumb:
            p = out_dir / ('%s-t.jpg' % k)
            urllib.request.urlretrieve(thumb, str(p))
            frames.append(p)
        tiles.append((k, w, frames))
    save(data)
    per = 8
    for s in range(0, len(tiles), per):
        chunk = tiles[s:s + per]
        sheet = Image.new('RGB', (4 * 250 + 10, len(chunk) * 440 + 10), (20, 20, 20))
        d = ImageDraw.Draw(sheet)
        for r, (k, w, frames) in enumerate(chunk):
            y = 10 + r * 440
            d.text((10, y + 8), '%s  %s  %s views  x%s  %ss' % (k, w['posted'], w['views'], w['index'],
                                                                 w.get('duration_s') or '?'), fill=(255, 230, 0), font=font)
            for j, p in enumerate(frames[:3]):
                im = Image.open(p).convert('RGB')
                im.thumbnail((240, 390))
                sheet.paste(im, (10 + j * 250, y + 42))
            cap = (w.get('caption') or '').replace('\n', ' ')[:150]
            lines, line = [], ''
            for wd in cap.split():
                if len(line) + len(wd) > 22:
                    lines.append(line)
                    line = wd
                else:
                    line = (line + ' ' + wd).strip()
            lines.append(line)
            d.multiline_text((10 + 3 * 250, y + 42), '\n'.join(lines[:12]), fill=(230, 230, 230), font=small)
        path = out_dir / ('sheet-%02d.jpg' % (s // per + 1))
        sheet.save(str(path), quality=80)
        print(path)


def tag(k, a):
    data = load()
    w = data['winners'][k]
    if a.talking_head:
        w['talking_head'] = a.talking_head == 'yes'
    if a.repost:
        w['repost'] = a.repost == 'yes'
    for f in ('kind', 'topic', 'angle', 'pain_point', 'format', 'notes'):
        v = getattr(a, f)
        if v:
            w[f] = v
    save(data)
    print(k, json.dumps({f: w.get(f) for f in ('talking_head', 'kind', 'topic', 'angle')}))


def transcribe_all(limit):
    data = load()
    todo = [(k, w) for k, w in data['winners'].items()
            if w.get('talking_head') and not w.get('transcript') and w.get('ig_id')][:limit]
    CACHE.mkdir(parents=True, exist_ok=True)
    for k, w in todo:
        vid = video_file(k, w)
        if not vid:
            w['notes'] = 'no video file from the API (licensed music), no transcript'
            print(k, 'no video file')
            continue
        try:
            t = transcribe(vid, CACHE / ('%s.words.json' % k))
        except Exception as e:
            print(k, 'failed', str(e)[:150])
            continue
        w['transcript'] = (t.get('text') or '').strip()
        print(k, len(w['transcript'].split()), 'words')
        save(data)


def row(k, w, topics):
    tt = (w.get('tiktok') or {}).get('views')
    return '%-24s %s IG %7s TT %7s %-8s %-2s %-18s re-script %s%s  repost %s%s  %s' % (
        k, w['posted'], w.get('views') or '-', tt or '-', w.get('kind') or '?',
        {True: 'TH', False: '--', None: '? '}[w.get('talking_head')], w.get('topic') or '-', last_used(w, topics),
        ' DUE' if due(w, topics) else (' ELIGIBLE' if eligible(w, topics) else ''),
        last_posted(w) if repostable(w) else 'no', ' DUE' if repost_due(w) else '',
        w.get('angle') or (w.get('caption') or (w.get('tiktok') or {}).get('desc') or '').replace('\n', ' ')[:60])


def catalog():
    data = load()
    allw = data['winners']
    topics = topic_dates(allw)
    th = [(k, w) for k, w in allw.items() if w.get('winner') and w.get('talking_head')]
    th.sort(key=lambda kv: -best_views(kv[1]))
    line = (data.get('account') or {}).get('winner_line')
    out = ['# Catalog: your highest performing talking-head reels', '',
           'Written by `python3 tools/winners.py catalog` on %s from `library/winners.json` (Instagram API reads, plus TikTok '
           'numbers if you merged them; refresh weekly with `winners.py scan`). A winner is a talking head with %s+ views, '
           '%d+ days old.' % (today(), format(line, ',') if line else 'top-%s%%' % TOP_PCT, MIN_AGE), '',
           'How the dates work: a topic can be re-scripted %d days after it was last used and is due by %d; the original '
           'video can be reposted %d days after it last went up on either platform. Next dates are the earliest; DUE means '
           'now.' % (RESCRIPT_DAYS, RESCRIPT_DUE, REPOST_DAYS), '',
           '| # | Views (IG / TikTok) | Posted | Kind | Topic | Angle | Re-script next | Repost next | Link |',
           '|---|---|---|---|---|---|---|---|---|']
    for i, (k, w) in enumerate(th, 1):
        lu = last_used(w, topics)
        rs = 'DUE' if due(w, topics) else ('now' if eligible(w, topics) else (
            str(lu + datetime.timedelta(RESCRIPT_DAYS)) if w.get('angle') else 'untagged'))
        rp = ('DUE' if repost_due(w) else str(last_posted(w) + datetime.timedelta(REPOST_DAYS))) if repostable(w) else 'no file'
        tt = (w.get('tiktok') or {}).get('views')
        angle = (w.get('angle') or '').replace('|', '/')
        out.append('| %d | %s / %s | %s | %s | %s | %s | %s | %s | %s |' % (
            i, format(w.get('views') or 0, ','), format(tt, ',') if tt else '-', w['posted'], w.get('kind') or '-',
            w.get('topic') or '-', angle, rs, rp, w.get('permalink') or (w.get('tiktok') or {}).get('url') or ''))
    untagged = sum(1 for w in allw.values() if w.get('winner') and w.get('talking_head') is None)
    out += ['', '%d talking heads. %d winners not tagged yet (`winners.py sheets`, then `tag`).' % (len(th), untagged), '']
    path = kc.library_dir() / 'winners-catalog.md'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('\n'.join(out))
    print(path, len(th), 'talking heads')


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('scan')
    s = sub.add_parser('sheets')
    s.add_argument('--n', type=int, default=200)
    s = sub.add_parser('tag')
    s.add_argument('key')
    s.add_argument('--talking-head', choices=('yes', 'no'))
    s.add_argument('--repost', choices=('yes', 'no'))
    for f in ('kind', 'topic', 'angle', 'pain-point', 'format', 'notes'):
        s.add_argument('--' + f)
    s = sub.add_parser('transcribe')
    s.add_argument('--n', type=int, default=200)
    s = sub.add_parser('list')
    s.add_argument('--eligible', action='store_true')
    s.add_argument('--repost', action='store_true')
    s.add_argument('--n', type=int, default=30)
    sub.add_parser('catalog')
    s = sub.add_parser('show')
    s.add_argument('key')
    s = sub.add_parser('use')
    s.add_argument('key')
    s.add_argument('--date', required=True)
    s.add_argument('--reel', type=int, required=True)
    s.add_argument('--how', choices=('rescript', 'repost'), required=True)
    s = sub.add_parser('tiktok')
    s.add_argument('file')
    a = ap.parse_args()
    if a.cmd == 'scan':
        scan()
    elif a.cmd == 'sheets':
        sheets(a.n)
    elif a.cmd == 'tag':
        tag(a.key, a)
    elif a.cmd == 'transcribe':
        transcribe_all(a.n)
    elif a.cmd == 'list':
        allw = load()['winners']
        topics = topic_dates(allw)
        ws = [(k, w) for k, w in allw.items() if w.get('winner')]
        if a.eligible:
            ws = [(k, w) for k, w in ws if eligible(w, topics)]
        if a.repost:
            ws = [(k, w) for k, w in ws if repost_due(w)]
        print('\n'.join(row(k, w, topics) for k, w in ws[:a.n]) or 'none')
    elif a.cmd == 'catalog':
        catalog()
    elif a.cmd == 'show':
        print(json.dumps(load()['winners'][a.key], indent=1, ensure_ascii=False))
    elif a.cmd == 'use':
        data = load()
        if a.key not in data['winners']:
            raise SystemExit('%s is not in library/winners.json (run winners.py scan first; a re-script from a transcript '
                             'with no Instagram post has nothing to record here)' % a.key)
        data['winners'][a.key].setdefault('uses', []).append({'date': a.date, 'reel': a.reel, 'how': a.how})
        save(data)
        topics = topic_dates(data['winners'])
        w = data['winners'][a.key]
        print(a.key, 'used', a.date, a.how, 'topic', w.get('topic'), 'next re-script',
              last_used(w, topics) + datetime.timedelta(RESCRIPT_DAYS), 'next repost',
              last_posted(w) + datetime.timedelta(REPOST_DAYS) if repostable(w) else 'no file')
    elif a.cmd == 'tiktok':
        data = load()
        tt = data.setdefault('tiktok', {})
        for p in json.loads(Path(a.file).read_text()):
            tt[p['id']] = p
        save(data)
        print(len(tt), 'TikTok posts stored')


if __name__ == '__main__':
    main()
