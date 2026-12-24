#!/usr/bin/env python3
"""One review page for a filming day's burned versions, to check them on a phone or computer before they post.

  python3 tools/reels_review.py build --date D      writes posts/D/review.html
  python3 tools/reels_review.py serve               serves posts/ on 127.0.0.1:<review.port, default 3120>: /D/review.html

The page loads paused (no autoplay), lists every version by spot and hook with its text line and spoken hook, jumps
to hook, body and CTA, shows the lip sync result (tools/av_sync_check.py), and can overlay the Reels safe zones.
The server answers byte ranges so the videos seek, and only listens on this computer.
"""
import argparse
import json
import os
import re
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit_config as kc  # noqa: E402

PORT = int(kc.get('review.port', 3120))

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Reels %(date)s</title>
<style>
:root{color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;padding:16px;min-height:100vh;background:#111;color:#eee;font:15px/1.4 -apple-system,system-ui,sans-serif;display:flex;flex-wrap:wrap;gap:24px;justify-content:center;align-items:flex-start}
.stage{position:relative;width:min(100%%,calc((100vh - 32px)*9/16));aspect-ratio:9/16}
video{display:block;width:100%%;height:100%%;background:#000;border-radius:8px}
.guide{position:absolute;inset:0;pointer-events:none}
.band{position:absolute;background:rgba(255,40,40,.34)}
.tile{position:absolute;left:0;right:0;top:12.5%%;bottom:12.5%%;border-top:2px dashed #ffd400;border-bottom:2px dashed #ffd400}
aside{width:360px;max-width:100%%}
h1{font-size:18px;margin:0 0 4px}
h2{font-size:13px;font-weight:600;color:#999;text-transform:uppercase;letter-spacing:.04em;margin:18px 0 8px}
p{color:#aaa;margin:0 0 12px}
button{display:flex;justify-content:space-between;gap:10px;width:100%%;padding:9px 12px;margin:0 0 6px;background:#1e1e1e;border:1px solid #333;border-radius:6px;color:inherit;font:inherit;text-align:left;cursor:pointer}
button:hover{background:#2a2a2a}
button.on{border-color:#ff3351;background:#2a1418}
.v b{color:#ff3351;font-variant-numeric:tabular-nums;white-space:nowrap}
.v span{flex:1}
.v em{display:block;font-style:normal;color:#bbb;font-size:13px}
small{color:#888;font-variant-numeric:tabular-nums;white-space:nowrap}
.row{display:flex;gap:6px}.row button{justify-content:center}
a{color:#aaa}
</style></head><body>
<div class="stage"><video id="v" controls playsinline preload="metadata"></video>
<div class="guide" id="guide" hidden><div class="band" style="left:0;right:0;top:0;height:10%%"></div><div class="band" style="left:0;right:0;bottom:0;height:18%%"></div><div class="band" style="right:0;top:55%%;bottom:18%%;width:14%%"></div><div class="tile"></div></div></div>
<aside>
<h1>Reels filmed %(day_label)s</h1>
<p id="info"></p>
<div id="list"></div>
<h2>Jump to</h2>
<div class="row" id="jump"></div>
<button id="safe"><span>Show Reels safe zones</span></button>
<p style="margin-top:10px"><small style="white-space:normal">Red: covered by Instagram's Reels interface. Dashed: the 3:4 crop on your profile grid.</small></p>
<p><a id="dl" download>Download this version</a></p>
</aside>
<script>
const items=%(items)s;
const v=document.getElementById('v'),list=document.getElementById('list'),jump=document.getElementById('jump'),info=document.getElementById('info'),dl=document.getElementById('dl');
let cur=null;
function show(i,t){cur=items[i];if(!cur)return;v.src=cur.src;v.load();if(t)v.addEventListener('loadedmetadata',()=>{v.currentTime=t},{once:true});
document.querySelectorAll('.v').forEach((b,k)=>b.classList.toggle('on',k===i));
info.textContent=cur.label+' | '+cur.secs+' s | lip sync '+cur.sync;
dl.href=cur.src;dl.setAttribute('download',cur.file);
jump.innerHTML='';cur.parts.forEach(p=>{const b=document.createElement('button');b.textContent=p[0];b.onclick=()=>{v.currentTime=p[1]};jump.appendChild(b)});
history.replaceState(null,'','#'+cur.id)}
let group='';
items.forEach((it,i)=>{if(it.group!==group){group=it.group;const h=document.createElement('h2');h.textContent=group;list.appendChild(h)}
const b=document.createElement('button');b.className='v';b.innerHTML='<b>Hook '+it.hook+'</b><span>'+it.text+'<em>'+it.say+'</em></span><small>'+it.secs+' s</small>';b.onclick=()=>show(i);list.appendChild(b)});
document.getElementById('safe').onclick=e=>{const g=document.getElementById('guide');g.hidden=!g.hidden;e.currentTarget.classList.toggle('on',!g.hidden)};
if(!items.length)info.textContent='No burned versions yet.';
const start=Math.max(0,items.findIndex(x=>'#'+x.id===location.hash));show(start);
</script></body></html>
"""


def esc(s):
    return (s or '').replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def spot_labels():
    out = {'experiment': 'Experiment'}
    for s in kc.get('filming.spots', []) or []:
        if isinstance(s, dict) and s.get('id'):
            out[str(s['id'])] = s.get('label') or str(s['id'])
    return out


def build(day):
    folder = kc.day_dir(day)
    labels = spot_labels()
    order = {sid: i for i, sid in enumerate(labels) if sid != 'experiment'}
    order['experiment'] = len(order)
    items = []
    for pf in sorted(folder.glob('reel-*/post.json'), key=lambda p: int(re.sub(r'\D', '', p.parent.name) or 0)):
        d = json.loads(pf.read_text())
        rel = pf.parent.name
        for v in sorted(d.get('versions_v2', []), key=lambda v: (order.get(v.get('spot'), 99), v['hook'])):
            if not v.get('burned') or not (folder / rel / v['burned']).exists():
                continue
            hooks = d.get('hooks') or []
            h = hooks[v['hook'] - 1] if 0 < v['hook'] <= len(hooks) else {}
            f = folder / rel / v['burned']
            parts = [['Hook', 0.0]]
            if v.get('hook_end'):
                parts.append(['Body', round(v['hook_end'], 2)])
            if v.get('cta_at'):
                parts.append(['CTA', round(v['cta_at'], 2)])
            sync = v.get('sync') or {}
            title = d.get('title') or rel
            spot = labels.get(v.get('spot'), v.get('spot') or '')
            items.append({'id': '%s-%s' % (rel, v['name']), 'group': '%s, %s' % (title, spot),
                          'hook': v['hook'], 'text': esc(h.get('text_box')), 'say': esc(h.get('say')), 'secs': '%.0f' % v['seconds'],
                          'src': '%s/%s?v=%d' % (rel, v['burned'], int(f.stat().st_mtime)), 'file': '%s %s.mp4' % (title, v['name']),
                          'label': '%s, hook %d' % (spot, v['hook']), 'parts': parts,
                          'sync': ('%.0f ms, OK' % sync['max_skew_ms']) if sync.get('ok') else ('not checked' if not sync else 'FAIL')})
    page = PAGE % {'date': day, 'day_label': day, 'items': json.dumps(items).replace('</', '<\\/')}
    out = folder / 'review.html'
    out.write_text(page)
    print('%s (%d versions)' % (out, len(items)))
    print('serve: python3 tools/reels_review.py serve, then http://127.0.0.1:%d/%s/review.html' % (PORT, day))


class Handler(SimpleHTTPRequestHandler):
    root = '.'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=self.root, **kwargs)

    def send_head(self):
        path = self.translate_path(self.path)
        if not os.path.isfile(path):
            return super().send_head()
        f = open(path, 'rb')
        size = os.fstat(f.fileno()).st_size
        m = re.fullmatch(r'bytes=(\d+)-(\d*)', self.headers.get('Range', ''))
        self.remaining = None
        if m:
            start = int(m[1])
            end = min(int(m[2]) if m[2] else size - 1, size - 1)
            if start >= size:
                f.close()
                self.send_error(416)
                return None
            self.send_response(206)
            self.send_header('Content-Range', 'bytes %d-%d/%d' % (start, end, size))
            f.seek(start)
            self.remaining = end - start + 1
        else:
            self.send_response(200)
        self.send_header('Content-type', self.guess_type(path))
        self.send_header('Content-Length', str(self.remaining if self.remaining is not None else size))
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Cache-Control', 'no-cache')
        self.end_headers()
        return f

    def copyfile(self, source, out):
        if self.remaining is None:
            return super().copyfile(source, out)
        n = self.remaining
        while n:
            data = source.read(min(n, 262144))
            if not data:
                break
            out.write(data)
            n -= len(data)

    def log_message(self, *args):
        pass


def serve():
    Handler.root = str(kc.posts_dir())
    print('http://127.0.0.1:%d/<date>/review.html (Ctrl-C stops it)' % PORT, flush=True)
    ThreadingHTTPServer(('127.0.0.1', PORT), Handler).serve_forever()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['build', 'serve'])
    ap.add_argument('--date')
    a = ap.parse_args()
    if a.cmd == 'build':
        if not a.date:
            raise SystemExit('build needs --date')
        build(a.date)
    else:
        serve()


if __name__ == '__main__':
    main()
