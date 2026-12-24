#!/usr/bin/env python3
"""Tell the creator something that needs them: a notification now, plus a line the morning message repeats.

  python3 tools/notify.py "text"            (or the text on stdin)
  import notify; notify.send('text')

notify.method in config.json: macos (default, a Mac notification), ntfy (a push to your phone through the ntfy app,
notify.ntfy_topic), webhook (POST {"text": ...} to notify.webhook_url, for Slack or Discord), none.
Every message is also appended to posts/notices.jsonl, which tools/morning.py reads.
"""
import json
import subprocess
import sys

import kit_config as kc


def send(text, title='reels-os'):
    text = ' '.join(str(text).split())
    p = kc.posts_dir() / 'notices.jsonl'
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open('a') as f:
        f.write(json.dumps({'at': kc.now().isoformat(timespec='seconds'), 'text': text}) + '\n')
    if kc.FAKE:
        print('notify (fake): ' + text)
        return
    method = kc.get('notify.method', 'macos')
    try:
        if method == 'macos' and kc.is_mac():
            script = 'display notification %s with title %s' % (json.dumps(text[:240]), json.dumps(title))
            subprocess.run(['osascript', '-e', script], capture_output=True, timeout=20)
        elif method == 'ntfy' and kc.get('notify.ntfy_topic'):
            subprocess.run(['curl', '-s', '-m', '20', '-H', 'Title: ' + title, '-d', text,
                            'https://ntfy.sh/' + kc.get('notify.ntfy_topic')], capture_output=True, timeout=30)
        elif method == 'webhook' and kc.get('notify.webhook_url'):
            subprocess.run(['curl', '-s', '-m', '20', '-H', 'Content-Type: application/json', '-d', json.dumps({'text': text}),
                            kc.get('notify.webhook_url')], capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        pass


def since(iso):
    p = kc.posts_dir() / 'notices.jsonl'
    if not p.exists():
        return []
    out = []
    for line in p.read_text().splitlines():
        try:
            n = json.loads(line)
        except ValueError:
            continue
        if n.get('at', '') >= iso:
            out.append(n)
    return out


def main():
    text = ' '.join(sys.argv[1:]) or sys.stdin.read()
    if text.strip():
        send(text)


if __name__ == '__main__':
    main()
