"""Make clips from any YouTube link or video file.

1. probe      read title, length, heatmap, chat replay and captions (no video download)
2. signals    chat, most replayed / your retention, what was said, !clip, loudness (audio only)
3. moments    score every second, pick the best windows, optional AI titles
4. cut        download only those minutes, render 9:16 with captions
5. save       hand each finished clip to the saver (Google Drive or a folder)
"""

from __future__ import annotations

import hashlib
import re
import shutil
import textwrap
from pathlib import Path
from typing import Callable

import numpy as np

from . import audio as audiomod
from .captions import write_captions
from .config import Settings
from .media import download_audio, download_section
from .online import chat as chatmod
from .online import llm as llmmod
from .online import scoring, signals
from .online.timeutil import fmt_hms
from .online.transcript import text_between
from .probe import ProbeError, probe
from .render import plan_frame, render_clip, seam_position
from .transcribe import last_error, safe_transcribe
from .utils import ffprobe, log, safe_name, write_json

PAD = 3.0          # seconds downloaded before and after each clip
MAP_BINS = 300     # points per line in the Moment Map
SIGNAL_LABELS = {
    "chat": "chat burst",
    "retention": "viewers rewatched",
    "heatmap": "most replayed",
    "transcript": "what was said",
    "viewers": "live viewers jumped",
    "markers": "!clip in chat",
    "audio": "loud moment",
    "even": "spread evenly",
}

Progress = Callable[[float, str], None]


class Cancelled(RuntimeError):
    pass


def job_folder(source: str, out: str | Path) -> Path:
    digest = hashlib.sha1(source.strip().encode("utf-8")).hexdigest()[:10]
    return Path(out).expanduser().resolve() / f"job_{digest}"


def cue_words(cues: list[dict], start: float, end: float) -> list[dict]:
    """Word timings spread evenly over each caption line (used when Whisper isn't available)."""
    words = []
    for cue in cues:
        if cue["end"] <= start or cue["start"] >= end:
            continue
        tokens = (cue.get("text") or "").split()
        if not tokens:
            continue
        span = max(0.2, cue["end"] - cue["start"]) / len(tokens)
        for index, token in enumerate(tokens):
            word_start = cue["start"] + index * span
            words.append({"start": round(word_start, 3), "end": round(word_start + span, 3), "word": token})
    return words


def fallback_title(text: str, default: str) -> str:
    text = " ".join((text or "").split())
    text = re.sub(r"\[[^\]]*\]", "", text).strip()
    if not text:
        return default
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.strip()) >= 12]
    title = sentences[0] if sentences else text
    if len(title) > 60:
        title = title[:57].rsplit(" ", 1)[0] + "..."
    return title


def moment_map(series: dict, score: np.ndarray, duration: float, bins: int = MAP_BINS) -> dict:
    """Downsample every signal to `bins` points (max per bin), rounded, for the website."""
    def squeeze(values) -> list[float]:
        values = np.asarray(values, dtype=np.float64)
        if len(values) == 0:
            return []
        edges = np.linspace(0, len(values), min(bins, len(values)) + 1).astype(int)
        return [round(float(values[a:b].max()) if b > a else 0.0, 3) for a, b in zip(edges[:-1], edges[1:])]

    lines = {name: squeeze(values) for name, values in series.items() if values is not None}
    return {"duration": round(float(duration), 1), "bins": len(squeeze(score)), "score": squeeze(score),
            "signals": lines}


def video_summary(info: dict) -> dict:
    return {key: info.get(key) for key in ("kind", "id", "url", "title", "channel", "duration", "thumbnail")}


def even_windows(duration: float, n: int, length: float) -> list[dict]:
    length = min(length, duration)
    windows = []
    for k in range(1, n + 1):
        middle = duration * k / (n + 1)
        start = max(0.0, min(duration - length, middle - 0.6 * length))
        windows.append({"start": float(int(start)), "end": float(int(start + length)), "peak": middle, "score": 0.0})
    return windows


def make_clips(settings: Settings, progress: Progress | None = None,
               should_cancel: Callable[[], bool] | None = None,
               saver: Callable[[dict], dict | None] | None = None,
               own_channel: Callable[[dict], dict] | None = None,
               keep_files: bool = False,
               on_event: Callable[[str, dict], None] | None = None) -> dict:
    """Run everything. Returns the report dict (also written to clips.json in the job folder).

    saver(clip) is called for each finished clip and may return extra fields (e.g. Drive links).
    own_channel(probe_info) may return {'retention': rows, 'viewers': rows, 'cues': [...]} for
    videos on the signed-in channel.
    """

    def event(name: str, data: dict) -> None:
        if on_event:
            try:
                on_event(name, data)
            except Exception as exc:
                log.warning("Couldn't report %s: %s", name, exc)

    def step(fraction: float, message: str) -> None:
        log.info(message)
        if should_cancel and should_cancel():
            raise Cancelled("Stopped by you")
        if progress:
            try:
                progress(max(0.0, min(1.0, fraction)), message)
            except Exception:
                pass

    notes: list[str] = []
    workdir = job_folder(settings.source, settings.out)
    workdir.mkdir(parents=True, exist_ok=True)

    # 1. probe
    step(0.02, "Reading the video")
    info = probe(settings.source, settings, workdir)
    duration = float(info["duration"])
    event("video", video_summary(info))
    cues = list(info["cues"])
    messages = list(info["messages"])
    min_len, max_len = settings.min_len, settings.max_len
    if duration < min_len:
        min_len = max_len = duration
        notes.append("The video is shorter than the shortest clip, so the whole video is one clip.")

    extra = {}
    if own_channel:
        try:
            extra = own_channel(info) or {}
        except Exception as exc:
            notes.append(f"Your channel's numbers couldn't be read: {exc}")
    if extra.get("cues") and not cues:
        cues = extra["cues"]

    # 2. signals
    step(0.10, "Finding moments: reading chat, replays and captions")
    markers = chatmod.clip_markers(messages)
    series = {
        "chat": signals.chat_series(messages, duration, settings.chat_delay),
        "heatmap": signals.heatmap_series(info.get("heatmap"), duration),
        "retention": signals.retention_series(extra.get("retention"), duration),
        "transcript": signals.transcript_series(cues, duration),
        "viewers": signals.viewers_series(extra.get("viewers"), duration),
        "markers": signals.marker_series(markers, duration, settings.chat_delay),
        "audio": None,
    }
    audio_file = None
    if settings.use_audio:
        if info["kind"] == "youtube":
            step(0.14, "Finding moments: downloading the sound only")
            audio_file = download_audio(info["url"], settings, workdir)
            if not audio_file:
                notes.append("The sound couldn't be downloaded, so loudness wasn't used.")
        else:
            audio_file = info["media"]
        if audio_file:
            step(0.22, "Finding moments: measuring loudness")
            series["audio"] = audiomod.audio_series(audio_file, duration)

    if info["kind"] == "youtube":
        if info.get("heatmap") is None and series["retention"] is None:
            notes.append("YouTube shows no 'most replayed' graph for this video (it needs enough views).")
        if not messages:
            notes.append("No chat replay on this video.")
        if not cues:
            notes.append("No captions on this video.")

    # 3. moments
    step(0.30, "Finding moments: scoring every second")
    length = (min_len + max_len) / 2.0
    try:
        score, used = scoring.combine(series, settings.weights)
        windows = scoring.top_windows(score, settings.clips + 5, length, settings.min_gap)
    except ValueError:
        score, used, windows = np.zeros(int(np.ceil(duration)) or 1), {}, []
    if not windows:
        notes.append("No signal stood out, so the clips are spread evenly through the video.")
        windows = even_windows(duration, settings.clips, length)
        used = used or {"even": 1.0}

    # speech for candidates when there are no captions (Whisper on the audio only)
    candidate_cues: dict[int, list[dict]] = {}
    need_text = not cues and audio_file and (settings.llm != "none" or settings.captions)
    candidates = []
    for index, window in enumerate(windows, start=1):
        text = text_between(cues, window["start"], window["end"])
        if need_text:
            step(0.32 + 0.18 * index / len(windows), f"Finding moments: listening to moment {index} of {len(windows)}")
            heard = safe_transcribe(audio_file, max(0.0, window["start"] - PAD), min(duration, window["end"] + PAD),
                                    workdir, settings.whisper_model, settings.language, settings.device)
            candidate_cues[index] = heard["segments"]
            text = text_between(heard["segments"], window["start"], window["end"])
        parts = scoring.contributions(series, used, window["start"], window["end"]) if used.keys() - {"even"} else {}
        reasons = [SIGNAL_LABELS.get(n, n) for n, v in sorted(parts.items(), key=lambda kv: -kv[1]) if v > 0.02][:3]
        candidates.append({
            "id": index, "start": window["start"], "end": window["end"], "peak": window["peak"],
            "start_hms": fmt_hms(window["start"]), "end_hms": fmt_hms(window["end"]),
            "signal_score": float(window["score"]), "contributions": parts,
            "reasons": reasons or [SIGNAL_LABELS["even"] if "even" in used else "overall activity"],
            "text": text, "chat_sample": chatmod.sample_messages(messages, window["start"], window["end"], settings.chat_delay),
        })

    ai = None
    if settings.llm != "none":
        step(0.52, f"Writing titles with {settings.llm}")
        ai = llmmod.rerank(candidates, settings.llm, settings.llm_key or "", settings.llm_model,
                           log=lambda message: log.info("%s", message))
        if ai is None:
            notes.append("AI titles weren't available this time, so titles are the first words said.")
    best = max(c["signal_score"] for c in candidates) or 1.0
    for cand in candidates:
        relative = cand["signal_score"] / best
        verdict = (ai or {}).get(cand["id"])
        cand["score"] = round(0.5 * relative + 0.5 * verdict["score"] / 10.0, 3) if verdict else round(relative, 3)
        cand["title"] = (verdict or {}).get("title") or None
        cand["ai_reason"] = (verdict or {}).get("reason") or ""
    chosen = sorted(candidates, key=lambda c: -c["score"])[: settings.clips]
    if len(chosen) < settings.clips:
        notes.append(f"Only {len(chosen)} moments stood out (you asked for {settings.clips}).")
    chosen.sort(key=lambda c: c["start"])
    event("moment_map", {"moment_map": moment_map({k: v for k, v in series.items() if v is not None}, score, duration),
                         "notes": notes,
                         "planned": [{"start": c["start"], "end": c["end"]} for c in chosen]})

    # 4 + 5. cut, render, save
    clips = []
    for number, cand in enumerate(chosen, start=1):
        base = 0.55 + 0.43 * (number - 1) / len(chosen)
        boundary_cues = cues or candidate_cues.get(cand["id"], [])
        start, end = scoring.snap_to_cues(cand["start"], cand["end"], boundary_cues, min_len, max_len, duration)
        label = f"clip {number} of {len(chosen)}"
        clip = cut_clip(info, settings, workdir, number, start, end, boundary_cues, info.get("words") or [],
                        lambda f, m, base=base: step(base + f * 0.43 / len(chosen), m), label, keep_files,
                        title=cand["title"] or None)
        clip.update({
            "title": cand["title"] or fallback_title(cand["text"] or clip.pop("heard", ""),
                                                     numbered_title(info["title"], number)),
            "reasons": cand["reasons"],
            "ai_reason": cand["ai_reason"],
            "score": cand["score"],
            "contributions": cand["contributions"],
            "transcript": (cand["text"] or clip.get("transcript", ""))[:2000],
        })
        clip.pop("heard", None)
        if clip.get("caption_note"):
            notes.append(clip["caption_note"])
        clip.pop("caption_note", None)
        if clip.get("layout_note") and clip["layout_note"] not in notes:
            notes.append(clip["layout_note"])
        clip.pop("layout_note", None)
        if saver:
            step(base + 0.4 / len(chosen), f"Saving {label}")
            clip.update(saver(clip) or {})
        clips.append(clip)

    report = {
        "source": settings.source,
        "video": video_summary(info),
        "signals_used": {name: round(float(weight), 3) for name, weight in used.items()},
        "counts": {"chat_messages": len(messages), "caption_lines": len(cues), "clip_markers": len(markers),
                   "heatmap": bool(info.get("heatmap")), "audio": series["audio"] is not None},
        "notes": notes,
        "moment_map": moment_map({k: v for k, v in series.items() if v is not None}, score, duration),
        "settings": settings.to_dict(),
        "workdir": str(workdir),
        "clips": clips,
    }
    write_json(workdir / "clips.json", report)
    step(1.0, f"Done: {len(clips)} clips")
    if audio_file and info["kind"] == "youtube" and not keep_files:
        Path(audio_file).unlink(missing_ok=True)
    return report


def cut_clip(info: dict, settings: Settings, workdir: Path, number: int, start: float, end: float,
             cues: list[dict], words: list[dict], step: Callable[[float, str], None], label: str = "the clip",
             keep_files: bool = False, title: str | None = None) -> dict:
    """Download [start, end] (YouTube) or use the file, add captions, render. Returns the clip dict."""
    out_w, out_h = settings.output_size
    name = f"clip_{number:02d}"
    duration = float(info["duration"])
    if info["kind"] == "youtube":
        step(0.0, f"Cutting {label}: downloading {fmt_hms(end - start)} of video")
        asked = max(0.0, start - PAD)
        media, offset = download_section(info["url"], asked, min(duration, end + PAD), settings, workdir,
                                         f"part_{number:02d}")
        section_start = asked - offset   # video time at second 0 of the downloaded file
    else:
        section_start, media = 0.0, Path(info["media"])
    local_start, local_end = start - section_start, end - section_start
    probe_info = ffprobe(media)
    local_end = min(local_end, probe_info["duration"] or local_end)
    plan = plan_frame(media, local_start, local_end, settings, probe_info["width"], probe_info["height"],
                      title or info["title"])
    seam_y = plan["caption_y"] if plan else seam_position(settings)
    layout_note = None
    if plan and not plan["cam"]:
        from .faces import unavailable_reason
        why = unavailable_reason()
        layout_note = (f"Clip {number}: no camera on top (the face finder isn't available: {why[:120]}). "
                       "Mark the camera box in More options, or run: pip install mediapipe" if why else
                       f"Clip {number}: no camera found, so the title is on top. "
                       "You can mark the camera box in More options.")

    ass_name = srt_name = None
    heard_text = ""
    caption_note = None
    if settings.captions:
        step(0.25, f"Cutting {label}: captions")
        # 1. YouTube's own word timings  2. Whisper on this minute  3. caption lines spread evenly
        local = [{"start": w["start"] - section_start, "end": w["end"] - section_start, "word": w["word"]}
                 for w in words if start - 1 <= w["start"] < end + 1]
        if not local:
            heard = safe_transcribe(media, max(0.0, local_start - 1.0), local_end + 1.0, workdir,
                                    settings.whisper_model, settings.language, settings.device)
            local = heard["words"]
        if not local:
            shifted = [{"start": c["start"] - section_start, "end": c["end"] - section_start, "text": c["text"]}
                       for c in cues]
            local = cue_words(shifted, local_start, local_end)
        if local:
            events = write_captions(local, local_start, local_end, workdir / f"{name}.ass", workdir / f"{name}.srt",
                                    out_w, out_h, size=settings.caption_size, color=settings.caption_color,
                                    highlight=settings.caption_highlight, position=settings.caption_pos, seam_y=seam_y,
                                    title=(plan or {}).get("title") if plan and not plan["cam"] else None,
                                    title_y=(plan or {}).get("title_y"))
            if events:
                ass_name, srt_name = f"{name}.ass", f"{name}.srt"
            heard_text = " ".join(w["word"] for w in local if local_start <= w["start"] < local_end)
        else:
            reason = last_error()
            caption_note = (f"Clip {number}: no captions, because {reason}." if reason
                            else f"Clip {number}: no captions, because no speech was found in it.")

    top_title = (plan or {}).get("title") if plan and not plan["cam"] else None
    if not ass_name and top_title:
        # no camera on top: the title fills the space, even when captions are off
        write_captions([], local_start, local_end, workdir / f"{name}.ass", workdir / f"{name}.srt", out_w, out_h,
                       title=top_title, title_y=plan["title_y"], seam_y=seam_y)
        ass_name = f"{name}.ass"

    step(0.5, f"Cutting {label}: making the video")
    try:
        render_clip(media, local_start, local_end, workdir / f"{name}.mp4", settings,
                    probe_info["width"], probe_info["height"], probe_info["has_audio"], ass_name, plan)
    except RuntimeError as exc:
        if not ass_name:
            raise
        log.warning("%s: captions failed (%s), making it without captions", label, exc)
        ass_name = None
        render_clip(media, local_start, local_end, workdir / f"{name}.mp4", settings,
                    probe_info["width"], probe_info["height"], probe_info["has_audio"], None, plan)
    if info["kind"] == "youtube" and not keep_files:
        Path(media).unlink(missing_ok=True)
    return {
        "number": number,
        "video_title": info["title"],
        "file": f"{name}.mp4",
        "path": str(workdir / f"{name}.mp4"),
        "srt": str(workdir / srt_name) if srt_name else None,
        "captions_burned_in": bool(ass_name) and settings.captions and caption_note is None,
        "caption_note": caption_note,
        "layout_note": layout_note,
        "start": round(start, 2),
        "end": round(end, 2),
        "duration": round(end - start, 2),
        "transcript": heard_text,
        "heard": heard_text,
        "link": f"https://youtu.be/{info['id']}?t={int(start)}" if info["kind"] == "youtube" else None,
    }


def recut(settings: Settings, start: float, end: float, number: int = 1,
          saver: Callable[[dict], dict | None] | None = None, progress: Progress | None = None,
          title: str | None = None, reasons: list | None = None) -> dict:
    """Make one clip again with new start/end (the 'nudge' buttons on the website)."""
    def step(fraction: float, message: str) -> None:
        log.info(message)
        if progress:
            try:
                progress(max(0.0, min(1.0, fraction)), message)
            except Exception:
                pass

    workdir = job_folder(settings.source + f"#recut{start}-{end}", settings.out)
    workdir.mkdir(parents=True, exist_ok=True)
    step(0.05, "Reading the video")
    info = probe(settings.source, settings, workdir)
    start, end = max(0.0, float(start)), min(float(info["duration"]), float(end))
    if end - start < 1.0:
        raise ProbeError("The new start and end are too close together.")
    clip = cut_clip(info, settings, workdir, number, start, end, info["cues"], info.get("words") or [],
                    lambda f, m: step(0.1 + 0.8 * f, m), "the clip", title=title)
    heard = clip.pop("heard", "")
    clip.pop("caption_note", None)
    clip.pop("layout_note", None)
    clip.update({"title": title or fallback_title(heard, numbered_title(info["title"], number)),
                 "reasons": reasons or ["re-cut by you"], "score": None, "workdir": str(workdir)})
    if saver:
        step(0.95, "Saving the clip")
        clip.update(saver(clip) or {})
    step(1.0, "Done")
    return clip


def numbered_title(video_title: str, number: int, limit: int = 40) -> str:
    """Title for a clip where nobody speaks: the video's title, cut between words, and the clip number."""
    short = textwrap.shorten(video_title, limit, placeholder="") or video_title[:limit]
    return f"{short.rstrip(' -|:,')} (clip {number})"


def clean_job(workdir: str | Path) -> None:
    """Delete a job folder (after its clips are safely in Drive)."""
    shutil.rmtree(workdir, ignore_errors=True)


__all__ = ["make_clips", "recut", "cut_clip", "Cancelled", "ProbeError", "clean_job", "job_folder", "safe_name"]
