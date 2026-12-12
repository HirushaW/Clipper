"""Shared fixtures. The sample video is built with ffmpeg, so the tests need no internet."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
DATA = Path(__file__).resolve().parent / "data"


def make_sample(path: Path, seconds: int = 40) -> Path:
    """1280x720 test pattern, quiet 440 Hz tone with a loud burst from 30 s to 35 s."""
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([
        "ffmpeg", "-y", "-v", "error",
        "-f", "lavfi", "-i", f"testsrc2=size=1280x720:rate=30:duration={seconds}",
        "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=44100:duration={seconds}",
        "-af", "volume='if(between(t,30,35),0.9,0.02)':eval=frame",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-shortest", str(path),
    ], check=True)
    return path


@pytest.fixture(scope="session")
def sample_video() -> Path:
    path = DATA / "sample.mp4"
    if not path.exists():
        make_sample(path)
    return path


@pytest.fixture(scope="session")
def music_file() -> Path:
    path = DATA / "music.mp3"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([
            "ffmpeg", "-y", "-v", "error", "-f", "lavfi",
            "-i", "sine=frequency=220:sample_rate=44100:duration=4", str(path),
        ], check=True)
    return path


import pytest as _pytest


@_pytest.fixture(autouse=True)
def _isolated_youtube_block(tmp_path, monkeypatch):
    """Tests must never read or write the real 'YouTube is limiting this laptop' pause file."""
    from clipper import probe
    monkeypatch.setattr(probe, "BLOCK_FILE", tmp_path / "youtube_block.json")
