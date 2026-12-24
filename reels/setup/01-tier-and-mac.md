# Setup 01: tier and Mac

Goal: pick Core or Engine, and if Engine, get this Mac ready.

## 1. Pick the tier
Ask the creator:
- **Core**: you write their scripts, plan their filming and the ramp, and pick winners. They edit in their own app and post by hand from the Instagram or Edits app with Trial reel on. Nothing to install.
- **Engine**: everything in Core, plus clips cut, the look burned in and reels posted at their times on their own. Needs a Mac that stays on during posting hours.

Write `"tier": "core"` or `"engine"` in `config.json`, and their time zone in `"timezone"` (an IANA name like `America/Chicago`). Core users go straight to setup 02.

## 2. Check the Mac (Engine)
```bash
python3 tools/doctor.py --offline
```
Fix every FAIL in this order. Things only the creator can do, you explain and wait for:
- **Homebrew**: if `brew` is missing, they install it from brew.sh (it asks for their Mac password).
- **ffmpeg**: `brew install ffmpeg` (it must have captions and HDR support; doctor checks both). Optional backup link tool: `brew install cloudflared`.
- **Python packages**: `python3 tools/doctor.py venv` (Pillow, google-auth, requests, in the project's own `.venv`).
- **Time zone**: the posting slots run on the Mac's clock. In System Settings, General, Date & Time, turn off automatic time zone and set the same zone as `config.json`.
- **Awake**: posting runs from about 5:45 AM to 9:15 PM. Keep the Mac plugged in and set it not to sleep (System Settings, Battery or Energy). A laptop with the lid closed misses slots.
- **Folder**: if the OS folder is inside Documents, Desktop or iCloud Drive, macOS may block background jobs there. Run `python3 tools/doctor.py probe`; if it fails, move the OS folder (for example to your home folder) before going on.

## 3. Keys
The Engine transcribes clips with ElevenLabs (a few cents a clip). The creator makes a key at elevenlabs.io and pastes it into the OS root `.env` as `ELEVENLABS_API_KEY=...` themselves. Ask whether every clip can be transcribed without asking each time; write their answer in `rules.md`.

Done when doctor shows no FAIL for the Mac, ffmpeg, Python and fonts.
