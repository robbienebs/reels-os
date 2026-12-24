Reels morning task (reels-os). Runs every morning at the time in notify.morning_at.

Work in projects/reels of this OS. Read projects/reels/AGENTS.md, then rules.md. Then follow projects/reels/workflows/daily.md, the "Morning" section:
1. python3 tools/morning.py, and send the creator the message as plain text (no code blocks). A script for today still waiting for their OK goes first: show it (python3 tools/reels.py show) and ask; on their OK, approve, render, load it and run uploaded.
2. If it asks about Account Status, wait for their answer: "clear" runs python3 tools/ramp.py clear; "restricted" runs python3 tools/ramp.py hold --reason "<what Instagram says>".
3. Engine: start the clip watcher in the background: python3 tools/reels_watch.py. When clips are cut, check the frame sheets, plan tomorrow (workflows/editing.md and workflows/posting.md) and tell them in one line what posts tomorrow and anything held.
Never post by hand from this task. Never type a password, token or key.
