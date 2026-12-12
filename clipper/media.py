"""Small downloads only: the audio track (for loudness and speech) and the few minutes we cut.

Nothing here downloads a whole video. A 3-hour stream's audio is a few tens of MB; each clip
section is about one minute of video.
"""

from __future__ import annotations

from pathlib import Path

from .probe import ProbeError, _yt_dlp, friendly_error, with_clients, ydl_options
from .utils import ffprobe, log

# smallest audio with a known size first (YouTube's opus ~50 kbit/s); HLS ("m3u8") streams have no size
AUDIO_FORMAT = "wa[acodec=opus][protocol^=http]/wa[protocol^=http]/ba[protocol^=http]/wa/ba"
MAX_AUDIO_MB = 400


def _find(workdir: Path, stem: str) -> Path | None:
    files = [p for p in workdir.glob(f"{stem}.*")
             if p.suffix not in (".part", ".ytdl", ".json") and p.stat().st_size > 0]
    return sorted(files, key=lambda p: p.stat().st_mtime)[-1] if files else None


def download_audio(url: str, settings, workdir: Path) -> Path | None:
    """Lowest-quality audio track, as delivered (no conversion). None if it fails."""
    workdir = Path(workdir)
    existing = _find(workdir, "audio")
    if existing:
        return existing
    yt_dlp = _yt_dlp()
    def make():
        return ydl_options(settings, None, format=AUDIO_FORMAT,
                           outtmpl={"default": str(workdir / "audio.%(ext)s")},
                           max_filesize=MAX_AUDIO_MB * 1024 * 1024)

    def run(options):
        with yt_dlp.YoutubeDL(options) as ydl:
            ydl.download([url])

    log.info("Audio: downloading the audio track only")
    try:
        with_clients(settings, make, run, "Audio")
    except Exception as exc:
        log.warning("Audio: download failed (%s). Continuing without audio.", str(exc).splitlines()[0][:200])
        return None
    found = _find(workdir, "audio")
    if not found:
        log.warning("Audio: nothing was downloaded (maybe larger than %d MB). Continuing without audio.", MAX_AUDIO_MB)
    return found


def download_section(url: str, start: float, end: float, settings, workdir: Path, name: str,
                     exact: bool = False) -> tuple[Path, float]:
    """Download only about [start, end] of the video. Returns (file, offset): `start` of the video
    is at second `offset` of the file.

    Without exact=True yt-dlp copies the stream from the keyframe before `start` (fast: tested 57 s
    for a minute of 720p on an i5 laptop), so the file starts up to ~10 s early; the real cut
    happens later in ffmpeg. exact=True re-encodes the start (tested 5x slower with VP9).
    H.264 is preferred because it decodes fastest.
    """
    workdir = Path(workdir)
    old = _find(workdir, name)
    if old:
        old.unlink()
    yt_dlp = _yt_dlp()
    height = int(settings.max_height)
    def make():
        return ydl_options(
            settings, None,
            format=(f"bv*[height<={height}][vcodec^=avc1]+ba[acodec^=mp4a]/"
                    f"bv*[height<={height}]+ba/b[height<={height}]/bv*+ba/b"),
            merge_output_format="mp4",
            outtmpl={"default": str(workdir / f"{name}.%(ext)s")},
            download_ranges=yt_dlp.utils.download_range_func(None, [(float(start), float(end))]),
            force_keyframes_at_cuts=bool(exact),
        )

    def run(options):
        with yt_dlp.YoutubeDL(options) as ydl:
            ydl.download([url])

    try:
        with_clients(settings, make, run, "Clip")
    except Exception as exc:
        raise ProbeError(friendly_error(str(exc))) from exc
    found = _find(workdir, name)
    if not found:
        raise ProbeError("The clip's video part couldn't be downloaded. Try again later.")
    info = ffprobe(found)
    if not info["has_video"] or info["duration"] <= 0:
        raise ProbeError("The downloaded clip part has no picture. Try again later.")
    wanted = float(end) - float(start)
    extra = info["duration"] - wanted
    # the copy starts at the keyframe before `start` and still runs to `end`, so the extra is at the front
    offset = 0.0 if exact or extra < 0.25 else min(extra, max(0.0, float(start)))
    if info["duration"] < 0.5 * wanted:
        log.warning("Section: got %.1f s, wanted %.1f s", info["duration"], wanted)
    return found, offset
