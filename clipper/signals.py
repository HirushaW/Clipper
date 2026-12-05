"""Step 2: cheap whole-video signals (chat, heatmap, audio) as per-second series in 0-1."""

from __future__ import annotations

import json
import math
import re
import subprocess
from pathlib import Path

import numpy as np

from .utils import log, require_tool

HYPE_WORDS = [
    "lol", "lmao", "lmfao", "omg", "wtf", "clip", "clip it", "clipped", "w", "ww", "www",
    "ez", "gg", "no way", "holy", "insane", "bro", "kekw", "lul", "omegalul", "pog",
    "pogchamp", "poggers",
]
HYPE_SYMBOLS = ["?!", "😂", "🤣", "💀", "🔥"]
_HYPE_RE = re.compile(
    r"(?<![a-z0-9])(?:" + "|".join(re.escape(w) for w in sorted(HYPE_WORDS, key=len, reverse=True)) + r")(?![a-z0-9])"
)
PAID_RENDERERS = ("liveChatPaidMessageRenderer", "liveChatPaidStickerRenderer")
TEXT_RENDERERS = ("liveChatTextMessageRenderer",) + PAID_RENDERERS + ("liveChatMembershipItemRenderer",)

AUDIO_RATE = 16000
SILENCE_DB = -80.0


def n_seconds(duration: float) -> int:
    return max(1, int(math.ceil(float(duration))))


def hype_hits(text: str) -> int:
    lowered = text.lower()
    return len(_HYPE_RE.findall(lowered)) + sum(lowered.count(sym) for sym in HYPE_SYMBOLS)


def _message_text(renderer: dict) -> str:
    parts = []
    for run in (renderer.get("message") or {}).get("runs", []) or []:
        if "text" in run:
            parts.append(run["text"])
        elif "emoji" in run:
            emoji = run["emoji"]
            shortcuts = emoji.get("shortcuts") or []
            if emoji.get("isCustomEmoji"):
                parts.append(f" {shortcuts[0]} " if shortcuts else "")
            else:
                parts.append(emoji.get("emojiId") or "")
    return "".join(p for p in parts if p)


def iter_chat(path: str | Path):
    """Yield (offset_seconds, text, is_paid) from a yt-dlp live_chat JSON-lines file."""
    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                data = json.loads(line)
            except json.JSONDecodeError:
                continue
            replay = data.get("replayChatItemAction")
            if not isinstance(replay, dict):
                continue
            try:
                offset = float(replay.get("videoOffsetTimeMsec", 0)) / 1000.0
            except (TypeError, ValueError):
                continue
            for action in replay.get("actions", []) or []:
                item = (action.get("addChatItemAction") or {}).get("item") or {}
                for name in TEXT_RENDERERS:
                    if name in item:
                        yield offset, _message_text(item[name]), name in PAID_RENDERERS
                        break


def chat_series(path: str | Path | None, duration: float, chat_delay: float = 8.0) -> np.ndarray | None:
    """Raw chat activity per second, shifted back by chat_delay. None if there is no usable chat."""
    if not path or not Path(path).is_file():
        return None
    size = n_seconds(duration)
    series = np.zeros(size, dtype=np.float64)
    count = 0
    for offset, text, paid in iter_chat(path):
        second = int(math.floor(offset - chat_delay))
        if offset < 0 or second >= size:
            continue
        second = max(0, second)
        series[second] += 1.0 + (3.0 if paid else 0.0) + 0.5 * hype_hits(text)
        count += 1
    if count < 5:
        log.info("Signals: chat file has only %d messages, ignoring chat", count)
        return None
    log.info("Signals: chat parsed, %d messages", count)
    return series


def heatmap_series(heatmap: list | None, duration: float) -> np.ndarray | None:
    """Interpolate YouTube's 'most replayed' points (value 0-1) to every second."""
    if not heatmap:
        return None
    points = []
    for item in heatmap:
        try:
            middle = (float(item["start_time"]) + float(item["end_time"])) / 2.0
            points.append((middle, float(item["value"])))
        except (KeyError, TypeError, ValueError):
            continue
    if len(points) < 2:
        return None
    points.sort()
    xs = np.array([p[0] for p in points])
    ys = np.array([p[1] for p in points])
    seconds = np.arange(n_seconds(duration)) + 0.5
    return np.clip(np.interp(seconds, xs, ys), 0.0, 1.0)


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


def _rolling_median(values: np.ndarray, window: int) -> np.ndarray:
    size = len(values)
    window = max(3, min(window, size if size % 2 else size - 1) | 1)
    if size < 3:
        return np.full(size, float(np.median(values)))
    half = window // 2
    padded = np.pad(values, half, mode="reflect") if size > half else np.pad(values, half, mode="edge")
    view = np.lib.stride_tricks.sliding_window_view(padded, window)
    out = np.empty(size)
    step = 4096
    for start in range(0, size, step):
        out[start: start + step] = np.median(view[start: start + step], axis=1)
    return out


def rolling_robust_z(series: np.ndarray, window: int = 300) -> np.ndarray:
    """z(t) = (s - rolling median) / (1.4826 * rolling MAD + eps), clipped to [0, 6], scaled to 0-1."""
    values = np.asarray(series, dtype=np.float64)
    if len(values) == 0:
        return values
    median = _rolling_median(values, window)
    deviation = np.abs(values - median)
    mad = _rolling_median(deviation, window)
    # eps tied to the overall spread keeps flat stretches (MAD = 0) from exploding
    eps = 0.25 * float(np.std(values)) + 1e-9
    z = (values - median) / (1.4826 * mad + eps)
    return np.clip(z, 0.0, 6.0) / 6.0


def smooth(series: np.ndarray, window: int = 5) -> np.ndarray:
    values = np.asarray(series, dtype=np.float64)
    if len(values) < 2 or window <= 1:
        return values
    window = min(window, len(values))
    kernel = np.ones(window) / window
    half = window // 2
    padded = np.pad(values, (half, window - 1 - half), mode="edge")
    return np.convolve(padded, kernel, mode="valid")


def compute_signals(video: str | Path, info: dict, chat_path: str | Path | None,
                    chat_delay: float = 8.0, window: int = 300) -> dict:
    """Return {'chat','heatmap','audio'} -> normalized 0-1 per-second array, or None if missing."""
    duration = float(info.get("duration") or 0.0)
    signals: dict[str, np.ndarray | None] = {"chat": None, "heatmap": None, "audio": None}

    try:
        chat = chat_series(chat_path, duration, chat_delay)
        if chat is not None:
            signals["chat"] = smooth(rolling_robust_z(chat, window))
        else:
            log.info("Signals: no live chat, its weight is redistributed")
    except Exception as exc:  # a broken signal must never stop the run
        log.warning("Signals: chat failed (%s), continuing without it", exc)

    try:
        heat = heatmap_series(info.get("heatmap"), duration)
        if heat is not None:
            signals["heatmap"] = smooth(heat)
            log.info("Signals: most-replayed heatmap found")
        else:
            log.info("Signals: no heatmap, its weight is redistributed")
    except Exception as exc:
        log.warning("Signals: heatmap failed (%s), continuing without it", exc)

    try:
        log.info("Signals: measuring audio loudness")
        audio = audio_db_series(video, duration)
        if audio is not None:
            signals["audio"] = smooth(rolling_robust_z(audio, window))
    except Exception as exc:
        log.warning("Signals: audio failed (%s), continuing without it", exc)

    return signals
