"""Live chat messages from two sources, as (offset_seconds, text, is_paid) tuples.

1. A yt-dlp chat replay file ('<id>.live_chat.json', one JSON object per line).
2. A file written by our own live recorder (youtube_api.record_live_chat), one JSON object
   per line: {"t": seconds_from_stream_start, "text": "...", "paid": false}.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

PAID_RENDERERS = ("liveChatPaidMessageRenderer", "liveChatPaidStickerRenderer")
TEXT_RENDERERS = ("liveChatTextMessageRenderer",) + PAID_RENDERERS + ("liveChatMembershipItemRenderer",)

# "!clip", "!Clip", "!clip that" ... count as a clip marker
CLIP_COMMAND_RE = re.compile(r"^\s*!clip\b", re.I)


def _renderer_text(renderer: dict) -> str:
    parts = []
    for run in (renderer.get("message") or {}).get("runs", []) or []:
        if "text" in run:
            parts.append(run["text"])
        elif "emoji" in run:
            emoji = run["emoji"] or {}
            shortcuts = emoji.get("shortcuts") or []
            if emoji.get("isCustomEmoji"):
                parts.append(f" {shortcuts[0]} " if shortcuts else "")
            else:
                parts.append(emoji.get("emojiId") or "")
    return "".join(p for p in parts if p)


def _from_ytdlp_line(data: dict):
    replay = data.get("replayChatItemAction")
    if not isinstance(replay, dict):
        return
    try:
        offset = float(replay.get("videoOffsetTimeMsec", 0)) / 1000.0
    except (TypeError, ValueError):
        return
    for action in replay.get("actions", []) or []:
        item = ((action or {}).get("addChatItemAction") or {}).get("item") or {}
        for name in TEXT_RENDERERS:
            if name in item:
                yield offset, _renderer_text(item[name]), name in PAID_RENDERERS
                break


def read_chat(path: str | Path | None) -> list[tuple[float, str, bool]]:
    """Read either file format (detected per line). Missing file or junk lines are skipped."""
    if not path or not Path(path).is_file():
        return []
    messages: list[tuple[float, str, bool]] = []
    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                data = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(data, dict):
                continue
            if "replayChatItemAction" in data:
                messages.extend(_from_ytdlp_line(data))
            elif "t" in data:
                try:
                    offset = float(data["t"])
                except (TypeError, ValueError):
                    continue
                messages.append((offset, str(data.get("text") or ""), bool(data.get("paid"))))
    messages.sort(key=lambda m: m[0])
    return messages


def clip_markers(messages: list[tuple[float, str, bool]]) -> list[float]:
    """Times (seconds) of '!clip' commands in the chat."""
    return [offset for offset, text, _paid in messages if CLIP_COMMAND_RE.match(text or "")]


def sample_messages(messages: list[tuple[float, str, bool]], start: float, end: float,
                    delay: float, limit: int = 12) -> list[str]:
    """Up to `limit` chat lines that react to [start, end) (chat lags the video by `delay`)."""
    out = []
    for offset, text, _paid in messages:
        if start + delay <= offset < end + delay and text.strip() and not CLIP_COMMAND_RE.match(text):
            out.append(text.strip()[:120])
    if len(out) > limit:
        step = len(out) / limit
        out = [out[int(i * step)] for i in range(limit)]
    return out
