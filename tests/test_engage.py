import json

import pytest

from clipper.engage import models as m
from clipper.engage import runner
from clipper.engage.platforms import PlatformError, Unsupported
from clipper.engage.settings import EngageSettings
from clipper.engage.store import Store
from clipper.engage.triage import triage
from clipper.engage.voice import validate


def C(text, author="viewer1", cid="c1", platform="facebook"):
    return m.Comment(platform, cid, "p1", author, text)


@pytest.mark.parametrize("text,cat,action", [
    ("This is fire 🔥", m.PRAISE, "draft"),
    ("🔥🔥🔥", m.EMOJI, "draft"),
    ("what game is this?", m.QUESTION, "draft"),
    ("you are a stupid loser", m.TOXIC, "flag"),
    ("k y s", m.TOXIC, "flag"),
    ("kill y0urself", m.TOXIC, "flag"),
    ("check my channel www.free-stuff.xyz", m.SPAM, "flag"),
    ("this is stolen, I will file a DMCA", m.SENSITIVE, "flag"),
    ("I want to die", m.SENSITIVE, "flag"),
    ("sub4sub", m.SPAM, "flag"),
    ("こんにちは素晴らしい", m.FOREIGN, "like"),
])
def test_triage(text, cat, action):
    d = triage(C(text))
    assert (d.category, d.action) == (cat, action)


def test_hostile_never_auto_ok():
    for text in ("you suck lol that was fire", "fire but this is stolen"):
        d = triage(C(text))
        assert not d.auto_ok and d.action == "flag"


def test_own_comment_skipped():
    assert triage(C("thanks!", author="@ClutchClipz_live"), ("clutchclipz_live",)).action == "skip"


def test_validate():
    assert validate("Appreciate it! 🔥") == []
    assert validate("follow me @x https://a.com")
    assert validate("x" * 300)


@pytest.fixture
def env(tmp_path):
    s = EngageSettings(data_dir=str(tmp_path), delay_seconds=[0, 0])
    return s, Store(s.db_path, s.log_path)


class FakePlatform:
    def __init__(self, fail=False):
        self.replies, self.likes, self.fail = [], [], fail

    def reply(self, cid, text):
        if self.fail:
            raise PlatformError("HTTP 429: slow down")
        self.replies.append((cid, text))
        return "r" + cid

    def like(self, cid):
        self.likes.append(cid)


def test_pipeline_review_first(env):
    s, store = env
    cs = [C("so clutch 🔥", cid="a"), C("you suck", cid="b"), C("how do I get this skin?", cid="c")]
    counts = runner.ingest(store, cs, s)
    assert counts["drafted"] == 2 and counts["flagged"] == 1
    assert runner.ingest(store, cs, s)["new"] == 0          # deduped
    # nothing posted without approval
    fake = FakePlatform()
    assert runner.send_approved(store, s, platform_factory=lambda n: fake, sleep=lambda x: None)["sent"] == 0
    assert runner.approve(store, "facebook", "b") .startswith("refused")  # toxic can never be approved
    assert runner.approve(store, "facebook", "a") == "approved"
    out = runner.send_approved(store, s, platform_factory=lambda n: fake, sleep=lambda x: None)
    assert out["sent"] == 1 and fake.replies[0][0] == "a"
    assert store.get("facebook", "a")["status"] == m.SENT


def test_auto_mode_is_opt_in_and_safe_only(env):
    s, store = env
    runner.ingest(store, [C("so clutch 🔥", cid="a"), C("how do I get this skin?", cid="c")], s)
    assert runner.auto_approve(store, s) == 0                # auto_send is false by default
    s.auto_send = True
    assert runner.auto_approve(store, s) == 1                # praise only, the question still needs a human
    assert store.get("facebook", "c")["status"] == m.DRAFTED


def test_daily_cap_and_rate_limit_stop(env):
    s, store = env
    s.daily_cap = {"facebook": 1}
    runner.ingest(store, [C("fire", cid="a"), C("goat", cid="b")], s)
    runner.approve(store, "facebook", "a"); runner.approve(store, "facebook", "b")
    fake = FakePlatform()
    out = runner.send_approved(store, s, platform_factory=lambda n: fake, sleep=lambda x: None)
    assert out["sent"] == 1 and out["capped"] == 1


def test_429_stops_run(env):
    s, store = env
    runner.ingest(store, [C("fire", cid="a"), C("goat", cid="b")], s)
    runner.approve(store, "facebook", "a"); runner.approve(store, "facebook", "b")
    out = runner.send_approved(store, s, platform_factory=lambda n: FakePlatform(fail=True), sleep=lambda x: None)
    assert out["failed"] == 1 and store.get("facebook", "b")["status"] == m.APPROVED


def test_import_export_roundtrip(env, tmp_path):
    s, store = env
    f = tmp_path / "in.json"
    f.write_text(json.dumps([{"platform": "instagram", "comment_id": "9", "text": "insane clip"}]))
    runner.import_comments(store, s, str(f))
    runner.approve(store, "instagram", "9")
    out = tmp_path / "out.json"
    assert runner.export_approved(store, str(out)) == 1
    assert runner.mark_sent(store, "instagram", ["9"]) == 1
    assert store.log_path.exists()


def test_hide_off_by_default(env):
    s, store = env
    runner.ingest(store, [C("check my channel www.x.xyz", cid="s")], s)
    assert runner.hide_flagged(store, s) == 0
