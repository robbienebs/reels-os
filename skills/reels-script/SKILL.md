---
name: reels-script
description: "Write, check, audit and load reel scripts in the creator's voice: tomorrow's scripts, a brain dump turned into a script, a re-script of a proven reel, new hooks. Use for 'write tomorrow's scripts', 'here's my brain dump', 'new reel script', 'redo these hooks', 're-script my winner', '/reels-script'."
---

# /reels-script

1. Find the project (the folder under `projects/` with `.kit/installed.json`). Read `AGENTS.md`, `rules.md`, `strategy.md` and the voice files' start-here section.
2. Follow `workflows/scripts.md` and `workflows/hooks.md`:
   - `python3 tools/reels.py new --date F` for the filming day.
   - Proven ideas first (`tools/winners.py list --eligible`); new topics only from their brain dump: suggest topics, they pick, ask 3 questions, they talk, you cut it in their sentences.
   - 4 hooks, two layers each, 4 different levers, the audience named, each driving curiosity in as few words as it takes (the spoken line 20 at most, the text line 2 to 6).
   - `python3 tools/reels.py check ...` until PASS, then the hook audit by a fresh reviewer (`workflows/hook-audit.md`).
3. Show them each script as plain text (`reels.py show`); their OK goes in with `reels.py approve --words "<their words>"`. Then `render`, load it to their teleprompter, `uploaded`.

Every line traces to something they said. Read it aloud as them before it ships.
