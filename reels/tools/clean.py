#!/usr/bin/env python3
"""Delete video once its reels have posted and retention_h hours have passed. Scripts, word timings, schedules, frame
sheets and results stay. At 20 reels a day the raw clips and cuts add up to several GB a day.

  python3 tools/clean.py            dry run: what would go, and how much space
  python3 tools/clean.py --apply    (the nightly launchd job)

Never touches library/ or .cache/winners/ (your past winners' files, kept for reposts).
A filming day with no schedule for the day after is cleaned once it is 14 days old.
"""
import argparse
import datetime
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit_config as kc  # noqa: E402

MEDIA = ('.mp4', '.mov', '.m4v', '.wav', '.m4a', '.aac', '.mp3', '.aiff')


def media_in(day_dir):
    out = []
    for sub in ('reels-raw', 'reel-*/versions_v2', 'reel-*/versions_v2/segments', 'reel-*/burned', 'reel-*/versions'):
        for f in day_dir.glob(sub + '/*'):
            if f.is_file() and f.suffix.lower() in MEDIA:
                out.append(f)
    return out


def finished(sched):
    return all(s.get('status') in ('published', 'failed', 'missed') for s in sched.get('slots', []))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true')
    a = ap.parse_args()
    keep = datetime.timedelta(hours=float(kc.get('retention_h', 48)))
    now = kc.now()
    total, files = 0, 0
    for day_dir in sorted(p for p in kc.posts_dir().glob('????-??-??') if p.is_dir()):
        try:
            filmed = datetime.date.fromisoformat(day_dir.name)
        except ValueError:
            continue
        post_day = (filmed + datetime.timedelta(days=1)).isoformat()
        sched = kc.read_json(kc.day_dir(post_day) / 'schedule.json')
        if sched and sched.get('slots'):
            last = max(datetime.datetime.fromisoformat(s['at']) for s in sched['slots'])
            if not finished(sched) or now - last < keep:
                continue
        elif (now.date() - filmed).days < 14:
            continue
        for f in media_in(day_dir):
            total += f.stat().st_size
            files += 1
            if a.apply:
                f.unlink()
            else:
                print('would delete %s' % f.relative_to(kc.PROJECT))
    stage = kc.PROJECT / '.cache' / 'ig-staging'
    for f in stage.glob('*') if stage.exists() else []:
        if f.name != 'probe.bin' and f.is_file() and time.time() - f.stat().st_mtime > 86400:
            total += f.stat().st_size
            files += 1
            if a.apply:
                f.unlink()
    print('%d file(s), %.1f GB %s' % (files, total / 1e9, 'deleted' if a.apply else 'to delete (dry run; add --apply)'))
    if a.apply:
        kc.run_log('clean', 'ok', '%d files, %.1f GB' % (files, total / 1e9))


if __name__ == '__main__':
    main()
