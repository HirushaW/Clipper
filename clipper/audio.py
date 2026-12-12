"""Audio loudness per second (from the video or an audio-only download), as a 0-1 "how much
louder than usual" series. Loud bursts (shouting, laughter, a drop in music) score high."""

from __future__ import annotations

import math
import subprocess
from pathlib import Path

import numpy as np

from .online.signals import n_seconds, rolling_robust_z, smooth
from .utils import log, require_tool

AUDIO_RATE = 16000
SILENCE_DB = -80.0


def audio_db_series(video: str | Path, duration: float) -> np.ndarray | None:
    """RMS loudness per second in dB (mono 16 kHz), decoded by ffmpeg."""
    size = n_seconds(duration)
    cmd = [
        require_tool("ffmpeg"), "-v", "error", "-nostdin", "-i", str(video),
        "-vn", "-ac", "1", "-ar", str(AUDIO_RATE), "-f", "s16le", "-",
    ]
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except OSError as exc:
        log.warning("Signals: could not start ffmpeg for audio (%s)", exc)
        return None
    series = np.full(size, SILENCE_DB, dtype=np.float64)
    block = AUDIO_RATE * 2  # bytes per second
    second, got_any, pending = 0, False, b""
    while True:
        chunk = proc.stdout.read(block * 60)
        if not chunk:
            break
        pending += chunk
        whole = len(pending) // block
        if whole:
            samples = np.frombuffer(pending[: whole * block], dtype="<i2").astype(np.float64)
            samples = samples.reshape(whole, AUDIO_RATE) / 32768.0
            rms = np.sqrt(np.mean(samples * samples, axis=1))
            db = 20.0 * np.log10(np.maximum(rms, 1e-4))
            take = min(whole, size - second)
            if take > 0:
                series[second: second + take] = db[:take]
                got_any = True
            second += whole
            pending = pending[whole * block:]
    proc.stdout.close()
    proc.wait()
    if len(pending) >= block // 4 and second < size:
        tail = np.frombuffer(pending[: len(pending) // 2 * 2], dtype="<i2").astype(np.float64) / 32768.0
        series[second] = 20.0 * math.log10(max(float(np.sqrt(np.mean(tail * tail))), 1e-4))
        got_any = True
    if not got_any:
        log.info("Signals: no audio stream found, ignoring audio")
        return None
    return np.maximum(series, SILENCE_DB)


def audio_series(media: str | Path, duration: float, window: int = 300) -> np.ndarray | None:
    """0-1 per second: how far the loudness jumps above the 5 minutes around it."""
    try:
        db = audio_db_series(media, duration)
    except Exception as exc:  # a broken signal must never stop the run
        log.warning("Audio: loudness failed (%s), continuing without it", exc)
        return None
    if db is None or float(np.ptp(db)) < 1.0:
        return None
    return smooth(rolling_robust_z(db, window))

