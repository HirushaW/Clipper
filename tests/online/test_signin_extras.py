import json
import sys
import types
from urllib.parse import parse_qs, urlparse

import pytest

from clipper.online import public_extras, youtube_api
from clipper.online.youtube_api import SCOPES, ClipperError
from fakes import RoutingHttp, error, services

DESKTOP = {"installed": {"client_id": "123.apps.googleusercontent.com", "client_secret": "s",
                         "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                         "token_uri": "https://oauth2.googleapis.com/token",
                         "redirect_uris": ["http://localhost"]}}


def test_client_config_checks(tmp_path):
    assert youtube_api.load_client_config(json.dumps(DESKTOP))["installed"]["client_id"]
    path = tmp_path / "client.json"
    path.write_text(json.dumps(DESKTOP))
    assert youtube_api.load_client_config(str(path))
    with pytest.raises(ClipperError, match="Desktop app"):
        youtube_api.load_client_config(json.dumps({"web": {"client_id": "x"}}))
    with pytest.raises(ClipperError, match="not valid JSON"):
        youtube_api.load_client_config("{oops")
    with pytest.raises(ClipperError):
        youtube_api.load_client_config(json.dumps({"type": "service_account"}))


def test_sign_in_url_has_pkce_offline_and_both_scopes():
    flow, url = youtube_api.start_sign_in(DESKTOP)
    q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
    assert url.startswith("https://accounts.google.com/o/oauth2/auth?")
    assert q["redirect_uri"] == "http://localhost"
    assert q["access_type"] == "offline" and q["prompt"] == "consent"
    assert q["code_challenge_method"] == "S256" and q["code_challenge"]
    assert set(q["scope"].split()) == set(SCOPES)
    assert flow.code_verifier


def _finish(monkeypatch, pasted, scope):
    """Run the real oauthlib token exchange; only the HTTP POST to Google is faked."""
    import requests

    flow, _ = youtube_api.start_sign_in(DESKTOP)
    seen = {}

    def fake_request(method, url, data=None, **kwargs):
        seen["method"], seen["token_url"] = method, url
        seen.update(parse_qs(data) if isinstance(data, str) else {k: [v] for k, v in (data or {}).items()})
        response = requests.Response()
        response.status_code = 200
        response.headers["Content-Type"] = "application/json"
        response.url = url
        response.request = requests.Request(method, url, data=data).prepare()
        response._content = json.dumps({"access_token": "a", "refresh_token": "r", "token_type": "Bearer",
                                        "expires_in": 3599, "scope": scope}).encode()
        return response

    monkeypatch.setattr(flow.oauth2session, "request", fake_request)
    creds = youtube_api.finish_sign_in(flow, pasted)
    seen = {k: (v[0] if isinstance(v, list) else v) for k, v in seen.items()}
    return creds, seen, flow


def test_finish_sign_in_from_pasted_address(monkeypatch):
    pasted = "http://localhost/?state=xyz&code=4/0ABC-def&scope=" + "%20".join(SCOPES)
    creds, seen, flow = _finish(monkeypatch, pasted, " ".join(SCOPES))
    assert seen["method"] == "POST" and seen["grant_type"] == "authorization_code"
    assert seen["code"] == "4/0ABC-def" and seen["code_verifier"] == flow.code_verifier
    assert seen["redirect_uri"] == "http://localhost"
    assert seen["token_url"] == "https://oauth2.googleapis.com/token"
    assert creds.token == "a" and creds.refresh_token == "r"
    back = youtube_api.credentials_from_json(youtube_api.credentials_to_json(creds))
    assert back is not None and back.refresh_token == "r"


def test_finish_sign_in_bare_code_and_missing_analytics_is_ok(monkeypatch, capsys):
    creds, seen, _ = _finish(monkeypatch, " 4/0AXYZ1234567890abcdef ", SCOPES[0])
    assert seen["code"] == "4/0AXYZ1234567890abcdef"
    assert "Analytics permission was not ticked" in capsys.readouterr().out


def test_finish_sign_in_missing_youtube_scope_fails(monkeypatch):
    with pytest.raises(ClipperError, match="YouTube permission"):
        _finish(monkeypatch, "http://localhost/?code=c", SCOPES[1])


@pytest.mark.parametrize("pasted, match", [
    ("", "Nothing was pasted"),
    ("http://localhost/?error=access_denied", "refused"),
    ("http://localhost/?state=1", "no 'code='"),
    ("hirusha@gmail.com", "email address"),
    ("abc", "doesn't look like"),
])
def test_bad_pastes(pasted, match):
    flow, _ = youtube_api.start_sign_in(DESKTOP)
    with pytest.raises(ClipperError, match=match):
        youtube_api.finish_sign_in(flow, pasted)


def test_choose_track():
    tracks = [{"id": "a", "language": "en", "kind": "ASR", "status": "serving", "is_draft": False},
              {"id": "b", "language": "en", "kind": "standard", "status": "serving", "is_draft": False},
              {"id": "c", "language": "si", "kind": "ASR", "status": "serving", "is_draft": False},
              {"id": "d", "language": "en", "kind": "standard", "status": "failed", "is_draft": False}]
    assert youtube_api.choose_track(tracks, "en")["id"] == "b"
    assert youtube_api.choose_track(tracks, "si")["id"] == "c"
    assert youtube_api.choose_track(tracks[3:], "en") is None


# ---------------------------------------------------------------- live chat recorder

def test_live_chat_recorder(tmp_path, monkeypatch):
    calls = {"n": 0}

    def videos(q):
        return 200, {"items": [{"id": "abcDEF12345", "snippet": {"channelId": "UCme", "liveBroadcastContent": "live"},
                                "contentDetails": {"duration": "P0D"},
                                "liveStreamingDetails": {"actualStartTime": "2026-12-01T10:00:00Z",
                                                         "activeLiveChatId": "CHAT1"}}]}

    def messages(q):
        calls["n"] += 1
        assert q["liveChatId"] == "CHAT1" and q["part"] == "snippet"
        if calls["n"] == 1:
            assert "pageToken" not in q
            return 200, {"pollingIntervalMillis": 2000, "nextPageToken": "T2", "items": [
                {"id": "m1", "snippet": {"publishedAt": "2026-12-01T10:00:30Z", "displayMessage": "hi", "type": "textMessageEvent"}},
                {"id": "m2", "snippet": {"publishedAt": "2026-12-01T10:01:00.5Z", "displayMessage": "wow", "type": "superChatEvent"}}]}
        assert q["pageToken"] == "T2"
        return 200, {"nextPageToken": "T3", "offlineAt": "2026-12-01T11:00:00Z", "items": [
            {"id": "m2", "snippet": {"publishedAt": "2026-12-01T10:01:00.5Z", "displayMessage": "wow", "type": "superChatEvent"}},
            {"id": "m3", "snippet": {"publishedAt": "2026-12-01T10:02:00Z", "displayMessage": "!clip", "type": "textMessageEvent"}}]}

    sleeps = []
    monkeypatch.setattr(youtube_api.time, "sleep", lambda s: sleeps.append(s))
    yt, _ = services(RoutingHttp([("GET", "/youtube/v3/videos", videos),
                                  ("GET", "/youtube/v3/liveChat/messages", messages)]))
    out = tmp_path / "chat.jsonl"
    saved = youtube_api.record_live_chat(yt, "abcDEF12345", out, log=lambda *_: None)
    lines = [json.loads(l) for l in out.read_text().splitlines()]
    assert saved == 3 and [l["t"] for l in lines] == [30.0, 60.5, 120.0]
    assert lines[1]["paid"] is True and lines[2]["text"] == "!clip"
    assert sleeps == [10.0]  # waited between calls, at least the 10 s minimum


def test_live_chat_recorder_needs_live_stream(tmp_path):
    def videos(q):
        return 200, {"items": [{"id": "abcDEF12345", "snippet": {}, "contentDetails": {}, "liveStreamingDetails": {}}]}

    yt, _ = services(RoutingHttp([("GET", "/youtube/v3/videos", videos)]))
    with pytest.raises(ClipperError, match="no active live chat"):
        youtube_api.record_live_chat(yt, "abcDEF12345", tmp_path / "c.jsonl")


def test_live_chat_recorder_stops_when_chat_ends(tmp_path, monkeypatch):
    def videos(q):
        return 200, {"items": [{"id": "abcDEF12345", "snippet": {}, "contentDetails": {},
                                "liveStreamingDetails": {"activeLiveChatId": "C", "actualStartTime": "2026-12-01T10:00:00Z"}}]}

    monkeypatch.setattr(youtube_api.time, "sleep", lambda s: None)
    yt, _ = services(RoutingHttp([("GET", "/youtube/v3/videos", videos),
                                  ("GET", "/youtube/v3/liveChat/messages", lambda q: error(403, "liveChatEnded"))]))
    assert youtube_api.record_live_chat(yt, "abcDEF12345", tmp_path / "c.jsonl", log=lambda *_: None) == 0


# ---------------------------------------------------------------- yt-dlp extras (fake yt_dlp module)

def _fake_ytdlp(monkeypatch, info=None, fail=None):
    created = []

    class FakeYDL:
        def __init__(self, params):
            self.params = params
            created.append(params)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download=True):
            if fail:
                raise Exception(fail)
            return info

        def download(self, urls):
            outdir = self.params["outtmpl"]["default"].rsplit("/", 1)[0]
            langs = self.params["subtitleslangs"]
            for lang in langs:
                ext = "json" if lang == "live_chat" else "vtt"
                open(f"{outdir}/abcDEF12345.{lang}.{ext}", "w").write("x")

    module = types.SimpleNamespace(YoutubeDL=FakeYDL)
    monkeypatch.setitem(sys.modules, "yt_dlp", module)
    return created


def test_public_extras_never_download_video(tmp_path, monkeypatch):
    info = {"heatmap": [{"start_time": 0, "end_time": 1, "value": 1}],
            "subtitles": {"live_chat": [{}]}, "automatic_captions": {"en": [{}], "en-orig": [{}], "fr": [{}]}}
    created = _fake_ytdlp(monkeypatch, info)
    out = public_extras.fetch_public_extras("abcDEF12345", tmp_path, want_chat=True, want_captions=True)
    assert out["error"] is None and out["heatmap"]
    assert out["chat_file"].endswith("abcDEF12345.live_chat.json")
    assert out["captions_file"].endswith("abcDEF12345.en-orig.vtt")
    assert all(p["skip_download"] is True for p in created)
    assert "cookiefile" not in str(created) and "cookiesfrombrowser" not in str(created)


def test_public_extras_bot_check_is_soft(tmp_path, monkeypatch):
    _fake_ytdlp(monkeypatch, fail="ERROR: [youtube] x: Sign in to confirm you're not a bot")
    out = public_extras.fetch_public_extras("abcDEF12345", tmp_path)
    assert "not a bot" in out["error"] and out["chat_file"] is None
