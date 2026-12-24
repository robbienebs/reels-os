#!/usr/bin/env python3
"""Numbers and passages from your voice corpus (run voice_ingest.py build first).

  python3 tools/voice/analyze.py [--min N]

Writes voice-data/analysis/:
  stats.txt, stats.json    sentence and turn length, share of questions, filler and marker words per 1,000 words,
                           yours against the other speakers' baseline (voice_check.py compares drafts to stats.json)
  distinctive_ngrams.tsv   2 to 5 word phrases you use more than the other speakers do (log-odds z); with no
                           baseline, your most frequent phrases, leaving out the ones made only of common words
  frequent_ngrams.tsv      your most frequent 2 to 5 word phrases
  openers.tsv              how you start sentences and turns, how you end turns, your short questions, and the
                           first sentences of each solo source (your own reels, memos, solo episodes)
  kwic_stories.txt  kwic_beliefs.txt  kwic_analogies.txt  kwic_sayings.txt
                           your passages around generic markers ("I remember", "I believe", "it's like", ...)

--min N is the fewest uses a phrase needs to be listed (the default grows with the corpus, never under 3).
Other people's words are only counted here, never written out.
"""
import argparse
import csv
import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit_config as kc  # noqa: E402,F401
import voice_ingest as vi  # noqa: E402

SIZES = (2, 3, 4, 5)
RATE = {2: 5.0, 3: 2.5, 4: 1.6, 5: 1.6}
BASELINE_MIN = 2000
SMOOTH = 0.5

MARKERS = [
    ('um / uh', r'\b(?:um+|uh+|erm+|hmm+)\b'),
    ('like', r'\blike\b'),
    ('you know', r'\byou know\b'),
    ('i mean', r'\bi mean\b'),
    ('kind of / sort of', r'\b(?:kind|sort) of\b'),
    ('basically', r'\bbasically\b'),
    ('literally', r'\bliterally\b'),
    ('actually', r'\bactually\b'),
    ('honestly', r'\bhonestly\b'),
    ('obviously', r'\bobviously\b'),
    ('really', r'\breally\b'),
    ('just', r'\bjust\b'),
    ('so', r'\bso\b'),
    ('okay', r'\b(?:okay|ok)\b'),
    ('yeah', r'\b(?:yeah|yep|yup)\b'),
    ('right?', r'\bright\?'),
    ('pretty', r'\bpretty\b'),
    ('super', r'\bsuper\b'),
    ('totally', r'\btotally\b'),
    ('definitely', r'\bdefinitely\b'),
    ('absolutely', r'\babsolutely\b'),
    ('exactly', r'\bexactly\b'),
    ('for sure', r'\bfor sure\b'),
    ('100 percent', r'\b(?:100|a hundred|one hundred) percent\b|\b100%'),
    ('at the end of the day', r'\bat the end of the day\b'),
    ('the thing is', r'\bthe thing is\b'),
    ("here's the thing", r"\bhere'?s the thing\b"),
    ('the truth is', r'\bthe truth is\b'),
    ('to be honest', r'\bto be (?:honest|fair)\b'),
    ('i think', r'\bi think\b'),
    ('i feel like', r'\bi feel like\b'),
    ('i believe', r'\bi believe\b'),
    ('i guess', r'\bi guess\b'),
    ('does that make sense', r'\b(?:does that make sense|make sense\?|you know what i mean)'),
    ('and stuff / or whatever', r'\b(?:and stuff|or whatever|and all that|or something)\b'),
    ('anyway', r'\banyways?\b'),
    ('guys / folks / everyone', r"\b(?:guys|folks|everyone|everybody|y'?all)\b"),
    ('dude / man / bro', r'\b(?:dude|bro|man)\b'),
    ('swearing', r'\b(?:fuck\w*|motherfuck\w*|shit\w*|bullshit|damn\w*|goddamn\w*|hell|ass|asshole\w*|bitch\w*|crap)\b'),
    ('i', r'\bi\b'),
    ('you', r'\byou\b'),
    ('we', r'\bwe\b'),
    ('my', r'\bmy\b'),
    ('your', r'\byour\b'),
]

KWIC = {
    'stories': (r"\b(?:i remember|i'll never forget|i will never forget|there was a time|one time (?:i|we|when|my)|"
                r"when i was|back when|back in (?:the day|college|school|high school|\d{4})|the first time (?:i|we)|"
                r"the last time (?:i|we)|(?:a few|two|three|five|ten|many) years ago|years ago|growing up|when i first|"
                r"i used to|true story|funny story|let me tell you (?:a story|about)|story time|i had a client|"
                r"one of my clients|a client of mine|someone asked me|i was talking to|last (?:week|month|year) i|"
                r"yesterday i|this morning i|my (?:mom|dad|mother|father|wife|husband|partner|girlfriend|boyfriend|son|"
                r"daughter|kids?|brother|sister|grandma|grandmother|grandpa|grandfather|best friend|friend|coach|boss))\b"),
    'beliefs': (r"\b(?:i believe|i truly believe|i really believe|the truth is|the reality is|here'?s the thing|"
                r"the thing is|the problem is|the key is|the secret is|what i tell (?:people|everyone|my clients|clients)|"
                r"i always tell|i always say|my philosophy|the way i see it|what i'?ve learned|what i'?ve found|"
                r"i'?ve learned that|most people|people think|everyone thinks|nobody tells you|no one talks about|"
                r"the biggest mistake|the number one (?:thing|mistake|reason|rule)|the most important|the goal is|"
                r"the point is|it'?s not about|you don'?t need|stop (?:doing|trying|thinking)|the best way to|"
                r"i'?m convinced|i'?m a big believer|non[- ]negotiable)\b"),
    'analogies': (r"\b(?:it'?s like|it'?s kind of like|it'?s almost like|it'?s just like|think of it like|"
                  r"think about it like|think of it as|imagine|picture this|same thing (?:as|with)|the same way|"
                  r"kind of like when|it'?s no different than|it'?s the same as|analogy|metaphor)\b"),
    'sayings': (r"\b(?:i always say|like i always say|as i always say|i like to say|what i say is|i say this all the time|"
                r"i tell people all the time|my motto|my mantra|there'?s a (?:saying|quote|phrase)|as they say|"
                r"the saying goes|someone once said|somebody once said|(?:somebody|someone) told me|write this down|"
                r"remember this)\b"),
}


def per_k(rx, text, total):
    return round(len(re.findall(rx, text)) * 1000.0 / max(total, 1), 2)


def pick(vals, q):
    return vals[min(len(vals) - 1, int(len(vals) * q))] if vals else None


def spread(vals):
    vals = sorted(vals)
    if not vals:
        return None
    return {'median': pick(vals, 0.5), 'p75': pick(vals, 0.75), 'p90': pick(vals, 0.9), 'max': vals[-1]}


def snip(text, a, b, before, after):
    s, e = max(0, a - before), min(len(text), b + after)
    if s > 0:
        s = text.rfind(' ', 0, s) + 1
    if e < len(text):
        sp = text.find(' ', e)
        e = len(text) if sp < 0 else sp
    return ('...' if s else '') + text[s:e].strip() + ('...' if e < len(text) else '')


def kwic(turns, rx, cap=3000):
    pat, out = re.compile(rx, re.I), []
    for t in turns:
        text = vi.norm(t['text'])
        m = pat.search(text)
        if m:
            out.append('[%s] %s' % (vi.where(t), snip(text, m.start(), m.end(), 200, 500)))
            if len(out) >= cap:
                break
    return out


def is_question(s):
    return s.rstrip('"\')]').endswith('?')


def conversation_share():
    p = vi.CORPUS / 'sources.csv'
    if not p.exists():
        return None, 0
    me = other = n = 0
    with p.open(encoding='utf-8') as f:
        for row in csv.DictReader(f):
            m, o = int(row.get('me_words') or 0), int(row.get('other_words') or 0)
            if row.get('labeled') == 'yes' and m and o:
                me, other, n = me + m, other + o, n + 1
    return (round(me * 100.0 / (me + other), 1) if me + other else None), n


def main():
    ap = argparse.ArgumentParser(description='Numbers and passages from your voice corpus.')
    ap.add_argument('--min', type=int, default=0, help='fewest uses a phrase needs (default grows with the corpus)')
    a = ap.parse_args()
    turns = vi.load_turns()
    if not turns:
        raise SystemExit('The corpus has none of your words. Run voice_ingest.py scan, then build --me "Your label".')
    others = vi.load_others()
    out = vi.ANALYSIS
    out.mkdir(parents=True, exist_ok=True)
    me_low = vi.norm('\n'.join(t['text'] for t in turns)).lower()
    ot_low = vi.norm(others).lower()
    me_words, ot_words = len(vi.WORD.findall(me_low)), len(vi.WORD.findall(ot_low))

    by_src = defaultdict(list)
    for t in turns:
        by_src[t['source']].append(t)
    punct = set()
    for src, ts in by_src.items():
        w = sum(t['words'] for t in ts)
        marks = sum(len(re.findall(r'[.?!]+', t['text'])) for t in ts)
        if w and marks * 100 >= 2.5 * w:
            punct.add(src)
    sents = [s for t in turns if t['source'] in punct for s in vi.sentences(t['text'])]
    slen = [n for n in (len(vi.tokens(s)) for s in sents) if n]
    qshare = round(sum(1 for s in sents if is_question(s)) / float(len(sents)), 3) if sents else None
    conv = [t['words'] for t in turns if not t['solo']]
    solo_n = sum(1 for t in turns if t['solo'])
    sw, tw = spread(slen), spread(conv)
    share, share_n = conversation_share()
    by_fmt, by_year = Counter(), Counter()
    for t in turns:
        by_fmt[t['format']] += t['words']
        by_year[(t['date'] or '????')[:4]] += t['words']
    have_base = ot_words >= BASELINE_MIN

    lines = ['your words %s | other speakers %s | sources %d | conversation turns %s | solo passages %s' % (
        vi.comma(me_words), vi.comma(ot_words), len(by_src), vi.comma(len(conv)), vi.comma(solo_n))]
    if sw:
        lines.append('sentence words: median %d, p75 %d, p90 %d (from %d of %d sources%s)' % (
            sw['median'], sw['p75'], sw['p90'], len(punct), len(by_src),
            '; the rest have too little punctuation to split' if len(punct) < len(by_src) else ''))
    else:
        lines.append('sentence words: not measured (no source has enough punctuation; auto captions often have none)')
    lines.append('turn words in conversations: median %d, p75 %d, p90 %d, max %d' % (
        tw['median'], tw['p75'], tw['p90'], tw['max']) if tw else 'turn words: no conversations in the corpus')
    lines.append('questions: %s of your sentences' % ('%.1f%%' % (qshare * 100) if qshare is not None else 'not measured'))
    if share is not None:
        lines.append('your share of the talking in conversations: %.1f%% (%d sources)' % (share, share_n))
    lines.append('words by format: ' + ', '.join('%s %s' % (k, vi.comma(v)) for k, v in by_fmt.most_common()))
    lines.append('words by year: ' + ', '.join('%s %s' % (k, vi.comma(v)) for k, v in sorted(by_year.items())))
    lines.append('')
    lines.append('marker | you per 1k words' + (' | others per 1k words' if have_base else ''))
    per_1k, base_1k = {}, {}
    for name, rx in MARKERS:
        per_1k[name] = per_k(rx, me_low, me_words)
        if have_base:
            base_1k[name] = per_k(rx, ot_low, ot_words)
            lines.append('%s | %s | %s' % (name, per_1k[name], base_1k[name]))
        else:
            lines.append('%s | %s' % (name, per_1k[name]))
    lines.append('')
    if not have_base:
        lines.append('no baseline: other speakers have %s words (%s needed), so there is nothing to compare against.'
                     % (vi.comma(ot_words), vi.comma(BASELINE_MIN)))
    lines.append('Many transcription tools drop um, uh and swear words, so those counts are floors.')
    (out / 'stats.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    stats = {'built': vi.stamp(), 'words': me_words, 'baseline_words': ot_words,
             'sources': len(by_src), 'sentence_sources': len(punct), 'sentences': len(slen),
             'conversation_turns': len(conv), 'solo_passages': solo_n, 'sentence_words': sw, 'turn_words': tw,
             'question_share': qshare, 'conversation_share_pct': share, 'per_1k': per_1k, 'baseline_per_1k': base_1k}
    (out / 'stats.json').write_text(json.dumps(stats, indent=1) + '\n', encoding='utf-8')

    me_sents = [w for w in (vi.tokens(s) for t in turns for s in vi.sentences(t['text'])) if w]
    rc, rtotal = {}, {}
    for n in SIZES:
        c = Counter()
        for w in me_sents:
            for i in range(len(w) - n + 1):
                c[' '.join(w[i:i + n])] += 1
        floor = a.min or max(3, int(round(me_words * RATE[n] / 1e6)))
        rc[n] = Counter({g: v for g, v in c.items() if v >= floor})
        rtotal[n] = sum(max(0, len(w) - n + 1) for w in me_sents)
    oc, ototal = {n: Counter() for n in SIZES}, {n: 0 for n in SIZES}
    if have_base:
        for line in others.split('\n'):
            for s in vi.sentences(line):
                w = vi.tokens(s)
                for n in SIZES:
                    if len(w) < n:
                        continue
                    ototal[n] += len(w) - n + 1
                    cand, hit = rc[n], oc[n]
                    for i in range(len(w) - n + 1):
                        g = ' '.join(w[i:i + n])
                        if g in cand:
                            hit[g] += 1
    with (out / 'distinctive_ngrams.tsv').open('w', encoding='utf-8') as f:
        if have_base:
            rows = []
            for n in SIZES:
                rn, on = max(rtotal[n], 1), max(ototal[n], 1)
                for g, y in rc[n].items():
                    yo = oc[n].get(g, 0)
                    d = math.log((y + SMOOTH) / (rn - y + SMOOTH)) - math.log((yo + SMOOTH) / (on - yo + SMOOTH))
                    z = d / math.sqrt(1.0 / (y + SMOOTH) + 1.0 / (yo + SMOOTH))
                    if z > 0:
                        rows.append((round(z, 2), n, y, round(y * 1e5 / rn, 1), yo, round(yo * 1e5 / on, 1), g))
            rows.sort(key=lambda r: (-r[0], r[6]))
            f.write('z\tn\tyour_count\tyour_per_100k\tbaseline_count\tbaseline_per_100k\tngram\n')
            for r in rows[:3000]:
                f.write('\t'.join(map(str, r)) + '\n')
        else:
            f.write('# no comparison baseline (other speakers: %s words), so this is plain frequency, leaving out '
                    'phrases made only of common words\n' % vi.comma(ot_words))
            f.write('n\tyour_count\tyour_per_100k\tngram\n')
            rows = sorted(((n, y, round(y * 1e5 / max(rtotal[n], 1), 1), g) for n in SIZES for g, y in rc[n].items()
                           if any(w not in vi.STOP for w in g.split())), key=lambda r: (-r[1], r[3]))
            for r in rows[:3000]:
                f.write('\t'.join(map(str, r)) + '\n')
    with (out / 'frequent_ngrams.tsv').open('w', encoding='utf-8') as f:
        for n in SIZES:
            f.write('## %d-word phrases\n' % n)
            for g, c in rc[n].most_common(400 if n < 4 else 300):
                f.write('%d\t%s\n' % (c, g))

    starters, openers, closers, shortq, firsts, seen = Counter(), Counter(), Counter(), Counter(), [], set()
    for t in turns:
        ss = vi.sentences(t['text'])
        for s in ss:
            w = vi.tokens(s)
            for k in (1, 2, 3):
                if len(w) >= k:
                    starters[' '.join(w[:k])] += 1
            if is_question(s) and 2 <= len(w) <= 14:
                shortq[' '.join(w)] += 1
        if not t['solo']:
            w = vi.tokens(t['text'])
            if w:
                openers[' '.join(w[:3])] += 1
                closers[' '.join(w[-4:])] += 1
        elif t['source'] not in seen:
            seen.add(t['source'])
            words = (' '.join(ss[:2]) if ss else t['text']).split()
            firsts.append('%s\t%s\t%s' % (t['date'], t['source'], ' '.join(words[:40]) + (' ...' if len(words) > 40 else '')))
    with (out / 'openers.tsv').open('w', encoding='utf-8') as f:
        for title, c, k in (('sentence starters (first 1 to 3 words)', starters, 300),
                            ('turn openers (first 3 words of a turn in a conversation)', openers, 200),
                            ('turn closers (last 4 words of a turn in a conversation)', closers, 200),
                            ('short questions (2 to 14 words)', shortq, 400)):
            f.write('## %s\n' % title)
            for g, v in c.most_common(k):
                f.write('%d\t%s\n' % (v, g))
        f.write('## first sentences of each solo source (your own reels, memos, solo episodes)\n')
        f.write('\n'.join(firsts) + ('\n' if firsts else ''))

    for name, rx in KWIC.items():
        hits = kwic(turns, rx)
        (out / ('kwic_%s.txt' % name)).write_text('\n\n'.join(hits) + ('\n' if hits else ''), encoding='utf-8')
    print('\n'.join(lines[:5]))
    print('wrote %s: stats.txt, stats.json, distinctive_ngrams.tsv, frequent_ngrams.tsv, openers.tsv, kwic_*.txt' % out)
    print('Next: python3 tools/voice/recurring.py, then excerpts.py stories|beliefs|topics|openers')


if __name__ == '__main__':
    main()
