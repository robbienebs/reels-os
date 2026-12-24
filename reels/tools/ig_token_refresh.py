#!/usr/bin/env python3
"""Renew the Instagram Login token in config/instagram/credentials.json so it never lapses (launchd, weekly).

  python3 tools/ig_token_refresh.py            renew it
  python3 tools/ig_token_refresh.py --dry-run  check it, change nothing

Instagram Login long-lived tokens last 60 days and can be renewed once they are 24 h old and still valid. A Facebook
Login token is left alone. Never prints the token.
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit_config as kc  # noqa: E402
import notify  # noqa: E402


def call(url, token):
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            err = json.loads(e.read()).get('error', {})
        except ValueError:
            err = {}
        raise RuntimeError('Instagram API %s: %s' % (err.get('code', e.code), str(err.get('message', 'failed')).replace(token, '[REDACTED]')[:200]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()
    creds = kc.instagram_creds_path()
    c = json.loads(creds.read_text())
    if c.get('login') != 'instagram':
        print('not an Instagram Login token; nothing to renew')
        return
    tok = c['access_token']
    try:
        me = call('https://graph.instagram.com/%s/me?%s' % (c['api_version'], urllib.parse.urlencode({'fields': 'user_id,username', 'access_token': tok})), tok)
        if str(me.get('user_id')) != str(c['account_id']):
            raise RuntimeError('the token is for a different account')
        if a.dry_run:
            print('token valid for @%s; saved %s; last renewed %s' % (me.get('username'), c.get('saved_at'), c.get('refreshed_at')))
            return
        r = call('https://graph.instagram.com/refresh_access_token?%s' % urllib.parse.urlencode({'grant_type': 'ig_refresh_token', 'access_token': tok}), tok)
        now = kc.now()
        c.update({'access_token': r['access_token'], 'refreshed_at': now.isoformat(timespec='seconds'),
                  'expires_at': (now + timedelta(seconds=int(r.get('expires_in', 0)))).isoformat(timespec='seconds')})
        tmp = creds.with_suffix('.tmp')
        fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w') as f:
            json.dump(c, f)
        os.replace(str(tmp), str(creds))
        os.chmod(str(creds), 0o600)
        kc.run_log('ig-token', 'refreshed', 'Instagram token renewed, valid to %s' % c['expires_at'][:10])
        print('renewed; valid to %s' % c['expires_at'][:10])
    except RuntimeError as e:
        kc.run_log('ig-token', 'failed', str(e))
        notify.send('Instagram token renewal failed: %s. Reels cannot post until you reconnect (python3 tools/ig_connect.py).' % e)
        print(str(e), file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()
