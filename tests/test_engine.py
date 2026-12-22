"""The final engine: settings, CLI, probing, audio and the whole pipeline on a local file."""

import json
import subprocess

import numpy as np
import pytest

from clipper import audio
from clipper.config import Settings, parse_webcam
from clipper.pipeline import cue_words, even_windows, make_clips, moment_map
from clipper.probe import ProbeError, friendly_error, pick_caption_track, probe
from tests_helpers import chat_line, probe as ffprobe_json


def test_settings_validation():
    Settings(source="x")
    for bad in ({"clips": 0}, {"clips": 101}, {"min_len": 30, "max_len": 20}, {"max_len": 1000},
                {"aspect": "4:3"}, {"webcam": "0.1,0.2,0.3"}, {"weights": "chat=abc"}, {"weights": "text=1"},
                {"min_gap": -1}, {"llm": "ollama"}):
        with pytest.raises(ValueError):
            Settings(**bad)
    assert parse_webcam("0,0,0.3,0.3") == (0.0, 0.0, 0.3, 0.3)
    assert Settings(weights="chat=1,audio=0").weights["chat"] == 1.0
    assert "llm_key" not in Settings(llm_key="secret").to_dict()


def test_cli_help(capsys):
    from clipper.cli import build_parser
    with pytest.raises(SystemExit) as exit_info:
        build_parser().parse_args(["make", "--help"])
    assert exit_info.value.code == 0
    text = capsys.readouterr().out
    for flag in ("--clips", "--min-len", "--max-len", "--min-gap", "--no-audio", "--aspect", "--crop",
                 "--no-captions", "--webcam", "--music", "--whisper-model", "--llm", "--llm-key",
                 "--weights", "--drive", "--folder", "--out"):
        assert flag in text


def test_probe_local_file_reads_side_files(sample_video, tmp_path):
    video = tmp_path / "stream.mp4"
    video.write_bytes(sample_video.read_bytes())
    lines = [chat_line(t, "hello") for t in range(0, 40, 1)]
    (tmp_path / "stream.live_chat.json").write_text("\n".join(lines), encoding="utf-8")
    (tmp_path / "stream.srt").write_text("1\n00:00:01,000 --> 00:00:03,000\nhello there\n", encoding="utf-8")
    info = probe(str(video), Settings(), tmp_path / "work")
    assert info["kind"] == "file" and 39 < info["duration"] < 41
    assert len(info["messages"]) == 40 and info["cues"][0]["text"] == "hello there"
    with pytest.raises(ProbeError):
        probe(str(tmp_path / "missing.mp4"), Settings(), tmp_path)
    with pytest.raises(ProbeError):
        probe("  ", Settings(), tmp_path)


def test_caption_track_choice():
    info = {"language": "en", "subtitles": {"live_chat": [{}]},
            "automatic_captions": {"en": [{}], "fr": [{}], "en-orig": [{}]}}
    assert pick_caption_track(info) == ("auto", "en-orig")
    info["subtitles"]["en"] = [{}]
    assert pick_caption_track(info) == ("manual", "en")
    assert pick_caption_track({"subtitles": {"live_chat": [{}]}}) is None


def test_friendly_errors():
    assert "bot" in friendly_error("ERROR: Sign in to confirm you're not a bot")
    assert "private" in friendly_error("ERROR: Private video")
    assert "Deno" in friendly_error("n challenge solving failed: no JavaScript runtime")


def test_audio_peak(sample_video):
    series = audio.audio_series(sample_video, 40)
    assert len(series) == 40
    assert 30 <= int(np.argmax(series)) <= 35
    assert series[30:35].mean() > 5 * max(series[5:25].mean(), 1e-6)


def test_cue_words_and_helpers():
    words = cue_words([{"start": 10, "end": 12, "text": "one two"}, {"start": 50, "end": 51, "text": "far"}], 9, 20)
    assert [w["word"] for w in words] == ["one", "two"] and words[1]["start"] == 11.0
    windows = even_windows(100, 3, 10)
    assert len(windows) == 3 and all(0 <= w["start"] < w["end"] <= 100 for w in windows)
    result = moment_map({"audio": np.linspace(0, 1, 1000)}, np.linspace(0, 1, 1000), 1000, bins=10)
    assert result["bins"] == 10 and result["signals"]["audio"][-1] == 1.0


def test_pipeline_end_to_end_local_file(sample_video, tmp_path):
    from clipper.cli import main
    code = main([str(sample_video), "--clips", "2", "--min-len", "8", "--max-len", "12", "--min-gap", "10",
                 "--no-captions", "--out", str(tmp_path)])
    assert code == 0
    folder = next(p for p in tmp_path.iterdir() if p.is_dir())
    report = json.loads((folder / "clips.json").read_text(encoding="utf-8"))
    assert report["signals_used"] == {"audio": 1.0}
    assert report["moment_map"]["signals"]["audio"]
    best = max(report["clips"], key=lambda c: c["score"])
    assert best["start"] <= 32 <= best["end"]          # the loud burst is inside the best clip
    for clip in report["clips"]:
        info = ffprobe_json(folder / clip["file"])
        assert 8 <= info["duration"] <= 12.1 and (info["width"], info["height"]) == (1080, 1920)
    assert "loud moment" in best["reasons"]


def test_silent_video_spreads_clips_evenly(tmp_path):
    video = tmp_path / "silent.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=720x1280:rate=30:duration=60",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(video)], check=True)
    report = make_clips(Settings(source=str(video), clips=3, min_len=8, max_len=12, captions=False,
                                 out=str(tmp_path / "out")))
    starts = sorted(c["start"] for c in report["clips"])
    assert len(starts) == 3 and starts[0] > 3 and starts[-1] < 50
    assert any("spread evenly" in note for note in report["notes"])
    for clip in report["clips"]:
        assert ffprobe_json(clip["path"])["has_audio"]    # a silent track is added


def test_saver_and_cancel(sample_video, tmp_path):
    from clipper.pipeline import Cancelled
    saved = []
    report = make_clips(Settings(source=str(sample_video), clips=1, min_len=8, max_len=12, captions=False,
                                 out=str(tmp_path)), saver=lambda clip: saved.append(clip["file"]) or {"drive_link": "x"})
    assert saved == ["clip_01.mp4"] and report["clips"][0]["drive_link"] == "x"
    with pytest.raises(Cancelled):
        make_clips(Settings(source=str(sample_video), out=str(tmp_path)), should_cancel=lambda: True)


def test_numbered_title_is_cut_between_words():
    from clipper.pipeline import numbered_title

    assert numbered_title("Sintel - Open Movie by Blender Foundation", 2) == "Sintel - Open Movie by Blender (clip 2)"
    assert numbered_title("x" * 60, 1) == "x" * 40 + " (clip 1)"
