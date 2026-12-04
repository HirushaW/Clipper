# ✂️ Clipper

**Paste a stream or video link → get short, captioned clips. 100% free.**

Clipper finds the best moments in a long YouTube/Twitch stream or video and turns them into ready-to-post Shorts / TikToks / Reels:

- finds moments using **chat spikes**, YouTube's **"most replayed" graph**, **loud/hype audio** and **what is said**
- vertical **9:16**, square **1:1** or wide **16:9**
- **burned-in captions** with the spoken word highlighted
- optional **webcam on top, gameplay below** layout
- optional **background music** that goes quiet when someone talks
- runs on **your own computer** or **free Google Colab**. No paid services, no subscriptions
- an AI is **optional** (free Groq / Gemini key, or Ollama on your PC)

> ### ⚠️ Use it the right way
> Only clip **your own** streams, or streams whose **creators gave you permission**. Downloading other people's videos without permission is against [YouTube's Terms of Service](https://www.youtube.com/static?template=terms). That's also how paid clipping work normally works: the streamer hires you. You can also give Clipper a **video file** the creator sent you, so nothing is downloaded from YouTube at all.

---

## Contents

1. [Quick start on Windows](#1-quick-start-on-windows)
2. [Quick start on Google Colab (no install)](#2-quick-start-on-google-colab-no-install)
3. [Mac / Linux](#3-mac--linux)
4. [Using the web app](#4-using-the-web-app)
5. [Using the command line](#5-using-the-command-line)
6. [All settings](#6-all-settings)
7. [How Clipper picks moments](#7-how-clipper-picks-moments)
8. [Optional: free AI ranking](#8-optional-free-ai-ranking)
9. [Problems and fixes](#9-problems-and-fixes)
10. [Making money with Clipper](#10-making-money-with-clipper)
11. [For developers](#11-for-developers)

---

## 1. Quick start on Windows

You only do steps 1–4 once.

**Step 1: install Python.** Download Python 3.12 from [python.org/downloads](https://www.python.org/downloads/). When the installer opens, **tick "Add python.exe to PATH"** at the bottom, then click *Install Now*.

**Step 2: install FFmpeg, Deno and Git.** Press the Windows key, type `PowerShell`, open it, and paste these lines one by one:

```powershell
winget install Gyan.FFmpeg
winget install DenoLand.Deno
winget install Git.Git
```

Close PowerShell and open it again (so it finds the new programs). Check that it worked:

```powershell
ffmpeg -version
```

(Deno is needed by the YouTube downloader. If `winget` isn't found, update "App Installer" from the Microsoft Store.)

**Step 3: download Clipper.**

```powershell
cd $HOME\Documents
git clone https://github.com/HirushaW/Clipper.git
cd Clipper
```

**Step 4: install Clipper's parts** (takes a few minutes):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

If you see *"running scripts is disabled on this system"*, run this once and try again:
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`

**Step 5: start it** (every time you want to use it):

```powershell
cd $HOME\Documents\Clipper
.\.venv\Scripts\Activate.ps1
python app.py
```

Open **http://127.0.0.1:7860** in your browser. That's it! 🎉

The first run downloads the speech-to-text model (~500 MB for `small`), so it's slower once.

---

## 2. Quick start on Google Colab (no install)

Good if your laptop is slow. Colab gives you a free computer in the cloud.

1. Open [Google Colab](https://colab.research.google.com), choose **File → Open notebook → GitHub**, paste `HirushaW/Clipper` and open `notebooks/Clipper_Colab.ipynb`.
2. Optional but faster: **Runtime → Change runtime type → T4 GPU**.
3. Run the cells from top to bottom. Step 3a prints a **gradio.live** link that opens the web app.
4. Download your clips with step 4 (ZIP), or save them to Google Drive with step 2.

Colab notes: free sessions stop when idle for a while, and YouTube sometimes blocks Colab with *"Sign in to confirm you're not a bot"*. If that happens, upload the video file instead of pasting a link.

---

## 3. Mac / Linux

```bash
# Mac: brew install ffmpeg deno     Ubuntu: sudo apt install ffmpeg  (+ deno from deno.com)
git clone https://github.com/HirushaW/Clipper.git
cd Clipper
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

---

## 4. Using the web app

1. Paste a link **or** upload a video file.
2. Tick the permission box.
3. Choose the number of clips, length, aspect ratio, framing and captions.
4. Press **Make clips** and wait. You'll see progress.
5. Watch the best clip, download all clips and `clips.json` (it explains why each moment was picked).

Clips are saved in the `output` folder inside Clipper.

**Webcam on top (gaming streams):** open *Webcam on top* and type where the webcam is in the original video as `x,y,w,h` fractions of the frame:

| Webcam position in the stream | Type this |
|---|---|
| top-right corner (quarter size) | `0.75,0,0.25,0.25` |
| top-left corner | `0,0,0.25,0.25` |
| bottom-right corner | `0.75,0.75,0.25,0.25` |
| bottom-left corner | `0,0.75,0.25,0.25` |

Measure it more exactly by taking a screenshot of the stream: `x` = distance from the left edge ÷ width, `y` = distance from the top ÷ height, `w` = webcam width ÷ width, `h` = webcam height ÷ height. Pixels work too (e.g. `1440,0,480,270` on a 1920×1080 stream).

**Music:** upload a song you're allowed to use (YouTube Audio Library, Pixabay Music and similar royalty-free sources). It loops, fades out at the end and gets quieter when someone talks.

---

## 5. Using the command line

```bash
# 5 vertical clips, 20-60 s each
python -m clipper "https://www.youtube.com/watch?v=VIDEO_ID"

# 8 square clips, 15-30 s, no captions
python -m clipper "https://www.youtube.com/watch?v=VIDEO_ID" --clips 8 --min-len 15 --max-len 30 --aspect 1:1 --no-captions

# gaming: webcam top-right goes on top, with music
python -m clipper my_stream.mp4 --webcam 0.75,0,0.25,0.25 --music chill.mp3

# just list the best moments (no rendering)
python -m clipper my_stream.mp4 --analyze-only

# see every option
python -m clipper --help
```

---

## 6. All settings

| Setting | CLI | Default | What it does |
|---|---|---|---|
| Number of clips | `--clips` | 5 | 1–30 |
| Min / max length | `--min-len`, `--max-len` | 20 / 60 s | each clip's length stays in this range |
| Aspect ratio | `--aspect` | `9:16` | `9:16` (1080×1920), `1:1` (1080×1080), `16:9` (1920×1080) |
| Framing | `--crop` | `center` | `center` crop, follow the `face`, or `fit` the whole frame on a blurred background |
| Captions | `--no-captions` | on | burned-in, 3 words at a time, current word highlighted |
| Caption look | `--caption-pos`, `--caption-size`, `--caption-color`, `--highlight-color`, `--words-per-caption` | lower, 1.0, white, yellow, 3 | |
| Webcam | `--webcam x,y,w,h`, `--webcam-height` | off, 0.35 | webcam on top, gameplay below (9:16 / 1:1) |
| Music | `--music file.mp3`, `--music-volume` | off, 0.12 | |
| Speech model | `--whisper-model` | `small` | `tiny`/`base` = fast, `medium`/`large-v3` = most accurate |
| Language | `--language` | auto | e.g. `en`, `si` (Sinhala), `ta` (Tamil) |
| Free AI | `--llm`, `--llm-model` | `none` | `ollama`, `groq`, `gemini` |
| Signal weights | `--weights` | `chat=0.4,heatmap=0.3,audio=0.2,text=0.1` | how much each signal counts |
| Chat delay | `--chat-delay` | 8 s | chat reacts a few seconds after the moment |
| Quality | `--max-height` | 1080 | use 720 for faster downloads |
| Your own private videos | `--cookies-from-browser chrome` | off | uses your logged-in browser |
| Output folder | `--out` | `output` | |

---

## 7. How Clipper picks moments

1. **Chat spikes:** for past live streams, Clipper downloads the chat replay and finds seconds where chat suddenly explodes (lots of messages, "LMAO", "clip it", 😂, super chats), compared with that stream's normal chat speed.
2. **Most replayed:** YouTube's "most replayed" graph shows where viewers rewatched (only on videos with enough views).
3. **Audio energy:** moments that are much louder than usual (screams, laughs, hype).
4. **Words:** the best candidate moments are transcribed with Whisper; laughter, exclamations and hype words add points.
5. Missing signals are simply skipped. Everything is combined into one score; the top moments that don't overlap become clips, and their start/end are moved to sentence boundaries so clips don't cut people off mid-word.

Only the candidate moments are transcribed, not the whole stream, so even a 3-hour stream is quick on a normal laptop. Details: [CLIPPER_BUILD_SPEC.md](CLIPPER_BUILD_SPEC.md) section E.

---

## 8. Optional: free AI ranking

Clipper works great without AI. If you want an AI to double-check the ranking and write catchy titles:

| Option | Cost | Setup |
|---|---|---|
| **Ollama** (on your PC) | free, offline | install from [ollama.com](https://ollama.com), run `ollama pull llama3.2`, then use `--llm ollama` |
| **Groq** | free tier, no card | get a key at [console.groq.com](https://console.groq.com); set `GROQ_API_KEY`, use `--llm groq` |
| **Google Gemini** | free tier | get a key at [aistudio.google.com](https://aistudio.google.com); set `GEMINI_API_KEY`, use `--llm gemini` |

Set a key on Windows PowerShell with `$env:GROQ_API_KEY="your-key"` (or paste it into the web app's *Advanced* box). Model names change often: if you get a "model not found" error, copy the exact model ID from the provider's website into `--llm-model`. Free tiers have daily limits; Clipper only makes 1 request per video and falls back to the normal ranking if the AI fails. Note: Google may use free-tier Gemini data to improve its products, so don't send private client material there.

---

## 9. Problems and fixes

| Problem | Fix |
|---|---|
| `'ffmpeg' was not found` | install FFmpeg (step 2) and **reopen** PowerShell |
| `Sign in to confirm you're not a bot` | use the video file instead of the link, run on your own PC instead of Colab, or for your own channel add `--cookies-from-browser chrome` |
| YouTube download suddenly fails | update the downloader: `pip install -U "yt-dlp[default]"` and make sure Deno is installed |
| "This stream is still live" | wait until the stream ends and the VOD is ready |
| No captions | the first run needs internet to download the Whisper model; check the log |
| Very slow | use `--whisper-model base`, `--max-height 720`, or Colab with a T4 GPU |
| CUDA / cuDNN errors | add `--device cpu` |
| Web app error `get_logger() takes 1 positional argument` | `pip install "opentelemetry-api<1.46"` (already in requirements.txt) |
| AI step says "skipped" | the free AI hit a limit or the key/model is wrong; clips are still made |

---

## 10. Making money with Clipper

Clipper saves you hours of editing. The money comes from the **service** you offer with it.

1. **Sell clipping to streamers.** Many small and mid-size streamers want Shorts/TikToks but have no time. Offer: *"I turn each of your streams into 5–10 captioned vertical clips within 24 hours."* Charge per clip or a monthly package. Check current Fiverr/Upwork "stream clipping" gigs to price yourself, start a bit lower while you build a portfolio, then raise prices.
2. **Find clients.** Make 2–3 free sample clips from a streamer's stream (with their OK), then DM them. Look in streamer Discord servers, X/Twitter, r/NewTubers and r/Twitch, and post a Fiverr/Upwork gig.
3. **Always get permission in writing** (a DM or email): which streams, where the clips get posted (their channel or yours), and how you're paid.
4. **Clip programs.** Some creators and brands pay clippers per view through official clipping campaigns. Join only ones where the creator approves the clipping.
5. **Your own channel.** Clip your own streams, or creators who openly allow clip channels, and grow a Shorts channel.
6. **Quality wins.** Watch every clip before delivering, fix the title and the first 2 seconds (the hook). Clipper finds the moments; your taste makes them go viral.
7. **Free extras:** CapCut (free) for small edits, Canva (free) for thumbnails, YouTube Audio Library for music.

Keep a simple spreadsheet: client, clips delivered, views, money received.

---

## 11. For developers

```bash
pip install -r requirements-dev.txt
python -m pytest -q          # all tests run offline with generated test videos
```

Code layout:

| File | Job |
|---|---|
| `clipper/ingest.py` | yt-dlp download, info.json (heatmap), chat replay; or a local file |
| `clipper/signals.py` | chat / heatmap / audio per-second signals and normalization |
| `clipper/scoring.py` | combining signals, picking non-overlapping windows, sentence snapping |
| `clipper/transcribe.py` | faster-whisper on candidate windows (cached) |
| `clipper/llm.py` | optional OpenAI-compatible call to Ollama / Groq / Gemini |
| `clipper/captions.py` | ASS (burned-in) and SRT captions |
| `clipper/layout.py`, `clipper/render.py` | ffmpeg filter graphs: crop, webcam stack, captions, music |
| `clipper/pipeline.py` | runs everything and writes `clips.json` |
| `clipper/cli.py`, `clipper/webui.py` | command line and Gradio web app |

A local chat file is also supported: put `myvideo.live_chat.json` (yt-dlp format) or a chat-downloader JSON next to `myvideo.mp4`.

The full design, research and build plan is in [CLIPPER_BUILD_SPEC.md](CLIPPER_BUILD_SPEC.md).

License: MIT. Built on [yt-dlp](https://github.com/yt-dlp/yt-dlp), [FFmpeg](https://ffmpeg.org), [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [Gradio](https://www.gradio.app) and [OpenCV](https://opencv.org).
