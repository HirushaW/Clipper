"""Step 7b: face detection and ffmpeg video filter graphs for every layout."""

from __future__ import annotations

import math
from pathlib import Path

from .utils import even, log


def cover(src_w: int, src_h: int, target_w: int, target_h: int) -> tuple[int, int]:
    """Smallest even size with the source's shape that fully covers the target."""
    scale = max(target_w / src_w, target_h / src_h)
    width = max(target_w, even(math.ceil(src_w * scale)))
    height = max(target_h, even(math.ceil(src_h * scale)))
    return width, height


def contain(src_w: int, src_h: int, target_w: int, target_h: int) -> tuple[int, int]:
    """Largest even size with the source's shape that fits inside the target."""
    scale = min(target_w / src_w, target_h / src_h)
    width = min(target_w, max(2, int(src_w * scale) // 2 * 2))
    height = min(target_h, max(2, int(src_h * scale) // 2 * 2))
    return width, height


def face_center_x(video: str | Path, start: float, end: float, samples: int = 15) -> float | None:
    """Median horizontal face center (0-1 of the frame width) over frames sampled across the clip."""
    try:
        import cv2
    except ImportError:
        log.info("Layout: OpenCV is not installed, using the center crop")
        return None
    capture = None
    try:
        cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        if cascade.empty():
            return None
        capture = cv2.VideoCapture(str(video))
        if not capture.isOpened():
            return None
        centers = []
        for index in range(samples):
            moment = start + (end - start) * (index + 0.5) / samples
            capture.set(cv2.CAP_PROP_POS_MSEC, moment * 1000.0)
            ok, frame = capture.read()
            if not ok or frame is None:
                continue
            height, width = frame.shape[:2]
            shrink = 640.0 / width if width > 640 else 1.0
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            if shrink != 1.0:
                gray = cv2.resize(gray, (int(width * shrink), int(height * shrink)))
            faces = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(40, 40))
            if len(faces) == 0:
                continue
            x, _y, w, _h = max(faces, key=lambda f: f[2] * f[3])
            centers.append((x + w / 2.0) / gray.shape[1])
        if len(centers) < 3:
            log.info("Layout: no steady face found, using the center crop")
            return None
        centers.sort()
        return float(centers[len(centers) // 2])
    except Exception as exc:
        log.info("Layout: face detection failed (%s), using the center crop", exc)
        return None
    finally:
        if capture is not None:
            capture.release()


def _cover_crop(src_w: int, src_h: int, target_w: int, target_h: int, center_x: float = 0.5) -> str:
    width, height = cover(src_w, src_h, target_w, target_h)
    x = int(round(center_x * width - target_w / 2.0))
    x = max(0, min(width - target_w, x))
    y = (height - target_h) // 2
    return f"scale={width}:{height},crop={target_w}:{target_h}:{x}:{y}"


def build_video_filter(src_w: int, src_h: int, out_w: int, out_h: int, crop: str = "center",
                       face_x: float | None = None, webcam_px: tuple | None = None,
                       webcam_height: float = 0.35) -> tuple[str, int | None]:
    """Return (filter graph from [0:v] to [vbase], seam_y or None)."""
    landscape_out = out_w > out_h

    if landscape_out:
        width, height = contain(src_w, src_h, out_w, out_h)
        graph = (
            f"[0:v]scale={width}:{height},"
            f"pad={out_w}:{out_h}:(ow-iw)/2:(oh-ih)/2:black,setsar=1[vbase]"
        )
        return graph, None

    if webcam_px:
        cam_x, cam_y, cam_w, cam_h_src = webcam_px
        cam_h = even(out_h * webcam_height)
        game_h = out_h - cam_h
        cam = f"crop={cam_w}:{cam_h_src}:{cam_x}:{cam_y}," + _cover_crop(cam_w, cam_h_src, out_w, cam_h)
        game = _cover_crop(src_w, src_h, out_w, game_h)
        graph = (
            f"[0:v]split=2[camsrc][gamesrc];"
            f"[camsrc]{cam}[cam];"
            f"[gamesrc]{game}[game];"
            f"[cam][game]vstack=inputs=2,setsar=1[vbase]"
        )
        return graph, cam_h

    if crop == "fit":
        width, height = contain(src_w, src_h, out_w, out_h)
        background = _cover_crop(src_w, src_h, out_w, out_h)
        graph = (
            f"[0:v]split=2[bgsrc][fgsrc];"
            f"[bgsrc]{background},boxblur=24:2[bg];"
            f"[fgsrc]scale={width}:{height}[fg];"
            f"[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1[vbase]"
        )
        return graph, None

    center = face_x if (crop == "face" and face_x is not None) else 0.5
    return f"[0:v]{_cover_crop(src_w, src_h, out_w, out_h, center)},setsar=1[vbase]", None
