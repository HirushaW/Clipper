"""YouTube's bot check: try other players, clean the error text."""

import pytest

from clipper import probe


def test_ansi_colour_codes_are_removed():
    raw = "\x1b[0;31mERROR:\x1b[0m [youtube] abc: Sign in to confirm you're not a bot."
    text = probe.friendly_error(raw)
    assert "\x1b" not in text and "[0;31m" not in text and "ERROR: [youtube] abc" in text
    assert "[0;31mERROR" not in probe.clean("[0;31mERROR:[0m x")


def test_next_player_is_tried_and_remembered(monkeypatch):
    monkeypatch.setattr(probe, "_working", {"client": None})
    monkeypatch.setattr(probe, "RETRY_PAUSE", 0)
    seen = []

    def action(options):
        client = (options.get("extractor_args") or {}).get("youtube", {}).get("player_client", [None])[0]
        seen.append(client)
        if client != "web_safari":
            raise RuntimeError("ERROR: Sign in to confirm you're not a bot")
        return "ok"

    assert probe.with_clients(None, dict, action) == "ok"
    assert seen == [None, "tv", "web_safari"]
    seen.clear()
    assert probe.with_clients(None, dict, action) == "ok"
    assert seen == ["web_safari"]                    # the working player goes first next time


def test_other_errors_are_not_retried(monkeypatch):
    monkeypatch.setattr(probe, "_working", {"client": None})
    calls = []

    def action(options):
        calls.append(1)
        raise RuntimeError("Private video")

    with pytest.raises(RuntimeError):
        probe.with_clients(None, dict, action)
    assert len(calls) == 1


def test_gives_up_after_two_laps(monkeypatch):
    monkeypatch.setattr(probe, "_working", {"client": None})
    monkeypatch.setattr(probe, "RETRY_PAUSE", 0)
    calls = []

    def action(options):
        calls.append(1)
        raise RuntimeError("Sign in to confirm you're not a bot")

    with pytest.raises(RuntimeError):
        probe.with_clients(None, dict, action)
    assert len(calls) == 2 * len(probe.CLIENT_CHAIN)
