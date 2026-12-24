# Hook audit: a fresh reviewer, then the creator, before the teleprompter

The hook decides whether anyone watches, and whoever wrote a hook is the worst judge of it. So every script gets two reads before it goes to the teleprompter: a reviewer that didn't write it, then the creator.

## The imperative
Every hook, the spoken line and the text line, drives curiosity and interest. Less is more: the fewest words that keep the gap open win.

## The order, for every script (proven re-scripts included)
1. Write it: `workflows/scripts.md` and `workflows/hooks.md`.
2. `python3 tools/reels.py check posts/F/reel-N` must PASS. Among its checks: a spoken hook over `hooks.say_max` words (20) fails, and so does a text line outside `hooks.text_words` (2 to 6). Their original hooks from past winners are exempt.
3. The hook audit: a fresh reviewer grades every hook (below). On a FAIL, rewrite the flagged hooks (shorter first), check again, and audit again with a NEW reviewer. After two failed rounds, stop rewriting and show the creator the script with the reviewer's flags.
4. The creator's read, the day before they film: show them the script in the chat as plain text, exactly as `python3 tools/reels.py show posts/F/reel-N` prints it (no code blocks; they may read it on a phone). Record their OK in their exact words: `python3 tools/reels.py approve posts/F/reel-N --words "<their words>"`. If they want changes, edit the script and take the new words through steps 2 to 4 again. Wording they dictate themselves together with a go ("change hook 2 to ... and load it") is their OK on that wording once it passes the check and the audit has run; tell them in one line if the reviewer flagged it.
5. `python3 tools/reels.py render posts/F/reel-N`: only now does it write `teleprompter.txt` and `teleprompter.html`. Load the script into their teleprompter (setup 04), then `python3 tools/reels.py uploaded ...`.

`tools/reels.py` enforces this: render writes no teleprompter text and `uploaded` records nothing until the check passed, the audit ran and their OK came in, all on the script's current words. Any edit to a hook, the body or the CTA undoes all three. `reels.py status` shows what each script still needs.

`scripts.need_ok` in `config.json` is `all` by default: every script waits for their OK. `new` lets a proven re-script made only of their own words skip it, unless the reviewer flagged it; new scripts, and re-scripts marked `"new_lines": true`, still wait. Change it only on their word, and put their words in `rules.md`.

## The reviewer
- A fresh context that didn't write the hooks: a subagent if your AI can start one (in Claude Code, the Agent tool), otherwise a new chat or session given only what's below.
- It gets only the words: `python3 tools/reels.py show posts/F/reel-N --for-audit` (the title, each hook's spoken line and text line, the body, the CTA). Never the writer's `why`, levers, sources or notes: it meets the hooks the way a viewer does.
- It reads this file, `library/hook-bank.md` (their proven openers) and `strategy.md` (who the audience is). One reviewer per round can grade all of a day's scripts.

## What it grades, per hook: each layer, and the two together
1. **Curiosity.** The spoken line opens a gap that the body pays off, and holds back the answer. If you can guess the payoff from the hook alone, it fails. A text line that states the point fails.
2. **Interest.** Someone in their audience, scrolling late at night, would stop: a concrete picture in the first few words, and a tension they would argue with or answer in their head. Bland, generic or templated fails.
3. **Less is more.** Every word earns its place. If a shorter line keeps the same curiosity, the hook fails until it's cut; give the shorter line. Text lines are 2 to 6 words, the fewer the better.
4. **The two layers together.** The text line pulls on its own, fits its spoken line and adds to it. It doesn't repeat it, give its answer away, or point at a different idea.
5. **Their voice.** The spoken line sounds like the creator talking, like their openers in the hook bank, not a headline or ad copy. The audience is named the way `workflows/hooks.md` says.
6. **Grammar and spelling** in both layers. Their own hooks from past winners keep their wording: grade them, but don't fail them on grammar.

A hook passes only when all six pass. The script passes only when every hook passes.

## What it returns
Only JSON, one object per script:

```json
{"reel": "posts/F/reel-1", "by": "fresh reviewer", "summary": "one line",
 "hooks": [{"n": 1, "verdict": "pass", "problems": [], "say_suggest": "", "text_suggest": ""}]}
```

`verdict` is `pass` or `fail`; `problems` is empty on a pass. Suggestions are optional: a shorter or stronger line in their voice, the audience still named. The writer uses one only if it passes `reels.py check` and the next round's reviewer. Save each object as `.cache/hook-audit/F-reel-N-r<round>.json` and record it: `python3 tools/reels.py audit posts/F/reel-N --file <that file>`.

## The brief to give the reviewer (as is, with the scripts pasted under it)
You are auditing Instagram reel hooks before the creator sees them. In this project, read `workflows/hook-audit.md` (what to grade, and the JSON to return), `library/hook-bank.md` (their proven openers) and `strategy.md` (who their audience is). You did not write these hooks and have no stake in them: grade them the way someone in their audience, scrolling late at night, would meet them. Be strict: every spoken line and text line has to drive curiosity and interest, and less is more. For each hook give a verdict and its problems, and when it fails, a shorter or stronger spoken line and text line in their voice. Read only those three files and change nothing. Return only the JSON objects, one per script.

If a run can't start a fresh reviewer (a scheduled task without subagents), leave the script at `scripted`, say the audit is still to run, and run it in the next chat with the creator, before they read the script.
