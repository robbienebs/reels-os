# Setup 05: the look, and their one-time OK

## The default look
- **Text line**: white bold Inter on red rounded boxes (`#FF3351`), one box per line, about 16 to 28 percent down the frame: low enough to stay under the app's top bar, high enough to read in the 3:4 profile tile. If it would cover their face it moves up. It shows while the hook plays (3 to 4 seconds).
- **Call to action**: the same box with `cta.text_box`, while they say it.
- **Captions**: white bold Arial with a black outline, 1 to 3 words at a time, each word appearing as it's said, centered in the lower third and clear of the like, comment and share buttons.
- **Cover**: the frame at 1.5 seconds.
- **Cut**: tight, one steady frame, no zooms or punch-ins, no music, original audio at about -14 LUFS.

Colors, fonts, sizes and positions are in `config.json` under `look`. Core users recreate it in their own app: same box color, same positions, word-by-word captions.

## The one-time OK
After their first filming day, cut one version (`workflows/editing.md`), burn the look, and send them the preview and its frame sheet. Ask: post them like this, or changes? Change what they ask, send it again, and when they say yes, add to `rules.md`: their words, the date, "look approved". Nothing posts before this line exists.
