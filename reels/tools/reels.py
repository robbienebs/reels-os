#!/usr/bin/env python3
"""Scripts: start a filming day's scripts, check them, record the hook audit and the creator's OK, render the
teleprompter text (workflows/scripts.md, workflows/hook-audit.md).

  python3 tools/reels.py new --date D          make posts/<D>/reel-N for the scripts the ramp needs (D = filming day)
  python3 tools/reels.py check posts/<D>/reel-1 [...]   hooks, audience call-outs, hook and text line length, levers, takes, voice
  python3 tools/reels.py show posts/<D>/reel-1 [--for-audit]   the script as plain text (for the creator, or the reviewer)
  python3 tools/reels.py audit posts/<D>/reel-1 --file VERDICT.json   record the fresh reviewer's hook audit
  python3 tools/reels.py approve posts/<D>/reel-1 --words "<their exact words>"   record the creator's OK on these words
  python3 tools/reels.py render posts/<D>/reel-1        write script.md; teleprompter.txt and .html only once every gate is met
  python3 tools/reels.py uploaded posts/<D>/reel-1 --url URL    after the script is in your teleprompter app
  python3 tools/reels.py status [--date D]     the day's scripts, what each still needs, and what to film
  python3 tools/reels.py recent [--days 14]    recent topics and winners used, for the rotation

You film on day D and the reels post on D+1, so `new --date D` fixes the ramp for D+1 first (tools/ramp.py).
A script reaches the teleprompter only when, on its current words, the check passed, a fresh reviewer audited the hooks
and the creator OK'd it (scripts.need_ok). Any edit to a hook, the body or the CTA needs all three again.
"""
import argparse
import datetime
import hashlib
import html
import json
import re
import statistics
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit_config as kc  # noqa: E402
import ramp  # noqa: E402

VOICE_CHECK = kc.TOOLS / 'voice' / 'voice_check.py'
DASHES = re.compile('[\u2013\u2014]')
GENERIC_BANNED = [
    (re.compile(r"this one'?s for you|this is for you", re.I), "'this is for you'"),
    (re.compile(r"\bhere'?s why\b", re.I), "'here's why'"),
    (re.compile(r"\b(number one|#1|no\.? ?1|biggest) sign\b", re.I), "'the number one sign'"),
    (re.compile(r"\bwatch this\b|^\s*listen\b", re.I), "an empty call-out"),
    (re.compile(r"\b(stop|quit) (saying|doing|calling|believing|repeating) this\b", re.I), "a vague 'stop ... this'"),
    (re.compile(r"\bthis\s*[.?!,]*\s*$", re.I), "a line ending on a vague 'this'"),
    (re.compile(r"\b(say|talk about|said) something (taboo|controversial|unpopular)\b", re.I), "naming a taboo without saying it"),
]


def words(text):
    return len((text or '').split())


def word_rx(ws):
    forms = set()
    for w in ws:
        w = (w or '').strip()
        if not w:
            continue
        forms.add(w)
        head, _, last = w.rpartition(' ')
        if len(last) > 3 and last.lower().endswith('s'):
            forms.add((head + ' ' if head else '') + last[:-1])
    return re.compile(r'\b(' + '|'.join(re.escape(w) for w in sorted(forms, key=len, reverse=True)) + r')', re.I) if forms else None


def phrase_hit(phrase, text):
    return re.search(r'(?<![A-Za-z0-9])' + re.escape(phrase) + r'(?![A-Za-z0-9])', text or '', re.I)


def load(folder):
    return json.loads((Path(folder) / 'post.json').read_text())


def save(folder, data):
    (Path(folder) / 'post.json').write_text(json.dumps(data, indent=2, ensure_ascii=False) + '\n')


def script_hash(d):
    """The words that get filmed or shown. Any change here needs a new check, hook audit and OK."""
    blob = json.dumps({'hooks': [[h.get('say', ''), h.get('text_box', '')] for h in d.get('hooks', [])],
                       'body': list(d.get('body', [])), 'cta': d.get('cta') or '', 'cta_text_box': d.get('cta_text_box') or ''},
                      sort_keys=True, ensure_ascii=True)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def needs_ok(d):
    """scripts.need_ok: all (every script waits for the creator) or new (a proven re-script made only of their own
    words skips it, unless the hook audit on these words flagged it)."""
    if kc.get('scripts.need_ok', 'all') != 'new':
        return True
    a = d.get('hook_audit') or {}
    if a.get('script_hash') == script_hash(d) and not a.get('passed'):
        return True
    w = d.get('winner') or {}
    return not (w.get('how') == 'rescript' and not d.get('new_lines'))


def gates(d):
    """What still stands between these words and the teleprompter, as (key, text). Empty means they can go."""
    h = script_hash(d)
    left = []
    c = d.get('checks') or {}
    if not (c.get('passed') and c.get('script_hash') == h):
        left.append(('check', 'reels.py check has not passed on these words'))
    a = d.get('hook_audit') or {}
    if a.get('script_hash') != h:
        left.append(('audit', 'no hook audit on these words (workflows/hook-audit.md)'))
    ok = d.get('creator_ok') or {}
    if needs_ok(d) and not (ok.get('words') and ok.get('script_hash') == h):
        left.append(('ok', 'no OK from the creator on these words (reels.py approve)'))
    return left


def in_teleprompter(d):
    tp = d.get('teleprompter') or {}
    return bool(tp.get('verified')) and tp.get('script_hash', script_hash(d)) == script_hash(d)


def version_text(d, h):
    parts = [h.get('say', ''), '']
    parts += [t + '\n' for t in d.get('body', [])]
    if d.get('cta'):
        parts.append(d['cta'])
    return '\n'.join(parts) + '\n'


def all_text(d):
    parts = []
    for h in d.get('hooks', []):
        parts += [h.get('say', ''), h.get('text_box', '')]
    parts += list(d.get('body', [])) + [d.get('cta') or '', d.get('cta_text_box') or '']
    return '\n'.join(parts)


def pace(kind):
    p = kc.posts_dir() / 'reels-pace.json'
    entries = json.loads(p.read_text()) if p.exists() else []
    rates = [e['wpm'] for e in entries if e.get('kind') == kind and e.get('wpm')][-12:] or [e['wpm'] for e in entries if e.get('wpm')][-12:]
    return statistics.median(rates) if rates else float(kc.get('scripts.script_words_per_min', 130))


def est_seconds(d):
    hooks = d.get('hooks', [])
    first = words(hooks[0].get('say')) if hooks else 0
    rest = sum(words(t) for t in d.get('body', [])) + (words(d['cta']) if d.get('cta') else 0)
    return round((first + rest) * 60.0 / pace(d.get('kind')))


def length_range(d):
    if d.get('length_s'):
        return tuple(d['length_s'])
    if d.get('experiment'):
        return tuple(kc.get('scripts.experiment_seconds', [60, 90]))
    return tuple(kc.get('scripts.main_seconds', [60, 75]))


def check(folder):
    d = load(folder)
    problems, notes = [], []
    hooks = d.get('hooks', [])
    need = d.get('hooks_needed') or int(kc.get('hooks.per_script', 4))
    if len(hooks) != need:
        problems.append('%d hooks, need %d' % (len(hooks), need))
    say_rx = word_rx(kc.get('audience.say_words', []) + kc.get('audience.text_words', []))
    text_rx = word_rx(kc.get('audience.text_words', []))
    callout = kc.get('audience.callout_required', True)
    if callout and not text_rx:
        problems.append('audience.text_words is empty in config.json: set the words your audience calls itself (setup 03)')
    lo_w, hi_w = kc.get('hooks.text_words', [2, 6])
    filler = re.compile(r'^\s*(' + '|'.join(re.escape(w) for w in kc.get('hooks.text_filler_start', [])) + r')\b', re.I) \
        if kc.get('hooks.text_filler_start') else None
    hook_banned = [p for p in kc.get('hooks.banned', []) if p]
    never = [p for p in kc.get('scripts.banned_phrases', []) if p]
    levers = kc.get('hooks.levers', [])
    say_max = int(kc.get('hooks.say_max', 20) or 0)
    for i, h in enumerate(hooks, 1):
        orig = h.get('original')
        if callout and say_rx and not orig and not say_rx.search(h.get('say', '')):
            problems.append('hook %d: the spoken line does not name your audience (audience.say_words or text_words)' % i)
        tb = h.get('text_box', '')
        if callout and text_rx and not orig and not text_rx.search(tb):
            problems.append('hook %d: the text line does not name your audience (audience.text_words)' % i)
        n = words(tb)
        if not orig and (n < lo_w or n > hi_w):
            problems.append('hook %d: text line is %d words, use %d to %d (do more with less)' % (i, n, lo_w, hi_w))
        lead = filler.match(tb) if filler else None
        if lead and not orig:
            notes.append('hook %d: try the text line without "%s" at the front' % (i, lead.group(1)))
        if tb.strip().lower() == h.get('say', '').strip().lower():
            problems.append('hook %d: the text line repeats the spoken line; make it say something different' % i)
        n_say = words(h.get('say', ''))
        if say_max and not orig and n_say > say_max:
            problems.append('hook %d: the spoken line is %d words; less is more, %d at most (hooks.say_max)' % (i, n_say, say_max))
        if not orig:
            for layer in ('say', 'text_box'):
                txt = h.get(layer, '')
                for rx, what in GENERIC_BANNED:
                    if rx.search(txt):
                        problems.append('hook %d: %s uses %s; hooks open a curiosity gap instead' % (i, layer, what))
                for p in hook_banned:
                    if phrase_hit(p, txt):
                        problems.append('hook %d: %s uses a banned hook phrase ("%s")' % (i, layer, p))
        if levers and h.get('lever') not in levers:
            problems.append('hook %d: lever must be one of %s' % (i, ', '.join(levers)))
    lv = [h.get('lever') for h in hooks]
    if levers and len(set(lv)) < len(lv) and len(lv) <= len(levers):
        problems.append('the %d hooks must test %d different levers' % (len(lv), len(lv)))
    if not d.get('body'):
        problems.append('no body')
    limit = int(kc.get('scripts.max_take_words', 22))
    for i, t in enumerate(d.get('body', []), 1):
        if words(t) > limit:
            problems.append('body line %d is %d words; split it (max %d)' % (i, words(t), limit))
    if d.get('cta'):
        lo_c, hi_c = kc.get('cta.text_words', [6, 7])
        ctb = d.get('cta_text_box') or ''
        if not (lo_c <= words(ctb) <= hi_c):
            problems.append('cta_text_box must be %d to %d words; it shows in the same box while the CTA is said' % (lo_c, hi_c))
    lo, hi = length_range(d)
    secs = est_seconds(d)
    if not (lo <= secs <= hi):
        problems.append('about %d s at your measured pace; this script should run %d to %d s' % (secs, lo, hi))
    if not d.get('sources'):
        problems.append('no sources: every story, line and number needs one (a transcript, a past reel, your brain dump)')
    everything = all_text(d)
    for p in never:
        if phrase_hit(p, everything):
            problems.append('uses a never-say phrase ("%s", scripts.banned_phrases)' % p)
    if DASHES.search(everything):
        problems.append('em or en dash in the script')
    vc_out = ''
    if VOICE_CHECK.exists():
        outs = []
        for i, h in enumerate(hooks, 1):
            vc = subprocess.run([sys.executable, str(VOICE_CHECK), '--channel', 'reel'], input=version_text(d, h),
                                capture_output=True, text=True)
            out = (vc.stdout + vc.stderr).strip().replace(str(kc.PROJECT), '<project>').replace(str(kc.OS_ROOT), '<os>')
            outs.append('version %d: %s' % (i, out))
            if vc.returncode != 0:
                problems.append('voice check, version %d: %s' % (i, ' | '.join(out.splitlines()[:6])))
        vc_out = '\n'.join(outs)
    d['est_seconds'] = secs
    d['checks'] = {'at': kc.now().isoformat(timespec='seconds'), 'passed': not problems, 'problems': problems,
                   'notes': notes, 'voice_check': vc_out.splitlines(), 'script_hash': script_hash(d)}
    save(folder, d)
    print('%s: %s (about %d s)' % (Path(folder).name, 'PASS' if not problems else 'FAIL', secs))
    for p in problems:
        print('  - ' + p)
    for n_ in notes:
        print('  note: ' + n_)
    return 0 if not problems else 1


def script_md(d):
    out = ['# %s' % d.get('title', ''), '',
           '%s, about %s s.%s' % ('Experiment script' if d.get('experiment') else 'Main script', d.get('est_seconds', '?'),
                                   (' Topic: %s.' % d['topic']) if d.get('topic') else ''), '']
    for i, h in enumerate(d.get('hooks', []), 1):
        out += ['**Hook %d (%s)**' % (i, h.get('lever', '')), 'Say: ' + h.get('say', ''), 'Text line: ' + h.get('text_box', ''), '']
    out += ['**Body** (one take)', '']
    for t in d.get('body', []):
        out += [t, '']
    if d.get('cta'):
        out += ['**CTA**', d['cta'], 'Text line: ' + (d.get('cta_text_box') or ''), '']
    if d.get('why'):
        out += ['Why: ' + d['why'], '']
    return '\n'.join(out)


def teleprompter_blocks(d):
    hooks = d.get('hooks', [])
    body = list(d.get('body', []))
    cta = [d['cta']] if d.get('cta') else []
    if kc.get('scripts.teleprompter_order', 'compact') == 'filming':
        out = []
        for i, h in enumerate(hooks, 1):
            out += [('HOOK %d' % i, [h.get('say', '')]), ('BODY (version %d, one take)' % i, body)]
            if cta:
                out.append(('CTA (version %d)' % i, cta))
        return out
    out = [('HOOK %d' % i, [h.get('say', '')]) for i, h in enumerate(hooks, 1)]
    out.append(('BODY (one take, after each hook)', body))
    if cta:
        out.append(('CTA', cta))
    return out


def teleprompter_html(d):
    def p(text, bold=False):
        t = html.escape(text, quote=False)
        return '<p><strong>%s</strong></p>' % t if bold else '<p>%s</p>' % t
    gap = '<p><br></p>'
    parts = []
    for label, lines in teleprompter_blocks(d):
        parts += [p(label, True), gap]
        for t in lines:
            parts += [p(t), gap]
        parts += [p('---'), gap]
    return ''.join(parts)


def teleprompter_plain(d):
    out = []
    for label, lines in teleprompter_blocks(d):
        out += [label, '']
        for t in lines:
            out += [t, '']
        out += ['---', '']
    return '\n'.join(out).strip().rstrip('-').strip() + '\n'


def show(folder, for_audit=False):
    """The script as plain text, the way the creator reads it in the chat. --for-audit prints only the words."""
    d = load(folder)
    out = [d.get('title', '')]
    for i, h in enumerate(d.get('hooks', []), 1):
        out += ['', 'Hook %d' % i, 'Say: ' + h.get('say', ''), 'Text: ' + h.get('text_box', '')]
        if for_audit and h.get('original'):
            out.append('(their own hook from a past winner, word for word: grade it, but the wording stays)')
    out += ['', 'Body'] + list(d.get('body', []))
    if d.get('cta'):
        out += ['', 'CTA', d['cta'], 'Text: ' + (d.get('cta_text_box') or '')]
    if not for_audit:
        a = d.get('hook_audit') or {}
        if a:
            stale = '' if a.get('script_hash') == script_hash(d) else ' (on earlier words)'
            out += ['', 'Hook audit: %s%s' % ('passed' if a.get('passed') else 'flagged', stale)]
            for r in a.get('hooks', []):
                if r.get('verdict') == 'fail':
                    out.append('Hook %s: %s' % (r.get('n'), '; '.join(r.get('problems') or [])))
    print('\n'.join(out))


def audit(folder, file):
    """Record the fresh reviewer's verdict (workflows/hook-audit.md) against these words."""
    d = load(folder)
    v = json.loads(Path(file).read_text())
    rows = v.get('hooks') or []
    if len(rows) != len(d.get('hooks', [])):
        raise SystemExit('the audit grades %d hooks; the script has %d' % (len(rows), len(d.get('hooks', []))))
    if any(r.get('verdict') not in ('pass', 'fail') for r in rows):
        raise SystemExit('every hook needs "verdict": "pass" or "fail"')
    entry = {'at': kc.now().isoformat(timespec='seconds'), 'by': v.get('by') or 'fresh reviewer, workflows/hook-audit.md',
             'script_hash': script_hash(d), 'passed': all(r['verdict'] == 'pass' for r in rows), 'hooks': rows,
             'summary': v.get('summary', '')}
    d['hook_audit'] = entry
    d.setdefault('hook_audit_rounds', []).append(entry)
    if entry['passed'] and needs_ok(d) and d.get('status') in ('draft', 'scripted', 'held'):
        d['status'] = 'awaiting ok'
    save(folder, d)
    print('%s: hook audit %s' % (Path(folder).name, 'PASS' if entry['passed'] else 'FAIL'))
    for r in rows:
        if r['verdict'] == 'fail':
            print('  - hook %s: %s' % (r.get('n'), '; '.join(r.get('problems') or [])))
    return 0 if entry['passed'] else 1


def approve(folder, said):
    """The creator's OK, in their exact words, on the words they were shown. Only after the check and the hook audit."""
    d = load(folder)
    h = script_hash(d)
    c = d.get('checks') or {}
    if not (c.get('passed') and c.get('script_hash') == h):
        raise SystemExit('reels.py check has not passed on these words: check them before showing the creator')
    a = d.get('hook_audit') or {}
    if a.get('script_hash') != h:
        raise SystemExit('no hook audit on these words: run it (workflows/hook-audit.md) before showing the creator')
    d['creator_ok'] = {'words': said, 'at': kc.now().isoformat(timespec='seconds'), 'script_hash': h,
                       'audit_passed': bool(a.get('passed'))}
    if d.get('status') in ('draft', 'scripted', 'held', 'awaiting ok'):
        d['status'] = 'approved'
    save(folder, d)
    print('%s: OK recorded (%s)' % (Path(folder).name, said))


def render(folder):
    folder = Path(folder)
    d = load(folder)
    (folder / 'script.md').write_text(script_md(d))
    print(folder / 'script.md')
    left = gates(d)
    if left:
        for name in ('teleprompter.html', 'teleprompter.txt'):
            if (folder / name).exists():
                (folder / name).unlink()
        print('teleprompter text not written: ' + '; '.join(t for _, t in left))
        return 1
    (folder / 'teleprompter.html').write_text(teleprompter_html(d))
    (folder / 'teleprompter.txt').write_text(teleprompter_plain(d))
    print(folder / 'teleprompter.txt')
    return 0


def uploaded(folder, url, verified):
    d = load(folder)
    left = gates(d)
    if left:
        raise SystemExit('not recorded, these words cannot be in the teleprompter yet: ' + '; '.join(t for _, t in left))
    t = d.setdefault('teleprompter', {})
    t.update({'uploaded': kc.now().isoformat(timespec='seconds'), 'url': url, 'verified': verified,
              'app': kc.get('scripts.teleprompter', 'none'), 'script_hash': script_hash(d)})
    if verified and d.get('status') in ('draft', 'scripted', 'awaiting ok', 'approved'):
        d['status'] = 'in teleprompter'
    save(folder, d)
    print(json.dumps(t))


def skeleton(n, script, experiment):
    hooks = int(kc.get('hooks.per_script', 4))
    d = {'reel': n, 'script': script, 'kind': 'experiment' if experiment else 'main', 'experiment': bool(experiment),
         'status': 'draft', 'created': kc.now().isoformat(timespec='seconds'), 'title': '', 'topic': '', 'pain_point': '', 'why': '',
         'hooks': [{'say': '', 'text_box': '', 'lever': '', 'modeled_on': '', 'original': False} for _ in range(hooks)],
         'hooks_needed': hooks, 'body': [],
         'cta': None if experiment else (kc.get('cta.say') or None),
         'cta_text_box': None if experiment else (kc.get('cta.text_box') or None),
         'sources': [], 'winner': None, 'brain_dump': None, 'teleprompter': {}, 'versions_v2': []}
    if experiment:
        d['length_s'] = list(kc.get('scripts.experiment_seconds', [60, 90]))
    return d


def new(day):
    post_day = (datetime.date.fromisoformat(day) + datetime.timedelta(days=1)).isoformat()
    rec = ramp.plan(post_day)
    need = ramp.scripts_needed(post_day)
    made, n = [], 0
    for i in range(1, need['main'] + 1):
        n += 1
        made.append((n, str(i), False))
    if need['experiment']:
        n += 1
        made.append((n, 'experiment', True))
    if not made:
        print('nothing to film on %s (the ramp has no blocks for %s)' % (day, post_day))
        return
    for n, script, exp in made:
        folder = kc.day_dir(day) / ('reel-%d' % n)
        if (folder / 'post.json').exists():
            print('exists: %s' % folder)
            continue
        folder.mkdir(parents=True, exist_ok=True)
        save(folder, skeleton(n, script, exp))
        print(folder)
    print('posting %s: step %d, %d reels, blocks %s' % (post_day, rec['step'], rec['reels'], rec['blocks']))


def status(day):
    post_day = (datetime.date.fromisoformat(day) + datetime.timedelta(days=1)).isoformat()
    for f in sorted(kc.day_dir(day).glob('reel-*/post.json')):
        d = json.loads(f.read_text())
        h = script_hash(d)
        ck = d.get('checks') or {}
        au = d.get('hook_audit') or {}
        ok = d.get('creator_ok') or {}
        ck_s = '-' if not ck else ('pass' if ck.get('passed') else 'FAIL') + ('' if ck.get('script_hash') == h else ' old')
        au_s = '-' if not au else ('pass' if au.get('passed') else 'FAIL') + ('' if au.get('script_hash') == h else ' old')
        ok_s = 'yes' if ok.get('script_hash') == h else ('old' if ok else ('no' if needs_ok(d) else 'n/a'))
        print('%s: %-16s checks %-8s audit %-8s ok %-3s teleprompter %-3s %s%s' % (
            f.parent.name, d.get('status', '-'), ck_s, au_s, ok_s, 'yes' if in_teleprompter(d) else 'no',
            d.get('title', ''), ' (experiment)' if d.get('experiment') else ''))
        left = gates(d)
        if left and not in_teleprompter(d):
            print('        before the teleprompter: ' + '; '.join(t for _, t in left))
    rec, items = ramp.film(post_day)
    for i in items:
        print('film for %s: script %s at %s, %d hooks (block %d)' % (post_day, i['script'], i['spot'], i['hooks'], i['block']))


def recent(days):
    today = kc.now().date()
    rows = []
    for p in sorted(kc.posts_dir().glob('*/reel-*/post.json')):
        try:
            day = datetime.date.fromisoformat(p.parent.parent.name)
        except ValueError:
            continue
        if (today - day).days > days:
            continue
        d = json.loads(p.read_text())
        win = (d.get('winner') or {}).get('key')
        rows.append('%s %s  %-28s %s%s' % (day, p.parent.name, d.get('topic', ''), d.get('title', ''),
                                          '  (winner %s)' % win if win else ''))
    print('\n'.join(rows) if rows else 'no scripts in the last %d days' % days)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('new')
    s.add_argument('--date', default=None)
    s = sub.add_parser('check')
    s.add_argument('folders', nargs='+')
    s = sub.add_parser('show')
    s.add_argument('folders', nargs='+')
    s.add_argument('--for-audit', action='store_true')
    s = sub.add_parser('audit')
    s.add_argument('folder')
    s.add_argument('--file', required=True)
    s = sub.add_parser('approve')
    s.add_argument('folder')
    s.add_argument('--words', required=True)
    s = sub.add_parser('render')
    s.add_argument('folders', nargs='+')
    s = sub.add_parser('uploaded')
    s.add_argument('folder')
    s.add_argument('--url', default='')
    s.add_argument('--unverified', action='store_true')
    s = sub.add_parser('status')
    s.add_argument('--date', default=None)
    s = sub.add_parser('recent')
    s.add_argument('--days', type=int, default=14)
    a = ap.parse_args()
    if a.cmd == 'new':
        new(a.date or kc.today())
    elif a.cmd == 'check':
        sys.exit(max(check(f) for f in a.folders))
    elif a.cmd == 'show':
        for i, f in enumerate(a.folders):
            if i:
                print('\n' + '=' * 20 + '\n')
            show(f, a.for_audit)
    elif a.cmd == 'audit':
        sys.exit(audit(a.folder, a.file))
    elif a.cmd == 'approve':
        approve(a.folder, a.words)
    elif a.cmd == 'render':
        sys.exit(max(render(f) for f in a.folders))
    elif a.cmd == 'uploaded':
        uploaded(a.folder, a.url, not a.unverified)
    elif a.cmd == 'status':
        status(a.date or kc.today())
    else:
        recent(a.days)


if __name__ == '__main__':
    main()
