#!/usr/bin/env python3
"""Reels cutter: every version from its own takes (hook, body read in one take, optional CTA). Each main script is
filmed in two spots with 4 hooks; the experiment script is filmed in one spot with 4 hooks.

  python3 tools/reel_takes.py --date D --report        sort and pair the day's clips, cut nothing
  python3 tools/reel_takes.py --date D                 cut every version into reel-N/versions_v2/<spot>-hook-M.mp4 (+ .words.json)
  python3 tools/reel_takes.py --date D --burn          also burn the look into reel-N/burned/ (tools/reel_burn.py)
  python3 tools/reel_takes.py --date D --groups OUT    write the publisher's groups file from the burned versions
  add --post-date P to name the posting day (default: the day after D)

--groups takes the posting day's blocks from the ramp (tools/ramp.py plan, which fixes that day's step if it isn't
yet) and the config blocks map, adds the day's repost (a DUE past winner at repost.min_width or wider) and writes
[{"block", "script", "spot", "group", "files", "cover_ms"}, ..., {"repost", "winner_key"}] for tools/reels_publish.py.

D is the filming day. tools/reels_watch.py takes the clips in (posts/D/reels-raw/intake.json); each clip is matched
to the scripts in posts/D/reel-N/post.json by its words. A clip can hold one take (hook, body or CTA) or a whole
version. Every version uses the last full read of each part, and nothing is cut inside the body; the words left
out are listed per version (versions_v2[].dropped) for the check.
Spots (filming.spot_detect): face_size (the larger face is filming.spots[0], macOS only), spots_json or order.
posts/D/spots.json {clip name: spot id} always wins; the experiment script's clips get the spot "experiment".
Each cut also adds the measured pace to posts/reels-pace.json.
"""
import argparse
import json
import re
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit_config as kc  # noqa: E402
import reel_cut  # noqa: E402

TOOLS = Path(__file__).resolve().parent
ACCEPT = 0.6
DEFAULT_SPOTS = [{'id': 'facetime'}, {'id': 'camera'}]


def cta_words():
    out = set()
    for w in kc.get('cta.match_words', ['bio', 'link', 'linked', 'profile']) or []:
        out.update(reel_cut.tokens(str(w)))
    return out


CTA_WORDS = cta_words()


def spot_ids():
    out = []
    for s in kc.get('filming.spots') or DEFAULT_SPOTS:
        sid = s.get('id') if isinstance(s, dict) else s
        if sid:
            out.append(str(sid))
    return out or [s['id'] for s in DEFAULT_SPOTS]


def clip_tokens(clip):
    toks, where = [], []
    for wi, w in enumerate(clip['words']):
        for t in reel_cut.tokens(w['text']):
            toks.append(t)
            where.append(wi)
    return toks, where


def after_marker(clip):
    """First word after the last restart marker (filming.restart_wake, then one of filming.restart_phrases)."""
    words = clip['words']
    wake = reel_cut.tokens(str(kc.get('filming.restart_wake', 'claude') or ''))
    phrases = [reel_cut.tokens(str(p)) for p in kc.get('filming.restart_phrases', ['starting over', 'start over']) or []]
    phrases = [p for p in phrases if p]
    if not wake or not phrases:
        return 0
    toks, where = clip_tokens(clip)
    start = 0
    for i in range(len(toks) - len(wake) + 1):
        if toks[i:i + len(wake)] != wake:
            continue
        j = i + len(wake)
        for p in phrases:
            for k in range(j, j + max(1, 4 - len(p))):
                if toks[k:k + len(p)] == p:
                    start = where[k + len(p) - 1] + 1
                    break
    return min(start, max(0, len(words) - 1))


def match(target, toks):
    if not toks or not target:
        return None
    a = reel_cut.align(target, toks, [False] * len(toks))
    if not a:
        return None
    cov = a['coverage']
    expl = len(a['matched']) / float(len(toks))
    return dict(a, f1=(2 * cov * expl / (cov + expl)) if cov + expl else 0.0, explained=expl)


def last_read(target, toks):
    blocked, best = [False] * len(toks), None
    for _ in range(6):
        a = reel_cut.align(target, toks, blocked)
        if not a or a['coverage'] < ACCEPT:
            break
        if best is None or a['coverage'] >= reel_cut.COMPLETE or a['coverage'] >= best['coverage']:
            best = a
        for j in range(a['j0'], a['j1'] + 1):
            blocked[j] = True
    return best


def candidates(day):
    out = []
    for n, f, d, lines in reel_cut.scripts(day):
        for name, t in lines:
            if name.startswith('hook-'):
                out.append({'reel': n, 'label': 'hook', 'hook': int(name.split('-')[1]), 'text': t})
        out.append({'reel': n, 'label': 'body', 'hook': None, 'text': ' '.join(t for name, t in lines if name.startswith('take-'))})
        cta = next((t for name, t in lines if name == 'cta'), None)
        if cta:
            out.append({'reel': n, 'label': 'cta', 'hook': None, 'text': cta})
    for c in out:
        c['tokens'] = reel_cut.tokens(c['text'])
    return out


def classify(clips, cands):
    rows = []
    for ci, c in enumerate(clips):
        toks, where = clip_tokens(c)
        scored = []
        for k in cands:
            m = match(k['tokens'], toks)
            if m and m['coverage'] >= ACCEPT:
                scored.append((m['f1'], k, m))
        scored.sort(key=lambda x: -x[0])
        if not scored:
            cta_like = bool(set(toks) & CTA_WORDS)
            rows.append({'clip': ci, 'name': c['name'], 'label': None, 'cta_like': cta_like,
                         'note': 'matches no script line' + ('; reads like a CTA' if cta_like else '')})
            continue
        f1, k, m = scored[0]
        combo = [s for s in scored if s[1]['reel'] == k['reel'] and s[1]['label'] in ('hook', 'body') and s[1]['label'] != k['label']]
        if k['label'] == 'body':
            # A whole version in one clip (hook, body, CTA): the body scores highest, so find the hook it opened
            # with, the best-covered hook of the same script read before the body.
            hooks = [s for s in scored if s[1]['reel'] == k['reel'] and s[1]['label'] == 'hook' and s[2]['j0'] < m['j0']]
            if hooks:
                hf1, hk, hm = max(hooks, key=lambda s: (s[2]['coverage'], s[0]))
                rows.append({'clip': ci, 'name': c['name'], 'reel': k['reel'], 'label': 'hook', 'hook': hk['hook'], 'f1': round(f1, 2),
                             'coverage': round(hm['coverage'], 2), 'one_take': True, 'whole_take': True})
                continue
        rows.append({'clip': ci, 'name': c['name'], 'reel': k['reel'], 'label': k['label'], 'hook': k['hook'], 'f1': round(f1, 2),
                     'coverage': round(m['coverage'], 2), 'one_take': bool(combo and k['label'] in ('hook', 'body') and m['explained'] < 0.5)})
    return rows


def face_height(clip):
    """Height of the largest face (a fraction of the frame) about a second into the clip, by Apple Vision."""
    if not kc.is_mac():
        return None
    tmp = kc.cache_dir() / ('spot-%s.jpg' % re.sub(r'[^A-Za-z0-9._-]+', '_', Path(clip['name']).stem))
    t = min(1.0, max(0.1, clip['probe'].get('duration', 2) / 2))
    try:
        reel_cut.run([reel_cut.FF, '-v', 'error', '-y', '-ss', '%.2f' % t, '-i', str(clip['path']), '-frames:v', '1', '-vf', 'scale=540:-2', str(tmp)])
        r = subprocess.run(['osascript', '-l', 'JavaScript', str(TOOLS / 'faces.js'), str(tmp)], capture_output=True, text=True, timeout=120)
        faces = list(json.loads(r.stdout.strip() or '{}').values())[0]
    except (subprocess.SubprocessError, OSError, ValueError, IndexError):
        return None
    return max((f['h'] for f in faces), default=None)


def order_split(hooks):
    """Where the second spot starts in one script's hook takes (recording order): the split that covers the most
    hook numbers on both sides, nearest the middle. None when no hook number repeats (one spot filmed)."""
    if len(hooks) < 2 or len(set(hooks)) == len(hooks):
        return None
    best = None
    for s in range(1, len(hooks)):
        score = (len(set(hooks[:s])) + len(set(hooks[s:])), -abs(2 * s - len(hooks)))
        if best is None or score > best[0]:
            best = (score, s)
    return best[1]


def needed_spots(day, post_day):
    """{reel number: [spot ids]} each main script was meant to be filmed in, in block order, from the ramp."""
    import ramp
    try:
        rec, items = ramp.film(post_day)
    except SystemExit:
        return {}
    mains = [n for n, f, d, lines in reel_cut.scripts(day) if not d.get('experiment')]
    need = {}
    for it in items:
        if it['script'] == 'experiment' or not str(it['script']).isdigit():
            continue
        i = int(it['script']) - 1
        if 0 <= i < len(mains) and it['spot'] not in need.setdefault(mains[i], []):
            need[mains[i]].append(it['spot'])
    return need


def by_face(clips, main, free, ids, need):
    hs = {r['clip']: face_height(clips[r['clip']]) for r in main}
    vals = sorted(v for v in hs.values() if v)
    if not vals:
        return {}, 'no face found in any clip'
    cut = None
    if len(vals) >= 2:
        ratio, i = max((vals[i + 1] / vals[i], i) for i in range(len(vals) - 1))
        if ratio >= 1.25:
            cut = (vals[i] + vals[i + 1]) / 2.0
    if cut is None:
        for reel in {r['reel'] for r in free if r.get('label')}:
            hooks = [r['hook'] for r in free if r.get('label') == 'hook' and r['reel'] == reel]
            if len(need.get(reel, [])) > 1 and order_split(hooks):
                return {}, 'the faces are all about the same size, so it cannot tell the two spots of reel-%d apart' % reel
    out = {}
    for r in free:
        h = hs.get(r['clip'])
        out[r['clip']] = ids[0] if (cut is None or (h and h >= cut)) else ids[1]
        r['face_h'] = round(h, 3) if h else None
    return out, None


def by_order(rows, free, fixed, ids, need):
    """Recording order: each main script's hook takes split into its spots in filming order; the takes after a hook
    follow its spot."""
    free_ids = {r['clip'] for r in free}
    hooks = {}
    for r in rows:
        if r['clip'] in free_ids and r.get('label') == 'hook':
            hooks.setdefault(r['reel'], []).append(r)
    start, how = {}, []
    for reel, hs in sorted(hooks.items()):
        spots_ = need.get(reel) or ids[:2]
        s = order_split([h['hook'] for h in hs]) if len(spots_) > 1 else None
        for i, h in enumerate(hs):
            start[h['clip']] = spots_[1] if (s is not None and i >= s) else spots_[0]
        if s is None:
            how.append('reel-%d: all %d hook takes in %s%s' % (reel, len(hs), spots_[0], ' (the posting day needs only that spot)' if len(spots_) == 1 else ''))
        else:
            how.append('reel-%d: %d hook takes in %s, then %d in %s' % (reel, s, spots_[0], len(hs) - s, spots_[1]))
    out, cur, last = {}, {}, None
    for r in rows:
        if not r['_main']:
            continue
        if r.get('label'):
            last = r['reel']
        reel = r['reel'] if r.get('label') else last
        if r['name'] in fixed and r.get('label') == 'hook':
            cur[reel] = fixed[r['name']]
        if r['clip'] not in free_ids:
            continue
        if r['clip'] in start:
            cur[reel] = start[r['clip']]
        out[r['clip']] = cur.get(reel, (need.get(reel) or ids)[0])
    return out, how


def spots(day, clips, rows, post_day):
    fixed = kc.read_json(kc.day_dir(day) / 'spots.json', {}) or {}
    exp = {n for n, f, d, lines in reel_cut.scripts(day) if d.get('experiment')}
    ids = spot_ids()
    notes = []
    last = None
    for r in rows:
        if r.get('label'):
            last = r.get('reel')
        r['_exp'] = bool(r.get('label') or r.get('cta_like')) and last in exp
        r['_main'] = bool(r.get('label') or r.get('cta_like')) and not r['_exp']
    main = [r for r in rows if r['_main']]
    free = [r for r in main if r['name'] not in fixed]
    assigned = {}
    if free and len(ids) == 1:
        assigned = {r['clip']: ids[0] for r in free}
    elif free:
        mode = kc.get('filming.spot_detect', 'face_size')
        need = needed_spots(day, post_day)
        if mode == 'face_size':
            if kc.is_mac():
                assigned, why = by_face(clips, main, free, ids, need)
            else:
                why = 'needs macOS'
            if why:
                notes.append('face size did not work (%s)' % why)
        elif mode not in ('spots_json', 'order'):
            notes.append('filming.spot_detect "%s" is not face_size, spots_json or order' % mode)
        if not assigned:
            assigned, how = by_order(rows, free, fixed, ids, need)
            notes.append('spots.json names %d of %d clips; the other %d go by recording order: %s'
                         % (len(main) - len(free), len(main), len(free), '; '.join(how) or 'no hook takes'))
    for r in rows:
        e = r.pop('_exp', False)
        is_main = r.pop('_main', False)
        if r['name'] in fixed:
            r['spot'] = fixed[r['name']]
        elif e:
            r['spot'] = 'experiment'
        elif is_main:
            r['spot'] = assigned.get(r['clip'], ids[0])
        else:
            r['spot'] = None
    return rows, notes


def pair(rows):
    versions, problems = {}, []
    cur, last_reel = {}, None
    for r in rows:
        if not r.get('label') and r.get('cta_like') and last_reel is not None:
            v = cur.get((last_reel, r['spot']))
            if v and v.get('body_clip') is not None and v.get('cta_clip') is None:
                v['cta_clip'], v['cta_reworded'] = r['clip'], True
                problems.append('%s: CTA reworded on camera, used as said' % r['name'])
            continue
        if not r.get('label'):
            continue
        last_reel = r['reel']
        key = (r['reel'], r['spot'])
        if r['label'] == 'hook' and r.get('one_take'):
            v = {'reel': r['reel'], 'spot': r['spot'], 'hook': r['hook'], 'hook_clip': r['clip'], 'body_clip': r['clip'], 'cta_clip': None, 'one_take': True,
                 'whole_take': bool(r.get('whole_take'))}
            versions[(r['reel'], r['spot'], r['hook'])] = v
            cur[key] = v
        elif r['label'] == 'hook':
            v = {'reel': r['reel'], 'spot': r['spot'], 'hook': r['hook'], 'hook_clip': r['clip'], 'body_clip': None, 'cta_clip': None}
            versions[(r['reel'], r['spot'], r['hook'])] = v
            cur[key] = v
        elif r['label'] == 'body':
            v = cur.get(key)
            if not v:
                problems.append('%s: a body take with no hook before it in this spot' % r['name'])
                continue
            v['body_clip'] = r['clip']
        elif r['label'] == 'cta':
            v = cur.get(key)
            if not v or v.get('body_clip') is None:
                problems.append('%s: a CTA take with no hook and body before it' % r['name'])
                continue
            v['cta_clip'] = r['clip']
    for k, v in sorted(versions.items(), key=lambda kv: (kv[0][0], str(kv[0][1]), kv[0][2])):
        if v.get('body_clip') is None:
            problems.append('reel-%s %s hook %s: no body take after the hook' % (v['reel'], v['spot'], v['hook']))
    return [v for v in versions.values() if v.get('body_clip') is not None], problems


def span(clip, text_tokens, whole):
    words = clip['words']
    if whole:
        w0 = after_marker(clip)
        return {'start': words[w0]['start'], 'end': words[-1]['end'], 'w0': w0, 'w1': len(words) - 1}
    toks, where = clip_tokens(clip)
    a = last_read(text_tokens, toks)
    if not a:
        return None
    w0, w1 = where[a['j0']], where[a['j1']]
    return {'start': words[w0]['start'], 'end': words[w1]['end'], 'w0': w0, 'w1': w1}


def cut(day, clips, cands, v):
    folder = kc.day_dir(day) / ('reel-%s' % v['reel'])
    out_dir = folder / 'versions_v2'
    out_dir.mkdir(parents=True, exist_ok=True)
    name = ('%s-hook-%d' % (v['spot'], v['hook'])) if v['spot'] else 'hook-%d' % v['hook']
    hook_c = next(k for k in cands if k['reel'] == v['reel'] and k['label'] == 'hook' and k['hook'] == v['hook'])
    cta_c = next((k for k in cands if k['reel'] == v['reel'] and k['label'] == 'cta'), None)
    pieces = []
    if v.get('whole_take'):
        # One clip holds the whole version. Use the LAST read of each part: the hook, the body as one continuous
        # piece, then the CTA. Earlier tries and false starts drop out; nothing is cut inside the body.
        clip = clips[v['hook_clip']]
        words = clip['words']
        W = len(words)
        toks, where = clip_tokens(clip)
        ws = after_marker(clip)
        gap = lambda k: words[k]['start'] - words[k - 1]['end']
        cut_off = lambda k: words[k]['text'].rstrip().endswith(('-', '...', '\u2026', '--'))
        ends = lambda k: words[k]['text'].rstrip().rstrip('"').endswith(('.', '?', '!')) and not cut_off(k)

        def reads(tokens, lo, hi, min_cov):
            blocked = [not (lo <= where[j] <= hi) for j in range(len(toks))]
            out = []
            for _ in range(8):
                a = reel_cut.align(tokens, toks, blocked)
                if not a or a['coverage'] < min_cov:
                    break
                out.append(a)
                for j in range(a['j0'], a['j1'] + 1):
                    blocked[j] = True
            return out

        hr = reads(hook_c['tokens'], ws, W - 1, ACCEPT)
        if not hr:
            raise RuntimeError('%s: the hook was not found in %s' % (name, clip['name']))
        ha = max(hr, key=lambda a: a['j0'])
        h0, h1 = where[ha['j0']], where[ha['j1']]
        need = 0.7 * len(hook_c['tokens'])
        for k in range(h0 + 1, h1 + 1):
            if gap(k) >= 1.0 and len(ha['matched']) and \
                    sum(1 for j in range(ha['j0'], ha['j1'] + 1) if where[j] < k) >= need:
                h1 = k - 1
                break
        if not ends(h1):
            for k in range(h1 + 1, min(W, h1 + 9)):
                if gap(k) >= 0.35:
                    break
                if ends(k):
                    h1 = k
                    break
        c0 = None
        if cta_c:
            cr = reads(cta_c['tokens'], h1 + 1, W - 1, 0.5)
            if cr:
                c0 = where[max(cr, key=lambda a: a['j0'])['j0']]
        if c0 is None:
            tail = [i for i in range(h1 + 1, W) if set(reel_cut.tokens(words[i]['text'])) & CTA_WORDS]
            if tail and tail[-1] >= W - 3:
                c0 = tail[0]
        body_c = next(k for k in cands if k['reel'] == v['reel'] and k['label'] == 'body')
        hi = (c0 - 1) if c0 is not None else W - 1
        lines = next(l for n_, f_, d_, l in reel_cut.scripts(day) if n_ == v['reel'])
        opening = reel_cut.tokens(next(t for nm, t in lines if nm.startswith('take-')))
        occ = sorted(where[a['j0']] for a in reads(opening, h1 + 1, hi, 0.5))
        b0 = h1 + 1
        full = [o for o in occ if (reads(body_c['tokens'], o, hi, 0.6) or [None])[0] is not None]
        if len(occ) > 1 and full:
            b0 = full[-1]
            while b0 - 1 > h1 and gap(b0) < 0.35 and not ends(b0 - 1) and not cut_off(b0 - 1):
                b0 -= 1
        br = reads(body_c['tokens'], b0, hi, 0.5)
        b_al = max(where[a['j1']] for a in br) if br else hi
        if c0 is not None:
            big = [k for k in range(b_al + 1, c0 + 1) if gap(k) >= 0.8]
            if big:
                c0 = big[-1]
        b1 = (c0 - 1) if c0 is not None else W - 1
        if cut_off(b1):
            k = b1
            while k > b0 and (not ends(k) or cut_off(k)):
                k -= 1
            b1 = k
        if b1 < b0:
            raise RuntimeError('%s: no body found between the hook and the CTA in %s' % (name, clip['name']))
        spans = [('hook', {'start': words[h0]['start'], 'end': words[h1]['end'], 'w0': h0, 'w1': h1}),
                 ('body', {'start': words[b0]['start'], 'end': words[b1]['end'], 'w0': b0, 'w1': b1})]
        if c0 is not None:
            spans.append(('cta', {'start': words[c0]['start'], 'end': words[W - 1]['end'], 'w0': c0, 'w1': W - 1}))
        kept = set()
        for kind, sp in spans:
            kept.update(range(sp['w0'], sp['w1'] + 1))
            pieces.append((kind, clip, sp, 'span'))
        v['dropped'] = ' '.join(words[i]['text'] for i in range(h0, W) if i not in kept)
    elif v.get('one_take'):
        body_c = next(k for k in cands if k['reel'] == v['reel'] and k['label'] == 'body')
        pieces.append(('hook', clips[v['hook_clip']], hook_c['tokens'], False))
        pieces.append(('body', clips[v['body_clip']], body_c['tokens'] + (cta_c['tokens'] if cta_c else []), False))
    else:
        pieces.append(('hook', clips[v['hook_clip']], hook_c['tokens'], False))
        pieces.append(('body', clips[v['body_clip']], None, True))
        if v.get('cta_clip') is not None:
            pieces.append(('cta', clips[v['cta_clip']], cta_c['tokens'] if cta_c else None, bool(v.get('cta_reworded')) or not cta_c))
    bounds, words_out, offs, t = [], [], {}, 0.0
    for i, (kind, clip, toks, whole) in enumerate(pieces):
        sp = toks if whole == 'span' else span(clip, toks, whole)
        if not sp:
            raise RuntimeError('%s: the %s words were not found in %s' % (name, kind, clip['name']))
        sp = reel_cut.refine(sp, clip)
        t0, t1 = reel_cut.seg_bounds(sp, clip['words'], i == 0, i == len(pieces) - 1)
        bounds.append((kind, clip, t0, t1))
    out = out_dir / (name + '.mp4')
    durs = reel_cut.render_joined([(c, a, b) for _, c, a, b in bounds], out)
    for (kind, clip, t0, t1), (t0f, dur) in zip(bounds, durs):
        offs[kind] = t
        for w in clip['words']:
            # 2026-12-23: the level map can move a piece's start past the transcript's start of its first word; the
            # word still belongs to the piece (and needs its caption) when more than 40 ms of it is inside.
            if w['end'] > t0f + 0.04 and w['start'] < t0f + dur - 0.04:
                words_out.append({'text': w['text'], 'start': round(t + max(w['start'], t0f) - t0f, 3),
                                  'end': round(t + min(w['end'], t0f + dur) - t0f, 3), 'piece': kind})
        t += dur
    sync_parts = [{'piece': kind, 'clip': clip['name'], 'src_t0': round(t0f, 4), 'out_t0': round(offs[kind], 4), 'dur': round(dur, 4)}
                  for (kind, clip, t0, t1), (t0f, dur) in zip(bounds, durs)]
    reel_cut.render_preview(out, out_dir / (name + '-preview.mp4'))
    (out_dir / (name + '.words.json')).write_text(json.dumps(words_out) + '\n')
    hook_end = offs.get('body') if 'body' in offs else None
    return {'name': name, 'spot': v['spot'], 'hook': v['hook'],
            'clips': {k: clips[v[k + '_clip']]['name'] for k in ('hook', 'body', 'cta') if v.get(k + '_clip') is not None},
            'has_cta': 'cta' in offs, 'cta_at': round(offs['cta'], 2) if 'cta' in offs else None,
            'hook_end': round(hook_end, 2) if hook_end else None, 'seconds': round(reel_cut.duration(out), 2),
            'file': 'versions_v2/%s.mp4' % name, 'preview': 'versions_v2/%s-preview.mp4' % name, 'words': 'versions_v2/%s.words.json' % name,
            'dropped': v.get('dropped', ''), 'source_clip': clips[v['hook_clip']]['name'], 'sync_parts': sync_parts}


def burn(day, n, v):
    import reel_burn
    folder = kc.day_dir(day) / ('reel-%s' % n)
    d = json.loads((folder / 'post.json').read_text())
    h = d['hooks'][v['hook'] - 1]
    words = json.loads((folder / v['words']).read_text())
    (folder / 'burned').mkdir(exist_ok=True)
    out = folder / 'burned' / (v['name'] + '.mp4')
    info = reel_burn.burn(folder / v['file'], words, h.get('text_box'), out, d.get('cta_text_box') if v['has_cta'] else None, v['cta_at'], v['hook_end'])
    v['burned'] = 'burned/%s.mp4' % v['name']
    v['burn'] = {k: info[k] for k in ('headline', 'cta_box', 'face_top_px', 'flags', 'title_until_s')}
    return v


def failure(e):
    if isinstance(e, subprocess.CalledProcessError):
        tail = [x for x in (e.stderr or '').strip().splitlines() if x.strip()][-2:]
        return 'ffmpeg failed: %s' % (' | '.join(tail) or 'exit %s' % e.returncode)
    return str(e)


def rel(p):
    try:
        return str(Path(p).resolve().relative_to(kc.PROJECT))
    except ValueError:
        return str(p)


def repost_pick():
    tool = TOOLS / 'winners.py'
    if not tool.exists():
        return None
    r = subprocess.run([sys.executable, str(tool), 'list', '--repost', '--n', '10'], capture_output=True, text=True, cwd=str(kc.PROJECT))
    min_w = int(kc.get('repost.min_width', 720))
    for line in r.stdout.splitlines():
        key = line.split()[0] if line.strip() else ''
        if not key or 'DUE' not in line or not re.match(r'^[A-Za-z0-9_.-]+$', key):
            continue
        f = kc.cache_dir() / 'winners' / 'video' / (key + '.mp4')
        if not f.exists():
            continue
        try:
            w = reel_cut.run([reel_cut.FP, '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width', '-of', 'csv=p=0', str(f)]).stdout.strip()
        except subprocess.CalledProcessError:
            continue
        if w.isdigit() and int(w) >= min_w:
            return key, rel(f)
    return None


def groups(day, out, post_day):
    import ramp
    rec = ramp.plan(post_day)
    bm = ramp.blocks()
    reels = [(n, d) for n, f, d, lines in reel_cut.scripts(day)]
    mains = [(n, d) for n, d in reels if not d.get('experiment')]
    exps = [(n, d) for n, d in reels if d.get('experiment')]
    cover = kc.get('look.cover_ms', 1500)

    def burned(n, d, spot):
        return sorted([v for v in d.get('versions_v2', []) if v.get('burned') and (spot is None or v.get('spot') == spot)], key=lambda v: v['hook'])

    out_groups, notes = [], []
    for b in rec['blocks']:
        blk = bm.get(b)
        if not blk:
            continue
        cap = min(4, len(blk['times']) or 4)
        if blk['script'] == 'experiment':
            if not exps:
                notes.append('block %d: no experiment script filmed %s' % (b, day))
                continue
            n, d = exps[0]
            vs = burned(n, d, 'experiment') or burned(n, d, blk['spot']) or burned(n, d, None)
            entry = {'block': b, 'script': 'experiment', 'spot': vs[0]['spot'] if vs else 'experiment', 'group': 'experiment-%d' % n}
        else:
            i = int(blk['script']) - 1 if str(blk['script']).isdigit() else -1
            if not 0 <= i < len(mains):
                notes.append('block %d: no script %s filmed %s' % (b, blk['script'], day))
                continue
            n, d = mains[i]
            vs = burned(n, d, blk['spot'])
            entry = {'block': b, 'script': str(blk['script']), 'spot': blk['spot'], 'group': 'script-%d-%s' % (n, blk['spot'])}
        files = []
        for v in vs:
            p = kc.day_dir(day) / ('reel-%d' % n) / v['burned']
            if p.exists():
                files.append(rel(p))
            else:
                notes.append('block %d: %s is missing' % (b, p.name))
        if not files:
            notes.append('block %d: nothing burned for %s' % (b, entry['group']))
            continue
        entry['files'] = files[:cap]
        entry['cover_ms'] = cover
        out_groups.append(entry)
    rp = repost_pick() if kc.get('repost.enabled', True) else None
    if rp:
        out_groups.append({'repost': rp[1], 'winner_key': rp[0]})
    kc.write_json(Path(out), out_groups)
    print('%s for %s (step %s, blocks %s): %s' % (out, post_day, rec.get('step'), rec.get('blocks'), ', '.join(
        ('block %d %s (%d)' % (g['block'], g['group'], len(g['files']))) if 'block' in g else 'repost %s' % g['winner_key'] for g in out_groups) or 'nothing'))
    for nte in notes:
        print('NOTE: ' + nte)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--date', required=True, help='the filming day')
    ap.add_argument('--post-date', help='the posting day (default: the day after --date)')
    ap.add_argument('--report', action='store_true')
    ap.add_argument('--burn', action='store_true')
    ap.add_argument('--groups')
    a = ap.parse_args()
    post_day = a.post_date or (date.fromisoformat(a.date) + timedelta(days=1)).isoformat()
    if a.groups:
        groups(a.date, a.groups, post_day)
        return
    cands = candidates(a.date)
    if not cands:
        print('no scripts for %s' % a.date)
        return
    clips = reel_cut.load_clips(a.date)
    if not clips:
        print('no clips yet for %s' % a.date)
        return
    rows, notes = spots(a.date, clips, classify(clips, cands), post_day)
    versions, problems = pair(rows)
    for r in rows:
        print('%-60s %-6s reel-%-2s hook %-4s spot %-10s f1 %s%s' % (r['name'][:60], r.get('label'), r.get('reel', '-'), r.get('hook') or '-',
                                                                  r.get('spot') or '-', r.get('f1', '-'), '  ONE TAKE' if r.get('one_take') else ''))
    for nte in notes:
        print('SPOTS: ' + nte)
    for p in problems:
        print('PROBLEM: ' + p)
    if a.report:
        return
    by_reel, made = {}, 0
    for v in versions:
        try:
            out = cut(a.date, clips, cands, v)
        except (RuntimeError, subprocess.CalledProcessError) as e:
            print('HELD: reel-%s %s hook %s: %s' % (v['reel'], v['spot'], v['hook'], failure(e)))
            continue
        if a.burn:
            try:
                out = burn(a.date, v['reel'], out)
            except (RuntimeError, OSError, subprocess.CalledProcessError) as e:
                print('HELD: reel-%s %s not burned: %s' % (v['reel'], out['name'], failure(e)))
        by_reel.setdefault(v['reel'], []).append(out)
        made += 1
        print('reel-%s %s: %.2f s, cta %s, %s' % (v['reel'], out['name'], out['seconds'], out['cta_at'], out.get('burned', 'not burned')))
    for n, vs in by_reel.items():
        pf = kc.day_dir(a.date) / ('reel-%s' % n) / 'post.json'
        d = json.loads(pf.read_text())
        keep = {(v.get('spot'), v['hook']): v for v in d.get('versions_v2', []) if 'name' in v}
        for v in vs:
            keep[(v['spot'], v['hook'])] = v
        d['versions_v2'] = sorted(keep.values(), key=lambda v: (str(v.get('spot')), v['hook']))
        d['takes_problems'] = problems
        kc.write_json(pf, d)
        reel_cut.record_pace(a.date, n, d, vs)
    print('%d versions cut%s' % (made, (' (%d problem(s))' % len(problems)) if problems else ''))


if __name__ == '__main__':
    main()
