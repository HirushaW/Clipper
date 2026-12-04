"""Step 1: get the video (download with yt-dlp, or use a local file) plus metadata and chat."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .config import Settings
from .utils import log, media_duration, slugify

VIDEO_EXTS = (".mp4", ".mkv", ".webm", ".mov", ".m4v", ".flv", ".ts", ".avi")


@dataclass
class Source:
    video: Path
    workdir: Path
    title: str
    duration: float
    info: dict
    chat_file: Optional[Path]

    @property
    def heatmap(self) -> list:
        return self.info.get("heatmap") or []


def is_url(text: str) -> bool:
    return str(text).strip().lower().startswith(("http://", "https://"))


def ingest(source: str, settings: Settings, progress=None) -> Source:
    source = str(source).strip().strip('"')
    if is_url(source):
        return _from_url(source, settings, progress)
    return _from_file(Path(source), settings)


def _from_file(path: Path, settings: Settings) -> Source:
    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")
    stat = path.stat()
    key = hashlib.sha1(f"{path.resolve()}|{stat.st_size}|{int(stat.st_mtime)}".encode()).hexdigest()[:8]
    workdir = Path(settings.out_dir) / f"{slugify(path.stem, 40)}_{key}"
    workdir.mkdir(parents=True, exist_ok=True)
    # A chat file next to the video (same name + .live_chat.json) is picked up automatically.
    chat = None
    for cand in (path.with_suffix(".live_chat.json"), path.parent / (path.stem + ".live_chat.json")):
        if cand.exists():
            chat = cand
            break
    duration = media_duration(path)
    info = {"title": path.stem, "duration": duration, "id": key}
    (workdir / "info.json").write_text(json.dumps(info, indent=2))
    log.info("Using local file %s (%.0f s)", path.name, duration)
    return Source(video=path, workdir=workdir, title=path.stem, duration=duration, info=info, chat_file=chat)


def _ydl_opts(settings: Settings) -> dict:
    h = int(settings.max_height)
    opts = {
        "format": f"bv*[height<={h}][ext=mp4]+ba[ext=m4a]/bv*[height<={h}]+ba/b[height<={h}]/b",
        "merge_output_format": "mp4",
        "noplaylist": True,
        "quiet": True,
        "no_warnings": False,
        "noprogress": True,
        "retries": 10,
        "fragment_retries": 10,
        "concurrent_fragment_downloads": 4,
    }
    if settings.cookies_from_browser:
        opts["cookiesfrombrowser"] = (settings.cookies_from_browser,)
    if settings.cookies_file:
        opts["cookiefile"] = settings.cookies_file
    return opts


def _from_url(url: str, settings: Settings, progress=None) -> Source:
    try:
        import yt_dlp
    except ImportError as e:  # pragma: no cover
        raise RuntimeError("yt-dlp is not installed: pip install -U \"yt-dlp[default]\"") from e

    base = _ydl_opts(settings)
    log.info("Reading video info ...")
    with yt_dlp.YoutubeDL(base) as ydl:
        info = ydl.extract_info(url, download=False)
    if info.get("live_status") in ("is_live", "is_upcoming"):
        raise RuntimeError("This stream is still live. Wait until it ends and the VOD is available, then try again.")

    vid = info.get("id") or hashlib.sha1(url.encode()).hexdigest()[:8]
    workdir = Path(settings.out_dir) / f"{slugify(info.get('title') or vid, 40)}_{vid}"
    workdir.mkdir(parents=True, exist_ok=True)
    clean = {k: info.get(k) for k in (
        "id", "title", "uploader", "channel", "duration", "heatmap", "chapters",
        "webpage_url", "live_status", "was_live", "view_count", "extractor_key",
    )}
    (workdir / "info.json").write_text(json.dumps(clean, indent=2, default=str))

    video = workdir / "source.mp4"
    if not video.exists():
        log.info("Downloading video (max %sp). Long streams can take a while ...", settings.max_height)

        def hook(d):
            if progress and d.get("status") == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                if total:
                    progress(min(d.get("downloaded_bytes", 0) / total, 1.0), "Downloading video")

        opts = dict(base, outtmpl=str(workdir / "source.%(ext)s"), progress_hooks=[hook])
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([url])
        if not video.exists():
            found = [p for p in workdir.glob("source.*") if p.suffix in VIDEO_EXTS]
            if not found:
                raise RuntimeError("Download finished but no video file was found.")
            video = found[0]
    else:
        log.info("Video already downloaded, reusing %s", video)

    chat = _download_chat(url, info, workdir, base)
    duration = float(info.get("duration") or media_duration(video))
    return Source(video=video, workdir=workdir, title=info.get("title") or vid, duration=duration,
                  info=clean, chat_file=chat)


def _download_chat(url: str, info: dict, workdir: Path, base: dict) -> Optional[Path]:
    existing = list(workdir.glob("chat*.live_chat.json"))
    if existing:
        return existing[0]
    subs = info.get("subtitles") or {}
    if "live_chat" not in subs:
        log.info("No chat replay for this video (fine: chat signal will be skipped).")
        return None
    log.info("Downloading chat replay ...")
    import yt_dlp
    opts = dict(base, skip_download=True, writesubtitles=True, subtitleslangs=["live_chat"],
                outtmpl=str(workdir / "chat.%(ext)s"))
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([url])
    except Exception as e:  # chat is a bonus signal; never fail the job because of it
        log.warning("Chat download failed (%s). Continuing without chat.", e)
        return None
    found = list(workdir.glob("chat*.live_chat.json"))
    return found[0] if found else None
