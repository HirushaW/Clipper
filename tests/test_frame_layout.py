"""The 'whole video in the middle' layout and the PyAV-free transcription input."""

import subprocess

import numpy as np
import pytest

from clipper import transcribe
from clipper.captions import build_ass, caption_events
from clipper.config import Settings
from clipper.layout import frame_filter, frame_plan
from clipper.render import render_clip
from clipper.utils import require_tool


@pytest.fixture(scope="module")
def source(tmp_path_factory):
    path = tmp_path_factory.mktemp("src") / "src.mp4"
    subprocess.run([require_tool("ffmpeg"), "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30",
                    "-f", "lavfi", "-i", "sine=frequency=300", "-t", "3", "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


def test_plan_keeps_whole_frame_and_splits_space():
    plan = frame_plan(1920, 1080, 1080, 1920, None, "A title")
    width, height, x, y = plan["fg"]
    assert (width, height) == (1080, 606)          # whole 16:9 frame, not cropped
    assert y == plan["top_h"] and 0 < plan["caption_y"] < 1920
    assert plan["caption_y"] > y + height          # captions sit below the video
    assert plan["cam"] is None


def test_plan_with_face_puts_camera_in_top_space():
    plan = frame_plan(1920, 1080, 1080, 1920, {"cx": 300.0, "cy": 700.0, "w": 150.0, "h": 150.0})
    cw, ch, cx, cy = plan["cam"]["box"]
    assert cx + cw <= 1920 and cy + ch <= 1080 and cx >= 0 and cy >= 0
    sw, sh = plan["cam"]["size"]
    assert sh + 2 * plan["cam"]["y"] <= plan["top_h"]
    assert "overlay" in frame_filter(1920, 1080, 1080, 1920, plan)


def test_title_goes_into_the_ass_when_given():
    events = caption_events([{"start": 0.1, "end": 0.5, "word": "hi"}], 0, 2)
    text = build_ass(events, 1080, 1920, title="A very long title that has to wrap over lines", title_y=300, title_end=2)
    assert "Style: Title" in text and "Dialogue: 0,0:00:00.00,0:00:02.00,Title" in text and "\\N" in text


@pytest.mark.parametrize("face", [None, {"cx": 300.0, "cy": 300.0, "w": 120.0, "h": 120.0}])
def test_frame_render_makes_a_vertical_video(source, tmp_path, face):
    settings = Settings(source="x", out=str(tmp_path))
    plan = frame_plan(1280, 720, 1080, 1920, face, "Title")
    out = tmp_path / "clip.mp4"
    render_clip(source, 0, 2, out, settings, 1280, 720, True, None, plan)
    probe = subprocess.run([require_tool("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries",
                            "stream=width,height", "-of", "csv=p=0", str(out)], capture_output=True, text=True)
    assert probe.stdout.strip() == "1080,1920"


def test_samples_are_decoded_by_ffmpeg_without_pyav(source):
    samples = transcribe.load_samples(source, 0.5, 2.5)
    assert samples.dtype == np.float32 and 31000 < samples.size < 33000 and float(np.abs(samples).max()) > 0.1


def test_whisper_gets_an_array_not_a_file(source, tmp_path, monkeypatch):
    seen = {}

    class Word:
        word, start, end = " hello", 0.2, 0.6

    class Segment:
        text, start, end, words = " hello", 0.2, 0.6, [Word()]

    class Model:
        def transcribe(self, audio, **kwargs):
            seen["audio"] = audio
            return iter([Segment()]), type("Info", (), {"language": "en"})()

    monkeypatch.setattr(transcribe, "load_model", lambda size, device="auto": Model())
    result = transcribe.transcribe_window(source, 0, 2, tmp_path, "tiny")
    assert isinstance(seen["audio"], np.ndarray)
    assert result["words"][0]["word"] == "hello"
