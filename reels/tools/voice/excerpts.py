#!/usr/bin/env python3
"""Passages of yours to read, by type, from the voice corpus.

  python3 tools/voice/excerpts.py stories|beliefs|analogies|sayings|topics|openers [SINCE] [--since YYYY-MM-DD]
  python3 tools/voice/excerpts.py search "PATTERN" [--since YYYY-MM-DD]
      options: --min-words N (turns shorter than this are skipped)   --limit N (stop after N passages)

  stories    "I remember", "the first time", "when I was" ... in turns of 60 words or more
  beliefs    "I believe", "the truth is", "what I tell people" ...
  analogies  "it's like", "imagine", "think of it like" ...
  sayings    "I always say", "my motto", "as they say" ...
  topics     "today we're talking about", "in this video" ... (2 a source at most)
  openers    the first sentences of each solo source (your own reels and memos): hooks you really used
  search     any regular expression, matched without case

Writes voice-data/analysis/excerpts_<type>.txt, oldest first, one passage a turn, near repeats left out.
"""
import argparse
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit_config as kc  # noqa: E402,F401
import voice_ingest as vi  # noqa: E402
from analyze import KWIC, snip  # noqa: E402

STORIES = (r"\b(?:i remember|i'?ll never forget|i will never forget|there was a time|one time (?:i|we|when|my)|"
           r"when i was (?:a|an|in|on|at|younger|little|growing|working|starting|first)|back when i|"
           r"the first time (?:i|we)|the last time (?:i|we)|(?:a few|two|three|five|ten|many) years ago|growing up|"
           r"when i first|true story|funny story|let me tell you (?:a story|about)|story time|i had a client|"
           r"one of my clients|a client of mine)\b")
TOPICS = (r"\b(?:today (?:we'?re|i'?m|i want to|we are|i am) (?:going to |gonna )?(?:talk|be talking|cover|dive|"
          r"get into|break down)|today'?s topic|the topic (?:of|for) today|topic of the day|"
          r"in (?:this|today'?s) (?:video|episode|call|session|podcast|reel)|"
          r"what we'?re (?:talking about|covering) today|(?:i want to|let'?s|we'?re going to) talk about|"
          r"the theme (?:of|for) (?:today|this week))")
PATTERNS = {'stories': STORIES, 'beliefs': KWIC['beliefs'], 'analogies': KWIC['analogies'], 'sayings': KWIC['sayings'],
            'topics': TOPICS}
DATE = re.compile(r'^\d{4}-\d{2}(?:-\d{2})?$')


def main():
    ap = argparse.ArgumentParser(description='Passages of yours to read, by type.')
    ap.add_argument('kind', choices=sorted(PATTERNS) + ['openers', 'search'])
    ap.add_argument('arg', nargs='?', help='SINCE date (YYYY-MM-DD), or the pattern for search')
    ap.add_argument('--since', default='')
    ap.add_argument('--min-words', type=int, default=None)
    ap.add_argument('--limit', type=int, default=0)
    a = ap.parse_args()
    since, rx = a.since, None
    if a.kind == 'search':
        if not a.arg:
            raise SystemExit('search needs a pattern, for example: excerpts.py search "sleep|bedtime"')
        try:
            rx = re.compile(a.arg, re.I)
        except re.error as e:
            raise SystemExit('bad pattern: %s' % e)
    elif a.arg:
        if not DATE.match(a.arg):
            raise SystemExit('the second argument is a date like 2026-01-31 (or use search "PATTERN")')
        since = since or a.arg
    if since and not DATE.match(since):
        raise SystemExit('--since takes a date like 2026-01-31')
    if a.kind not in ('search', 'openers'):
        rx = re.compile(PATTERNS[a.kind], re.I)
    min_words = a.min_words if a.min_words is not None else (60 if a.kind == 'stories' else 0)
    turns = vi.load_turns()
    out, seen, per_src, undated = [], set(), Counter(), 0
    for t in turns:
        if since:
            if not t['date']:
                undated += 1
                continue
            if t['date'] < since:
                continue
        text = vi.norm(t['text'])
        head = '[%s]' % vi.where(t)
        if a.kind == 'openers':
            if not t['solo'] or t['source'] in per_src:
                continue
            per_src[t['source']] += 1
            ss = vi.sentences(text)
            out.append('%s %s' % (head, ' '.join(ss[:2]) if ss else text[:300]))
        else:
            if t['words'] < min_words or (a.kind == 'topics' and per_src[t['source']] >= 2):
                continue
            m = rx.search(text)
            if not m:
                continue
            passage = snip(text, m.start(), m.end(), 120, 700)
            key = ' '.join(vi.tokens(passage)[6:18])
            if key in seen:
                continue
            seen.add(key)
            per_src[t['source']] += 1
            out.append('%s %s' % (head, passage))
        if a.limit and len(out) >= a.limit:
            break
    vi.ANALYSIS.mkdir(parents=True, exist_ok=True)
    path = vi.ANALYSIS / ('excerpts_%s.txt' % a.kind)
    path.write_text('\n\n'.join(out) + ('\n' if out else ''), encoding='utf-8')
    print('%d %s passages%s -> %s' % (len(out), a.kind, ' since %s' % since if since else '', path))
    if undated:
        print('%d undated turns left out by --since' % undated)


if __name__ == '__main__':
    main()
