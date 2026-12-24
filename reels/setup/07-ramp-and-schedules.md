# Setup 07: the ramp, the schedules and the first post

## 1. The ramp
- `ramp.start_date`: their first posting day. A Monday makes the weeks easy to read. Filming starts the day before.
- `blocks`: five blocks of 4 slots, one script in one spot per block. Defaults: 6, 7, 8 and 9 AM; 9:45 to 12:00; 12:45 to 3:00 PM; 3:45 to 6:00; 6:45 to 9:00, every 45 minutes. Move them if their audience is awake at other hours; keep 4 slots per block.
- `post_days`: every day by default. A day off is fine; the ramp counts posting days.
- Core users post every slot by hand. At 16 or 20 a day that's 4 or 5 sittings; if that's too much, `ramp.max_step` caps the ramp (it isn't capped by default).
`workflows/ramp.md` explains the rest. Run `python3 tools/ramp.py status` to see it.

## 2. Background jobs (Engine)
```bash
python3 tools/doctor.py jobs              # what would be installed
python3 tools/doctor.py jobs --install    # on their OK
python3 tools/doctor.py probe             # proves a background job can read the project folder
```
`publisher` every 5 minutes, `winners` hourly, `token` Sundays at 4:30 AM, `cleanup` nightly. They run with no chat open.

## 3. The two scheduled tasks
With their OK, make two scheduled tasks in their AI app from `templates/tasks/evening.md` (at `notify.evening_at`) and `templates/tasks/morning.md` (at `notify.morning_at`). Set them to a permission mode that lets them run their own tools without stopping for approval; a task that waits on a prompt nobody sees does nothing. Check each one's first run. The evening task starts a fresh reviewer for the hook audit (`workflows/hook-audit.md`); if their app's scheduled tasks can't start subagents, the audit runs in the next chat, before they read the scripts. If they want the morning message on their phone, set `notify.method` to `ntfy` (with `notify.ntfy_topic`) or `webhook`, or start the morning chat from a routine they can open on their phone.

## 4. The first post
After the look OK (setup 05), with their go:
1. Plan the first posting day from the cut versions (`workflows/posting.md`).
2. Watch the first slot: the publisher builds the container about 2 hours before and posts at the slot. `python3 tools/reels_publish.py status --date <day>`.
3. They check the reel in the app: it should show as a trial reel (or a regular reel in the Reels tab if trials aren't offered yet).
4. Write in `rules.md`: their words, the date, "first post checked". From here the ramp runs on its own.
