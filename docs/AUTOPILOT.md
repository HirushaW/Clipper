# ClutchClipz cloud autopilot (no laptop)

GitHub Actions runs everything on a schedule. Your laptop only has to make clips with Clipper, and even that can be done in Colab.

| Workflow | When (Asia/Colombo) | What it does |
|---|---|---|
| `autopilot-post` | 07:30, 12:30, 20:30 | Finds the oldest unposted clip in your Drive clips folder, runs the copyright guard, writes title/description/hashtags, posts it to YouTube Shorts, Facebook Reels and Instagram Reels. A platform that fails is retried on the next slot (3 tries), then you get an email. |
| `autopilot-engage` | every 4 hours | Reads new comments, replies to safe praise/emoji ones (auto mode), never replies to toxic/sensitive/spam. |
| `autopilot-report` | 22:00 | Views and likes per clip, flags videos that are not public or missing, saves `reports/latest.md` on the `autopilot-state` branch. |
| `autopilot-check` | by hand | Tests every secret. Posts nothing. |

State (what was posted where) lives in `ledger.json` on the `autopilot-state` branch. Failures open a GitHub issue, which emails you.
The queue also alerts you when fewer than 4 clips are waiting.

**Copyright guard.** Clips mentioning `ishowspeed` (edit `blocklist` in `autopilot.config.json`) are parked, never posted. For
stricter safety put the sources you have permission for in `allowlist`; then nothing else is posted.

## One-time steps (about 30 minutes, only you can do these)
1. **Repo secrets** (Settings > Secrets and variables > Actions): `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN`,
   `DRIVE_FOLDER_ID`, `META_PAGE_TOKEN`, `FB_PAGE_ID`, `IG_USER_ID`. Optional: `GROQ_API_KEY` or `GEMINI_API_KEY`.
2. **Google** (signed in as the ClutchClipz Google account): Cloud project, enable *YouTube Data API v3* and *Google Drive API*,
   OAuth consent screen, publish it **In production** (otherwise the token dies every 7 days), create a *Desktop app* client.
   Run `YT_CLIENT_ID=... YT_CLIENT_SECRET=... python -m clipper.engage.auth_youtube` once and store the printed token.
   Google shows "unverified app": click Advanced > Continue (it is your own app).
3. **Drive folder id:** open the Clipper folder in Drive; the id is the last part of the URL.
4. **Meta:** as in `docs/ENGAGE.md` step 2, plus the permissions `pages_manage_posts`, `publish_video`,
   `instagram_content_publish`. Own accounts only, so no app review.
5. **YouTube audit (important):** videos uploaded through the API by an unaudited project are forced to **private**. Submit the
   [YouTube API Services audit form](https://support.google.com/youtube/contact/yt_api_form) (free, usually days to weeks).
   Until it passes, YouTube uploads stay private (the daily report flags them); Facebook and Instagram are not affected.
6. Run **Actions > Autopilot - test the setup**, then **Autopilot - post next clip** with *dry run* ticked.

## Notes
- Scheduled workflows run only from the default branch, so merge this PR into it.
- Clip creation from YouTube links still needs a place that is allowed to download (laptop or Colab); YouTube blocks datacenter IPs.
  Anything Clipper saves to the Drive folder is picked up automatically.
- Meta access tokens: use the long-lived Page token (does not expire while the app stays active).
