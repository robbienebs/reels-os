#!/usr/bin/env python3
"""Lip sync check for the cut versions of a filming day.

  python3 tools/av_sync_check.py --date D       every versions_v2 entry in posts/D/reel-*/post.json

For each piece (hook, body, CTA) of each version it measures, against the source clip:
  audio offset  cross-correlating the sound envelope (1 ms steps) of the version with the source around the expected time
  video offset  matching a version frame against the source frames around the expected time (same crop and scale)
skew = audio offset - video offset. Over audio.sync_limit_ms (default 20) on any piece fails the version. It also checks
that the burned file kept the same sound as the cut. Writes versions_v2[].sync = {pieces, max_skew_ms,
burned_same_audio, ok} into post.json, prints a table and exits 1 if any version fails. No paid calls.
"""
import argparse
import json
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit_config as kc  # noqa: E402
import reel_cut  # noqa: E402

LIMIT_MS = float(kc.get('audio.sync_limit_ms', 20))


def pcm(path, t, dur, rate=8000):
    raw = subprocess.run([reel_cut.FF, '-v', 'error', '-ss', '%.4f' % max(0.0, t), '-i', str(path), '-t', '%.4f' % dur, '-map', '0:a:0',
                          '-ac', '1', '-ar', str(rate), '-f', 's16le', '-'], capture_output=True).stdout
    return struct.unpack('<%dh' % (len(raw) // 2), raw[:len(raw) // 2 * 2])


def envelope(x, rate=8000):
    step = rate // 1000
    return [sum(abs(v) for v in x[i:i + step]) / float(step) for i in range(0, len(x) - step + 1, step)]


def best_lag(ref, probe, max_lag):
    """Lag in ms where probe (shorter) best matches ref; ref starts max_lag ms earlier than probe's expected spot."""
    n = len(probe)
    if not n:
        return 0, 0.0
    pm = sum(probe) / float(n)
    pv = [v - pm for v in probe]
    pn = sum(v * v for v in pv) ** 0.5 or 1.0
    best, arg = -2.0, 0
    for lag in range(0, 2 * max_lag + 1):
        seg = ref[lag:lag + n]
        if len(seg) < n:
            break
        sm = sum(seg) / float(n)
        sv = [v - sm for v in seg]
        sn = sum(v * v for v in sv) ** 0.5 or 1.0
        c = sum(a * b for a, b in zip(pv, sv)) / (pn * sn)
        if c > best:
            best, arg = c, lag
    return arg - max_lag, best


def frame(path, t, vf, out):
    subprocess.run([reel_cut.FF, '-v', 'error', '-y', '-ss', '%.6f' % max(0.0, t), '-i', str(path), '-frames:v', '1',
                    '-vf', vf, str(out)], capture_output=True)
    return Image.open(out).convert('L')


def video_offset(src_clip, src_t, out_file, out_t, tmp):
    p = src_clip['probe']
    fps = float(reel_cut.FPS)
    small = 'scale=90:%d:flags=area' % (int(90.0 * reel_cut.H / reel_cut.W) // 2 * 2)
    vf_src = reel_cut.color_filter(p) + reel_cut.geometry(p) + 'scale=%d:%d:flags=lanczos,' % (reel_cut.W, reel_cut.H) + small
    # Seek half a frame early on both sides: ffmpeg returns the first frame at or after the seek time, and a seek
    # time rounded a hair past a frame's own timestamp returned the NEXT frame, which read as a false one-frame skew.
    half = 0.5 / fps
    target = frame(out_file, out_t - half, small, tmp / 'o.png')
    scores = []
    for k in range(-4, 5):
        img = frame(src_clip['path'], src_t + k / fps - half, vf_src, tmp / ('s%d.png' % (k + 4)))
        scores.append((ImageStat.Stat(ImageChops.difference(target, img)).mean[0], k))
    scores.sort()
    return scores[0][1] * 1000.0 / fps, scores[0][0], scores[1][0] - scores[0][0]


def check_version(folder, v, clips_by_name):
    file = folder / v['file']
    rows = []
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        for part in v.get('sync_parts', []):
            clip = clips_by_name.get(part['clip'])
            if clip is None:
                continue
            shift = reel_cut.audio_lag(clip['probe'])
            win = min(3.0, part['dur'] - 0.4)
            if win < 0.8:
                continue
            a0 = part['out_t0'] + 0.2
            probe_env = envelope(pcm(file, a0, win))
            ref_env = envelope(pcm(clip['path'], part['src_t0'] + shift + 0.2 - 0.15, win + 0.3))
            a_ms, a_corr = best_lag(ref_env, probe_env, 150)
            vt = part['out_t0'] + min(1.0, part['dur'] / 2.0)
            v_ms, v_mad, v_margin = video_offset(clip, part['src_t0'] + (vt - part['out_t0']), file, vt, tmp)
            rows.append({'piece': part['piece'], 'audio_ms': a_ms, 'audio_corr': round(a_corr, 3), 'video_ms': round(v_ms, 1),
                         'video_mad': round(v_mad, 2), 'video_margin': round(v_margin, 2), 'skew_ms': round(a_ms - v_ms, 1)})
    burned_ok = None
    if v.get('burned') and (folder / v['burned']).exists():
        b = folder / v['burned']
        y = envelope(pcm(b, 1.0, 3.0))
        lag, corr = best_lag(envelope(pcm(file, 0.85, 3.3)), y, 150)
        burned_ok = abs(lag) <= 2 and corr > 0.98
    worst = max([abs(r['skew_ms']) for r in rows] or [0.0])
    return {'pieces': rows, 'max_skew_ms': worst, 'burned_same_audio': burned_ok,
            'ok': bool(rows) and worst <= LIMIT_MS and burned_ok is not False}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--date', required=True)
    a = ap.parse_args()
    clips = reel_cut.load_clips(a.date)
    by_name = {c['name']: c for c in clips}
    bad = 0
    for pf in sorted(kc.day_dir(a.date).glob('reel-*/post.json')):
        d = json.loads(pf.read_text())
        changed = False
        for v in d.get('versions_v2', []):
            if not v.get('sync_parts') or not (pf.parent / v['file']).exists():
                continue
            r = check_version(pf.parent, v, by_name)
            v['sync'] = r
            changed = True
            bad += 0 if r['ok'] else 1
            print('%-8s %-24s max skew %5.1f ms  %s  %s' % (pf.parent.name, v['name'], r['max_skew_ms'], 'OK' if r['ok'] else 'FAIL',
                  ' | '.join('%s a%+d v%+.0f' % (x['piece'], x['audio_ms'], x['video_ms']) for x in r['pieces'])))
        if changed:
            kc.write_json(pf, d)
    print('%d version(s) out of sync' % bad)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
