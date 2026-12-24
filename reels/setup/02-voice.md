# Setup 02: their voice (also `/reels-voice`)

Goal: voice files in the OS `references/` that let you write a script they could read without changing a word. Built from how they **talk**, not how they write.

## 1. Read what the OS already knows
`context/business.md`, `references/voice.md` (often just two writing samples from onboarding), anything else in `references/` about them, `connections.md`. Note what's there; you'll keep their samples.

## 2. Gather recordings
Ask for as much of their own speech as they have. Best first:
1. **Their past talking-head reels.** Engine, after setup 06: `python3 tools/winners.py scan`, tag the talking heads, then `python3 tools/winners.py transcribe` (ElevenLabs, a few cents each; ask first). Core: they download transcripts with any transcription app.
2. **Calls**: coaching calls, sales calls, group calls (Zoom, Riverside, Otter or Descript transcript exports; Fathom users can run `python3 tools/voice/fathom_pull.py`).
3. **Podcasts and YouTube**: the transcript or caption files (.vtt, .srt).
4. **Voice memos**: brain dumps they record on a walk, transcribed.
5. **What they typed** (DMs, emails, posts): useful for captions, not for spoken scripts.

They drop the files into `projects/reels/voice-data/recordings/` (any folders inside are fine), one recording per file: one reel per `.txt`, so each reel's first line is found as a real hook. Raw files never leave `voice-data/`, which is kept out of git.

## 3. Find their words
```bash
python3 tools/voice/voice_ingest.py scan                     # every file, its format, every speaker with word counts
python3 tools/voice/voice_ingest.py build --me "Their Name"  # the labels that are them (ask; there may be several)
python3 tools/voice/analyze.py                               # stats, their phrases, openers, story and belief passages
python3 tools/voice/recurring.py                             # what they repeat across sources
python3 tools/voice/excerpts.py stories                      # passages to read (also: beliefs, topics)
```
Files with no speaker labels count as theirs (their own reels, memos, solo podcasts) unless they say otherwise. Other people's words are only a baseline for comparison: never quote them, never name them.

The story finder looks for common story openers ("I remember", "the first time", "when I was"). It misses stories told other ways, so read the transcripts for their own markers ("my first", "I walked", "back when") and pull those with `python3 tools/voice/excerpts.py search "my first|I walked"`.

## 4. Write the voice files
Archive their current `references/voice.md` to `archives/voice-<date>.md` first. Then write, from `templates/voice/`:
- **`references/voice.md`**: a start-here section (what to load for a reel script), their hard rules, how they sound on camera (energy, swearing, humor, how they address the viewer), sentence shape (length, how they build a point, how they land it), the connectors and openers they really use, what they never sound like, and a section of untouched samples (keep their onboarding samples here).
- **`references/voice-phrasebank.md`**: their real phrases with counts from `analyze.py`, grouped (openers, transitions, sayings, how they push back).
- **`references/voice-stories.md`**: each story they tell, with its beats, the point it carries, their own lines, and a flag: **PUBLIC** (they already tell it publicly), **ASK** (private, or names a real person: draft it, get their OK), **PRIVATE** (never used; listed only so you avoid it).
- **`references/beliefs.md`**: what they teach, as they say it.
- **`references/voice-rules.json`**: from `templates/voice-rules.example.json`, plus anything they never want to see.

Every line you write about them comes from the recordings. Where you guess, say so in the file.

## 5. Check it with them
Show a one-screen summary and two sample hooks written only from their words. Their corrections go into the voice file and, as dated quotes, into `rules.md`.

Refresh when they add recordings, or monthly: drop the new files in, run steps 3 and 4 again, and keep what they corrected.
