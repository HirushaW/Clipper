"""Parse caption files (SRT, WebVTT, SBV) into clean cues with start/end seconds."""

from __future__ import annotations

import html
import re

from .timeutil import parse_timestamp

_TAG_RE = re.compile(r"<[^>]+>")
_ARROW_RE = re.compile(r"^\s*([\d:.,]+)\s*-->\s*([\d:.,]+)")
_SBV_RE = re.compile(r"^\s*(\d+:\d{2}:\d{2}\.\d{3}),(\d+:\d{2}:\d{2}\.\d{3})\s*$")


def _clean(text: str) -> str:
    text = _TAG_RE.sub("", text)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _blocks(text: str) -> list[list[str]]:
    text = text.replace("\ufeff", "").replace("\r\n", "\n").replace("\r", "\n")
    return [b.split("\n") for b in re.split(r"\n\s*\n", text) if b.strip()]


def _parse_arrow_blocks(text: str) -> list[dict]:
    """SRT and WebVTT: a 'start --> end' line starts a cue; its text runs until an empty line.

    Line based on purpose: YouTube's automatic WebVTT puts a line holding only a space inside
    a cue, so splitting on 'blank-looking' lines would cut cues in half.
    """
    lines = text.replace("\ufeff", "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    cues: list[dict] = []
    current = None
    for index, line in enumerate(lines):
        match = _ARROW_RE.match(line)
        if match:
            try:
                start = parse_timestamp(match.group(1))
                end = parse_timestamp(match.group(2))
            except ValueError:
                current = None
                continue
            current = {"start": start, "end": max(end, start), "lines": []}
            cues.append(current)
            continue
        if line == "":
            current = None
            continue
        if current is None:
            continue  # WEBVTT header, NOTE blocks, SRT index numbers
        following = lines[index + 1] if index + 1 < len(lines) else ""
        if line.strip().isdigit() and _ARROW_RE.match(following):
            continue  # SRT index number of the next cue (file without blank lines)
        current["lines"].append(line)
    return cues


def _parse_sbv(text: str) -> list[dict]:
    cues = []
    for lines in _blocks(text):
        match = _SBV_RE.match(lines[0])
        if not match:
            continue
        start, end = parse_timestamp(match.group(1)), parse_timestamp(match.group(2))
        cues.append({"start": start, "end": max(end, start), "lines": lines[1:]})
    return cues


def parse_captions(text: str) -> list[dict]:
    """Return [{'start', 'end', 'text'}] sorted by time, with YouTube's rolling duplicates removed.

    YouTube's automatic WebVTT repeats the previous line at the top of each cue and adds
    10 ms 'flash' cues. We keep only lines that were not shown in the previous cue.
    """
    if not text or not text.strip():
        return []
    if "-->" in text:
        raw = _parse_arrow_blocks(text)
    else:
        raw = _parse_sbv(text)
    raw.sort(key=lambda c: (c["start"], c["end"]))

    cues: list[dict] = []
    previous_lines: list[str] = []
    for cue in raw:
        lines = [_clean(l) for l in cue["lines"]]
        lines = [l for l in lines if l]
        flash = cue["end"] - cue["start"] < 0.05
        if len(lines) > 1 or flash:
            new_lines = [l for l in lines if l not in previous_lines]
        else:
            new_lines = lines  # a single normal line may legitimately repeat ("yeah", "yeah")
        if lines:
            previous_lines = lines
        if not new_lines:
            continue
        if flash:
            continue  # 10 ms cue: YouTube's rolling-caption artefact, its text is shown elsewhere
        cues.append({"start": round(cue["start"], 3), "end": round(cue["end"], 3), "text": " ".join(new_lines)})
    return cues


def text_between(cues: list[dict], start: float, end: float) -> str:
    """All caption text whose cue overlaps [start, end)."""
    return " ".join(c["text"] for c in cues if c["end"] > start and c["start"] < end).strip()


_WORD_TAG_RE = re.compile(r"<(\d+:\d{2}:\d{2}\.\d{3}|\d{2}:\d{2}\.\d{3})>")


def parse_vtt_words(text: str) -> list[dict]:
    """Word timings from YouTube's automatic WebVTT, which tags each word with its start time:
    'so<00:00:01.240><c> today</c><00:00:01.600><c> we</c>'. Returns [{'start','end','word'}].
    Files without these tags (most SRT/VTT files) give an empty list."""
    if not text or "<c>" not in text:
        return []
    words: list[dict] = []
    for cue in _parse_arrow_blocks(text):
        for line in cue["lines"]:
            if not _WORD_TAG_RE.search(line):
                continue  # the repeated previous line has no tags
            pieces = _WORD_TAG_RE.split(line)
            # pieces = [first words, ts1, words1, ts2, words2, ...]
            timed = [(cue["start"], pieces[0])]
            for index in range(1, len(pieces) - 1, 2):
                try:
                    timed.append((parse_timestamp(pieces[index]), pieces[index + 1]))
                except ValueError:
                    continue
            for position, (start, chunk) in enumerate(timed):
                token = _clean(chunk)
                if not token:
                    continue
                end = timed[position + 1][0] if position + 1 < len(timed) else cue["end"]
                words.append({"start": round(start, 3), "end": round(max(end, start + 0.05), 3), "word": token})
    words.sort(key=lambda w: w["start"])
    out: list[dict] = []
    for word in words:
        if out and abs(out[-1]["start"] - word["start"]) < 1e-3 and out[-1]["word"] == word["word"]:
            continue
        if out and out[-1]["end"] > word["start"]:
            out[-1]["end"] = max(out[-1]["start"] + 0.02, word["start"])
        out.append(word)
    return out
