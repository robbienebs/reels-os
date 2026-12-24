# Learning from them

The system gets better each time they correct it. Their words are the only rules.

## When they correct you
1. Add it to `rules.md` in the same turn: the date, their exact words in quotes, and what it changes (which job, which file or setting).
2. Apply it now, to the thing in front of you and anything else it touches.
3. If it's a setting, change `config.json` too, and say which key.
Never write lessons into `workflows/` or `tools/`: an update replaces those files. If a tool needs a code change to follow a rule, make it, note it under that rule in `rules.md`, and tell them the next update keeps a copy of the changed file in `archives/` and replaces it (UPDATE.md in their copy of the reels-os repo).

## Your own ideas
When you notice a pattern (they reword the same kind of line every time, a lever keeps losing), propose it as a rule in one line. It becomes a rule only on their yes; until then it's a default and you label it that way.

## Signals to read
- What they changed in the teleprompter before filming, and what they said differently on camera (`as_said` in `post.json`). The same change three times is a rule to propose.
- `posts/reels-pace.json`: how many words a second of finished reel costs at their pace. The length check uses it.
- `posts/hook-results.jsonl`: which levers, openers and spots win.
- Their voice files go stale; refresh them monthly (`setup/02-voice.md`).
