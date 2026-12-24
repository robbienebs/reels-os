#!/usr/bin/env python3
"""Reels publisher: Instagram trial reels on the day's blocks through the API, plus the day's repost (workflows/posting.md).

  python3 tools/reels_publish.py plan --date D --groups posts/<filming day>/groups.json
  python3 tools/reels_publish.py tick [--now ISO] [--late-ok]     (launchd every 5 minutes)
  python3 tools/reels_publish.py status --date D
  python3 tools/reels_publish.py limit                            (Instagram's publishing quota for 24 h)

groups.json comes from tools/reel_takes.py --groups. Only the blocks the ramp gives posting day D are planned
(tools/ramp.py). Trial slots: media_type REELS, trial_params (instagram.graduation), share_to_feed false, the caption in
instagram.caption (empty by default). The repost slot is a regular reel kept off the grid.
Containers are made about instagram.lead_min minutes before each slot (they expire after 24 h), each slot publishes
within instagram.window_min minutes after its time, never twice.
No Trial reel option on the account yet (instagram.trials "auto"): a refused trial is posted as a regular reel, Reels
tab only, posts/account.json records it, and the first slot on instagram.retry_trials_on days tries a trial again.
REELS_PUBLISH_FAKE=1 swaps the API and the links for fakes; REELS_FAKE_NO_TRIALS=1 makes the fake refuse trials.
"""
import argparse
import fcntl
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit_config as kc  # noqa: E402
import notify  # noqa: E402
import ramp  # noqa: E402

FAKE = kc.FAKE
FAKE_NO_TRIALS = os.environ.get('REELS_FAKE_NO_TRIALS') == '1'
LEAD = timedelta(minutes=int(kc.get('instagram.lead_min', 120)))
WINDOW = timedelta(minutes=int(kc.get('instagram.window_min', 15)))
TRIAL_REFUSED = re.compile(r'trial', re.I)


def creds():
    return json.loads(kc.instagram_creds_path().read_text())


def api(path, payload=None):
    if FAKE:
        if path.endswith('/media'):
            if FAKE_NO_TRIALS and payload and payload.get('trial_params'):
                raise RuntimeError('Instagram API 100: Trial reels are not available for this account (fake)')
            return {'id': 'C' + secrets.token_hex(4)}
        if 'status_code' in path:
            return {'status_code': 'FINISHED', 'status': 'Finished: fake'}
        if path.endswith('/media_publish'):
            return {'id': 'M' + secrets.token_hex(4)}
        if 'content_publishing_limit' in path:
            return {'data': [{'config': {'quota_total': 50}, 'quota_usage': 0}]}
        mid = path.split('?')[0]
        return {'id': mid, 'permalink': 'https://www.instagram.com/reel/FAKE%s/' % mid,
                'media_product_type': 'REELS', 'is_shared_to_feed': False, 'timestamp': kc.now().isoformat()}
    c = creds()
    req = urllib.request.Request('https://%s/%s/%s' % (c['host'], c['api_version'], path),
                                 data=json.dumps(payload).encode() if payload is not None else None,
                                 headers={'Authorization': 'Bearer ' + c['access_token'], 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            err = json.loads(e.read()).get('error', {})
        except ValueError:
            err = {}
        msg = str(err.get('error_user_msg') or err.get('message', 'request failed')).replace(c['access_token'], '[REDACTED]')
        raise RuntimeError('Instagram API %s: %s' % (err.get('code', e.code), msg[:300]))


def sched_path(day):
    return kc.day_dir(day) / 'schedule.json'


def load(day):
    return kc.read_json(sched_path(day))


def save(day, d):
    kc.write_json(sched_path(day), d)


def log(status, note):
    if FAKE:
        print('log (fake): %s %s' % (status, note))
        return
    kc.run_log('reels-publish', status, note)


def at(day, hhmm):
    return kc.at(day, hhmm).isoformat()


def plan(day, groups_file):
    groups = json.loads(Path(groups_file).read_text())
    if sched_path(day).exists():
        raise SystemExit('%s exists; remove it first if the plan really changes' % sched_path(day))
    rp = ramp.plan(day)
    active = set(rp['blocks'])
    bm = ramp.blocks()
    slots, unused, n = [], [], 0
    for g in sorted([g for g in groups if 'block' in g], key=lambda g: g['block']):
        if g['block'] not in active:
            unused.append({'block': g['block'], 'group': g.get('group'), 'files': g['files']})
            continue
        times = bm[g['block']]['times']
        if len(g['files']) > len(times):
            raise SystemExit('block %d has %d files, only %d slots' % (g['block'], len(g['files']), len(times)))
        cov = g.get('cover_ms', kc.get('look.cover_ms', 1500))
        for i, f in enumerate(g['files']):
            if not resolve(f).exists():
                raise SystemExit('missing file: %s' % f)
            n += 1
            slots.append({'slot': n, 'at': at(day, times[i]), 'kind': 'trial', 'block': g['block'], 'group': g.get('group'),
                          'file': f, 'cover_ms': cov[i] if isinstance(cov, list) else cov, 'status': 'planned'})
    if kc.get('repost.enabled', True):
        for g in [g for g in groups if 'repost' in g]:
            n += 1
            slots.append({'slot': n, 'at': at(day, g.get('at', kc.get('repost.at', '15:20'))), 'kind': 'repost', 'block': None,
                          'group': 'repost', 'file': g['repost'], 'winner_key': g.get('winner_key'),
                          'cover_ms': g.get('cover_ms', 0), 'status': 'planned'})
    slots.sort(key=lambda s: s['at'])
    d = {'date': day, 'created': kc.now().isoformat(timespec='seconds'), 'ramp': rp, 'slots': slots}
    if unused:
        d['unused'] = unused
    save(day, d)
    print('%s: %d slots (step %d, blocks %s), first %s, last %s%s' % (
        sched_path(day), len(slots), rp['step'], rp['blocks'], slots[0]['at'] if slots else '-', slots[-1]['at'] if slots else '-',
        ', %d groups not in today\'s blocks' % len(unused) if unused else ''))


class MediaHandler(BaseHTTPRequestHandler):
    mapping = {}

    def log_message(self, *args):
        pass

    def do_HEAD(self):
        self.serve(False)

    def do_GET(self):
        self.serve(True)

    def serve(self, body):
        f = self.mapping.get(self.path.split('?', 1)[0])
        if f is None:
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
        self.send_response(status)
        self.send_header('Content-Type', 'image/jpeg' if f.suffix.lower() in ('.jpg', '.jpeg') else 'video/mp4')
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


class Tunnel:
    """A one-off cloudflared quick tunnel: the last resort. New names can take 5 to 15+ minutes to resolve, so it waits
    until Cloudflare's own nameserver has the name and the file answers before Instagram gets the link."""

    def __init__(self, files):
        self.nonce = secrets.token_urlsafe(32)
        self.suffixes = [Path(f).suffix.lower() or '.mp4' for f in files]
        MediaHandler.mapping = {'/%s/%d%s' % (self.nonce, i, self.suffixes[i]): Path(f) for i, f in enumerate(files)}
        self.url = None
        self.server = self.proc = self.logf = None
        if FAKE:
            self.url = 'https://fake.trycloudflare.com'
            return
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), MediaHandler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        port = self.server.server_address[1]
        logp = kc.cache_dir() / 'tunnel.log'
        ns = (subprocess.run(['dig', '+short', 'NS', 'trycloudflare.com'], capture_output=True, text=True).stdout.split() or ['kevin.ns.cloudflare.com.'])[0]
        for attempt in range(3):
            self.url, self.proc = None, None
            self.logf = logp.open('w')
            self.proc = subprocess.Popen([kc.tool('cloudflared'), 'tunnel', '--url', 'http://127.0.0.1:%d' % port, '--no-autoupdate',
                                          '--protocol', 'http2'], stdout=self.logf, stderr=self.logf)
            for _ in range(60):
                m = re.search(r'https://[a-z0-9-]+\.trycloudflare\.com', logp.read_text())
                if m:
                    self.url = m[0]
                    break
                if self.proc.poll() is not None:
                    break
                time.sleep(1)
            live = False
            if self.url:
                host = self.url.replace('https://', '')
                deadline = time.time() + 480
                while time.time() < deadline and not live:
                    ips = subprocess.run(['dig', '+short', '@' + ns, host], capture_output=True, text=True).stdout.split()
                    if ips:
                        code = subprocess.run(['curl', '-s', '-o', '/dev/null', '-w', '%{http_code}', '-m', '20', '-r', '0-0',
                                               '--resolve', '%s:443:%s' % (host, ips[0]), self.link(0)], capture_output=True, text=True).stdout.strip()
                        live = code in ('200', '206')
                    if not live:
                        time.sleep(10)
            if live:
                time.sleep(30)
                return
            self.proc.terminate()
            self.logf.close()
        self.proc = None
        self.close()
        raise RuntimeError('temporary video link never came online (3 links, 8 min each)')

    def link(self, i):
        return '%s/%s/%d%s' % (self.url, self.nonce, i, self.suffixes[i] if i < len(self.suffixes) else '.mp4')

    def close(self):
        if self.proc:
            self.proc.terminate()
        if self.server:
            self.server.shutdown()
        if self.logf and not self.logf.closed:
            self.logf.close()


class LinkSet:
    """Public links for the Instagram API's video_url, tried in media_link.order:
    gcs (tools/gcs_link.py, your Google Cloud Storage bucket, one-hour signed links), daily (tools/media_link.py, one
    tunnel kept up all day, only when media_link.daily_enabled), once (a one-off tunnel)."""

    def __init__(self, files):
        self.files, self.urls, self.tunnel, self.staged, self.gcs = list(files), [], None, [], []
        self.via, self.errors = None, []
        if FAKE:
            self.tunnel = Tunnel(self.files)
            self.via = 'fake'
            return
        for way in kc.get('media_link.order', ['gcs', 'daily', 'once']):
            try:
                if way == 'gcs' and kc.get('media_link.gcs_bucket'):
                    for f in self.files:
                        r = subprocess.run([kc.python(), str(kc.TOOLS / 'gcs_link.py'), 'upload', str(f)],
                                           capture_output=True, text=True, timeout=900)
                        o = json.loads(r.stdout.strip().splitlines()[-1]) if r.returncode == 0 and r.stdout.strip() else None
                        if not o:
                            raise RuntimeError('gcs upload failed: %s' % (r.stderr or r.stdout)[-300:])
                        self.gcs.append(o['name'])
                        self.urls.append(o['url'])
                    self.via = 'google storage'
                    return
                if way == 'daily' and kc.get('media_link.daily_enabled', False):
                    import media_link
                    for f in self.files:
                        u = media_link.stage(f)
                        if not u:
                            raise RuntimeError('daily link not live')
                        self.urls.append(u)
                        self.staged.append(media_link.STAGE / u.rsplit('/', 1)[1])
                    self.via = 'daily link'
                    return
                if way == 'once':
                    self.tunnel = Tunnel(self.files)
                    self.via = 'one-off tunnel'
                    return
            except Exception as e:
                self.errors.append('%s: %s' % (way, str(e)[:200]))
                self._undo()
        raise RuntimeError('no public video link: ' + '; '.join(self.errors or ['media_link.order has no usable way']))

    def _undo(self):
        for name in self.gcs:
            subprocess.run([kc.python(), str(kc.TOOLS / 'gcs_link.py'), 'delete', name], capture_output=True, text=True, timeout=120)
        for f in self.staged:
            if f.exists():
                f.unlink()
        self.urls, self.staged, self.gcs = [], [], []

    def link(self, i):
        return self.urls[i] if self.urls else self.tunnel.link(i)

    def close(self):
        self._undo()
        if self.tunnel:
            self.tunnel.close()


def resolve(f):
    p = Path(f)
    return p if p.is_absolute() else kc.PROJECT / p


def trials_mode(day):
    mode = kc.get('instagram.trials', 'auto')
    if mode is True or mode == 'true':
        return True
    if mode is False or mode == 'false':
        return False
    acct = kc.account()
    if acct.get('trials') is False:
        retry_day = str(kc.get('instagram.retry_trials_on', 'mon')).lower()[:3]
        if ramp.DAY_NAMES[datetime.fromisoformat(day).weekday()] == retry_day and acct.get('retried_on') != day:
            return 'retry'
        return False
    return True


def payload_for(s, use_trial, link):
    p = {'media_type': 'REELS', 'video_url': link, 'caption': kc.get('instagram.caption', '') or '',
         'share_to_feed': bool(kc.get('instagram.share_to_feed', False))}
    if use_trial:
        p['trial_params'] = {'graduation_strategy': kc.get('instagram.graduation', 'MANUAL')}
    if s.get('cover_ms'):
        p['thumb_offset'] = int(s['cover_ms'])
    return p


def set_trials(value, note, day=None):
    acct = kc.account()
    before = acct.get('trials')
    acct['trials'] = value
    acct['trials_checked'] = kc.now().isoformat(timespec='seconds')
    if day:
        acct['retried_on'] = day
    if note:
        acct['trials_note'] = note
    kc.save_account(acct)
    if before is not value:
        if value is False:
            notify.send('No Trial reel option on this account yet: today posts as regular reels, Reels tab only. '
                        'They switch back on their own once Instagram takes a trial again.')
        elif before is False:
            notify.send('Trial reels are working again on this account; back to trial reels.')


def prepare(day, d, due):
    acct = creds()['account_id'] if not FAKE else 'FAKEACCT'
    tun = LinkSet([resolve(s['file']) for s in due])
    if d.get('link_via') != tun.via:
        d['link_via'] = tun.via
    try:
        made = []
        mode = trials_mode(day)
        for i, s in enumerate(due):
            use_trial = s['kind'] == 'trial' and mode in (True, 'retry')
            try:
                r = api('%s/media' % acct, payload_for(s, use_trial, tun.link(i)))
                if use_trial and mode == 'retry':
                    set_trials(True, 'a trial was accepted on %s' % day, day)
                    mode = True
            except RuntimeError as e:
                if use_trial and kc.get('instagram.trials', 'auto') == 'auto' and TRIAL_REFUSED.search(str(e)):
                    set_trials(False, str(e)[:200], day)
                    mode = False
                    try:
                        r = api('%s/media' % acct, payload_for(s, False, tun.link(i)))
                        s['kind'], s['trial_refused'] = 'regular', str(e)[:200]
                    except RuntimeError as e2:
                        s['status'], s['error'] = 'failed', str(e2)
                        save(day, d)
                        continue
                else:
                    s['status'], s['error'] = 'failed', str(e)
                    save(day, d)
                    continue
            if s['kind'] == 'trial' and not use_trial:
                s['kind'] = 'regular'
            s['container_id'], s['container_created_at'], s['status'] = r['id'], kc.now().isoformat(timespec='seconds'), 'container'
            save(day, d)
            made.append(s)
        deadline = time.time() + (5 if FAKE else 900)
        while made and time.time() < deadline:
            for s in list(made):
                r = api('%s?fields=status_code,status' % s['container_id'])
                code = r.get('status_code')
                if code == 'FINISHED':
                    s['status'] = 'ready'
                    made.remove(s)
                elif code in ('ERROR', 'EXPIRED'):
                    s['status'], s['error'] = 'failed', 'container %s: %s' % (code, r.get('status'))
                    made.remove(s)
                save(day, d)
            if made:
                time.sleep(0 if FAKE else 20)
        for s in made:
            s['status'], s['error'] = 'failed', 'container never finished processing'
        save(day, d)
    finally:
        tun.close()


def publish(day, d, s):
    acct = creds()['account_id'] if not FAKE else 'FAKEACCT'
    r = api('%s?fields=status_code,status' % s['container_id'])
    if r.get('status_code') != 'FINISHED':
        s['status'], s['error'] = 'failed', 'container not ready at publish time: %s' % r
        save(day, d)
        return
    s['publish_attempted_at'] = kc.now().isoformat(timespec='seconds')
    save(day, d)
    r = api('%s/media_publish' % acct, {'creation_id': s['container_id']})
    s['media_id'], s['published_at'], s['status'] = r['id'], kc.now().isoformat(timespec='seconds'), 'published'
    save(day, d)
    rb = api('%s?fields=id,permalink,media_product_type,is_shared_to_feed,timestamp' % s['media_id'])
    s['permalink'], s['readback'] = rb.get('permalink'), rb
    save(day, d)


def tick(override=None, late_ok=False):
    if override:
        os.environ['REELS_NOW'] = override
    kc.posts_dir().mkdir(parents=True, exist_ok=True)
    lockf = (kc.posts_dir() / '.reels-publish.lock').open('w')
    try:
        fcntl.flock(lockf, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return
    now = kc.now(override)
    day = now.date().isoformat()
    d = load(day)
    if not d:
        return
    problems = []
    for s in d['slots']:
        if s['status'] == 'failed' and not s.get('publish_attempted_at') and s.get('retries', 0) < 3 \
                and now < datetime.fromisoformat(s['at']) - timedelta(minutes=10):
            s['retries'] = s.get('retries', 0) + 1
            s['last_error'] = s.pop('error', None)
            s['status'] = 'planned'
            save(day, d)
    due = [s for s in d['slots'] if s['status'] == 'planned' and datetime.fromisoformat(s['at']) - LEAD <= now <= datetime.fromisoformat(s['at']) + WINDOW]
    if due:
        try:
            prepare(day, d, due)
        except RuntimeError as e:
            for s in due:
                if s['status'] == 'planned':
                    s['status'], s['error'] = 'failed', str(e)
            save(day, d)
        problems += ['slot %d (%s): %s' % (s['slot'], s['at'][11:16], s['error']) for s in due if s['status'] == 'failed'
                     and (s.get('retries', 0) >= 3 or now >= datetime.fromisoformat(s['at']) - timedelta(minutes=10))]
    now = kc.now(override)
    for s in d['slots']:
        t = datetime.fromisoformat(s['at'])
        if s['status'] == 'planned' and now > t + WINDOW:
            s['status'], s['error'] = 'missed', 'no container before the slot (Mac asleep or the publisher off?)'
            save(day, d)
            problems.append('slot %d (%s) missed: no container was made in time' % (s['slot'], s['at'][11:16]))
            continue
        if s['status'] == 'container':
            r = api('%s?fields=status_code,status' % s['container_id'])
            if r.get('status_code') == 'FINISHED':
                s['status'] = 'ready'
                save(day, d)
        if s['status'] != 'ready' or s.get('publish_attempted_at') or now < t:
            continue
        if now > t + WINDOW and not late_ok:
            s['status'], s['error'] = 'missed', 'tick came %d min after the slot' % ((now - t).seconds // 60)
            save(day, d)
            problems.append('slot %d (%s) missed its time; not published late' % (s['slot'], s['at'][11:16]))
            continue
        try:
            publish(day, d, s)
            log('published', '%s slot %d %s %s %s' % (day, s['slot'], s.get('group'), Path(s['file']).name, s.get('permalink')))
        except RuntimeError as e:
            s['status'], s['error'] = 'failed', str(e)
            save(day, d)
            problems.append('slot %d (%s): %s' % (s['slot'], s['at'][11:16], e))
    for p in problems:
        log('failed', '%s %s' % (day, p))
    if problems:
        notify.send('Reels publisher, %s: %s' % (day, '; '.join(problems)))


def status(day):
    d = load(day)
    if not d:
        print('no schedule for %s' % day)
        return
    r = d.get('ramp') or {}
    print('%s: step %s, blocks %s, link %s' % (day, r.get('step'), r.get('blocks'), d.get('link_via') or '-'))
    for s in d['slots']:
        print('%2d %s %-7s %-22s %-10s %s %s' % (s['slot'], s['at'][11:16], s['kind'], s.get('group') or '', s['status'],
                                                s.get('permalink') or '', s.get('error') or ''))


def limit():
    acct = creds()['account_id'] if not FAKE else 'FAKEACCT'
    print(json.dumps(api('%s/content_publishing_limit?fields=config,quota_usage' % acct)))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('plan')
    s.add_argument('--date', required=True)
    s.add_argument('--groups', required=True)
    s = sub.add_parser('tick')
    s.add_argument('--now')
    s.add_argument('--late-ok', action='store_true')
    s = sub.add_parser('status')
    s.add_argument('--date', required=True)
    sub.add_parser('limit')
    a = ap.parse_args()
    if a.cmd == 'plan':
        plan(a.date, a.groups)
    elif a.cmd == 'tick':
        tick(a.now, a.late_ok)
    elif a.cmd == 'status':
        status(a.date)
    else:
        limit()


if __name__ == '__main__':
    main()
