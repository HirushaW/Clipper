# ClutchClipz comment reply agent

Fetches new comments, triages them, drafts short on-brand replies, and posts them only after you approve.
Everything is logged to `engage_data/log.jsonl`.

```
python -m clipper.engage fetch --posts 100   # first run: pulls the backlog of old posts too
python -m clipper.engage review              # approve / edit / reject drafts one by one
python -m clipper.engage send --dry-run      # then: send (daily caps + random 25-90 s pauses)
python -m clipper.engage run                 # fetch + send whatever you approved (use daily)
```

## Modes
- **Review-first (default).** Nothing is posted until you approve it. `approve --safe` approves all low-risk drafts at once.
- **Auto (opt-in).** Needs `"auto_send": true` in `engage.config.json` and `--auto` on the command. It only auto-approves
  praise and emoji comments. Questions, neutral comments and anything flagged always wait for you.
- **Never replied to, in any mode:** toxic or hostile comments, slurs, spam and links, and sensitive topics
  (copyright or "stolen" claims, self-harm, politics, money, business or collab asks). They are flagged for you.
  Spam/toxic can be hidden on the platform, but only if you set `"hide_flagged": true`.
- Safety: replies are checked (no links, no @mentions, no hashtags, no follow/sub asks, max 150 chars), de-duplicated,
  and capped per platform per day (default 15).

## What each platform allows
| | Read + reply | Like a comment | Hide | How |
|---|---|---|---|---|
| YouTube | yes | **no API** (creator heart is browser only) | hold for review | YouTube Data API v3, OAuth |
| Facebook Page | yes | yes | yes | Meta Graph API, Page token |
| Instagram | yes | **no API** | yes | Meta Graph API, Page token |

No platform exposes "shares" as something to react to. Where there is no API (YouTube hearts, Instagram likes),
use `export` / `import` / `mark-sent` so a browser session on the **gaming Chrome profile only** can do it.
Buffer has no comment API. The vidIQ connector in this workspace is signed in to the AI-shorts channel, so it is not used.

## Your one-time checklist
1. **YouTube:** Google Cloud project (signed in as the ClutchClipz Google account) > enable *YouTube Data API v3* >
   OAuth consent screen > create an OAuth client of type *Desktop app*. Set the app to **In production** (in *Testing*
   the refresh token dies after 7 days). Set `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, then run
   `python -m clipper.engage.auth_youtube` and save `YT_REFRESH_TOKEN`. Default quota (10,000 units/day) covers about
   150 replies a day.
2. **Meta:** link the Instagram account to the ClutchClipz Facebook Page, create a Meta developer app (Business type),
   add yourself as admin. Use Graph API Explorer to get a Page access token with `pages_show_list`,
   `pages_read_engagement`, `pages_read_user_engagement`, `pages_manage_engagement`, `instagram_basic`,
   `instagram_manage_comments`; exchange it for a long-lived Page token. Because you own both accounts, Standard Access
   works and **no app review is needed**. Set `META_PAGE_TOKEN`, `FB_PAGE_ID`, `IG_USER_ID`.
3. Keep tokens in environment variables on the laptop (never in the repo).
4. Optional: `engage.config.json` for caps, LLM drafting (`"llm": "groq"` or `"gemini"` with its API key), and
   `posts_file` mapping post ids to clip titles so replies can mention the clip.
