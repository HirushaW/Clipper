# Clipper: the final plan

**Status:** plan only. Nothing is built or deleted until Hirusha approves. Written 11 Dec 2026. Every limit and version below was checked online that day (sources at the end).

**In one sentence:** you open your Clipper website on any phone or computer, paste any YouTube link, press **Make clips**, and your laptop finds the best moments, cuts them into vertical clips with captions, and saves them to a Clipper folder in your **Google Drive**, where the website shows them for you to keep or skip.

---

## 1. Three things to confirm

1. **"doogle docs" means Google Drive.** Clips are video files, and Google Docs can't hold videos, so the plan saves them to **Google Drive** (`My Drive/Clipper/<date> <video title>/`). If you really meant a Google Doc, say so: the website could also write a Google Doc with the list of clips and their Drive links.
2. **Your laptop does the heavy work, and the website is the remote control.** Free websites (Vercel) and Colab can't download and cut YouTube videos reliably (section 3 explains why). So the laptop has to be switched on with the small Clipper worker running. If it's off, jobs wait in the queue and start when it comes back.
3. **Links you don't own.** It technically works on any public video. YouTube's Terms say you may only download a video with permission from YouTube or the person who owns it, and posting other people's clips can get copyright strikes. So the **"I own this or have permission"** tick box stays on the New clips screen. The plan also keeps downloads small: it finds moments **without** downloading the video, then downloads only the few minutes it cuts.

---

## 2. Why the last test only found captions, and what will work

The Clipper Online test used another person's music video. The tool could only use captions because:

- **Your own retention graph** (YouTube Analytics) only works for videos on **your** channel, and your channel has 0 videos.
- **Live chat** doesn't exist on a music video (it only exists on streams and premieres).
- **The public "most replayed" graph** was read through yt-dlp **from Colab**, and YouTube often blocks Google's cloud computers with "Sign in to confirm you're not a bot". On your home internet it is blocked much less.

What each signal can do on a **public video you don't own**:

| Signal | Works on others' public videos? | How we get it | Needs the video file? |
|---|---|---|---|
| Public "most replayed" graph (heatmap, 100 points) | ✅ Yes, if the video has enough views (small videos don't show it) | yt-dlp, on your laptop | No |
| Live chat replay (streams and premieres) | ✅ Yes, if the stream had chat and the replay is on | yt-dlp, on your laptop | No |
| Auto captions with timestamps | ✅ Yes, for most spoken videos | yt-dlp, on your laptop | No |
| Chapters and the video description | ✅ Yes, if the creator added them | yt-dlp | No |
| Loudness, laughter, shouting, music drops | ✅ Yes, for every video | download the **audio only** (about 30-60 MB for a 3-hour stream) | Audio only |
| Speech-to-text when there are no captions | ✅ Yes | faster-whisper on the audio, only around the best spots | Audio only |
| Retention graph and live viewers (YouTube Analytics) | ❌ No: only your own channel's videos | official API, after you sign in | No |
| Official captions download (Data API) | ❌ No: only your own videos | official API | No |
| `!clip` typed in chat | ✅ If people typed it | from the chat replay | No |

**So "fully working" means:** on any public link, Clipper uses heatmap + chat + captions + audio, and on your own videos it also adds your retention graph. A music video with no chat and few views will still get clips from audio energy, the heatmap (if shown) and lyrics captions, but music videos are the weakest case. Streams with chat are the best case.

**What still can't be promised:** YouTube changes things often. yt-dlp updates fix it usually within days, so the worker updates yt-dlp by itself once a day. If YouTube blocks a link anyway, the job says so in plain words and offers "Try again later" or "Upload the video file instead".

---

## 3. The big picture

```
 Phone / tablet / any browser
            │  sign in, paste link, review clips
            ▼
 ┌──────────────────────────────┐
 │ Clipper website (static)     │  Vercel Hobby, free, <name>.vercel.app
 │ React + Vite + Tailwind      │  no server code
 └──────────────┬───────────────┘
                │ supabase-js (login, database, live updates)
                ▼
 ┌──────────────────────────────┐
 │ Supabase Free                │  queue of jobs, clip list, laptop status
 │ Postgres + Auth + Realtime   │  (no video ever stored here)
 └──────────────┬───────────────┘
                │ the laptop calls out; no ports opened at home
                ▼
 ┌──────────────────────────────┐
 │ Clipper worker on your laptop│  Python, starts with Windows
 │ 1 find moments (text + audio)│  yt-dlp, faster-whisper, ffmpeg
 │ 2 download only clip parts   │
 │ 3 cut 9:16 + captions        │
 │ 4 upload to Google Drive     │──────►  My Drive/Clipper/…
 └──────────────────────────────┘
```

**Why not run it all online for free?**
- **Vercel:** functions stop after 5 minutes on the free plan, have only 4 hours of CPU a month, and run on cloud IPs that YouTube blocks. Fine for a website, not for cutting video.
- **Colab:** the free tier forbids using it "primarily via a web UI" and forbids "distributed computing workers", so a website can't drive it. YouTube also blocks Colab's IPs often (that's what broke your test).
- **Your laptop:** free, home internet (blocked least), and it already runs Clipper v1.0.

Key choices carried over from the old web plan (still correct): pull not push (the laptop asks for work), the database holds all state, leases so a job is never lost if the laptop sleeps, and a static website.

Changes from the old web plan:
- **No preview videos in Supabase Storage.** The website plays clips straight from Google Drive. That removes the 1 GB storage and 5 GB egress worries.
- **Drive API first** (with real "Open in Drive" links), Drive-for-desktop sync folder as the backup.
- **Smaller:** one engine for every link, one worker, five screens. Multi-computer support stays possible but isn't the focus.
- **Laptop checks for jobs through Realtime, with a 30-second backup poll** (the old "every few seconds" would waste free egress).

---

## 4. The engine: how Clipper finds and cuts moments

One Python package, `clipper`, made by merging Clipper v1.0 (PR 1) and Clipper Online (PR 3).

**Step 1: probe, no video download (about 10-30 s).** yt-dlp reads the title, length, chapters, heatmap, chat replay and auto captions. If the video is on your connected channel, the official APIs add retention and live viewers.

**Step 2: audio pass (optional, on by default).** Download the audio only (lowest quality, a few tens of MB). Measure loudness every second and find sudden loud bursts, laughter-like sounds and silences (for clean cut points). If there are no captions, run faster-whisper (`small`, int8, CPU) only on the top 15 candidate windows.

**Step 3: score.** The scoring from Clipper Online, unchanged in idea: each signal becomes a 0-1 value per second compared with its own normal level nearby, then a weighted sum. Defaults: chat 0.35, heatmap or retention 0.25, audio 0.2, captions 0.15, live viewers 0.05, `!clip` +0.5 bonus. Missing signals are left out and the rest re-weighted, so a music video with only heatmap + audio + lyrics still ranks fairly.

**Step 4: pick windows.** Best 20-60 s windows (you choose the range), at least 2 minutes apart, peak about 60 % in, start and end snapped to sentence ends or silences.

**Step 5: optional AI titles.** Send only the text (captions + a chat sample) of the top windows to a free AI (Groq or Gemini, your own free key) to re-rank and write a title and hook. One request per video. Off by default; the heuristic title works without it.

**Step 6: download only the chosen parts.** `yt-dlp --download-sections "*1:23:40-1:24:30"` for each clip, with a few seconds of padding, at up to 1080p. A 10-clip job downloads about 10 minutes of video instead of a 3-hour stream.

**Step 7: render.** ffmpeg (from v1.0): 9:16 layout (default: the whole video in the middle with a blurred background, the streamer camera on top or the title if there is no camera, captions below; or fill, follow face, blurred sides), burned-in captions (word timing from captions or Whisper), optional webcam stack for gaming streams. Also keeps 16:9 if you choose.

**Step 8: save.** Upload each clip, its `.srt` and a `clips.json` summary to `My Drive/Clipper/<YYYY-MM-DD> <title>/`. Delete the local copies afterwards (saves laptop space).

**Your own file:** the website also has "Video on my laptop": pick a file from the laptop's `Clipper/inbox` folder. That's the zero-risk way for videos you have permission for.

**Clipper Online in Colab:** kept as one notebook, `Clipper_Online_Colab.ipynb`, for finding moments on **your own** channel's videos when the laptop is off (official APIs only, no cutting). It's a bonus, not the main path.

---

## 5. Google Drive connection

**Main way: Drive API with the smallest permission (`drive.file`).**
- `drive.file` lets Clipper see **only the files Clipper itself made**, nothing else in your Drive. Google lists it as **non-sensitive**, so it needs no security review.
- Setup: a new, separate Google Cloud project "Clipper Drive" with only this scope (your current "Clipper Online" project has YouTube scopes, which are "sensitive" and would block publishing).
- **The 7-day catch:** while a Google app is in "Testing" mode, its sign-in expires every 7 days. To avoid it we press **Publish app**, which needs a real homepage, privacy page and terms page: the Clipper website will have `/privacy` and `/terms` pages for exactly this.
- **Honest risk:** some people report the Publish button staying disabled even with everything filled in (Google community posts from Nov 2026). If that happens to you, Clipper still works: the website shows "Reconnect Drive" once a week (one click on the laptop), or you switch to the backup way.

**Backup way: Google Drive for desktop (sync folder).** Free app for Windows. The worker writes clips into `G:\My Drive\Clipper\…` and Drive uploads them. No Google Cloud setup, never expires. Downside: the website can't show "Open in Drive" links per clip (it shows the folder name).

**Space:** your free Drive has 15 GB shared with Gmail and Photos. A 45 s 1080p clip is about 15-30 MB, so roughly 500 clips. "Skip" on the website moves a clip to Drive's bin (auto-deleted after 30 days), so rejected clips don't eat space.

---

## 6. Website: tech and free limits

| Part | Choice (version checked 11 Dec 2026) |
|---|---|
| Framework | React 19.3.1 + Vite 8.4.2, TypeScript, React Router 8.5.4 |
| Styling | Tailwind CSS 4.3.5 with our own design tokens |
| Data | @supabase/supabase-js 2.120.0, TanStack Query 5.108.7 |
| Icons | lucide-react 1.90.0 |
| Hosting | Vercel Hobby (free) |
| Worker | Python 3.11-3.13, yt-dlp 2026.12.6 + yt-dlp-ejs 0.9.0 + Deno 2.3+, bgutil-ytdlp-pot-provider 2.0.2 (optional), faster-whisper 1.2.1, supabase 2.34.1, google-api-python-client 2.204.1, google-auth-oauthlib 1.5.0, psutil 7.2.2 |

| Free service | Limit (verified) | Our use |
|---|---|---|
| Vercel Hobby | 100 GB transfer, 1M requests, 100 deploys a day, functions max 300 s, personal non-commercial use | A small static site: far below. Personal tool fits the rules. |
| Supabase Free | 500 MB database, 5 GB egress, 2M Realtime messages and 200 connections a month, 2 projects, **pauses after 1 week without activity** | Text rows only. The worker's check-ins keep it awake while the laptop is on; if it pauses, one click "Restore" (data kept). |
| Google Drive | 15 GB free | Clips only; skipped clips go to the bin. |
| YouTube Data API | 10,000 units a day | Only for your own channel features. |
| Groq / Gemini (optional titles) | Free with limits, can change; Gemini free: 18+, prompts may be read by reviewers | 1 request per video. |

Cost: **0**. No credit card anywhere. Domain: the free `clipper-hirusha.vercel.app` style address (name chosen at deploy).

---

## 7. UI/UX design

**Who and what for:** one creator, often on a phone, who wants to paste a link, walk away, and later keep the good clips. The design's main job: make "what is happening and what do I do next" obvious at a glance.

**Personality:** an editor's cutting desk, not a generic dashboard. Calm, clear, plain words ("Make clips", "Keep", "Skip", "Your laptop is on").

**The one memorable element: the Moment Map.** Every video gets a long horizontal strip that shows the whole video's timeline with its signals drawn on it as thin layered lines (chat in amber, most-replayed in sky blue, voice/audio in violet). The chosen clips sit on it as rose-red brackets you can tap. It explains *why* each clip was picked in one look, and nothing else in the product looks like it. Everything around it stays quiet.

**Design tokens**

| Token | Value | Use |
|---|---|---|
| Slate (page) | `#1A1F2E` | dark-blue background, not black |
| Panel | `#242A3B` | raised areas |
| Line | `#353D52` | borders, dividers |
| Paper (text) | `#EDEFF6` main, `#A3ABC2` secondary | text, contrast ≥ 4.5:1 |
| Cut red | `#FF5A6E` | main buttons, clip brackets, "Make clips" |
| Chat amber | `#FFB547` | chat signal |
| Replay sky | `#6EC1FF` | most-replayed / retention |
| Voice violet | `#B98CFF` | audio and captions |
| Done green | `#4FD18B` | finished, laptop online |
| Light theme | page `#F5F6FA`, panel `#FFFFFF`, text `#1A1F2E` | toggle in Settings |

- **Type:** *Bricolage Grotesque* (headings, characterful but readable) + *Atkinson Hyperlegible* (body and timecodes with tabular numbers; designed for easy reading on small screens). Both free (Google Fonts, self-hosted). Scale 14 / 16 / 20 / 28 / 40 px. Sentence case everywhere, no all-caps labels.
- **Shape:** buttons 12 px radius, panels 16 px, the Moment Map square-ended (it's a timeline, not a card).
- **Motion:** one moment only: when a job finishes, the clip brackets drop onto the Moment Map. Everything else is instant; "reduce motion" turns that off too.
- **Touch:** targets ≥ 44 px, bottom tab bar on phones, swipe left/right to skip/keep.
- **Accessibility:** keyboard reachable, visible focus ring, labels on icons, signals also told apart by line style (solid, dashed, dotted), not only colour.

**Screens**

1. **Sign in.** Email magic link. Only your email can sign in (sign-ups off).
2. **Home.** A big link box at the top ("Paste a YouTube link"), the laptop status line ("Your laptop is on · idle" / "off since 9:40 pm: jobs will wait"), then running jobs with progress and ETA, then recent videos.
   ```
   ┌──────────────────────────────────────────┐
   │ Clipper                       ● Laptop on │
   │ ┌──────────────────────────────────────┐ │
   │ │ Paste a YouTube link            [→]  │ │
   │ └──────────────────────────────────────┘ │
   │ Working now                              │
   │ ▸ Stream #12   Finding moments  48%  6 m │
   │ Ready to review                          │
   │ ▸ Podcast ep 4     8 clips   [Review]    │
   └──────────────────────────────────────────┘
   ```
3. **New clips** (opens after pasting). Thumbnail and title, then: number of clips (slider, default 8), length (20-60 s), shape (9:16 / 1:1 / 16:9 picture tiles), captions on/off with a live mini preview, crop (center / follow face / fit), AI titles (off / Groq / Gemini), the permission tick box, an estimate ("about 12 minutes on your laptop"), and one big **Make clips** button. Everything has a working default, so pasting and pressing is enough.
4. **Video page.** The Moment Map across the top, the stage list (Reading the video → Finding moments → Cutting → Saving to Drive) with a progress bar, then the clips grid. Errors explain the fix ("YouTube asked this laptop to prove it isn't a bot. Try again in an hour, or put the video file in Clipper/inbox").
   ```
   Moment Map
   0:00 ───╱╲───────[▌▌]──╱╲╱╲──────[▌▌]────── 3:12:40
        chat ▁▁▃▁▁▁▁▇▅▁▁▁▂▃▅▇▃▁▁▁▁▁▂▆▇▂▁▁
      replay ▂▂▂▃▃▄▆▇▆▃▂▂▃▄▅▆▄▃▂▂▃▄▆▇▅▃▂
       voice ▃▂▄▃▂▃▅▇▆▃▂▃▄▃▅▆▅▃▃▂▃▄▅▇▆▃▃
   ```
5. **Review** (the phone screen you'll use most). One clip at a time, playing from Drive; title (tap to edit, copy); reason chips ("chat burst", "most replayed", "loud moment"); **Skip** and **Keep**; nudge start/end ±2 s (the laptop re-cuts that clip). At the end: "6 kept · Open folder in Drive".
6. **Laptop and settings.** Laptop status (CPU, RAM, disk free, yt-dlp version, last seen), Drive status ("Connected · Reconnect" or "Sync folder"), YouTube channel (optional), default clip settings, theme, privacy and terms pages.

Desktop layout: left sidebar (Home, Videos, Review, Laptop, Settings) + content. Phone: bottom tab bar with the same items.

---

## 8. Security and privacy

- Only your email can sign in; every table has a "owner only" database rule (Row Level Security).
- The website holds only Supabase's public key (safe by design). The secret service key is never in the website or on the laptop.
- The laptop gets its own device token from a 6-character pairing code shown on the website; the database stores only a hash of it, and "Remove laptop" revokes it.
- Google sign-ins (Drive, optional YouTube) are stored only on the laptop, in `%USERPROFILE%\.clipper\` and never sent to the website or database.
- Nothing is posted anywhere automatically. Clipper never uploads to YouTube.

---

## 9. The final repo (`HirushaW/Clipper`, branch `main`)

```
Clipper/
├─ README.md              what it is, 10-minute setup, troubleshooting
├─ docs/PLAN.md           this plan
├─ docs/SETUP.md          step-by-step accounts + laptop install, with screenshots
├─ clipper/               Python engine (v1.0 + Online merged)
│  ├─ probe.py  audio.py  signals.py  scoring.py  transcribe.py
│  ├─ cut.py  render.py  captions.py  layout.py  llm.py
│  ├─ youtube_api.py      own-channel retention/captions (optional)
│  ├─ drive.py            Drive API upload + sync-folder mode
│  ├─ pipeline.py  cli.py
├─ worker/                queue client, status reporting, auto-update, pairing
├─ web/                   React website (Vercel deploys this folder)
├─ supabase/              database tables, rules and functions (one SQL file + tests)
├─ notebooks/Clipper_Online_Colab.ipynb
├─ Start Clipper.bat      one-click: install/update and start the worker on Windows
├─ tests/                 engine, worker and SQL tests
└─ pyproject.toml  LICENSE  .gitignore
```

---

## 10. What to delete, and why

Nothing here is deleted until you approve and the final PR is merged. Git history keeps the old code, so anything can be brought back.

**GitHub pull requests and branches**

| Item | Action | Why |
|---|---|---|
| PR 1 + branch `claude/project-thread-2mmz5g` (Clipper v1.0) | close, delete branch | Its code moves into the final PR (engine and tests reused). |
| PR 2 + branch `claude/project-thread-pwa38e` (old web plan, docs only) | close, delete branch | Replaced by this plan. |
| PR 3 + branch `claude/project-thread-2hqp6e` (Clipper Online) | close, delete branch | Its code moves into the final engine and notebook. |
| `main` | keep | Becomes the final version. |
| New branch `claude/project-thread-phbnc5` | delete after merge | Only carries the final PR. |

**Files left out of the final repo**

| File | Why |
|---|---|
| `app.py` and `clipper/webui.py` (Gradio page) | Replaced by the website. Gradio is also a large install (hundreds of MB) you no longer need. |
| `notebooks/Clipper_Colab.ipynb` (v1.0 Colab) | It launches a Gradio web page, which Colab's free tier forbids, and downloads whole videos from Colab, which YouTube blocks. |
| `CLIPPER_BUILD_SPEC.md` | Old v1.0 spec; replaced by `docs/PLAN.md` + `docs/SETUP.md`. |
| `online/` as a separate package (+ its `README.md`, `SETUP.md`) | Merged into `clipper/`; one package, one setup guide. |
| `gradio` in `requirements.txt` | Not used any more. |

**Project files (this Claude project's shared folder)**

| File | Why |
|---|---|
| `clipper/Clipper.zip`, `clipper/Clipper_Colab.ipynb` | Old v1.0 copies; the repo is the source now. |
| `clipper/online/Clipper_Online.zip`, `Clipper_Online_Colab.ipynb`, `README.md`, `SETUP.md` | Old Online copies; replaced by the repo. |
| `clipper/CLIPPER_BUILD_SPEC.md`, `clipper/CLIPPER_WEB_PLAN.md` | Superseded by this plan. |
| keep `clipper/verify/CLIPPER_IDEAS_CHECK.md` and this plan | They're the evidence and the current plan. |

**Your laptop, Google Drive and Google Cloud (this is where real space is)** — these files are tiny in the repo (under 1 MB in total), so the real savings are here. I'll list what I find and ask before removing anything:

| Where | What | Why |
|---|---|---|
| Laptop `Downloads` | old Clipper zips and unzipped copies, old Clipper work folders and downloaded videos | Replaced by the new install; videos can be GBs. **Keep** `client_secret…json`. |
| Google Drive | "Copy of Clipper_Online_Colab.ipynb", `ClipperOnline/results` from the test | Test leftovers; the new notebook replaces it. |
| Google Cloud | unused projects `clipper-online` and `innate-legacy-517413-r8` | Empty extras made during setup. "Shut down" (Google keeps them 30 days in case). Keep "Clipper Online" (`clipper-online-517416`). |

---

## 11. Build order, with a test at every step

| Phase | What gets built | Test before moving on |
|---|---|---|
| 0. Real-world check (15 min) | On your laptop (I run it remotely, you just approve): yt-dlp reads heatmap, chat, captions and downloads one 60 s section of a public stream and of your test link | Confirms the parts no one can check from outside YouTube. If something fails, the plan is adjusted before coding. |
| 1. Engine | Merge v1.0 + Online, add probe, audio pass, section download, Drive upload; one command: `clipper make <link>` | Unit tests (all old tests kept passing), then a real run on your laptop that lands clips in Drive. |
| 2. Database + worker | Supabase tables and rules, pairing, job queue with leases, progress, auto-start with Windows, daily yt-dlp update | SQL tests (owner-only access, a device can only touch its own jobs), worker tests with a fake queue, then a real job from the Supabase dashboard. |
| 3. Website | The 6 screens, Moment Map, review, `/privacy` and `/terms` | Builds cleanly, phone and desktop screenshots checked, accessibility check (contrast, keyboard). |
| 4. Go live | Deploy to Vercel, connect Supabase, publish the Google Drive app, pair your laptop | You paste a link on your **phone** and get clips in Drive. |
| 5. Clean up | Close/delete old PRs and branches and files from section 10, update memory | Repo `main` = only the final version. |

One PR for phases 1-3 (opened as a draft as soon as phase 1 works, updated as it grows).

**What you'll need to do (about 20 minutes, once):**
1. Sign up free for **Supabase** and **Vercel** with your GitHub account (no card). I can drive this in the built-in browser; you only approve sign-ins.
2. Approve the Google sign-in for Drive on the laptop.
3. Double-click `Start Clipper.bat` once, type the pairing code from the website.

---

## 12. Risks and what we do about them

| Risk | What we do |
|---|---|
| YouTube blocks yt-dlp or changes something | Laptop (home IP) not cloud; auto-update yt-dlp daily; optional PO-token plugin; clear error with "try later" or "use a file". Never use your main Google account's cookies. |
| Google "Publish app" stays disabled | Weekly one-click Reconnect, or the Drive for desktop sync folder. |
| Supabase pauses after a week with the laptop off | One click "Restore" in Supabase; data is kept. The website shows a clear message. |
| Laptop is slow (Intel, no NVIDIA GPU) | Whisper only on candidate windows and only when captions are missing; only clip sections are downloaded; one job at a time. Estimate shown before starting. |
| Free AI limits shrink | AI titles are optional; Clipper works fully without them. |
| Copyright on others' videos | Permission tick box; nothing posted automatically; personal use. |
| Drive fills up | Skip = bin; settings show space used by Clipper. |

---

## 13. Sources (checked 11 Dec 2026)

- Vercel Hobby limits: https://vercel.com/docs/plans/hobby
- Supabase Free limits: https://supabase.com/pricing
- Colab free-tier rules: https://research.google.com/colaboratory/faq.html
- Drive scopes (drive.file non-sensitive): https://developers.google.com/workspace/drive/api/guides/api-specific-auth
- Google OAuth Testing 7-day expiry: https://developers.google.com/identity/protocols/oauth2/production-readiness/overview
- "Publish app disabled" reports for drive.file apps: https://discuss.google.dev/t/oauth-drive-file-publish-app-disabled-despite-saved-required-branding-fields/414446
- yt-dlp (heatmap, live_chat replay, `--download-sections`, Deno 2.3+): https://github.com/yt-dlp/yt-dlp and https://pypi.org/project/yt-dlp/ (2026.12.6)
- PO token guide: https://github.com/yt-dlp/yt-dlp/wiki/PO-Token-Guide
- YouTube Terms (downloads need permission): https://www.youtube.com/terms
- Earlier fact check: `clipper/verify/CLIPPER_IDEAS_CHECK.md`
