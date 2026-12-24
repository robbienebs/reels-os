#!/usr/bin/env python3
"""Burn the reel look into a cut version: the headline and CTA lines in rounded boxes, and word-by-word captions.

  python3 tools/reel_burn.py --in V.mp4 --words V.words.json --headline "text" [--cta "text" --cta-at 55.9] [--hook-end 3.2] --out OUT.mp4
  python3 tools/reel_burn.py --from-v2 DATE REEL NAME --out OUT.mp4     re-burn a cut version (posts/DATE/reel-REEL, versions_v2 NAME)

Every font, color, size, position and timing comes from look.headline, look.captions and look.cta in config.json.
The defaults are the red-white preset: white bold text on red rounded boxes, one per line, about 18 to 29% down (it
reads in the 3:4 profile tile and stays under the apps' top bars), and white captions with a black outline that pop
in word by word, 1 to 3 words at a time. The headline moves up if it would touch the face (Apple Vision, macOS only,
look.face_check) and shows until the hook ends (look.headline.min_s to max_s); the CTA line shows while the CTA plays.
Writes OUT.mp4, OUT-preview.mp4 (720 px), OUT-sheet.jpg (frames) and OUT-tile.jpg (the 3:4 profile crop at tile size)
and prints JSON.
"""
import argparse
import json
import os
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit_config as kc  # noqa: E402

TOOLS = Path(__file__).resolve().parent
FF = kc.ffmpeg()
FP = kc.ffprobe()
W = int(kc.get('video.width', 1080))
H = int(kc.get('video.height', 1920))
FPS = int(kc.get('video.fps', 30))
HEADLINE = {'font': 'assets/fonts/Inter.ttf', 'size': 86, 'weight': 700, 'color': '#FFFFFF', 'box': '#FF3351', 'pad_x': 28,
            'pitch': 110, 'radius': 18, 'top': 340, 'min_top': 270, 'max_w': 900, 'min_size': 48, 'max_lines': 3,
            'face_gap': 10, 'min_s': 3.0, 'max_s': 4.0}
CAPTIONS = {'font': '/System/Library/Fonts/Supplemental/Arial Bold.ttf', 'size': 80, 'color': '#FFFFFF', 'outline': 5,
            'outline_color': '#000000', 'cx': 510, 'cy': 1310, 'max_words': 3, 'max_w': 780, 'lead_s': 0.04,
            'break_gap_s': 0.4, 'hold_gap_s': 0.45, 'hold_s': 0.25, 'pop': True}


def section(key, base):
    out = dict(base)
    out.update({k: v for k, v in (kc.get(key, {}) or {}).items() if v is not None})
    return out


def look():
    head = section('look.headline', HEADLINE)
    cta = section('look.cta', head)
    caps = section('look.captions', CAPTIONS)
    for s in (head, cta, caps):
        s['font'] = str(kc.path(s['font']))
    return {'headline': head, 'cta': cta, 'captions': caps, 'cta_top': (kc.get('look.cta', {}) or {}).get('top'),
            'face_check': bool(kc.get('look.face_check', True)), 'word_fixes': kc.get('look.word_fixes', {}) or {}}


def run(cmd):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError('ffmpeg failed: %s' % r.stderr.strip()[-600:])
    return r


def duration(path):
    return float(run([FP, '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(path)]).stdout.strip())


def rgb(s):
    s = str(s).lstrip('#')
    if len(s) == 3:
        s = ''.join(c * 2 for c in s)
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


def ass_color(s):
    r, g, b = rgb(s)
    return '&H00%02X%02X%02X' % (b, g, r)


def box_font(style, size):
    f = ImageFont.truetype(style['font'], size)
    try:
        axes = f.get_variation_axes()
    except (OSError, AttributeError):
        return f
    vals = []
    for a in axes:
        name = a.get('name', b'')
        name = (name.decode('latin-1') if isinstance(name, bytes) else str(name)).lower()
        if name.startswith('weight'):
            vals.append(max(a['minimum'], min(a['maximum'], int(style['weight']))))
        elif name.startswith('optical'):
            vals.append(a['maximum'])
        else:
            vals.append(a['default'])
    f.set_variation_by_axes(vals)
    return f


def wrap(text, font, max_w, max_lines):
    words = text.split()
    best = None
    for n in range(1, int(max_lines) + 1):
        if n > len(words):
            break
        for cuts in splits(len(words), n):
            lines = [' '.join(words[a:b]) for a, b in cuts]
            widest = max(font.getlength(l) for l in lines)
            if widest > max_w:
                continue
            score = (n, widest)
            if best is None or score < best[0]:
                best = (score, lines)
    if best is None:
        return None
    return best[1]


def splits(count, n):
    if n == 1:
        return [[(0, count)]]
    out = []
    for i in range(1, count - n + 2):
        for rest in splits(count - i, n - 1):
            out.append([(0, i)] + [(a + i, b + i) for a, b in rest])
    return out


def box_png(text, top, out, style):
    ss = 3
    size = int(style['size'])
    while True:
        font = box_font(style, size)
        lines = wrap(text, font, style['max_w'], style['max_lines'])
        if lines or size <= int(style['min_size']):
            break
        size -= 4
    lines = lines or [text]
    big = box_font(style, size * ss)
    pitch = round(style['pitch'] * size / float(style['size']))
    box, color = rgb(style['box']) + (255,), rgb(style['color']) + (255,)
    img = Image.new('RGBA', (W * ss, H * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        tw = big.getlength(line) / ss
        bw = tw + 2 * style['pad_x']
        x0 = (W - bw) / 2.0
        y0 = top + i * (pitch - 2)
        d.rounded_rectangle([x0 * ss, y0 * ss, (x0 + bw) * ss, (y0 + pitch) * ss], radius=style['radius'] * ss, fill=box)
    for i, line in enumerate(lines):
        y0 = top + i * (pitch - 2)
        d.text((W / 2.0 * ss, (y0 + pitch / 2.0) * ss), line, font=big, fill=color, anchor='mm')
    img.resize((W, H), Image.LANCZOS).save(out)
    return {'lines': lines, 'size': size, 'top': top, 'bottom': round(top + len(lines) * (pitch - 2) + 2)}


def clean(raw, fixes):
    t = raw.replace('"', '').replace('\u201c', '').replace('\u201d', '').replace('\u2019', "'").replace('\u2018', "'")
    for ch in '{}\\':
        t = t.replace(ch, '')
    core = t.rstrip('.,!;:')
    if core in fixes:
        return str(fixes[core])
    low = {str(k).lower(): v for k, v in fixes.items()}
    return str(low.get(core.lower(), core))


def groups_for(words, font, caps, fixes):
    space = font.getlength(' ')
    out, cur, cur_w = [], [], 0.0
    for i, w in enumerate(words):
        tw = font.getlength(clean(w['text'], fixes))
        gap = w['start'] - words[i - 1]['end'] if i else 0
        new_w = cur_w + (space if cur else 0) + tw
        if cur and (new_w > caps['max_w'] or len(cur) >= int(caps['max_words']) or gap > caps['break_gap_s']
                    or cur[-1]['text'].rstrip()[-1:] in '.?!,'):
            out.append(cur)
            cur, cur_w = [], 0.0
            new_w = tw
        cur.append(w)
        cur_w = new_w
    if cur:
        out.append(cur)
    return out


def stamp(t):
    n = max(0, int(round(t * 100)))
    return '%d:%02d:%02d.%02d' % (n // 360000, n // 6000 % 60, n // 100 % 60, n % 100)


def font_meta(path):
    """Family name, bold, and the ASS size per em: libass sizes a font by its OS/2 win ascent plus descent."""
    f = ImageFont.truetype(path, 2048)
    family, style = f.getname()
    scale, weight = None, None
    try:
        data = Path(path).read_bytes()
        base = struct.unpack('>I', data[12:16])[0] if data[:4] == b'ttcf' else 0
        tables = {}
        for i in range(struct.unpack('>H', data[base + 4:base + 6])[0]):
            tag, _, off, _ = struct.unpack('>4sIII', data[base + 12 + 16 * i:base + 28 + 16 * i])
            tables[tag] = off
        upm = struct.unpack('>H', data[tables[b'head'] + 18:tables[b'head'] + 20])[0]
        o = tables[b'OS/2']
        weight = struct.unpack('>H', data[o + 4:o + 6])[0]
        wa, wd = struct.unpack('>HH', data[o + 74:o + 78])
        if wa + wd and upm:
            scale = (wa + wd) / float(upm)
    except (OSError, KeyError, IndexError, struct.error):
        pass
    if scale is None:
        a, d = f.getmetrics()
        scale = (a + d) / 2048.0
    bold = weight >= 600 if weight else 'bold' in (style or '').lower()
    return family, bold, scale


def write_ass(words, total, caps, fixes, out):
    family, bold, scale = font_meta(caps['font'])
    font = ImageFont.truetype(caps['font'], int(caps['size']))
    size = round(caps['size'] * scale, 1)
    space = font.getlength(' ')
    primary = ass_color(caps['color'])
    head = ('[Script Info]\nScriptType: v4.00+\nPlayResX: %d\nPlayResY: %d\nWrapStyle: 2\nScaledBorderAndShadow: yes\n\n'
            '[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, '
            'Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, '
            'MarginR, MarginV, Encoding\n'
            'Style: Cap,%s,%s,%s,%s,%s,&H00000000,%d,0,0,0,100,100,0,0,1,%s,0,5,0,0,0,1\n\n'
            '[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n'
            % (W, H, family.replace(',', ' '), size, primary, primary, ass_color(caps['outline_color']), -1 if bold else 0, caps['outline']))
    lines, cues = [], []
    groups = groups_for(words, font, caps, fixes)
    lead, cx, cy = caps['lead_s'], caps['cx'], caps['cy']
    pop = r'\fscx86\fscy86\t(0,60,\fscx104\fscy104)\t(60,120,\fscx100\fscy100)' if caps.get('pop', True) else ''
    for n, g in enumerate(groups):
        texts = [clean(w['text'], fixes) for w in g]
        widths = [font.getlength(t) for t in texts]
        full = sum(widths) + space * (len(g) - 1)
        first = g[0]['start'] - lead
        if n + 1 < len(groups):
            nxt = groups[n + 1][0]['start'] - lead
            end = nxt if nxt - g[-1]['end'] <= caps['hold_gap_s'] else g[-1]['end'] + caps['hold_s']
        else:
            end = total
        x = cx - full / 2.0
        for w, t, wd in zip(g, texts, widths):
            lines.append('Dialogue: 0,%s,%s,Cap,,0,0,0,,{\\an5\\pos(%.1f,%d)%s}%s'
                         % (stamp(max(first, w['start'] - lead)), stamp(end), x + wd / 2.0, cy, pop, t))
            x += wd + space
        cues.append({'text': ' '.join(texts), 'start': round(first, 3), 'end': round(end, 3), 'width': round(full)})
    out.write_text(head + '\n'.join(lines) + '\n')
    return cues


def frame(src, t, out):
    run([FF, '-v', 'error', '-y', '-ss', '%.3f' % t, '-i', str(src), '-frames:v', '1', str(out)])
    return out


def face_top(src, times, tmp):
    """Top of the highest face in a few early frames, in output pixels (Apple Vision through tools/faces.js)."""
    if not kc.is_mac() or not times:
        return None
    paths = [str(frame(src, t, tmp / ('face-%d.jpg' % i))) for i, t in enumerate(times)]
    try:
        r = subprocess.run(['osascript', '-l', 'JavaScript', str(TOOLS / 'faces.js')] + paths, capture_output=True, text=True, timeout=120)
        found = json.loads(r.stdout.strip() or '{}')
    except (subprocess.SubprocessError, OSError, ValueError):
        return None
    tops = [min(f['y'] for f in v) * H for v in found.values() if v]
    return min(tops) if tops else None


def burn(src, words, headline, out, cta=None, cta_at=None, hook_end=None, lk=None):
    lk = lk or look()
    hs, caps = lk['headline'], lk['captions']
    out = Path(out)
    total = duration(src)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        ftop = face_top(src, [t for t in (0.3, 1.5, 3.0) if t < total], tmp) if lk['face_check'] else None
        top = int(hs['top'])
        hp, flags = None, []
        if headline:
            hp = box_png(headline, top, tmp / 'head.png', hs)
            margin = hs['face_gap']
            if ftop is not None and hp['bottom'] > ftop - margin:
                top = max(int(hs['min_top']), int(top - (hp['bottom'] - (ftop - margin))))
                hp = box_png(headline, top, tmp / 'head.png', hs)
                if hp['bottom'] > ftop - margin:
                    flags.append('headline overlaps the face (face top %d px, box bottom %d px)' % (ftop, hp['bottom']))
        title_end = min(max(hook_end or 0, hs['min_s']), hs['max_s'])
        fonts = tmp / 'fonts'
        fonts.mkdir()
        os.symlink(caps['font'], str(fonts / ('captions' + Path(caps['font']).suffix)))
        ass = tmp / 'cap.ass'
        cues = write_ass(words, total, caps, lk['word_fixes'], ass)
        inputs = [FF, '-v', 'error', '-y', '-i', str(src)]
        fc = "[0:v]ass='%s':fontsdir='%s'[c]" % (ass, fonts)
        last, k = '[c]', 1
        if hp:
            inputs += ['-loop', '1', '-t', '%.3f' % total, '-i', str(tmp / 'head.png')]
            fc += ";[c][%d:v]overlay=0:0:enable='lt(t,%.3f)'[h]" % (k, title_end)
            last, k = '[h]', k + 1
        cp = None
        if cta and cta_at is not None:
            cp = box_png(cta, int(lk['cta_top']) if lk['cta_top'] is not None else top, tmp / 'cta.png', lk['cta'])
            inputs += ['-loop', '1', '-t', '%.3f' % total, '-i', str(tmp / 'cta.png')]
            fc += ";%s[%d:v]overlay=0:0:enable='gte(t,%.3f)'[k]" % (last, k, cta_at)
            last = '[k]'
        fc += ';%sformat=yuv420p[v]' % last
        run(inputs + ['-filter_complex', fc, '-map', '[v]', '-map', '0:a:0', '-c:v', 'libx264', '-preset', 'medium',
                      '-crf', '18', '-profile:v', 'high', '-pix_fmt', 'yuv420p', '-r', str(FPS), '-c:a', 'copy',
                      '-movflags', '+faststart', str(out)])
    prev = out.with_name(out.stem + '-preview.mp4')
    run([FF, '-v', 'error', '-y', '-i', str(out), '-vf', 'scale=720:%d' % (int(720.0 * H / W) // 2 * 2), '-c:v', 'libx264', '-preset', 'medium',
         '-crf', '23', '-c:a', 'aac', '-b:a', '128k', '-movflags', '+faststart', str(prev)])
    sheet = out.with_name(out.stem + '-sheet.jpg')
    times = [0.0, 1.5, min(total - 0.1, title_end + 2.0), total * 0.5] + ([cta_at + 1.0] if cta_at else []) + [total - 0.3]
    times = [max(0.0, min(t, total - 0.1)) for t in times]
    tw, th = W // 4, H // 4
    with tempfile.TemporaryDirectory() as td:
        shots = [Image.open(frame(out, t, Path(td) / ('s%d.jpg' % i))).convert('RGB').resize((tw, th)) for i, t in enumerate(times)]
        board = Image.new('RGB', (tw * len(shots) + 10 * (len(shots) + 1), th + 20), (20, 20, 20))
        for i, s in enumerate(shots):
            board.paste(s, (10 + i * (tw + 10), 10))
        board.save(sheet, quality=90)
        f0 = Image.open(frame(out, 0.0, Path(td) / 'cover.jpg')).convert('RGB')
    tile = out.with_name(out.stem + '-tile.jpg')
    tile_h = W * 4 // 3
    y0 = max(0, (H - tile_h) // 2)
    f0.crop((0, y0, W, y0 + tile_h)).resize((240, 320), Image.LANCZOS).save(tile, quality=92)
    return {'out': str(out), 'seconds': round(total, 2), 'headline': hp, 'title_until_s': round(title_end, 2),
            'cta_box': cp, 'cta_at': cta_at, 'face_top_px': None if ftop is None else round(ftop), 'flags': flags,
            'captions': len(cues), 'preview': str(prev), 'sheet': str(sheet), 'tile': str(tile)}


def from_v2(day, reel, name):
    folder = kc.day_dir(day) / ('reel-%d' % reel)
    d = json.loads((folder / 'post.json').read_text())
    v = next((x for x in d.get('versions_v2', []) if x.get('name') == name or str(x.get('hook')) == name), None)
    if not v:
        raise SystemExit('no version %s in %s' % (name, folder / 'post.json'))
    words = json.loads((folder / v['words']).read_text())
    h = d['hooks'][v['hook'] - 1]
    return folder / v['file'], words, h.get('text_box'), d.get('cta_text_box') if v.get('has_cta') else None, v.get('cta_at'), v.get('hook_end')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--in', dest='src')
    ap.add_argument('--words')
    ap.add_argument('--headline')
    ap.add_argument('--cta')
    ap.add_argument('--cta-at', type=float)
    ap.add_argument('--hook-end', type=float)
    ap.add_argument('--from-v2', nargs=3, metavar=('DATE', 'REEL', 'NAME'))
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    if a.from_v2:
        src, words, headline, cta, cta_at, hook_end = from_v2(a.from_v2[0], int(a.from_v2[1]), a.from_v2[2])
    else:
        if not a.src or not a.words:
            raise SystemExit('give --in and --words, or --from-v2')
        src, headline, cta, cta_at, hook_end = Path(a.src), a.headline, a.cta, a.cta_at, a.hook_end
        words = json.loads(Path(a.words).read_text())
        words = words.get('words', words) if isinstance(words, dict) else words
        words = [w for w in words if w.get('type', 'word') == 'word']
    print(json.dumps(burn(src, words, headline, a.out, cta, cta_at, hook_end), indent=1))


if __name__ == '__main__':
    main()
