# The ramp: 4, 8, 12, 16, then 20 a day

Every account starts at 4 a day and steps up one block a week. One block is one script read in one spot with 4 hooks, posted 45 minutes to an hour apart.

| Step | A day | Blocks | Filmed the day before |
|---|---|---|---|
| 1 | 4 | 1 | script 1, spot A |
| 2 | 8 | 1, 4 | script 1 in spots A and B |
| 3 | 12 | 1, 3, 4 | adds the experiment script (one spot) |
| 4 | 16 | 1, 2, 3, 4 | adds script 2, spot A |
| 5 | 20 | all 5 | adds script 2, spot B |

Default block times (their time zone): 1 is 6, 7, 8 and 9 AM; 2 is 9:45 to 12:00; 3 is 12:45 to 3:00 PM; 4 is 3:45 to 6:00; 5 is 6:45 to 9:00, every 45 minutes. A script's two spots land 6 to 9 hours apart. All of it lives in `config.json` (`blocks`, `ramp`).

## How a step is decided
- A posting day's step is fixed when its scripts are written, the evening two days before, because filming is the day before. `reels.py new` does it; `python3 tools/ramp.py plan --date D --peek` shows it without fixing.
- A step up needs 7 posting days at the current step, no hold, and a "clear" Account Status answer from the last 3 days (`ramp.ask_status`). No API reads Account Status, so the morning message asks when a step up is due. Their answer: `ramp.py clear` or `ramp.py hold --reason "..."`.
- **Hold**: while Instagram's Account Status shows a restriction, the ramp doesn't step up. A hold also rolls back a step up that was fixed but hasn't posted yet. `ramp.py clear` ends it; the step up comes at the next fixing after the clear.
- Taking days off: list only the days they post in `post_days`, or pause with `ramp.py hold --reason "paused"`. The ramp counts posting days on the calendar, whether or not anything was filmed.
- `ramp.max_step` caps the ramp (useful on Core, where every slot is posted by hand).

## No Trial reel option yet
The same ramp posts regular reels in the Reels tab only (not on the grid). With `instagram.trials` set to `auto`, a trial Instagram refuses is posted as a regular reel at once, `posts/account.json` records it, and the first slot on `instagram.retry_trials_on` days (Monday by default) tries a trial again; once one is accepted, trials stay on. Core users check the share screen for the Trial reel switch each week.

## What the morning message says
- "Ramp: 8 a day today (step 2 of 5, blocks 1, 4)."
- "Next: 12 a day from 2027-01-18 if Account Status is clear."
- "Step up is due: open Instagram, Settings and activity, Account Status, and tell me "clear" or "restricted"."
- "On hold since ... (...): staying at 8 a day until Account Status is clear."
- "Next: 12 a day from ... (already set)."

## Commands
```bash
python3 tools/ramp.py status            # where things stand
python3 tools/ramp.py film --date D     # what to film the day before posting day D
python3 tools/ramp.py clear
python3 tools/ramp.py hold --reason "..."
```
`posts/ramp.json` is theirs: the start, every step, every fixed day, holds and answers.
