"""Logging, ffmpeg/ffprobe helpers and time formatting."""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
from pathlib import Path

log = logging.getLogger("clipper")


def setup_logging(verbose: bool = False) -> None:
    if log.handlers:
        log.setLevel(logging.DEBUG if verbose else logging.INFO)
        return
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("[clipper %(asctime)s] %(message)s", "%H:%M:%S"))
    log.addHandler(handler)
    log.setLevel(logging.DEBUG if verbose else logging.INFO)
    log.propagate = False


def find_tool_folders(local_appdata: str | None = None) -> list[Path]:
    """Folders where winget puts ffmpeg and deno when its 'Links' shortcuts are missing (Windows)."""
    base = local_appdata or os.environ.get("LOCALAPPDATA")
    if not base:
        return []
    found: list[Path] = []
    links = Path(base) / "Microsoft" / "WinGet" / "Links"
    if links.is_dir():
        found.append(links)
    packages = Path(base) / "Microsoft" / "WinGet" / "Packages"
    if packages.is_dir():
        for exe in ("ffmpeg.exe", "deno.exe"):
            for hit in sorted(packages.glob(f"*/**/{exe}"), reverse=True):  # newest version first
                if hit.parent not in found:
                    found.append(hit.parent)
                break
    return found


def add_tool_folders_to_path(local_appdata: str | None = None) -> list[Path]:
    """Put winget's ffmpeg/deno folders on PATH for this process, so a fresh window finds them."""
    current = os.environ.get("PATH", "")
    parts = [p.lower() for p in current.split(os.pathsep)]
    added = [f for f in find_tool_folders(local_appdata) if str(f).lower() not in parts]
    if added:
        os.environ["PATH"] = os.pathsep.join([str(f) for f in added] + [current])
    return added


def require_tool(name: str) -> str:
    """Return the full path of ffmpeg/ffprobe or raise a clear error."""
    path = shutil.which(name)
    if not path:
        raise RuntimeError(
            f"'{name}' was not found. Install FFmpeg and make sure it is on PATH "
            "(Windows: winget install Gyan.FFmpeg, then reopen the terminal)."
        )
    return path


def run(cmd: list[str], cwd: str | Path | None = None) -> subprocess.CompletedProcess:
    """Run a command, raise RuntimeError with the tail of stderr on failure."""
    log.debug("run: %s", " ".join(str(c) for c in cmd))
    proc = subprocess.run(
        [str(c) for c in cmd],
        cwd=str(cwd) if cwd else None,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if proc.returncode != 0:
        tail = proc.stderr.decode("utf-8", "replace")[-1500:]
        raise RuntimeError(f"{Path(str(cmd[0])).name} failed (exit {proc.returncode}):\n{tail}")
    return proc


def ffprobe(path: str | Path) -> dict:
    """Return duration, width, height, has_audio for a media file."""
    proc = run([
        require_tool("ffprobe"), "-v", "error", "-print_format", "json",
        "-show_format", "-show_streams", str(path),
    ])
    data = json.loads(proc.stdout.decode("utf-8", "replace"))
    out = {"duration": 0.0, "width": 0, "height": 0, "has_audio": False, "has_video": False}
    try:
        out["duration"] = float(data.get("format", {}).get("duration") or 0.0)
    except ValueError:
        pass
    for stream in data.get("streams", []):
        kind = stream.get("codec_type")
        if kind == "video" and not out["has_video"]:
            if stream.get("disposition", {}).get("attached_pic"):
                continue
            out["has_video"] = True
            width, height = int(stream.get("width") or 0), int(stream.get("height") or 0)
            rotation = 0
            for side in stream.get("side_data_list", []) or []:
                if "rotation" in side:
                    rotation = int(float(side["rotation"]))
            if abs(rotation) in (90, 270):
                width, height = height, width
            out["width"], out["height"] = width, height
            if not out["duration"]:
                try:
                    out["duration"] = float(stream.get("duration") or 0.0)
                except ValueError:
                    pass
        elif kind == "audio":
            out["has_audio"] = True
    return out


def even(value: float) -> int:
    """Round to the nearest even integer, at least 2 (libx264 + yuv420p need even sizes)."""
    number = int(round(value))
    if number % 2:
        number += 1
    return max(2, number)


def fmt_time(seconds: float) -> str:
    """12.5 -> '00:00:12.500'."""
    seconds = max(0.0, float(seconds))
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    rest = seconds - hours * 3600 - minutes * 60
    return f"{hours:02d}:{minutes:02d}:{rest:06.3f}"


def safe_name(text: str, limit: int = 60) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("._")
    return (cleaned or "video")[:limit]


def write_json(path: str | Path, data) -> None:
    Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def read_json(path: str | Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))
