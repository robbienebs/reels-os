# Posting

## Engine: the plan and the publisher
1. After the cut: `python3 tools/reel_takes.py --date F --groups posts/F/groups.json`, then `python3 tools/reels_publish.py plan --date F+1 --groups posts/F/groups.json`. Only the blocks the ramp gives F+1 are planned; versions for other blocks are kept in the schedule as unused.
2. The `publisher` job (every 5 minutes) builds each reel's container about 2 hours before its slot, publishes it at the slot, reads it back, and never posts anything twice. A slot with no container 15 minutes after its time is marked missed, not posted late.
3. Each post: media type REELS, `trial_params` with `instagram.graduation` (MANUAL: they choose who sees it after the trial), not shared to the feed, an empty caption, the cover at 1.5 seconds.
4. `python3 tools/reels_publish.py status --date D` shows every slot.

## Reposts
One proven original a day can go out at `repost.at` when one is due (`winners.py list --repost`: 60 days since it last went up, a talking head they marked repost-ok, at least 720 pixels wide). It posts as a regular reel kept off the grid, never as a trial (Instagram limits trials it has seen before). With cross-posting on, repurpose.io carries it to TikTok and YouTube Shorts like any other reel.

## Rules
- Never upload footage again as a trial reel once it has been shared, even if it was deleted.
- Nothing under the post: captions are burned into the video, the caption field stays empty (`instagram.caption`).
- Trial reels don't land on the grid. A winner they share to followers may; if they keep a curated grid, they remove it from the grid in that post's menu.
- Read the quota (`reels_publish.py limit`) before a step up; Instagram also caps trial reels a day without publishing the number.

## When something fails
The publisher retries a failed container up to 3 times while there's time, then sends a notice; the morning message lists anything that didn't post. Usual causes: the Mac was asleep, the video link failed (`media_link.order`), the token lapsed (`ig_connect.py`), or Instagram refused the file. If the publisher misbehaves, uninstall its job (`doctor.py jobs --remove`) and post by hand until it's fixed.

## TikTok, YouTube Shorts and Facebook
repurpose.io picks every new reel up from their Instagram, trial reels included, and posts it to TikTok and YouTube Shorts (`setup/08-repurpose-io.md`). Nothing on the Mac takes part. If a version doesn't arrive, check the workflow in repurpose.io first: the trial reels setting and the connections. Facebook gets them from Instagram's own setting for sharing reels to Facebook, not from repurpose.io (setup 08).

## Core: by hand
For each slot in the morning message: open the Instagram or Edits app, pick the version, turn Trial reel on, leave the caption empty, and share at the slot time. repurpose.io picks those up for TikTok and YouTube Shorts the same way.
