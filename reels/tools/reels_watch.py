#!/usr/bin/env python3
"""Clip intake: takes the filming day's camera clips in and cuts them once they stop arriving.

  python3 tools/reels_watch.py                  poll every 60 s until intake.until (default 21:00)
  python3 tools/reels_watch.py --until 19:30    poll until then
  python3 tools/reels_watch.py --once           one intake pass, then the cut right away
  add --date D for another filming day (default today); --exit-on-edit stops after the first cut that made versions

Each new video added to intake.folder (default ~/Downloads, where AirDrop puts them) on the filming day is copied byte
for byte into posts/<date>/reels-raw/ once it stops growing, and checked with SHA-256 (ledger: intake.json; the
originals stay where they are). Renders and exports (made by ffmpeg) and files with no sound are skipped. Once no new
clip has arrived for intake.quiet_min minutes it runs tools/reel_takes.py --burn. Run it from a chat or Terminal
session: macOS keeps background (launchd) jobs out of Downloads.
"""
import argparse
import fcntl
import hashlib
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit_config as kc  # noqa: E402
import reel_cut  # noqa: E402

TOOLS = Path(__file__).resolve().parent
VIDEO = {'.mov', '.mp4', '.m4v'}


def log(status, note):
    kc.run_log('reels', status, note)


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def intake_folder():
    return kc.path(kc.get('intake.folder', '~/Downloads'))


def day_has_reels(day):
    return bool(reel_cut.scripts(day))


def candidates(day):
    start = kc.at(day, '00:00').timestamp()
    out = []
    for p in intake_folder().iterdir():
        if p.suffix.lower() not in VIDEO or p.name.startswith('.') or not p.is_file():
            continue
        st = p.stat()
        born = getattr(st, 'st_birthtime', st.st_ctime)
        if max(born, st.st_ctime) >= start and st.st_size > 1000000:
            out.append(p)
    return sorted(out, key=lambda p: p.stat().st_ctime)


def stable(p, tries=60):
    wait = float(kc.get('intake.settle_s', 10))
    last = -1
    for _ in range(tries):
        size = p.stat().st_size
        if size == last:
            return True
        last = size
        time.sleep(wait)
    return False


def intake(day):
    raw = kc.day_dir(day) / 'reels-raw'
    raw.mkdir(parents=True, exist_ok=True)
    ledger_file = raw / 'intake.json'
    ledger = kc.read_json(ledger_file, {}) or {}
    added = []
    for p in candidates(day):
        key = '%s|%d|%d' % (p.name, p.stat().st_size, int(p.stat().st_mtime))
        if key in ledger:
            continue
        if not stable(p):
            continue
        key = '%s|%d|%d' % (p.name, p.stat().st_size, int(p.stat().st_mtime))
        if key in ledger:
            continue
        try:
            info = reel_cut.probe(p)
        except Exception as e:
            ledger[key] = {'source': str(p), 'skipped': 'unreadable: %s' % str(e)[:120]}
            continue
        if not info['has_audio'] or not (1.5 <= info['duration'] <= 25 * 60):
            ledger[key] = {'source': str(p), 'skipped': 'no audio or length %.0f s' % info['duration']}
            continue
        if 'lavf' in info['camera'].lower():
            ledger[key] = {'source': str(p), 'skipped': 'made by ffmpeg (a render or export), not a camera clip'}
            continue
        dest = raw / p.name
        i = 2
        while dest.exists():
            dest = raw / ('%s-%d%s' % (p.stem, i, p.suffix))
            i += 1
        shutil.copyfile(str(p), str(dest))
        src_hash, dst_hash = sha256(p), sha256(dest)
        if src_hash != dst_hash:
            dest.unlink()
            ledger[key] = {'source': str(p), 'skipped': 'copy hash mismatch'}
            continue
        lufs = reel_cut.loudness(dest)
        gain = 0.0 if lufs is None else max(-10.0, min(15.0, reel_cut.TARGET_LUFS - lufs))
        ledger[key] = {'source': str(p), 'copied_as': dest.name, 'sha256': src_hash, 'copied_at': kc.now().isoformat(timespec='seconds'),
                       'probe': info, 'lufs': lufs, 'gain_db': round(gain, 2)}
        added.append(dest.name)
        kc.write_json(ledger_file, ledger)
    kc.write_json(ledger_file, ledger)
    return added


def edit(day):
    r = subprocess.run([sys.executable, str(TOOLS / 'reel_takes.py'), '--date', day, '--burn'], capture_output=True, text=True)
    out = (r.stdout.strip() or r.stderr.strip()[-400:])
    log('edit' if r.returncode == 0 else 'edit-failed', '%s: %s' % (day, out.replace('\n', ' | ')))
    return r.returncode == 0, out


def cut_count(out):
    m = re.search(r'(\d+) versions cut', out or '')
    return int(m.group(1)) if m else 0


def one_pass(day, force_edit=False):
    raw = kc.day_dir(day) / 'reels-raw'
    raw.mkdir(parents=True, exist_ok=True)
    with open(str(raw / '.lock'), 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        added = intake(day)
        if added:
            log('intake', '%s: %d new clip(s): %s' % (day, len(added), ', '.join(added)))
        out = ''
        if force_edit:
            ok, out = edit(day)
            print(out, flush=True)
        return added, out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--until', default=None, help='HH:MM; poll until then (default intake.until)')
    ap.add_argument('--once', action='store_true')
    ap.add_argument('--date', default=None, help='the filming day (default today)')
    ap.add_argument('--exit-on-edit', action='store_true', help='stop after the first cut that made versions (for the look check)')
    a = ap.parse_args()
    day = a.date or kc.today()
    if not day_has_reels(day):
        print('no reels scripted for %s' % day)
        return
    folder = intake_folder()
    try:
        next(iter(folder.iterdir()), None)
    except PermissionError:
        raise SystemExit('macOS blocked reading %s: allow your terminal or chat app in System Settings, Privacy and '
                         'Security, Files and Folders, then run this again' % folder)
    except FileNotFoundError:
        raise SystemExit('intake.folder %s does not exist' % folder)
    if a.once:
        added, _ = one_pass(day, force_edit=True)
        print('intake: %d new clip(s)' % len(added))
        return
    until = a.until or kc.get('intake.until', '21:00')
    stop = kc.at(kc.today(), until)
    quiet = float(kc.get('intake.quiet_min', 10)) * 60
    log('watch', '%s: watching %s until %s' % (day, folder, until))
    pending, last_add = False, None
    while kc.now() < stop:
        try:
            added, out = one_pass(day)
            if added:
                pending, last_add = True, kc.now()
            if pending and (kc.now() - last_add).total_seconds() >= quiet:
                pending = False
                ok, out = edit(day)
                print(out, flush=True)
                if a.exit_on_edit and cut_count(out):
                    print('EDITED: ' + out, flush=True)
                    return
        except Exception as e:
            log('watch-error', '%s: %s' % (day, str(e)[:300]))
        time.sleep(60)
    if pending:
        ok, out = edit(day)
        print(out, flush=True)
    log('watch', '%s: stopped at %s' % (day, until))


if __name__ == '__main__':
    main()
