---
name: reels-post
description: "Everything about posting reels: tomorrow's schedule, whether today's posted, fixing a failed or missed slot, the 48 hour winners to share, reposting proven originals, and sharing to TikTok and YouTube Shorts through repurpose.io. Use for 'what's posting', 'did it post', 'the reels didn't go out', 'winners', 'repost', 'cross-post', '/reels-post'."
---

# /reels-post

1. Find the project (the folder under `projects/` with `.kit/installed.json`). Read `AGENTS.md` and `rules.md`.
2. Posting and schedules: `workflows/posting.md` (`tools/reels_publish.py status --date D`, `plan`, `limit`).
3. Winners and reposts: `workflows/winners.md` (`tools/reels_winners.py`, `tools/winners.py`).
4. TikTok and YouTube Shorts: `setup/08-repurpose-io.md`. repurpose.io picks reels up from Instagram; nothing on the Mac does it.
5. Say what happened plainly: posted, failed (and why), or missed. A reel counts as posted only when the read-back has its link.

Never post anything by hand through the API from a chat. Never upload footage again as a trial reel once it has been shared.
