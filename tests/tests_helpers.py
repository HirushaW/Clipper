"""Helpers shared by the tests."""

import json
import subprocess
from pathlib import Path


def chat_line(offset_seconds: float, text: str, paid: bool = False) -> str:
    renderer = "liveChatPaidMessageRenderer" if paid else "liveChatTextMessageRenderer"
    return json.dumps({
        "replayChatItemAction": {
            "videoOffsetTimeMsec": str(int(offset_seconds * 1000)),
            "actions": [{"addChatItemAction": {"item": {renderer: {"message": {"runs": [{"text": text}]}}}}}],
        }
    })


def probe(path: Path) -> dict:
    out = subprocess.run([
        "ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path),
    ], check=True, capture_output=True).stdout
    data = json.loads(out)
    video = next(s for s in data["streams"] if s["codec_type"] == "video")
    return {
        "width": video["width"],
        "height": video["height"],
        "duration": float(data["format"]["duration"]),
        "has_audio": any(s["codec_type"] == "audio" for s in data["streams"]),
    }
