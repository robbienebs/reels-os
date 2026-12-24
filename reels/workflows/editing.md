# Editing (Engine)

F is the filming day. Never move or rename F's folders while the watcher or a cut is running: a cut loads the scripts when it starts and writes `post.json` when it ends.

## 1. Intake
```bash
python3 tools/reels_watch.py              # every 60 s until intake.until; run it in the background from a chat or Terminal
python3 tools/reels_watch.py --once       # one pass now, then the cut
```
Each new video in `intake.folder` (AirDrop puts them in Downloads) is copied byte for byte into `posts/F/reels-raw/` once it stops growing, checked with SHA-256 (ledger `intake.json`; the originals stay put). Renders and files with no sound are skipped. When no new clip has come for `intake.quiet_min` minutes, it cuts and burns everything. Background jobs can't read Downloads on macOS, so it runs from a session.

## 2. The cut
```bash
python3 tools/reel_takes.py --date F --report     # what it found, cut nothing
python3 tools/reel_takes.py --date F --burn       # cut every version and burn the look
```
- Each clip gets word timings from ElevenLabs once (cached next to the clip as `<clip>.words.json`, never paid for twice).
- Every hook, body and call to action is found by its words in any order. The last full read wins, so retakes and anything before the restart phrase drop out. A line they said their own way is used as said.
- Each version is at most three pieces from its own takes: hook, body, call to action. **The body is never cut inside**; only the ends are trimmed. A clip can also hold a whole version in one take.
- Tight trims between pieces, one steady frame (no zooms), original audio at about -14 LUFS, 1080x1920 at 30 fps, HDR converted, and the first frame never black (it becomes the cover otherwise).
- Spots come from face size (`filming.spot_detect`); `posts/F/spots.json` (`{"clip name": "spot id"}`) overrides it.
- A version missing its body waits for more footage. A missing hook just means one fewer version.
- Output per version: `reel-N/versions_v2/<spot>-hook-M.mp4`, and burned `reel-N/burned/<spot>-hook-M.mp4` with a preview, a frame sheet and the 3:4 profile tile.

## 3. Check before anything is planned
- Look at every frame sheet and tile: the text line readable and clear of the face, captions inside the safe zone, the call-to-action box while it's said.
- `python3 tools/av_sync_check.py --date F`: lip sync for every piece (fails over `audio.sync_limit_ms`).
- `python3 tools/reels_review.py build --date F` and `serve`: one page on this Mac to watch every version before it posts.
- Read each version's `dropped` words in `post.json`: anything important cut out? If they reworded past recognition, skipped lines or added some, write `as_said` in `post.json` (each line as they said it, with a note on what was left out) and cut again.
- The first cut ever goes to them for the one-time look OK (setup 05) before anything posts.

## 4. Plan the posting day
```bash
python3 tools/reel_takes.py --date F --groups posts/F/groups.json
python3 tools/reels_publish.py plan --date F+1 --groups posts/F/groups.json
```
Then one line to them: how many versions post tomorrow, anything held and why. More in `workflows/posting.md`.

## Core
They edit in their own app with the same rules: hook, body in one piece, call to action; the look from setup 05; one file per version. Name the files `<spot>-hook-<n>.mp4` so the winners line up.
