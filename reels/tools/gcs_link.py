#!/usr/bin/env python3
"""Public links for the Instagram API through your own Google Cloud Storage bucket (setup/06-instagram.md).

Instagram's content API only downloads media from a public URL. This uploads a file to your private bucket
(media_link.gcs_bucket) and returns a V4 signed URL that works for media_link.signed_minutes. Nothing on the Mac is
opened to the internet, and the publisher deletes the object once Instagram has it (add a 1-day delete rule to the
bucket too). The service account key is config/gcs/service-account.json in your OS root (media_link.gcs_key_file),
or GOOGLE_SERVICE_ACCOUNT_JSON in your OS .env. Give the service account Storage Object Admin on this bucket only.

Runs in the project's .venv (google-auth, requests; tools/doctor.py venv):
  .venv/bin/python tools/gcs_link.py upload FILE      prints {"name", "url"}
  .venv/bin/python tools/gcs_link.py delete NAME
  .venv/bin/python tools/gcs_link.py check            upload a tiny file, fetch it through its link, delete it
"""
import binascii
import datetime
import hashlib
import json
import re
import secrets
import sys
import tempfile
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit_config as kc  # noqa: E402

import requests  # noqa: E402
from google.auth.crypt import RSASigner  # noqa: E402
from google.auth.transport.requests import Request  # noqa: E402
from google.oauth2 import service_account  # noqa: E402

HOST = 'storage.googleapis.com'
TYPES = {'.mp4': 'video/mp4', '.mov': 'video/quicktime', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png'}


def bucket():
    b = kc.get('media_link.gcs_bucket')
    if not b:
        raise SystemExit('media_link.gcs_bucket is not set in config.json')
    return b


def info():
    key = kc.get('media_link.gcs_key_file', 'config/gcs/service-account.json')
    p = Path(key) if Path(key).is_absolute() else kc.OS_ROOT / key
    if p.exists():
        return json.loads(p.read_text())
    envf = kc.OS_ROOT / '.env'
    if envf.exists():
        m = re.search(r'GOOGLE_SERVICE_ACCOUNT_JSON=(\{.*?\n\})', envf.read_text(), re.S)
        if m:
            return json.loads(m.group(1))
    raise SystemExit('no service account key: put it at %s' % p)


def token(i):
    c = service_account.Credentials.from_service_account_info(i, scopes=['https://www.googleapis.com/auth/devstorage.read_write'])
    c.refresh(Request())
    return c.token


def signed_url(i, name, expires):
    now = datetime.datetime.utcnow()
    ts, day = now.strftime('%Y%m%dT%H%M%SZ'), now.strftime('%Y%m%d')
    scope = '%s/auto/storage/goog4_request' % day
    q = {'X-Goog-Algorithm': 'GOOG4-RSA-SHA256', 'X-Goog-Credential': '%s/%s' % (i['client_email'], scope),
         'X-Goog-Date': ts, 'X-Goog-Expires': str(expires), 'X-Goog-SignedHeaders': 'host'}
    query = '&'.join('%s=%s' % (quote(k, safe=''), quote(v, safe='')) for k, v in sorted(q.items()))
    path = '/%s/%s' % (bucket(), quote(name, safe='/~'))
    canonical = '\n'.join(['GET', path, query, 'host:%s\n' % HOST, 'host', 'UNSIGNED-PAYLOAD'])
    to_sign = '\n'.join(['GOOG4-RSA-SHA256', ts, scope, hashlib.sha256(canonical.encode()).hexdigest()])
    sig = binascii.hexlify(RSASigner.from_service_account_info(i).sign(to_sign.encode())).decode()
    return 'https://%s%s?%s&X-Goog-Signature=%s' % (HOST, path, query, sig)


def upload(path):
    i = info()
    path = Path(path)
    name = 'reels/%s%s' % (secrets.token_urlsafe(16), path.suffix.lower())
    with path.open('rb') as fh:
        r = requests.post('https://storage.googleapis.com/upload/storage/v1/b/%s/o' % bucket(),
                          params={'uploadType': 'media', 'name': name}, data=fh,
                          headers={'Authorization': 'Bearer ' + token(i), 'Content-Type': TYPES.get(path.suffix.lower(), 'application/octet-stream')},
                          timeout=600)
    if r.status_code >= 300:
        raise SystemExit('upload failed %d: %s' % (r.status_code, r.text[:300]))
    if int(r.json().get('size', -1)) != path.stat().st_size:
        raise SystemExit('upload size mismatch')
    url = signed_url(i, name, int(kc.get('media_link.signed_minutes', 60)) * 60)
    chk = requests.get(url, headers={'Range': 'bytes=0-0'}, timeout=60)
    if chk.status_code not in (200, 206):
        raise SystemExit('signed URL check failed %d' % chk.status_code)
    return {'name': name, 'url': url}


def delete(name):
    i = info()
    r = requests.delete('https://storage.googleapis.com/storage/v1/b/%s/o/%s' % (bucket(), quote(name, safe='')),
                        headers={'Authorization': 'Bearer ' + token(i)}, timeout=60)
    if r.status_code not in (204, 404):
        raise SystemExit('delete failed %d: %s' % (r.status_code, r.text[:200]))


def check():
    with tempfile.NamedTemporaryFile(suffix='.mp4', delete=False) as f:
        f.write(b'reels-os link check\n')
    o = upload(f.name)
    delete(o['name'])
    Path(f.name).unlink()
    print('google storage link works (bucket %s)' % bucket())


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'check'
    if cmd == 'upload':
        print(json.dumps(upload(sys.argv[2])))
    elif cmd == 'delete':
        delete(sys.argv[2])
        print('deleted')
    else:
        check()


if __name__ == '__main__':
    main()
