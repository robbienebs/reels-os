# Take a new version of reels-os

1. Get the new version in your copy of this repo (outside your OS folder): `git pull`, or download it again.
2. Read `CHANGELOG.md` for what changed.
3. Dry run:
   ```bash
   python3 kit.py update --os "/path/to/your/os"
   ```
   It lists what it would add, update, retire or archive. Nothing changes yet.
4. On the creator's OK:
   ```bash
   python3 kit.py update --os "/path/to/your/os" --apply
   ```
5. Run `python3 projects/reels/tools/doctor.py` in the OS, and `python3 kit.py check --os ...`.

## What an update never touches
`config.json` (it only gains new settings, your values stay), `rules.md`, `strategy.md`, `library/` (hook bank, topics, winners), `posts/`, your voice files in `references/`, your tokens and keys, the background jobs you installed, and anything git-ignored (`.cache/`, `voice-data/`, `.venv/`).

## If you changed a kit file
The update only replaces a kit file you haven't changed. If you changed one and this version changes it too, your copy is saved to `archives/reels-kit-<date>/` in your OS first, and the update tells you which. If this version doesn't touch it, your change stays.

Lessons belong in `rules.md`, not in the kit's workflow files, so this should be rare.

## After the update
If `tools/` changed and the background jobs are installed, reinstall them so they pick up any new settings:
```bash
python3 projects/reels/tools/doctor.py jobs --install
```
