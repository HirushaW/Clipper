# Clipper Control: Website + Device Workers Plan

**What this file is:** a complete, self-contained plan for *Clipper Control*, an online dashboard that runs the existing Clipper v1.0 tool on your own computers. You can give this file, together with `CLIPPER_BUILD_SPEC.md`, to any Claude account (or developer) and say: *"Build Clipper Control exactly as planned here, phase by phase. Run each phase's tests before moving on."*

**Status:** plan only, nothing built yet. **Version:** 0.1 (5 December 2026). Versions and free-tier limits below were checked online on that date (section Q).

---

## Table of contents

- A. Goal, rules and what is in or out
- B. Permission and compliance (keep this)
- C. The big picture (architecture)
- D. Tech choices and free tiers
- E. Data model (database tables)
- F. How jobs flow: queue, scheduling, failover
- G. The worker (Python app on each computer)
- H. Live device panel and ETA
- I. Clip storage: Google Drive + review previews
- J. GUI design: our own look
- K. Screens, one by one (with wireframes)
- L. Security and privacy
- M. Phased roadmap with tests
- N. Setup steps (accounts, keys, installs)
- O. Risks and how we handle them
- P. Prompt to hand to another Claude account
- Q. References and verified versions

---

## A. Goal, rules and what is in or out

**Goal.** From any browser (laptop, phone, tablet), open one private website, paste a YouTube link (or pick a video already on one of your computers), choose settings, and press **Make clips**. One of your own computers picks up the job, runs Clipper locally, and saves the finished clips to your Google Drive. The website shows every computer's live load, each project's progress and ETA, and a review screen where you approve or reject clips.

**Rules.**

1. **Zero cost.** Only free tiers and open-source code. No credit card anywhere.
2. **Heavy work runs only on your own computers.** The website and database never download or process video. That keeps the free tiers safe and keeps YouTube downloads on home internet (residential IPs), which YouTube blocks far less than cloud servers.
3. **Phones and tablets only control.** They never run jobs.
4. **Private.** Only you can log in. Personal and experimental use. No client accounts.
5. **Build small.** Test the current Clipper v1.0 first, then the website with one worker, then add features one phase at a time.
6. **Keep Clipper v1.0 working on its own.** The worker *calls* the existing `clipper` package; the Gradio app, CLI and Colab notebook keep working without the website.

**In scope:** dashboard, login, projects with full controls, queue, several projects at once, several devices, live device panel, ETA, job failover, Google Drive output, clip review with preview, later learning from clip performance.

**Out of scope for now:** client accounts or billing, auto-posting to YouTube/TikTok, running jobs in the cloud, mobile apps (the website works on phones instead).

---

## B. Permission and compliance (keep this)

- The **New project** screen has a required checkbox, exactly as in v1.0: *"I own this content or have the creator's permission to clip it."* The **Make clips** button stays disabled until it is ticked. The database stores `permission_confirmed = true` and the time for each project.
- YouTube's Terms of Service allow downloads only where YouTube offers a download feature or the rights holder gives permission. Clip your own streams, or streams of creators who said yes in writing (a DM or email is enough).
- You post clips to **your own YouTube channel**. Only post clips of other people's content if that creator explicitly allows it.
- Music must be royalty-free or licensed by you (YouTube Audio Library, Pixabay Music).
- Free LLM tiers (Gemini especially) may use your inputs to improve their products. Don't send private transcripts there; use Ollama (offline) when in doubt.
- The website footer links to a short **Privacy** page and **Terms** page (also needed for Google's OAuth "publish app" step, section I).

---

## C. The big picture (architecture)

```
  Phone / tablet / laptop browser
            │  (login, create projects, review clips)
            ▼
  ┌──────────────────────────────┐
  │  Dashboard website (static)  │  Vercel Hobby (free)
  │  React + Vite + Tailwind     │  no server code; talks straight to Supabase
  └──────────────┬───────────────┘
                 │ HTTPS (supabase-js, Row Level Security)
                 ▼
  ┌──────────────────────────────┐
  │  Supabase (free)             │
  │  • Postgres: projects, jobs, │
  │    devices, clips, presets   │
  │  • Auth: only your email     │
  │  • Realtime: live updates    │
  │  • Storage: small previews   │
  └──────────────┬───────────────┘
                 │ HTTPS (outbound only, no ports opened at home)
     ┌───────────┼─────────────────────┐
     ▼           ▼                     ▼
  Worker on    Worker on            Worker on
  Windows PC   MacBook              Linux box
  (Python)     (Python)             (Python)
     │  runs Clipper v1.0 locally: yt-dlp, faster-whisper, ffmpeg
     ▼
  Google Drive (your 15 GB free): Clipper/<project>/clip_01.mp4 …
```

**Key design ideas**

- **Pull, not push.** Workers ask the database "is there a job for me?" every few seconds. No router port-forwarding, no public IP, works behind any home Wi-Fi or mobile hotspot.
- **The database is the only brain.** All state lives in Postgres. If the website or a worker restarts, nothing is lost.
- **Leases for failover.** A job taken by a device belongs to it only while the device keeps renewing a 90-second lease. If the device drops (sleep, power cut, Wi-Fi loss), the lease runs out and another device takes the job.
- **Static website.** No backend server to host. Database rules (Row Level Security and a few SQL functions) do all checks. This keeps Vercel usage near zero and lets you move to Cloudflare Pages or Netlify in 5 minutes if needed.

---

## D. Tech choices and free tiers

| Part | Choice | Version (checked 2026-12-05) | Why |
|---|---|---|---|
| Website framework | React + Vite (TypeScript), React Router | react 19.3.1, vite 8.4.1, react-router 8.5.3 | Static site, simple, fast, host-agnostic |
| Styling | Tailwind CSS | 4.3.5 | Fast to build our own design system |
| Data fetching | supabase-js + TanStack Query | @supabase/supabase-js 2.120.0, @tanstack/react-query 5.108.5 | Login, database, realtime, storage in one client |
| Icons / charts | lucide-react, Recharts | 1.88.0, 3.11.3 | Free, MIT, small |
| Hosting | Vercel Hobby | free | Git push → deploy. (Fallback: Cloudflare Pages / Netlify free) |
| Database, login, realtime, file previews | Supabase Free | free | Postgres + Auth + Realtime + Storage in one free project |
| Worker | Python 3.10–3.13 | supabase (py) 2.34.1, psutil 7.2.2, nvidia-ml-py 13.615.71 | Same language as Clipper v1.0 |
| Drive upload (option 2) | google-api-python-client + google-auth-oauthlib | 2.203.0, 1.5.0 | Official Google client |
| Clipping engine | Clipper v1.0 (`clipper.pipeline.run_pipeline`) | in repo | Already has a `progress(fraction, message)` callback |

**Free-tier limits that matter (verified 5 Dec 2026)**

| Service | Limit | What it means for us |
|---|---|---|
| Supabase Free | 500 MB database per project | Plenty for text rows. Trim old logs (section E). |
| | 1 GB file storage | Only small review previews go here, auto-deleted (section I). |
| | 5 GB egress (+5 GB cached) per month | Watching previews uses this. ~3 MB per preview ≈ 1,500 views/month. |
| | Realtime: 200 concurrent connections, 2 million messages/month | Throttle progress writes (section H). |
| | 2 active free projects; **paused after 1 week of inactivity** | Workers poll constantly, so the project stays active while any PC is on. If it pauses, press "Restore" in the Supabase dashboard. |
| Vercel Hobby | Free; 100 GB data transfer, 1M function invocations, 100 deployments/day | Our site is static, so we use a tiny fraction. Hobby is meant for personal, non-commercial use: fine for a private personal tool. |
| Google Drive (personal) | 15 GB free storage (shared with Gmail/Photos); API upload limit 750 GB/day | Storage is the real limit: a 45 s 1080p clip is ~15–30 MB, so ~500+ clips. Delete rejected clips. |
| YouTube Data API v3 | 10,000 units/day; `videos.list` = 1 unit | Enough for checking stats of hundreds of your own Shorts daily (Phase 7). |

---

## E. Data model (database tables)

All tables have Row Level Security **on**. Dashboard users can read/write only if their user id is in `owners`. Workers never get table access directly; they call `security definer` SQL functions with their device token (section L).

```sql
-- who may use the dashboard (just you)
create table owners (
  user_id uuid primary key references auth.users(id) on delete cascade,
  created_at timestamptz default now()
);

-- your computers
create table devices (
  id uuid primary key default gen_random_uuid(),
  name text not null,                       -- "Gaming PC", "MacBook"
  os text,                                  -- windows / macos / linux
  token_hash text unique,                   -- sha256 of the device token (token itself only on the device)
  pairing_code text, pairing_expires_at timestamptz,
  enabled boolean default true,             -- "pause this device" switch
  max_parallel int default 1,               -- 1 or 2 (auto-suggested from RAM/GPU, editable)
  specs jsonb,                              -- cpu model, cores, ram_gb, gpu name, vram_gb, disk_free_gb
  speed jsonb,                              -- benchmark: whisper_rtf, encode_fps, download_mbps
  worker_version text,
  last_seen_at timestamptz,
  live jsonb,                               -- latest cpu%, ram%, gpu%, vram%, disk_free_gb, temps if available
  music_tracks text[],                      -- names of files in the worker's music folder
  inbox_files jsonb,                        -- local videos the worker offers (name, size, duration)
  created_at timestamptz default now()
);

-- reusable settings
create table presets (
  id uuid primary key default gen_random_uuid(),
  name text not null,                       -- "Shorts default", "Gaming + webcam", "Podcast square"
  settings jsonb not null,                  -- same keys as Clipper Settings (section F of build spec)
  is_default boolean default false,
  created_at timestamptz default now()
);

-- one row per video you want clipped
create table projects (
  id uuid primary key default gen_random_uuid(),
  title text,                               -- filled from the video title after ingest
  source_type text check (source_type in ('url','device_file')),
  source_url text,
  source_device_id uuid references devices(id),   -- for device_file
  source_path text,                               -- for device_file (relative to the worker's inbox)
  settings jsonb not null,                  -- clips, min/max len, aspect, crop, captions, webcam, music, whisper model, llm…
  preferred_device_id uuid references devices(id), -- optional "run on this PC"
  priority int default 0,                   -- higher runs first
  permission_confirmed boolean not null check (permission_confirmed),
  permission_confirmed_at timestamptz not null default now(),
  drive_folder text,                        -- "Clipper/2026-12-05 My stream"
  created_at timestamptz default now()
);

-- one run of a project (a "re-render with new settings" is a new job)
create table jobs (
  id uuid primary key default gen_random_uuid(),
  project_id uuid references projects(id) on delete cascade,
  kind text default 'full' check (kind in ('full','rerender')),
  status text not null default 'queued' check (status in
    ('queued','claimed','downloading','analyzing','transcribing','scoring','rendering','uploading',
     'needs_input','review','done','failed','cancelled','paused')),
  device_id uuid references devices(id),
  lease_expires_at timestamptz,
  attempts int default 0,                   -- failover counter, max 3
  progress real default 0,                  -- 0..1
  stage_message text,                       -- "Step 4/7: transcribing 12 candidate windows"
  eta_seconds int,
  stage_times jsonb,                        -- {"download": 84.2, "transcribe": 310.5, …} for ETA learning
  needs_input jsonb,                        -- e.g. {"type":"webcam_region","frame_path":"previews/…jpg"}
  error text,
  created_at timestamptz default now(),
  started_at timestamptz, finished_at timestamptz
);
create index on jobs (status, created_at);

-- every finished clip
create table clips (
  id uuid primary key default gen_random_uuid(),
  job_id uuid references jobs(id) on delete cascade,
  project_id uuid references projects(id) on delete cascade,
  idx int,                                  -- 1..N
  start_s real, end_s real, score real,
  signal_parts jsonb,                       -- chat/heatmap/audio/text contributions (from clips.json)
  title text, reason text, transcript text,
  preview_path text,                        -- Supabase Storage path of the 480p preview (deleted later)
  thumb_path text,
  drive_file_id text, drive_link text,      -- set when uploaded through the Drive API
  local_name text,                          -- file name in the synced folder (sync mode)
  review text default 'pending' check (review in ('pending','approved','rejected')),
  reviewed_at timestamptz,
  posted_url text,                          -- your YouTube Short URL (Phase 7)
  created_at timestamptz default now()
);

-- dashboard → worker commands (cancel, move clip, delete clip, re-run benchmark…)
create table commands (
  id bigserial primary key,
  device_id uuid references devices(id),
  job_id uuid references jobs(id),
  type text not null,                       -- 'cancel_job','approve_clip','reject_clip','benchmark','update_worker'
  payload jsonb,
  done_at timestamptz, result text,
  created_at timestamptz default now()
);

-- short log lines shown on the project screen
create table job_events (
  id bigserial primary key,
  job_id uuid references jobs(id) on delete cascade,
  level text default 'info', message text,
  created_at timestamptz default now()
);

-- device load history for the sparkline charts (1 row per device per minute)
create table device_samples (
  device_id uuid references devices(id) on delete cascade,
  at timestamptz default now(),
  cpu real, ram real, gpu real, vram real
);

-- Phase 7: how clips did after posting
create table clip_stats (
  clip_id uuid references clips(id) on delete cascade,
  checked_at timestamptz default now(),
  views int, likes int, comments int,
  avg_view_pct real                          -- from YouTube Analytics, if available
);
```

**Housekeeping (keeps us inside 500 MB):** a daily `pg_cron` job (or the worker, if pg_cron is unavailable) deletes `job_events` older than 30 days, `device_samples` older than 7 days, and finished `commands` older than 7 days.

---

## F. How jobs flow: queue, scheduling, failover

### F1. Life of a project

```
You press "Make clips"
  → projects row + jobs row (status 'queued')
  → a free device claims it        (status 'claimed', lease 90 s)
  → downloading → analyzing → transcribing → scoring → rendering → uploading
        (optional pause: 'needs_input' if you chose "let me mark the webcam")
  → 'review'  (clips + previews visible on the Review screen)
  → you approve/reject every clip → 'done'
```

### F2. Claiming a job safely

Workers call one SQL function. It runs inside a transaction and uses `FOR UPDATE SKIP LOCKED`, so two devices can never take the same job.

```sql
create or replace function claim_job(p_token text)
returns jobs language plpgsql security definer as $$
declare d devices; j jobs; running int;
begin
  select * into d from devices where token_hash = encode(digest(p_token,'sha256'),'hex') and enabled;
  if not found then raise exception 'unknown device'; end if;

  -- failover: give back jobs whose device stopped renewing its lease
  update jobs set status='queued', device_id=null, lease_expires_at=null
   where status in ('claimed','downloading','analyzing','transcribing','scoring','rendering','uploading')
     and lease_expires_at < now() and attempts < 3;
  update jobs set status='failed', error='Device dropped 3 times'
   where status not in ('queued','needs_input','review','done','failed','cancelled','paused')
     and lease_expires_at < now() and attempts >= 3;

  select count(*) into running from jobs
   where device_id = d.id and status not in ('queued','needs_input','review','done','failed','cancelled','paused');
  if running >= d.max_parallel then return null; end if;

  select jb.* into j from jobs jb join projects p on p.id = jb.project_id
   where jb.status = 'queued'
     and (p.source_type = 'url' or p.source_device_id = d.id)        -- a local file can only run where it lives
     and (p.preferred_device_id is null or p.preferred_device_id = d.id
          or jb.created_at < now() - interval '10 minutes')            -- preferred PC gets it first, others after 10 min
   order by p.priority desc, jb.created_at
   for update of jb skip locked limit 1;
  if not found then return null; end if;

  update jobs set status='claimed', device_id=d.id, attempts=attempts+1,
         lease_expires_at = now() + interval '90 seconds', started_at = coalesce(started_at, now())
   where id = j.id returning * into j;
  return j;
end $$;
```

Other worker functions (all `security definer`, all check the token first): `pair_device(code, name, os, specs)`, `heartbeat(token, live, music_tracks, inbox_files)`, `update_job(token, job_id, status, progress, message, eta, stage_times)` (also renews the lease and refuses if the job no longer belongs to this device), `add_clip(token, job_id, clip json)`, `next_commands(token)`, `finish_command(token, id, result)`.

### F3. How many projects per computer

- Each device has `max_parallel` = 1 or 2. The worker suggests a value when you pair it, and you can change it on the Devices screen:
  - RAM < 12 GB → 1
  - RAM ≥ 12 GB and (NVIDIA GPU with ≥ 6 GB VRAM, or ≥ 8 CPU cores) → 2
  - Hard cap 2 (Whisper + ffmpeg are heavy; more parallel jobs on one PC just run slower each).
- Extra projects stay **queued** and are taken by whichever device frees up first, so with 3 PCs at 2 slots each, up to 6 projects run at once.
- **Faster device first:** a device with a lower speed score waits a few seconds longer between polls (`poll_delay = 3 s + 2 s × speed_rank`), so when several are idle the fastest one usually grabs the job.
- **Dynamic safety:** before claiming, the worker checks live RAM. If free RAM < 3 GB or disk free < 10 GB, it skips claiming this round and shows a warning on the Devices screen.

### F4. Failover when a device drops

- The worker renews the lease every 30 s (inside `update_job`/`heartbeat`). If the PC sleeps or loses internet, the lease expires 90 s later.
- The next device that calls `claim_job` puts the job back in the queue and may take it. It restarts from the beginning (download included), because the half-done files are on the dropped PC. After 3 drops the job is marked failed with a clear message.
- If the dropped PC comes back, its worker sees (via `update_job` refusing) that the job is no longer its own, stops that job and deletes its temp folder.
- **Same-device resume:** if the job comes back to the same PC (for example it just rebooted), Clipper v1.0's step caching skips the download and transcription already done.
- Local-file projects (`device_file`) cannot move to another PC. They wait in the queue until their PC is back, with the label "Waiting for Gaming PC".

### F5. Cancel, pause, re-render

- **Cancel:** dashboard sets status `cancelled` and inserts a `cancel_job` command. The worker kills the job's subprocess within ~5 s.
- **Pause device:** Devices screen toggle sets `enabled=false`. The device finishes its current jobs but takes no new ones.
- **Re-render:** "Change look" on a finished project (aspect, captions, music, webcam) creates a `rerender` job pinned to the device that has the cache, so only rendering runs again. If that device is offline, it falls back to a full job.

---

## G. The worker (Python app on each computer)

New folder in the repo: `worker/` (package `clipper_worker`), installed with `pip install -e ".[worker]"`.

```
worker/
├── clipper_worker/
│   ├── __main__.py      ← `python -m clipper_worker` (or the `clipper-worker` command)
│   ├── config.py        ← ~/.clipper-worker/config.json (device token, Supabase URL + anon key, folders)
│   ├── pair.py          ← `clipper-worker pair ABC123`
│   ├── bench.py         ← 60-second speed test (section H)
│   ├── monitor.py       ← psutil + nvidia-ml-py live stats
│   ├── loop.py          ← poll → claim → run → report; commands; heartbeat thread
│   ├── runner.py        ← runs Clipper in a child process, streams progress as JSON lines
│   ├── drive.py         ← Drive sync-folder mode and API mode
│   └── previews.py      ← 480p preview + thumbnail, upload to Supabase Storage
├── install_windows.bat  ← installs, pairs, adds to Startup
├── install_mac.sh       ← installs, pairs, adds a launchd agent
└── install_linux.sh     ← installs, pairs, adds a systemd --user service
```

**Main loop (simplified)**

```
every 20 s (idle) / 5 s (busy):  heartbeat(token, live stats)        → keeps device "online"
every poll_delay seconds:         if free slot and enough RAM/disk → claim_job(token)
for each claimed job:             start child process: python -m clipper_worker.runner <job.json>
                                  child calls clipper.pipeline.run_pipeline(settings, progress=cb)
                                  cb writes {"p":0.42,"msg":"…"} lines; parent throttles to 1 update / 5 s
on finish:                        make previews → upload to Drive → add_clip(...) per clip → status 'review'
every 5 s:                        next_commands(token) → cancel / approve / reject / benchmark
```

- **Why a child process:** a crash or a cancel kills only that job, never the worker; two jobs run truly in parallel.
- **Stage mapping:** Clipper's progress messages already say "Step N/7"; the runner maps them to `downloading/analyzing/transcribing/scoring/rendering`.
- **Small change to Clipper v1.0:** add an optional `pause_for_webcam` hook so the pipeline can stop after ingest, save one frame, and wait for the rectangle you draw (`needs_input`). Everything else is reused as is.
- **Secrets stay on the device:** Groq/Gemini API keys, Google Drive tokens and YouTube cookies live in `~/.clipper-worker/` only, never in the database.
- **Logs:** `~/.clipper-worker/logs/worker.log` (rotating, 5 × 2 MB), plus short lines to `job_events`.
- **Updates:** Devices screen shows `worker_version`; "Update" sends an `update_worker` command → worker runs `git pull && pip install -e .` and restarts itself.
- **Colab as an extra worker (optional):** a notebook cell can run the worker for up to a few hours. Remember YouTube often blocks Colab's IPs, so use it for local-file projects or your own cookies.

---

## H. Live device panel and ETA

### H1. What the worker measures

| Value | How (free, cross-platform) |
|---|---|
| CPU %, cores, model | `psutil.cpu_percent()`, `psutil.cpu_count()`, `platform.processor()` |
| RAM used / total | `psutil.virtual_memory()` |
| Disk free (work folder) | `psutil.disk_usage(path)` |
| NVIDIA GPU %, VRAM, temperature | `nvidia-ml-py` (`pynvml`): `nvmlDeviceGetUtilizationRates`, `nvmlDeviceGetMemoryInfo`, `nvmlDeviceGetTemperature`. Missing driver → shows "no NVIDIA GPU" |
| AMD / Intel / Apple GPU | Shown as "GPU: not measured" in v1 (no free cross-platform API). Clipper runs Whisper on CPU there anyway. Apple Silicon: faster-whisper has no Metal support, so CPU int8 |
| Battery / on charger (laptops) | `psutil.sensors_battery()`; option "don't take jobs on battery" |

### H2. Realtime budget (2 million messages/month)

- `heartbeat` writes `devices.live` every **20 s idle / 5 s busy**; `update_job` writes at most once every **5 s** per job; `device_samples` once a minute.
- Dashboard subscribes to Realtime changes on `devices` and `jobs` only while the tab is visible (`document.visibilityState`), and falls back to polling every 10 s if Realtime is unavailable.
- Rough count: 3 devices idle ≈ 13k messages/day; 2 jobs × 4 h busy ≈ 6k/day → ~0.6 M/month per open dashboard. Fine for 1–2 open tabs. The Settings screen shows a "Realtime usage this month" estimate.

### H3. ETA from machine speed

1. **Benchmark when pairing** (`clipper-worker bench`, ~60 s, rerun from the dashboard): transcribe a bundled 30 s speech sample with Whisper `small` → `whisper_rtf` (seconds of compute per second of audio); encode a 10 s 1080p test clip at 9:16 with captions → `encode_fps`; download speed from a 10 MB test file → `download_mbps`.
2. **Estimate before start** (shown on New project and in the queue):
   - download ≈ video size (from yt-dlp metadata at the chosen max height) ÷ download speed
   - signals ≈ duration × 0.01 (audio decode is fast)
   - transcribe ≈ candidate minutes (3 × clips × avg length) × 60 × whisper_rtf × model factor (tiny 0.3, base 0.5, small 1, medium 2.5, large-v3 5)
   - render ≈ clips × avg length × 30 fps ÷ encode_fps (× 1.3 with webcam layout or music)
   - every stage × 1.6 when two jobs share the PC at the same time
3. **Live correction:** during each stage, `eta = remaining_estimate × (actual_so_far ÷ estimated_so_far)`, smoothed.
4. **Learning:** finished jobs save `stage_times`. The per-device factors are updated with an exponential moving average (`factor = 0.7 × old + 0.3 × measured`), so ETAs get better every job.
5. **Queue ETA:** for queued projects, simulate the queue across devices (earliest free slot first) to show "starts in ~25 min on MacBook, ready ~1 h 10 min".

---

## I. Clip storage: Google Drive + review previews

### I1. Two ways to save to Drive (start with mode 1)

| | Mode 1: Drive sync folder (start here) | Mode 2: Drive API (later, Phase 6) |
|---|---|---|
| How | Install **Google Drive for desktop** (free) on Windows/Mac. Worker writes clips into `G:\My Drive\Clipper\…` (or `~/Google Drive/My Drive/Clipper`). Drive uploads them. | Worker uploads with the Drive API (scope `drive.file`: it can only see files it created). Stores `drive_file_id` + link. |
| Setup | No Google Cloud project, no OAuth | Google Cloud project + OAuth "Desktop app" client, one-time browser sign-in per device |
| Linux | No official app: use `rclone` (with your own client ID) or Mode 2 | Works |
| Links in the dashboard | Folder name only (open Drive yourself) | Direct "Open in Drive" links per clip |
| Watch out | Sync must be running; uploads finish a little after the job | OAuth app in "Testing" status: sign-in expires every **7 days** (Google rule). To avoid it, publish the app (needs real Homepage, Privacy and Terms URLs: use the dashboard's `/privacy` and `/terms` pages). Some people report the Publish button staying disabled; then stay in Testing and press "Reconnect Drive" weekly (the dashboard warns you on day 6) |

**Folder layout in Drive:** `Clipper/<YYYY-MM-DD> <project title>/clip_01.mp4`, `clip_01.srt`, `clips.json`; approved clips move to `Clipper/<…>/approved/`, rejected clips go to the Drive trash (recoverable for 30 days).

### I2. Review previews (so the phone can play clips)

- After rendering, the worker makes a **480p preview** (~1.5–3 MB, `-crf 30`) and a JPG thumbnail and uploads both to a **private** Supabase Storage bucket `previews/<project>/<clip>.mp4`. The dashboard plays them with short-lived signed URLs.
- Budget: 1 GB storage. The worker deletes a preview 7 days after the clip is approved or rejected, and the oldest pending previews if the bucket passes 800 MB. Full-quality clips always stay in Drive.
- Approve/reject in the dashboard → `commands` row → the worker moves/trashes the file in Drive (it has the Drive access; the website doesn't).

---

## J. GUI design: our own look

The design is ours, not a copy of Opus Clip, Vizard, Eklipse or any other product: our own name, colors, layout and wording.

**Personality:** calm control room. Clear, friendly, a little playful. Words a beginner understands ("Make clips", "Your computers", "Ready to review"), no jargon.

**Design tokens**

| Token | Value |
|---|---|
| Name and logo | "Clipper Control": a simple scissors-over-play-button mark drawn in SVG |
| Theme | Dark by default, light theme toggle |
| Background (dark) | `#0F1115` page, `#171A21` cards, `#232733` borders |
| Text | `#ECEFF4` main, `#9AA3B2` secondary |
| Accent (brand) | Coral `#FF6B4A` (buttons, active tab) |
| Second accent | Teal `#2EC4B6` (progress, "online") |
| Status colors | Success `#3DDC84`, Warning `#FFB020`, Error `#FF4D5E`, Queued `#7C8CF8` |
| Fonts (free) | **Inter** for UI, **JetBrains Mono** for numbers/timers (tabular digits) |
| Shape | 14 px card radius, 10 px button radius, soft shadows only in light theme |
| Spacing | 4 px grid; touch targets ≥ 44 px |
| Motion | 150–200 ms ease-out; progress bars animate smoothly; respects "reduce motion" |

**Friendliness rules**

1. Every screen has one obvious main button.
2. Smart defaults: a new project works with zero changes (preset "Shorts default").
3. Show the **why**: each clip shows its reason chips ("chat spike", "most replayed", "loud moment", "laughter").
4. Empty states teach ("No computers yet: add one in 2 minutes →").
5. Errors say what to do ("YouTube asked to confirm you're not a bot. Try: run on your home PC, or upload the file").
6. Works one-handed on a phone: bottom tab bar, big buttons, swipe to approve/reject.
7. Accessible: contrast ≥ 4.5:1, every control reachable by keyboard, labels on icons, captions in previews.

**Layout:** desktop = left sidebar (Home, Projects, Review, Computers, Settings) + content; tablet = collapsible sidebar; phone = bottom tab bar with the same 5 items and a floating **+ New** button.

---

## K. Screens, one by one (with wireframes)

### K1. Login
Email magic link (Supabase Auth). Sign-ups are disabled; only your email is in `owners`. "Remember this device" keeps the session.

### K2. Home (overview)
```
┌──────────────────────────────────────────────────────────────┐
│ Clipper Control                              [+ New project] │
├──────────────────────────────────────────────────────────────┤
│ Your computers                                               │
│ ┌─ Gaming PC ● online ─┐ ┌─ MacBook ● busy ───┐ ┌─ Linux ○ ─┐ │
│ │ CPU ▂▃▅ 34%  RAM 41% │ │ CPU ▅▇█ 92% RAM 70%│ │ offline   │ │
│ │ GPU 12%  Disk 220 GB │ │ "My stream #12"    │ │ 2 h ago   │ │
│ │ 0 / 2 jobs           │ │ 63% · ETA 14 min   │ │           │ │
│ └──────────────────────┘ └────────────────────┘ └───────────┘ │
│ Running now (2)        Queued (3)        Ready to review (8)  │
│ ▸ My stream #12   transcribing ███████░░░ 63%  ~14 min        │
│ ▸ Podcast ep 4    rendering    ████████░░ 81%  ~3 min         │
└──────────────────────────────────────────────────────────────┘
```

### K3. New project (one screen, 4 short sections)
1. **Video:** paste a link, or "Video on my computer" (pick from each worker's inbox list). Shows title/duration/thumbnail once a worker fetched metadata (a cheap `info` command).
2. **Look:** preset chips (Shorts default · Gaming + webcam · Podcast square · Custom). Custom reveals: number of clips (slider 1–30), length (min/max dual slider, 5–180 s), quality (720p/1080p max download height; Whisper model: Fast/Balanced/Best), aspect ratio (9:16 · 1:1 · 16:9 picture tiles), crop (center · follow face · fit with blur), captions (on/off, size, color, position, live mini preview), webcam (off · fixed area from a saved preset · "let me mark it on a frame"), music (none or a track from the chosen PC, volume slider), AI titles (off · Ollama · Groq · Gemini), language.
3. **Where:** Auto (best free computer) or pick one; priority (normal/high); Drive folder name.
4. **Permission + go:** the required permission checkbox, estimated time ("~35 min on Gaming PC"), big **Make clips** button. "Save as preset" link.

### K4. Projects list
Cards or table with filters (Running, Queued, Needs you, Review, Done, Failed). Drag to reorder queued projects (sets `priority`). Actions: cancel, retry, duplicate with same settings, re-render with new look.

### K5. Project detail
Stage timeline (Download → Find moments → Transcribe → Pick clips → Render → Save), progress bar, ETA, device name, live log (last 50 `job_events`), settings summary, and the clip grid once ready. If `needs_input`: the frame appears with a draggable rectangle: "Draw a box around the webcam, then Continue".

### K6. Review (the most-used screen on phone)
```
┌───────────────────────────┐
│  My stream #12   3 / 8    │
│ ┌───────────────────────┐ │
│ │                       │ │
│ │   9:16 preview video  │ │
│ │   (autoplay, muted;   │ │
│ │    tap for sound)     │ │
│ └───────────────────────┘ │
│ "He actually hit that?!"  │  ← suggested title (tap to edit)
│ 0:42 · score 8.7          │
│ [chat spike] [laughter]   │
│ ┌────────┐   ┌──────────┐ │
│ │ ✕ Skip │   │ ✓ Keep   │ │
│ └────────┘   └──────────┘ │
└───────────────────────────┘
```
Swipe left/right on phone, keys **A** (keep) / **R** (reject) / **←→** on desktop. "Trim" (nudge start/end ±2 s, triggers a quick re-render of that clip) and "Copy title". When all are reviewed: "8 kept · Open in Drive".

### K7. Computers (devices)
Per device: status dot, specs, live CPU/RAM/GPU/VRAM/disk gauges with 1-hour sparklines, current jobs with progress, speed score, `max_parallel` stepper (1–2), enabled toggle, "Don't run on battery", "Run benchmark", "Update worker", "Remove". **+ Add computer** shows a 6-character pairing code (valid 10 min) and the 3 install steps for Windows/Mac/Linux with copy buttons.

### K8. Settings
Presets manager, Drive mode and "Reconnect Drive" status, theme, Realtime/Storage usage estimates, Privacy and Terms pages, export data (JSON), sign out everywhere.

### K9. Insights (Phase 7)
Table and charts of posted clips: views at 1 day / 7 days, which signals predicted winners, suggested weight changes with an **Apply** button.

---

## L. Security and privacy

- **Login:** Supabase Auth email magic link. In Supabase → Authentication → Settings, turn **off** "Allow new users to sign up" after creating your account. RLS policy on every table: `using (auth.uid() in (select user_id from owners))`.
- **Anon key in the website is fine:** it is public by design; RLS blocks everything for anyone not in `owners`.
- **Service role key:** never in the website, never on a worker. Only used by you in the Supabase SQL editor.
- **Devices:** pairing code (6 chars, 10 min, one use) → device gets a random 32-byte token; the database stores only its SHA-256. Workers can call only the `security definer` functions in F2, which check the token and touch only that device's jobs. "Remove" on the Devices screen revokes the token instantly.
- **Storage bucket `previews`:** private; owner-only policies; signed URLs valid 1 hour.
- **Secrets on devices:** `~/.clipper-worker/config.json` with file permissions 600 on Mac/Linux.
- **Vercel Deployment Protection** can stay off (login already protects data), but preview deployments should be protected (default on Hobby).

---

## M. Phased roadmap with tests

Build in order. Don't start the next phase until the current phase's tests pass. Each phase is one pull request.

### Phase 0: Test Clipper v1.0 as it is (before any website work)
- Run the existing test suite: `pytest -q`.
- On **Windows** (double-click launcher) and on **free Colab**: clip one of your own videos/streams (≥ 30 min, ideally with chat replay), 5 clips, 9:16, captions on; repeat once with webcam layout and music.
- Write down: total time, time per step, RAM peak, any error, clip quality (are the moments good?), on which PC.
- **Pass when:** tests green; both runs produce 5 playable 1080×1920 clips with captions; problems found are fixed in PR 1 first. These timings also seed the ETA factors.

### Phase 1: Database + login + empty dashboard
- Supabase project, all tables from section E, RLS policies, owner row, sign-ups off.
- Vite + React + Tailwind app with the design tokens, sidebar/bottom-bar layout, Login and an empty Home. Deployed on Vercel from the repo's `web/` folder.
- **Tests:** SQL tests (run in the SQL editor or with `supabase test db` + pgTAP): an anonymous client and a second test user get **0 rows** from every table; the owner can insert/read. Playwright smoke test: login page loads, a signed-in owner sees Home. Lighthouse accessibility ≥ 90 on Home (mobile).

### Phase 2: One worker, one job, end to end (the core)
- `pair_device`, `heartbeat`, `claim_job`, `update_job`, `add_clip` functions; worker with pairing, heartbeat, claim, child-process runner, Drive sync-folder mode, previews.
- Dashboard: Add computer (pairing), Computers screen (live stats), New project (preset + main controls + permission), Project detail with progress, simple clip list with preview player.
- **Tests:** unit tests for the worker with a fake Supabase (mocked RPCs) and the synthetic 90 s video from v1.0's test suite; SQL test: two concurrent `claim_job` calls never return the same job; end-to-end on one real PC: phone creates a project → PC clips it → clips appear in Drive and as previews on the phone. Check the stage messages and that cancel kills the job within 10 s.

### Phase 3: Several projects, several devices, failover
- `max_parallel` 1–2 with RAM/disk checks, speed-ranked polling, preferred device, priorities, drag-to-reorder queue, device pause, `device_file` projects with the inbox list.
- **Tests:** SQL test: with `max_parallel = 2`, a device gets at most 2 running jobs; queued jobs go to a second device. **Failover drill:** start a job on PC A, pull its network cable/turn off Wi-Fi → within ~2 min the job is back in the queue and PC B finishes it; when PC A reconnects it stops the stale job and cleans up. After 3 drops the job shows "failed" with a clear message.

### Phase 4: Full controls, ETA, review screen
- All per-project controls (section K3), webcam marking (`needs_input`), music list from devices, presets, benchmark + ETA (section H3), Review screen with swipe/keys, approve/reject commands, re-render with new look, trim.
- **Tests:** each control changes the output (ffprobe checks size/aspect; captions present/absent; music track audible via loudness check). ETA test: after 3 jobs on a device, the ETA at 10 % progress is within ±30 % of the actual finish time. Review: approving moves the Drive file to `approved/`, rejecting trashes it; Playwright test of swipe and keyboard shortcuts.

### Phase 5: Polish and hardening
- Light theme, empty/error states with fixes, notifications (browser push when a project is ready for review; free Web Push), housekeeping cron, usage meters, installers with autostart for Windows/Mac/Linux, worker self-update.
- **Tests:** fresh-install drill on each OS from the README alone; reboot a PC → worker starts by itself and shows online; Lighthouse ≥ 90 for performance and accessibility on phone; 7-day soak: Supabase usage stays under 50 % of every free limit.

### Phase 6: Drive API mode (optional)
- OAuth desktop flow with `drive.file`, direct Drive links per clip, "Reconnect Drive" warning, Linux support without the Drive app.
- **Tests:** upload of 5 clips gives 5 working links; token refresh works; revoked access shows the reconnect banner instead of failing jobs.

### Phase 7: Learn from clip performance (later)
- After you post a clip as a Short, paste its URL on the clip (or pick it from your channel's recent uploads list). Worker (with your YouTube OAuth, `youtube.readonly`) reads views/likes/comments at 1 day and 7 days via YouTube Data API (`videos.list`, 1 unit each; 10,000 units/day free); optional average view percentage from the YouTube Analytics API.
- **Learning:** compare each clip's `signal_parts` with its 7-day view percentile across your channel. Suggest new weights for chat/heatmap/audio/text (simple linear regression with weights clipped to 0.05–0.7 and normalised), shown on Insights with **Apply**. Only suggest once there are ≥ 30 posted clips. Also learn your keep/reject decisions from the Review screen (rejected clips teach what not to pick) from the first day.
- **Tests:** with a fake dataset where audio predicts views, the suggestion raises the audio weight; with < 30 clips, no suggestion is shown.

**Rough effort** (evenings/weekends, with Claude doing the coding): Phase 0: 1–2 days, Phase 1: 2–3 days, Phase 2: 4–6 days, Phase 3: 3–4 days, Phase 4: 5–7 days, Phase 5: 3–5 days, Phases 6–7: 3–5 days each.

---

## N. Setup steps (accounts, keys, installs)

### N1. One-time accounts (all free, no card)
1. **GitHub:** repo `HirushaW/Clipper` (code lives in `clipper/`, `worker/`, `web/`, `supabase/`).
2. **Supabase:** sign up with GitHub → New project (region closest to you, e.g. Singapore for Sri Lanka) → save the **Project URL** and **anon public key** (Project Settings → API).
3. **Vercel:** sign up with GitHub → Add New Project → import the repo → Root directory `web` → framework Vite → environment variables `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY` → Deploy.
4. **Google Drive for desktop** on each Windows/Mac PC (sign in with the Google account that should hold the clips).

### N2. Database
1. Supabase → SQL editor → run `supabase/migrations/*.sql` in order (tables, RLS, functions, storage bucket, cron).
2. Authentication → URL configuration: add your Vercel URL as Site URL and redirect URL.
3. Open the website, log in with your email once, then in the SQL editor: `insert into owners(user_id) select id from auth.users where email = '<your email>';`
4. Authentication → Settings: turn off new sign-ups.

### N3. Each computer (worker)
- **Windows:** install Python 3.12 (tick "Add to PATH"), then `winget install Gyan.FFmpeg DenoLand.Deno Git.Git`; download the repo; double-click `worker\install_windows.bat`; when asked, paste the pairing code from the dashboard's **Add computer** screen. It adds itself to Startup.
- **Mac:** `brew install python@3.12 ffmpeg deno git`; `git clone …`; `bash worker/install_mac.sh` → paste pairing code → creates a launchd agent.
- **Linux:** `sudo apt install python3 python3-venv ffmpeg git` + Deno install script; `bash worker/install_linux.sh` → paste code → systemd `--user` service. Use Drive API mode or rclone (own client ID).
- Each installer runs the benchmark and shows the computer as **online** on the dashboard.

### N4. Optional
- Free LLM keys (Groq, Gemini) or Ollama: set on the device in `~/.clipper-worker/config.json`, never on the website.
- YouTube cookies for your own unlisted/members-only streams: `--cookies-from-browser` on that device only.

---

## O. Risks and how we handle them

| Risk | Likelihood | What we do |
|---|---|---|
| **YouTube blocks downloads** ("confirm you're not a bot") | High on cloud IPs (Colab, servers), lower at home | Downloads only on home PCs. Keep `yt-dlp[default]` + Deno updated (worker checks weekly). Offer "video on my computer" upload path. Cookies only for your own account. |
| **Copyright / permission** | Real for others' content | Required permission checkbox stored per project; clip own content or with written permission; royalty-free music; README notice kept. |
| **Supabase pauses after 7 days idle** | Medium (holidays) | Workers keep it active while any PC runs; if paused, restore in 1 click; data is not lost. |
| **Supabase free limits** (500 MB DB, 1 GB storage, 5 GB egress, 2 M realtime msgs) | Low with housekeeping | Throttled writes, log trimming, preview auto-delete, usage meter on Settings. |
| **Vercel Hobby terms** (personal, non-commercial) | Low for a private tool | Static site → move to Cloudflare Pages or Netlify free in minutes if it ever becomes commercial. |
| **Google Drive 15 GB fills up** | Medium after ~500 clips | Rejected clips trashed; dashboard shows Drive folder size (API mode); archive old projects. |
| **Drive OAuth 7-day expiry in Testing mode** | High in API mode | Start with sync-folder mode; publish the OAuth app with real Privacy/Terms pages; weekly reconnect banner as fallback. |
| **Device sleeps / Wi-Fi drops mid-job** | Medium | Leases + failover (F4); "keep awake while working" option on the worker (Windows `SetThreadExecutionState`, Mac `caffeinate`). |
| **Two jobs overload a PC** | Medium | `max_parallel` ≤ 2, RAM/disk checks before claiming, child processes with lower OS priority (`nice`). |
| **Free LLM rate limits / data use** | Medium | LLM optional; heuristic fallback; Ollama for private content. |
| **Worker token stolen** | Low | Token only on the device, hashed in DB, revocable; worker functions can only touch its own jobs. |
| **yt-dlp / Whisper / ffmpeg breaking changes** | Medium | Pin versions in `requirements.txt`, weekly upgrade check, Phase 0 test video as a regression test. |

---

## P. Prompt to hand to another Claude account

> You are building "Clipper Control" from the attached CLIPPER_WEB_PLAN.md, on top of Clipper v1.0 described in CLIPPER_BUILD_SPEC.md (repo HirushaW/Clipper). Follow the plan's architecture (sections C–I), data model (E), GUI design and screens (J–K) and security rules (L). Work strictly phase by phase (section M), starting with Phase 0; one pull request per phase; run that phase's tests and only continue when they pass. Use only free tiers and open-source tools; no paid API, no credit card. Video work must run only on the owner's own computers, never on Vercel or Supabase. Keep the "I own this content or have the creator's permission" checkbox. Keep the design original (do not copy Opus Clip, Vizard, Eklipse or other products). Re-check package versions and free-tier limits before starting, and list anything you could not verify.

---

## Q. References and verified versions

Checked on 5 December 2026.

**Free tiers and limits**
- Supabase pricing and Free plan limits (500 MB DB, 1 GB storage, 5 GB egress, 200 realtime connections, 2 M realtime messages, pause after 1 week idle, 2 free projects): https://supabase.com/docs/pricing
- Vercel Hobby plan (free, 100 GB transfer, 1 M invocations, 300 s function max, 100 deployments/day): https://vercel.com/docs/plans/hobby and fair-use guidelines https://vercel.com/docs/limits/fair-use-guidelines
- Google Drive API usage limits (750 GB/day upload, quota units): https://developers.google.com/drive/api/guides/limits
- Google OAuth production readiness (7-day refresh-token limit for apps in Testing): https://developers.google.com/identity/protocols/oauth2/production-readiness/overview
- Community report: "Publish app" disabled for a `drive.file` personal app (Nov 2026): https://discuss.google.dev/t/oauth-drive-file-publish-app-disabled-despite-saved-required-branding-fields/414446
- rclone notice on Google charging for its shared client ID (use your own client ID): https://forum.rclone.org/t/google-drive-and-google-photos-users-action-required/54005/
- YouTube Data API quota costs (10,000 units/day; `videos.list` = 1): https://developers.google.com/youtube/v3/determine_quota_cost
- yt-dlp PO Token / bot-check guide: https://github.com/yt-dlp/yt-dlp/wiki/PO-Token-Guide

**Packages (latest on PyPI / npm, 2026-12-05)**

| Package | Version |
|---|---|
| supabase (Python) | 2.34.1 |
| psutil | 7.2.2 |
| nvidia-ml-py | 13.615.71 |
| google-api-python-client | 2.203.0 |
| google-auth-oauthlib | 1.5.0 |
| react | 19.3.1 |
| vite | 8.4.1 |
| react-router | 8.5.3 |
| @supabase/supabase-js | 2.120.0 |
| @supabase/ssr | 0.12.7 (only if you later switch to Next.js; not needed for the Vite SPA) |
| @tanstack/react-query | 5.108.5 |
| tailwindcss | 4.3.5 |
| lucide-react | 1.88.0 |
| recharts | 3.11.3 |
| next (alternative, not used) | 16.5.0 |

**Docs to read while building**
- Supabase Row Level Security: https://supabase.com/docs/guides/database/postgres/row-level-security
- Supabase Realtime (Postgres changes): https://supabase.com/docs/guides/realtime
- Supabase Storage signed URLs: https://supabase.com/docs/guides/storage
- Supabase Auth magic link: https://supabase.com/docs/guides/auth/auth-email-passwordless
- psutil: https://psutil.readthedocs.io
- NVML Python bindings: https://pypi.org/project/nvidia-ml-py/
- Google Drive for desktop: https://support.google.com/drive/answer/10838124
- Clipper v1.0 build spec: `CLIPPER_BUILD_SPEC.md` in this repo
