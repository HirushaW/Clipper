import json

import pytest

from clipper.config import Settings
from clipper.render import render_clip
from clipper import captions
from conftest import probe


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


def test_pipeline_end_to_end(sample_video, tmp_path):
    from clipper.cli import main
    code = main([str(sample_video), "--clips", "2", "--min-len", "8", "--max-len", "12",
                 "--no-captions", "--weights", "text=0", "--out", str(tmp_path)])
    assert code == 0
    folder = next(p for p in tmp_path.iterdir() if p.is_dir())
    report = json.loads((folder / "clips.json").read_text(encoding="utf-8"))
    assert len(report["clips"]) == 2
    assert report["signals_missing"] == ["chat", "heatmap"]
    for clip in report["clips"]:
        info = probe(folder / clip["file"])
        assert 8 <= info["duration"] <= 12.1
        assert "audio" in clip["contributions"]
    best = report["clips"][0]
    assert best["start"] <= 32 <= best["end"]          # the loud burst is inside the best clip
