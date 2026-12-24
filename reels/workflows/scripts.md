# Scripts

Read first: `rules.md`, `strategy.md`, the voice files (the start-here section of `references/voice.md` says what to load), `library/hook-bank.md`, `library/topics.md`, `python3 tools/reels.py recent` (the last 14 days) and, Engine, `python3 tools/winners.py list --eligible`.

## How many
`python3 tools/reels.py new --date F` makes `posts/F/reel-N/post.json` for what the ramp needs on F+1: main script 1, main script 2 from step 4, and the experiment script from step 3. Main scripts are read in two spots; the experiment script in one.

## Proven first
For each main script, reuse an idea that already worked:
1. Pick a topic from `winners.py list --eligible` (DUE first, then most views). Rotate pain points; no topic within 14 days of its last use. A topic they ask for beats the spacing.
2. `python3 tools/winners.py show KEY` and read the transcript whole. Keep their angle, their lines and their order where they're strong. Cut it to length.
3. Write 4 hooks (`workflows/hooks.md`) with their original hook as one of them: its spoken line their own first line, its text line their original on-screen text word for word, marked `"original": true`.
4. `sources` gets the winner's link; `post.json` gets `"winner": {"key", "link", "views", "how": "rescript"}`. After the teleprompter upload: `python3 tools/winners.py use KEY --date F --reel N --how rescript`.
Core: the same, with the winners they name or that you find in their profile with them.

**When the proven reel is short** (a 20 to 40 second one-liner against a 60 to 75 second main script): ask them once which they want and note it in `rules.md`. Either keep it short (set `length_s` on that script to fit the original), or build the body out with more of their own spoken words on the same idea (their other transcripts, `as_said` lines, the voice files), in their order. Never pad it with new copy.

**When you only have a transcript** (no Instagram data yet, or Core): `"winner": {"key": null, "source": "<the transcript file>", "how": "rescript"}`. Hook 1's spoken line is their original first line; write a new text line that passes the checks and don't mark it `original` (that flag is only for their original on-screen text, word for word). Skip `winners.py use`.

## New scripts: their brain dump, never from thin air
The experiment slot, a topic they bring, or a day with no proven topic due:
1. Suggest 3 to 6 topics from `library/topics.md` and what they talk about in their calls.
2. They pick one. Ask 3 questions that pull out the story, the opinion and the example.
3. They brain dump by voice (a voice memo, or speech to text in the chat).
4. Cut it in their sentences to length and write the hooks. Then the check, the hook audit and their OK (`workflows/hook-audit.md`), like every script.
Never write a new topic's script straight from call transcripts: the calls give topics, the brain dump gives the script. (A re-script of a proven reel may use their spoken words from transcripts; that's above.) A re-script that adds lines they haven't said yet counts as a new script: mark it `"new_lines": true`.

## Talk like them
- Bodies come from what they said out loud (a transcript, their brain dump, the lines they said on camera for past scripts in `as_said`), in their order and sentence shape. Never from captions or written posts.
- Full spoken sentences with their own connectors and fillers, not clipped fragments, tidy one-line morals, or "X, not Y" pairs they never say.
- Read every line aloud as them. A line that isn't in a transcript, an `as_said` or the voice files gets rewritten until it could be.

## The format (`post.json`)
- `status`: `draft` (being written), `scripted` (passes the check), `awaiting ok` (hooks audited, waiting for their read), `approved` (their OK), `in teleprompter`, then the cut and posting tools add `versions_v2` and the schedule tracks each post.
- `brain_dump`: where a new script's brain dump came from (the memo file or "chat, <date>"); empty for re-scripts.
- `title`: what it's about, no colon (some teleprompter apps drop it). `topic`, `pain_point`, `why`.
- `hooks`: 4 of `{"say", "text_box", "lever", "modeled_on", "original"}`.
- `body`: the lines, each 22 words or fewer (`scripts.max_take_words`), read as one take.
- `cta` and `cta_text_box` (6 or 7 words), or none.
- `sources`: where every story, line and number came from.
- `checks`, `hook_audit` and `creator_ok`: written by `reels.py check`, `audit` and `approve`, each tied to the script's words (`script_hash`). `new_lines`: true when a re-script adds lines they haven't said yet.
- Length: main scripts 60 to 75 seconds, the experiment 60 to 90 (`scripts.*_seconds`, or `length_s` on one script). The estimate uses their measured pace from `posts/reels-pace.json`, which learns from every cut: people say more on camera than the script holds.

## Check, audit, their OK, then load
```bash
python3 tools/reels.py check posts/F/reel-1 posts/F/reel-2     # must say PASS
python3 tools/reels.py show posts/F/reel-1 --for-audit          # what the fresh reviewer gets (workflows/hook-audit.md)
python3 tools/reels.py audit posts/F/reel-1 --file .cache/hook-audit/F-reel-1-r1.json
python3 tools/reels.py show posts/F/reel-1                      # what they read in the chat, as plain text
python3 tools/reels.py approve posts/F/reel-1 --words "<their exact words>"
python3 tools/reels.py render posts/F/reel-1 posts/F/reel-2    # script.md, teleprompter.txt, teleprompter.html
python3 tools/reels.py uploaded posts/F/reel-1 --url <link>    # after it's in their teleprompter
```
The check covers hook count, audience call-outs, spoken hook length, text line length, banned phrases, 4 different levers, take length, estimated length, sources, dashes and the voice check. Never load a failing script. Render writes no teleprompter text until the check, the hook audit and their OK are all on the current words.

A change they ask for: edit `post.json`, check, the hook audit, their OK on the new words, render, replace it in the teleprompter, `uploaded` again.
