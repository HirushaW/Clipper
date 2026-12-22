"""Find faces in a video frame. Used to place the streamer's camera and to follow a face.

OpenCV 5 dropped the old Haar face finder, so this tries, in order:
  1. MediaPipe BlazeFace (handles caps, glasses and turned heads; needs `pip install mediapipe`
     and downloads a 230 KB model once into ~/.clipper/models)
  2. OpenCV's Haar cascade (OpenCV 4 only)
and returns nothing when neither works. A missing finder never stops a clip from being made.
"""

from __future__ import annotations

from pathlib import Path

from .utils import log

MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/face_detector/blaze_face_short_range/"
             "float16/1/blaze_face_short_range.tflite")
MODEL_PATH = Path.home() / ".clipper" / "models" / "blaze_face_short_range.tflite"

_state: dict = {}


def _model_file() -> Path:
    if MODEL_PATH.is_file() and MODEL_PATH.stat().st_size > 100_000:
        return MODEL_PATH
    import requests

    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    reply = requests.get(MODEL_URL, timeout=60)
    reply.raise_for_status()
    tmp = MODEL_PATH.with_suffix(".part")
    tmp.write_bytes(reply.content)
    tmp.replace(MODEL_PATH)
    return MODEL_PATH


def _backend():
    """Return (name, detect_function) or (None, None). detect(bgr_frame) -> [(cx, cy, w, h, score)] in pixels."""
    if "backend" in _state:
        return _state["backend"]
    backend = (None, None)
    reasons = []
    try:
        import cv2
        import mediapipe as mp
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision

        options = vision.FaceDetectorOptions(
            base_options=mp_python.BaseOptions(model_asset_path=str(_model_file())),
            min_detection_confidence=0.5,
        )
        detector = vision.FaceDetector.create_from_options(options)

        def look(rgb, left, top):
            result = detector.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb))
            out = []
            for found in result.detections:
                box = found.bounding_box
                score = found.categories[0].score if found.categories else 0.5
                out.append((left + box.origin_x + box.width / 2.0, top + box.origin_y + box.height / 2.0,
                            float(box.width), float(box.height), float(score)))
            return out

        def detect(frame):
            # BlazeFace looks at a 128 px square, so a streamer's small camera inside a whole game frame
            # would be missed. Search overlapping tiles (a quarter of the width, a third of the height).
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            height, width = rgb.shape[:2]
            faces = look(rgb, 0, 0)
            tile_w, tile_h = max(160, width // 4), max(160, height // 3)
            for top in range(0, max(1, height - tile_h // 2), tile_h // 2):
                for left in range(0, max(1, width - tile_w // 2), tile_w // 2):
                    part = rgb[top: top + tile_h, left: left + tile_w]
                    if part.shape[0] >= 96 and part.shape[1] >= 96:
                        faces += look(part.copy(), left, top)
            return [f for f in faces if f[4] >= 0.6]

        backend = ("mediapipe", detect)
    except Exception as exc:  # not installed, no model, no internet, unsupported platform...
        reasons.append(f"MediaPipe: {exc}")
    if backend[0] is None:
        try:
            import cv2

            cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_alt2.xml")
            if cascade.empty():
                raise RuntimeError("cascade file missing")

            def detect(frame):
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                size = max(24, int(frame.shape[1] * 0.03))
                return [(x + w / 2.0, y + h / 2.0, float(w), float(h), 0.6)
                        for x, y, w, h in cascade.detectMultiScale(gray, 1.1, 4, minSize=(size, size))]

            backend = ("opencv-haar", detect)
        except Exception as exc:
            reasons.append(f"OpenCV: {exc}")
    if backend[0] is None:
        log.info("Faces: no face finder available (%s)", "; ".join(reasons))
        _state["why_not"] = "; ".join(reasons)
    else:
        log.info("Faces: using %s", backend[0])
    _state["backend"] = backend
    return backend


def unavailable_reason() -> str | None:
    """Why no face finder is available, or None when one works."""
    name, _ = _backend()
    return None if name else _state.get("why_not") or "no face finder installed"


def faces_in(frame, max_width: int = 1920) -> list[tuple[float, float, float, float, float]]:
    """Faces in a BGR frame as (center x, center y, width, height, score) in the frame's own pixels."""
    name, detect = _backend()
    if detect is None:
        return []
    import cv2

    if name != "mediapipe":
        max_width = min(max_width, 960)

    height, width = frame.shape[:2]
    shrink = max_width / width if width > max_width else 1.0
    small = cv2.resize(frame, (int(width * shrink), int(height * shrink))) if shrink != 1.0 else frame
    try:
        found = detect(small)
    except Exception as exc:
        log.info("Faces: detection failed (%s)", exc)
        return []
    return [(cx / shrink, cy / shrink, w / shrink, h / shrink, s) for cx, cy, w, h, s in found
            if w / shrink >= width * 0.025]
