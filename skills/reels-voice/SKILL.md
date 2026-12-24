---
name: reels-voice
description: "Build or refresh the creator's voice files from their own recordings (calls, podcasts, past reels, voice memos) so reel scripts sound like they talk, not like an AI. Use for 'build my voice', 'refresh my voice', 'I added recordings', 'make it sound like me', '/reels-voice'."
---

# /reels-voice

1. Find the project (the folder under `projects/` with `.kit/installed.json`). Read its `AGENTS.md` and `rules.md`.
2. Follow `setup/02-voice.md` from the step that fits: new recordings go in `voice-data/recordings/`, then `tools/voice/voice_ingest.py scan` and `build`, `analyze.py`, `recurring.py`, `excerpts.py`.
3. Write or update the OS `references/voice.md`, `voice-phrasebank.md`, `voice-stories.md` (every story flagged PUBLIC, ASK or PRIVATE), `beliefs.md` and `voice-rules.json` from what they said. Archive the old `voice.md` first.
4. Show them a short summary and two sample hooks made only from their words. Their corrections go into the voice files and `rules.md`.

Other people's words are a comparison baseline only: never quote or name them. Never invent a story, a phrase or a belief.
