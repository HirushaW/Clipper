# Clipper

**Turn long YouTube videos and streams into short vertical clips, for free.**
Paste a link on the Clipper website. Your own laptop finds the best moments, cuts them to 9:16 with
big captions, and saves them in your Google Drive. Nothing is ever posted for you.

- **Finds moments without downloading the whole video.** It reads YouTube's "most replayed" graph,
  the live-chat replay and the captions, listens to the sound only, and scores every minute.
- **Cuts only what it needs.** Only the winning few seconds are downloaded, never the 9 hour stream.
- **Shorts-style frame.** The whole original video sits in the middle, over a blurred copy of itself.
  The streamer's camera goes on top (a title if there is no camera). Word-by-word captions go below.
- **Moment Map website.** Watch the signal timeline fill in live, preview every clip, keep or skip it,
  fix its title, or nudge its start and end and re-cut. Works on a phone.
- **Free.** Vercel Hobby (website), Supabase Free (sign-in, job list), your laptop (the work) and your
  Google Drive (storage). No card needed anywhere.

## How it looks

![The Clipper video page: Moment Map with the clip markers, and the clip list](docs/images/website-video-page.png)

*The video page on the website (sample data). The Moment Map shows where chat, replays and loud sound peaked, and the red markers are the clips Clipper picked.*

### What a clip looks like

![A tall clip: camera on top, the whole video in the middle over a blurred copy, captions below](docs/images/shorts-frame.svg)

## How it fits together

```mermaid
flowchart LR
  A["Phone or any browser"] --> B["Website (Vercel)"]
  B --> C[("Supabase: sign-in, job list, live updates")]
  C -- "laptop asks for work every 20 s" --> D["Your laptop: Clipper app"]
  D --> E["Google Drive: Clipper folder"]
  E -. "clips play on the website" .-> B
```

The same, as plain text:

```
 phone / any browser  ──>  website (Vercel, static)  ──>  Supabase (sign-in, job list, live updates)
                                                               ^
                                                               |  asks for work every 20 s
                                                         your laptop (Clipper icon)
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

Security in short: only the first account that signs in can use the site (it becomes the owner). The
website holds only Supabase's public key. The laptop pairs with a one-time code and gets its own
token. Google Drive access is the narrow `drive.file` permission, so Clipper sees only files it made.
Your Google client file and tokens stay on the laptop in `C:\Users\<you>\.clipper\`.

## Get it running

You need: a Windows laptop (Mac and Linux work from the command line), a free GitHub, Supabase,
Vercel and Google account, and about 30 minutes once.

1. **Database.** Create a Supabase project and run `supabase/schema.sql` in its SQL Editor.
2. **Website.** Import this repo into Vercel with Root Directory `web` and two variables,
   `VITE_SUPABASE_URL` and `VITE_SUPABASE_KEY` (the public key only).
3. **Sign-in.** In Supabase **Authentication**, set the Site URL to your Vercel address. Create your
   account on the site with an email and password. Turn **Confirm email** off in Supabase
   (Authentication > Sign In / Providers > Email) if you don't want a mail for each sign-up.
4. **Google Drive.** Create a Google Cloud project, enable the Drive API, add a Desktop OAuth client,
   and save its JSON as `C:\Users\<you>\.clipper\drive_client.json`. Or skip Google Cloud and use
   the Drive for desktop sync folder instead.
5. **Laptop.** Clone this repo, double-click **Start Clipper.bat** (first time on a computer only; it installs everything and adds a Clipper icon), paste the project address and public
   key from the website's **Laptop and settings** page, make a pairing code there and type it in,
   then allow Google Drive in the browser window that opens.
6. **Try it.** Paste a link on the Home page, tick the permission box, press **Make clips**.

Every click is spelled out in **[docs/SETUP.md](docs/SETUP.md)**.

### Every day after that

Double-click the **Clipper** icon (it updates Clipper and yt-dlp itself) and use the website from
anywhere. Closing Clipper's small window stops it. Jobs wait while the laptop is off.

## What works on which links

| Signal | Your own videos | Other people's public videos |
|---|---|---|
| Most replayed graph | Yes, once YouTube shows it (popular videos only) | Same |
| Chat replay | Yes, for streams with chat | Same |
| Captions with word timings | Yes | Yes, when the video has captions; otherwise Whisper on the laptop |
| Loud moments (sound only download) | Yes | Yes |
| Audience retention (private stats) | Yes, through the Colab extra | No, YouTube only shows it to the owner |

If a video has none of the first three, Clipper still works from the sound and spreads clips evenly
as a last resort, and says so on the video page.

You can also type a **file path on the laptop** (for example `C:\Users\you\Videos\stream.mp4`)
instead of a link. That skips YouTube completely.

## Problems and fixes

| What you see | What to do |
|---|---|
| "YouTube is limiting this laptop" / "Sign in to confirm you're not a bot" | YouTube refuses an IP that made many requests. Clipper pauses about 3 hours so it stops adding to it. Wait, or use a video file path meanwhile. Never use cookies from your main Google account. |
| "Your laptop is off" | Double-click the Clipper icon. Jobs wait until it's on. |
| "Google Drive needs reconnecting" | Press **Connect Google Drive** in the Clipper window, or close and reopen Clipper. In Google's Testing mode this is needed every 7 days. |
| "The Google client file is missing" | Put `drive_client.json` in `C:\Users\<you>\.clipper\`. |
| Missing FFmpeg or Deno | Close Clipper and double-click Start Clipper.bat; it installs them with winget. |
| "This Clipper belongs to someone else" | Sign in with the account that signed in first. |
| Clips have a title on top, not a camera | No steady face was found. Give the box yourself under **More options > Camera box** (`x,y,width,height`). |
| No captions | Check the black window for the reason; Whisper needs FFmpeg and runs on the CPU. |

## Permission first

> **Clip only videos you own, or videos whose creator gave you permission.**

YouTube's Terms of Service don't allow downloading content unless you have permission from YouTube
or the rights holder. Before every video the website asks you to confirm
*"I own this video or have the creator's permission to clip it."* Reposting other people's clips on
your own channel can break YouTube's reused-content rules even with permission.

## Use it from the command line (no website)

```powershell
.venv\Scripts\python -m clipper make "https://youtu.be/VIDEO_ID" --clips 8 --drive
.venv\Scripts\python -m clipper make "C:\Videos\stream.mp4" --crop frame --folder "G:\My Drive\Clipper"
.venv\Scripts\python -m clipper doctor        # checks FFmpeg, Deno and yt-dlp
.venv\Scripts\python -m clipper drive-login   # connect Google Drive
.venv\Scripts\python -m clipper drive-status
```

`python -m clipper make --help` lists every option: clip count, length, shape (`--crop frame`,
`center`, `face`, `fit`), captions, `--webcam x,y,w,h`, AI titles, and `--folder` to save into a
Drive for desktop folder instead of the Drive API.

## Develop

```bash
pip install -e ".[laptop,test]" && pytest          # Python tests
cd web && npm install && npm run build             # website type check and build
```

Database tests run when `CLIPPER_TEST_PG` points to an empty Postgres database. The full plan,
decisions and limits are in [docs/PLAN.md](docs/PLAN.md). Licence: see [LICENSE](LICENSE).
