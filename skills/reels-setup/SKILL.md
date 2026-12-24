---
name: reels-setup
description: "Set up reels-os, the reels system, or finish setting it up, one step at a time with the creator: tier and Mac, voice, audience and call to action, filming spots, the look, Instagram, the ramp and schedules, repurpose.io. Use for 'set up reels', 'reels setup', 'connect Instagram for reels', 'finish my reels setup', '/reels-setup'."
---

# /reels-setup

1. Find the project: the folder under `projects/` with `.kit/installed.json` (usually `projects/reels`). Read its `AGENTS.md`, then `rules.md`.
2. Find the first step not done: `setup/01-tier-and-mac.md` to `setup/08-repurpose-io.md`. A step is done when its "Done when" line holds; `python3 tools/doctor.py --offline` shows most of it. Say where they are in one line.
3. Run that step with them. Ask one or two questions at a time. Fill in what the OS already knows (`context/business.md`, `references/`) instead of asking.
4. After each step, record it: settings in `config.json`, their choices in `rules.md` with the date (their words in quotes when they said something, or "chose X" when they picked an option). Then offer the next step; they can stop anywhere and pick up later.
5. Core users skip the Engine-only parts (marked in each step).

Never type, paste or read out a password, token or key: they paste tokens into `tools/ig_connect.py`'s page and keys into `.env`. Never install background jobs or scheduled tasks, or post anything, without their OK.
