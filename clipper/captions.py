"""Burned-in caption files (.ass for styled 'word pop' captions, .srt for uploading)."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

COLORS = {
    "white": "FFFFFF", "yellow": "FFE600", "green": "39FF14", "cyan": "00FFFF", "red": "FF3B30",
    "orange": "FF9500", "pink": "FF4FD8", "purple": "B388FF", "black": "000000",
}


def ass_color(name: str) -> str:
    """'yellow' or '#RRGGBB' -> ASS '&H00BBGGRR'."""
    hexv = COLORS.get(str(name).lower(), str(name).lstrip("#"))
    if len(hexv) != 6:
        hexv = "FFFFFF"
    r, g, b = hexv[0:2], hexv[2:4], hexv[4:6]
    return f"&H00{b}{g}{r}".upper()


def _ts_ass(t: float) -> str:
    t = max(0.0, t)
    cs = int(round(t * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h:d}:{m:02d}:{s:02d}.{cs:02d}"


def _ts_srt(t: float) -> str:
    ms = int(round(max(0.0, t) * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _clean(word: str) -> str:
    return word.replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ").strip()


def group_words(words: list, clip_start: float, clip_end: float, max_words: int = 3,
                max_gap: float = 0.4) -> list[list[dict]]:
    """Words (absolute times) -> chunks of <=max_words with times relative to the clip."""
    rel = []
    for w in words:
        if w["end"] <= clip_start or w["start"] >= clip_end:
            continue
        txt = _clean(w["word"])
        if not txt:
            continue
        rel.append({"start": max(0.0, w["start"] - clip_start), "end": min(clip_end, w["end"]) - clip_start,
                    "word": txt})
    chunks: list[list[dict]] = []
    cur: list[dict] = []
    for w in rel:
        if cur and (len(cur) >= max_words or w["start"] - cur[-1]["end"] > max_gap
                    or cur[-1]["word"][-1:] in ".?!,"):
            chunks.append(cur)
            cur = []
        cur.append(w)
    if cur:
        chunks.append(cur)
    return chunks


def build_ass(words: list, clip_start: float, clip_end: float, size: tuple[int, int], path: Path,
              position: str = "lower", font_scale: float = 1.0, color: str = "white",
              highlight: str = "yellow", max_words: int = 3, center_y: Optional[int] = None,
              uppercase: bool = True) -> int:
    """Write an .ass file; returns number of caption events."""
    W, H = size
    font_size = int(round(min(W, H) * 0.075 * font_scale))
    outline = max(3, font_size // 12)
    if position == "upper":
        align, margin_v = 8, int(H * 0.10)
    elif position == "middle":
        align, margin_v = 5, 0
    else:
        align, margin_v = 2, int(H * (0.22 if H > W else 0.10))
    base, hi = ass_color(color), ass_color(highlight)
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Clip,Arial Black,{font_size},{base},{base},&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,{outline},2,{align},{int(W*0.06)},{int(W*0.06)},{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    pos_tag = f"{{\\an5\\pos({W // 2},{center_y})}}" if center_y is not None else ""
    lines = []
    chunks = group_words(words, clip_start, clip_end, max_words=max_words)
    dur = clip_end - clip_start
    for ci, chunk in enumerate(chunks):
        next_start = chunks[ci + 1][0]["start"] if ci + 1 < len(chunks) else dur
        chunk_end = min(next_start, chunk[-1]["end"] + 0.6, dur)
        for k, w in enumerate(chunk):
            st = w["start"]
            en = chunk[k + 1]["start"] if k + 1 < len(chunk) else chunk_end
            if en - st < 0.05:
                continue
            parts = []
            for j, ww in enumerate(chunk):
                t = ww["word"].upper() if uppercase else ww["word"]
                parts.append(f"{{\\c{hi}}}{t}{{\\c{base}}}" if j == k else t)
            lines.append(f"Dialogue: 0,{_ts_ass(st)},{_ts_ass(en)},Clip,,0,0,0,,{pos_tag}{' '.join(parts)}")
    Path(path).write_text(header + "\n".join(lines) + "\n", encoding="utf-8")
    return len(lines)


def build_srt(segments: list, clip_start: float, clip_end: float, path: Path) -> None:
    out, n = [], 0
    for s in segments:
        if s["end"] <= clip_start or s["start"] >= clip_end:
            continue
        n += 1
        a = max(0.0, s["start"] - clip_start)
        b = min(clip_end, s["end"]) - clip_start
        out.append(f"{n}\n{_ts_srt(a)} --> {_ts_srt(b)}\n{s['text'].strip()}\n")
    Path(path).write_text("\n".join(out), encoding="utf-8")
