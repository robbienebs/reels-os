#!/usr/bin/env python3
"""Check this Mac can run the Engine, set up its Python packages, and install its background jobs (setup/01 and 07).

  python3 tools/doctor.py [--offline]         every check; changes nothing (--offline skips the Instagram calls)
  python3 tools/doctor.py venv                make .venv and install Pillow, google-auth and requests
  python3 tools/doctor.py jobs                list the background jobs and whether they're installed
  python3 tools/doctor.py jobs --install [--with media-link]    install them (ask the creator first)
  python3 tools/doctor.py jobs --remove
  python3 tools/doctor.py probe               prove a background job can read this folder and the intake folder

Jobs (launchd, label <launchd_prefix>.<name>): publisher every 5 min, winners hourly, token Sundays 4:30 AM,
cleanup nightly 3:15 AM, media-link only if you opt in (media_link.daily_enabled). They need no Claude session.
"""
import argparse
import json
import os
import platform
import plistlib
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit_config as kc  # noqa: E402

AGENTS = Path(os.path.expanduser('~/Library/LaunchAgents'))
PATH_ENV = '/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin'
REQS = ['Pillow', 'google-auth', 'requests']
JOBS = {
    'publisher': (['reels_publish.py', 'tick'], {'StartInterval': 300}),
    'winners': (['reels_winners.py', 'due'], {'StartInterval': 3600}),
    'token': (['ig_token_refresh.py'], {'StartCalendarInterval': {'Weekday': 0, 'Hour': 4, 'Minute': 30}}),
    'cleanup': (['clean.py', '--apply'], {'StartCalendarInterval': {'Hour': 3, 'Minute': 15}}),
    'media-link': (['media_link.py', 'serve'], {'KeepAlive': True, 'RunAtLoad': True}),
}
results = []


def say(level, what, detail=''):
    results.append(level)
    print('%-4s %s%s' % (level, what, (': ' + detail) if detail else ''))


def label(name):
    return '%s.%s' % (kc.get('launchd_prefix', 'com.reels-os'), name)


def run(cmd, timeout=60):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as e:
        return subprocess.CompletedProcess(cmd, 1, '', str(e))


def mac_timezone():
    try:
        link = os.readlink('/etc/localtime')
        return link.split('zoneinfo/', 1)[1] if 'zoneinfo/' in link else link
    except OSError:
        return None


def same_clock(a, b):
    try:
        from datetime import datetime as dt
        from zoneinfo import ZoneInfo
        za, zb = ZoneInfo(a), ZoneInfo(b)
        year = dt.now().year
        for month in range(1, 13):
            t = dt(year, month, 15, 12)
            if t.replace(tzinfo=za).utcoffset() != t.replace(tzinfo=zb).utcoffset():
                return False
        return True
    except Exception:
        return False


def checks(offline):
    say('PASS' if kc.is_mac() else 'WARN', 'macOS', platform.platform() if not kc.is_mac() else platform.mac_ver()[0])
    say('PASS' if sys.version_info >= (3, 9) else 'FAIL', 'Python %d.%d' % sys.version_info[:2])
    cfg_file = kc.PROJECT / 'config.json'
    if not cfg_file.exists():
        say('FAIL', 'config.json', 'missing; setup copies templates/config.example.json and fills it with you')
    for key in ('timezone', 'creator.handle', 'audience.text_words', 'ramp.start_date'):
        v = kc.get(key)
        say('PASS' if v else 'WARN', 'config ' + key, str(v) if v else 'not set yet')
    tz = mac_timezone()
    want = kc.get('timezone')
    if tz and want:
        same = tz == want or same_clock(tz, want)
        say('PASS' if same else 'FAIL', 'Mac time zone', '%s%s' % (tz, '' if same else ' (config says %s; slots run on the Mac clock, so match them and turn off automatic time zone)' % want))
    ff, fp = kc.ffmpeg(), kc.ffprobe()
    if shutil.which(ff) or Path(ff).exists():
        filt = run([ff, '-hide_banner', '-filters']).stdout
        enc = run([ff, '-hide_banner', '-encoders']).stdout
        say('PASS' if 'subtitles' in filt else 'FAIL', 'ffmpeg captions (libass)', '' if 'subtitles' in filt else 'install Homebrew ffmpeg')
        say('PASS' if 'zscale' in filt else 'WARN', 'ffmpeg HDR to SDR (zimg)', '' if 'zscale' in filt else 'iPhone HDR clips may look washed out')
        say('PASS' if ('h264_videotoolbox' in enc or 'libx264' in enc) else 'FAIL', 'ffmpeg H.264 encoder')
    else:
        say('FAIL', 'ffmpeg', 'not found; install it with Homebrew (brew install ffmpeg)')
    say('PASS' if (shutil.which(fp) or Path(fp).exists()) else 'FAIL', 'ffprobe')
    venv = kc.PROJECT / '.venv' / 'bin' / 'python'
    if venv.exists():
        r = run([str(venv), '-c', 'import PIL, google.auth, requests'])
        say('PASS' if r.returncode == 0 else 'FAIL', 'Python packages (.venv)', '' if r.returncode == 0 else 'run: python3 tools/doctor.py venv')
    else:
        say('WARN', 'Python packages (.venv)', 'missing; run: python3 tools/doctor.py venv')
    head = kc.path(kc.get('look.headline.font', 'assets/fonts/Inter.ttf'))
    cap = kc.path(kc.get('look.captions.font', '/System/Library/Fonts/Supplemental/Arial Bold.ttf'))
    say('PASS' if head.exists() else 'FAIL', 'headline font', str(head))
    say('PASS' if cap.exists() else 'FAIL', 'caption font', str(cap))
    say('PASS' if kc.env('ELEVENLABS_API_KEY') else 'WARN', 'ELEVENLABS_API_KEY', '' if kc.env('ELEVENLABS_API_KEY') else 'needed to transcribe your clips (Engine)')
    creds = kc.instagram_creds_path()
    if creds.exists():
        c = json.loads(creds.read_text())
        say('PASS', 'Instagram connected', '@%s (%s login)' % (c.get('username'), c.get('login')))
        if not offline:
            r = run([sys.executable, str(kc.TOOLS / 'ig_token_refresh.py'), '--dry-run'])
            say('PASS' if r.returncode == 0 else 'FAIL', 'Instagram token', (r.stdout or r.stderr).strip()[:160])
            r = run([sys.executable, str(kc.TOOLS / 'reels_publish.py'), 'limit'])
            say('PASS' if r.returncode == 0 else 'WARN', 'publishing quota', (r.stdout or r.stderr).strip()[:160])
    else:
        say('WARN', 'Instagram', 'not connected; run python3 tools/ig_connect.py (setup 06)')
    order = kc.get('media_link.order', ['gcs', 'daily', 'once'])
    if 'gcs' in order:
        key = kc.get('media_link.gcs_key_file', 'config/gcs/service-account.json')
        kp = Path(key) if Path(key).is_absolute() else kc.OS_ROOT / key
        ok = bool(kc.get('media_link.gcs_bucket')) and kp.exists()
        say('PASS' if ok else 'WARN', 'Google Cloud Storage link', 'bucket and key found' if ok else 'bucket or key missing (setup 06)')
    if 'once' in order or kc.get('media_link.daily_enabled'):
        cf = kc.tool('cloudflared')
        say('PASS' if (shutil.which(cf) or Path(cf).exists()) else 'WARN', 'cloudflared (backup link)', '' if shutil.which(cf) else 'brew install cloudflared')
    home = Path(os.path.expanduser('~'))
    proj = kc.PROJECT.resolve()
    for guarded in ('Documents', 'Desktop', 'Library/Mobile Documents'):
        if str(proj).startswith(str(home / guarded)):
            say('WARN', 'OS folder location', 'inside ~/%s: macOS may block background jobs there; run `python3 tools/doctor.py probe`' % guarded)
    intake = kc.path(kc.get('intake.folder', '~/Downloads'))
    say('PASS' if intake.exists() else 'FAIL', 'intake folder', '%s (the watcher runs in a chat or Terminal session; background jobs cannot read Downloads)' % intake)
    pm = run(['pmset', '-g']).stdout if kc.is_mac() else ''
    for line in pm.splitlines():
        parts = line.split()
        if parts[:1] == ['sleep'] and len(parts) > 1 and parts[1] != '0':
            say('WARN', 'Mac sleep', 'sleeps after %s min; keep it awake 5:45 AM to 9:15 PM on posting days or slots are missed' % parts[1])
    st = shutil.disk_usage(str(kc.PROJECT))
    say('PASS' if st.free > 20e9 else 'WARN', 'free disk', '%.0f GB' % (st.free / 1e9))
    listed = run(['launchctl', 'list']).stdout if kc.is_mac() else ''
    for name in JOBS:
        if name == 'media-link' and not kc.get('media_link.daily_enabled'):
            continue
        say('PASS' if label(name) in listed else 'WARN', 'job ' + name, 'installed' if label(name) in listed else 'not installed (setup 07)')
    fails = results.count('FAIL')
    print('\n%d check(s) failed, %d warning(s).' % (fails, results.count('WARN')))
    return 1 if fails else 0


def venv():
    v = kc.PROJECT / '.venv'
    if not v.exists():
        r = run([sys.executable, '-m', 'venv', str(v)], timeout=300)
        if r.returncode:
            raise SystemExit(r.stderr)
    r = run([str(v / 'bin' / 'python'), '-m', 'pip', 'install', '--upgrade'] + REQS, timeout=900)
    print(r.stdout[-800:] if r.returncode == 0 else r.stderr[-800:])
    sys.exit(r.returncode)


def plist_for(name):
    args, sched = JOBS[name]
    logs = kc.cache_dir() / 'logs'
    logs.mkdir(parents=True, exist_ok=True)
    d = {'Label': label(name), 'ProgramArguments': [kc.python(), str(kc.TOOLS / args[0])] + args[1:],
         'WorkingDirectory': str(kc.PROJECT), 'EnvironmentVariables': {'PATH': PATH_ENV},
         'StandardOutPath': str(logs / (name + '.log')), 'StandardErrorPath': str(logs / (name + '.log'))}
    d.update(sched)
    return d


def jobs(install, remove, extra):
    uid = os.getuid()
    names = [n for n in JOBS if n != 'media-link' or 'media-link' in extra or kc.get('media_link.daily_enabled')]
    for name in names:
        p = AGENTS / (label(name) + '.plist')
        if remove:
            run(['launchctl', 'bootout', 'gui/%d/%s' % (uid, label(name))])
            if p.exists():
                p.unlink()
            print('removed %s' % label(name))
        elif install:
            AGENTS.mkdir(parents=True, exist_ok=True)
            with p.open('wb') as f:
                plistlib.dump(plist_for(name), f)
            run(['launchctl', 'bootout', 'gui/%d/%s' % (uid, label(name))])
            r = run(['launchctl', 'bootstrap', 'gui/%d' % uid, str(p)])
            print('%s %s%s' % ('installed' if r.returncode == 0 else 'FAILED', label(name), '' if r.returncode == 0 else ': ' + r.stderr.strip()))
        else:
            print('%-12s %-40s %s' % (name, label(name), 'installed' if p.exists() else 'not installed'))


def probe():
    out = kc.cache_dir() / 'probe.json'
    if out.exists():
        out.unlink()
    lab = label('probe')
    p = AGENTS / (lab + '.plist')
    AGENTS.mkdir(parents=True, exist_ok=True)
    with p.open('wb') as f:
        plistlib.dump({'Label': lab, 'ProgramArguments': [kc.python(), str(kc.TOOLS / 'doctor.py'), 'probe-run'],
                       'WorkingDirectory': str(kc.PROJECT), 'RunAtLoad': True, 'EnvironmentVariables': {'PATH': PATH_ENV}}, f)
    uid = os.getuid()
    run(['launchctl', 'bootout', 'gui/%d/%s' % (uid, lab)])
    run(['launchctl', 'bootstrap', 'gui/%d' % uid, str(p)])
    for _ in range(30):
        if out.exists():
            break
        time.sleep(1)
    run(['launchctl', 'bootout', 'gui/%d/%s' % (uid, lab)])
    p.unlink()
    if not out.exists():
        print('FAIL the probe job never wrote its result; background jobs cannot run from this folder')
        sys.exit(1)
    r = json.loads(out.read_text())
    for k, v in r.items():
        print('%-4s background job can read %s' % ('PASS' if v else 'FAIL', k))
    sys.exit(0 if r.get('project folder') else 1)


def probe_run():
    res = {}
    for name, path in (('project folder', kc.PROJECT), ('intake folder', kc.path(kc.get('intake.folder', '~/Downloads')))):
        try:
            os.listdir(str(path))
            res[name] = True
        except OSError:
            res[name] = False
    kc.write_json(kc.cache_dir() / 'probe.json', res)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', nargs='?', default='check', choices=('check', 'venv', 'jobs', 'probe', 'probe-run'))
    ap.add_argument('--offline', action='store_true')
    ap.add_argument('--install', action='store_true')
    ap.add_argument('--remove', action='store_true')
    ap.add_argument('--with', dest='extra', action='append', default=[])
    a = ap.parse_args()
    if a.cmd == 'check':
        sys.exit(checks(a.offline))
    elif a.cmd == 'venv':
        venv()
    elif a.cmd == 'jobs':
        jobs(a.install, a.remove, a.extra)
    elif a.cmd == 'probe':
        probe()
    else:
        probe_run()


if __name__ == '__main__':
    main()
