import numpy as np

from clipper.signals import audio_series, chat_series, heatmap_series, hype_hits, parse_chat, rolling_robust_z
from conftest import needs_ffmpeg, write_chat


def test_parse_chat_and_spike(tmp_path):
    f = tmp_path / "c.live_chat.json"
    write_chat(f, burst_at=120)
    msgs = parse_chat(f)
    assert any(paid for _, _, paid in msgs)
    s = chat_series(f, 600, delay=8)
    z = rolling_robust_z(s)
    assert abs(int(np.argmax(z)) - 112) <= 2


def test_hype_hits():
    assert hype_hits("LMAO no way 😂") >= 3
    assert hype_hits("the weather is fine") == 0
    assert hype_hits("wow") == 0  # 'w' must not match inside words


def test_heatmap_interp():
    hm = [{"start_time": i * 10, "end_time": (i + 1) * 10, "value": 1.0 if i == 5 else 0.1} for i in range(10)]
    s = heatmap_series(hm, 100)
    assert len(s) == 101 and 50 <= int(np.argmax(s)) <= 60
    assert heatmap_series([], 100) is None


@needs_ffmpeg
def test_audio_peak(sample_video):
    s = audio_series(sample_video, 90)
    assert 59 <= int(np.argmax(s)) <= 64
