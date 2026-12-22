import json

import pytest

from clipper.autopilot import cli, copy as copywriter, guard
from clipper.autopilot.http import ApiError
from clipper.autopilot.ledger import Ledger
from clipper.autopilot.settings import Settings


def clip(name="clip_1.mp4", **kw):
    base = {"id": name, "name": name, "folder": "2026-12-20 Stream", "size": 5_000_000, "created": "2026-12-20T00:00:00Z",
            "title": None, "source": None, "channel": "Typical Gamer", "video_title": None}
    base.update(kw)
    return base


def test_guard_blocks_ishowspeed_anywhere():
    s = Settings()
    assert "copyright" in guard.check(clip(video_title="IShowSpeed rages"), s)
    assert "copyright" in guard.check(clip(folder="2026-12-20 ishowspeed live"), s)
    assert guard.check(clip(), s) is None


def test_guard_allowlist_and_size():
    s = Settings(allowlist=["typical gamer"])
    assert guard.check(clip(), s) is None
    assert "allowlist" in guard.check(clip(channel="Someone Else", folder="x"), s)
    assert "small" in guard.check(clip(size=10), Settings())


def test_copy_limits_and_credit():
    s = Settings()
    m = copywriter.build(clip(title="Insane 1v4 clutch in the final round"), s)
    assert len(m["yt_title"]) <= 100 and m["yt_title"].endswith("#Shorts")
    assert "Typical Gamer" in m["description"]
    assert len([w for w in m["description"].split() if w.startswith("#")]) <= 4
    assert copywriter.build(clip(name="clip_2_wow.mp4"), s)["title"]


def test_ledger_roundtrip(tmp_path):
    p = tmp_path / "l.json"
    l = Ledger(p)
    c = clip()
    l.record(c, "youtube", "abc", "u")
    assert l.fail(c, "facebook", "boom") == 1
    l.save()
    l2 = Ledger(p)
    assert l2.done(c, "youtube") and not l2.done(c, "facebook") and l2.attempts(c, "facebook") == 1


class FakeGoogle:
    def __init__(self, clips):
        self.clips = clips

    def scan(self, root):
        return self.clips

    def download(self, fid, dest):
        dest.write_bytes(b"x" * 100)


def run_post(monkeypatch, tmp_path, clips, fail=()):
    monkeypatch.setenv("DRIVE_FOLDER_ID", "root")
    monkeypatch.setattr(cli, "Google", lambda: FakeGoogle(clips))
    calls = []

    def mk(name):
        def f(*a, **k):
            if name in fail:
                raise ApiError(f"{name} down")
            calls.append(name)
            return f"{name}-id", f"https://x/{name}"
        return f
    monkeypatch.setattr(cli.publish, "youtube", mk("youtube"))
    monkeypatch.setattr(cli.publish, "facebook", mk("facebook"))
    monkeypatch.setattr(cli.publish, "instagram", mk("instagram"))
    cfg = tmp_path / "c.json"
    cfg.write_text(json.dumps({"queue_low_warning": 0}))
    led = tmp_path / "ledger.json"
    code = cli.main(["--config", str(cfg), "--ledger", str(led), "post"])
    return code, calls, Ledger(led)


def test_post_all_platforms_and_moves_on(monkeypatch, tmp_path):
    a, b = clip("a.mp4"), clip("b.mp4", created="2026-12-21T00:00:00Z")
    code, calls, led = run_post(monkeypatch, tmp_path, [a, b])
    assert code == 0 and calls == ["youtube", "facebook", "instagram"]
    assert led.data["clips"]["a.mp4"]["status"] == "posted"
    assert "b.mp4" not in led.data["clips"]            # only one clip per run


def test_partial_failure_retries_only_failed_platform(monkeypatch, tmp_path):
    a = clip("a.mp4")
    code, calls, led = run_post(monkeypatch, tmp_path, [a], fail=("facebook",))
    assert code == 1 and calls == ["youtube", "instagram"]
    assert led.attempts(a, "facebook") == 1 and led.entry(a)["status"] == "pending"
    code, calls, led = run_post(monkeypatch, tmp_path, [a])
    assert code == 0 and calls == ["facebook"] and led.entry(a)["status"] == "posted"


def test_blocked_clip_is_never_posted(monkeypatch, tmp_path):
    bad = clip("bad.mp4", video_title="IShowSpeed stream")
    code, calls, led = run_post(monkeypatch, tmp_path, [bad])
    assert calls == [] and led.entry(bad)["status"] == "blocked"
