"""Step 1: get the video (yt-dlp download or local file), info.json and live chat."""

from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

from .config import Settings
from .utils import ffprobe, log, read_json, safe_name, write_json

INFO_KEYS = (
    "id", "title", "duration", "chapters", "heatmap", "uploader", "channel",
    "webpage_url", "was_live", "live_status", "width", "height",
)


def is_url(source: str) -> bool:
    return bool(re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", source.strip()))


def _find_chat(workdir: Path) -> Path | None:
    for path in sorted(workdir.glob("*.live_chat.json")):
        if path.stat().st_size > 0:
            return path
    return None


def _job(workdir: Path, video: Path, info: dict) -> dict:
    chat = _find_chat(workdir)
    return {
        "workdir": str(workdir),
        "video": str(video),
        "info": info,
        "chat": str(chat) if chat else None,
    }


def _ingest_local(source: str, out_root: Path) -> dict:
    path = Path(source).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Video file not found: {source}")
    stat = path.stat()
    digest = hashlib.sha1(f"{path.name}|{stat.st_size}|{int(stat.st_mtime)}".encode()).hexdigest()[:8]
    workdir = out_root / f"{safe_name(path.stem, 40)}_{digest}"
    workdir.mkdir(parents=True, exist_ok=True)
    info_path = workdir / "info.json"
    if info_path.exists():
        info = read_json(info_path)
        if Path(info.get("local_path", "")).is_file():
            log.info("Ingest: using cached info for local file %s", path.name)
            return _job(workdir, Path(info["local_path"]), info)
    probe = ffprobe(path)
    if not probe["has_video"]:
        raise ValueError(f"No video stream found in {path.name}")
    if probe["duration"] <= 0:
        raise ValueError(f"Could not read the duration of {path.name}")
    info = {
        "id": workdir.name,
        "title": path.stem,
        "duration": probe["duration"],
        "width": probe["width"],
        "height": probe["height"],
        "chapters": None,
        "heatmap": None,
        "local_path": str(path),
    }
    write_json(info_path, info)
    log.info("Ingest: local file %s (%.0f s, %dx%d)", path.name, probe["duration"], probe["width"], probe["height"])
    return _job(workdir, path, info)


def _ydl_options(settings: Settings, workdir: Path | None) -> dict:
    height = settings.max_height
    options = {
        "format": f"bv*[height<={height}]+ba/b[height<={height}]/bv*+ba/b",
        "merge_output_format": "mp4",
        "noplaylist": True,
        "quiet": True,
        "no_warnings": False,
        "noprogress": True,
        "ignoreerrors": False,
        "retries": 5,
        "fragment_retries": 5,
    }
    if workdir is not None:
        options["outtmpl"] = {"default": str(workdir / "video.%(ext)s")}
    if settings.cookies_from_browser:
        options["cookiesfrombrowser"] = (settings.cookies_from_browser,)
    if settings.cookies:
        options["cookiefile"] = settings.cookies
    return options


def _ingest_url(source: str, settings: Settings, out_root: Path) -> dict:
    try:
        import yt_dlp
    except ImportError as exc:
        raise RuntimeError('yt-dlp is not installed. Run: pip install -U "yt-dlp[default]"') from exc

    log.info("Ingest: reading video information from %s", source)
    try:
        with yt_dlp.YoutubeDL(_ydl_options(settings, None)) as ydl:
            meta = ydl.extract_info(source, download=False)
    except yt_dlp.utils.DownloadError as exc:
        raise RuntimeError(_friendly_error(str(exc))) from exc
    if meta.get("_type") == "playlist":
        entries = [e for e in (meta.get("entries") or []) if e]
        if not entries:
            raise RuntimeError("The link is a playlist with no playable video")
        meta = entries[0]
    if meta.get("is_live"):
        raise RuntimeError("This stream is still live. Wait until it ends, then clip the recording.")

    video_id = safe_name(str(meta.get("id") or "video"), 40)
    workdir = out_root / video_id
    workdir.mkdir(parents=True, exist_ok=True)
    video = workdir / "video.mp4"
    info_path = workdir / "info.json"

    if video.exists() and video.stat().st_size > 0 and info_path.exists():
        log.info("Ingest: already downloaded, skipping (%s)", workdir)
        return _job(workdir, video, read_json(info_path))

    log.info("Ingest: downloading '%s' (max height %d). Long streams take a while.",
             meta.get("title"), settings.max_height)
    url = meta.get("webpage_url") or source
    try:
        with yt_dlp.YoutubeDL(_ydl_options(settings, workdir)) as ydl:
            full = ydl.extract_info(url, download=True)
    except yt_dlp.utils.DownloadError as exc:
        raise RuntimeError(_friendly_error(str(exc))) from exc
    if full.get("_type") == "playlist":
        full = [e for e in full.get("entries") or [] if e][0]

    if not video.exists():
        others = [p for p in workdir.glob("video.*")
                  if p.suffix.lower() in (".mkv", ".webm", ".mov", ".m4v", ".flv")]
        if not others:
            raise RuntimeError("Download finished but no video file was produced")
        video = others[0]

    info = {key: full.get(key) for key in INFO_KEYS}
    if not info.get("duration"):
        info["duration"] = ffprobe(video)["duration"]
    probe = ffprobe(video)
    info["width"], info["height"] = probe["width"], probe["height"]
    write_json(info_path, info)

    if "live_chat" in (full.get("subtitles") or {}):
        _download_chat(url, settings, workdir)
    chat = _find_chat(workdir)
    log.info("Ingest: done. heatmap=%s, live chat=%s",
             "yes" if info.get("heatmap") else "no", "yes" if chat else "no")
    return _job(workdir, video, info)


def _download_chat(url: str, settings: Settings, workdir: Path) -> None:
    """Download the live chat replay in its own call. yt-dlp turns a failed subtitle download
    into a DownloadError for the whole job, so the chat (a bonus signal) must not share a call
    with the video download."""
    import yt_dlp

    options = dict(_ydl_options(settings, workdir), skip_download=True, writesubtitles=True,
                   subtitleslangs=["live_chat"])
    log.info("Ingest: downloading the live chat replay")
    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            ydl.download([url])
    except Exception as exc:
        log.warning("Ingest: chat replay download failed (%s). Continuing without chat.", exc)


def _friendly_error(message: str) -> str:
    lowered = message.lower()
    if "not a bot" in lowered or "sign in to confirm" in lowered:
        hint = ("YouTube asked for a sign-in check. Use a local video file, run Clipper on "
                "your own PC, or pass --cookies-from-browser for your own account.")
    elif "challenge" in lowered or "javascript runtime" in lowered or "requested format" in lowered:
        hint = 'yt-dlp needs a JS runtime for YouTube. Install deno and run: pip install -U "yt-dlp[default]"'
    else:
        hint = 'If YouTube changed something, update yt-dlp: pip install -U "yt-dlp[default]"'
    return f"Download failed: {message}\nHint: {hint}"


def ingest(source: str, settings: Settings, out_root: str | os.PathLike | None = None) -> dict:
    """Return a job dict: workdir, video path, info (duration, chapters, heatmap), chat path."""
    source = (source or "").strip().strip('"')
    if not source:
        raise ValueError("No source given. Paste a link or choose a video file.")
    root = Path(out_root or settings.out).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    if is_url(source):
        return _ingest_url(source, settings, root)
    return _ingest_local(source, root)
