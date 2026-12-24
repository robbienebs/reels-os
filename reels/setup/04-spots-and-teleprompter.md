# Setup 04: filming spots and teleprompter

## 1. Two spots
Each main script is filmed in two spots, read the same way twice, so one script gives two sets of 4 versions:
- **Spot A, FaceTime style**: phone in hand, close, front camera, like a video call.
- **Spot B, talk to camera**: phone on a stand, a step back, a different room.
Name them in `config.json` `filming.spots` (the ids name the files, for example `facetime-hook-1.mp4`). The Engine tells them apart by face size (A is closer); if that ever guesses wrong, `posts/<date>/spots.json` maps clip names to spots. The experiment script is filmed in one spot.

Ask which camera they use and don't assume one. Front camera, natural window light, a wireless mic, vertical video at 30 fps. HDR on is fine; the Engine converts it.

## 2. How to film a version
For each hook, three takes in this order:
1. the hook,
2. the body, read in **one take** start to finish (small stumbles are fine; it stays one piece),
3. the call to action, if the script has one.
Then the next hook, and its own body take again. Every version gets its own body take, because Instagram limits reach on reels it has seen before.

A false start: say the restart phrase (default "Claude, starting over", in `filming.restart_wake` and `filming.restart_phrases`) and start that take again. Everything before the phrase is dropped.

## 3. Teleprompter
Scripts render to `posts/<date>/reel-N/teleprompter.txt`. Two layouts (`scripts.teleprompter_order`):
- **compact** (default): HOOK 1 to 4, then the BODY once, then the CTA. Short, and proven in use: they scroll back to the body after each hook.
- **filming**: HOOK 1, BODY, CTA, then HOOK 2, BODY, CTA, and so on, so nothing scrolls back. Longer.
Ask which they want. Use any teleprompter app and set `scripts.teleprompter` to its name. If their app has a web editor you can reach in their browser, you may load scripts there for them, once `reels.py render` has written `teleprompter.txt` (the check, the hook audit and their OK: `workflows/hook-audit.md`); after each upload, check the text against `teleprompter.txt` and run `python3 tools/reels.py uploaded <folder> --url <link>`. A sign-in page means stop and tell them; never type a password. No teleprompter app: they read `teleprompter.txt` on their phone (AirDrop it) or on paper, and you run `uploaded <folder>` with no link once they have it.

## 4. Getting clips to the Mac
AirDrop to the Mac (files land in Downloads, `intake.folder`) or copy them there. The watcher (`tools/reels_watch.py`, started from a chat or Terminal) copies each new clip into the day's folder, checks it, and leaves the original where it was.
