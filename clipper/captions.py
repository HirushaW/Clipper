"""Step 7a: build .ass (burned in) and .srt (side file) captions from word timestamps."""

from __future__ import annotations

import sys
from pathlib import Path

from .config import COLORS

MAX_WORDS = 3
PAUSE = 0.4
BREAK_CHARS = ".,!?;:…"


def default_font() -> tuple[str, bool]:
    """Heavy font: Arial Black on Windows/macOS, DejaVu Sans Bold elsewhere (Linux, Colab)."""
    if sys.platform.startswith("win") or sys.platform == "darwin":
        return "Arial Black", False
    return "DejaVu Sans", True


def clip_words(words: list[dict], clip_start: float, clip_end: float) -> list[dict]:
    """Keep the words inside the clip and move their times to the clip clock (0 = clip start)."""
    duration = clip_end - clip_start
    out = []
    previous_end = 0.0
    inside_tag = False
    for word in sorted(words, key=lambda w: w["start"]):
        token = str(word.get("word", "")).strip()
        # sound tags like [screaming] or [Music] are not speech
        if token.startswith("[") or inside_tag:
            inside_tag = not token.endswith("]")
            continue
        token = token.replace("♪", "").strip()
        if not token:
            continue
        start = word["start"] - clip_start
        end = word["end"] - clip_start
        if end <= 0 or start >= duration:
            continue
        start = max(0.0, start, previous_end)
        end = min(duration, max(end, start + 0.05))
        if end - start < 0.02:
            continue
        out.append({"start": start, "end": end, "word": token})
        previous_end = end
    return out


def group_words(words: list[dict]) -> list[list[dict]]:
    """Groups of 1-3 words, broken on punctuation or pauses longer than 0.4 s."""
    groups: list[list[dict]] = []
    current: list[dict] = []
    for word in words:
        if current:
            previous = current[-1]
            if (
                len(current) >= MAX_WORDS
                or previous["word"][-1:] in BREAK_CHARS
                or word["start"] - previous["end"] > PAUSE
            ):
                groups.append(current)
                current = []
        current.append(word)
    if current:
        groups.append(current)
    return groups


def caption_events(words: list[dict], clip_start: float, clip_end: float) -> list[dict]:
    """One event per spoken word: the whole group is shown and the current word is highlighted.

    Events never overlap, show at most 3 words, and use times relative to the clip start.
    """
    local = clip_words(words, clip_start, clip_end)
    groups = group_words(local)
    events = []
    for g_index, group in enumerate(groups):
        group_end = group[-1]["end"]
        if g_index + 1 < len(groups):
            # hold the caption a moment after the last word, but never into the next group
            group_end = min(max(group_end, group[-1]["start"] + 0.25), groups[g_index + 1][0]["start"])
        for index, word in enumerate(group):
            start = word["start"]
            end = group[index + 1]["start"] if index + 1 < len(group) else group_end
            if end - start < 0.02:
                continue
            events.append({
                "start": round(start, 3),
                "end": round(end, 3),
                "words": [w["word"] for w in group],
                "active": index,
            })
    return events


def _ass_time(seconds: float) -> str:
    centis = int(round(max(0.0, seconds) * 100))
    hours, rest = divmod(centis, 360000)
    minutes, rest = divmod(rest, 6000)
    secs, centis = divmod(rest, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{centis:02d}"


def _srt_time(seconds: float) -> str:
    millis = int(round(max(0.0, seconds) * 1000))
    hours, rest = divmod(millis, 3600000)
    minutes, rest = divmod(rest, 60000)
    secs, millis = divmod(rest, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def _escape(text: str) -> str:
    return text.replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ")


def _wrap_title(text: str, width: int = 22, max_lines: int = 3) -> str:
    words = _escape(text).split()
    lines, line = [], ""
    for word in words:
        if line and len(line) + 1 + len(word) > width:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    if line:
        lines.append(line)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1].rstrip(".,") + "..."
    return "\\N".join(lines)


def build_ass(events: list[dict], out_w: int, out_h: int, size: int = 80, color: str = "white",
              highlight: str = "yellow", position: str = "lower", seam_y: int | None = None,
              title: str | None = None, title_y: int | None = None, title_end: float | None = None) -> str:
    """Return the text of an ASS subtitle file sized for an out_w x out_h video."""
    font, bold = default_font()
    font_size = max(12, int(round(size * out_h / 1920.0)))
    outline = max(2, int(round(6 * out_h / 1920.0)))
    base, active = COLORS[color], COLORS[highlight]
    margin_side = int(out_w * 0.06)

    if seam_y is not None:
        alignment, margin_v, pos_tag = 5, 0, f"{{\\pos({out_w // 2},{int(seam_y)})}}"
    elif position == "upper":
        alignment, margin_v, pos_tag = 8, int(out_h * 0.12), ""
    elif position == "middle":
        alignment, margin_v, pos_tag = 5, 0, ""
    else:
        alignment, margin_v, pos_tag = 2, int(out_h * 0.22), ""

    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {out_w}",
        f"PlayResY: {out_h}",
        "WrapStyle: 0",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Title,{font},{max(12, int(round(62 * out_h / 1920.0)))},&H00FFFFFF,&H000000FF,&H00000000,&H64000000,"
        f"-1,0,0,0,100,100,0,0,1,{outline},2,5,{margin_side},{margin_side},0,1",
        f"Style: Default,{font},{font_size},&H00{base},&H000000FF,&H00000000,&H64000000,"
        f"{-1 if bold else 0},0,0,0,100,100,0,0,1,{outline},2,{alignment},{margin_side},{margin_side},{margin_v},1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    if title and title_y is not None:
        end = title_end if title_end else max([e["end"] for e in events] + [1.0]) + 30.0
        lines.append(
            f"Dialogue: 0,{_ass_time(0.0)},{_ass_time(end)},Title,,0,0,0,,"
            f"{{\\pos({out_w // 2},{int(title_y)})}}{_wrap_title(title)}"
        )
    for event in events:
        parts = []
        for index, word in enumerate(event["words"]):
            text = _escape(word)
            if index == event["active"]:
                parts.append(f"{{\\c&H{active}&}}{text}{{\\c&H{base}&}}")
            else:
                parts.append(text)
        lines.append(
            f"Dialogue: 0,{_ass_time(event['start'])},{_ass_time(event['end'])},Default,,0,0,0,,"
            f"{pos_tag}{' '.join(parts)}"
        )
    return "\n".join(lines) + "\n"


def build_srt(words: list[dict], clip_start: float, clip_end: float) -> str:
    """Plain SRT (one entry per 1-3 word group) for platforms that accept caption uploads."""
    groups = group_words(clip_words(words, clip_start, clip_end))
    blocks = []
    for index, group in enumerate(groups, 1):
        end = group[-1]["end"]
        if index < len(groups):
            end = min(end, groups[index][0]["start"])
        end = max(end, group[0]["start"] + 0.05)
        blocks.append(
            f"{index}\n{_srt_time(group[0]['start'])} --> {_srt_time(end)}\n"
            f"{' '.join(w['word'] for w in group)}\n"
        )
    return "\n".join(blocks)


def write_captions(words: list[dict], clip_start: float, clip_end: float, ass_path: str | Path,
                   srt_path: str | Path, out_w: int, out_h: int, **style) -> int:
    """Write both files. Returns the number of caption events (0 means nothing to burn in)."""
    events = caption_events(words, clip_start, clip_end)
    style.setdefault("title_end", max(0.1, clip_end - clip_start))
    Path(ass_path).write_text(build_ass(events, out_w, out_h, **style), encoding="utf-8")
    Path(srt_path).write_text(build_srt(words, clip_start, clip_end), encoding="utf-8")
    return len(events)
