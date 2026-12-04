"""Glue: source -> signals -> candidates -> transcripts -> (LLM) -> clips on disk + clips.json."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from . import llm as llm_mod
from .captions import build_ass, build_srt
from .config import Settings
from .ingest import ingest
from .render import render_clip
from .scoring import Candidate, combine, normalise_signals, pick_windows, snap_to_sentences, text_score
from .signals import audio_series, chat_series, heatmap_series
from .transcribe import transcribe_window
from .utils import has_audio, hhmmss, log, video_size

Progress = Optional[Callable[[float, str], None]]


def _p(progress: Progress, frac: float, msg: str) -> None:
    log.info(msg)
    if progress:
        try:
            progress(frac, msg)
        except Exception:
            pass


def _cached_audio(video: Path, duration: float, workdir: Path) -> Optional[np.ndarray]:
    cache = workdir / "signal_audio.npy"
    if cache.exists():
        return np.load(cache)
    s = audio_series(video, duration)
    if s is not None:
        np.save(cache, s)
    return s


def _default_title(c: Candidate) -> str:
    words = c.text.split()
    if len(words) >= 4:
        t = " ".join(words[:9]).strip(" ,.")
        return t[:1].upper() + t[1:] + ("..." if len(words) > 9 else "")
    return f"Moment at {hhmmss(c.start)}"


def find_moments(source, settings: Settings, progress: Progress = None):
    """Analyse only (no rendering). Returns (Source, [Candidate] best-first)."""
    settings.validate()
    _p(progress, 0.02, "Step 1/5: getting the video ...")
    src = ingest(source, settings, progress=lambda f, m: _p(progress, 0.02 + 0.25 * f, m))

    _p(progress, 0.30, "Step 2/5: measuring chat, most-replayed heatmap and audio ...")
    raw = {
        "chat": chat_series(src.chat_file, src.duration, settings.chat_delay),
        "heatmap": heatmap_series(src.heatmap, src.duration),
        "audio": _cached_audio(src.video, src.duration, src.workdir),
    }
    signals = normalise_signals(raw)
    used = [k for k in signals]
    log.info("Signals used: %s", ", ".join(used) or "none")
    weights = {k: v for k, v in settings.weights.items() if k != "text"}
    score, eff = combine(signals, weights)

    k = min(30, max(settings.clips * 3, settings.clips + 2))
    cands = pick_windows(score, src.duration, settings.min_len, settings.max_len, k, signals)
    log.info("Found %d candidate moments.", len(cands))

    _p(progress, 0.40, f"Step 3/5: transcribing {len(cands)} candidate moments (Whisper '{settings.whisper_model}') ...")
    for i, c in enumerate(cands):
        a, b = max(0.0, c.start - 5), min(src.duration, c.end + 5)
        try:
            tr = transcribe_window(src.video, a, b, src.workdir, settings.whisper_model, settings.language,
                                   settings.device)
        except Exception as e:
            log.warning("Transcription failed for %s-%s (%s). Continuing without text.", hhmmss(a), hhmmss(b), e)
            tr = {"segments": [], "words": []}
        c.segments = tr["segments"]
        c.words = tr["words"]
        c.text = " ".join(w["word"] for w in c.words if c.start <= w["start"] <= c.end)
        _p(progress, 0.40 + 0.35 * (i + 1) / len(cands), f"  transcribed {i + 1}/{len(cands)}")

    # add the text signal
    wt_total = sum(settings.weights.get(n, 0) for n in used) + settings.weights.get("text", 0)
    wt = settings.weights.get("text", 0) / wt_total if wt_total > 0 else 0
    for c in cands:
        ts = text_score(c.text, c.length)
        c.contributions["text"] = round(ts, 4)
        c.score = (1 - wt) * c.score + wt * ts
    top = max((c.score for c in cands), default=1.0) or 1.0
    for c in cands:
        c.contributions["heuristic"] = round(c.score / top, 4)

    if settings.llm != "none":
        _p(progress, 0.78, f"Step 4/5: asking the free LLM ({settings.llm}) to rate moments ...")
        if llm_mod.rerank(cands, src.title, settings.llm, settings.llm_model):
            for c in cands:
                h = c.score / top
                c.score = 0.6 * h + 0.4 * ((c.llm_score or 0) / 10) if c.llm_score is not None else 0.6 * h
    else:
        _p(progress, 0.78, "Step 4/5: ranking moments (free heuristic, no LLM) ...")

    cands.sort(key=lambda c: c.score, reverse=True)
    chosen = cands[: settings.clips]
    for c in chosen:
        snap_to_sentences(c, c.segments, settings.min_len, settings.max_len, src.duration)
        c.text = " ".join(w["word"] for w in c.words if c.start <= w["start"] <= c.end)
        if not c.title:
            c.title = _default_title(c)
        if not c.reason:
            top_sig = max(((k, v) for k, v in c.contributions.items() if k in used + ["text"]),
                          key=lambda kv: kv[1], default=("audio", 0))
            c.reason = {"chat": "Chat exploded here", "heatmap": "Viewers replayed this part the most",
                        "audio": "Loud, high-energy moment", "text": "Exciting things being said"}[top_sig[0]]
    return src, chosen


def run(source, settings: Settings, progress: Progress = None) -> dict:
    t0 = time.time()
    src, chosen = find_moments(source, settings, progress)
    clip_dir = src.workdir / f"clips_{settings.aspect.replace(':', 'x')}"
    clip_dir.mkdir(parents=True, exist_ok=True)
    for old in clip_dir.glob("clip_*"):
        old.unlink()

    size = video_size(src.video)
    audio = has_audio(src.video)
    results = []
    for i, c in enumerate(chosen, start=1):
        _p(progress, 0.80 + 0.19 * (i - 1) / max(1, len(chosen)),
           f"Step 5/5: rendering clip {i}/{len(chosen)} ({hhmmss(c.start)}-{hhmmss(c.end)}) ...")
        name = f"clip_{i:02d}"
        ass = None
        if settings.captions and c.words:
            from .layout import video_filter
            _, seam = video_filter(size[0], size[1], settings.output_size, "center", None,
                                   settings.webcam, settings.webcam_height)
            ass = clip_dir / f"{name}.ass"
            n = build_ass(c.words, c.start, c.end, settings.output_size, ass, settings.caption_pos,
                          settings.caption_size, settings.caption_color, settings.highlight_color,
                          settings.words_per_caption, center_y=seam)
            if n == 0:
                ass = None
        if c.segments:
            build_srt(c.segments, c.start, c.end, clip_dir / f"{name}.srt")
        out = render_clip(src.video, c.start, c.end, clip_dir / f"{name}.mp4", settings, ass, size, audio)
        results.append({
            "file": str(out), "rank": i, "start": round(c.start, 2), "end": round(c.end, 2),
            "start_hms": hhmmss(c.start), "length": round(c.length, 1), "score": round(c.score, 4),
            "signals": c.contributions, "llm_score": c.llm_score, "title": c.title, "reason": c.reason,
            "transcript": c.text,
        })
    notes = []
    if not any(c.words for c in chosen):
        notes.append("Speech-to-text did not run (see the log), so there are no captions or transcripts. "
                     "The first run needs internet to download the Whisper model.")
    manifest = {
        "notes": notes,
        "source": str(source), "title": src.title, "duration": src.duration,
        "signals_available": sorted(set(k for r in results for k in r["signals"]) - {"heuristic"}),
        "settings": {k: v for k, v in settings.to_dict().items() if k not in ("cookies_file",)},
        "clips": results, "seconds_taken": round(time.time() - t0, 1),
    }
    (clip_dir / "clips.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False, default=str),
                                         encoding="utf-8")
    _p(progress, 1.0, f"Done: {len(results)} clips in {clip_dir} ({manifest['seconds_taken']} s)")
    manifest["folder"] = str(clip_dir)
    return manifest
