# Setup 03: audience, topics and call to action

Goal: `strategy.md`, the audience words in `config.json`, and a starting topic list. Ask, one or two questions at a time, and fill in what you already know from `context/business.md` and the voice files.

## 0. Who they are
`creator.name` and `creator.niche` in `config.json`. `creator.handle` fills itself in when they connect Instagram (setup 06); Core users give it here.

## 1. Who the reels are for
- Who exactly (role, stage of life, the moment they're in).
- **The words that audience uses for itself.** Every hook names them: the on-screen text line uses one of `audience.text_words`, and the spoken line uses one of those or `audience.say_words` (looser forms, places or groups the audience recognizes). Example for a creator who helps new runners: text words `runners`, `beginner runners`; say words `running`, `your first 5K`. A plural also matches its singular ("runners" matches "runner"). Set `audience.callout_required` to false only if they don't want call-outs.

## 2. Pain points
Five problems the audience feels, named the way the audience says them. You may learn that wording from their calls, comments and DMs, but write it as a paraphrase: scripts never quote or name another person. Scripts rotate through all five before repeating one.

## 3. Topics
What they talk about most (`tools/voice/recurring.py` shows it), what they have strong opinions on, the stories they tell. Write them into `library/topics.md` with a pain point each. New scripts start from this list.

## 4. The offer and call to action
- What the call to action points to (usually something free, linked in their bio).
- `cta.say`: the line they'll say, in their words.
- `cta.text_box`: the same idea in 6 or 7 words, shown in the text box while they say it.
- `cta.match_words`: words in that line (bio, link, profile) so a reworded call to action is still recognized when cutting.
`reels.py new` puts `cta.say` and `cta.text_box` into every new main script; take them out of a script that shouldn't have one. The call to action is optional on any script; some reels do better without one.

## 5. Never say
Claims they can't make, words they hate, topics that are off limits. They go in `strategy.md`, in `scripts.banned_phrases` (the script check fails any hook, body line or call to action that uses one), and in `banned_phrases` of their `references/voice-rules.json` (so captions, DMs and anything else written as them are checked too).

Done when `strategy.md` has every section and `python3 tools/reels.py check` no longer complains about empty audience words.
