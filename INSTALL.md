# Install reels-os into your AI OS

For your AI to follow, with you watching. Nothing outside your OS folder changes, and nothing is installed until you say OK.

## 0. Before you start
- Your AI OS folder has a `CLAUDE.md` or `AGENTS.md` at its root and a `projects/` folder.
- This repo sits **outside** that folder. If it's inside, move it first.
- You know which tier you want. Core needs nothing else. Engine needs a Mac (setup 01 checks it).

## 1. Dry run, then install
```bash
python3 kit.py install --os "/path/to/your/os"
```
It lists every file it would add, without changing anything. It stops, changing nothing, if `projects/reels` or a skill with the same name already exists (use `--name` for another project folder name).

Show the list to the creator. On their OK:
```bash
python3 kit.py install --os "/path/to/your/os" --apply
```
That copies:
- `reels/` into `projects/reels/` (or your `--name`)
- the six skills into `.claude/skills/`, or into `.agents/skills/` with links in `.claude/skills/` if the OS already keeps its skills there
- starting copies of the creator's own files: `config.json`, `rules.md`, `strategy.md`, `library/hook-bank.md`, `library/topics.md`, plus empty `posts/` and `voice-data/recordings/`
- `.kit/installed.json`, the record that lets updates leave the creator's changes alone

## 2. The judgment steps (your AI does these, the script doesn't)
1. **Router.** Add `projects/reels` to the OS `CLAUDE.md` map and project table (and to `AGENTS.md` if the OS has one), one line: reels-os, the reels system, and where to resume (`projects/reels/AGENTS.md`).
2. **`connections.md`.** Add rows, status "not connected yet": Instagram API (Engine), ElevenLabs (Engine), Google Cloud Storage (Engine), repurpose.io (optional).
3. **`decisions/log.md`.** One dated entry: reels-os installed, which tier, why.
4. **`.env`.** The Engine reads `ELEVENLABS_API_KEY` from the OS root `.env`. The creator pastes the key there themselves; never type it for them.
5. **`.gitignore` at the OS root.** Make sure it ignores `config/instagram/`, `config/gcs/` and video files (`*.mp4`, `*.mov`). The project has its own `.gitignore` for its caches.
6. **If the OS keeps instructions in `AGENTS.md`** (for Codex), the project's `CLAUDE.md` already imports its `AGENTS.md`; nothing to add.

## 3. Check it
```bash
python3 kit.py check --os "/path/to/your/os"
```
Every kit file present, the skills loadable, the router line found.

## 4. Start the setup
Run `/reels-setup` (or say "set up reels"). It walks `projects/reels/setup/01` to `08` with the creator, one step at a time, and can stop and pick up later.
