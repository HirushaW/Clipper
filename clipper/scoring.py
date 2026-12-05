"""Steps 3, 5, 6: combine signals, pick candidate windows, text score, boundary snapping."""

from __future__ import annotations

import re

import numpy as np

from .signals import hype_hits

LAUGH_RE = re.compile(r"\b(?:a*(?:ha){2,}h*|(?:he){2,}|lol|lmao)\b|\[(?:laughter|laughs|laughing)\]|\((?:laughter|laughs|laughing)\)", re.I)
LEAD_IN = 0.3


def combine(signals: dict, weights: dict) -> tuple[np.ndarray, dict]:
    """score(t) = sum(w_i * s_i) / sum(w_i) over available signals. Returns (score, used weights)."""
    available = {
        name: np.asarray(series, dtype=np.float64)
        for name, series in signals.items()
        if series is not None and weights.get(name, 0) > 0
    }
    if not available:
        raise ValueError("No signal is available to score the video")
    size = min(len(series) for series in available.values())
    total = sum(weights[name] for name in available)
    score = np.zeros(size)
    for name, series in available.items():
        score += weights[name] * series[:size]
    used = {name: weights[name] / total for name in available}
    return score / total, used


def top_windows(score: np.ndarray, n: int, min_len: float, max_len: float) -> list[dict]:
    """Greedy non-overlapping windows. The peak sits about 60 % into each window."""
    score = np.asarray(score, dtype=np.float64)
    total = len(score)
    if total == 0 or n <= 0:
        return []
    length = int(round((min_len + max_len) / 2.0))
    length = max(1, min(length, total))
    before = int(round(0.6 * length))
    after = length - before

    cumulative = np.concatenate([[0.0], np.cumsum(score)])
    centers = np.arange(total)
    lo = np.clip(centers - before, 0, total)
    hi = np.clip(centers + after, 0, total)
    window_sum = cumulative[hi] - cumulative[lo]
    # only centers whose window fits fully are allowed, when any exist
    fits = (centers - before >= 0) & (centers + after <= total)
    if fits.any():
        window_sum = np.where(fits, window_sum, -np.inf)

    windows = []
    blocked = np.zeros(total, dtype=bool)
    while len(windows) < n:
        candidates = np.where(blocked, -np.inf, window_sum)
        best = int(np.argmax(candidates))
        if not np.isfinite(candidates[best]):
            break
        start, end = int(lo[best]), int(hi[best])
        windows.append({
            "start": float(start),
            "end": float(end),
            "peak": float(best),
            "heuristic": float(window_sum[best] / max(1, end - start)),
        })
        blocked[max(0, best - length): min(total, best + length + 1)] = True
    return windows


def contributions(signals: dict, used: dict, start: float, end: float) -> dict:
    """Mean weighted contribution of each signal inside a window (they add up to the heuristic)."""
    out = {}
    a, b = int(start), max(int(start) + 1, int(round(end)))
    for name, weight in used.items():
        series = signals.get(name)
        if series is None:
            continue
        part = np.asarray(series)[a:b]
        out[name] = float(weight * part.mean()) if len(part) else 0.0
    return out


def text_score(words: list[dict], start: float, end: float) -> float:
    """0-1 score from laughter, exclamations, hype words and questions spoken in the window."""
    inside = [w for w in words if start <= w.get("start", 0) < end]
    if not inside:
        return 0.0
    text = " ".join(w.get("word", "").strip() for w in inside)
    hits = (
        2.0 * len(LAUGH_RE.findall(text))
        + 1.0 * text.count("!")
        + 0.7 * text.count("?")
        + 1.0 * hype_hits(text)
    )
    seconds = max(1.0, end - start)
    # roughly one hit every 6 seconds counts as a full score
    return float(min(1.0, hits / (seconds / 6.0)))


def final_heuristic(heuristic: float, used: dict, weights: dict, text: float | None) -> float:
    """Add the transcript score to the window score, keeping the weights normalized."""
    w_text = weights.get("text", 0.0)
    if text is None or w_text <= 0:
        return heuristic
    base = sum(weights.get(name, 1.0) for name in used)
    return (heuristic * base + w_text * text) / (base + w_text)


def snap_boundaries(start: float, end: float, segments: list[dict], min_len: float,
                    max_len: float, duration: float) -> tuple[float, float]:
    """Snap start to a sentence start at or before the window start, end to a sentence end after it."""
    new_start, new_end = start, end
    if segments:
        starts = [s["start"] for s in segments if s["start"] <= start + 0.5]
        ends = [s["end"] for s in segments if s["end"] >= end - 0.5]
        cand_start = max(starts) if starts else start
        cand_end = min(ends) if ends else end
        for a, b in ((cand_start, cand_end), (cand_start, end), (start, cand_end)):
            if min_len <= (b - a) + LEAD_IN <= max_len:
                new_start, new_end = a, b
                break
    new_start = max(0.0, new_start - LEAD_IN)
    new_end = min(float(duration), new_end)
    if new_end - new_start > max_len:
        new_end = new_start + max_len
    return round(new_start, 3), round(new_end, 3)
