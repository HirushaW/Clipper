import subprocess

from clipper.captions import ass_color, build_ass, build_srt, group_words
from conftest import fake_words, needs_ffmpeg


def test_color():
    assert ass_color("yellow") == "&H0000E6FF"
    assert ass_color("#112233") == "&H00332211"


def test_group_words_relative_and_max():
    tr = fake_words(100, 110)
    chunks = group_words(tr["words"], 100, 110, max_words=3)
    assert all(1 <= len(c) <= 3 for c in chunks)
    assert chunks[0][0]["start"] >= 0 and chunks[-1][-1]["end"] <= 10


def test_ass_no_overlap(tmp_path):
    tr = fake_words(0, 10)
    p = tmp_path / "c.ass"
    n = build_ass(tr["words"], 0, 10, (1080, 1920), p)
    assert n > 0
    times = []
    for line in p.read_text().splitlines():
        if line.startswith("Dialogue:"):
            _, st, en = line.split(",")[:3]
            times.append((st, en))
    to_s = lambda x: int(x.split(":")[0]) * 3600 + int(x.split(":")[1]) * 60 + float(x.split(":")[2])
    for (a, b), (c, _) in zip(times, times[1:]):
        assert to_s(b) <= to_s(c) + 1e-6


@needs_ffmpeg
def test_ass_loads_in_ffmpeg(tmp_path):
    tr = fake_words(0, 3)
    build_ass(tr["words"], 0, 3, (320, 240), tmp_path / "c.ass")
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=size=320x240:duration=3",
                    "-vf", "subtitles=c.ass", "-f", "null", "-"], cwd=tmp_path, check=True)


def test_srt(tmp_path):
    p = tmp_path / "c.srt"
    build_srt([{"start": 5, "end": 7.5, "text": "hello"}], 4, 10, p)
    assert "00:00:01,000 --> 00:00:03,500" in p.read_text()
