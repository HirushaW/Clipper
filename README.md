# Clipper

Clipper finds the best moments of a long YouTube video or stream and saves them as short,
captioned clips in your Google Drive.

You paste a link on the Clipper website, from your phone or any computer. Your own laptop does the
work: it reads the video's "most replayed" graph, the chat replay and the captions without
downloading the video, listens to the sound only, picks the strongest moments, downloads just those
few seconds, cuts them to 9:16 with burned-in captions, and uploads them to a `Clipper` folder in
your Drive. On the website you see a **Moment Map** of the whole video, watch each clip, keep or
skip it, fix its title, or nudge its start and end and re-cut it.

Everything is free: Vercel Hobby for the website, Supabase Free for the database, your laptop for
the work, and your Google Drive for storage. Nothing is ever posted for you.

## Permission first

> **Clip only videos you own, or videos whose creator gave you permission.**

YouTube's Terms of Service don't allow downloading content unless you have permission from YouTube
or the rights holder. Before every video the website asks you to confirm
*"I own this video or have the creator's permission to clip it."* Reposting other people's clips on
your own channel can break YouTube's reused-content rules even with permission.

## How it fits together

```
 phone / any browser  ──>  website (Vercel, static)  ──>  Supabase (sign-in, job list, live updates)
                                                               ^
                                                               |  asks for work every 20 s
                                                         your laptop (Start Clipper.bat)
                                                               |
                                                               v
                                                     Google Drive / Clipper folder
```

| Part | Folder | What it is |
|---|---|---|
| Website | `web/` | React + Vite + Tailwind, deployed on Vercel |
| Database | `supabase/schema.sql` | Tables, security rules and laptop functions; run once |
| Engine | `clipper/` | Python: probe, score, cut, captions, Drive upload |
| Laptop worker | `clipper/worker/` | Picks up jobs from the website and runs the engine |
| Colab extra | `notebooks/Clipper_Online_Colab.ipynb`, `clipper/online/` | Moment finder for your own channel using YouTube's private stats (no cutting) |

## What works on which links

| Signal | Your own videos | Other people's public videos |
|---|---|---|
| Most replayed graph | Yes, once YouTube shows it (popular videos only) | Same |
| Chat replay | Yes, for streams with chat | Same |
| Captions with word timings | Yes | Yes, when the video has captions |
| Loud moments (sound only download) | Yes | Yes |
| Audience retention (private stats) | Yes, through the Colab extra | No, YouTube only shows it to the owner |

If a video has none of the first three, Clipper still works from the sound and spreads clips evenly
as a last resort, and says so on the video page.

## Set it up

Follow **[docs/SETUP.md](docs/SETUP.md)**. It takes about 30 minutes, once.

## Use it from the command line (no website)

```powershell
.venv\Scripts\python -m clipper "https://youtu.be/VIDEO_ID" --clips 8 --drive
.venv\Scripts\python -m clipper doctor        # checks FFmpeg, Deno, yt-dlp and Drive
```

Run `python -m clipper --help` for every option (clip count, length, shape, captions, AI titles,
`--folder` to save into a Drive for desktop folder instead of the Drive API).

## Develop

```bash
pip install -e ".[laptop,test]" && pytest          # Python tests
cd web && npm install && npm run build             # website type check and build
```

Database tests run when `CLIPPER_TEST_PG` points to an empty Postgres database.

The full plan, decisions and limits are in [docs/PLAN.md](docs/PLAN.md).
