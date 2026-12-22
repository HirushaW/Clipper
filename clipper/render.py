"""Step 7c: assemble and run the ffmpeg command for one clip."""

from __future__ import annotations

from pathlib import Path

from .config import Settings, webcam_to_pixels
from .layout import build_video_filter, face_center_x, find_facecam, frame_filter, frame_plan
from .utils import log, require_tool, run

FPS = 30
FADE = 1.5


def build_command(video: str | Path, start: float, end: float, out_name: str, settings: Settings,
                  src_w: int, src_h: int, has_audio: bool, ass_name: str | None = None,
                  face_x: float | None = None, plan: dict | None = None) -> tuple[list[str], int | None]:
    """Return (ffmpeg argument list, seam_y). Run it with the clip folder as working directory."""
    duration = end - start
    out_w, out_h = settings.output_size
    webcam_px = None
    if settings.webcam and out_w <= out_h and not plan:
        webcam_px = webcam_to_pixels(settings.webcam, src_w, src_h)

    if plan:
        video_graph, seam_y = frame_filter(src_w, src_h, out_w, out_h, plan), plan["caption_y"]
    else:
        video_graph, seam_y = build_video_filter(
            src_w, src_h, out_w, out_h, settings.crop, face_x, webcam_px, settings.webcam_height,
        )
    tail = f"[vbase]fps={FPS}"
    if ass_name:
        # bare filename only: the working directory is the clip folder, so there is no
        # drive letter, colon or backslash for the filter parser to trip over (Windows)
        tail += f",subtitles={ass_name}"
    tail += ",format=yuv420p[vout]"
    graph = [video_graph, tail]

    cmd = [require_tool("ffmpeg"), "-y", "-v", "error", "-nostdin",
           "-ss", f"{start:.3f}", "-i", str(video)]
    next_input = 1
    if not has_audio:
        cmd += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]
        speech_src = f"[{next_input}:a]"
        next_input += 1
    else:
        speech_src = "[0:a]"

    speech = f"{speech_src}aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo"
    if settings.music:
        cmd += ["-stream_loop", "-1", "-i", str(Path(settings.music).expanduser().resolve())]
        music_src = f"[{next_input}:a]"
        fade_start = max(0.0, duration - FADE)
        graph += [
            f"{speech},asplit=2[sp][key]",
            f"{music_src}aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"volume={settings.music_volume:.3f}[mus]",
            "[mus][key]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[duck]",
            f"[duck]afade=t=out:st={fade_start:.3f}:d={FADE}[musf]",
            "[sp][musf]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[aout]",
        ]
    else:
        graph.append(f"{speech}[aout]")

    cmd += [
        "-t", f"{duration:.3f}",
        "-filter_complex", ";".join(graph),
        "-map", "[vout]", "-map", "[aout]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-r", str(FPS),
        "-c:a", "aac", "-b:a", "160k",
        "-movflags", "+faststart",
        out_name,
    ]
    return cmd, seam_y


def uses_frame_layout(settings: Settings) -> bool:
    out_w, out_h = settings.output_size
    return settings.crop == "frame" and out_w < out_h


def plan_frame(video, start: float, end: float, settings: Settings, src_w: int, src_h: int,
               title: str | None = None) -> dict | None:
    """Work out the frame layout (and look for the streamer's camera). None if this layout isn't used."""
    if not uses_frame_layout(settings):
        return None
    out_w, out_h = settings.output_size
    cam_box = webcam_to_pixels(settings.webcam, src_w, src_h) if settings.webcam else None
    face = None if cam_box else find_facecam(video, start, end)
    plan = frame_plan(src_w, src_h, out_w, out_h, face, title if settings.top_title else None, cam_box)
    log.info("Layout: whole video in the middle, camera %s",
             "on top (marked by hand)" if cam_box else "on top" if plan["cam"] else "not found")
    return plan


def seam_position(settings: Settings) -> int | None:
    """Y position of the webcam/gameplay seam, where captions go in the webcam layout."""
    out_w, out_h = settings.output_size
    if settings.webcam and out_w <= out_h:
        from .utils import even
        return even(out_h * settings.webcam_height)
    return None


def render_clip(video: str | Path, start: float, end: float, out_path: str | Path,
                settings: Settings, src_w: int, src_h: int, has_audio: bool,
                ass_name: str | None = None, plan: dict | None = None) -> Path:
    """Cut, lay out, caption and mix one clip. Always re-encodes, so audio and video stay in sync."""
    out_path = Path(out_path)
    out_w, out_h = settings.output_size
    face_x = None
    if plan is None and settings.crop == "face" and out_w <= out_h and not settings.webcam:
        face_x = face_center_x(video, start, end)
    if settings.music and not Path(settings.music).expanduser().is_file():
        raise FileNotFoundError(f"Music file not found: {settings.music}")
    cmd, _seam = build_command(
        Path(video).resolve(), start, end, out_path.name, settings, src_w, src_h, has_audio,
        ass_name, face_x, plan,
    )
    log.info("Render: %s (%.1f s, %dx%d)", out_path.name, end - start, out_w, out_h)
    run(cmd, cwd=out_path.parent)
    return out_path
