# Setup 06: Instagram

## 1. The account (everyone)
- A **professional** Instagram account (Creator or Business), **public**.
- **Account Status**: in the app, Settings and activity, Account Status. It should say their content can be recommended to people who don't follow them. If it doesn't, fix that first; nothing else matters until it's clear.
- **Trial reel option**: start a reel in the app and look at the share screen for a Trial reel switch. If it isn't there yet, nothing changes for you: the ramp posts regular reels in the Reels tab only, and switches to trial reels on its own the day Instagram accepts one (`instagram.trials` is `auto`). Instagram doesn't publish who gets the option; guides say it depends on the account and follower count.

Core users stop here.

## 2. The API token (Engine)
The Engine posts through the Instagram API with the creator's own Meta app and token. The creator does these steps in their own browser; you guide. Meta renames buttons often: follow its current "Instagram API with Instagram Login" setup page when the labels differ.
1. At developers.facebook.com, sign in and create an app for managing content on Instagram (a Business type app).
2. In the app, open the Instagram product's **API setup with Instagram login**, add their Instagram account (they log in and allow), and generate an access token. It needs `instagram_business_basic`, `instagram_business_content_publish` and `instagram_business_manage_insights`. Keeping the app in development mode is fine for their own account.
3. Run `python3 tools/ig_connect.py` and have them open http://localhost:3055/. **They** type their username and paste the token. It's saved privately in the OS at `config/instagram/credentials.json`. You never see it.
4. Check: `python3 tools/ig_token_refresh.py --dry-run` (valid, right account) and `python3 tools/reels_publish.py limit` (the posting quota for 24 hours; read it, don't assume it).
The `token` background job renews it every week so it never lapses (Instagram Login tokens last 60 days).

## 3. A public link for each video (Engine)
Instagram downloads each reel from a public link. Default: the creator's own Google Cloud Storage bucket with one-hour signed links. Nothing on the Mac is opened to the internet.
1. In console.cloud.google.com: a project (billing on; the cost is usually pennies), Cloud Storage turned on.
2. A bucket: a region near them, public access prevention on, soft delete off, and a lifecycle rule that deletes objects after 1 day.
3. A service account with **Storage Object Admin on that bucket only**, and a JSON key. They save the key file as `config/gcs/service-account.json` in the OS root themselves.
4. `config.json`: `media_link.gcs_bucket` set to the bucket's name.
5. Check: `.venv/bin/python tools/gcs_link.py check`.

Backups, in `media_link.order`: `daily` (one tunnel kept up all day; opt in with `media_link.daily_enabled` and the `media-link` job, since it serves a local folder to the internet under a random path) and `once` (a one-off tunnel, slow to come online; needs cloudflared).

Done when the token check, the quota read and the link check pass.
