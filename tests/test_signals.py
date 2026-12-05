import numpy as np
import pytest

from clipper import signals
from clipper.config import Settings, parse_webcam
from clipper.ingest import ingest
from conftest import chat_line


def test_settings_validation():
    Settings(source="x")
    with pytest.raises(ValueError):
        Settings(clips=0)
    with pytest.raises(ValueError):
        Settings(clips=31)
    with pytest.raises(ValueError):
        Settings(min_len=30, max_len=20)
    with pytest.raises(ValueError):
        Settings(max_len=200)
    with pytest.raises(ValueError):
        Settings(aspect="4:3")
    with pytest.raises(ValueError):
        Settings(webcam="0.1,0.2,0.3")
    with pytest.raises(ValueError):
        Settings(weights="chat=abc")
    assert parse_webcam("0,0,0.3,0.3") == (0.0, 0.0, 0.3, 0.3)
    assert Settings(weights="chat=1,audio=0").weights["chat"] == 1.0


def test_cli_help(capsys):
    from clipper.cli import build_parser
    with pytest.raises(SystemExit) as exit_info:
        build_parser().parse_args(["--help"])
    assert exit_info.value.code == 0
    text = capsys.readouterr().out
    for flag in ("--clips", "--min-len", "--max-len", "--aspect", "--crop", "--no-captions",
                 "--caption-size", "--caption-color", "--caption-pos", "--webcam", "--webcam-height",
                 "--music", "--music-volume", "--whisper-model", "--language", "--llm", "--llm-model",
                 "--weights", "--chat-delay", "--max-height", "--cookies-from-browser", "--out"):
        assert flag in text


def test_ingest_local(sample_video, tmp_path):
    job = ingest(str(sample_video), Settings(source=str(sample_video)), tmp_path)
    assert (tmp_path / job["info"]["id"] / "info.json").exists()
    assert 39 < job["info"]["duration"] < 41
    assert job["chat"] is None


def test_chat_burst_is_shifted_back(tmp_path):
    lines = [chat_line(t + 0.5, "hello") for t in range(0, 600, 4)]
    lines += [chat_line(120 + i * 0.05, "LOL clip it 😂") for i in range(40)]
    path = tmp_path / "video.live_chat.json"
    path.write_text("\n".join(lines), encoding="utf-8")

    raw = signals.chat_series(path, 600, chat_delay=8)
    assert abs(int(np.argmax(raw)) - 112) <= 2
    norm = signals.smooth(signals.rolling_robust_z(raw))
    assert abs(int(np.argmax(norm)) - 112) <= 3
    assert norm.max() <= 1.0 and norm.min() >= 0.0


def test_chat_paid_and_hype_count_more(tmp_path):
    path = tmp_path / "c.live_chat.json"
    lines = [chat_line(10, "hi")] * 3 + [chat_line(50, "thanks", paid=True)] + [chat_line(90, "omg no way")]
    lines += [chat_line(200, "x"), chat_line(201, "y")]
    path.write_text("\n".join(lines), encoding="utf-8")
    raw = signals.chat_series(path, 300, chat_delay=0)
    assert raw[10] == 3 and raw[50] == 4 and raw[90] == 2


def test_missing_chat_returns_none(tmp_path):
    assert signals.chat_series(None, 100) is None
    assert signals.chat_series(tmp_path / "nope.json", 100) is None


def test_heatmap_interpolation():
    heat = [{"start_time": i * 10.0, "end_time": (i + 1) * 10.0, "value": 1.0 if i == 5 else 0.1}
            for i in range(10)]
    series = signals.heatmap_series(heat, 100)
    assert len(series) == 100
    assert 50 <= int(np.argmax(series)) <= 59
    assert signals.heatmap_series(None, 100) is None


def test_audio_peak(sample_video):
    db = signals.audio_db_series(sample_video, 40)
    assert len(db) == 40
    norm = signals.smooth(signals.rolling_robust_z(db))
    assert 30 <= int(np.argmax(norm)) <= 35
    assert norm[30:35].mean() > 5 * max(norm[5:25].mean(), 1e-6)
