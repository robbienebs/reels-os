Reels evening task (reels-os). Runs every evening at the time in notify.evening_at.

Work in projects/reels of this OS. Read projects/reels/AGENTS.md, then rules.md. Then follow projects/reels/workflows/daily.md, the "Evening" section, for tomorrow's filming day:
1. python3 tools/reels.py new --date <tomorrow>
2. Write every script it made, following workflows/scripts.md and workflows/hooks.md (proven re-scripts first; a new topic only from the creator's brain dump).
3. python3 tools/reels.py check until every script passes, then the hook audit by a fresh reviewer (workflows/hook-audit.md). If this run can't start a reviewer, leave the scripts at scripted and say so.
4. Show the creator each script in this chat as plain text, exactly as python3 tools/reels.py show prints it, and ask for their OK. Send one short line with python3 tools/notify.py: tomorrow's scripts are waiting for their read (with 3 to 6 topic ideas if a new script needs a brain dump).
5. On their OK: python3 tools/reels.py approve with their exact words, then render, load it into the teleprompter, then uploaded. A change they ask for goes through check, the audit and their OK again.
Never post anything. Never load a script into the teleprompter before reels.py render writes its teleprompter text. Never type a password, token or key. Ask before any paid call that rules.md doesn't already allow.
