"""Run everything: collect signals for one of your streams, score, pick and describe the clips."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from . import chat as chatmod
from . import llm as llmmod
from . import scoring, signals
from .timeutil import fmt_hms
from .transcript import parse_captions, text_between
from .youtube_api import (ClipperError, choose_track, download_captions, explain_http_error,
                          list_caption_tracks, live_viewer_rows, my_channel, retention_rows,
                          video_details)

SIGNAL_NAMES = {
    "chat": "chat burst",
    "retention": "viewers rewatched",
    "heatmap": "most replayed",
    "transcript": "laughter/hype words",
    "viewers": "live viewers jumped",
    "markers": "!clip in chat",
}


@dataclass
class Options:
    clips: int = 10
    min_len: float = 20.0
    max_len: float = 60.0
    min_gap: float = 120.0      # seconds between two clips' peaks
    chat_delay: float = 8.0     # chat reacts this many seconds after the moment
    weights: dict = field(default_factory=lambda: dict(scoring.DEFAULT_WEIGHTS))
    use_public_extras: bool = True   # chat replay / heatmap via yt-dlp (no video)
    chat_files: list = field(default_factory=list)  # recorded chat or a live_chat.json you uploaded
    llm_provider: str = "none"  # "none", "groq" or "gemini"
    llm_key: str = ""
    llm_model: str = ""
    workdir: str = "clipper_online_work"


def _http_error_text(exc) -> str:
    try:
        from googleapiclient.errors import HttpError
        if isinstance(exc, HttpError):
            return explain_http_error(exc)
    except ImportError:
        pass
    return str(exc)


def _fallback_title(text: str) -> str:
    words = (text or "").split()
    if not words:
        return "Stream moment"
    title = " ".join(words[:9])
    return title[:60] + ("..." if len(words) > 9 else "")


def analyze(video: str, youtube, analytics, options: Options | None = None, log=print) -> dict:
    """Find the best moments of one of YOUR videos/streams. Returns a result dict (see report.py)."""
    from .youtube_api import parse_video_id

    opts = options or Options()
    if opts.min_len <= 0 or opts.max_len < opts.min_len:
        raise ClipperError("Clip length: the minimum must be above 0 and not more than the maximum.")
    video_id = parse_video_id(video)
    notes: list[str] = []
    workdir = Path(opts.workdir) / video_id
    workdir.mkdir(parents=True, exist_ok=True)

    # 1. the video, and that it is yours
    log("1/6 Reading the video details...")
    try:
        details = video_details(youtube, video_id)
        channel = my_channel(youtube)
    except ClipperError:
        raise
    except Exception as exc:
        raise ClipperError(_http_error_text(exc)) from exc
    if details["channel_id"] != channel["id"]:
        raise ClipperError(f"This video belongs to another channel. You are signed in as "
                           f"'{channel['title']}'. Clipper Online only works on your own videos.")
    if details["live_now"]:
        raise ClipperError("This stream is still live. Run this after it ends (use the live chat "
                           "recorder cell during the stream).")
    duration = float(details["duration"])
    if duration <= 0:
        raise ClipperError("YouTube did not report a length for this video yet. If the stream just ended, "
                           "wait until the replay is processed and try again.")
    log(f"    '{details['title']}' ({fmt_hms(duration)})")

    # 2. captions (official API, fallback below)
    log("2/6 Getting the auto-captions...")
    cues: list[dict] = []
    try:
        tracks = list_caption_tracks(youtube, video_id)
        track = choose_track(tracks, details.get("language", ""))
        if track:
            cues = parse_captions(download_captions(youtube, track["id"]))
            log(f"    {len(cues)} caption lines ({track['language'] or '?'}, "
                f"{'automatic' if track['kind'] == 'ASR' else 'your own'} captions)")
        else:
            notes.append("No finished caption track yet (YouTube can take a few hours after a stream).")
    except Exception as exc:
        notes.append("Captions via the API failed: " + _http_error_text(exc))

    # 3. retention + live viewers (YouTube Analytics API)
    log("3/6 Getting audience retention and live viewers...")
    retention, viewers = [], []
    try:
        retention = retention_rows(analytics, details)
        log(f"    retention: {len(retention)} points")
        if not retention:
            notes.append("No retention data yet (YouTube Analytics usually needs 1-2 days of views).")
    except Exception as exc:
        notes.append("Retention failed: " + _http_error_text(exc))
    if details.get("actual_start"):
        try:
            viewers = live_viewer_rows(analytics, details)
            log(f"    live viewers: {len(viewers)} minutes")
        except Exception as exc:
            notes.append("Live viewer numbers failed: " + _http_error_text(exc))

    # 4. chat (your recordings / uploads first, then the public replay) + public extras
    log("4/6 Reading the chat...")
    messages: list = []
    for path in opts.chat_files:
        found = chatmod.read_chat(path)
        if found:
            log(f"    {len(found)} messages from {Path(path).name}")
        messages.extend(found)
    heatmap = None
    if opts.use_public_extras:
        from .public_extras import fetch_public_extras
        extras = fetch_public_extras(video_id, workdir, want_chat=not messages, want_captions=not cues,
                                     language=details.get("language", ""), log=log)
        if extras["error"]:
            notes.append("Public extras (chat replay / most replayed) skipped: " + extras["error"])
        heatmap = extras["heatmap"]
        if not extras["error"] and not heatmap and not retention:
            notes.append("YouTube shows no public 'most replayed' graph for this video (it needs enough "
                         "views), so that signal was not used.")
        if extras["chat_file"]:
            found = chatmod.read_chat(extras["chat_file"])
            log(f"    {len(found)} messages from the chat replay")
            messages.extend(found)
        if extras["captions_file"] and not cues:
            cues = parse_captions(Path(extras["captions_file"]).read_text(encoding="utf-8", errors="replace"))
            log(f"    {len(cues)} caption lines from the public auto-captions")
    messages.sort(key=lambda m: m[0])
    if not messages:
        notes.append("No chat was found. For the next stream, run the live chat recorder cell while you are live.")
    markers = chatmod.clip_markers(messages)
    if markers:
        log(f"    {len(markers)} '!clip' markers found")

    # 5. score
    log("5/6 Scoring every second...")
    series = {
        "chat": signals.chat_series(messages, duration, opts.chat_delay),
        "retention": signals.retention_series(retention, duration),
        "heatmap": signals.heatmap_series(heatmap, duration),
        "transcript": signals.transcript_series(cues, duration),
        "viewers": signals.viewers_series(viewers, duration),
        "markers": signals.marker_series(markers, duration, opts.chat_delay),
    }
    available = [name for name, s in series.items() if s is not None]
    log("    signals used: " + (", ".join(SIGNAL_NAMES[n] for n in available) or "none"))
    try:
        score, used = scoring.combine(series, opts.weights)
    except ValueError as exc:
        raise ClipperError(f"{exc} Notes: " + " | ".join(notes)) from exc
    length = (opts.min_len + opts.max_len) / 2.0
    windows = scoring.top_windows(score, opts.clips + 5, length, opts.min_gap)
    if not windows:
        raise ClipperError("No stand-out moments were found: the signals are flat for this video. "
                           "Try again when retention data is ready, or record the chat next time.")

    candidates = []
    for index, window in enumerate(windows, start=1):
        start, end = scoring.snap_to_cues(window["start"], window["end"], cues, opts.min_len,
                                          opts.max_len, duration)
        parts = scoring.contributions(series, used, window["start"], window["end"])
        top = [SIGNAL_NAMES[n] for n, v in sorted(parts.items(), key=lambda kv: -kv[1]) if v > 0.02][:3]
        text = text_between(cues, start, end)
        candidates.append({
            "id": index, "start": start, "end": end, "length": round(end - start, 1),
            "start_hms": fmt_hms(start), "end_hms": fmt_hms(end),
            "signal_score": round(window["score"], 3), "why": ", ".join(top) or "overall activity",
            "text": text, "chat_sample": chatmod.sample_messages(messages, start, end, opts.chat_delay),
            "link": f"https://youtu.be/{video_id}?t={int(start)}",
        })

    # 6. optional AI titles and re-rank
    log("6/6 Titles" + (f" with {opts.llm_provider}..." if opts.llm_provider not in ("", "none") else "..."))
    ai = llmmod.rerank(candidates, opts.llm_provider, opts.llm_key, opts.llm_model or None, log=log) \
        if opts.llm_provider not in ("", "none") else None
    best_signal = max(c["signal_score"] for c in candidates) or 1.0
    for cand in candidates:
        relative = cand["signal_score"] / best_signal
        verdict = (ai or {}).get(cand["id"])
        if verdict:
            cand["final_score"] = round(0.5 * relative + 0.5 * verdict["score"] / 10.0, 3)
            cand["title"] = verdict["title"] or _fallback_title(cand["text"])
            cand["ai_reason"] = verdict["reason"]
        else:
            cand["final_score"] = round(relative, 3)
            cand["title"] = _fallback_title(cand["text"])
            cand["ai_reason"] = ""
    if ai is None and opts.llm_provider not in ("", "none"):
        notes.append("AI titles were not used this time (see the message above); titles are the first words said.")

    chosen = sorted(candidates, key=lambda c: -c["final_score"])[: opts.clips]
    if len(chosen) < opts.clips:
        notes.append(f"Only {len(chosen)} moments stood out (you asked for {opts.clips}). The rest of the "
                     "video looks flat in the signals that were available.")
    for rank, cand in enumerate(chosen, start=1):
        cand["rank"] = rank
    return {
        "video_id": video_id, "title": details["title"], "duration": duration,
        "signals_used": {n: used[n] for n in used}, "notes": notes, "clips": chosen,
        "counts": {"caption_lines": len(cues), "chat_messages": len(messages), "clip_markers": len(markers),
                   "retention_points": len(retention), "viewer_minutes": len(viewers)},
    }
