# The day

F is a filming day; its reels post on F+1. The creator should only hear from you about what needs them.

## Evening, the day before filming (evening task, `notify.evening_at`)
1. `python3 tools/reels.py new --date F` (F = tomorrow). It fixes the ramp for F+1 and makes the script folders the ramp needs: 1 or 2 main scripts, and the experiment script from week 3.
2. Write each script (`workflows/scripts.md`). A new topic needs their brain dump: if none came in, ask in one message with 3 to 6 topic ideas, and use a proven topic in the meantime so filming isn't blocked.
3. `python3 tools/reels.py check posts/F/reel-1 ...` until every script passes, then the hook audit by a fresh reviewer (`workflows/hook-audit.md`).
4. Show them each script as plain text (`reels.py show`) and ask for their OK, with one notice (`tools/notify.py`) that tomorrow's scripts are waiting for their read. On their OK: `approve` with their words, `render`, load it into their teleprompter, `uploaded`. Changes they ask for go through the check, the audit and their OK again.
5. Nothing goes to the teleprompter without their OK (unless `scripts.need_ok` is `new` and it's a proven re-script the reviewer passed). Whatever they haven't read by morning comes first in the morning message.

## Morning (morning task, `notify.morning_at`)
1. `python3 tools/morning.py`, and send them the message as plain text (no code blocks; they read it on a phone). A script for today still waiting for their OK goes first: show it (`reels.py show`) and ask.
2. If it asks for Account Status, wait for their answer: "clear" runs `python3 tools/ramp.py clear`; "restricted" runs `python3 tools/ramp.py hold --reason "<what Instagram says>"`.
3. Engine: start the clip watcher in the background for today: `python3 tools/reels_watch.py`.

## Filming (the creator)
They film what the morning message says, in its spots, every version its own takes (`workflows/filming.md`), and AirDrop the clips.

## Clips land (Engine, `workflows/editing.md`)
The watcher copies the clips in and, once they stop for `intake.quiet_min` minutes, cuts and burns every version. You check every frame sheet, then plan F+1: `python3 tools/reel_takes.py --date F --groups posts/F/groups.json` and `python3 tools/reels_publish.py plan --date F+1 --groups posts/F/groups.json`. One line to them: how many versions post tomorrow, anything held and why. If the watcher wasn't running, `/reels-edit` does the same by hand.

## Posting day
The `publisher` job posts each slot on time with no chat open. Nothing for you unless it sends a notice.

## 48 hours after each post
The `winners` job reads each version at 48 hours. When a posting day is complete, the next morning message lists the winners; they tap Share to followers on each in the Instagram app (`workflows/winners.md`).

## Weekly
- Monday (Engine): `python3 tools/winners.py scan`, tag new winners, `python3 tools/winners.py catalog`, and add new proven openers to `library/hook-bank.md`.
- Look at `posts/hook-results.jsonl` for which levers and spots won, and tell them in two lines.
- Monthly, or when they add recordings: refresh their voice (`setup/02-voice.md`).

## Core
Same day without the Engine: the morning message lists each slot with its version; they post each one by hand with Trial reel on and an empty caption, and tell you the views at 48 hours so you can pick the winners.
