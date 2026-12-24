#!/usr/bin/env python3
"""Made-up transcripts in several formats become a corpus, an analysis and a working voice check.

  python3 tests/test_voice.py      (from the repo root; works in a temp folder)
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
VOICE = KIT / 'reels' / 'tools' / 'voice'
FAILS = []

VTT = """WEBVTT

00:00:01.000 --> 00:00:06.500
Wrenna Halvorsen: Okay, so before anything else, how did the long run go on Sunday?

00:00:07.000 --> 00:00:15.000
Teodor Lindqvist: Honestly not great. I had to walk twice and my knees were sore by the end.

00:00:15.500 --> 00:00:31.000
Wrenna Halvorsen: Okay, here's what nobody tells you. Your knees are almost never the problem in week three. It's the pace. You went out like you were late for a train.
"""
SRT = """1
00:00:02,000 --> 00:00:09,000
Wrenna Halvorsen: Alright, quick wins first. Who ran this week?

2
00:00:10,000 --> 00:00:16,000
Marisol Okonkwo: I did my first run without a walk break!

3
00:00:16,500 --> 00:00:33,000
Wrenna Halvorsen: Let's go! Here's the thing, the walk breaks got you there. You didn't skip them, you outgrew them.
"""
PLAIN = ("Okay, so this week I want to talk about shoes. Here's what nobody tells you: the best shoe is the one that doesn't hurt. "
         "Nobody is fast in week one. Walk breaks are a strategy, not a failure. Here's the thing about beginners, you don't have a "
         "fitness problem, you have a patience problem.\n")
LABELED = "Wrenna Halvorsen: Nobody is fast in week one, I promise.\nBastian Ferreira-Lund: Even me?\nWrenna Halvorsen: Even you. Here's the thing, slow is the plan.\n"


def check(ok, what):
    print('%s %s' % ('PASS' if ok else 'FAIL', what))
    if not ok:
        FAILS.append(what)


def docx(path, paragraphs):
    body = ''.join('<w:p><w:r><w:t>%s</w:t></w:r></w:p>' % p for p in paragraphs)
    xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document '
           'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>%s</w:body></w:document>' % body)
    with zipfile.ZipFile(str(path), 'w') as z:
        z.writestr('[Content_Types].xml', '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        z.writestr('word/document.xml', xml)


def main():
    tmp = Path(tempfile.mkdtemp(prefix='reels-os-voice-'))
    try:
        recs = tmp / 'voice-data' / 'recordings'
        (recs / 'calls').mkdir(parents=True)
        (recs / 'calls' / 'call.vtt').write_text(VTT)
        (recs / 'calls' / 'group.srt').write_text(SRT)
        (recs / 'memo.txt').write_text(PLAIN)
        (recs / 'chat.txt').write_text(LABELED)
        docx(recs / 'episode.docx', ['Wrenna Halvorsen: Nobody is fast in week one.', 'Wrenna Halvorsen: Walk breaks are a strategy.'])
        shutil.copy(str(KIT / 'reels' / 'templates' / 'config.example.json'), str(tmp / 'config.json'))
        env = dict(os.environ, REELS_PROJECT=str(tmp), REELS_OS_ROOT=str(tmp))

        def run(tool, *args, stdin=None):
            return subprocess.run([sys.executable, str(VOICE / tool)] + list(args), env=env, capture_output=True, text=True, input=stdin)

        r = run('voice_ingest.py', 'scan')
        check(r.returncode == 0 and 'Wrenna Halvorsen' in r.stdout and 'Teodor Lindqvist' in r.stdout, 'scan lists the speakers in every file')
        r = run('voice_ingest.py', 'build', '--me', 'Wrenna Halvorsen')
        corpus = tmp / 'voice-data' / 'corpus'
        check(r.returncode == 0 and (corpus / 'me_turns.jsonl').exists(), 'build writes the corpus')
        mine = (corpus / 'me_turns.jsonl').read_text() if (corpus / 'me_turns.jsonl').exists() else ''
        others = (corpus / 'others.txt').read_text() if (corpus / 'others.txt').exists() else ''
        check('late for a train' in mine and 'outgrew them' in mine and 'patience problem' in mine, 'their words from vtt, srt and plain text are in')
        check('knees were sore' not in mine and 'knees were sore' in others, 'other speakers stay out of their corpus')
        r = run('analyze.py')
        check(r.returncode == 0 and (tmp / 'voice-data' / 'analysis' / 'stats.json').exists(), 'analyze writes the stats')
        r = run('recurring.py', '5', '2')
        check(r.returncode == 0, 'recurring runs')
        r = run('voice_check.py', '--channel', 'reel', stdin='Nobody is fast in week one. Slow is the plan.\n')
        check(r.returncode == 0, 'a clean draft passes the voice check')
        r = run('voice_check.py', '--channel', 'reel', stdin='Here is the plan \u2014 and it works.\n')
        check(r.returncode == 1, 'a draft with an em dash fails the voice check')
    finally:
        shutil.rmtree(str(tmp), ignore_errors=True)
    if FAILS:
        print('%d FAILED' % len(FAILS))
        sys.exit(1)
    print('ALL PASS')


if __name__ == '__main__':
    main()
