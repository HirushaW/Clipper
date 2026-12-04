"""Test fixtures. Everything is generated locally with ffmpeg: no internet needed."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


@pytest.fixture(scope="session")
def sample_video(tmp_path_factory) -> Path:
    """90 s, 1280x720, quiet tone with a loud burst at 60-64 s and a face-free test pattern."""
    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg not installed")
    d = tmp_path_factory.mktemp("media")
    out = d / "sample.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-v", "error",
        "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=90",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=90",
        "-filter_complex", "[1:a]volume='if(between(t,60,64),1.0,0.03)':eval=frame[a]",
        "-map", "0:v", "-map", "[a]", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-shortest", str(out),
    ], check=True)
    return out


@pytest.fixture(scope="session")
def sample_music(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("music")
    out = d / "music.mp3"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=220:duration=5",
                    str(out)], check=True)
    return out


def fake_words(start: float, end: float):
    words, t, i = [], start + 0.2, 0
    vocab = ["no", "way", "that", "was", "insane!", "let's", "go", "haha", "what", "a", "play"]
    while t + 0.3 < end:
        words.append({"start": round(t, 2), "end": round(t + 0.3, 2), "word": vocab[i % len(vocab)]})
        t += 0.4
        i += 1
    segs = []
    for j in range(0, len(words), 6):
        chunk = words[j:j + 6]
        segs.append({"start": chunk[0]["start"], "end": chunk[-1]["end"], "text": " ".join(w["word"] for w in chunk)})
    return {"segments": segs, "words": words, "language": "en"}


@pytest.fixture
def no_whisper(monkeypatch):
    """Replace Whisper with fake words so tests run offline and fast."""
    import clipper.pipeline as pl

    monkeypatch.setattr(pl, "transcribe_window", lambda video, a, b, *args, **kw: fake_words(a, b))


def write_chat(path: Path, burst_at: float, duration: int = 600):
    lines = []
    for t in range(0, duration, 3):  # background chat
        lines.append(_chat_line(t, "hello chat"))
    for k in range(80):  # spike
        lines.append(_chat_line(burst_at + k * 0.05, "LMAO no way 😂"))
    lines.append(_chat_line(burst_at + 1, "nice", paid=True))
    path.write_text("\n".join(json.dumps(l) for l in lines), encoding="utf-8")


def _chat_line(t, text, paid=False):
    kind = "liveChatPaidMessageRenderer" if paid else "liveChatTextMessageRenderer"
    return {"replayChatItemAction": {"actions": [{"addChatItemAction": {"item": {
        kind: {"message": {"runs": [{"text": text}]}}}}}], "videoOffsetTimeMsec": str(int(t * 1000))}}
