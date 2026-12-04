import numpy as np

from clipper.scoring import Candidate, combine, pick_windows, snap_to_sentences, text_score


def test_two_peaks_no_overlap():
    score = np.zeros(601)
    score[95:105] = 1.0
    score[395:405] = 0.8
    c = pick_windows(score, 600, 20, 40, 2)
    assert len(c) == 2
    a, b = sorted(c, key=lambda x: x.start)
    assert a.start <= 100 <= a.end and b.start <= 400 <= b.end
    assert a.end <= b.start
    for x in c:
        assert 20 <= x.length <= 40


def test_weight_redistribution():
    sig = {"audio": np.ones(10) * 0.5}
    score, eff = combine(sig, {"chat": 0.4, "heatmap": 0.3, "audio": 0.2})
    assert eff == {"audio": 1.0} and np.allclose(score, 0.5)


def test_short_video_single_clip():
    c = pick_windows(np.ones(10), 9.5, 20, 60, 3)
    assert len(c) == 1 and c[0].end == 9.5


def test_text_score():
    assert text_score("haha no way that was insane!!", 5) > text_score("we are walking to the shop", 5)


def test_snap():
    c = Candidate(100, 130, 1.0)
    segs = [{"start": 97.5, "end": 104, "text": "a"}, {"start": 104, "end": 131.2, "text": "b"}]
    snap_to_sentences(c, segs, 20, 40, 1000)
    assert abs(c.start - 97.2) < 1e-6 and abs(c.end - 131.6) < 1e-6
