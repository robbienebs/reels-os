#!/usr/bin/env python3
"""Shared library for the reels edit: the day's scripts and clips, word matching, and one-pass rendering.

  import reel_cut
  reel_cut.scripts(day)          posts/<day>/reel-N/post.json -> [(n, post_file, post, [(line, text), ...])]
  reel_cut.load_clips(day)       posts/<day>/reels-raw/intake.json -> clips with word timestamps and a level map
  reel_cut.render_joined(parts, out)   hook, body and CTA rendered in one pass from the source clips

tools/reel_takes.py cuts the versions with it; reel_burn.py, av_sync_check.py, reels_watch.py and winners.py use parts.
Word timestamps come from ElevenLabs speech to text (transcribe.model) and are cached next to each clip as
<clip>.words.json; a clip with a cached file is never sent again, so re-runs and tests make no paid calls.
The audio level map (100 values a second, dBFS) is cached as <clip>.env.json.
"""
import array
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit_config as kc  # noqa: E402

FF = kc.ffmpeg()
FP = kc.ffprobe()
POSTS = kc.posts_dir()
W = int(kc.get('video.width', 1080))
H = int(kc.get('video.height', 1920))
FPS = int(kc.get('video.fps', 30))
PAD_IN, PAD_OUT = 0.05, 0.07
HEAD, TAIL = 0.08, 0.15
TARGET_LUFS = float(kc.get('audio.target_lufs', -14))
COMPLETE, ACCEPT = 0.85, 0.6
NUMS = {'zero': '0', 'one': '1', 'two': '2', 'three': '3', 'four': '4', 'five': '5', 'six': '6', 'seven': '7',
        'eight': '8', 'nine': '9', 'ten': '10', 'eleven': '11', 'twelve': '12', 'fifteen': '15', 'twenty': '20',
        'thirty': '30', 'forty': '40', 'fifty': '50', 'sixty': '60', 'hundred': '100', 'first': '1st'}
_FILTERS = {}


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, **kw)


def tokens(text):
    out = []
    for t in re.sub(r"[^\w' ]+|_", ' ', text.lower().replace('\u2019', "'")).split():
        t = t.replace("'", '')
        if t:
            out.append(NUMS.get(t, t))
    return out


def has_filter(name):
    if name not in _FILTERS:
        r = subprocess.run([FF, '-hide_banner', '-filters'], capture_output=True, text=True)
        _FILTERS[name] = bool(re.search(r'^\s*\S+\s+%s\s' % re.escape(name), r.stdout, re.M))
    return _FILTERS[name]


def probe(path):
    d = json.loads(run([FP, '-v', 'error', '-print_format', 'json', '-show_format', '-show_streams', str(path)]).stdout)
    v = next((s for s in d['streams'] if s['codec_type'] == 'video'), None)
    a = next((s for s in d['streams'] if s['codec_type'] == 'audio'), None)
    tags = {k.lower(): v_ for k, v_ in (d['format'].get('tags') or {}).items()}
    rot = 0
    for sd in (v or {}).get('side_data_list', []) or []:
        if 'rotation' in sd:
            rot = int(sd['rotation'])
    w, h = (v['width'], v['height']) if v else (0, 0)
    if abs(rot) % 180 == 90:
        w, h = h, w
    make = ' '.join(str(tags.get(k, '')) for k in ('com.apple.quicktime.make', 'com.apple.quicktime.model', 'make', 'model', 'encoder')).strip()
    vtags = {k.lower(): str(x) for k, x in ((v or {}).get('tags') or {}).items()}
    if 'dji' in (vtags.get('handler_name', '') + ' ' + vtags.get('encoder', '')).lower():
        make += ' DJI'
    return {'duration': float(d['format'].get('duration', 0)), 'width': w, 'height': h, 'has_audio': a is not None,
            'transfer': (v or {}).get('color_transfer', ''), 'primaries': (v or {}).get('color_primaries', ''),
            'camera': make or 'unknown', 'recorded_at': tags.get('com.apple.quicktime.creationdate') or tags.get('creation_time', '')}


def audio_lag(p):
    """Seconds the camera's sound runs behind its picture (audio.lag_s, matched against the camera name)."""
    cam = (p.get('camera') or '').lower()
    for k, v in (kc.get('audio.lag_s', {'DJI': 0.1}) or {}).items():
        if k and k.lower() in cam:
            return float(v)
    return 0.0


def transcribe(clip, out):
    out = Path(out)
    if out.exists():
        return json.loads(out.read_text())
    provider = kc.get('transcribe.provider', 'elevenlabs')
    if provider != 'elevenlabs':
        raise SystemExit('transcribe.provider "%s" is not supported (elevenlabs is)' % provider)
    key = kc.env('ELEVENLABS_API_KEY')
    if not key:
        raise SystemExit('ELEVENLABS_API_KEY is not set: add it to the .env file in your OS root')
    td = Path(tempfile.mkdtemp())
    try:
        # A plain temp path: curl -F splits file=@ paths on commas, and clip names can have them.
        flac = td / 'clip.flac'
        run([FF, '-v', 'error', '-y', '-i', str(clip), '-map', '0:a:0', '-ac', '1', '-ar', '16000', '-c:a', 'flac', str(flac)])
        form = ['--form-string', 'model_id=' + str(kc.get('transcribe.model', 'scribe_v2'))]
        lang = kc.get('transcribe.language', 'en')
        if lang:
            form += ['--form-string', 'language_code=' + str(lang)]
        form += ['--form-string', 'timestamps_granularity=word', '--form-string', 'tag_audio_events=false']
        r = subprocess.run(['curl', '-sS', '--fail-with-body', '-X', 'POST', 'https://api.elevenlabs.io/v1/speech-to-text', '-H', '@-']
                           + form + ['-F', 'file=@' + str(flac)],
                           input='xi-api-key: %s\n' % key, capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError('ElevenLabs: ' + (r.stdout or r.stderr)[:300])
        data = json.loads(r.stdout)
    finally:
        shutil.rmtree(str(td), ignore_errors=True)
    out.write_text(json.dumps(data, indent=1))
    return data


def loudness(clip):
    r = subprocess.run([FF, '-hide_banner', '-nostats', '-i', str(clip), '-map', '0:a:0', '-af', 'ebur128=framelog=quiet', '-f', 'null', '-'],
                       capture_output=True, text=True)
    m = re.findall(r'I:\s+(-?[\d.]+) LUFS', r.stderr)
    return float(m[-1]) if m else None


def envelope(clip_path, cache):
    if cache.exists():
        return json.loads(cache.read_text())
    raw = subprocess.run([FF, '-v', 'error', '-i', str(clip_path), '-map', '0:a:0', '-f', 's16le', '-ac', '1', '-ar', '8000', '-'],
                         check=True, capture_output=True).stdout
    a = array.array('h')
    a.frombytes(raw[:len(raw) // 2 * 2])
    env = []
    for i in range(0, len(a) - 80, 80):
        seg = a[i:i + 80]
        env.append(round(20 * math.log10(max(math.sqrt(sum(v * v for v in seg) / 80.0), 1) / 32768.0), 1))
    cache.write_text(json.dumps(env))
    return env


def speech_threshold(env):
    srt = sorted(env) or [-90.0]
    floor, peak = srt[int(len(srt) * 0.08)], srt[int(len(srt) * 0.95)]
    return floor + max(9.0, (peak - floor) * 0.28)


def refine(sp, clip, quiet=12):
    """Move a span's edges onto the speech itself: the transcript can fold a pause into the next word."""
    env, th = clip['env'], clip['th']
    words = clip['words']
    prev_end = words[sp['w0'] - 1]['end'] if sp['w0'] > 0 else 0.0
    next_start = words[sp['w1'] + 1]['start'] if sp['w1'] + 1 < len(words) else sp['end'] + 0.25
    lo = int(max(prev_end, sp['start'] - 0.25) * 100)
    hi = min(int(min(words[sp['w0']]['end'], sp['start'] + 1.5) * 100), len(env))
    i = lo
    if i < hi and env[i] >= th:
        run_, j = 0, i
        while j < hi and run_ < quiet:
            run_ = run_ + 1 if env[j] < th else 0
            j += 1
        i = j if run_ >= quiet else hi
    for k in range(i, hi):
        if env[k] >= th:
            sp['start'] = k / 100.0
            break
    lo = int(max(words[sp['w1']]['start'], sp['end'] - 1.5) * 100)
    hi = min(int(min(next_start, sp['end'] + 0.25) * 100), len(env) - 1)
    i = hi
    if i > lo and env[i] >= th:
        run_, j = 0, i
        while j > lo and run_ < quiet:
            run_ = run_ + 1 if env[j] < th else 0
            j -= 1
        i = j if run_ >= quiet else lo
    for k in range(i, lo, -1):
        if env[k] >= th:
            sp['end'] = (k + 1) / 100.0
            break
    return sp


def sim(a, b):
    if a == b:
        return 2
    if len(a) > 3 and len(b) > 3 and a[:4] == b[:4]:
        return 1
    return -1


def align(target, seq, blocked):
    """Local alignment of a script line's tokens against a clip's tokens. blocked[j] marks tokens already used."""
    n, m = len(target), len(seq)
    Hm = [[0] * (m + 1) for _ in range(n + 1)]
    best = (0, 0, 0)
    for i in range(1, n + 1):
        ti, Hi, Hp = target[i - 1], Hm[i], Hm[i - 1]
        for j in range(1, m + 1):
            d = Hp[j - 1] + (-2 if blocked[j - 1] else sim(ti, seq[j - 1]))
            v = max(0, d, Hp[j] - 1, Hi[j - 1] - 1)
            Hi[j] = v
            if v > best[0]:
                best = (v, i, j)
    score, i, j = best
    if not score:
        return None
    matched, j_end, j_start = set(), j - 1, j - 1
    while i > 0 and j > 0 and Hm[i][j] > 0:
        s = -2 if blocked[j - 1] else sim(target[i - 1], seq[j - 1])
        if Hm[i][j] == Hm[i - 1][j - 1] + s:
            if s > 0:
                matched.add(i - 1)
            j_start = j - 1
            i, j = i - 1, j - 1
        elif Hm[i][j] == Hm[i - 1][j] - 1:
            i -= 1
        else:
            j_start = j - 1
            j -= 1
    return {'score': score, 'j0': j_start, 'j1': j_end, 'matched': matched, 'coverage': len(matched) / float(n)}


def reel_number(path):
    m = re.match(r'reel-(\d+)$', Path(path).name)
    return int(m.group(1)) if m else None


def scripts(day):
    """Every reel-N folder of the day in reel order, with its lines: hook-1..4, take-01.., cta (as_said wins)."""
    out = []
    folders = [p for p in kc.day_dir(day).glob('reel-*') if reel_number(p) is not None]
    for folder in sorted(folders, key=reel_number):
        f = folder / 'post.json'
        if not f.exists():
            continue
        d = json.loads(f.read_text())
        said = d.get('as_said') or {}
        hooks = said.get('hooks') or [h.get('say') for h in d.get('hooks', [])]
        lines = [('hook-%d' % (i + 1), t) for i, t in enumerate(hooks) if t]
        lines += [('take-%02d' % (i + 1), t) for i, t in enumerate(said.get('body') or d.get('body', []))]
        cta = said.get('cta') or d.get('cta')
        if cta:
            lines.append(('cta', cta))
        out.append((reel_number(folder), f, d, lines))
    return out


def color_filter(p):
    if p['transfer'] in ('arib-std-b67', 'smpte2084'):
        if not has_filter('zscale'):
            raise RuntimeError('this clip is HDR and your ffmpeg has no zscale filter (libzimg): install an ffmpeg '
                               'built with zimg, or film in SDR (camera settings: HDR video off)')
        tin = p['transfer']
        return ('zscale=tin=%s:min=bt2020nc:pin=bt2020:rin=tv:t=linear:npl=203,format=gbrpf32le,zscale=p=bt709,'
                'tonemap=tonemap=mobius:param=0.3:desat=0,zscale=t=bt709:m=bt709:r=tv,' % tin)
    if p['primaries'] == 'bt2020':
        if not has_filter('zscale'):
            return 'colorspace=all=bt709:iall=bt2020:fast=1,'
        return 'zscale=min=bt2020nc:m=bt709:rin=limited:r=limited,'
    return ''


def even(x):
    return int(x) // 2 * 2


def geometry(p):
    """Center crop to the output's aspect ratio."""
    w, h = p['width'], p['height']
    if w * H > h * W:
        cw, ch = even(h * W / float(H)), even(h)
    else:
        cw, ch = even(w), even(w * H / float(W))
    cx, cy = (w - cw) / 2.0, (h - ch) / 2.0
    return 'crop=%d:%d:%d:%d,' % (cw, ch, even(cx), even(cy))


def vcodec():
    """Video encoder arguments for the cut: the Mac's hardware encoder, or libx264 at a similar quality."""
    enc = kc.encoder()
    if enc == 'h264_videotoolbox':
        return ['-c:v', enc, '-profile:v', 'high', '-b:v', '12M', '-maxrate', '16M', '-bf', '0', '-g', '60']
    return ['-c:v', enc, '-preset', 'medium', '-crf', '18', '-profile:v', 'high', '-maxrate', '16M', '-bufsize', '24M',
            '-bf', '0', '-g', '60']


def render_preview(src, out):
    """A 720 px wide copy for checking on a phone."""
    enc = kc.encoder()
    vc = ['-c:v', enc, '-b:v', '2500k'] if enc == 'h264_videotoolbox' else ['-c:v', enc, '-preset', 'medium', '-crf', '23']
    run([FF, '-v', 'error', '-y', '-i', str(src), '-vf', 'scale=720:%d' % even(720.0 * H / W)] + vc
        + ['-c:a', 'aac', '-b:a', '128k', '-movflags', '+faststart', str(out)])


def duration(path):
    return float(run([FP, '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(path)]).stdout.strip())


def frame_times(clip):
    """Presentation times (s) of every video frame in the source clip, cached on the clip."""
    if clip.get('_frame_times') is None:
        r = run([FP, '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'packet=pts_time', '-of', 'csv=p=0', str(clip['path'])])
        clip['_frame_times'] = sorted(float(x) for x in r.stdout.split() if x.strip() and x.strip() != 'N/A')
    return clip['_frame_times']


def render_joined(parts, out):
    """Render hook, body and CTA in ONE pass from the source clips (trim/atrim + concat filter), so the sound stays
    on the lips across the joins. Encoding each piece alone and joining them with the concat demuxer can let the
    audio drift by an AAC frame (about 21 ms) at every join. parts: [(clip, t0, t1)]. Returns [(source t0, seconds)]."""
    inputs, idx = [], {}
    for clip, t0, t1 in parts:
        key = str(clip['path'])
        if key not in idx:
            idx[key] = len(inputs) // 2
            inputs += ['-i', key]
    chains, labels, durs = [], [], []
    for n, (clip, t0, t1) in enumerate(parts):
        p = clip['probe']
        shift = audio_lag(p)
        # Start and end each piece exactly on one of the source's own frames, and start the sound at that same
        # instant. 2026-12-23: snapping to k/fps instead put the picture up to one frame ahead of the sound, because
        # phones record at a hair under 30 fps and setpts zeroes at the first frame, not at t0.
        ft = frame_times(clip)
        t0 = min(ft, key=lambda x: abs(x - t0))
        t1 = min(ft, key=lambda x: abs(x - t1))
        dur = t1 - t0
        # Picture and sound of every piece get exactly the same length (a whole number of frames) before the join.
        # 2026-12-23: a piece whose picture came out a few ms shorter than its sound made the concat filter start the
        # next piece's picture that much early (one frame, measured on the CTA).
        nf = max(1, int(round(dur * FPS)))
        X = nf / float(FPS)
        k = idx[str(clip['path'])]
        chains.append('[%d:v:0]trim=start=%.6f:end=%.6f,setpts=PTS-STARTPTS,%s%sscale=%d:%d:flags=lanczos,fps=%d,'
                      'tpad=stop_mode=clone:stop_duration=0.2,trim=end_frame=%d,setpts=PTS-STARTPTS,format=yuv420p[v%d]'
                      % (k, t0, t1, color_filter(p), geometry(p), W, H, FPS, nf, n))
        chains.append('[%d:a:0]atrim=start=%.6f:end=%.6f,asetpts=PTS-STARTPTS,aresample=48000,aformat=channel_layouts=mono,'
                      'volume=%.2fdB,afade=t=in:st=0:d=0.012,afade=t=out:st=%.4f:d=0.02,apad=whole_dur=%.6f,atrim=duration=%.6f,asetpts=PTS-STARTPTS[a%d]'
                      % (k, t0 + shift, t1 + shift, clip['gain_db'], max(0.0, min(dur, X) - 0.02), X, X, n))
        labels.append('[v%d][a%d]' % (n, n))
        durs.append((t0, X))
    fc = ';'.join(chains) + ';' + ''.join(labels) + 'concat=n=%d:v=1:a=1[v][a]' % len(parts)
    run([FF, '-v', 'error', '-y'] + inputs + ['-filter_complex', fc, '-map', '[v]', '-map', '[a]'] + vcodec()
        + ['-c:a', 'aac', '-b:a', '192k', '-ar', '48000', '-ac', '2', '-video_track_timescale', '30000', '-movflags', '+faststart', str(out)])
    return durs


def join_segments(lst, out):
    """Join already-encoded pieces listed in an ffmpeg concat file, without re-encoding."""
    run([FF, '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', str(lst), '-c', 'copy', '-movflags', '+faststart', str(out)])
    zero_start(out)


def zero_start(path):
    """The concat demuxer moves every stream later by the AAC priming (1024 samples), so the picture starts a hair
    after 0 and some apps show the first frames black (and use one as the cover). Move the picture back to 0 with a
    stream copy, keeping the priming as an edit list."""
    path = Path(path)
    vpts = run([FP, '-v', 'error', '-select_streams', 'v:0', '-show_packets', '-read_intervals', '%+#1',
                '-show_entries', 'packet=pts', '-of', 'csv=p=0', str(path)]).stdout.strip().splitlines()
    if not vpts or int(vpts[0]) <= 0:
        return
    tmp = path.with_name(path.stem + '.zero.mp4')
    run([FF, '-v', 'error', '-y', '-i', str(path), '-map', '0', '-c', 'copy', '-bsf:v', 'setts=ts=TS-%d' % int(vpts[0]),
         '-bsf:a', 'setts=ts=TS-1024', '-avoid_negative_ts', 'disabled', '-movflags', '+faststart', str(tmp)])
    tmp.replace(path)


def seg_bounds(sp, words, first, last):
    pad_in, pad_out = (HEAD if first else PAD_IN), (TAIL if last else PAD_OUT)
    t0 = sp['start'] - pad_in
    if sp['w0'] > 0:
        t0 = max(t0, words[sp['w0'] - 1]['end'] + 0.01)
    t1 = sp['end'] + pad_out
    if sp['w1'] + 1 < len(words):
        t1 = min(t1, words[sp['w1'] + 1]['start'] - 0.01)
    return max(0.0, t0), t1


def record_pace(day, n, d, versions):
    """Script words per minute of finished reel, one entry per cut version, in posts/reels-pace.json, so the script
    length estimate learns the creator's own pace. Skipped when the reel was cut from as_said lines."""
    if d.get('as_said'):
        return
    f = kc.posts_dir() / 'reels-pace.json'
    entries = kc.read_json(f, []) or []
    cut = {(v.get('spot'), v.get('hook')) for v in versions}
    entries = [e for e in entries if not (e.get('date') == day and e.get('reel') == n and (e.get('spot'), e.get('hook')) in cut)]
    hooks = d.get('hooks') or []
    body = sum(len(t.split()) for t in d.get('body', []))
    cta = len((d.get('cta') or '').split())
    for v in versions:
        secs = v.get('seconds') or v.get('duration')
        if not secs or not (0 < v.get('hook', 0) <= len(hooks)):
            continue
        sw = len((hooks[v['hook'] - 1].get('say') or '').split()) + body + (cta if v.get('has_cta', True) else 0)
        entries.append({'date': day, 'reel': n, 'kind': d.get('kind'), 'experiment': bool(d.get('experiment')), 'spot': v.get('spot'),
                        'hook': v['hook'], 'script_words': sw, 'seconds': secs, 'wpm': round(sw * 60.0 / secs, 1)})
    kc.write_json(f, entries)


def load_clips(day):
    """The day's clips from the intake ledger, in recording order, each with its words, level map and gain."""
    raw = kc.day_dir(day) / 'reels-raw'
    ledger = kc.read_json(raw / 'intake.json', {}) or {}
    clips = []
    for entry in ledger.values():
        if entry.get('skipped') or not entry.get('copied_as'):
            continue
        path = raw / entry['copied_as']
        if not path.exists():
            continue
        p = entry.get('probe') or probe(path)
        words = [w for w in transcribe(path, raw / (path.stem + '.words.json')).get('words', []) if w.get('type', 'word') == 'word']
        env = envelope(path, raw / (path.stem + '.env.json'))
        clips.append({'name': path.name, 'path': path, 'probe': p, 'words': words, 'env': env, 'th': speech_threshold(env),
                      'order': (p.get('recorded_at') or '', entry.get('copied_at', '')), 'gain_db': entry.get('gain_db', 0.0)})
    clips.sort(key=lambda c: c['order'])
    return clips


if __name__ == '__main__':
    print(__doc__)
