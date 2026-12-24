#!/usr/bin/env python3
"""One public link for the whole day, for the Instagram API's video_url (the fallback after Google Cloud Storage).

Instagram's content API only takes a public URL and downloads the file itself. A fresh cloudflared quick-tunnel name
can take 5 to 15+ minutes to come online, so making one per post is slow and fails. This keeps ONE tunnel up all day
(launchd job <launchd_prefix>.media-link, KeepAlive), checks that it answers through Cloudflare, and the publisher
stages files into it. Opt-in only (media_link.daily_enabled), because it puts a local folder on the internet: only
files in .cache/ig-staging are served, under a random path that changes every restart, and they're deleted after 24 h.

  python3 tools/media_link.py serve       run the server and the tunnel (the launchd job runs this)
  python3 tools/media_link.py status      print the state file
  python3 tools/media_link.py stage FILE  stage a file and print its public URL (checks it answers first)
"""
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit_config as kc  # noqa: E402

CACHE = kc.PROJECT / '.cache'
STAGE = CACHE / 'ig-staging'
STATE = CACHE / 'ig-link.json'
LOG = CACHE / 'ig-link-tunnel.log'
PORT = int(kc.get('media_link.daily_port', 18911))


def now():
    return datetime.now().astimezone().isoformat(timespec='seconds')


def save(d):
    kc.write_json(STATE, d)


def load():
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {}


class Handler(BaseHTTPRequestHandler):
    nonce = ''

    def log_message(self, *args):
        pass

    def do_HEAD(self):
        self.serve(False)

    def do_GET(self):
        self.serve(True)

    def serve(self, body):
        parts = self.path.split('?', 1)[0].strip('/').split('/')
        if len(parts) != 2 or parts[0] != self.nonce or '..' in parts[1] or parts[1].startswith('.'):
            self.send_error(404)
            return
        f = STAGE / parts[1]
        if not f.is_file():
            self.send_error(404)
            return
        size = f.stat().st_size
        start, end, status = 0, size - 1, 200
        m = re.fullmatch(r'bytes=(\d+)-(\d*)', self.headers.get('Range', ''))
        if m:
            start, end, status = int(m[1]), min(int(m[2]) if m[2] else end, end), 206
            if start > end:
                self.send_error(416)
                return
        ctype = {'.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png'}.get(f.suffix.lower(), 'video/mp4')
        self.send_response(status)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(end - start + 1))
        self.send_header('Accept-Ranges', 'bytes')
        if status == 206:
            self.send_header('Content-Range', 'bytes %d-%d/%d' % (start, end, size))
        self.end_headers()
        if body:
            try:
                with f.open('rb') as fh:
                    fh.seek(start)
                    left = end - start + 1
                    while left:
                        b = fh.read(min(left, 262144))
                        if not b:
                            break
                        self.wfile.write(b)
                        left -= len(b)
            except (BrokenPipeError, ConnectionResetError):
                pass


def nameserver():
    r = subprocess.run(['dig', '+short', 'NS', 'trycloudflare.com'], capture_output=True, text=True).stdout.split()
    return r[0] if r else 'kevin.ns.cloudflare.com.'


def answers(url, ns):
    host = url.split('/')[2]
    ips = subprocess.run(['dig', '+short', '@' + ns, host], capture_output=True, text=True).stdout.split()
    if not ips:
        return False
    code = subprocess.run(['curl', '-s', '-o', '/dev/null', '-w', '%{http_code}', '-m', '20', '-r', '0-0',
                           '--resolve', '%s:443:%s' % (host, ips[0]), url], capture_output=True, text=True).stdout.strip()
    return code in ('200', '206')


def clean_stage():
    cutoff = time.time() - 24 * 3600
    for f in STAGE.glob('*'):
        if f.name != 'probe.bin' and f.is_file() and f.stat().st_mtime < cutoff:
            f.unlink()


def serve():
    STAGE.mkdir(parents=True, exist_ok=True)
    (STAGE / 'probe.bin').write_bytes(b'ok\n')
    Handler.nonce = secrets.token_urlsafe(24)
    srv = ThreadingHTTPServer(('127.0.0.1', PORT), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    ns = nameserver()
    restarts = 0
    while True:
        logf = LOG.open('w')
        proc = subprocess.Popen([kc.tool('cloudflared'), 'tunnel', '--url', 'http://127.0.0.1:%d' % PORT, '--no-autoupdate', '--protocol', 'http2'],
                                stdout=logf, stderr=logf)
        url = None
        for _ in range(60):
            m = re.search(r'https://[a-z0-9-]+\.trycloudflare\.com', LOG.read_text())
            if m:
                url = m[0]
                break
            if proc.poll() is not None:
                break
            time.sleep(1)
        state = {'url': url, 'nonce': Handler.nonce, 'live': False, 'started_at': now(), 'restarts': restarts, 'pid': os.getpid()}
        save(state)
        probe = '%s/%s/probe.bin' % (url, Handler.nonce) if url else None
        deadline = time.time() + 1200
        while url and time.time() < deadline and proc.poll() is None:
            if answers(probe, ns):
                state.update(live=True, live_at=now(), checked_at=now())
                save(state)
                break
            time.sleep(15)
        fails = 0
        while state.get('live') and proc.poll() is None:
            time.sleep(120)
            if answers(probe, ns):
                fails = 0
                state['checked_at'] = now()
            else:
                fails += 1
                if fails >= 3:
                    state['live'] = False
            save(state)
            clean_stage()
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
        logf.close()
        restarts += 1
        time.sleep(5)


def stage(path):
    s = load()
    if not s.get('live') or not s.get('url'):
        return None
    checked = datetime.fromisoformat(s.get('checked_at', '1970-01-01T00:00:00+00:00'))
    if (datetime.now().astimezone() - checked).total_seconds() > 600:
        return None
    path = Path(path)
    name = secrets.token_urlsafe(12) + path.suffix.lower()
    STAGE.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(str(path), str(STAGE / name))
    url = '%s/%s/%s' % (s['url'], s['nonce'], name)
    if not answers(url, nameserver()):
        (STAGE / name).unlink()
        return None
    return url


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'status'
    if cmd == 'serve':
        serve()
    elif cmd == 'stage':
        print(stage(sys.argv[2]) or 'daily link not live')
    else:
        print(json.dumps(load(), indent=1))


if __name__ == '__main__':
    main()
