# Clipper

Clipper turns a long YouTube video or stream into short, captioned clips that are ready to post
on Shorts, TikTok and Reels. Paste a link (or choose a video file), pick a few settings, press one
button, and you get MP4 clips, a suggested title for each, and a `clips.json` report that explains
why each moment was picked.

- Free. Every part is open source and runs on a normal laptop CPU or on free Google Colab.
- No AI service is needed. An optional free LLM (Ollama, Groq, Gemini) can re-rank moments and write titles.
- Web UI for beginners, command line for power users, Colab notebook for people without a strong PC.

## Permission first

> **Clip only your own content, or content whose creator gave you permission.**

YouTube's Terms of Service do not allow downloading content unless YouTube offers a download
feature or you have permission from YouTube or the rights holder. Clipper is built for two cases.

1. Your own streams and videos.
2. Streams of creators who gave you permission (this is how paid clipping work is normally done).

A creator can also send you the video file directly. Clipper accepts local files, and then nothing
is downloaded from YouTube. The web UI will not start until you tick the box
*"I own this content or have the creator's permission to clip it."*

Music you add must be royalty-free or licensed by you (YouTube Audio Library, Pixabay Music).
Free LLM tiers may use what you send to improve their products. Do not send a client's private
transcripts there without the client's OK. Ollama runs fully offline.

## Easiest way: click and run (no coding)

### Option A: Google Colab (nothing to install, works on any laptop)

1. Click **[Open Clipper in Colab](https://colab.research.google.com/github/HirushaW/Clipper/blob/main/notebooks/Clipper_Colab.ipynb)**.
   (If that link doesn't open, download `Clipper_Colab.ipynb`, go to [colab.research.google.com](https://colab.research.google.com) and choose **File > Upload notebook**.)
2. In **Step 2**, paste your link (or tick *upload_a_file*), tick *i_have_permission*, and choose your settings.
3. Click **Runtime > Run all**. Your clips play at the bottom of the page and download as `clips.zip`.

Optional: **Runtime > Change runtime type > T4 GPU** makes captions much faster. If YouTube says
"confirm you're not a bot" on Colab, tick *upload_a_file* and use the video file instead.

### Option B: Windows, double-click

1. Download **Clipper.zip** and unzip it (right-click > *Extract All*).
2. Open the folder and double-click **`Start Clipper.bat`**. If Windows shows "Windows protected
   your PC", click **More info > Run anyway**.
3. The first time, it installs Python, FFmpeg and everything else by itself (5 to 10 minutes),
   then opens Clipper in your browser. Next time it starts in seconds.

Keep the black window open while you use Clipper; close it to stop. Clips are saved in the
`output` folder.

## Setup on Windows by hand (if the .bat doesn't work)

1. Install **Python 3.12** from python.org. Tick **"Add python.exe to PATH"** in the installer.
2. Open PowerShell and install the helper programs.
   ```powershell
   winget install Gyan.FFmpeg
   winget install DenoLand.Deno
   winget install Git.Git
   ```
   Close PowerShell and open it again. `ffmpeg -version` should now print a version.
   Deno is needed by yt-dlp for YouTube links.
3. Get the project (use `git clone`, or unzip `Clipper.zip` and `cd` into the folder).
   ```powershell
   git clone https://github.com/HirushaW/Clipper.git
   cd Clipper
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   python app.py
   ```
   If `Activate.ps1` is blocked, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.
4. Open http://127.0.0.1:7860 in your browser.

Next time you only need three lines: `cd Clipper`, `.\.venv\Scripts\Activate.ps1`, `python app.py`.

## Using the web UI

1. Paste a link or choose a local video file.
2. Choose the number of clips, the clip length and the shape (9:16, 1:1 or 16:9).
3. Open the extra panels if you need them (captions, webcam on top, music, optional LLM, advanced).
4. Tick the permission box and press **Make clips**.
5. Watch the clips in the gallery and download the MP4 files and `clips.json`.

## Using the command line

```bash
python -m clipper "https://www.youtube.com/watch?v=VIDEO_ID"
python -m clipper my_stream.mp4 --clips 8 --min-len 15 --max-len 45
python -m clipper my_stream.mp4 --aspect 1:1 --crop fit --music calm.mp3
python -m clipper my_stream.mp4 --webcam 0.72,0.05,0.25,0.30 --webcam-height 0.35
python -m clipper my_stream.mp4 --llm groq          # needs GROQ_API_KEY
python -m clipper --help
```

After `pip install -e .` the same commands work as `clipper ...`.

| Control | Flag | Default | Notes |
|---|---|---|---|
| Source | `source` | | link (anything yt-dlp supports) or local file |
| Number of clips | `--clips` | 5 | 1 to 30 |
| Clip length | `--min-len`, `--max-len` | 20, 60 | seconds |
| Shape | `--aspect` | `9:16` | `9:16` 1080x1920, `1:1` 1080x1080, `16:9` 1920x1080 |
| Crop mode | `--crop` | `center` | `center`, `face` (auto-center on a face), `fit` (whole frame on a blurred background) |
| Captions | `--captions` / `--no-captions` | on | 1 to 3 words at a time, spoken word highlighted |
| Caption style | `--caption-size`, `--caption-color`, `--caption-highlight`, `--caption-pos` | 80, white, yellow, lower | |
| Webcam region | `--webcam x,y,w,h` | none | fractions (0 to 1) or pixels of the source frame. Webcam on top, gameplay below |
| Webcam share | `--webcam-height` | 0.35 | share of the output height |
| Music | `--music`, `--music-volume` | none, 0.12 | looped, lowered while someone talks, faded out |
| Whisper model | `--whisper-model` | `small` | `tiny`, `base`, `small`, `medium`, `large-v3`, `turbo` |
| Language | `--language` | auto | for example `en`, `si`, `ta` |
| Device | `--device` | auto | use `cpu` if you see CUDA errors |
| LLM | `--llm`, `--llm-model` | none | `ollama`, `groq` (`GROQ_API_KEY`), `gemini` (`GEMINI_API_KEY`) |
| Signal weights | `--weights chat=0.4,heatmap=0.3,audio=0.2,text=0.1` | as shown | |
| Chat delay | `--chat-delay` | 8 | seconds that chat lags behind the moment |
| Max download height | `--max-height` | 1080 | lower is faster |
| Browser login | `--cookies-from-browser`, `--cookies` | none | for your own unlisted or members-only streams |
| Output folder | `--out` | `output` | |

## What you get

```
output/<video-id>/
  clip_01.mp4, clip_02.mp4 ...   the clips, best first
  clip_01.srt ...                caption files for platforms that accept uploads
  clips.json                     start, end, score, each signal's contribution, transcript, title, reason
  info.json, signals_*.npz, transcript_*.json   cached work
```

Every step is cached in that folder. If you run again with a different shape, caption style or
music, Clipper skips the download, the signals and the transcription.

## How Clipper finds the moments

Clipper builds a score for every second of the video from four signals.

| Signal | Weight | What it measures |
|---|---|---|
| Chat spike | 0.40 | messages per second, super chats (x3) and hype words, shifted back 8 s because chat reacts late |
| Most replayed | 0.30 | YouTube's heatmap of the parts viewers replay |
| Audio excitement | 0.20 | loudness compared with the last few minutes |
| Transcript | 0.10 | laughter, exclamations, hype words and questions (candidates only) |

A missing signal (no chat replay, no heatmap) is not an error. Its weight is shared among the
others, and audio alone still works. Clipper picks about three times as many candidate moments as
you asked for, transcribes only those windows with Whisper (this keeps a three-hour stream fast on
a CPU), re-ranks them, and snaps each clip to sentence boundaries.

## Optional LLM

| Provider | Free? | Setup |
|---|---|---|
| Ollama | yes, offline | install from ollama.com, run `ollama pull llama3.2`, then `--llm ollama` |
| Groq | free tier | create a key at console.groq.com, set `GROQ_API_KEY`, then `--llm groq` |
| Gemini | free tier | create a key in Google AI Studio, set `GEMINI_API_KEY`, then `--llm gemini` |

Model IDs change. If the default one is rejected, copy a current ID from the provider's console and
pass it with `--llm-model`. One request covers all candidates of a video. If the LLM fails or hits
a rate limit, Clipper continues with its own ranking.

## Problems and fixes

| Problem | Fix |
|---|---|
| `Sign in to confirm you're not a bot` | use a local file, run on your own PC, or `--cookies-from-browser chrome` for your own account |
| `n challenge solving failed`, formats missing | install deno, then `pip install -U "yt-dlp[default]"` |
| yt-dlp suddenly stops working | `pip install -U "yt-dlp[default]"` (YouTube changes often) |
| No chat or no heatmap | normal. The weight is shared among the other signals |
| No captions on a clip | no speech was found, or the Whisper model could not be downloaded (check the internet connection on the first run) |
| Whisper is very slow | `--whisper-model base` |
| `cudnn` or CUDA errors | `--device cpu` |
| Gemini or Groq error 429 | free-tier limit. Clipper falls back to its own ranking. Try later or use Ollama |
| `ffmpeg was not found` | install FFmpeg and reopen the terminal |
| Web page won't start: `get_logger() takes 1 positional argument` | `pip install -U opentelemetry-api` (version 1.46.0 of that library broke Gradio; requirements.txt now skips it) |
| A video with no sound, chat or heatmap | Clipper spreads the clips evenly through the video |

Speed guide for a laptop CPU: download time plus about 1 to 3 minutes of Whisper `small` for each
minute of candidate video.

## Earning with Clipper

Clipper saves time. The income comes from the service you sell with it.

1. **Clipping service for streamers.** Offer to turn each stream into 5 to 10 captioned vertical
   clips within 24 hours. Look at current Fiverr and Upwork gigs for "stream clipping" to set a price.
2. **Find clients.** Answer "looking for a clipper" posts on X, Discord servers for streamers,
   r/NewTubers and r/Twitch. Send two or three free sample clips of the streamer's own stream, made with permission.
3. **Get permission in writing.** A DM or an email is enough. Agree which streams you may clip, where clips are posted and how you are paid.
4. **Clip programs.** Join only programs where the creator authorizes the clipping.
5. **Watch every clip before you deliver it.** Fix the title and the first two seconds. Clipper finds moments, your taste makes them work.

Do not re-upload clips of other people's content to your own channel for money without a written agreement.

## What was tested

Version 1.0 was built and tested on Linux with Python 3.13, FFmpeg 6.1, yt-dlp 2026.11.23,
faster-whisper 1.2.1 and Gradio 6.33.0. The 32 automated tests pass. They cover settings, local
file ingest, chat, heatmap and audio signals, scoring, the optional LLM (with a mocked reply),
captions, every layout (9:16, 1:1, 16:9, fit, face, webcam, music) and the full pipeline. The web
UI was also started and run by hand on the sample video.

The build machine had no access to YouTube, Hugging Face, Groq or Gemini, and it was not a Windows
PC or a Colab runtime. Four things still need a first real run on your side.

1. Downloading from a YouTube link, including the live chat replay and the heatmap.
2. Whisper with the real model (the tests used a stand-in model). The first run downloads the model.
3. The Windows steps and the Colab notebook from top to bottom.
4. The default model IDs for Groq and Gemini.

## For developers

```bash
pip install pytest
python -m pytest
```

The tests build a small synthetic video with ffmpeg and need no internet. The folder layout and
the algorithm are described in `CLIPPER_BUILD_SPEC.md`.

## License

MIT. See `LICENSE`.
