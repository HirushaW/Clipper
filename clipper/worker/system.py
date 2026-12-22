"""What the website shows about the laptop: load, free space, versions, Drive state."""

from __future__ import annotations

import platform
import shutil
from pathlib import Path


def snapshot(work_dir: Path, drive_state: dict, busy_job: str | None, stage: str | None = None) -> dict:
    from .. import __version__
    status = {
        "clipper": __version__,
        "os": f"{platform.system()} {platform.release()}",
        "busy": busy_job,
        "stage": stage,
        "drive": drive_state,
        "ffmpeg": bool(shutil.which("ffmpeg")),
        "deno": bool(shutil.which("deno")),
    }
    try:
        import yt_dlp
        status["yt_dlp"] = yt_dlp.version.__version__
    except Exception:
        status["yt_dlp"] = None
    try:
        import psutil
        memory = psutil.virtual_memory()
        status.update({
            "cpu": round(psutil.cpu_percent(interval=0.2)),
            "ram": round(memory.percent),
            "ram_free_gb": round(memory.available / 2**30, 1),
        })
        battery = psutil.sensors_battery()
        if battery is not None:
            status["battery"] = {"percent": round(battery.percent), "plugged": bool(battery.power_plugged)}
    except Exception:
        pass
    try:
        work_dir.mkdir(parents=True, exist_ok=True)
        status["disk_free_gb"] = round(shutil.disk_usage(work_dir).free / 2**30, 1)
    except OSError:
        pass
    return status
