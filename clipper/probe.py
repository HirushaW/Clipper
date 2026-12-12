"""Step 1: read everything about a video WITHOUT downloading it.

For a YouTube link, yt-dlp reads the title, length, chapters and the public "most replayed"
heatmap, then fetches two small text files: the live chat replay and the captions. For a file
on this computer, ffprobe reads its length and size.
"""

from __future__ import annotations

import hashlib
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


def clean(text: str) -> str:
    """yt-dlp colours its errors with ANSI codes, which show up as boxes on the website."""
    return _ANSI.sub("", text or "").replace("\x1b", "")


def friendly_error(message: str) -> str:
    message = clean(message)
    lowered = message.lower()
    if "not a bot" in lowered or "sign in to confirm" in lowered:
        hint = ("YouTube asked this computer to prove it isn't a bot. This usually clears within an hour: "
                "press Try again later. Don't sign in with your main Google account to get around it.")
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


# YouTube's bot check depends on which "player" yt-dlp pretends to be. When one is refused, try the next;
# the one that worked is remembered for the rest of the run (and the next jobs).
CLIENT_CHAIN = (None, "tv", "web_safari", "mweb", "android_vr", "web_embedded")
RETRY_PAUSE = 20.0
_working = {"client": None}
COOKIES_FILE = Path.home() / ".clipper" / "cookies.txt"


def is_blocked(message: str) -> bool:
    lowered = clean(message).lower()
    return any(key in lowered for key in ("not a bot", "sign in to confirm", "requested format is not available",
                                          "http error 403", "po token", "confirm your age"))


def with_clients(settings, make_options, action, label: str = "YouTube"):
    """Run action(options) with each player client until one gets past the bot check.

    `make_options()` returns a fresh options dict. After a whole lap fails, wait a little and try one more lap
    (the check often clears within seconds on a new connection).
    """
    chain = list(CLIENT_CHAIN)
    first = _working["client"]
    if first in chain:
        chain.remove(first)
        chain.insert(0, first)
    last: Exception | None = None
    for lap in range(2):
        for client in chain:
            options = make_options()
            if client:
                options["extractor_args"] = {"youtube": {"player_client": [client]}}
            try:
                result = action(options)
                if _working["client"] != client:
                    log.info("%s: the '%s' player works, using it", label, client or "default")
                _working["client"] = client
                return result
            except Exception as exc:
                if not is_blocked(str(exc)):
                    raise
                last = exc
                log.info("%s: the '%s' player was refused (%s)", label, client or "default",
                         clean(str(exc)).splitlines()[0][:120] if str(exc).strip() else "blocked")
        if lap == 0:
            log.info("%s: every player was refused, waiting %.0f s and trying once more", label, RETRY_PAUSE)
            time.sleep(RETRY_PAUSE)
    raise last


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
    elif COOKIES_FILE.is_file():
        # opt-in: a cookies.txt from a spare YouTube account (never your main one) placed here by hand
        options["cookiefile"] = str(COOKIES_FILE)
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
    def run(options):
        with yt_dlp.YoutubeDL(options) as ydl:
            ydl.download([url])

    try:
        with_clients(settings, lambda: ydl_options(settings, workdir, skip_download=True, **extra), run, "Probe")
    except Exception as exc:
        log.warning("Probe: %s download failed (%s)", suffix, str(exc).splitlines()[0][:200])
    found = [p for p in workdir.glob(f"{video_id}*{suffix}") if p.stat().st_size > 0]
    new = [p for p in found if p not in before] or found
    return sorted(new)[0] if new else None


def probe_url(url: str, settings, workdir: Path) -> dict:
    yt_dlp = _yt_dlp()
    def extract(options):
        with yt_dlp.YoutubeDL(options) as ydl:
            return ydl.extract_info(url, download=False)

    try:
        info = with_clients(settings, lambda: ydl_options(settings, None, skip_download=True,
                                                          ignore_no_formats_error=True), extract, "Probe")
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
            with_clients(settings, lambda: ydl_options(settings, None, skip_download=True), extract, "Probe")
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
