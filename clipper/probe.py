"""Step 1: read everything about a video WITHOUT downloading it.

For a YouTube link, yt-dlp reads the title, length, chapters and the public "most replayed"
heatmap, then fetches two small text files: the live chat replay and the captions. For a file
on this computer, ffprobe reads its length and size.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path

from .online.chat import read_chat
from .online.transcript import parse_captions, parse_vtt_words
from .utils import ffprobe, log, safe_name

YOUTUBE_RE = re.compile(r"(?:youtube\.com|youtu\.be|youtube-nocookie\.com)", re.I)


class ProbeError(RuntimeError):
    """A problem the user can act on; the message says what to do."""


def is_url(source: str) -> bool:
    return bool(re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", (source or "").strip()))


_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]|\[[0-9;]*m")
BLOCK_FILE = Path.home() / ".clipper" / "youtube_block.json"
COOLDOWN_HOURS = 3.0


def clean(text: str) -> str:
    """yt-dlp colours its errors with ANSI codes, which show up as boxes on the website."""
    return _ANSI.sub("", text or "").replace("\x1b", "")


def is_bot_check(message: str) -> bool:
    lowered = clean(message).lower()
    return "not a bot" in lowered or "sign in to confirm" in lowered


def note_block() -> None:
    """Remember that YouTube limited this laptop, so later jobs wait instead of asking again."""
    try:
        BLOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
        BLOCK_FILE.write_text(json.dumps({"at": time.time()}), encoding="utf-8")
    except OSError:
        pass


def block_wait_hours() -> float:
    """Hours left of the pause after YouTube's bot check (0 when there is none)."""
    try:
        at = float(json.loads(BLOCK_FILE.read_text(encoding="utf-8"))["at"])
    except (OSError, ValueError, KeyError, TypeError):
        return 0.0
    return max(0.0, COOLDOWN_HOURS - (time.time() - at) / 3600.0)


def friendly_error(message: str) -> str:
    message = clean(message)
    lowered = message.lower()
    if "not a bot" in lowered or "sign in to confirm" in lowered:
        note_block()
        hint = ("YouTube is limiting this laptop right now (its bot check). It can last several hours, and "
                "pressing Try again makes it last longer. Clipper will wait about 3 hours before it asks "
                "YouTube again. Meanwhile you can make clips from a video file on the laptop.")
    elif "private video" in lowered or "members-only" in lowered or "join this channel" in lowered:
        hint = "This video is private or members-only, so Clipper can't read it."
    elif "age" in lowered and ("restricted" in lowered or "confirm your age" in lowered):
        hint = "This video is age-restricted, so Clipper can't read it without signing in."
    elif "video unavailable" in lowered or "removed" in lowered:
        hint = "YouTube says this video is unavailable. Check the link."
    elif "challenge" in lowered or "javascript runtime" in lowered or "requested format" in lowered:
        hint = 'yt-dlp needs Deno for YouTube. Run "Start Clipper.bat" again to update everything.'
    else:
        hint = 'If YouTube changed something, update yt-dlp: pip install -U "yt-dlp[default]"'
    first = message.strip().splitlines()[0] if message.strip() else "unknown error"
    return f"{hint} (yt-dlp said: {first[:300]})"


def ydl_options(settings, workdir: Path | None = None, **extra) -> dict:
    options = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "noplaylist": True,
        "retries": 5,
        "fragment_retries": 5,
    }
    if workdir is not None:
        options["outtmpl"] = {"default": str(Path(workdir) / "%(id)s.%(ext)s")}
    if getattr(settings, "cookies_from_browser", None):
        options["cookiesfrombrowser"] = (settings.cookies_from_browser,)
    if getattr(settings, "cookies", None):
        options["cookiefile"] = settings.cookies
    options.update(extra)
    return options


def _yt_dlp():
    try:
        import yt_dlp
    except ImportError as exc:
        raise ProbeError('yt-dlp is not installed. Run: pip install -U "yt-dlp[default]"') from exc
    return yt_dlp


def pick_caption_track(info: dict, language: str | None = None) -> tuple[str, str] | None:
    """('manual' | 'auto', language code) of the best caption track, or None.

    Order: the creator's own captions in the video's language, YouTube's automatic captions in
    the spoken language (the "-orig" track), then any requested language.
    """
    manual = {k: v for k, v in (info.get("subtitles") or {}).items() if k != "live_chat"}
    auto = info.get("automatic_captions") or {}
    spoken = language or info.get("language") or ""
    for lang in (spoken, spoken.split("-")[0] if spoken else ""):
        if lang and lang in manual:
            return "manual", lang
    originals = [k for k in auto if k.endswith("-orig")]
    if originals:
        return "auto", originals[0]
    for lang in (spoken, spoken.split("-")[0] if spoken else "", "en"):
        if lang and lang in auto:
            return "auto", lang
    if manual:
        return "manual", sorted(manual)[0]
    return None


def _download_text(url: str, settings, workdir: Path, video_id: str, extra: dict, suffix: str) -> Path | None:
    """Download one subtitle-like text file in its own yt-dlp call; failures only log."""
    yt_dlp = _yt_dlp()
    before = set(workdir.glob(f"{video_id}*{suffix}"))
    try:
        with yt_dlp.YoutubeDL(ydl_options(settings, workdir, skip_download=True, **extra)) as ydl:
            ydl.download([url])
    except Exception as exc:
        log.warning("Probe: %s download failed (%s)", suffix, str(exc).splitlines()[0][:200])
    found = [p for p in workdir.glob(f"{video_id}*{suffix}") if p.stat().st_size > 0]
    new = [p for p in found if p not in before] or found
    return sorted(new)[0] if new else None


def probe_url(url: str, settings, workdir: Path) -> dict:
    wait = block_wait_hours()
    if wait > 0:
        # don't ask YouTube again while it is limiting this laptop: every extra request prolongs the block
        raise ProbeError(f"YouTube is limiting this laptop (its bot check). Clipper is waiting before it asks "
                         f"again, about {wait:.1f} more hours. You can make clips from a video file on the "
                         "laptop in the meantime.")
    yt_dlp = _yt_dlp()
    try:
        with yt_dlp.YoutubeDL(ydl_options(settings, None, skip_download=True,
                                          ignore_no_formats_error=True)) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as exc:
        raise ProbeError(friendly_error(str(exc))) from exc
    if info.get("_type") == "playlist":
        entries = [e for e in (info.get("entries") or []) if e]
        if not entries:
            raise ProbeError("The link is a playlist with no playable video.")
        info = entries[0]
    if info.get("is_live") or info.get("live_status") in ("is_live", "is_upcoming"):
        raise ProbeError("This stream is still live or hasn't started. Clip it after it ends.")
    duration = float(info.get("duration") or 0)
    if duration <= 0 or not info.get("formats"):
        # yt-dlp hides why there are no formats (often YouTube's bot check); ask again to hear the reason
        try:
            with yt_dlp.YoutubeDL(ydl_options(settings, None, skip_download=True)) as ydl:
                ydl.extract_info(url, download=False)
        except Exception as exc:
            raise ProbeError(friendly_error(str(exc))) from exc
    if duration <= 0:
        raise ProbeError("YouTube didn't report a length for this video yet. Try again later.")

    video_id = str(info.get("id") or "video")
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    page = info.get("webpage_url") or url

    chat_file = None
    if "live_chat" in (info.get("subtitles") or {}):
        log.info("Probe: downloading the chat replay (text only)")
        chat_file = _download_text(page, settings, workdir, video_id,
                                   {"writesubtitles": True, "subtitleslangs": ["live_chat"]}, ".live_chat.json")

    cues: list[dict] = []
    words: list[dict] = []
    track = pick_caption_track(info, settings.language)
    if track:
        kind, lang = track
        log.info("Probe: downloading %s captions (%s)", "the creator's" if kind == "manual" else "automatic", lang)
        extra = {"subtitleslangs": [lang], "subtitlesformat": "vtt/srt/best",
                 ("writesubtitles" if kind == "manual" else "writeautomaticsub"): True}
        path = None
        for suffix in (".vtt", ".srt"):
            path = _download_text(page, settings, workdir, video_id, extra, f".{lang}{suffix}")
            if path:
                break
        if path:
            raw = path.read_text(encoding="utf-8", errors="replace")
            cues, words = parse_captions(raw), parse_vtt_words(raw)

    messages = read_chat(chat_file) if chat_file else []
    heatmap = info.get("heatmap") or None
    log.info("Probe: '%s' (%.0f s). heatmap=%s, chat=%d messages, captions=%d lines",
             info.get("title"), duration, "yes" if heatmap else "no", len(messages), len(cues))
    return {
        "kind": "youtube",
        "id": video_id,
        "url": page,
        "title": info.get("title") or video_id,
        "channel": info.get("channel") or info.get("uploader"),
        "channel_id": info.get("channel_id"),
        "duration": duration,
        "live_status": info.get("live_status"),
        "thumbnail": f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
        "chapters": info.get("chapters") or [],
        "heatmap": heatmap,
        "messages": messages,
        "cues": cues,
        "words": words,
        "language": info.get("language"),
        "media": None,
    }


def probe_file(path: str, workdir: Path) -> dict:
    file = Path(path).expanduser().resolve()
    if not file.is_file():
        raise ProbeError(f"Video file not found: {path}")
    info = ffprobe(file)
    if not info["has_video"]:
        raise ProbeError(f"No video picture found in {file.name}.")
    if info["duration"] <= 0:
        raise ProbeError(f"Couldn't read the length of {file.name}.")
    stat = file.stat()
    digest = hashlib.sha1(f"{file.name}|{stat.st_size}|{int(stat.st_mtime)}".encode()).hexdigest()[:8]
    # a chat replay saved next to the file (same name + .live_chat.json) is used too
    chat = next(iter(sorted(file.parent.glob(f"{file.stem}*.live_chat.json"))), None)
    subs = next(iter(sorted(list(file.parent.glob(f"{file.stem}*.vtt")) + list(file.parent.glob(f"{file.stem}*.srt")))), None)
    raw = subs.read_text(encoding="utf-8", errors="replace") if subs else ""
    return {
        "kind": "file",
        "id": f"{safe_name(file.stem, 40)}_{digest}",
        "url": None,
        "title": file.stem,
        "channel": None,
        "channel_id": None,
        "duration": info["duration"],
        "live_status": None,
        "thumbnail": None,
        "chapters": [],
        "heatmap": None,
        "messages": read_chat(chat) if chat else [],
        "cues": parse_captions(raw),
        "words": parse_vtt_words(raw),
        "language": None,
        "media": str(file),
    }


def probe(source: str, settings, workdir: Path) -> dict:
    source = (source or "").strip().strip('"')
    if not source:
        raise ProbeError("No video given. Paste a YouTube link or choose a file.")
    if is_url(source):
        return probe_url(source, settings, workdir)
    return probe_file(source, workdir)
