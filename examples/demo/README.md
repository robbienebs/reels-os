# Demo: a made-up creator

Jordan doesn't exist. Jordan is a meal-prep coach for busy parents, invented to show what a finished setup and one filming day look like. Nothing here is a real person, account, story or number.

| File | What it shows |
|---|---|
| `config.json` | settings after setup: audience words, the call to action, the ramp starting Monday 2027-01-04 |
| `strategy.md` | setup 03, filled in |
| `rules.md` | two rules Jordan set by correcting the AI |
| `references/voice.md` | a short voice file (a real one is much longer) |
| `posts/2027-01-03/reel-1/` | a main script, re-scripted from a proven reel: checked, its hooks audited, OK'd by Jordan, with `script.md` and `teleprompter.txt` |
| `posts/2027-01-03/reel-2/` | the experiment script, from a brain dump: the first reviewer flagged one text line, it was rewritten and a second reviewer passed it; it waits for Jordan's OK, so it has no teleprompter text yet |

Try the tools against it from the repo root (nothing outside the demo folder changes):
```bash
export REELS_PROJECT="$PWD/examples/demo" REELS_OS_ROOT="$PWD/examples/demo"
python3 reels/tools/reels.py check examples/demo/posts/2027-01-03/reel-1 examples/demo/posts/2027-01-03/reel-2
python3 reels/tools/ramp.py film --date 2027-01-04
```
