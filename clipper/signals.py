"""Step 2: cheap per-second signals over the whole video (chat, heatmap, audio)."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Optional

import numpy as np

from .utils import log, require_binary

HYPE_WORDS = [
    "lol", "lmao", "lmfao", "omg", "wtf", "clip", "clipped", "clip it", "w", "ww", "www", "ez", "gg",
    "no way", "holy", "insane", "bro", "kekw", "lul", "omegalul", "pog", "pogchamp", "poggers",
    "lets go", "let's go", "letsgo", "huge", "crazy", "what", "nooo", "noo", "yes",
]
HYPE_EMOJI = ["😂", "🤣", "💀", "🔥", "😱", "😭", "❗", "‼", ":face_with_tears_of_joy:", ":fire:", ":skull:"]
_HYPE_RE = re.compile(r"(?<![a-z])(" + "|".join(re.escape(w) for w in sorted(HYPE_WORDS, key=len, reverse=True)) + r")(?![a-z])")


def hype_hits(text: str) -> int:
    t = text.lower()
    hits = len(_HYPE_RE.findall(t))
    hits += sum(t.count(e) for e in HYPE_EMOJI)
    hits += len(re.findall(r"[!?]{2,}", t))
    return hits


# ---------------------------------------------------------------- chat
def _runs_text(message: dict) -> str:
    out = []
    for r in (message or {}).get("runs", []):
        if "text" in r:
            out.append(r["text"])
        elif "emoji" in r:
            em = r["emoji"]
            out.append(em.get("emojiId", "") if len(em.get("emojiId", "")) <= 2 else " ".join(em.get("shortcuts", [])[:1]))
    return " ".join(out)


def parse_chat(path: Path) -> list[tuple[float, str, bool]]:
    """Return [(seconds, text, is_paid)] from a yt-dlp live_chat.json (JSON lines)
    or a chat-downloader JSON list."""
    raw = Path(path).read_text(encoding="utf-8", errors="replace").strip()
    msgs: list[tuple[float, str, bool]] = []
    if raw.startswith("["):  # chat-downloader format
        for m in json.loads(raw):
            t = m.get("time_in_seconds")
            if t is None:
                continue
            msgs.append((float(t), m.get("message") or "", m.get("message_type") == "paid_message"))
        return msgs
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        replay = obj.get("replayChatItemAction")
        if not replay:
            continue
        try:
            t = int(replay.get("videoOffsetTimeMsec", 0)) / 1000.0
        except (TypeError, ValueError):
            continue
        for action in replay.get("actions", []):
            item = (action.get("addChatItemAction") or {}).get("item") or {}
            if "liveChatTextMessageRenderer" in item:
                msgs.append((t, _runs_text(item["liveChatTextMessageRenderer"].get("message")), False))
            elif "liveChatPaidMessageRenderer" in item:
                msgs.append((t, _runs_text(item["liveChatPaidMessageRenderer"].get("message")), True))
            elif "liveChatMembershipItemRenderer" in item or "liveChatPaidStickerRenderer" in item:
                msgs.append((t, "", True))
    return msgs


def chat_series(path: Optional[Path], duration: float, delay: float = 8.0) -> Optional[np.ndarray]:
    if not path:
        return None
    msgs = parse_chat(path)
    if len(msgs) < 20:
        log.info("Chat has only %d messages; skipping chat signal.", len(msgs))
        return None
    n = int(np.ceil(duration)) + 1
    s = np.zeros(n)
    for t, text, paid in msgs:
        i = int(t - delay)  # chat reacts after the moment, so shift back
        if 0 <= i < n:
            s[i] += 1.0 + (3.0 if paid else 0.0) + 0.5 * hype_hits(text)
    log.info("Chat: %d messages parsed.", len(msgs))
    return s


# ---------------------------------------------------------------- heatmap
def heatmap_series(heatmap: list, duration: float) -> Optional[np.ndarray]:
    if not heatmap:
        return None
    n = int(np.ceil(duration)) + 1
    mids = np.array([(p["start_time"] + p["end_time"]) / 2 for p in heatmap], dtype=float)
    vals = np.array([p["value"] for p in heatmap], dtype=float)
    order = np.argsort(mids)
    s = np.interp(np.arange(n), mids[order], vals[order])
    log.info("Heatmap: %d points.", len(heatmap))
    return s


# ---------------------------------------------------------------- audio
def audio_series(video: Path, duration: float, sr: int = 16000) -> Optional[np.ndarray]:
    """Loudness in dB per second, computed by streaming PCM from ffmpeg."""
    import subprocess

    require_binary("ffmpeg")
    cmd = ["ffmpeg", "-v", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    n = int(np.ceil(duration)) + 1
    out = np.full(n, np.nan)
    chunk = sr * 2  # one second of int16 mono
    i = 0
    assert proc.stdout is not None
    while i < n:
        buf = proc.stdout.read(chunk)
        if not buf:
            break
        x = np.frombuffer(buf, dtype=np.int16).astype(np.float32) / 32768.0
        rms = float(np.sqrt(np.mean(x * x))) if x.size else 0.0
        out[i] = 20 * np.log10(rms + 1e-6)
        i += 1
    proc.stdout.close()
    proc.wait()
    if i == 0:
        log.info("No audio track found; skipping audio signal.")
        return None
    out[np.isnan(out)] = np.nanmin(out[:i])
    return out


# ---------------------------------------------------------------- normalisation
def rolling_robust_z(s: np.ndarray, window: int = 300, cap: float = 6.0) -> np.ndarray:
    """(x - rolling median) / rolling MAD, clipped to [0, cap] and scaled to 0-1.
    Handles streams whose 'normal' chat speed or volume changes over time."""
    s = np.asarray(s, dtype=float)
    n = len(s)
    if n == 0:
        return s
    w = max(3, min(window, n))
    half = w // 2
    padded = np.pad(s, (half, w - half - 1), mode="edge")
    view = np.lib.stride_tricks.sliding_window_view(padded, w)
    med = np.median(view, axis=1)
    mad = np.median(np.abs(view - med[:, None]), axis=1)
    scale = 1.4826 * mad
    floor = max(1e-6, 0.05 * float(np.std(s)) if np.std(s) > 0 else 1e-6)
    z = (s - med) / np.maximum(scale, floor)
    return np.clip(z, 0, cap) / cap


def smooth(s: np.ndarray, k: int = 5) -> np.ndarray:
    if k <= 1 or len(s) < k:
        return s
    kernel = np.ones(k) / k
    return np.convolve(s, kernel, mode="same")


def minmax(s: np.ndarray) -> np.ndarray:
    lo, hi = float(np.min(s)), float(np.max(s))
    return np.zeros_like(s) if hi - lo < 1e-9 else (s - lo) / (hi - lo)
