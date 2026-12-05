# Clipper: A-to-Z Build Spec

**What this file is:** a complete, self-contained guide for building *Clipper*, a free tool that turns a long YouTube video or stream into short, captioned clips. You can give this whole file to any Claude account (or any developer) and say: *"Build this project exactly as specified, phase by phase, and run each phase's acceptance tests before moving on."*

**Version:** 1.0 (4 December 2026). Tool versions below were checked on PyPI on that date.

---

## Table of contents

- A. Goal and rules
- B. Compliance: whose videos you may clip
- C. How it works (architecture)
- D. Free tools, versions and references
- E. The viral-moment scoring algorithm
- F. User controls
- G. Rendering: layouts, captions, music
- H. Folder structure
- I. Implementation phases with acceptance tests
- J. Setup on Google Colab (free)
- K. Setup on Windows
- L. Known pitfalls and fixes
- M. Existing open-source clippers: reuse or not?
- N. Earning income with Clipper
- O. Prompt to hand to another Claude account
- P. References

---

## A. Goal and rules

**Goal.** Paste a YouTube video or stream link (or pick a local video file), choose a few settings, press one button, and get N ready-to-post short clips (MP4) with burned-in captions, a suggested title for each, and a `clips.json` report explaining why each moment was picked.

**Hard rules.**

1. **Zero cost.** Every required part is free and open source and runs on a normal laptop CPU or free Google Colab. No paid API is required anywhere.
2. **An LLM is optional.** The tool must work fully without any AI service. A free LLM tier (Gemini, Groq) or a local one (Ollama) can be switched on to re-rank moments and write titles; if it fails or hits a rate limit, the tool continues with the free heuristic.
3. **Beginner friendly.** One-command install, a simple web UI (Gradio), a CLI for power users, and a Colab notebook.
4. **Permission first.** The UI and README tell users to clip only their own content or content they have permission for (section B).
5. **Never crash silently.** Each step logs what it is doing; a missing signal (no chat, no heatmap) lowers its weight to zero rather than failing.

---

## B. Compliance: whose videos you may clip

- YouTube's Terms of Service do not allow downloading content except where YouTube provides a download feature or you have permission from YouTube or the rights holder (see the [YouTube Terms of Service](https://www.youtube.com/static?template=terms)). yt-dlp is a neutral tool; *how* you use it is your responsibility.
- **So Clipper is built for:** (1) your own streams and videos, and (2) streams of creators who have given you permission, which is exactly how paid clipping work is normally done (the streamer hires a clipper). Clipper also accepts a **local file**, so a creator can send you their VOD file directly and you never need to download from YouTube.
- Show this notice in the README and as a required checkbox in the web UI: *"I own this content or have the creator's permission to clip it."*
- Don't re-upload clips of other people's content to your own channel for money without a written agreement. Music you add must be royalty-free or licensed by you (YouTube Audio Library, Pixabay Music, etc.).
- Free LLM tiers (Gemini free tier especially) may use your inputs to improve their products; don't send private or client-confidential transcripts there without the client's OK. Ollama runs fully offline.

---

## C. How it works (architecture)

```
 link or local file
        │
        ▼
 1. INGEST (yt-dlp)  ──► video.mp4, info.json (duration, chapters, heatmap), live_chat.json
        │
        ▼
 2. SIGNALS (cheap, whole video)
    • chat activity per second (messages, hype words, super chats)
    • "most replayed" heatmap (100 points from YouTube, interpolated per second)
    • audio loudness per second (ffmpeg → numpy RMS, relative to a rolling baseline)
        │
        ▼
 3. HEURISTIC SCORE per second → smoothing → candidate windows (top ~3×N, non-overlapping)
        │
        ▼
 4. TRANSCRIBE only candidate windows (faster-whisper, CPU int8, word timestamps)
        │   (transcribing only ~10–20 min instead of a 3-hour stream keeps it fast on CPU)
        ▼
 5. TEXT SCORE (hype/laugh/question keywords) + optional LLM re-rank & titles
        │
        ▼
 6. SELECT final N clips, snap start/end to sentence boundaries within [min,max] length
        │
        ▼
 7. RENDER (ffmpeg): cut → layout (9:16 / 1:1 / 16:9, optional webcam-on-top) →
    burned-in ASS captions → optional music (ducked under speech) → MP4
        │
        ▼
 output/<video-id>/clip_01.mp4 … clips.json, captions .srt files
```

Every step caches its output in the job folder, so re-running with different render settings (aspect, captions, music) skips download, signals and transcription.

---

## D. Free tools, versions and references

| Tool | Version checked (PyPI, 2026-12-04) | Used for | License | Reference |
|---|---|---|---|---|
| Python | 3.10–3.13 | language | PSF | python.org |
| yt-dlp (`yt-dlp[default]`) | 2026.11.23 | download video, metadata (`heatmap`, `chapters`), live chat replay | Unlicense | https://github.com/yt-dlp/yt-dlp |
| yt-dlp-ejs + deno | ejs 0.8.0, deno 2.9.8 | needed by yt-dlp for full YouTube support (JS challenges) | MIT | yt-dlp README "Dependencies" |
| FFmpeg | 6.x or 7.x | cutting, scaling, cropping, captions (libass), audio mixing | LGPL/GPL | https://ffmpeg.org |
| faster-whisper | 1.2.1 | speech-to-text with word timestamps, CPU `int8` | MIT | https://github.com/SYSTRAN/faster-whisper |
| numpy | 2.x | signal maths | BSD | numpy.org |
| opencv-python-headless | 5.1.0.95 | optional auto face-centering for vertical crops (Haar cascade, no model download) | Apache-2.0 | https://github.com/opencv/opencv-python |
| Gradio | 6.33.0 | local web UI, shareable link on Colab | Apache-2.0 | https://www.gradio.app |
| chat-downloader | 0.2.8 | *optional* alternative chat source (YouTube/Twitch). Not required: yt-dlp already downloads YouTube chat replay | MIT | https://github.com/xenova/chat-downloader |
| MediaPipe | 1.3.0 | *optional upgrade* for face tracking. Note: 1.x removed `mp.solutions`; only the Tasks API (`mediapipe.tasks.python.vision.FaceDetector`) remains and it needs a `.tflite` model file. That's why v1 uses OpenCV | Apache-2.0 | https://ai.google.dev/edge/mediapipe |

**Facts verified in yt-dlp's source (2026.11.23):**

- `heatmap` is a list of dicts `{"start_time", "end_time", "value"}`, where `value` is normalized 0–1 (`yt_dlp/extractor/common.py`). YouTube returns ~100 points. It only exists for videos with enough views; many streams have none.
- YouTube live chat replay is exposed as the subtitle language `live_chat` (`--write-subs --sub-langs live_chat`). The file is JSON lines; each line has `replayChatItemAction.videoOffsetTimeMsec` and `actions[].addChatItemAction.item.(liveChatTextMessageRenderer | liveChatPaidMessageRenderer | …)` (`yt_dlp/downloader/youtube_live_chat.py`).
- Download only part of a video: `--download-sections "*00:10:00-00:20:00"`.
- Logged-in / age-restricted content: `--cookies-from-browser chrome` (or `--cookies cookies.txt`).

**Optional free LLM providers (all reached through one OpenAI-compatible HTTP call):**

| Provider | Base URL | Free? | Notes |
|---|---|---|---|
| Ollama (local) | `http://localhost:11434/v1` | Yes, offline | Install from ollama.com, `ollama pull llama3.2`. Needs ~4 GB RAM for a 3B model. |
| Groq | `https://api.groq.com/openai/v1` | Free tier, no card | Limits are per organization; e.g. `openai/gpt-oss-120b` ≈ 30 RPM / 1,000 RPD / 8k TPM. Copy exact model IDs from console.groq.com. |
| Google Gemini | `https://generativelanguage.googleapis.com/v1beta/openai/` | Free tier via AI Studio | Limits vary per model and are shown in AI Studio, not in a fixed table. Free-tier data may be used by Google to improve products. Copy model IDs from AI Studio. |

The tool sends **one request per candidate batch** (all candidates in one prompt), so a whole video costs 1–2 requests, far inside any free limit.

---

## E. The viral-moment scoring algorithm

All signals are converted into a per-second series `s(t)` over the video duration `T`, then normalized so they're comparable.

### E1. Signals

1. **Chat spike `C(t)`** (weight 0.40). For each second: `messages + 3×paid_messages + 0.5×hype_word_hits`. Hype words: `lol, lmao, lmfao, omg, wtf, clip, clip it, clipped, w, ww, www, ez, gg, no way, holy, insane, bro, ?!, 😂, 🤣, 💀, 🔥, KEKW, LUL, OMEGALUL, Pog, PogChamp, POGGERS`. Chat reacts 5–15 s after the moment, so shift the series **back by 8 s** (configurable `chat_delay`).
2. **Most-replayed heatmap `H(t)`** (weight 0.30). Interpolate the 0–1 values to every second.
3. **Audio excitement `A(t)`** (weight 0.20). ffmpeg decodes mono 16 kHz PCM; compute RMS per second in dB.
4. **Transcript text `X(t)`** (weight 0.10, candidates only). Counts of laughter (`haha`, `[laughter]`), exclamations, hype words, and questions in the words spoken in that second.

### E2. Normalization (handles streams whose "normal" level changes)

For chat and audio, use a **rolling robust z-score**: `z(t) = (s(t) − rolling_median(s, 300 s)) / (1.4826 × rolling_MAD(s, 300 s) + ε)`, clipped to `[0, 6]`, then divided by 6 → 0–1. The heatmap is already 0–1. Then smooth each series with a 5-second moving average.

### E3. Combine

`score(t) = Σ wᵢ·sᵢ(t) / Σ wᵢ` over **available** signals only (a missing signal's weight is redistributed). If *no* signal is available beyond audio, audio alone still works.

### E4. Candidate windows

For target length `L = (min_len + max_len)/2`: compute the window sum `W(t) = Σ score over [t − 0.6L, t + 0.4L]` (the payoff tends to come after a build-up, so the peak sits ~60 % into the clip). Pick the best `t`, block out `±L` around it (non-maximum suppression, so clips don't overlap), and repeat until you have `3×N` candidates or run out.

### E5. Re-rank

1. Transcribe each candidate window with ±5 s padding.
2. Add the transcript score `X` and recompute the window score.
3. **Optional LLM:** send all candidates' transcripts (with timestamps) in one prompt; ask for JSON `[{"id", "score" 0–10, "title", "reason"}]`. Final score = `0.6 × heuristic_rank_score + 0.4 × llm_score/10`. If the LLM fails, keep the heuristic order.
4. Keep the top N.

### E6. Boundaries

Snap the start to the nearest segment start (a sentence beginning) at or before the window start, and the end to the nearest segment end after the window end, as long as the length stays within `[min_len, max_len]`. Otherwise keep the raw window. Add 0.3 s lead-in.

### E7. Explainability

Write `clips.json` with, for each clip: start, end, final score, the per-signal contributions, the transcript text, title and reason. That makes it easy to tune weights.

---

## F. User controls

| Control | CLI flag | Default | Notes |
|---|---|---|---|
| Source | positional `source` | — | URL (YouTube, Twitch VOD, anything yt-dlp supports) or local file path |
| Number of clips | `--clips` | 5 | 1–30 |
| Clip length | `--min-len`, `--max-len` | 20, 60 s | |
| Aspect ratio | `--aspect` | `9:16` | `9:16` (1080×1920), `1:1` (1080×1080), `16:9` (1920×1080) |
| Crop mode | `--crop` | `center` | `center`, `face` (OpenCV auto-center), `fit` (whole frame over blurred background) |
| Captions | `--captions / --no-captions` | on | burned-in ASS, 1–3 words at a time, bold with outline |
| Caption style | `--caption-size`, `--caption-color`, `--caption-pos` | 80, white/yellow highlight, `lower` | |
| Webcam region | `--webcam x,y,w,h` | none | Fractions (0–1) or pixels of the **source** frame. Webcam goes on top, gameplay below (vertical/square only). |
| Webcam share | `--webcam-height` | 0.35 | Fraction of output height used by the webcam |
| Music | `--music path.mp3`, `--music-volume` | none, 0.12 | Looped, faded, ducked under speech |
| Whisper model | `--whisper-model` | `small` | `tiny`, `base`, `small`, `medium`, `large-v3`, `turbo` |
| Language | `--language` | auto | e.g. `en`, `si`, `ta` |
| LLM | `--llm` | `none` | `none`, `ollama`, `groq`, `gemini`; key via `GROQ_API_KEY` / `GEMINI_API_KEY`; `--llm-model` |
| Signal weights | `--weights chat=0.4,heatmap=0.3,audio=0.2,text=0.1` | as shown | |
| Chat delay | `--chat-delay` | 8 | seconds |
| Max video height | `--max-height` | 1080 | lower = faster download |
| Cookies | `--cookies-from-browser` | none | for your own members-only/unlisted streams |
| Output folder | `--out` | `output` | |

The Gradio UI exposes the same controls, plus a required permission checkbox.

---

## G. Rendering: layouts, captions, music

**Layouts** (output size `OW×OH`):

- **16:9:** scale to fit 1920×1080, pad if needed.
- **9:16 / 1:1, no webcam:**
  - `center`: scale source so its height = OH, crop a centered OW-wide slice.
  - `face`: same, but the crop's x-center is the median face center from ~15 frames sampled across the clip (OpenCV Haar cascade). Falls back to center if no face found.
  - `fit`: blurred, zoomed copy fills the frame; the full 16:9 frame sits in the middle.
- **9:16 / 1:1 with webcam region:** `split` the video; branch 1 crops the webcam rectangle and scales/crops it to `OW × round(OH·webcam_height)`; branch 2 crops the gameplay to fill `OW × (OH − cam_h)` (center-crop); `vstack` them.

All dimensions must be even numbers (libx264 with yuv420p requires it).

**Captions:** Build an `.ass` subtitle file from word timestamps. Group 1–3 words per caption event (break on punctuation or pauses > 0.4 s); use a heavy font (Arial Black / DejaVu Sans Bold fallback), size ≈ 0.045×OH, white text, 6 px black outline, the current word highlighted in yellow via ASS inline `{\c&H00FFFF&}`. Position: `\an2` with bottom margin ≈ 0.22×OH (above TikTok/Shorts UI). With a webcam layout, put captions at the seam between webcam and gameplay. Burn in with ffmpeg's `subtitles=clip.ass` filter, **running ffmpeg with the clip folder as the working directory** so the filename has no drive letter or backslashes (a classic Windows bug).

**Music:** `-stream_loop -1 -i music.mp3`, volume `music_volume`, `sidechaincompress` keyed by the speech so music ducks while someone talks, `afade` out over the last 1.5 s, then `amix` with the original audio (`normalize=0`). Cut with `-t duration`.

**Encoding:** `libx264 -preset veryfast -crf 20 -pix_fmt yuv420p`, `aac 160k`, `-movflags +faststart`, 30 fps. Use accurate seeking (`-ss` before `-i` with re-encode is frame-accurate in modern ffmpeg).

---

## H. Folder structure

```
Clipper/
├── CLIPPER_BUILD_SPEC.md      ← this file
├── README.md                  ← beginner guide (Windows, Colab, earning, permission note)
├── LICENSE                    ← MIT
├── requirements.txt
├── requirements-dev.txt       ← + pytest
├── pyproject.toml             ← `pip install -e .` gives the `clipper` command
├── app.py                     ← `python app.py` launches the web UI
├── clipper/
│   ├── __init__.py
│   ├── __main__.py            ← `python -m clipper …`
│   ├── config.py              ← Settings dataclass + validation
│   ├── ingest.py              ← yt-dlp download / local file, info.json, chat
│   ├── signals.py             ← chat, heatmap, audio series + normalization
│   ├── scoring.py             ← combine, candidate windows, NMS, boundary snapping
│   ├── transcribe.py          ← faster-whisper on windows, caching
│   ├── llm.py                 ← optional OpenAI-compatible re-rank + titles
│   ├── captions.py            ← ASS + SRT builders
│   ├── layout.py              ← face detection + ffmpeg filter graphs
│   ├── render.py              ← ffmpeg command assembly + run
│   ├── pipeline.py            ← orchestrates steps, caching, clips.json
│   ├── cli.py                 ← argparse CLI
│   ├── webui.py               ← Gradio Blocks UI
│   └── utils.py               ← logging, ffmpeg/ffprobe helpers, time formatting
├── notebooks/
│   └── Clipper_Colab.ipynb    ← one-click Colab
└── tests/
    ├── conftest.py            ← synthetic test video built with ffmpeg (no internet)
    ├── test_signals.py
    ├── test_scoring.py
    ├── test_captions.py
    └── test_render.py
```

---

## I. Implementation phases with acceptance tests

Build in this order. Don't move on until the phase's tests pass.

**Phase 0: Skeleton.** Create the folder structure, `requirements.txt`, `pyproject.toml`, `Settings` dataclass with validation (clips 1–30, 5 ≤ min_len ≤ max_len ≤ 180, aspect in the allowed set, webcam rectangle parse).
*Accept:* `python -m clipper --help` prints all flags; invalid settings raise a clear `ValueError`.

**Phase 1: Ingest.** `ingest(source, workdir)`: if `source` is a file, copy/link it and ffprobe its duration; otherwise run yt-dlp (Python API) with `format = bv*[height<=H]+ba/b[height<=H]`, `merge_output_format=mp4`, `writesubtitles=True`, `subtitleslangs=["live_chat"]`, writing `info.json`. Skip if already downloaded.
*Accept:* a local test file is ingested; `info.json` exists with `duration`; on a real YouTube stream with chat, `*.live_chat.json` exists.

**Phase 2: Signals.** Parse chat JSON lines into per-second counts; heatmap interpolation; audio RMS via `ffmpeg -ac 1 -ar 16000 -f s16le -`; rolling robust z normalization.
*Accept:* unit tests with a synthetic chat file (a burst at 120 s produces the max of `C` near 112 s after the 8 s delay); synthetic audio with a loud tone at 30–35 s produces an `A` peak there.

**Phase 3: Scoring.** Combine with weight redistribution, candidate windows with NMS, boundary snapping.
*Accept:* with a synthetic score that has peaks at 100 s and 400 s, `top_windows(N=2)` returns both, non-overlapping, each length within `[min,max]`.

**Phase 4: Transcription.** faster-whisper `WhisperModel(size, device="auto", compute_type="int8")` on the candidate windows (`ffmpeg` extracts each window to WAV), `word_timestamps=True`, `vad_filter=True`; offsets added back; cached in `transcript_<start>_<end>.json`.
*Accept:* a spoken-word test clip yields words with increasing timestamps inside the window.

**Phase 5: Optional LLM.** `rerank(candidates, provider, model)` using `urllib` POST to `{base}/chat/completions`; robust JSON extraction (find the first `[` … last `]`); a timeout of 60 s; any failure returns `None`.
*Accept:* with `--llm none` nothing is called; with a mocked HTTP response, scores and titles are merged.

**Phase 6: Captions.** `words → caption events → .ass` (+ `.srt`).
*Accept:* events never overlap, each ≤ 3 words, times are relative to the clip start, ASS file loads in ffmpeg without errors.

**Phase 7: Rendering.** Filter graphs for each aspect/crop/webcam combination; music mixing.
*Accept:* rendering the synthetic video at 9:16, 1:1 and 16:9 produces files with exactly 1080×1920, 1080×1080 and 1920×1080 (checked with ffprobe), with audio, duration within ±0.1 s of requested; webcam layout and music both render.

**Phase 8: Pipeline + CLI.** Glue with caching and `clips.json`.
*Accept:* on a generated 90 s test video (ffmpeg `testsrc2` + a tone that gets loud at 60–64 s), `run(..., clips=2, min_len=8, max_len=12)` creates 2 MP4s and `clips.json`, and the best clip contains second 62. Tests replace Whisper with fake words so they run offline.

**Phase 9: Web UI.** Gradio Blocks: source textbox + file upload, all controls, permission checkbox (button disabled until ticked), progress, gallery of output videos, `clips.json` download. `share=True` on Colab.
*Accept:* `python app.py` opens `http://127.0.0.1:7860`; a run on the sample file shows the clips.

**Phase 10: Colab notebook + README.** Install cell, optional Google Drive mount, launch cell.
*Accept:* runs top-to-bottom on a fresh free Colab CPU runtime.

---

## J. Setup on Google Colab (free)

1. Open `notebooks/Clipper_Colab.ipynb` from GitHub in Colab (`File → Open notebook → GitHub`).
2. Optional: `Runtime → Change runtime type → T4 GPU` (free, faster Whisper). CPU works too.
3. Run the install cell:
   ```bash
   !git clone https://github.com/HirushaW/Clipper.git
   %cd Clipper
   !pip install -q -r requirements.txt
   !curl -fsSL https://deno.land/install.sh | sh -s -- -y   # yt-dlp needs a JS runtime for YouTube
   import os; os.environ["PATH"] = "/root/.deno/bin:" + os.environ["PATH"]
   ```
   Colab already has ffmpeg.
4. Run `!python app.py --share` and open the `gradio.live` link, or use the CLI cell.
5. Clips are saved in `/content/Clipper/output`; mount Google Drive to keep them.

Colab caveats: sessions disconnect after inactivity (~90 min idle, ~12 h max on free); YouTube sometimes rate-limits or asks "confirm you're not a bot" from datacenter IPs like Colab's. Fix: upload the VOD file instead, or pass your own cookies file (`--cookies cookies.txt`) for your own channel.

---

## K. Setup on Windows

1. **Python 3.12** from python.org. Tick **"Add python.exe to PATH"** in the installer.
2. **FFmpeg:** open PowerShell and run `winget install Gyan.FFmpeg`, then close and reopen PowerShell. Check with `ffmpeg -version`.
3. **Deno** (needed by yt-dlp for YouTube): `winget install DenoLand.Deno`.
4. **Git:** `winget install Git.Git` (or download the ZIP from GitHub).
5. In PowerShell:
   ```powershell
   git clone https://github.com/HirushaW/Clipper.git
   cd Clipper
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1      # if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
   pip install -r requirements.txt
   python app.py
   ```
6. Open http://127.0.0.1:7860 in your browser.

Laptop speed guide (CPU): download time + ~1–3 min of Whisper `small` per clip-candidate minute. Use `--whisper-model base` on slow laptops.

---

## L. Known pitfalls and fixes

| Problem | Cause | Fix |
|---|---|---|
| `Sign in to confirm you're not a bot` | YouTube blocks datacenter IPs / bulk use | Use local file upload, run on your own PC, or `--cookies-from-browser` for your own account |
| `n challenge solving failed` / formats missing | yt-dlp needs a JS runtime for YouTube | Install deno; `pip install -U "yt-dlp[default]"` |
| yt-dlp suddenly breaks | YouTube changes | `pip install -U "yt-dlp[default]"` (updates are frequent) |
| No chat file | Video isn't a past live stream, or chat replay disabled | Normal: the chat weight is redistributed |
| No heatmap | Video too new or too few views | Normal: weight redistributed |
| Captions filter fails on Windows | `C:\` colon/backslashes in `subtitles=` path | ffmpeg runs with the clip folder as working directory and a bare filename |
| `height not divisible by 2` | odd dimensions with yuv420p | always round to even numbers |
| Whisper very slow | large model on CPU | use `small` or `base` with `int8`; only candidate windows are transcribed |
| `cudnn` / CUDA errors | GPU libs mismatch (ctranslate2 needs CUDA 12 + cuDNN 9) | `--device cpu` |
| `mediapipe` has no `solutions` | MediaPipe 1.x removed the legacy API | use the OpenCV face mode (default) |
| Gemini/Groq 429 | free-tier rate limit | tool falls back to the heuristic; try later or use Ollama |
| Audio/video out of sync after cut | stream copy on non-keyframes | always re-encode clips |
| Web UI: `get_logger() takes 1 positional argument` | fastapi 0.165 (pulled in by Gradio) breaks with opentelemetry-api 1.46.0 (fixed in 1.46.1) | `opentelemetry-api!=1.46.0` in requirements |
| Whole download fails with `Unable to download video subtitles for 'live_chat'` | yt-dlp turns a failed subtitle download into an error for the whole call | download the chat in a separate yt-dlp call wrapped in try/except |
| Gradio fails to start behind a proxy (`startup-events failed`) | HTTP proxy intercepts localhost | set `NO_PROXY=127.0.0.1,localhost` |
| Huge 4K downloads | default best format | `--max-height 1080` (default) or 720 |

---

## M. Existing open-source clippers: reuse or not?

| Project | Stars (Dec 2026, approx.) | License | Free without paid API? | Verdict |
|---|---|---|---|---|
| [mutonby/openshorts](https://github.com/mutonby/openshorts) | ~9.7k | MIT core (+ separate commercial license for `cloud/`) | Partly. Gemini is "required for all AI features"; Ollama can replace only clip selection. Docker + React stack | Good reference for face tracking (YOLOv8/MediaPipe); too heavy for a beginner, no chat/heatmap signals |
| [Anil-matcha/AI-Youtube-Shorts-Generator](https://github.com/Anil-matcha/AI-Youtube-Shorts-Generator) | ~5.6k | MIT | Local mode still needs an OpenAI or Gemini key for ranking | Similar stack (yt-dlp, faster-whisper, OpenCV); LLM-only ranking |
| [FujiwaraChoki/supoclip](https://github.com/FujiwaraChoki/supoclip) | ~4.4k | **Noncommercial source license**; agencies/teams need permission | Needs AssemblyAI + LLM key by default | **Don't reuse code**: the license blocks selling clipping services as a business |
| [ClipsAI/clipsai](https://github.com/ClipsAI/clipsai) | ~580 | MIT | Yes (needs free Hugging Face token for diarization) | Built for podcasts/talks; uses WhisperX + Pyannote, heavy install; not stream-oriented |
| [Shaarav4795/ClippedAI](https://github.com/Shaarav4795/ClippedAI) | ~210 | **CC BY-NC 4.0** (non-commercial) | Yes (free Groq + HF) | **Don't reuse code**: non-commercial license |

**Decision:** build our own small codebase. None of the projects uses **chat spikes or the most-replayed heatmap**, which are the strongest free signals for streams, and the two most similar MIT projects still depend on an LLM key for ranking. Reusing ideas is fine; copying code from SupoClip or ClippedAI is not, because their licenses forbid commercial use. Our own code under MIT keeps Hirusha free to sell clipping services.

---

## N. Earning income with Clipper

Clipper is a tool that saves you time; the money comes from the service you sell with it.

1. **Clipping service for streamers (main path).** Small and mid-size streamers (YouTube, Twitch, Kick) want Shorts/TikToks/Reels but have no time. Offer: "I turn each of your streams into 5–10 captioned vertical clips within 24 h." Set prices by looking at current Fiverr/Upwork gigs for "stream clipping" or "YouTube Shorts editing" (these numbers change, so check them yourself); as a beginner, start a little below the typical gig, offer a per-clip price and a monthly package, and raise prices once you have results to show.
2. **Find clients:** reply to streamers' "looking for an editor/clipper" posts on X/Twitter, Discord servers for streamers, r/NewTubers and r/Twitch, and list a gig on Fiverr/Upwork ("YouTube Shorts from your livestream"). DM 10–20 small streamers per day with 2–3 *free sample clips of their own stream* made with their permission.
3. **Get permission in writing** (a DM or email is enough): which streams you may clip, where clips are posted (their channel or yours), and how you get paid.
4. **Clip programs / revenue share:** some streamers and brands pay clippers per view (e.g. "$X per 1,000 views") through clipping campaigns; only join programs where the creator authorizes the clipping.
5. **Your own channel:** clip **your own** streams or content, or creators who explicitly allow clip channels, and grow a Shorts channel that later monetizes.
6. **Quality beats quantity:** always watch each clip before delivering, fix the title and the first 2 seconds (the hook). Clipper finds moments; your taste makes them go viral.
7. **Free tools for the rest:** CapCut (free tier) for small fixes, Canva free for thumbnails, YouTube Audio Library for royalty-free music.

Track: clients, clips delivered, views per clip, and income in a simple spreadsheet.

---

## O. Prompt to hand to another Claude account

> You are building "Clipper" from the attached CLIPPER_BUILD_SPEC.md. Follow sections C–L exactly. Work phase by phase (section I); after each phase run its acceptance tests and only continue when they pass. Use only free, open-source tools; no paid API may be required. Keep the LLM optional. Keep the permission notice from section B in the README and UI. Use the folder structure in section H. Target Python 3.10+ and both Windows and Google Colab. When you finish, write the README for beginners and list anything you couldn't verify.

---

## P. References

- yt-dlp: https://github.com/yt-dlp/yt-dlp (heatmap field doc: `yt_dlp/extractor/common.py`; chat replay: `yt_dlp/downloader/youtube_live_chat.py`)
- yt-dlp on PyPI: https://pypi.org/project/yt-dlp/
- Deno: https://deno.com
- FFmpeg filters (subtitles, sidechaincompress, amix): https://ffmpeg.org/ffmpeg-filters.html
- faster-whisper: https://github.com/SYSTRAN/faster-whisper
- chat-downloader: https://github.com/xenova/chat-downloader
- Gradio: https://www.gradio.app/docs
- OpenCV Python: https://github.com/opencv/opencv-python
- MediaPipe Face Detector (Tasks API): https://ai.google.dev/edge/mediapipe/solutions/vision/face_detector
- Gemini OpenAI compatibility: https://ai.google.dev/gemini-api/docs/openai
- Gemini rate limits: https://ai.google.dev/gemini-api/docs/rate-limits
- Groq free-tier limits (third-party summary, check console.groq.com): https://neuraplus-ai.github.io/blog/groq-api-free-limits.html
- Ollama OpenAI compatibility: https://github.com/ollama/ollama/blob/main/docs/openai.md
- YouTube Terms of Service: https://www.youtube.com/static?template=terms
- Feasibility study for this project: https://claude.ai/artifact/WeeHeNPV8BJimGfHoX6oqQ
- Open-source clippers reviewed: see section M links.
