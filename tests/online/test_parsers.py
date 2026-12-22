import json

import pytest

from clipper.online import chat, timeutil, transcript


def test_iso_duration():
    assert timeutil.parse_iso_duration("PT3H2M10S") == 10930
    assert timeutil.parse_iso_duration("PT45S") == 45
    assert timeutil.parse_iso_duration("P1DT1M") == 86460
    assert timeutil.parse_iso_duration("P0D") == 0
    assert timeutil.parse_iso_duration("") == 0
    assert timeutil.parse_iso_duration("nonsense") == 0


def test_rfc3339_and_hms():
    a = timeutil.parse_rfc3339("2026-12-01T14:03:22.1234567Z")
    b = timeutil.parse_rfc3339("2026-12-01T14:03:20+00:00")
    assert round((a - b).total_seconds(), 3) == 2.123
    assert timeutil.parse_rfc3339("bad") is None
    assert timeutil.fmt_hms(3725.9) == "1:02:05"
    assert timeutil.fmt_hms(65) == "1:05"
    assert timeutil.fmt_hms(-3) == "0:00"


def test_timestamps():
    assert timeutil.parse_timestamp("01:02:03,450") == pytest.approx(3723.45)
    assert timeutil.parse_timestamp("02:03.5") == pytest.approx(123.5)
    with pytest.raises(ValueError):
        timeutil.parse_timestamp("ab:cd")


SRT = """1
00:00:01,000 --> 00:00:03,500
hello everyone

2
00:00:03,500 --> 00:00:05,000
yeah

3
00:00:05,000 --> 00:00:06,000
yeah
"""

YOUTUBE_AUTO_VTT = """WEBVTT
Kind: captions
Language: en

00:00:00.000 --> 00:00:02.869 align:start position:0%
 
hello<00:00:00.480><c> everyone</c>

00:00:02.869 --> 00:00:02.879 align:start position:0%
hello everyone
 

00:00:02.879 --> 00:00:05.000 align:start position:0%
hello everyone
welcome<00:00:03.200><c> back</c><00:00:03.600><c> [Laughter]</c>

00:00:05.000 --> 00:00:05.010 align:start position:0%
welcome back [Laughter]
 
"""

SBV = """0:00:01.000,0:00:03.000
first line

0:00:03.000,0:00:04.500
second &amp; last
"""


def test_srt_keeps_repeated_single_lines():
    cues = transcript.parse_captions(SRT)
    assert [c["text"] for c in cues] == ["hello everyone", "yeah", "yeah"]
    assert cues[0]["start"] == 1.0 and cues[0]["end"] == 3.5


def test_youtube_rolling_vtt_is_deduplicated():
    cues = transcript.parse_captions(YOUTUBE_AUTO_VTT)
    assert [c["text"] for c in cues] == ["hello everyone", "welcome back [Laughter]"]
    assert transcript.text_between(cues, 0, 10) == "hello everyone welcome back [Laughter]"


def test_sbv():
    cues = transcript.parse_captions(SBV)
    assert [c["text"] for c in cues] == ["first line", "second & last"]
    assert transcript.parse_captions("") == []


def _ytdlp_line(ms, text, paid=False):
    renderer = "liveChatPaidMessageRenderer" if paid else "liveChatTextMessageRenderer"
    return json.dumps({"replayChatItemAction": {"videoOffsetTimeMsec": str(ms), "actions": [
        {"addChatItemAction": {"item": {renderer: {"message": {"runs": [{"text": text},
                                                                        {"emoji": {"emojiId": "😂"}}]}}}}}]}})


def test_chat_both_formats(tmp_path):
    replay = tmp_path / "x.live_chat.json"
    replay.write_text("\n".join([_ytdlp_line(5000, "lol"), "garbage", _ytdlp_line(1000, "!clip", True), ""]),
                      encoding="utf-8")
    recorded = tmp_path / "rec.jsonl"
    recorded.write_text(json.dumps({"t": 3.5, "text": "W", "paid": False}) + "\n", encoding="utf-8")
    msgs = chat.read_chat(replay) + chat.read_chat(recorded)
    msgs.sort()
    assert msgs == [(1.0, "!clip😂", True), (3.5, "W", False), (5.0, "lol😂", False)]
    assert chat.clip_markers(msgs) == [1.0]
    assert chat.read_chat(tmp_path / "missing.json") == []
    sample = chat.sample_messages(msgs, 0, 10, delay=0)
    assert sample == ["W", "lol😂"]  # !clip commands are not shown as reactions
