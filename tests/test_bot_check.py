"""YouTube's bot check: honest wording, clean text, and no repeated asking while it lasts."""

import pytest

from clipper import probe


def test_ansi_colour_codes_are_removed():
    raw = "\x1b[0;31mERROR:\x1b[0m [youtube] abc: Sign in to confirm you're not a bot."
    text = probe.friendly_error(raw)
    assert "\x1b" not in text and "[0;31m" not in text and "ERROR: [youtube] abc" in text
    assert "several hours" in text


def test_a_bot_check_pauses_asking_youtube():
    assert probe.block_wait_hours() == 0
    probe.friendly_error("Sign in to confirm you're not a bot")
    assert 2.5 < probe.block_wait_hours() <= 3.0
    with pytest.raises(probe.ProbeError, match="limiting this laptop"):
        probe.probe_url("https://youtu.be/abc", None, None)


def test_other_errors_do_not_start_a_pause():
    probe.friendly_error("Private video")
    assert probe.block_wait_hours() == 0
