#!/usr/bin/env python3
"""The edit chain on synthetic clips: macOS speech one word at a time (so every word's timing is known), test video,
and cached word files, so no transcription is bought. The clips carry no ffmpeg tag (bitexact), because
intake skips renders. Clips go through intake, the cut, the look and the groups.

  python3 tests/test_edit.py                    (macOS, ffmpeg on PATH; FFMPEG=/path FFPROBE=/path to use others)

Covers separate takes, a restart-phrase false start, a reworded call to action, whole versions in one clip with a
retake, versions with no call to action, and the groups for ramp steps 1 and 3. Works in a temp folder (about 1 GB
while it runs) and deletes it after.
"""
import array
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
FF = os.environ.get('FFMPEG') or shutil.which('ffmpeg') or 'ffmpeg'
FP = os.environ.get('FFPROBE') or shutil.which('ffprobe') or 'ffprobe'
SR = 48000
FAILS = []

R1 = {'reel': 1, 'script': '1', 'kind': 'main', 'title': 'Sour espresso',
      'hooks': [{'say': 'Why does your home espresso taste so sour?', 'text_box': 'Sour espresso fixed', 'lever': 'question'},
                {'say': 'Most home baristas grind way too coarse.', 'text_box': 'The grind mistake', 'lever': 'contrarian'},
                {'say': 'I wasted a year of beans before I learned this.', 'text_box': 'A year of wasted beans', 'lever': 'confession'},
                {'say': 'Your machine is not the problem, your timing is.', 'text_box': 'Not your machine', 'lever': 'insider'}],
      'body': ['Sour shots mean the water ran through too fast.', 'So grind a little finer and aim for thirty seconds.',
               'Weigh the beans every single time.', 'Then taste it and adjust one thing at a time.'],
      'cta': 'If you want my full dial in guide, it is linked in my bio.', 'cta_text_box': 'Free dial in guide in bio',
      'sources': ['made up for this test']}
R2 = {'reel': 2, 'script': 'experiment', 'kind': 'experiment', 'experiment': True, 'title': 'Water first',
      'hooks': [{'say': 'Here is the cheapest upgrade for better coffee.', 'text_box': 'Cheapest coffee upgrade', 'lever': 'promise'},
                {'say': 'Nobody talks about the water in your cup.', 'text_box': 'The water nobody checks', 'lever': 'insider'},
                {'say': 'My coffee got better the day I changed one thing.', 'text_box': 'One change, better coffee', 'lever': 'story'},
                {'say': 'Stop buying beans until you fix this first.', 'text_box': 'Fix this before beans', 'lever': 'contrarian'}],
      'body': ['Coffee is almost all water.', 'Hard tap water makes every cup taste flat and bitter.',
               'Try filtered water for one week.', 'You will taste the difference on the first morning.'],
      'cta': None, 'sources': ['made up for this test']}


def check(ok, what):
    print('%s %s' % ('PASS' if ok else 'FAIL', what))
    if not ok:
        FAILS.append(what)


def word_pcm(w, cache):
    key = re.sub(r"[^a-z0-9']", '', w.lower())
    f = cache / (key.replace("'", '_') + '.wav')
    if not f.exists():
        aiff = cache / 'tmp.aiff'
        subprocess.run(['say', '-o', str(aiff), key], check=True)
        subprocess.run([FF, '-v', 'error', '-y', '-i', str(aiff), '-ac', '1', '-ar', str(SR), '-c:a', 'pcm_s16le', str(f)], check=True)
    with wave.open(str(f)) as wf:
        a = array.array('h')
        a.frombytes(wf.readframes(wf.getnframes()))
    th = (max(abs(x) for x in a) or 1) * 0.03
    i0 = next(i for i, x in enumerate(a) if abs(x) > th)
    i1 = len(a) - next(i for i, x in enumerate(reversed(a)) if abs(x) > th)
    return a[i0:i1]


def clip(t, day, name, parts, created, hue):
    cache = t / 'gen'
    cache.mkdir(exist_ok=True)
    pcm, words = array.array('h', [0] * int(0.7 * SR)), []
    for text, gap in parts:
        toks = text.split()
        for i, w in enumerate(toks):
            a = word_pcm(w, cache)
            start = len(pcm) / float(SR)
            pcm.extend(a)
            words.append({'text': w, 'start': round(start, 3), 'end': round(len(pcm) / float(SR), 3), 'type': 'word', 'logprob': 0.0})
            g = (0.22 if w.endswith(',') else (0.42 if w[-1] in '.?!' else 0.07)) if i < len(toks) - 1 else (gap or 0.07)
            pcm.extend([0] * int(g * SR))
    pcm.extend([0] * int(0.9 * SR))
    wav = cache / 'clip.wav'
    with wave.open(str(wav), 'wb') as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())
    dur = len(pcm) / float(SR)
    out = t / 'downloads' / name
    subprocess.run([FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=size=1080x1920:rate=30000/1001', '-i', str(wav),
                    '-f', 'lavfi', '-i', 'anoisesrc=color=pink:amplitude=0.002:sample_rate=48000',
                    '-filter_complex', '[0:v]hue=h=%d,format=yuv420p[v];[1:a][2:a]amix=inputs=2:duration=first:normalize=0[a]' % hue,
                    '-map', '[v]', '-map', '[a]', '-t', '%.3f' % dur, '-c:v', 'libx264', '-preset', 'ultrafast', '-b:v', '3M',
                    '-c:a', 'aac', '-b:a', '192k', '-fflags', '+bitexact', '-flags:v', '+bitexact', '-flags:a', '+bitexact',
                    '-metadata', 'creation_time=%s' % created, str(out)], check=True)
    full = []
    for i, w in enumerate(words):
        full.append(w)
        if i + 1 < len(words):
            full.append({'text': ' ', 'start': w['end'], 'end': words[i + 1]['start'], 'type': 'spacing', 'logprob': 0.0})
    raw = t / 'posts' / day / 'reels-raw'
    raw.mkdir(parents=True, exist_ok=True)
    (raw / (Path(name).stem + '.words.json')).write_text(json.dumps({
        'language_code': 'en', 'text': ' '.join(w['text'] for w in words), 'words': full, 'audio_duration_secs': round(dur, 3)}))


def dur(p):
    return float(subprocess.run([FP, '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(p)],
                                capture_output=True, text=True).stdout)


def first_frame_mean(p):
    r = subprocess.run([FF, '-v', 'error', '-i', str(p), '-frames:v', '1', '-vf', 'scale=64:-2,format=gray', '-f', 'rawvideo', '-'],
                       capture_output=True)
    return sum(r.stdout) / float(len(r.stdout) or 1)


def main():
    if sys.platform != 'darwin':
        print('SKIP: needs macOS (say, Apple Vision)')
        return
    tmp = Path(tempfile.mkdtemp(prefix='reels-os-edit-'))
    try:
        shutil.copytree(str(KIT / 'reels' / 'tools'), str(tmp / 'tools'), ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copytree(str(KIT / 'reels' / 'assets'), str(tmp / 'assets'))
        (tmp / 'downloads').mkdir()
        day = datetime.date.today().isoformat()
        post_day = (datetime.date.today() + datetime.timedelta(days=1)).isoformat()
        cfg = json.loads((KIT / 'reels' / 'templates' / 'config.example.json').read_text())
        cfg['video'].update({'ffmpeg': FF, 'ffprobe': FP})
        cfg['intake'].update({'folder': str(tmp / 'downloads'), 'quiet_min': 0, 'settle_s': 0})
        cfg['ramp']['start_date'] = post_day
        cfg['notify']['method'] = 'none'
        (tmp / 'config.json').write_text(json.dumps(cfg))
        for n, d in ((1, R1), (2, R2)):
            (tmp / 'posts' / day / ('reel-%d' % n)).mkdir(parents=True)
            (tmp / 'posts' / day / ('reel-%d' % n) / 'post.json').write_text(json.dumps(d))
        h1, h2 = [h['say'] for h in R1['hooks']], [h['say'] for h in R2['hooks']]
        b1, b2, c1 = ' '.join(R1['body']), ' '.join(R2['body']), R1['cta']
        plan = [
            ('A', [(h1[0], 0)]), ('A', [(b1, 0)]), ('A', [(c1, 0)]),
            ('A', [(h1[1], 0)]), ('A', [('Sour shots mean the water ran', 0.8), ('Claude, starting over.', 0.9), (b1, 0)]), ('A', [(c1, 0)]),
            ('A', [(h1[2], 0)]), ('A', [(b1, 0)]), ('A', [('Grab the free guide, the link is in my bio.', 0)]),
            ('A', [(h1[3], 0)]), ('A', [(b1, 0)]),
            ('E', [(h2[0], 0)]), ('E', [(b2, 0)]), ('E', [(h2[1], 0)]), ('E', [(b2, 0)]),
            ('E', [(h2[2], 0)]), ('E', [(b2, 0)]), ('E', [(h2[3], 1.3), (b2, 0)]),
            ('B', [('Why does your home espresso', 0.6), ("eh, I don't like it.", 0.9), (h1[0], 1.3), (b1, 1.1), (c1, 0)]),
            ('B', [(h1[1], 1.3), (b1, 1.1), (c1, 0)]),
            ('B', [(h1[2], 1.3), (b1, 1.1), (c1, 0)]),
            ('B', [(h1[3], 1.3), (b1, 0)]),
        ]
        spots = {}
        for i, (tag, parts) in enumerate(plan, 1):
            name = 'Espresso, take %02d.MOV' % i
            clip(tmp, day, name, parts, '%sT17:%02d:00.000000Z' % (day, i), {'A': 0, 'E': 240, 'B': 120}[tag])
            if tag != 'E':
                spots[name] = 'facetime' if tag == 'A' else 'camera'
        (tmp / 'posts' / day / 'spots.json').write_text(json.dumps(spots))
        env = dict(os.environ, REELS_PROJECT=str(tmp), REELS_OS_ROOT=str(tmp))
        env.pop('ELEVENLABS_API_KEY', None)
        r = subprocess.run([sys.executable, str(tmp / 'tools' / 'reels_watch.py'), '--once', '--date', day], env=env,
                           capture_output=True, text=True, timeout=1800)
        check(r.returncode == 0, 'intake and cut ran\n' + (r.stdout + r.stderr)[-600:])
        expect = {1: {'facetime-hook-%d' % i for i in range(1, 5)} | {'camera-hook-%d' % i for i in range(1, 5)},
                  2: {'experiment-hook-%d' % i for i in range(1, 5)}}
        for n in (1, 2):
            folder = tmp / 'posts' / day / ('reel-%d' % n)
            d = json.loads((folder / 'post.json').read_text())
            vs = d.get('versions_v2', [])
            check({v['name'] for v in vs} == expect[n], 'reel %d: every version cut (%d)' % (n, len(vs)))
            for v in vs:
                f, b = folder / v['file'], folder / v.get('burned', 'missing')
                ok = b.exists() and abs(dur(f) - v['seconds']) < 0.05 and first_frame_mean(f) > 30 and first_frame_mean(b) > 30
                check(ok, 'reel %d %s: burned, length right, first frame not black' % (n, v['name']))
        r1 = tmp / 'posts' / day / 'reel-1'
        v2 = [v for v in json.loads((r1 / 'post.json').read_text())['versions_v2'] if v['name'] == 'facetime-hook-2']
        said = ' '.join(w['text'] for w in json.loads((r1 / v2[0]['words']).read_text())).lower() if v2 else ''
        check(said and 'starting over' not in said and said.count('sour shots') == 1, 'the false start before the restart phrase is dropped')
        g = tmp / 'posts' / day / 'groups.json'
        r = subprocess.run([sys.executable, str(tmp / 'tools' / 'reel_takes.py'), '--date', day, '--groups', str(g)], env=env,
                           capture_output=True, text=True)
        groups = json.loads(g.read_text()) if g.exists() else []
        check(r.returncode == 0 and [x['block'] for x in groups if 'block' in x] == [1], 'groups for step 1: block 1 only')
        r = subprocess.run([sys.executable, str(tmp / 'tools' / 'reels_publish.py'), 'plan', '--date', post_day, '--groups', str(g)],
                           env=dict(env, REELS_PUBLISH_FAKE='1'), capture_output=True, text=True)
        check(r.returncode == 0 and '4 slots' in r.stdout, 'the publisher plans 4 slots from those groups')
    finally:
        shutil.rmtree(str(tmp), ignore_errors=True)
    if FAILS:
        print('%d FAILED' % len(FAILS))
        sys.exit(1)
    print('ALL PASS')


if __name__ == '__main__':
    main()
