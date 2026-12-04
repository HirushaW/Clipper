"""Video layout: crop/scale filter graphs for 9:16, 1:1, 16:9, webcam-on-top, and face centering."""
from __future__ import annotations

from pathlib import Path
from statistics import median
from typing import Optional

from .utils import even, log


def detect_face_x(video: Path, start: float, end: float, samples: int = 15) -> Optional[float]:
    """Median x-centre (source pixels) of the biggest face in frames sampled across the clip.
    Uses OpenCV's built-in Haar cascade, so no model download is needed."""
    try:
        import cv2
    except ImportError:
        log.warning("OpenCV not installed; 'face' crop falls back to centre. pip install opencv-python-headless")
        return None
    cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    cap = cv2.VideoCapture(str(video))
    xs = []
    try:
        for i in range(samples):
            t = start + (end - start) * (i + 0.5) / samples
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
            ok, frame = cap.read()
            if not ok:
                continue
            h, w = frame.shape[:2]
            scale = 480 / max(h, 1)
            small = cv2.resize(frame, (int(w * scale), 480))
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            faces = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=6, minSize=(40, 40))
            if len(faces):
                x, y, fw, fh = max(faces, key=lambda f: f[2] * f[3])
                xs.append((x + fw / 2) / scale)
    finally:
        cap.release()
    if len(xs) < max(2, samples // 5):
        return None
    return float(median(xs))


def _crop_to_aspect(sw: int, sh: int, ratio: float, center_x: Optional[float] = None) -> tuple[int, int, int, int]:
    """Largest crop of an sw x sh frame with width/height == ratio. Returns (w, h, x, y)."""
    if sw / sh > ratio:
        cw, ch = min(sw, even(sh * ratio)), sh - sh % 2
        cx = sw / 2 if center_x is None else center_x
        x = int(min(max(cx - cw / 2, 0), sw - cw))
        return cw, ch, x - x % 2, 0
    cw, ch = sw - sw % 2, min(sh, even(sw / ratio))
    y = int((sh - ch) / 2)
    return cw, ch, 0, y - y % 2


def webcam_pixels(rect, sw: int, sh: int) -> tuple[int, int, int, int]:
    x, y, w, h = rect
    if max(rect) <= 1.0:  # fractions
        x, y, w, h = x * sw, y * sh, w * sw, h * sh
    x, y = max(0, int(x)), max(0, int(y))
    w, h = int(min(w, sw - x)), int(min(h, sh - y))
    if w < 16 or h < 16:
        raise ValueError("Webcam region is too small or outside the video frame.")
    return w - w % 2, h - h % 2, x - x % 2, y - y % 2


def video_filter(sw: int, sh: int, out_size: tuple[int, int], crop: str = "center",
                 face_x: Optional[float] = None, webcam=None, webcam_height: float = 0.35,
                 fps: int = 30) -> tuple[str, Optional[int]]:
    """Return (filter_complex video part ending in [v0], caption centre y or None)."""
    OW, OH = out_size
    tail = f"setsar=1,fps={fps},format=yuv420p"
    if OW > OH:
        # 16:9 output: the webcam layout doesn't apply; keep the whole frame.
        webcam = None
        if sw / sh >= 1.3:
            return (f"[0:v]scale={OW}:{OH}:force_original_aspect_ratio=decrease,"
                    f"pad={OW}:{OH}:(ow-iw)/2:(oh-ih)/2:black,{tail}[v0]", None)
        crop = "fit"  # vertical/square source: blurred background

    if webcam is not None and OH > OW * 0.99:
        cw, ch, cx, cy = webcam_pixels(webcam, sw, sh)
        cam_h = even(OH * webcam_height)
        game_h = OH - cam_h
        gw, gh, gx, gy = _crop_to_aspect(sw, sh, OW / game_h, face_x if crop == "face" else None)
        f = (f"[0:v]split=2[cam_in][game_in];"
             f"[cam_in]crop={cw}:{ch}:{cx}:{cy},scale={OW}:{cam_h}:force_original_aspect_ratio=increase,"
             f"crop={OW}:{cam_h}[cam];"
             f"[game_in]crop={gw}:{gh}:{gx}:{gy},scale={OW}:{game_h}[game];"
             f"[cam][game]vstack=inputs=2,{tail}[v0]")
        return f, cam_h

    if crop == "fit":
        f = (f"[0:v]split=2[bg_in][fg_in];"
             f"[bg_in]scale={OW}:{OH}:force_original_aspect_ratio=increase,crop={OW}:{OH},"
             f"boxblur=luma_radius=20:luma_power=2,eq=brightness=-0.08[bg];"
             f"[fg_in]scale={OW}:{OH}:force_original_aspect_ratio=decrease[fg];"
             f"[bg][fg]overlay=(W-w)/2:(H-h)/2,{tail}[v0]")
        return f, None

    w, h, x, y = _crop_to_aspect(sw, sh, OW / OH, face_x if crop == "face" else None)
    return f"[0:v]crop={w}:{h}:{x}:{y},scale={OW}:{OH},{tail}[v0]", None
