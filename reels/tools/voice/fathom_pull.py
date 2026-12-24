#!/usr/bin/env python3
"""Optional: pull your own Fathom calls, with transcripts, into voice-data/recordings/fathom/ for voice_ingest.py.

  python3 tools/voice/fathom_pull.py [--all] [--since YYYY-MM-DD] [--max-pages N]

Needs FATHOM_API_KEY (your key from Fathom's settings) in your OS .env; you add it there, never in a chat.
New calls only: after the first full pull it stops at the first page with nothing new. --all fetches everything
again and overwrites. --since skips calls before that day. Fathom's heavy requests are rate limited (about 10 a
minute); the script waits on its own. It uses curl because macOS Python 3.9 cannot reach this API over TLS.
Each call is saved as <recording_id>.json with its title, times, who recorded it and the transcript, nothing else.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit_config as kc  # noqa: E402
import voice_ingest as vi  # noqa: E402

API = 'https://api.fathom.ai/external/v1/meetings'
OUT = vi.INBOX / 'fathom'
STATE = OUT / '.pull-state.json'
KEEP = ('recording_id', 'title', 'meeting_title', 'url', 'share_url', 'created_at', 'scheduled_start_time',
        'scheduled_end_time', 'recording_start_time', 'recording_end_time', 'recorded_by', 'transcript')


def base_url():
    # Tests point this at a local fake server; nothing else may redirect the key.
    alt = os.environ.get('FATHOM_API_BASE', '')
    return alt if alt.startswith(('http://127.0.0.1', 'http://localhost')) else API


def curl():
    return '/usr/bin/curl' if os.path.exists('/usr/bin/curl') else (shutil.which('curl') or 'curl')


def seconds(v, default):
    v = (v or '').strip()
    return int(v) if v.isdigit() else default


def split_response(out):
    head, _, body = out.replace('\r\n', '\n').partition('\n\n')
    while body.startswith('HTTP/'):
        head, _, body = body.partition('\n\n')
    lines = head.split('\n')
    try:
        status = int(lines[0].split()[1])
    except (IndexError, ValueError):
        status = 0
    headers = {l.split(':', 1)[0].strip().lower(): l.split(':', 1)[1].strip() for l in lines[1:] if ':' in l}
    return status, headers, body


def get(url, key):
    hdr = 'X-Api-Key: %s\nUser-Agent: reels-os-voice\nAccept: application/json\n' % key
    for attempt in range(8):
        p = subprocess.run([curl(), '-sS', '--max-time', '120', '-H', '@-', '-D', '-', url], input=hdr,
                           capture_output=True, encoding='utf-8', errors='replace')
        if p.returncode:
            wait = 10 * (attempt + 1)
            print('curl failed (%s); trying again in %d s' % (p.stderr.strip()[:160], wait), flush=True)
            time.sleep(wait)
            continue
        status, headers, body = split_response(p.stdout)
        if status == 429:
            wait = seconds(headers.get('retry-after'), 60) + 1
            print('Fathom asked to slow down; waiting %d s' % wait, flush=True)
            time.sleep(wait)
            continue
        if status >= 500 or status == 0:
            time.sleep(10 * (attempt + 1))
            continue
        if status in (401, 403):
            raise SystemExit('Fathom refused the key (%d). Check FATHOM_API_KEY in your .env.' % status)
        if status >= 400:
            raise SystemExit('Fathom answered %d: %s' % (status, body.strip()[:200]))
        if headers.get('ratelimit-remaining') == '0':
            time.sleep(seconds(headers.get('ratelimit-reset'), 60) + 1)
        try:
            return json.loads(body)
        except ValueError:
            raise SystemExit('Fathom sent something that is not JSON: %s' % body.strip()[:200])
    raise SystemExit('Fathom: gave up after 8 tries')


def main():
    ap = argparse.ArgumentParser(description='Pull your Fathom calls with transcripts into voice-data/recordings/fathom/.')
    ap.add_argument('--all', action='store_true', help='fetch every call again and overwrite')
    ap.add_argument('--since', default='', help='skip calls before this day (YYYY-MM-DD)')
    ap.add_argument('--max-pages', type=int, default=0, help='stop after this many pages')
    a = ap.parse_args()
    key = kc.env('FATHOM_API_KEY')
    if not key:
        raise SystemExit('No FATHOM_API_KEY. Add a line FATHOM_API_KEY=... to your OS .env yourself, then run this again.')
    OUT.mkdir(parents=True, exist_ok=True)
    state = {}
    if STATE.exists():
        try:
            state = json.loads(STATE.read_text(encoding='utf-8'))
        except ValueError:
            state = {}
    stop_early = not a.all and bool(state.get('complete'))
    params, cursor = {'include_transcript': 'true'}, None
    pages = saved = had = older = empty = 0
    finished = False
    while True:
        if cursor:
            params['cursor'] = cursor
        data = get(base_url() + '?' + urllib.parse.urlencode(params), key)
        pages += 1
        items = [m for m in (data.get('items') or []) if isinstance(m, dict)]
        new_here = had_here = older_here = 0
        for m in items:
            rid = m.get('recording_id')
            if rid is None:
                continue
            day = str(m.get('recording_start_time') or m.get('created_at') or '')[:10]
            if a.since and day and day < a.since:
                older += 1
                older_here += 1
                continue
            path = OUT / ('%s.json' % rid)
            if path.exists() and not a.all:
                had += 1
                had_here += 1
                continue
            if not m.get('transcript'):
                empty += 1
                continue
            tmp = path.with_name(path.name + '.tmp')
            tmp.write_text(json.dumps({k: m[k] for k in KEEP if k in m}, ensure_ascii=False), encoding='utf-8')
            os.replace(str(tmp), str(path))
            saved += 1
            new_here += 1
        print('page %d: %d new so far, %d already here, %d before --since, %d without a transcript'
              % (pages, saved, had, older, empty), flush=True)
        cursor = data.get('next_cursor')
        if not cursor:
            finished = True
            break
        if a.max_pages and pages >= a.max_pages:
            break
        if stop_early and had_here and not new_here:
            break
        if a.since and items and older_here == len(items):
            break
    if finished and not a.since:
        STATE.write_text(json.dumps({'complete': True, 'at': vi.stamp()}) + '\n',
                         encoding='utf-8')
    total = sum(1 for p in OUT.glob('*.json') if not p.name.startswith('.'))
    print('done: %d new calls saved, %d already here, %d in %s' % (saved, had, total, OUT))
    print('Next: python3 tools/voice/voice_ingest.py scan')


if __name__ == '__main__':
    main()
