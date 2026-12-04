"""Small helpers shared by every step: logging, ffmpeg/ffprobe calls, time formatting."""
from __future__ import annotations

import json
import logging
import shutil
import subprocess
from pathlib import Path
from typing import Sequence

log = logging.getLogger("clipper")


def setup_logging(verbose: bool = False) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )


def require_binary(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise RuntimeError(
            f"'{name}' was not found. Install FFmpeg and make sure '{name}' works in a terminal "
            "(Windows: `winget install Gyan.FFmpeg`, then reopen the terminal)."
        )
    return path


def run(cmd: Sequence[str], cwd: str | Path | None = None, capture: bool = True) -> subprocess.CompletedProcess:
    """Run a command and raise a readable error if it fails."""
    log.debug("run: %s", " ".join(map(str, cmd)))
    proc = subprocess.run(
        [str(c) for c in cmd],
        cwd=str(cwd) if cwd else None,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.PIPE if capture else None,
    )
    if proc.returncode != 0:
        err = (proc.stderr or b"").decode("utf-8", "replace")[-3000:]
        raise RuntimeError(f"Command failed ({proc.returncode}): {' '.join(map(str, cmd[:6]))} ...\n{err}")
    return proc


def ffprobe(path: str | Path) -> dict:
    require_binary("ffprobe")
    out = run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)])
    return json.loads(out.stdout)


def media_duration(path: str | Path) -> float:
    return float(ffprobe(path)["format"]["duration"])


def video_size(path: str | Path) -> tuple[int, int]:
    for s in ffprobe(path)["streams"]:
        if s.get("codec_type") == "video":
            w, h = int(s["width"]), int(s["height"])
            rot = int(s.get("tags", {}).get("rotate", 0) or 0)
            for sd in s.get("side_data_list", []) or []:
                if "rotation" in sd:
                    rot = int(sd["rotation"])
            return (h, w) if abs(rot) in (90, 270) else (w, h)
    raise RuntimeError(f"No video stream in {path}")


def has_audio(path: str | Path) -> bool:
    return any(s.get("codec_type") == "audio" for s in ffprobe(path)["streams"])


def even(x: float) -> int:
    """Round to the nearest even integer (libx264 + yuv420p needs even sizes)."""
    n = int(round(x))
    return n if n % 2 == 0 else n + 1


def hhmmss(seconds: float) -> str:
    seconds = max(0.0, seconds)
    h, rem = divmod(int(seconds), 3600)
    m, s = divmod(rem, 60)
    return f"{h:d}:{m:02d}:{s:02d}" if h else f"{m:d}:{s:02d}"


def slugify(text: str, max_len: int = 60) -> str:
    keep = "".join(c if c.isalnum() or c in "-_ " else " " for c in text)
    return "_".join(keep.split())[:max_len] or "video"
