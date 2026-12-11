"""Turn every source into a per-second series in the range 0-1 (1 = most interesting).

All functions return None when the source is missing or too thin to trust, so the
scorer can simply leave that signal out and share its weight among the others.
"""

from __future__ import annotations

import math
import re

import numpy as np

HYPE_WORDS = [
    "lol", "lmao", "lmfao", "omg", "wtf", "clip", "clip it", "clipped", "w", "ww", "www",
    "ez", "gg", "no way", "holy", "insane", "bro", "kekw", "lul", "omegalul", "pog",
    "pogchamp", "poggers", "hahaha", "haha", "wow", "let's go", "lets go",
]
HYPE_SYMBOLS = ["?!", "😂", "🤣", "💀", "🔥", "😱", "😭"]
_HYPE_RE = re.compile(
    r"(?<![a-z0-9])(?:" + "|".join(re.escape(w) for w in sorted(HYPE_WORDS, key=len, reverse=True)) + r")(?![a-z0-9])"
)
LAUGH_RE = re.compile(
    r"\[(?:laughter|laughs|laughing|applause|cheering)\]|\((?:laughter|laughs|laughing)\)|\b(?:a*(?:ha){2,}h*)\b",
    re.I,
)

MIN_CHAT_MESSAGES = 20
MIN_CURVE_POINTS = 8


def n_seconds(duration: float) -> int:
    return max(1, int(math.ceil(float(duration))))


def hype_hits(text: str) -> int:
    lowered = (text or "").lower()
    return len(_HYPE_RE.findall(lowered)) + sum(lowered.count(sym) for sym in HYPE_SYMBOLS)


# ---------------------------------------------------------------- normalisation helpers

def _rolling_median(values: np.ndarray, window: int) -> np.ndarray:
    size = len(values)
    if size < 3:
        return np.full(size, float(np.median(values)) if size else 0.0)
    window = max(3, min(window, size if size % 2 else size - 1))
    window |= 1  # odd
    half = window // 2
    padded = np.pad(values, half, mode="reflect" if size > half else "edge")
    view = np.lib.stride_tricks.sliding_window_view(padded, window)
    out = np.empty(size)
    step = 4096
    for start in range(0, size, step):
        out[start: start + step] = np.median(view[start: start + step], axis=1)
    return out


def rolling_robust_z(series: np.ndarray, window: int = 300) -> np.ndarray:
    """(s - rolling median) / (1.4826 * rolling MAD + eps), clipped to [0, 6], scaled to 0-1.

    Comparing each moment with the 5 minutes around it makes a quiet stream and a busy
    stream comparable, and ignores slow changes (like viewers arriving over an hour).
    """
    values = np.asarray(series, dtype=np.float64)
    if len(values) == 0:
        return values
    median = _rolling_median(values, window)
    mad = _rolling_median(np.abs(values - median), window)
    eps = 0.25 * float(np.std(values)) + 1e-9  # keeps flat stretches (MAD = 0) from exploding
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


def excess_series(raw: np.ndarray, smooth_s: int = 5, window: int = 300) -> np.ndarray | None:
    """Graded 0-1 'how far above normal' per second, for counts like chat messages or hype words.

    rate   = counts smoothed over `smooth_s` seconds
    base   = rolling median of the rate over `window` seconds (the normal level around then)
    excess = (rate - base) / (base + overall mean rate)   -> relative jump, works for quiet
             and busy streams and for sparse signals (a z-score saturates there: any single
             hit becomes the maximum, so every moment ties)
    Scaled so the 99th percentile of the positive excess is 1, then clipped to 0-1.
    """
    values = np.asarray(raw, dtype=np.float64)
    if len(values) == 0 or not values.any():
        return None
    rate = smooth(values, smooth_s)
    base = _rolling_median(rate, window)
    excess = np.clip(rate - base, 0.0, None) / (base + float(rate.mean()) + 1e-9)
    positive = excess[excess > 0]
    if len(positive) == 0:
        return None
    top = float(np.percentile(positive, 99))
    if top <= 0:
        return None
    return np.clip(excess / top, 0.0, 1.0)


# ---------------------------------------------------------------- chat

def chat_series(messages: list, duration: float, delay: float = 8.0) -> np.ndarray | None:
    """Chat activity per second, moved back by `delay` (people type after they see it).

    Each message counts 1, a paid message 4, plus 0.5 per hype word or emoji.
    """
    if len(messages) < MIN_CHAT_MESSAGES:
        return None
    size = n_seconds(duration)
    raw = np.zeros(size)
    used = 0
    for offset, text, paid in messages:
        if offset < 0:
            continue
        second = int(math.floor(offset - delay))
        if second >= size:
            continue
        raw[max(0, second)] += 1.0 + (3.0 if paid else 0.0) + 0.5 * hype_hits(text)
        used += 1
    if used < MIN_CHAT_MESSAGES:
        return None
    return excess_series(raw, smooth_s=5)


def marker_series(markers: list[float], duration: float, delay: float = 8.0,
                  lookback: float = 30.0) -> np.ndarray | None:
    """1.0 for the `lookback` seconds before each '!clip' command (moved back by `delay`)."""
    if not markers:
        return None
    size = n_seconds(duration)
    series = np.zeros(size)
    for marker in markers:
        end = marker - delay
        start = end - lookback
        a, b = max(0, int(math.floor(start))), min(size, int(math.ceil(end)))
        if b > a:
            series[a:b] = 1.0
    return series if series.any() else None


# ---------------------------------------------------------------- retention / most replayed

def _bumps(xs: np.ndarray, ys: np.ndarray, duration: float, skip_start: float = 0.03,
           skip_end: float = 0.02) -> np.ndarray | None:
    """Positive bumps of a curve above its local trend, interpolated to every second, 0-1.

    The first and last few percent are ignored: every video loses viewers at the start
    and at the end screen, which says nothing about a good moment.
    """
    if len(xs) < MIN_CURVE_POINTS:
        return None
    order = np.argsort(xs)
    xs, ys = xs[order], ys[order]
    trend = _rolling_median(ys, 7)
    bumps = np.clip(ys - trend, 0.0, None)
    bumps[xs < skip_start * duration] = 0.0
    bumps[xs > (1.0 - skip_end) * duration] = 0.0
    top = float(bumps.max())
    if top <= 0:
        return None
    bumps = bumps / top
    seconds = np.arange(n_seconds(duration)) + 0.5
    return np.clip(np.interp(seconds, xs, bumps, left=0.0, right=0.0), 0.0, 1.0)


def retention_series(rows: list | None, duration: float) -> np.ndarray | None:
    """YouTube Analytics audience retention rows [[elapsedVideoTimeRatio, audienceWatchRatio], ...].

    YouTube gives 100 points per video; point r covers the part of the video ending at r.
    A bump above the trend means people rewatched or skipped to that part.
    """
    if not rows or duration <= 0:
        return None
    points = []
    for row in rows:
        try:
            ratio, value = float(row[0]), float(row[1])
        except (TypeError, ValueError, IndexError):
            continue
        points.append(((ratio - 0.005) * duration, value))
    if not points:
        return None
    xs = np.array([p[0] for p in points])
    ys = np.array([p[1] for p in points])
    return _bumps(xs, ys, duration)


def heatmap_series(heatmap: list | None, duration: float) -> np.ndarray | None:
    """yt-dlp 'heatmap' (YouTube's public "most replayed" graph): [{'start_time','end_time','value'}]."""
    if not heatmap or duration <= 0:
        return None
    points = []
    for item in heatmap:
        try:
            middle = (float(item["start_time"]) + float(item["end_time"])) / 2.0
            points.append((middle, float(item["value"])))
        except (KeyError, TypeError, ValueError):
            continue
    if not points:
        return None
    xs = np.array([p[0] for p in points])
    ys = np.array([p[1] for p in points])
    return _bumps(xs, ys, duration)


def viewers_series(rows: list | None, duration: float) -> np.ndarray | None:
    """Live concurrent viewers per minute [[livestreamPosition_minute, peakConcurrentViewers], ...].

    A jump compared with the previous 3 minutes (people joining, a raid) marks the minute.
    """
    if not rows or duration <= 0:
        return None
    points = []
    for row in rows:
        try:
            points.append((float(row[0]), float(row[1])))
        except (TypeError, ValueError, IndexError):
            continue
    if len(points) < 5:
        return None
    points.sort()
    minutes = np.array([p[0] for p in points])
    viewers = np.array([p[1] for p in points])
    jumps = np.zeros(len(viewers))
    for i in range(len(viewers)):
        before = viewers[max(0, i - 3): i]
        if len(before):
            base = float(np.mean(before))
            jumps[i] = max(0.0, viewers[i] - base) / max(base, 1.0)
    top = float(jumps.max())
    if top <= 0.05:  # less than 5 % jump anywhere: not informative
        return None
    jumps = jumps / top
    seconds = np.arange(n_seconds(duration)) + 0.5
    centers = minutes * 60.0 + 30.0
    return np.clip(np.interp(seconds, centers, jumps, left=0.0, right=0.0), 0.0, 1.0)


# ---------------------------------------------------------------- transcript

def transcript_series(cues: list[dict], duration: float) -> np.ndarray | None:
    """Excitement in what was said: laughter tags, hype words, '!' and '?' per second."""
    if not cues:
        return None
    size = n_seconds(duration)
    raw = np.zeros(size)
    for cue in cues:
        text = cue.get("text") or ""
        hits = 2.0 * len(LAUGH_RE.findall(text)) + hype_hits(text) + text.count("!") + 0.5 * text.count("?")
        if hits <= 0:
            continue
        a = max(0, int(math.floor(cue["start"])))
        b = min(size, max(a + 1, int(math.ceil(cue["end"]))))
        if b > a:
            raw[a:b] += hits / (b - a)
    return excess_series(raw, smooth_s=10)
