#!/usr/bin/env python3
"""Settings, paths, keys and time for every reels-os tool.

  import kit_config as kc
  kc.get('look.headline.box', '#FF3351')    kc.env('ELEVENLABS_API_KEY')    kc.now()    kc.day_dir('2027-01-05')

The project is the folder above tools/ (projects/reels in your OS). Your OS root is two folders above that.
Tests override them with REELS_PROJECT, REELS_OS_ROOT, REELS_CONFIG and REELS_POSTS_DIR, and the clock with REELS_NOW.
"""
import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
except ImportError:
    ZoneInfo = None

TOOLS = Path(__file__).resolve().parent
PROJECT = Path(os.environ['REELS_PROJECT']).resolve() if os.environ.get('REELS_PROJECT') else TOOLS.parent
OS_ROOT = Path(os.environ['REELS_OS_ROOT']).resolve() if os.environ.get('REELS_OS_ROOT') else PROJECT.parent.parent
FAKE = os.environ.get('REELS_PUBLISH_FAKE') == '1'
_CFG = None


def config_path():
    if os.environ.get('REELS_CONFIG'):
        return Path(os.environ['REELS_CONFIG'])
    own = PROJECT / 'config.json'
    return own if own.exists() else PROJECT / 'templates' / 'config.example.json'


def cfg():
    global _CFG
    if _CFG is None:
        _CFG = json.loads(config_path().read_text())
    return _CFG


def get(key, default=None):
    node = cfg()
    for part in key.split('.'):
        if isinstance(node, dict) and part in node:
            node = node[part]
        else:
            return default
    return default if node is None else node


def env(name, default=None):
    if os.environ.get(name):
        return os.environ[name]
    for p in (OS_ROOT / '.env', PROJECT / '.env'):
        if not p.exists():
            continue
        for line in p.read_text().splitlines():
            if line.startswith(name + '='):
                v = line.split('=', 1)[1].strip().strip('"').strip("'")
                if v:
                    return v
    return default


def tz():
    name = get('timezone')
    if name and ZoneInfo:
        try:
            return ZoneInfo(name)
        except Exception:
            return None
    return None


def now(override=None):
    override = override or os.environ.get('REELS_NOW')
    if override:
        t = datetime.fromisoformat(override)
        return t if t.tzinfo else t.replace(tzinfo=tz()) if tz() else t.astimezone()
    z = tz()
    return datetime.now(z) if z else datetime.now().astimezone()


def today():
    return now().date().isoformat()


def at(day, hhmm):
    base = datetime.fromisoformat('%sT%s:00' % (day, hhmm))
    z = tz()
    return base.replace(tzinfo=z) if z else base.astimezone()


def path(p):
    p = Path(os.path.expanduser(str(p)))
    return p if p.is_absolute() else PROJECT / p


def posts_dir():
    return Path(os.environ['REELS_POSTS_DIR']) if os.environ.get('REELS_POSTS_DIR') else PROJECT / 'posts'


def day_dir(day):
    return posts_dir() / day


def cache_dir():
    d = PROJECT / '.cache'
    d.mkdir(parents=True, exist_ok=True)
    return d


def library_dir():
    return PROJECT / 'library'


def instagram_creds_path():
    return OS_ROOT / 'config' / 'instagram' / 'credentials.json'


def tool(name):
    configured = get('video.' + name) if name in ('ffmpeg', 'ffprobe') else get('media_link.' + name)
    if configured and configured != name:
        return str(path(configured))
    found = shutil.which(name)
    if found:
        return found
    for base in ('/opt/homebrew/bin', '/usr/local/bin'):
        if (Path(base) / name).exists():
            return str(Path(base) / name)
    return name


def ffmpeg():
    return tool('ffmpeg')


def ffprobe():
    return tool('ffprobe')


def encoder():
    e = get('video.encoder', 'auto')
    if e != 'auto':
        return e
    return 'h264_videotoolbox' if sys.platform == 'darwin' else 'libx264'


def is_mac():
    return sys.platform == 'darwin'


def python():
    venv = PROJECT / '.venv' / 'bin' / 'python'
    return str(venv) if venv.exists() else sys.executable


def account():
    return read_json(posts_dir() / 'account.json', {}) or {}


def save_account(data):
    write_json(posts_dir() / 'account.json', data)


def run_log(agent, status, note):
    p = posts_dir() / 'runs.jsonl'
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open('a') as f:
        f.write(json.dumps({'at': now().isoformat(timespec='seconds'), 'agent': agent, 'status': status, 'note': note}) + '\n')


def read_json(p, default=None):
    p = Path(p)
    if not p.exists():
        return default
    return json.loads(p.read_text())


def write_json(p, data):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + '.tmp')
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False) + '\n')
    os.replace(tmp, p)
