"""Step 4: speech-to-text with faster-whisper, only on the candidate windows (fast on CPU)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from .utils import log, require_binary, run

_MODEL_CACHE: dict = {}


def _load_model(size: str, device: str):
    try:
        from faster_whisper import WhisperModel
    except ImportError as e:  # pragma: no cover
        raise RuntimeError("faster-whisper is not installed: pip install faster-whisper") from e
    if device == "auto":
        try:
            import ctranslate2
            device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
        except Exception:
            device = "cpu"
    key = (size, device)
    if key not in _MODEL_CACHE:
        compute = "float16" if device == "cuda" else "int8"
        log.info("Loading Whisper '%s' on %s (%s). First time downloads the model ...", size, device, compute)
        try:
            _MODEL_CACHE[key] = WhisperModel(size, device=device, compute_type=compute)
        except Exception as e:
            if device == "cuda":
                log.warning("GPU Whisper failed (%s); falling back to CPU.", e)
                return _load_model(size, "cpu")
            raise
    return _MODEL_CACHE[key]


def transcribe_window(video: Path, start: float, end: float, workdir: Path, model_size: str = "small",
                      language: Optional[str] = None, device: str = "auto") -> dict:
    """Return {"segments": [{start,end,text}], "words": [{start,end,word}], "language"} with
    times in seconds from the start of the full video. Cached on disk."""
    cache = workdir / "transcripts" / f"{model_size}_{start:.1f}_{end:.1f}.json"
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    cache.parent.mkdir(parents=True, exist_ok=True)
    require_binary("ffmpeg")
    wav = cache.with_suffix(".wav")
    run(["ffmpeg", "-y", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", str(video),
         "-vn", "-ac", "1", "-ar", "16000", str(wav)])
    model = _load_model(model_size, device)
    segments, info = model.transcribe(
        str(wav), language=language or None, word_timestamps=True, vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 500}, beam_size=5,
    )
    segs, words = [], []
    for seg in segments:
        segs.append({"start": round(seg.start + start, 3), "end": round(seg.end + start, 3), "text": seg.text.strip()})
        for w in seg.words or []:
            if w.word.strip():
                words.append({"start": round(w.start + start, 3), "end": round(w.end + start, 3), "word": w.word.strip()})
    result = {"segments": segs, "words": words, "language": info.language}
    cache.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    try:
        wav.unlink()
    except OSError:
        pass
    return result
