import json

import pytest

from clipper.config import Settings, parse_webcam
from clipper.render import render_clip
from clipper.utils import ffprobe
from conftest import needs_ffmpeg

pytestmark = needs_ffmpeg


def _size(p):
    v = [s for s in ffprobe(p)["streams"] if s["codec_type"] == "video"][0]
    a = [s for s in ffprobe(p)["streams"] if s["codec_type"] == "audio"]
    return v["width"], v["height"], float(ffprobe(p)["format"]["duration"]), bool(a)


@pytest.mark.parametrize("aspect,crop,expect", [
    ("9:16", "center", (1080, 1920)), ("1:1", "fit", (1080, 1080)), ("16:9", "center", (1920, 1080)),
    ("9:16", "face", (1080, 1920)),
])
def test_aspects(sample_video, tmp_path, aspect, crop, expect):
    s = Settings(aspect=aspect, crop=crop).validate()
    out = render_clip(sample_video, 10, 16, tmp_path / "o.mp4", s)
    w, h, d, has_a = _size(out)
    assert (w, h) == expect and has_a and abs(d - 6) < 0.15


def test_webcam_and_music(sample_video, sample_music, tmp_path):
    s = Settings(aspect="9:16", webcam=parse_webcam("0.75,0,0.25,0.25"), music=str(sample_music)).validate()
    out = render_clip(sample_video, 20, 28, tmp_path / "o.mp4", s)
    w, h, d, has_a = _size(out)
    assert (w, h) == (1080, 1920) and has_a and abs(d - 8) < 0.15


def test_full_pipeline(sample_video, tmp_path, no_whisper):
    from clipper.pipeline import run

    s = Settings(clips=2, min_len=8, max_len=12, out_dir=str(tmp_path / "out")).validate()
    res = run(str(sample_video), s)
    assert len(res["clips"]) == 2
    best = res["clips"][0]
    assert best["start"] <= 62 <= best["end"]  # the loud burst wins
    for c in res["clips"]:
        w, h, d, _ = _size(c["file"])
        assert (w, h) == (1080, 1920) and 8 <= d <= 12.8
    manifest = json.loads((tmp_path / "out").glob("*/clips_9x16/clips.json").__next__().read_text())
    assert manifest["clips"][0]["title"]


def test_settings_validation():
    with pytest.raises(ValueError):
        Settings(clips=0).validate()
    with pytest.raises(ValueError):
        Settings(min_len=50, max_len=20).validate()
    with pytest.raises(ValueError):
        Settings(aspect="4:3").validate()
