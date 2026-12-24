---
name: reels-today
description: "The reels morning message and what's next: what posts today, the ramp (4 to 20 a day), step ups and holds, the creator's Account Status answer, winners to share, what to film. Use for 'what's today', 'morning message', 'where's my ramp', 'Account Status is clear', 'I'm restricted', '/reels-today'."
---

# /reels-today

1. Find the project (the folder under `projects/` with `.kit/installed.json`). Read `AGENTS.md` and `rules.md`.
2. `python3 tools/morning.py` and send them the message as plain text (no code blocks).
3. Ramp answers (`workflows/ramp.md`): "clear" runs `python3 tools/ramp.py clear`; a restriction runs `python3 tools/ramp.py hold --reason "<what Instagram says>"`; a break runs `ramp.py hold --reason "paused"`.
4. Anything that needs them goes first, in one line each. A script for today still waiting for their OK is shown in full (`reels.py show`, `workflows/hook-audit.md`).
