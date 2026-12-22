"""The ledger: one JSON file recording what was posted where. It lives on the `autopilot-state` branch."""

from __future__ import annotations

import json
import time
from pathlib import Path

PLATFORMS = ("youtube", "facebook", "instagram")


class Ledger:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.data = {"clips": {}, "alerts": {}}
        if self.path.exists():
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        self.data.setdefault("clips", {})
        self.data.setdefault("alerts", {})

    def entry(self, clip: dict) -> dict:
        return self.data["clips"].setdefault(clip["id"], {
            "name": clip["name"], "title": clip.get("title"), "status": "pending", "platforms": {}, "attempts": {}})

    def done(self, clip: dict, platform: str) -> bool:
        return bool(self.entry(clip)["platforms"].get(platform, {}).get("id"))

    def record(self, clip: dict, platform: str, post_id: str, url: str = "") -> None:
        e = self.entry(clip)
        e["platforms"][platform] = {"id": post_id, "url": url, "at": int(time.time())}

    def fail(self, clip: dict, platform: str, error: str) -> int:
        e = self.entry(clip)
        e["attempts"][platform] = e["attempts"].get(platform, 0) + 1
        e["last_error"] = {platform: error[:300]}
        return e["attempts"][platform]

    def attempts(self, clip: dict, platform: str) -> int:
        return self.entry(clip)["attempts"].get(platform, 0)

    def set_status(self, clip: dict, status: str, why: str = "") -> None:
        e = self.entry(clip)
        e["status"] = status
        if why:
            e["why"] = why

    def pending(self, clips: list) -> list:
        return [c for c in clips if self.data["clips"].get(c["id"], {}).get("status", "pending") == "pending"]

    def posted(self, since_days: int = 14) -> list:
        cutoff = time.time() - since_days * 86400
        out = []
        for cid, e in self.data["clips"].items():
            if any(p.get("at", 0) >= cutoff for p in e["platforms"].values()):
                out.append((cid, e))
        return out

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8")
