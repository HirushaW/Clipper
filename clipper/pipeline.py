"""Orchestrates all steps, with caching in the job folder and the clips.json report."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Callable

import numpy as np

from . import llm, scoring
from .captions import write_captions
from .config import Settings
from .ingest import ingest
from .render import render_clip, seam_position
from .signals import compute_signals
from .transcribe import safe_transcribe
from .utils import ffprobe, fmt_time, log, write_json

PAD = 5.0
Progress = Callable[[float, str], None]


def _load_or_compute_signals(job: dict, settings: Settings) -> dict:
    workdir = Path(job["workdir"])
    cache = workdir / f"signals_delay{int(round(settings.chat_delay * 10))}.npz"
    names = ("chat", "heatmap", "audio")
    if cache.exists():
        try:
            data = np.load(cache)
            log.info("Signals: using cached signals")
            return {name: (data[name] if name in data.files else None) for name in names}
        except Exception:
            log.info("Signals: cache unreadable, recomputing")
    signals = compute_signals(job["video"], job["info"], job["chat"], settings.chat_delay)
    np.savez_compressed(cache, **{k: v for k, v in signals.items() if v is not None})
    return signals


def _heuristic_title(text: str, fallback: str) -> str:
    text = " ".join((text or "").split())
    if not text:
        return fallback
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.strip()) >= 12]
    title = sentences[0] if sentences else text
    if len(title) > 60:
        title = title[:57].rsplit(" ", 1)[0] + "..."
    return title


def _clean_old_clips(workdir: Path) -> None:
    for pattern in ("clip_*.mp4", "clip_*.ass", "clip_*.srt"):
        for path in workdir.glob(pattern):
            try:
                path.unlink()
            except OSError:
                pass


def run_pipeline(settings: Settings, progress: Progress | None = None) -> dict:
    """Run everything. Returns {'workdir', 'report', 'clips': [...]}."""

    def step(fraction: float, message: str) -> None:
        log.info(message)
        if progress:
            try:
                progress(fraction, message)
            except Exception:
                pass

    # 1. ingest
    step(0.02, "Step 1/7: getting the video")
    job = ingest(settings.source, settings)
    workdir, video, info = Path(job["workdir"]), job["video"], job["info"]
    duration = float(info["duration"])
    probe = ffprobe(video)
    src_w, src_h = probe["width"], probe["height"]
    if not probe["has_video"] or src_w <= 0 or src_h <= 0:
        raise RuntimeError("The source has no usable video stream")

    min_len, max_len = settings.min_len, settings.max_len
    if duration < min_len:
        log.info("The video (%.1f s) is shorter than the minimum clip length, using the whole video", duration)
        min_len = max_len = duration

    # 2. signals
    step(0.15, "Step 2/7: reading chat, heatmap and audio signals")
    signals = _load_or_compute_signals(job, settings)

    # 3. heuristic score and candidate windows
    step(0.30, "Step 3/7: scoring every second and picking candidate moments")
    usable = [name for name in ("chat", "heatmap", "audio")
              if signals.get(name) is not None and settings.weights.get(name, 0) > 0]
    if not usable:
        # e.g. a silent local file with no chat or heatmap: spread the clips evenly
        log.warning("Scoring: no usable chat, heatmap or audio signal, so clips are spread evenly")
        size = max(1, int(np.ceil(duration)))
        even_spread = np.zeros(size)
        for k in range(1, settings.clips + 1):
            even_spread[min(size - 1, int(size * k / (settings.clips + 1)))] = 1.0
        score, used = scoring.combine({"even": even_spread}, {"even": 1.0})
    else:
        score, used = scoring.combine(signals, settings.weights)
    log.info("Scoring: signals used %s", ", ".join(f"{k}={v:.2f}" for k, v in used.items()))
    windows = scoring.top_windows(score, settings.clips * 3, min_len, max_len)
    if not windows:
        raise RuntimeError("No candidate moments were found")

    # 4 + 5. transcribe candidates, text score
    need_text = settings.captions or settings.llm != "none" or settings.weights.get("text", 0) > 0
    candidates = []
    for index, window in enumerate(windows):
        transcript = {"segments": [], "words": [], "language": None}
        if need_text:
            step(0.32 + 0.38 * index / len(windows),
                 f"Step 4/7: transcribing candidate {index + 1} of {len(windows)}")
            transcript = safe_transcribe(
                video, max(0.0, window["start"] - PAD), min(duration, window["end"] + PAD),
                workdir, settings.whisper_model, settings.language, settings.device,
            )
        words = transcript["words"]
        text_value = scoring.text_score(words, window["start"], window["end"]) if words else None
        parts = scoring.contributions(signals, used, window["start"], window["end"])
        heuristic = scoring.final_heuristic(window["heuristic"], used, settings.weights, text_value)
        if text_value is not None and settings.weights.get("text", 0) > 0:
            base = sum(settings.weights.get(name, 1.0) for name in used)
            total = base + settings.weights["text"]
            parts = {name: value * base / total for name, value in parts.items()}
            parts["text"] = settings.weights["text"] * text_value / total
        candidates.append({
            "id": index + 1,
            "start": window["start"],
            "end": window["end"],
            "peak": window["peak"],
            "heuristic": heuristic,
            "contributions": parts,
            "transcript": transcript,
            "text": " ".join(
                w["word"] for w in words if window["start"] <= w["start"] < window["end"]
            ),
        })

    # 5b. optional LLM re-rank
    top = max(c["heuristic"] for c in candidates) or 1.0
    for cand in candidates:
        cand["score"] = cand["heuristic"]
        cand["llm_score"] = None
        cand["title"] = None
        cand["reason"] = None
    if settings.llm != "none":
        step(0.72, "Step 5/7: asking the LLM to re-rank (optional)")
        ranked = llm.rerank(candidates, settings.llm, settings.llm_model)
        if ranked:
            for cand in candidates:
                extra = ranked.get(cand["id"])
                if not extra:
                    cand["score"] = 0.6 * (cand["heuristic"] / top)
                    continue
                cand["llm_score"] = extra["score"]
                cand["title"] = extra["title"] or None
                cand["reason"] = extra["reason"] or None
                cand["score"] = 0.6 * (cand["heuristic"] / top) + 0.4 * extra["score"] / 10.0

    # 6. select and snap
    step(0.75, "Step 6/7: choosing the final clips")
    chosen = sorted(candidates, key=lambda c: c["score"], reverse=True)[: settings.clips]
    if len(chosen) < settings.clips:
        log.info("Only %d non-overlapping clips fit in this video (asked for %d)", len(chosen), settings.clips)

    # 7. render
    _clean_old_clips(workdir)
    out_w, out_h = settings.output_size
    seam_y = seam_position(settings)
    base_title = str(info.get("title") or "Clip")
    clips = []
    for number, cand in enumerate(chosen, 1):
        step(0.76 + 0.22 * (number - 1) / len(chosen), f"Step 7/7: rendering clip {number} of {len(chosen)}")
        start, end = scoring.snap_boundaries(
            cand["start"], cand["end"], cand["transcript"]["segments"], min_len, max_len, duration,
        )
        name = f"clip_{number:02d}"
        ass_name, srt_name = None, None
        words = cand["transcript"]["words"]
        if settings.captions and words:
            events = write_captions(
                words, start, end, workdir / f"{name}.ass", workdir / f"{name}.srt", out_w, out_h,
                size=settings.caption_size, color=settings.caption_color,
                highlight=settings.caption_highlight, position=settings.caption_pos, seam_y=seam_y,
            )
            if events:
                ass_name, srt_name = f"{name}.ass", f"{name}.srt"
        elif settings.captions:
            log.info("Clip %d: no speech found, rendering without captions", number)

        try:
            render_clip(video, start, end, workdir / f"{name}.mp4", settings, src_w, src_h,
                        probe["has_audio"], ass_name)
        except RuntimeError as exc:
            if not ass_name:
                raise
            log.warning("Clip %d: caption burn-in failed (%s). Rendering without captions.", number, exc)
            ass_name = None
            render_clip(video, start, end, workdir / f"{name}.mp4", settings, src_w, src_h,
                        probe["has_audio"], None)

        text = " ".join(w["word"] for w in words if start <= w["start"] < end)
        title = cand["title"] or _heuristic_title(text, f"{base_title} (clip {number})")
        reason = cand["reason"]
        if not reason:
            strongest = max(cand["contributions"].items(), key=lambda kv: kv[1])[0] if cand["contributions"] else "none (clips spread evenly)"
            reason = f"Strongest signal: {strongest}. Peak near {fmt_time(cand['peak'])[:8]}."
        clips.append({
            "file": f"{name}.mp4",
            "path": str(workdir / f"{name}.mp4"),
            "srt": srt_name,
            "captions_burned_in": bool(ass_name),
            "title": title,
            "reason": reason,
            "start": start,
            "end": end,
            "start_text": fmt_time(start),
            "end_text": fmt_time(end),
            "duration": round(end - start, 3),
            "score": round(float(cand["score"]), 4),
            "heuristic_score": round(float(cand["heuristic"]), 4),
            "llm_score": cand["llm_score"],
            "contributions": {k: round(float(v), 4) for k, v in cand["contributions"].items()},
            "transcript": text,
        })

    report = {
        "source": settings.source,
        "video_id": info.get("id"),
        "video_title": info.get("title"),
        "video_duration": duration,
        "signals_used": {k: round(v, 4) for k, v in used.items()},
        "signals_missing": [name for name in ("chat", "heatmap", "audio") if signals.get(name) is None],
        "settings": {k: v for k, v in settings.to_dict().items() if k not in ("cookies", "cookies_from_browser")},
        "clips": clips,
    }
    report_path = workdir / "clips.json"
    write_json(report_path, report)
    step(1.0, f"Done. {len(clips)} clips saved in {workdir}")
    return {"workdir": str(workdir), "report": str(report_path), "clips": clips}
