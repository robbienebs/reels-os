# Hooks

Four hooks per script. Each is two layers that start at the same moment:
- **`say`**: the spoken first line, at frame one.
- **`text_box`**: the text line on screen for the first 3 to 4 seconds, 2 to 6 words, saying something different from the spoken line.

**The imperative:** both layers of every hook drive curiosity and interest, and less is more: the fewest words that keep the gap open. The spoken line runs 20 words at most (`hooks.say_max`), the text line 2 to 6.

## Open a curiosity gap
Reels compete for attention; the hook has to make the next 5 seconds feel necessary.
- Hold back what the body pays off in its first line or two. Name the thing without giving it away ("the one thing I check before every client's first week").
- Flip common advice into a paradox, or drop the viewer into a moment they know.
- Never state the lesson in either layer. If the hook gives the point away, the body has nothing left.
- No empty call-outs ("listen", "watch this", "this is for you").
- Base it in a lesson or a story they actually have.

## Model on their proven openers
`library/hook-bank.md` holds the first lines of their best reels, ranked by views, with the lever each uses. New hooks borrow those shapes and fill them with their words. A hook you invent from scratch is the last resort, and its `modeled_on` says so.

## The method
1. Write the body first.
2. Write about 20 candidate hooks for it.
3. Keep 4 that pass three tests: a concrete picture in the first words, a tension the viewer wants to argue with, a payoff they can't guess.
4. Cold read each as their audience scrolling late at night. Would they stop?
5. The 4 kept hooks use 4 different levers: **story, contrarian, question, promise, confession, insider** (`hooks.levers`). Record each one's `lever` and `modeled_on`.
6. Each hook leads cleanly into the same first body line.
7. **Audit.** `reels.py check`, then a fresh reviewer (`workflows/hook-audit.md`), then their OK. A hook the reviewer fails gets rewritten, shorter first.

## Call out the audience
The text line names the audience with one of `audience.text_words`. The spoken line names them inside a sentence the way they really talk ("Have you ever noticed how most new runners..."), with one of the text words or `audience.say_words`. Don't open every spoken line on a bare "Runners," call-out.

## The text line says less
The fewest words that keep the curiosity. Cut the words that explain: a leading Why, How, What or The, and "I have". "My problem with meal plans" beats "Why I have a problem with meal plans". Their original text lines on re-scripts stay word for word.

## After posting
The 48 hour results per hook and lever go to `posts/hook-results.jsonl`. Each week, add the new winners' openers to the hook bank and drop the shapes that keep losing.
