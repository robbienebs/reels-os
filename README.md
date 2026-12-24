# reels-os

A blank slate of a reels system that runs inside your AI operating system: it learns how you talk, writes your scripts the way proven reels are built, cuts what you film, and posts Instagram trial reels on a schedule that ramps your account from 4 to 20 a day.

It installs as one project inside the AI OS you already run (the starter template with `CLAUDE.md`, `context/`, `references/` and `.claude/skills/`). It reads your second brain, and builds your voice from your own recordings, so the scripts sound like you on camera and not like an AI.

## What you get
- **Your voice, from your own words.** Drop in transcripts of your calls, podcasts, past reels and voice memos. The voice builder finds how you actually talk: your phrases, your openers, your stories, what you believe. It writes them into your OS `references/` so every script draws on them.
- **Scripts that hold attention.** One script, 4 hooks. Each hook has a spoken line and a short on-screen text line, each opens a curiosity gap in as few words as it takes, and the 4 test 4 different levers. Proven reels come back first (re-scripted every 2 to 3 weeks, originals reposted every 60 days). New ones come from your brain dump, never from thin air. Before a script reaches your teleprompter, a fresh reviewer that didn't write the hooks grades them, and you read and OK it.
- **A filming routine that scales.** Each script is read in 2 spots, and every version is filmed as its own takes: hook, body in one take, optional call to action.
- **An editor that does the boring part (Engine).** Clips you AirDrop are sorted into hooks, bodies and calls to action by their words, cut tight, given the on-screen look (white text on red boxes, word-by-word captions), and checked frame by frame.
- **Posting on a ramp.** Instagram trial reels through the API in 5 blocks a day, 45 minutes apart. Winners after 48 hours get shared to your followers. Everything can also go to TikTok and YouTube Shorts through repurpose.io, and to Facebook through Instagram's own sharing setting.
- **It learns.** Every correction you make becomes a dated rule in your own `rules.md`, and an update never overwrites it.

## The ramp
Every account starts at 4 a day and steps up once a week:

| Week | Reels a day | What you film the day before |
|---|---|---|
| 1 | 4 | Script 1 in spot A: 4 hooks, each with its own body take |
| 2 | 8 | Script 1 in spots A and B |
| 3 | 12 | Plus the experiment script, in one spot |
| 4 | 16 | Plus script 2 in spot A |
| 5 on | 20 | Plus script 2 in spot B |

A step up waits while Instagram's Account Status shows a restriction. If your account doesn't have the Trial reel option yet, the same ramp posts as regular reels in the Reels tab only (off your grid) and switches to trial reels the day the option shows up. Details: `reels/workflows/ramp.md`.

## Two tiers
| | Core | Engine |
|---|---|---|
| Voice builder, scripts, hooks, filming plan, ramp, winners | yes | yes |
| Needs | your AI OS (Claude Code or Codex) | Core, plus a Mac with Homebrew ffmpeg, an ElevenLabs key, your own Meta developer app and a Google Cloud Storage bucket |
| Editing | you edit in your own app | cut, look and captions done for you |
| Posting | you post by hand from the Instagram or Edits app at the block times, with Trial reel on | posts on its own through the Instagram API |
| TikTok and YouTube Shorts | optional: repurpose.io picks every reel up from your Instagram | the same |

Start on Core if you're not ready to set up the Engine. Your setup interview asks.

## What it costs to run
- Your AI plan (whatever runs your OS).
- Engine: ElevenLabs transcription, a few cents per clip. Google Cloud Storage for the video links, usually pennies a month.
- repurpose.io, only if you want TikTok and YouTube Shorts: Free for a test (10 posts), Starter ($35 a month, 1,000 posts) through week 4, Pro ($79 a month, unlimited) from week 5. Check their pricing page; it changes.

## Install
1. Clone or download this repo somewhere **outside** your OS folder (never inside `projects/`).
2. Open your AI OS in Claude Code (or Codex) and say:
   > Install reels-os from `<path to this folder>` into my OS. Follow its INSTALL.md.
3. Your AI runs `python3 kit.py install --os <your OS>` as a dry run, shows you what it will add, then installs it on your OK and starts the setup interview (`/reels-setup`).

Updating later: `UPDATE.md`. Your own files (settings, rules, strategy, hook bank, posts, voice files) are never overwritten.

## What a day looks like
| When | What | Who |
|---|---|---|
| Evening | Tomorrow's scripts are written and checked, a fresh reviewer grades the hooks, and you read them in the chat; your OK loads them into your teleprompter | your AI, then you |
| Morning, 7 AM | One message: what posts today, the ramp, winners to share, what to film | your AI |
| Whenever | You film each script in its spots and AirDrop the clips to your Mac | you |
| As clips land | Takes sorted, cut, look burned in, checked; tomorrow's schedule planned | Engine |
| Posting day | Each reel posts at its slot, no chat needed | Engine (background job) |
| 48 hours later | The best version of each script is picked; you tap Share to followers in the app | Engine, then you |

## What's proven and what's still being tested
Run on a real account: the script method (4 hooks, the curiosity rules, brain dumps, proven re-scripts and reposts), filming each version as its own takes (versions that shared one body got 0 reach as trial reels), the cut rules, the look, the winners catalog, repurpose.io carrying trial reels from Instagram to TikTok, and Instagram sharing API reels to Facebook on its own.

Built and tested on sample clips and a fake Instagram API, not yet on a live account: posting at block times through the API, the ramp scheduler, the switch to regular reels when trials aren't offered, the 48-hour winner reads through the API, and YouTube Shorts through repurpose.io. The hook audit by a fresh reviewer is new in this version. The guides say so where it matters. Updates will mark them proven as they run live.

## Map
```
README.md   INSTALL.md   UPDATE.md   CHANGELOG.md   LICENSE   kit.py   kit-manifest.json
reels/      the project (becomes projects/reels/ in your OS)
  AGENTS.md         how your AI runs it
  setup/            the one-time steps, 01 to 08
  workflows/        the daily jobs
  templates/        starting copies of your own files
  tools/            the Engine (Python 3.9+, macOS)
skills/     reels-setup, reels-voice, reels-script, reels-edit, reels-post, reels-today
examples/   a made-up creator, to see what a finished setup and a day look like (not installed)
tests/      checks for the tools (not installed)
```
