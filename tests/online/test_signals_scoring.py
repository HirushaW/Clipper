import numpy as np

from clipper.online import scoring, signals


def _chat(duration, burst_at, base_every=10, burst=60):
    msgs = [(float(t), "hi", False) for t in range(0, duration, base_every)]
    msgs += [(burst_at + i * 0.2, "LOL 😂", False) for i in range(burst)]
    return sorted(msgs)


def test_chat_burst_lands_before_messages():
    series = signals.chat_series(_chat(3600, 1508), 3600, delay=8.0)
    assert series is not None and len(series) == 3600
    assert 1495 <= int(np.argmax(series)) <= 1515
    assert series.max() <= 1.0 and series.min() >= 0.0


def test_chat_too_small_is_ignored():
    assert signals.chat_series([(1.0, "hi", False)] * 5, 100) is None


def test_retention_bump_and_start_ignored():
    duration = 4000.0
    rows = []
    for i in range(1, 101):
        ratio = i / 100
        value = 1.0 - 0.6 * ratio            # normal slow decay
        if i <= 2:
            value += 0.5                      # big start drop-off must be ignored
        if i == 42:
            value += 0.3                      # people rewatched around 41-42 %
        rows.append([ratio, value])
    series = signals.retention_series(rows, duration)
    peak = int(np.argmax(series))
    assert 0.40 * duration <= peak <= 0.43 * duration
    assert series[: int(0.03 * duration)].max() == 0.0


def test_heatmap_and_viewers():
    duration = 1000.0
    heat = [{"start_time": i * 10, "end_time": i * 10 + 10, "value": 0.2 + (0.7 if i == 50 else 0)} for i in range(100)]
    assert 495 <= int(np.argmax(signals.heatmap_series(heat, duration))) <= 515
    rows = [[m, 100 + (80 if m == 10 else 0)] for m in range(16)]
    series = signals.viewers_series(rows, duration)
    assert 600 <= int(np.argmax(series)) <= 660
    assert signals.viewers_series([[m, 100] for m in range(16)], duration) is None


def test_transcript_and_markers():
    cues = [{"start": float(t), "end": t + 3.0, "text": "so then I went"} for t in range(0, 600, 3)]
    cues[100]["text"] = "hahaha [Laughter] no way!"
    series = signals.transcript_series(cues, 600)
    assert 295 <= int(np.argmax(series)) <= 310
    marks = signals.marker_series([100.0], 200, delay=8, lookback=30)
    assert marks[70] == 1.0 and marks[91] == 1.0 and marks[50] == 0.0 and marks[95] == 0.0


def test_combine_drops_heatmap_when_retention_exists():
    s = np.zeros(100)
    score, used = scoring.combine({"retention": s, "heatmap": s, "chat": None}, scoring.DEFAULT_WEIGHTS)
    assert set(used) == {"retention"} and used["retention"] == 1.0


def test_top_windows_respects_gap_and_order():
    score = np.zeros(3600)
    score[1000:1010] = 1.0
    score[1060:1070] = 0.9   # too close to the first: skipped
    score[2000:2010] = 0.8
    wins = scoring.top_windows(score, 5, 40, min_gap=120)
    peaks = [w["peak"] for w in wins]
    assert len(wins) == 2
    assert 990 <= peaks[0] <= 1030 and 1990 <= peaks[1] <= 2030
    assert all(w["end"] - w["start"] == 40 for w in wins)


def test_snap_to_cues_stays_in_limits():
    cues = [{"start": float(t), "end": t + 4.0, "text": "x"} for t in range(0, 300, 4)]
    a, b = scoring.snap_to_cues(101.0, 141.0, cues, 20, 60, 300)
    assert 20 <= b - a <= 60 and a <= 101.0 and b >= 140.0
    a, b = scoring.snap_to_cues(290.0, 300.0, [], 20, 60, 300)
    assert b - a == 20 and b == 300.0


def test_sparse_transcript_gives_graded_scores_not_ties():
    # Real-run finding: with only captions, a few long hype stretches all scored 1.00 and tied.
    cues = [{"start": float(t), "end": t + 3.0, "text": "[Music]"} for t in range(0, 11000, 3)]
    for start, per_cue in ((2000, 3), (5000, 1), (8000, 2)):
        for t in range(start, start + 60, 3):
            cues[t // 3]["text"] = " ".join(["wow haha!"] * per_cue)
    series = signals.transcript_series(cues, 11000)
    score, _ = scoring.combine({"transcript": series})
    wins = scoring.top_windows(score, 10, 40, 120)
    order = [int(w["peak"]) // 1000 for w in wins[:3]]
    assert order == [2, 8, 5]                       # strongest stretch first
    scores = [round(w["score"], 2) for w in wins[:3]]
    assert len(set(scores)) == 3 and max(scores) <= 1.0  # graded, no ties at 1.00


def test_chat_quiet_stream_still_graded():
    msgs = [(float(t), "hi", False) for t in range(0, 3600, 60)]          # very quiet chat
    msgs += [(1000 + i, "lol", False) for i in range(10)]
    msgs += [(2500 + i, "lol lol", False) for i in range(20)]
    series = signals.chat_series(sorted(msgs), 3600, delay=0)
    assert series[2505] > series[1005] > series[500]
