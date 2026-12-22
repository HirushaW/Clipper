"""Step 4: transcribe only the candidate windows with faster-whisper (word timestamps)."""

from __future__ import annotations

import hashlib
from pathlib import Path

from .utils import log, read_json, require_tool, run, write_json

_MODELS: dict = {}
_UNAVAILABLE: dict = {}  # (size, device) -> reason, so a failed model start is reported only once
EMPTY = {"segments": [], "words": [], "language": None}
_LAST_ERROR: dict = {}


def load_model(size: str, device: str = "auto"):
    key = (size, device)
    if key in _MODELS:
        return _MODELS[key]
    from faster_whisper import WhisperModel  # imported late: it is slow to import

    log.info("Transcribe: loading Whisper model '%s' (first run downloads it)", size)
    try:
        model = WhisperModel(size, device=device, compute_type="int8")
    except Exception as exc:
        if device == "cpu":
            raise
        log.warning("Transcribe: model start with device '%s' failed (%s), trying CPU", device, exc)
        model = WhisperModel(size, device="cpu", compute_type="int8")
    _MODELS[key] = model
    return model


def extract_wav(video: str | Path, start: float, end: float, wav_path: str | Path) -> None:
    run([
        require_tool("ffmpeg"), "-y", "-v", "error", "-nostdin",
        "-ss", f"{start:.3f}", "-i", str(video), "-t", f"{end - start:.3f}",
        "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav_path),
    ])


def load_samples(video: str | Path, start: float, end: float):
    """The window's audio as a mono 16 kHz float32 array, decoded by ffmpeg.

    faster-whisper normally decodes files with PyAV, and its newest releases stop working with some
    faster-whisper versions ("open() got an unexpected keyword argument 'metadata_errors'"). Handing the
    model an array skips PyAV completely.
    """
    import numpy as np

    proc = run_bytes([
        require_tool("ffmpeg"), "-v", "error", "-nostdin",
        "-ss", f"{start:.3f}", "-i", str(video), "-t", f"{max(0.1, end - start):.3f}",
        "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-",
    ])
    return np.frombuffer(proc, dtype="<i2").astype(np.float32) / 32768.0


def run_bytes(cmd: list[str]) -> bytes:
    import subprocess

    done = subprocess.run(cmd, capture_output=True)
    if done.returncode != 0:
        raise RuntimeError(done.stderr.decode("utf-8", "replace").strip()[-400:] or "ffmpeg failed")
    return done.stdout


def last_error() -> str | None:
    """Why speech-to-text last failed, or None. The website shows this instead of silently skipping captions."""
    return _LAST_ERROR.get("reason")


def transcribe_window(video: str | Path, start: float, end: float, workdir: str | Path,
                      model_size: str = "small", language: str | None = None,
                      device: str = "auto") -> dict:
    """Return {'segments': [...], 'words': [...], 'language'} with times on the full-video clock."""
    workdir = Path(workdir)
    media = Path(video)
    try:
        stat = media.stat()
        tag = hashlib.sha1(f"{media.name}|{stat.st_size}|{int(stat.st_mtime)}".encode()).hexdigest()[:8]
    except OSError:
        tag = "nofile"
    cache = workdir / f"transcript_{tag}_{int(round(start * 10))}_{int(round(end * 10))}_{model_size}_{language or 'auto'}.json"
    if cache.exists():
        return read_json(cache)

    model = load_model(model_size, device)
    samples = load_samples(video, start, end)
    if samples.size < 1600:
        return dict(EMPTY)

    def _run(active_model):
        segments, info = active_model.transcribe(
            samples, language=language, word_timestamps=True, vad_filter=True, beam_size=5,
        )
        return list(segments), info

    try:
        segments, info = _run(model)
    except Exception as exc:
        if device == "cpu":
            raise
        # typical cause: CUDA / cuDNN libraries missing or mismatched
        log.warning("Transcribe: GPU run failed (%s), retrying on CPU", exc)
        _MODELS.pop((model_size, device), None)
        model = load_model(model_size, "cpu")
        _MODELS[(model_size, device)] = model
        segments, info = _run(model)

    result = {"segments": [], "words": [], "language": getattr(info, "language", None)}
    for segment in segments:
        text = (segment.text or "").strip()
        if not text:
            continue
        result["segments"].append({
            "start": round(segment.start + start, 3),
            "end": round(segment.end + start, 3),
            "text": text,
        })
        for word in segment.words or []:
            token = (word.word or "").strip()
            if not token:
                continue
            result["words"].append({
                "start": round(word.start + start, 3),
                "end": round(max(word.end, word.start + 0.02) + start, 3),
                "word": token,
            })
    write_json(cache, result)
    return result


def safe_transcribe(video, start, end, workdir, model_size="small", language=None, device="auto") -> dict:
    """Never raises: on any failure the clip is still made, only without captions and text score."""
    key = (model_size, device)
    if key in _UNAVAILABLE:
        return dict(EMPTY)
    try:
        if key not in _MODELS:
            try:
                load_model(model_size, device)
            except ImportError:
                _UNAVAILABLE[key] = "not installed"
                _LAST_ERROR["reason"] = "faster-whisper is not installed on the laptop"
                log.warning("Transcribe: faster-whisper is not installed, so there will be no captions "
                            "(pip install faster-whisper)")
                return dict(EMPTY)
            except Exception as exc:
                _UNAVAILABLE[key] = str(exc)
                _LAST_ERROR["reason"] = f"the speech model could not start: {str(exc)[:200]}"
                log.warning("Transcribe: the Whisper model '%s' could not be loaded (%s). "
                            "Continuing without captions and text score.", model_size, exc)
                return dict(EMPTY)
        return transcribe_window(video, start, end, workdir, model_size, language, device)
    except Exception as exc:
        log.warning("Transcribe: failed (%s), continuing without transcript for this window", exc)
        _LAST_ERROR["reason"] = str(exc)[:300]
    return dict(EMPTY)
