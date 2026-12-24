#!/usr/bin/env python3
"""Check a draft against your voice rules before it goes anywhere.

  python3 tools/voice/voice_check.py FILE --channel reel|caption|dm|sms|email|long [--rules PATH] [--json]
  pbpaste | python3 tools/voice/voice_check.py --channel caption

Rules: your OS references/voice-rules.json (setup 02 writes it) laid over the kit's
templates/voice-rules.example.json, which is used alone until you have your own. Errors (em or en dashes,
your banned phrases, a hard limit for the channel) print with their line numbers and exit 1, so other tools
can use this as a gate. Warnings (AI tells, hype words, long sentences, swearing where the channel only warns)
exit 0. Once analyze.py has run, the stats compare the draft to your own numbers.
"""
import argparse
import bisect
import json
import re
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit_config as kc  # noqa: E402
import voice_ingest as vi  # noqa: E402

CHANNELS = ('reel', 'caption', 'dm', 'sms', 'email', 'long')
TEMPLATE = 'voice-rules.example.json'


def read_rules(p):
    try:
        data = json.loads(Path(p).read_text(encoding='utf-8-sig'))
    except ValueError as e:
        raise SystemExit('voice rules: %s is not valid JSON (%s)' % (p, e))
    if not isinstance(data, dict):
        raise SystemExit('voice rules: %s must hold one JSON object' % p)
    return data


def load_rules(explicit):
    kit_tpl = Path(__file__).resolve().parents[2] / 'templates' / TEMPLATE
    tpl = next((p for p in (kc.PROJECT / 'templates' / TEMPLATE, kit_tpl) if p.exists()), None)
    own = Path(explicit).expanduser() if explicit else kc.OS_ROOT / 'references' / 'voice-rules.json'
    if explicit and not own.exists():
        raise SystemExit('voice rules: no file at %s' % own)
    base = read_rules(tpl) if tpl else {}
    if not own.exists():
        if tpl is None:
            raise SystemExit('voice rules: no %s and no kit template' % own)
        return base, 'kit template (yours goes in %s)' % own
    rules = dict(base)
    for k, v in read_rules(own).items():
        if k == 'channels' and isinstance(v, dict):
            merged = {name: dict(conf or {}) for name, conf in (base.get('channels') or {}).items()}
            for name, conf in v.items():
                merged.setdefault(name, {}).update(conf or {})
            rules['channels'] = merged
        else:
            rules[k] = v
    return rules, str(own)


def compile_rule(rule, where):
    if not isinstance(rule, dict):
        raise SystemExit('voice rules: every entry in %s must be an object, not %r' % (where, rule))
    if rule.get('phrase'):
        words = vi.norm(str(rule['phrase'])).split()
        pat = r'(?<!\w)' + r'\s+'.join(re.escape(w).replace("'", "'?") for w in words) + r'(?!\w)'
    elif rule.get('pattern'):
        pat = str(rule['pattern'])
    else:
        raise SystemExit('voice rules: an entry in %s has no "phrase" or "pattern": %s' % (where, json.dumps(rule)[:120]))
    try:
        return re.compile(pat, re.I)
    except re.error as e:
        raise SystemExit('voice rules: bad pattern in %s (%s): %s' % (where, rule.get('name') or rule.get('phrase'), e))


def applies(rule, channel):
    chans = rule.get('channels') if isinstance(rule, dict) else None
    return not chans or channel in chans


def their_numbers(rules):
    st = {}
    p = vi.ANALYSIS / 'stats.json'
    if p.exists():
        try:
            d = json.loads(p.read_text(encoding='utf-8'))
        except ValueError:
            d = {}
        sw, k = d.get('sentence_words') or {}, d.get('per_1k') or {}
        st = {'sentence_median': sw.get('median'), 'sentence_p75': sw.get('p75'), 'question_share': d.get('question_share'),
              'you_per_1k': k.get('you'), 'i_per_1k': k.get('i')}
    for key, v in (rules.get('targets') or {}).items():
        if v is not None:
            st[key] = v
    return {key: v for key, v in st.items() if v is not None}


def words_per_min():
    try:
        return float(kc.get('scripts.script_words_per_min', 130) or 130)
    except (OSError, ValueError, TypeError):
        return 130.0


def check(text, channel, rules):
    t = vi.norm(text)
    starts = [0] + [m.end() for m in re.finditer('\n', t)]
    errors, warnings = [], []

    def add(level, rule, m=None, fix='', note='', message=''):
        item = {'rule': rule, 'line': None, 'match': '', 'context': '', 'fix': fix, 'note': note, 'message': message}
        if m is not None:
            a, b = m.start(), m.end()
            ls = t.rfind('\n', 0, a) + 1
            le = t.find('\n', b)
            le = len(t) if le < 0 else le
            item.update(line=bisect.bisect_right(starts, a), match=text[a:b],
                        context=text[max(ls, a - 30):min(le, b + 30)].strip())
        (errors if level == 'error' else warnings).append(item)

    if not t.strip():
        add('error', 'empty draft', message='the draft is empty')
    for where, level in (('errors', 'error'), ('warnings', 'warn')):
        for rule in rules.get(where) or []:
            if applies(rule, channel):
                rx = compile_rule(rule, where)
                for m in rx.finditer(t):
                    if m.end() > m.start():
                        add(level, rule.get('name') or rule.get('phrase') or where, m, rule.get('fix', ''))
    for rule in rules.get('banned_phrases') or []:
        if not applies(rule, channel):
            continue
        rx = compile_rule(rule, 'banned_phrases')
        note = ', '.join(x for x in (rule.get('date', ''), '"%s"' % rule['said'] if rule.get('said') else '') if x)
        level = 'warn' if str(rule.get('level', 'error')).startswith('warn') else 'error'
        for m in rx.finditer(t):
            if m.end() > m.start():
                add(level, 'banned phrase', m, rule.get('instead', ''), note)
    conf = (rules.get('channels') or {}).get(channel) or {}
    swear = str(conf.get('profanity', 'warn'))
    if swear in ('warn', 'error') and rules.get('profanity'):
        rx = compile_rule({'pattern': rules['profanity'], 'name': 'profanity'}, 'profanity')
        for m in rx.finditer(t):
            if m.end() > m.start():
                add(swear, 'profanity (%s for %s)' % (swear, channel), m)
    words = vi.WORD.findall(t.lower())
    n_words, n_chars = len(words), len(text.strip())
    over = 'error' if conf.get('over_limit') == 'error' else 'warn'
    for key, val, unit in (('max_words', n_words, 'words'), ('max_chars', n_chars, 'characters')):
        lim = conf.get(key)
        if lim and val > lim:
            add(over, 'length', message='%s is %d %s; the limit is %d' % (channel, val, unit, lim))
    if conf.get('min_words') and n_words < conf['min_words']:
        add('warn', 'length', message='%s is %d words; at least %d expected' % (channel, n_words, conf['min_words']))

    sents = []
    for i, ln in enumerate(t.split('\n'), 1):
        if ln.lstrip().startswith('#'):
            continue
        for s in vi.sentences(ln):
            k = len(vi.tokens(s))
            if k:
                sents.append((k, i, s))
    mine = their_numbers(rules)
    stats = {'words': n_words, 'characters': n_chars, 'sentences': len(sents), 'exclamations': t.count('!')}
    if sents:
        lens = [k for k, _, _ in sents]
        longest = max(sents, key=lambda x: x[0])
        q = sum(1 for _, _, s in sents if s.rstrip('"\')]').endswith('?'))
        stats.update(median_sentence=statistics.median(lens), longest_sentence=longest[0], longest_line=longest[1],
                     questions=q, question_pct=round(q * 100.0 / len(sents)),
                     you_per_1k=round(sum(1 for w in words if w == 'you') * 1000.0 / max(n_words, 1)),
                     i_per_1k=round(sum(1 for w in words if w == 'i') * 1000.0 / max(n_words, 1)))
        limit = mine.get('sentence_p75') or conf.get('sentence_median_max')
        if limit and len(sents) >= 3 and stats['median_sentence'] > limit:
            why = ('3 in 4 of your own are %s words or fewer' % limit) if mine.get('sentence_p75') else \
                  ('the %s limit is %s' % (channel, limit))
            add('warn', 'long sentences', message='sentences run long: median %s words; %s' % (stats['median_sentence'], why))
        qs = mine.get('question_share')
        if qs and qs >= 0.1 and len(sents) >= 6 and q == 0 and channel in ('reel', 'long', 'dm', 'email'):
            add('warn', 'no questions', message='no questions; about %d%% of your sentences are questions' % round(qs * 100))
    if channel in ('reel', 'long'):
        stats['seconds_at_pace'] = int(round(n_words * 60.0 / words_per_min()))
    sig = rules.get('signature') or {}
    found = [p for p in sig.get('phrases') or [] if p and compile_rule({'phrase': p}, 'signature').search(t)]
    above = sig.get('warn_above', 3)
    if above is not None and len(found) > above:
        add('warn', 'signature phrases', message='%d of your signature phrases in one draft; more than %d can read like an '
                                                 'impression of you' % (len(found), above))
    return {'ok': not errors, 'channel': channel, 'errors': errors, 'warnings': warnings, 'stats': stats,
            'yours': mine, 'signature_found': found}


def show(res, rules_from):
    print('RULES   %s' % rules_from)
    for e in res['errors']:
        print('ERROR   ' + describe(e, [e['line']] if e['line'] else []))
    groups, order = {}, []
    for w in res['warnings']:
        key = (w['rule'], w['match'].lower(), w['message'])
        if key not in groups:
            groups[key] = (w, [])
            order.append(key)
        if w['line']:
            groups[key][1].append(w['line'])
    for key in order:
        w, lines = groups[key]
        print('WARN    ' + describe(w, sorted(set(lines))))
    s, y = res['stats'], res['yours']

    def vs(val, key, unit=''):
        return '%g%s' % (val, unit) + (' (yours %g)' % round(y[key], 1) if key in y else '')

    if s.get('sentences'):
        parts = ['words %d' % s['words'], 'sentences %d' % s['sentences'],
                 'median %s' % vs(s['median_sentence'], 'sentence_median', ' words'),
                 'longest %d (line %d)' % (s['longest_sentence'], s['longest_line']),
                 'questions %d (%d%%%s)' % (s['questions'], s['question_pct'],
                                            ', yours %d%%' % round(y['question_share'] * 100) if 'question_share' in y else ''),
                 "'you' %s" % vs(s['you_per_1k'], 'you_per_1k', '/1k'), "'i' %s" % vs(s['i_per_1k'], 'i_per_1k', '/1k'),
                 'exclamations %d' % s['exclamations']]
        if 'seconds_at_pace' in s:
            parts.append('about %d s read aloud' % s['seconds_at_pace'])
        print('STATS   ' + ' | '.join(parts))
    print('VOICE   signature phrases: %s' % (', '.join(res['signature_found']) or 'none'))
    ne, nw = len(res['errors']), len(res['warnings'])
    print('RESULT  %d error%s, %d warning%s: %s' % (ne, '' if ne == 1 else 's', nw, '' if nw == 1 else 's',
                                                   'fix the errors above' if ne else 'passes'))


def describe(item, lines):
    where = ('line %s: ' % ', '.join(map(str, lines))) if lines else ''
    if item['message']:
        return where + item['message']
    out = '%s%s "%s"' % (where, item['rule'], item['match'])
    if item['context'] and item['context'] != item['match']:
        out += ' in "%s"' % item['context']
    if item['note']:
        out += ' (%s)' % item['note']
    if item['fix']:
        out += '  fix: %s' % item['fix']
    return out


def read_input(path):
    if path and path != '-':
        p = Path(path).expanduser()
        if not p.exists():
            raise SystemExit('no file at %s' % p)
        return vi.read_text(p)
    raw = sys.stdin.buffer.read()
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        text = raw.decode('cp1252', 'replace')
    return text.replace('\r\n', '\n').replace('\r', '\n')


def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(errors='replace')
    ap = argparse.ArgumentParser(description='Check a draft against your voice rules (exit 1 on any error).')
    ap.add_argument('file', nargs='?', help='the draft (reads stdin when left out or -)')
    ap.add_argument('--channel', default='reel', help='reel, caption, dm, sms, email or long (default reel)')
    ap.add_argument('--rules', help='a rules file to use instead of references/voice-rules.json')
    ap.add_argument('--json', action='store_true', help='print the result as JSON')
    a = ap.parse_args()
    rules, rules_from = load_rules(a.rules)
    known = list(CHANNELS) + [c for c in (rules.get('channels') or {}) if c not in CHANNELS]
    if a.channel not in known:
        raise SystemExit('unknown channel %r; use one of: %s' % (a.channel, ', '.join(known)))
    res = check(read_input(a.file), a.channel, rules)
    if a.json:
        res['rules'] = rules_from
        print(json.dumps(res, indent=1, ensure_ascii=False))
    else:
        show(res, rules_from)
    sys.exit(0 if res['ok'] else 1)


if __name__ == '__main__':
    main()
