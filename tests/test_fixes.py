"""Regression tests for bugs found in the v1.0 review."""

import json
import subprocess

import pytest

from conftest import probe


def test_silent_video_without_any_signal(tmp_path):
    """A local file with no audio, chat or heatmap used to stop with 'No signal is available'."""
    video = tmp_path / "silent.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=720x1280:rate=30:duration=60",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(video)], check=True)
    from clipper.cli import main
    code = main([str(video), "--clips", "3", "--min-len", "8", "--max-len", "12", "--no-captions",
                 "--weights", "text=0", "--out", str(tmp_path / "out")])
    assert code == 0
    folder = next(p for p in (tmp_path / "out").iterdir() if p.is_dir())
    report = json.loads((folder / "clips.json").read_text(encoding="utf-8"))
    starts = sorted(c["start"] for c in report["clips"])
    assert len(starts) == 3
    assert starts[0] > 3 and starts[-1] < 50          # spread over the video, not packed at the start
    for clip in report["clips"]:
        assert probe(folder / clip["file"])["has_audio"]  # silent track is added


class _FakeYDL:
    calls = []

    def __init__(self, options):
        self.options = options

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def extract_info(self, url, download=False):
        meta = {"id": "abc123", "title": "My stream", "duration": 40, "webpage_url": url,
                "subtitles": {"live_chat": [{"ext": "json"}]}}
        if download:
            assert not self.options.get("writesubtitles"), "chat must not share the video download"
            out = self.options["outtmpl"]["default"].replace("%(ext)s", "mp4")
            subprocess.run(["cp", str(_FakeYDL.sample), out], check=True)
        return meta

    def download(self, urls):
        _FakeYDL.calls.append(dict(self.options))
        import yt_dlp
        raise yt_dlp.utils.DownloadError("Unable to download video subtitles for 'live_chat': HTTP 403")


def test_chat_failure_does_not_stop_the_download(sample_video, tmp_path, monkeypatch):
    import yt_dlp

    from clipper.config import Settings
    from clipper.ingest import ingest

    _FakeYDL.sample = sample_video
    monkeypatch.setattr(yt_dlp, "YoutubeDL", _FakeYDL)
    job = ingest("https://www.youtube.com/watch?v=abc123", Settings(out=str(tmp_path)))
    assert job["chat"] is None
    assert job["video"].endswith("video.mp4")
    assert _FakeYDL.calls and _FakeYDL.calls[-1]["writesubtitles"] and _FakeYDL.calls[-1]["skip_download"]
