"""Step 3/6: combine signals into one score, pick candidate windows, snap to sentences."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from .signals import hype_hits, minmax, rolling_robust_z, smooth


@dataclass
class Candidate:
    start: float
    end: float
    score: float
    contributions: dict = field(default_factory=dict)
    text: str = ""
    words: list = field(default_factory=list)
    segments: list = field(default_factory=list)
    title: str = ""
    reason: str = ""
    llm_score: Optional[float] = None

    @property
    def length(self) -> float:
        return self.end - self.start


def normalise_signals(raw: dict) -> dict:
    """raw: name -> per-second array or None. Returns name -> 0..1 array (only available ones)."""
    out = {}
    for name, s in raw.items():
        if s is None:
            continue
        s = np.asarray(s, dtype=float)
        if name in ("chat", "audio"):
            s = rolling_robust_z(s)
        else:
            s = minmax(s)
        out[name] = smooth(s, 5)
    return out


def combine(signals: dict, weights: dict) -> tuple[np.ndarray, dict]:
    """Weighted average of available signals; missing ones give their weight to the rest."""
    usable = {k: v for k, v in signals.items() if weights.get(k, 0) > 0}
    if not usable:
        raise RuntimeError("No usable signals (no audio, chat or heatmap). Is the video file valid?")
    n = max(len(v) for v in usable.values())
    total_w = sum(weights[k] for k in usable)
    score = np.zeros(n)
    eff = {}
    for k, v in usable.items():
        w = weights[k] / total_w
        eff[k] = w
        vv = np.zeros(n)
        vv[: len(v)] = v[:n]
        score += w * vv
    return score, eff


def _window_values(score: np.ndarray, L: int) -> np.ndarray:
    """Value of a window starting at each second: mean level + emphasis on a peak in the
    back half (moments usually build up, then pay off)."""
    n = len(score)
    if n <= L:
        return np.array([score.mean() + 0.5 * score.max()])
    csum = np.concatenate([[0.0], np.cumsum(score)])
    means = (csum[L:] - csum[:-L]) / L  # length n-L+1
    a, b = int(0.3 * L), max(int(0.9 * L), int(0.3 * L) + 1)
    view = np.lib.stride_tricks.sliding_window_view(score, L)
    peaks = view[:, a:b].max(axis=1)
    return means + 0.5 * peaks


def pick_windows(score: np.ndarray, duration: float, min_len: float, max_len: float, k: int,
                 signals: Optional[dict] = None) -> list[Candidate]:
    """Greedy best-window search with non-maximum suppression (no overlaps)."""
    duration = float(duration)
    if duration <= min_len:
        return [Candidate(0.0, duration, float(score.mean()) if len(score) else 0.0)]
    L = int(round(min((min_len + max_len) / 2, duration)))
    vals = _window_values(score[: int(duration) + 1], L)
    vals = vals[: max(1, int(duration - L) + 1)]
    taken = np.zeros(len(vals), dtype=bool)
    out: list[Candidate] = []
    while len(out) < k and not taken.all():
        masked = np.where(taken, -np.inf, vals)
        s = int(np.argmax(masked))
        if not np.isfinite(masked[s]):
            break
        lo, hi = max(0, s - L + 1), min(len(vals), s + L)
        taken[lo:hi] = True
        contrib = {}
        if signals:
            for name, sig in signals.items():
                contrib[name] = round(float(np.mean(sig[s: s + L])) if len(sig) > s else 0.0, 4)
        out.append(Candidate(float(s), float(min(s + L, duration)), float(masked[s]), contrib))
    return out


# ---------------------------------------------------------------- transcript-based tweaks
_LAUGH = re.compile(r"\b(ha(ha)+|he(he)+|lol|lmao)\b|\[(laughter|laughs|laughing)\]", re.I)


def text_score(text: str, seconds: float) -> float:
    """0..1 score from what is said: laughter, exclamations, hype words, questions."""
    if not text.strip() or seconds <= 0:
        return 0.0
    words = max(1, len(text.split()))
    hits = 2 * len(_LAUGH.findall(text)) + text.count("!") + 0.5 * text.count("?") + hype_hits(text)
    density = words / seconds  # fast talking usually means excitement
    return float(min(1.0, 0.15 * hits + 0.1 * max(0.0, density - 2.0)))


def snap_to_sentences(c: Candidate, segments: list, min_len: float, max_len: float, duration: float) -> None:
    """Move start/end to sentence (segment) boundaries if the length stays within limits."""
    if not segments:
        c.start = max(0.0, c.start - 0.3)
        return
    starts = [s["start"] for s in segments]
    ends = [s["end"] for s in segments]
    s_opts = [x for x in starts if c.start - 6 <= x <= c.start + 3] or [c.start]
    e_opts = [x for x in ends if c.end - 3 <= x <= c.end + 6] or [c.end]
    best = None
    for s in sorted(s_opts, key=lambda x: abs(x - c.start)):
        for e in sorted(e_opts, key=lambda x: abs(x - c.end)):
            if min_len <= e - s <= max_len:
                best = (s, e)
                break
        if best:
            break
    if best:
        c.start, c.end = best
    c.start = max(0.0, c.start - 0.3)
    c.end = min(duration, c.end + 0.4)
    if c.end - c.start > max_len:
        c.end = c.start + max_len
