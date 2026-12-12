"""Combine signals, pick the best non-overlapping windows, snap them to caption boundaries."""

from __future__ import annotations

import numpy as np

DEFAULT_WEIGHTS = {
    "chat": 0.40,       # chat activity and reactions
    "retention": 0.30,  # your audience-retention bumps (Analytics API)
    "heatmap": 0.30,    # public "most replayed" (only used when retention is missing)
    "transcript": 0.20, # laughter / hype words in the auto-captions
    "viewers": 0.10,    # live viewer jumps
    "markers": 0.50,    # "!clip" commands typed in chat
}
LEAD_IN = 0.5  # start a little before the first word


def combine(signals: dict, weights: dict | None = None) -> tuple[np.ndarray, dict]:
    """Weighted average of the available signals. Returns (score per second, used weights)."""
    weights = dict(DEFAULT_WEIGHTS if weights is None else weights)
    available = {name: np.asarray(s, dtype=np.float64) for name, s in signals.items()
                 if s is not None and len(s) and weights.get(name, 0) > 0}
    if "retention" in available and "heatmap" in available:
        available.pop("heatmap")  # same idea twice; your own retention data is better
    if not available:
        raise ValueError("No signal is available for this video (no chat, captions, retention or heatmap).")
    size = max(len(s) for s in available.values())
    total = sum(weights[name] for name in available)
    score = np.zeros(size)
    for name, series in available.items():
        padded = np.zeros(size)
        padded[: len(series)] = series[:size]
        score += weights[name] * padded
    used = {name: round(weights[name] / total, 3) for name in available}
    return score / total, used


def top_windows(score: np.ndarray, n: int, length: float, min_gap: float = 120.0) -> list[dict]:
    """Greedy: best-scoring window first, then the next best at least `min_gap` s away, etc.

    The peak sits about 60 % into each window, so the clip builds up to the moment.
    """
    score = np.asarray(score, dtype=np.float64)
    total = len(score)
    if total == 0 or n <= 0:
        return []
    length = max(1, min(int(round(length)), total))
    before = int(round(0.6 * length))
    after = length - before
    cumulative = np.concatenate([[0.0], np.cumsum(score)])
    centers = np.arange(total)
    lo = np.clip(centers - before, 0, total)
    hi = np.clip(centers + after, 0, total)
    sums = cumulative[hi] - cumulative[lo]
    fits = (centers - before >= 0) & (centers + after <= total)
    if fits.any():
        sums = np.where(fits, sums, -np.inf)

    gap = max(int(round(min_gap)), length)
    blocked = np.zeros(total, dtype=bool)
    windows = []
    while len(windows) < n:
        candidates = np.where(blocked, -np.inf, sums)
        best = int(np.argmax(candidates))
        if not np.isfinite(candidates[best]) or candidates[best] <= 0:
            break
        start, end = int(lo[best]), int(hi[best])
        windows.append({"start": float(start), "end": float(end), "peak": float(best),
                        "score": float(sums[best] / max(1, end - start))})
        blocked[max(0, best - gap): min(total, best + gap + 1)] = True
    return windows


def contributions(signals: dict, used: dict, start: float, end: float) -> dict:
    """How much each signal added inside the window (the values add up to the window score)."""
    out = {}
    a, b = int(start), max(int(start) + 1, int(round(end)))
    for name, weight in used.items():
        series = signals.get(name)
        if series is None:
            continue
        part = np.asarray(series)[a:b]
        out[name] = round(float(weight * part.mean()), 3) if len(part) else 0.0
    return out


def snap_to_cues(start: float, end: float, cues: list[dict], min_len: float, max_len: float,
                 duration: float) -> tuple[float, float]:
    """Move start to the beginning of a caption line and end to the end of one, if the
    length stays within [min_len, max_len]. Without captions, keep the window as it is."""
    new_start, new_end = start, end
    if cues:
        starts = [c["start"] for c in cues if c["start"] <= start + 1.0]
        ends = [c["end"] for c in cues if c["end"] >= end - 1.0]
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
    if new_end - new_start < min_len:
        new_end = min(float(duration), new_start + min_len)
        new_start = max(0.0, new_end - min_len)
    return round(new_start, 1), round(new_end, 1)
