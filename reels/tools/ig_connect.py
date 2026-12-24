#!/usr/bin/env python3
"""Connect your Instagram account once: a page on your own Mac where YOU paste your token (setup/06-instagram.md).

  python3 tools/ig_connect.py          then open http://localhost:3055/ in your browser

The page checks the token with Instagram, shows the username it belongs to, and saves it only when that matches the
username you typed. It's saved in your OS root at config/instagram/credentials.json (readable only by your macOS user,
kept out of git). Your AI never sees or types the token. Nothing is published.
"""
import json
import os
import secrets
import sys
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit_config as kc  # noqa: E402

CONFIG = kc.instagram_creds_path()
NONCE = secrets.token_urlsafe(32)
PORT = int(kc.get('instagram.connect_port', 3055))
VERSION = kc.get('instagram.api_version', 'v26.0')
PAGE = '''<!doctype html><meta name="viewport" content="width=device-width"><title>Connect Instagram</title>
<style>body{font:17px system-ui;background:#131313;color:#eee;max-width:640px;margin:50px auto;padding:24px}
input,select,button{box-sizing:border-box;width:100%;padding:12px;margin:8px 0 22px;font:inherit}a{color:#a7caff}small{color:#bbb}</style>
<h1>Connect Instagram</h1>
<p>This checks a Meta access token for your professional Instagram account and saves it privately on this Mac. It does not publish anything.</p>
<form method="post" action="/connect"><input type="hidden" name="nonce" value="NONCE">
<label>Your Instagram username<input name="username" required autocomplete="off" placeholder="yourhandle"></label>
<label>Token type<select name="login"><option value="instagram">Instagram Login token</option><option value="facebook">Facebook Login / Page token</option></select></label>
<label>Access token<input name="token" type="password" required autocomplete="off"></label>
<label>Instagram account ID <small>(only for Facebook Login)</small><input name="account_id" inputmode="numeric"></label>
<button>Check and save</button></form>
<p>Need a token? Follow setup/06-instagram.md: in <a href="https://developers.facebook.com/apps/" target="_blank" rel="noreferrer">Meta for Developers</a>,
open your app, then its Instagram API setup with Instagram login, add your account and generate a token.</p>
<small>Saved in config/instagram/credentials.json in your OS folder, kept out of git, readable only by your macOS user.</small>'''


def get(host, path, token):
    req = urllib.request.Request('https://%s/%s/%s' % (host, VERSION, path), headers={'Authorization': 'Bearer ' + token})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, code, body):
        self.send_response(code)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy', "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body.encode())

    def do_GET(self):
        if self.path != '/':
            return self.send(404, 'Not found')
        self.send(200, PAGE.replace('NONCE', NONCE))

    def do_POST(self):
        if self.path != '/connect':
            return self.send(404, 'Not found')
        size = int(self.headers.get('Content-Length', '0'))
        if size > 16384:
            return self.send(413, 'Request too large')
        data = urllib.parse.parse_qs(self.rfile.read(size).decode())
        if not secrets.compare_digest(data.get('nonce', [''])[0], NONCE):
            return self.send(403, 'Reload this page and try again.')
        token = data.get('token', [''])[0].strip()
        login = data.get('login', [''])[0]
        aid = data.get('account_id', [''])[0].strip()
        want = data.get('username', [''])[0].strip().lstrip('@').lower()
        if not token or not want or login not in ('instagram', 'facebook') or (aid and not aid.isdigit()):
            return self.send(400, 'Check the username, token type and numeric account ID. <a href="/">Back</a>')
        host = 'graph.instagram.com' if login == 'instagram' else 'graph.facebook.com'
        if login == 'facebook' and not aid:
            return self.send(400, 'Facebook Login needs the Instagram professional account ID. <a href="/">Back</a>')
        try:
            fields = 'user_id,username' if login == 'instagram' else 'id,username'
            user = get(host, (aid or 'me') + '?fields=' + fields, token)
            username = user.get('username', '')
            account_id = str(user.get('user_id') or user.get('id') or aid)
            if username.lower() != want:
                return self.send(400, 'This token belongs to @%s, not @%s. Nothing was saved. <a href="/">Back</a>' % (username, want))
            if not account_id.isdigit():
                raise ValueError('missing numeric account ID')
            CONFIG.parent.mkdir(parents=True, exist_ok=True)
            os.chmod(str(CONFIG.parent), 0o700)
            temp = CONFIG.with_suffix('.tmp')
            fd = os.open(str(temp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, 'w') as f:
                json.dump({'access_token': token, 'login': login, 'host': host, 'api_version': VERSION,
                           'account_id': account_id, 'username': username, 'saved_at': kc.now().isoformat(timespec='seconds')}, f)
            os.replace(str(temp), str(CONFIG))
            os.chmod(str(CONFIG), 0o600)
            own = kc.PROJECT / 'config.json'
            if own.exists():
                cfg = json.loads(own.read_text())
                if not (cfg.get('creator') or {}).get('handle'):
                    cfg.setdefault('creator', {})['handle'] = username
                    kc.write_json(own, cfg)
            print('connected @%s' % username, flush=True)
            self.send(200, '<title>Instagram connected</title><h1>@%s connected</h1><p>Saved privately on this Mac. Nothing was published. '
                           'Go back to your AI chat and say "connected".</p>' % username)
        except urllib.error.HTTPError as e:
            self.send(400, 'Instagram could not check this token (HTTP %d). Check its type, expiry and account. Nothing was saved. <a href="/">Back</a>' % e.code)
        except Exception:
            self.send(400, 'The check could not finish. Nothing was saved. <a href="/">Back</a>')


if __name__ == '__main__':
    print('Instagram connect page: http://localhost:%d/' % PORT, flush=True)
    HTTPServer(('127.0.0.1', PORT), Handler).serve_forever()
