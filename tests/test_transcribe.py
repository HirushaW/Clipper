"""Transcription logic with a stand-in model (the real Whisper model needs a download)."""

from types import SimpleNamespace

from clipper import transcribe


class FakeModel:
    calls = 0
    words = 5

    def transcribe(self, path, **options):
        FakeModel.calls += 1
        assert options["word_timestamps"] and options["vad_filter"]
        count = options.get("fake_words", self.words)
        words = [SimpleNamespace(start=0.5 + i * 0.4, end=0.8 + i * 0.4, word=f" w{i}") for i in range(count)]
        segment = SimpleNamespace(start=0.5, end=0.9 + count * 0.4, text=" ".join(w.word for w in words), words=words)
        return iter([segment]), SimpleNamespace(language="en")


def test_offsets_and_cache(sample_video, tmp_path, monkeypatch):
    monkeypatch.setitem(transcribe._MODELS, ("small", "auto"), FakeModel())
    FakeModel.calls = 0
    result = transcribe.transcribe_window(sample_video, 10.0, 20.0, tmp_path)
    starts = [w["start"] for w in result["words"]]
    assert starts == sorted(starts) and len(starts) == 5
    assert all(10.0 <= w["start"] < w["end"] <= 20.0 for w in result["words"])
    assert result["segments"][0]["start"] == 10.5 and result["language"] == "en"
    again = transcribe.transcribe_window(sample_video, 10.0, 20.0, tmp_path)
    assert again == result and FakeModel.calls == 1          # second call came from the cache


def test_failure_never_crashes(sample_video, tmp_path, monkeypatch):
    attempts = []

    def broken(*args, **kwargs):
        attempts.append(1)
        raise RuntimeError("model download failed")
    monkeypatch.setattr(transcribe, "load_model", broken)
    monkeypatch.setattr(transcribe, "_MODELS", {})
    monkeypatch.setattr(transcribe, "_UNAVAILABLE", {})
    assert transcribe.safe_transcribe(sample_video, 0.0, 5.0, tmp_path) == transcribe.EMPTY
    assert transcribe.safe_transcribe(sample_video, 5.0, 9.0, tmp_path) == transcribe.EMPTY
    assert len(attempts) == 1                                 # the failure is reported once, not per window


def test_pipeline_with_captions(sample_video, tmp_path, monkeypatch):
    import json
    from clipper.cli import main
    monkeypatch.setitem(transcribe._MODELS, ("base", "auto"), FakeModel())
    monkeypatch.setattr(FakeModel, "words", 45)               # words across the whole padded window
    code = main([str(sample_video), "--clips", "1", "--min-len", "8", "--max-len", "12", "--no-audio",
                 "--out", str(tmp_path)])
    assert code == 0
    folder = next(p for p in tmp_path.iterdir() if p.is_dir())
    clip = json.loads((folder / "clips.json").read_text(encoding="utf-8"))["clips"][0]
    assert clip["captions_burned_in"] and clip["srt"].endswith("clip_01.srt")
    assert (folder / "clip_01.srt").exists() and "w20" in clip["transcript"]
