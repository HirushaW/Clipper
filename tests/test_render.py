import json

import pytest

from clipper.config import Settings
from clipper.render import render_clip
from clipper import captions
from tests_helpers import probe


@pytest.mark.parametrize("aspect,size", [("9:16", (1080, 1920)), ("1:1", (1080, 1080)), ("16:9", (1920, 1080))])
def test_aspects(sample_video, tmp_path, aspect, size):
    settings = Settings(source=str(sample_video), aspect=aspect)
    out = render_clip(sample_video, 5.0, 11.0, tmp_path / "clip.mp4", settings, 1280, 720, True)
    info = probe(out)
    assert (info["width"], info["height"]) == size
    assert info["has_audio"]
    assert abs(info["duration"] - 6.0) <= 0.1


@pytest.mark.parametrize("crop", ["fit", "face"])
def test_crop_modes(sample_video, tmp_path, crop):
    settings = Settings(source=str(sample_video), crop=crop)
    info = probe(render_clip(sample_video, 2.0, 7.0, tmp_path / "clip.mp4", settings, 1280, 720, True))
    assert (info["width"], info["height"]) == (1080, 1920)


def test_webcam_music_and_captions(sample_video, music_file, tmp_path):
    settings = Settings(source=str(sample_video), webcam="0.7,0.05,0.25,0.3", music=str(music_file))
    words = [{"start": 20.2 + i * 0.4, "end": 20.5 + i * 0.4, "word": w}
             for i, w in enumerate("this is a caption test over the seam".split())]
    captions.write_captions(words, 20.0, 28.0, tmp_path / "clip.ass", tmp_path / "clip.srt", 1080, 1920,
                            seam_y=672)
    out = render_clip(sample_video, 20.0, 28.0, tmp_path / "clip.mp4", settings, 1280, 720, True, "clip.ass")
    info = probe(out)
    assert (info["width"], info["height"]) == (1080, 1920)
    assert info["has_audio"] and abs(info["duration"] - 8.0) <= 0.1
