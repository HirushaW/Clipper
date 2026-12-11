import json

import pytest

from clipper_online import llm, pipeline, report
from clipper_online.youtube_api import ClipperError, explain_http_error, parse_video_id
from fakes import RoutingHttp, error, services

VID = "abcDEF12345"
DURATION = 3600


def _srt():
    blocks = []
    for i, t in enumerate(range(0, DURATION, 4), start=1):
        text = "and then we went over there"
        if 1496 <= t <= 1508:
            text = "hahaha [Laughter] no way!"
        h, m, s = t // 3600, (t % 3600) // 60, t % 60
        h2, m2, s2 = (t + 4) // 3600, ((t + 4) % 3600) // 60, (t + 4) % 60
        blocks.append(f"{i}\n{h:02d}:{m:02d}:{s:02d},000 --> {h2:02d}:{m2:02d}:{s2:02d},000\n{text}\n")
    return "\n".join(blocks).encode("utf-8")


def _routes(owner="UCme", live="none", captions=None, analytics_status=200):
    def videos(q):
        assert q["id"] == VID and "liveStreamingDetails" in q["part"]
        return 200, {"items": [{"id": VID,
                                "snippet": {"title": "My stream", "channelId": owner, "liveBroadcastContent": live,
                                            "publishedAt": "2026-12-01T10:00:00Z", "defaultAudioLanguage": "en"},
                                "contentDetails": {"duration": "PT1H"},
                                "liveStreamingDetails": {"actualStartTime": "2026-12-01T10:00:00Z",
                                                         "actualEndTime": "2026-12-01T11:00:00Z"}}]}

    def channels(q):
        assert q["mine"] == "true"
        return 200, {"items": [{"id": "UCme", "snippet": {"title": "Me"}}]}

    def cap_list(q):
        assert q["videoId"] == VID
        return 200, {"items": [
            {"id": "capDraft", "snippet": {"language": "en", "trackKind": "standard", "status": "serving", "isDraft": True}},
            {"id": "capASR", "snippet": {"language": "en", "trackKind": "ASR", "status": "serving"}}]}

    def cap_download(q):
        # captions.download returns the file itself (no alt=media), like Google's own sample
        assert q.get("tfmt") == "srt"
        return captions or (200, _srt())

    def reports(q):
        if analytics_status != 200:
            return error(analytics_status, "forbidden", "no access")
        assert q["ids"] == "channel==MINE" and q["filters"] == f"video=={VID}"
        assert q["startDate"] == "2026-12-01"
        if q["metrics"] == "audienceWatchRatio":
            assert q["dimensions"] == "elapsedVideoTimeRatio"
            rows = [[i / 100, 1.0 - 0.5 * i / 100 + (0.3 if i == 42 else 0)] for i in range(1, 101)]
            return 200, {"rows": rows}
        assert q["metrics"] == "peakConcurrentViewers" and q["dimensions"] == "livestreamPosition"
        return 200, {"rows": [[m, 100 + (60 if m == 25 else 0)] for m in range(60)]}

    return [
        ("GET", "/youtube/v3/videos", videos),
        ("GET", "/youtube/v3/channels", channels),
        ("GET", "/youtube/v3/captions/capASR", cap_download),
        ("GET", "/youtube/v3/captions", cap_list),
        ("GET", "/v2/reports", reports),
    ]


def _chat_file(tmp_path):
    path = tmp_path / "chat.jsonl"
    lines = [{"t": float(t), "text": "hi", "paid": False} for t in range(0, DURATION, 12)]
    lines += [{"t": 1508 + i * 0.2, "text": "LOL W 😂", "paid": False} for i in range(80)]
    lines += [{"t": 2600 + i * 0.5, "text": "no way", "paid": False} for i in range(20)]
    lines.append({"t": 2620.0, "text": "!clip", "paid": False})
    path.write_text("\n".join(json.dumps(l) for l in lines), encoding="utf-8")
    return str(path)


def _opts(tmp_path, **kw):
    base = dict(clips=5, use_public_extras=False, chat_files=[_chat_file(tmp_path)], workdir=str(tmp_path / "w"))
    base.update(kw)
    return pipeline.Options(**base)


def test_full_run_finds_the_moment(tmp_path):
    http = RoutingHttp(_routes())
    yt, an = services(http)
    result = pipeline.analyze(f"https://www.youtube.com/live/{VID}?si=x", yt, an, _opts(tmp_path), log=lambda *_: None)
    first_two = result["clips"][:2]
    top = next(c for c in first_two if c["start"] <= 1500 <= c["end"])
    assert 20 <= top["length"] <= 60
    assert set(result["signals_used"]) == {"chat", "retention", "transcript", "viewers", "markers"}
    assert abs(sum(result["signals_used"].values()) - 1) < 0.01
    assert top["link"] == f"https://youtu.be/{VID}?t={int(top['start'])}"
    assert "chat" in top["why"]
    # the "!clip" moment around 2600 s is the other top pick
    assert any(c["start"] <= 2605 <= c["end"] for c in first_two)
    # clips don't overlap
    spans = sorted((c["start"], c["end"]) for c in result["clips"])
    assert all(a[1] <= b[0] for a, b in zip(spans, spans[1:]))
    # the draft caption track was skipped, the automatic one downloaded once
    assert len(http.calls_to("/captions/capASR")) == 1 and not http.calls_to("/captions/capDraft")
    # reports: retention + live viewers
    assert len(http.calls_to("/v2/reports")) == 2
    files = report.save(result, tmp_path / "out")
    text = open(files["csv"], encoding="utf-8-sig").read()
    assert text.splitlines()[0].startswith("rank,start_hms,end_hms")
    assert "Best moments" in report.as_text(result) and "<table" in report.as_html(result)


def test_other_channel_is_refused(tmp_path):
    yt, an = services(RoutingHttp(_routes(owner="UCsomeoneelse")))
    with pytest.raises(ClipperError, match="another channel"):
        pipeline.analyze(VID, yt, an, _opts(tmp_path), log=lambda *_: None)


def test_live_stream_is_refused(tmp_path):
    yt, an = services(RoutingHttp(_routes(live="live")))
    with pytest.raises(ClipperError, match="still live"):
        pipeline.analyze(VID, yt, an, _opts(tmp_path), log=lambda *_: None)


def test_failures_become_notes_not_crashes(tmp_path):
    http = RoutingHttp(_routes(captions=error(403, "quotaExceeded", "quota"), analytics_status=403))
    yt, an = services(http)
    result = pipeline.analyze(VID, yt, an, _opts(tmp_path), log=lambda *_: None)
    assert result["clips"] and set(result["signals_used"]) == {"chat", "markers"}
    joined = " ".join(result["notes"])
    assert "quota" in joined.lower() and "Retention failed" in joined


def test_no_signals_at_all_gives_clear_error(tmp_path):
    http = RoutingHttp(_routes(captions=(200, b""), analytics_status=403))
    yt, an = services(http)
    with pytest.raises(ClipperError, match="No signal"):
        pipeline.analyze(VID, yt, an, _opts(tmp_path, chat_files=[]), log=lambda *_: None)


def test_ai_titles_rerank(tmp_path, monkeypatch):
    seen = {}

    def fake_post(url, payload, key):
        seen["url"], seen["model"], seen["key"] = url, payload["model"], key
        prompt = payload["messages"][1]["content"]
        assert "Streamer said:" in prompt and "Chat:" in prompt
        return {"choices": [{"message": {"content": 'Sure: [{"id": 2, "score": 10, "title": "Best bit", "reason": "funny"}]'}}]}

    monkeypatch.setattr(llm, "_post", fake_post)
    yt, an = services(RoutingHttp(_routes()))
    result = pipeline.analyze(VID, yt, an, _opts(tmp_path, llm_provider="groq", llm_key="k"), log=lambda *_: None)
    assert seen["url"] == "https://api.groq.com/openai/v1/chat/completions" and seen["key"] == "k"
    assert seen["model"] == "openai/gpt-oss-120b"
    titled = [c for c in result["clips"] if c["title"] == "Best bit"]
    assert titled and titled[0]["ai_reason"] == "funny"


def test_ai_failure_keeps_going(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise OSError("network down")

    monkeypatch.setattr(llm, "_post", boom)
    yt, an = services(RoutingHttp(_routes()))
    result = pipeline.analyze(VID, yt, an, _opts(tmp_path, llm_provider="gemini", llm_key="k"), log=lambda *_: None)
    assert result["clips"] and any("AI titles were not used" in n for n in result["notes"])


@pytest.mark.parametrize("text", [VID, f"https://youtu.be/{VID}?t=5", f"youtube.com/watch?v={VID}&t=1",
                                  f"https://m.youtube.com/shorts/{VID}", f"https://www.youtube.com/live/{VID}"])
def test_video_id_parsing(text):
    assert parse_video_id(text) == VID


def test_bad_link():
    with pytest.raises(ClipperError):
        parse_video_id("https://example.com/nothing")


def test_error_explanations():
    from googleapiclient.errors import HttpError
    import httplib2

    def make(status, reason, message="m"):
        body = json.dumps({"error": {"message": message, "errors": [{"reason": reason}]}}).encode()
        return HttpError(httplib2.Response({"status": status}), body)

    assert "quota" in explain_http_error(make(403, "quotaExceeded")).lower()
    assert "Enable both" in explain_http_error(make(403, "accessNotConfigured", "YouTube Data API has not been used in project 1"))
    assert "sign-in expired" in explain_http_error(make(401, "authError"))


def test_ai_prompt_stays_small():
    cands = [{"id": i, "start_hms": "0:00", "end_hms": "0:40", "text": "word " * 1000,
              "chat_sample": ["lol " * 30] * 12} for i in range(1, 36)]
    prompt = llm.build_prompt(cands[: llm.MAX_CANDIDATES])
    assert len(prompt) < 16000  # roughly 4,000 tokens, under Groq's free 8K tokens/minute


def test_fewer_moments_than_asked_is_explained(tmp_path):
    yt, an = services(RoutingHttp(_routes()))
    result = pipeline.analyze(VID, yt, an, _opts(tmp_path, clips=30), log=lambda *_: None)
    if len(result["clips"]) < 30:
        assert any("moments stood out" in n for n in result["notes"])
