# Winners

## 48 hour winners (every posting day)
- The `winners` job reads each version once it's 48 hours old (`winners.at_age_h`): views, then average watch time, then shares (`winners.rank`).
- When a posting day is fully read, `posts/D/winners.json` names the best version of each script (across both spots) and of the experiment. The next morning message lists them with links.
- They open each winner in the Instagram app and tap **Share to followers**. The API can't do this part. Trials they don't share stay with non-followers.
- Flags in the message: a spot where hook 1 got views but hooks 2 to 4 sat near 0 (Instagram treating them as one video: each needs its own takes), and a day where everything sat at 0 (check Account Status).
- By hand: `python3 tools/reels_winners.py day --date D --read --text`.
- Core: they read each trial's views in the app after 48 hours and tell you; pick the winner the same way and note it.

## What wins (weekly)
`posts/hook-results.jsonl` holds every version's numbers with its hook lever and spot. Each week tell them, in two lines, which levers and which spot won, and update `library/hook-bank.md`.

## Their past winners (Engine)
`library/winners.json` and `library/winners-catalog.md`, kept by `tools/winners.py`:
1. `python3 tools/winners.py scan` (Instagram API reads, weekly): every video post, ranked. A winner is in the top `library.winner_top_pct` percent of their videos by views, at least `library.min_age_days` old.
2. `python3 tools/winners.py sheets`, look at the frame sheets in `.cache/winners/sheets/`, then `python3 tools/winners.py tag KEY --talking-head yes --repost yes --topic ... --angle "..."`.
3. `python3 tools/winners.py transcribe` for new talking heads (ElevenLabs; ask first unless `rules.md` says otherwise).
4. `python3 tools/winners.py catalog`.
A proven topic can be re-scripted 14 days after it was last used and is due by 21 (`library.rescript_days`). A talking-head original can be reposted 60 days after it last went up (`repost.every_days`). TikTok numbers: export their posts list and merge with `winners.py tiktok FILE`.
