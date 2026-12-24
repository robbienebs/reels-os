---
name: reels-edit
description: "Take in the clips the creator filmed, cut every version (hook, body in one piece, optional call to action), burn in the look, check the frames, and plan tomorrow's posts. Use for 'clips are in', 'I AirDropped them', 'cut today's reels', 'edit my reels', '/reels-edit'."
---

# /reels-edit

1. Find the project (the folder under `projects/` with `.kit/installed.json`). Read `AGENTS.md` and `rules.md`.
2. Follow `workflows/editing.md`: start or check the watcher (`tools/reels_watch.py`), or run `tools/reel_takes.py --date F --report` and then `--burn` by hand.
3. Check every version's frames before anything is planned. Held versions get one line each: what's missing.
4. Plan the posting day (`workflows/posting.md`): `reel_takes.py --groups`, then `reels_publish.py plan`.
5. Tell them in one line how many versions post tomorrow and anything held.

Never move or rename the day's folders while the watcher or a cut is running. Nothing posts before their look OK and first test post (`rules.md`).
