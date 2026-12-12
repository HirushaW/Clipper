import subprocess

from clipper import captions


def make_words():
    text = "So this is the moment, right here! Nobody expected that to happen. What a play"
    words, t = [], 100.0
    for token in text.split():
        words.append({"start": t, "end": t + 0.3, "word": token})
        t += 0.35
        if token.endswith("."):
            t += 1.0
    return words


def test_events_rules():
    words = make_words()
    events = captions.caption_events(words, 99.0, 110.0)
    assert events
    for event in events:
        assert 1 <= len(event["words"]) <= 3
        assert 0 <= event["start"] < event["end"] <= 11.0
    for first, second in zip(events, events[1:]):
        assert first["end"] <= second["start"] + 1e-9
    assert abs(events[0]["start"] - 1.0) < 1e-6          # relative to the clip start
    assert events[0]["words"] == ["So", "this", "is"]
    groups = captions.group_words(captions.clip_words(words, 99.0, 110.0))
    assert ["the", "moment,"] in [[w["word"] for w in g] for g in groups]  # breaks on punctuation


def test_words_outside_clip_are_dropped():
    events = captions.caption_events(make_words(), 101.0, 102.0)
    assert all(event["end"] <= 1.0 for event in events)
    assert captions.caption_events([], 0, 10) == []


def test_ass_loads_in_ffmpeg(tmp_path):
    words = make_words() + [{"start": 107.0, "end": 107.4, "word": "{weird}\\N"}]
    count = captions.write_captions(words, 99.0, 110.0, tmp_path / "clip.ass", tmp_path / "clip.srt", 1080, 1920)
    assert count > 0
    assert "-->" in (tmp_path / "clip.srt").read_text(encoding="utf-8")
    result = subprocess.run([
        "ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=gray:s=1080x1920:d=3:r=30",
        "-vf", "subtitles=clip.ass", "-frames:v", "60", "-f", "null", "-",
    ], cwd=tmp_path, capture_output=True)
    assert result.returncode == 0, result.stderr.decode()
    assert b"rror" not in result.stderr
