"""Autopilot settings: autopilot.config.json (committed, no secrets) over defaults."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Settings:
    platforms: list = field(default_factory=lambda: ["youtube", "facebook", "instagram"])
    clips_per_run: int = 1
    max_attempts: int = 3                       # per clip per platform before it is parked and you are alerted
    queue_low_warning: int = 4                  # alert when fewer clips than this are waiting
    # Copyright guard. A clip whose name, title, folder or source mentions a blocked term is never posted.
    blocklist: list = field(default_factory=lambda: ["ishowspeed", "i show speed", "speed darwin"])
    # If non-empty, ONLY clips whose source channel / source URL / folder mentions one of these are posted.
    allowlist: list = field(default_factory=list)
    credit_source: bool = True                  # "Clip from <channel>" line in the description
    hashtags: list = field(default_factory=lambda: ["#gaming", "#clutch", "#gamingclips"])
    llm: str = "none"                           # none | groq | gemini : optional title polish (key in env)
    llm_model: str | None = None
    min_bytes: int = 50_000
    max_bytes: int = 1_000_000_000


def load(path: str | None = None) -> Settings:
    s = Settings()
    p = Path(path or os.environ.get("AUTOPILOT_CONFIG", "autopilot.config.json"))
    if p.exists():
        for k, v in json.loads(p.read_text(encoding="utf-8")).items():
            if not hasattr(s, k):
                raise ValueError(f"Unknown setting '{k}' in {p}")
            setattr(s, k, v)
    return s
