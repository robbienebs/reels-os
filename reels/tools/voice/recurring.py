#!/usr/bin/env python3
"""Talking points you repeat across different sources: the same run of your words in several calls, reels or episodes.

  python3 tools/voice/recurring.py [N] [MIN_SOURCES]      defaults: 8 words, 3 sources

Finds every N-word run of yours that shows up in at least MIN_SOURCES different files, joins overlapping runs into
one talking point, and writes voice-data/analysis/recurring_N.txt, most sources first, each with its longest wording,
the files it came from and the passage around it. Runs made mostly of common words are left out.
On a small corpus try: recurring.py 6 2
"""
import argparse
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit_config as kc  # noqa: E402,F401
import voice_ingest as vi  # noqa: E402


def spans(text):
    t = vi.norm(text)
    return t, [(m.group(0).lower(), m.start(), m.end()) for m in vi.WORD.finditer(t)]


def snip(text, a, b, before=250, after=400):
    s, e = max(0, a - before), min(len(text), b + after)
    if s > 0:
        s = text.rfind(' ', 0, s) + 1
    if e < len(text):
        sp = text.find(' ', e)
        e = len(text) if sp < 0 else sp
    return ('...' if s else '') + text[s:e].strip() + ('...' if e < len(text) else '')


def main():
    ap = argparse.ArgumentParser(description='Talking points you repeat across different sources.')
    ap.add_argument('n', nargs='?', type=int, default=8, help='words in a run (default 8)')
    ap.add_argument('min_sources', nargs='?', type=int, default=3, help='different files it must appear in (default 3)')
    a = ap.parse_args()
    n = max(3, a.n)
    turns = vi.load_turns()
    sources = {t['source'] for t in turns}
    if len(sources) < 2:
        raise SystemExit('recurring.py needs your words from at least 2 files; the corpus has %d.' % len(sources))
    need, note = max(2, a.min_sources), ''
    if need > len(sources):
        need, note = len(sources), ' (asked for %d, but there are only %d sources)' % (a.min_sources, len(sources))
    texts, toks = [], []
    for t in turns:
        text, sp = spans(t['text'])
        texts.append(text)
        toks.append(sp)
    per_src = defaultdict(set)
    for t, sp in zip(turns, toks):
        w = [x[0] for x in sp]
        grams = per_src[t['source']]
        for i in range(len(w) - n + 1):
            grams.add(' '.join(w[i:i + n]))
    df = Counter()
    for grams in per_src.values():
        df.update(grams)
    del per_src
    content = max(2, n // 3)
    hot = {g for g, c in df.items() if c >= need and sum(1 for w in g.split() if w not in vi.STOP) >= content}
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    occ = []
    for ti, sp in enumerate(toks):
        w = [x[0] for x in sp]
        i = 0
        while i <= len(w) - n:
            g = ' '.join(w[i:i + n])
            if g not in hot:
                i += 1
                continue
            j = i
            while j + 1 <= len(w) - n and ' '.join(w[j + 1:j + 1 + n]) in hot:
                j += 1
                ra, rb = find(' '.join(w[j:j + n])), find(g)
                if ra != rb:
                    parent[ra] = rb
            find(g)
            occ.append((g, ti, sp[i][1], sp[j + n - 1][2]))
            i = j + n
    clusters = defaultdict(list)
    for g, ti, s, e in occ:
        clusters[find(g)].append((ti, s, e))
    ranked = []
    for items in clusters.values():
        srcs = {turns[ti]['source'] for ti, _, _ in items}
        if len(srcs) >= need:
            ranked.append((len(srcs), len(items), max(items, key=lambda x: x[2] - x[1]), items, srcs))
    ranked.sort(key=lambda r: (-r[0], -(r[2][2] - r[2][1])))
    vi.ANALYSIS.mkdir(parents=True, exist_ok=True)
    path = vi.ANALYSIS / ('recurring_%d.txt' % n)
    with path.open('w', encoding='utf-8') as f:
        f.write('# %d talking points: %d-word runs of yours in %d or more different sources%s\n\n' % (len(ranked), n, need, note))
        for nsrc, nuse, (ti, s, e), items, srcs in ranked:
            dates = sorted(turns[i]['date'] for i, _, _ in items if turns[i]['date'])
            when = '%s to %s' % (dates[0], dates[-1]) if dates else 'undated'
            f.write('### %d sources, %d uses | %s\n' % (nsrc, nuse, when))
            f.write('PHRASE: %s\n' % texts[ti][s:e])
            f.write('SOURCES: %s%s\n' % (', '.join(sorted(srcs)[:6]), ' ...' if len(srcs) > 6 else ''))
            f.write('CONTEXT [%s]: %s\n\n' % (vi.where(turns[ti]), snip(texts[ti], s, e)))
    print('%d recurring talking points (%d-word runs in %d+ sources) -> %s' % (len(ranked), n, need, path))
    if not ranked:
        print('Nothing repeats word for word at this length. Try: python3 tools/voice/recurring.py 6 2')


if __name__ == '__main__':
    main()
