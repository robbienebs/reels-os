# Tests

Run from the repo root with the Mac's own Python 3. Each works in temp folders and changes nothing else; none calls Instagram, ElevenLabs or any paid service.

| Test | What it proves |
|---|---|
| `test_ramp.py` | 4, 8, 12, 16, 20 a day one step a week; a restriction holds the step and rolls back one already fixed |
| `test_publish.py` | a fake posting day: only the ramp's blocks post, each once at its time; refused trials fall back to regular reels and retry Monday; 48 hour winners; the morning message |
| `test_install.py` | install and update into throwaway AI OS folders never overwrite the creator's own files |
| `test_scripts.py` | the demo's scripts pass the checker, and broken ones fail for the right reasons |
| `test_edit.py` | synthetic clips (macOS speech, test video) sorted into takes, cut, given the look, grouped for the ramp |
| `test_voice.py` | made-up transcripts in every supported format become a corpus, an analysis, and a voice check |
