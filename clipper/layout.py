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


def _sample_faces(video, start: float, end: float, samples: int):
    """Faces found in frames sampled across the clip: ([(frame_index, cx, cy, w, h, score)], frame_w, frame_h)."""
    import cv2

    from .faces import faces_in

    capture = cv2.VideoCapture(str(video))
    found, frame_w, frame_h = [], 0, 0
    try:
        if not capture.isOpened():
            return found, 0, 0
        for index in range(samples):
            moment = start + (end - start) * (index + 0.5) / samples
            capture.set(cv2.CAP_PROP_POS_MSEC, moment * 1000.0)
            ok, frame = capture.read()
            if not ok or frame is None:
                continue
            frame_h, frame_w = frame.shape[:2]
            for cx, cy, w, h, score in faces_in(frame):
                found.append((index, cx, cy, w, h, score))
    finally:
        capture.release()
    return found, frame_w, frame_h


def _steady_cluster(found, frame_w: int, frame_h: int, samples: int, need: int):
    """The group of faces that keep showing up in the same place, or None.

    Game characters move around; a streamer's camera stays put. Faces count as the same place when
    they are within 6% of the frame of each other, and the group needs faces in at least `need` frames.
    """
    best = None
    for _i, cx, cy, _w, _h, _s in found:
        group = [f for f in found if abs(f[1] - cx) <= 0.06 * frame_w and abs(f[2] - cy) <= 0.06 * frame_h]
        frames = {f[0] for f in group}
        if len(frames) >= need and (best is None or len(frames) > len(best[0])):
            best = (frames, group)
    return None if best is None else best[1]


def face_center_x(video: str | Path, start: float, end: float, samples: int = 15) -> float | None:
    """Median horizontal face center (0-1 of the frame width) over frames sampled across the clip."""
    try:
        found, frame_w, _frame_h = _sample_faces(video, start, end, samples)
    except Exception as exc:
        log.info("Layout: face detection failed (%s), using the center crop", exc)
        return None
    if frame_w == 0 or len({f[0] for f in found}) < 3:
        log.info("Layout: no steady face found, using the center crop")
        return None
    centers = sorted(f[1] / frame_w for f in found)
    return float(centers[len(centers) // 2])


def find_facecam(video: str | Path, start: float, end: float, samples: int = 20) -> dict | None:
    """Look for a steady face (the streamer's camera) across the clip.

    Returns {"cx","cy","w","h"} in pixels of the source frame, or None. A face has to show up in the
    same place in at least a quarter of the sampled frames, so moving game characters don't count.
    """
    from .faces import unavailable_reason

    try:
        found, frame_w, frame_h = _sample_faces(video, start, end, samples)
    except Exception as exc:
        log.info("Layout: camera detection failed (%s)", exc)
        return None
    why = unavailable_reason()
    if why:
        log.info("Layout: no camera search possible (%s)", why)
        return None
    group = _steady_cluster(found, frame_w, frame_h, samples, need=max(3, samples // 4)) if frame_w else None
    if not group:
        log.info("Layout: no steady camera found (faces in %d of %d frames)", len({f[0] for f in found}), samples)
        return None

    def median(values):
        values = sorted(values)
        return values[len(values) // 2]

    return {"cx": median([f[1] for f in group]), "cy": median([f[2] for f in group]),
            "w": median([f[3] for f in group]), "h": median([f[4] for f in group])}


def frame_plan(src_w: int, src_h: int, out_w: int, out_h: int, face: dict | None = None,
               title: str | None = None, cam_box: tuple | None = None) -> dict:
    """Geometry of the 'whole video in the middle' layout: blur behind, camera on top, captions below."""
    fg_w, fg_h = contain(src_w, src_h, out_w, int(out_h * 0.5))
    fg_x = (out_w - fg_w) // 2 // 2 * 2
    fg_y = (out_h - fg_h) // 2 // 2 * 2
    top_h = fg_y
    plan = {"fg": (fg_w, fg_h, fg_x, fg_y), "top_h": top_h, "cam": None, "title": title,
            "caption_y": fg_y + fg_h + (out_h - fg_y - fg_h) // 2, "title_y": top_h // 2}
    if (face or cam_box) and top_h >= 160:
        pad = 24
        cam_h = even(top_h - 2 * pad)
        cam_w = out_w
        slot = cam_w / cam_h
        if cam_box:
            # the camera box was given by hand: show exactly that area, padded out to the slot's shape
            bx, by, bw, bh = cam_box
            face = {"cx": bx + bw / 2.0, "cy": by + bh / 2.0, "w": 0, "h": 0}
            crop_w = max(float(bw), bh * slot)
            vertical_focus = 0.5
        else:
            crop_w = max(face["w"] * 3.4, 320.0)
            vertical_focus = 0.45
        # crop box with the same shape as the camera slot
        crop_h = crop_w / slot
        if crop_h > src_h:
            crop_h = float(src_h)
            crop_w = crop_h * cam_w / cam_h
        if crop_w > src_w:
            crop_w = float(src_w)
            crop_h = crop_w * cam_h / cam_w
        x = min(max(0.0, face["cx"] - crop_w / 2.0), src_w - crop_w)
        y = min(max(0.0, face["cy"] - crop_h * vertical_focus), src_h - crop_h)
        plan["cam"] = {"box": (even(crop_w), even(crop_h), int(x) // 2 * 2, int(y) // 2 * 2),
                       "size": (cam_w, cam_h), "y": even(pad)}
    return plan


def frame_filter(src_w: int, src_h: int, out_w: int, out_h: int, plan: dict) -> str:
    """ffmpeg graph from [0:v] to [vbase] for a frame_plan."""
    fg_w, fg_h, fg_x, fg_y = plan["fg"]
    # blur at quarter size and scale back up: much cheaper than blurring a full 1080x1920 frame
    small_w, small_h = out_w // 4 // 2 * 2, out_h // 4 // 2 * 2
    background = _cover_crop(src_w, src_h, small_w, small_h) + f",boxblur=5:2,scale={out_w}:{out_h}"
    cam = plan.get("cam")
    outputs = ["bgsrc", "fgsrc"] + (["camsrc"] if cam else [])
    parts = [
        f"[0:v]split={len(outputs)}" + "".join(f"[{name}]" for name in outputs),
        f"[bgsrc]{background},eq=brightness=-0.15:saturation=1.15[bg]",
        f"[fgsrc]scale={fg_w}:{fg_h}[fg]",
    ]
    if cam:
        cw, ch, cx, cy = cam["box"]
        sw, sh = cam["size"]
        parts.append(f"[camsrc]crop={cw}:{ch}:{cx}:{cy},scale={sw}:{sh}[cam]")
        parts.append(f"[bg][fg]overlay={fg_x}:{fg_y}[t1]")
        parts.append(f"[t1][cam]overlay=0:{cam['y']},setsar=1[vbase]")
    else:
        parts.append(f"[bg][fg]overlay={fg_x}:{fg_y},setsar=1[vbase]")
    return ";".join(parts)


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
