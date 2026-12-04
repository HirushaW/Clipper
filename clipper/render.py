"""Step 7: cut + layout + burned-in captions + optional music, in one ffmpeg call per clip."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from .config import Settings
from .layout import detect_face_x, video_filter
from .utils import has_audio, log, require_binary, run, video_size


def audio_filter(duration: float, source_has_audio: bool, music: bool, music_volume: float) -> Optional[str]:
    """Return the audio part of filter_complex ending in [aout], or None to just copy the source audio."""
    fade_st = max(0.0, duration - 1.5)
    if not music:
        return None
    m = f"[1:a]aresample=48000,aformat=channel_layouts=stereo,volume={music_volume:.3f}"
    if not source_has_audio:
        return f"{m},afade=t=out:st={fade_st:.2f}:d=1.5[aout]"
    return (f"[0:a]aresample=48000,aformat=channel_layouts=stereo,asplit=2[speech][key];"
            f"{m}[music];"
            f"[music][key]sidechaincompress=threshold=0.04:ratio=8:attack=20:release=500[ducked];"
            f"[ducked]afade=t=out:st={fade_st:.2f}:d=1.5[mfade];"
            f"[speech][mfade]amix=inputs=2:normalize=0:duration=first[aout]")


def render_clip(video: Path, start: float, end: float, out_path: Path, settings: Settings,
                ass_file: Optional[Path] = None, src_size: Optional[tuple[int, int]] = None,
                src_audio: Optional[bool] = None) -> Path:
    require_binary("ffmpeg")
    video = Path(video).resolve()
    out_path = Path(out_path).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sw, sh = src_size or video_size(video)
    src_audio = has_audio(video) if src_audio is None else src_audio
    duration = end - start

    face_x = detect_face_x(video, start, end) if settings.crop == "face" else None
    if settings.crop == "face" and face_x is None:
        log.info("  no face found, using centre crop")
    vf, _ = video_filter(sw, sh, settings.output_size, settings.crop, face_x,
                         settings.webcam, settings.webcam_height)
    if ass_file is not None:
        # bare filename + cwd = clip folder avoids the Windows 'C:\' escaping bug in the subtitles filter
        vf = vf[: -len("[v0]")] + f",subtitles={ass_file.name}[vout]"
    else:
        vf = vf[: -len("[v0]")] + "[vout]"

    music = settings.music and Path(settings.music).exists()
    if settings.music and not music:
        log.warning("Music file not found: %s (skipping music)", settings.music)
    af = audio_filter(duration, src_audio, bool(music), settings.music_volume)

    cmd = ["ffmpeg", "-y", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{duration:.3f}", "-i", str(video)]
    if music:
        cmd += ["-stream_loop", "-1", "-i", str(Path(settings.music).resolve())]
    fc = vf + (";" + af if af else "")
    cmd += ["-filter_complex", fc, "-map", "[vout]"]
    if af:
        cmd += ["-map", "[aout]"]
    elif src_audio:
        cmd += ["-map", "0:a:0"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-t", f"{duration:.3f}",
            "-movflags", "+faststart", out_path.name]
    run(cmd, cwd=out_path.parent)
    return out_path
