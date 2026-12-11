"""Optional extras read with yt-dlp WITHOUT downloading the video (only small text files):

- the live chat replay of a finished stream (the official API only gives chat while live),
- the public "most replayed" heatmap,
- automatic captions, as a fallback when the official captions download fails.

This is not an official API. From cloud computers (like Colab) YouTube sometimes answers
"Sign in to confirm you're not a bot"; then these extras are skipped and the official
signals are used alone. Never pass cookies of your main Google account here.
"""

from __future__ import annotations

from pathlib import Path


def _base_options(workdir: Path) -> dict:
    return {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "skip_download": True,           # never the video
        "ignore_no_formats_error": True,  # we don't need playable formats
        "noplaylist": True,
        "outtmpl": {"default": str(workdir / "%(id)s.%(ext)s")},
    }


def _pick_auto_caption_lang(info: dict, language: str = "") -> str | None:
    auto = info.get("automatic_captions") or {}
    if not auto:
        return None
    originals = [k for k in auto if k.endswith("-orig")]
    if originals:
        return originals[0]
    for lang in (language, info.get("language")):
        if lang and lang in auto:
            return lang
    return None


def fetch_public_extras(video_id: str, workdir: str | Path, want_chat: bool = True,
                        want_captions: bool = False, language: str = "", log=print) -> dict:
    """Return {'heatmap': list|None, 'chat_file': str|None, 'captions_file': str|None, 'error': str|None}."""
    result = {"heatmap": None, "chat_file": None, "captions_file": None, "error": None}
    try:
        import yt_dlp
    except ImportError:
        result["error"] = "yt-dlp is not installed"
        return result
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    url = f"https://www.youtube.com/watch?v={video_id}"

    try:
        with yt_dlp.YoutubeDL(_base_options(workdir)) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as exc:  # bot check, network, YouTube change: all optional
        message = str(exc)
        if "not a bot" in message.lower() or "sign in" in message.lower():
            message = "YouTube asked this computer to prove it is not a bot (common on Colab)"
        result["error"] = message.splitlines()[0][:300]
        return result

    result["heatmap"] = info.get("heatmap") or None

    downloads = []
    if want_chat and "live_chat" in (info.get("subtitles") or {}):
        downloads.append(("chat", {"writesubtitles": True, "subtitleslangs": ["live_chat"]}))
    caption_lang = _pick_auto_caption_lang(info, language) if want_captions else None
    if caption_lang:
        downloads.append(("captions", {"writeautomaticsub": True, "subtitleslangs": [caption_lang],
                                       "subtitlesformat": "vtt"}))

    for kind, extra in downloads:
        before = set(workdir.glob(f"{video_id}*"))
        try:
            with yt_dlp.YoutubeDL({**_base_options(workdir), **extra}) as ydl:
                ydl.download([url])
        except Exception as exc:
            log(f"  (could not read the {kind} with yt-dlp: {str(exc).splitlines()[0][:200]})")
            continue
        new_files = sorted(set(workdir.glob(f"{video_id}*")) - before) or sorted(workdir.glob(f"{video_id}*"))
        if kind == "chat":
            found = [p for p in new_files if p.name.endswith(".live_chat.json")]
            result["chat_file"] = str(found[0]) if found else None
        else:
            found = [p for p in new_files if p.suffix == ".vtt"]
            result["captions_file"] = str(found[0]) if found else None
    return result
