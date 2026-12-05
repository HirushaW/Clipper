import json
import urllib.request

import numpy as np

from clipper import llm, scoring


def synthetic_score(size=600, peaks=(100, 400)):
    t = np.arange(size)
    score = np.zeros(size)
    for peak in peaks:
        score += np.exp(-0.5 * ((t - peak) / 6.0) ** 2)
    return score


def test_top_windows_finds_both_peaks():
    windows = scoring.top_windows(synthetic_score(), 2, 20, 60)
    assert len(windows) == 2
    windows.sort(key=lambda w: w["start"])
    for window, peak in zip(windows, (100, 400)):
        assert window["start"] <= peak <= window["end"]
        assert 20 <= window["end"] - window["start"] <= 60
    assert windows[0]["end"] <= windows[1]["start"]


def test_windows_never_overlap():
    rng = np.random.default_rng(0)
    windows = scoring.top_windows(rng.random(900), 15, 20, 60)
    windows.sort(key=lambda w: w["start"])
    assert len(windows) >= 5
    for first, second in zip(windows, windows[1:]):
        assert first["end"] <= second["start"]


def test_short_video_gives_one_window():
    windows = scoring.top_windows(np.ones(12), 3, 20, 60)
    assert len(windows) == 1 and windows[0]["end"] - windows[0]["start"] == 12


def test_combine_redistributes_missing_weights():
    audio = np.linspace(0, 1, 50)
    score, used = scoring.combine({"chat": None, "heatmap": None, "audio": audio},
                                  {"chat": 0.4, "heatmap": 0.3, "audio": 0.2, "text": 0.1})
    assert used == {"audio": 1.0}
    assert np.allclose(score, audio)
    score, used = scoring.combine({"chat": np.ones(50), "heatmap": None, "audio": np.zeros(50)},
                                  {"chat": 0.4, "heatmap": 0.3, "audio": 0.2, "text": 0.1})
    assert np.allclose(score, 0.4 / 0.6)


def test_snap_boundaries():
    segments = [{"start": 8.0, "end": 14.0, "text": "a"}, {"start": 14.5, "end": 43.0, "text": "b"}]
    start, end = scoring.snap_boundaries(10, 40, segments, 20, 60, 100)
    assert abs(start - 7.7) < 1e-6 and end == 43.0
    start, end = scoring.snap_boundaries(10, 40, [{"start": 0.0, "end": 99.0, "text": "long"}], 20, 60, 100)
    assert 20 <= end - start <= 60
    assert scoring.snap_boundaries(0, 30, [], 20, 60, 100) == (0.0, 30.0)


def test_text_score():
    words = [{"start": 1.0 + i, "end": 1.5 + i, "word": w}
             for i, w in enumerate(["no", "way!", "hahaha", "what?", "insane"])]
    assert scoring.text_score(words, 0, 10) > 0.5
    assert scoring.text_score([{"start": 1, "end": 2, "word": "okay"}], 0, 10) == 0.0


def test_llm_none_makes_no_call(monkeypatch):
    def boom(*args, **kwargs):
        raise AssertionError("no HTTP call expected")
    monkeypatch.setattr(urllib.request, "urlopen", boom)
    assert llm.rerank([{"id": 1, "start": 0, "end": 30, "text": "hi"}], "none") is None


def test_llm_mocked_response_is_merged(monkeypatch):
    answer = 'Sure!\n```json\n[{"id": 1, "score": 9, "title": "Big win", "reason": "funny"}, {"id": 2, "score": "x"}]\n```'

    class FakeResponse:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def read(self):
            return json.dumps({"choices": [{"message": {"content": answer}}]}).encode()

    seen = {}
    def fake_urlopen(request, timeout=None):
        seen["url"], seen["timeout"] = request.full_url, timeout
        return FakeResponse()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    cands = [{"id": 1, "start": 0, "end": 30, "text": "a"}, {"id": 2, "start": 60, "end": 90, "text": "b"}]
    result = llm.rerank(cands, "ollama")
    assert seen["url"] == "http://localhost:11434/v1/chat/completions" and seen["timeout"] == 60
    assert result == {1: {"score": 9.0, "title": "Big win", "reason": "funny"}}


def test_llm_failure_returns_none(monkeypatch):
    def fail(*args, **kwargs):
        raise OSError("connection refused")
    monkeypatch.setattr(urllib.request, "urlopen", fail)
    assert llm.rerank([{"id": 1, "start": 0, "end": 30, "text": "a"}], "ollama") is None
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    assert llm.rerank([{"id": 1, "start": 0, "end": 30, "text": "a"}], "groq") is None
