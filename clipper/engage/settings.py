"""Engage settings: optional JSON file plus environment variables for secrets."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class EngageSettings:
    data_dir: str = "engage_data"
    own_names: list = field(default_factory=lambda: ["clutchclipz_live", "clutchclipz.live", "ClutchClipz"])
    auto_send: bool = False                     # must be true AND --auto passed to send without review
    auto_categories: list = field(default_factory=lambda: ["praise", "emoji"])
    daily_cap: dict = field(default_factory=lambda: {"youtube": 15, "facebook": 15, "instagram": 15})
    delay_seconds: list = field(default_factory=lambda: [25, 90])   # random pause between sends
    hide_flagged: bool = False                  # hide spam/toxic on the platform (off until you approve)
    like_praise: bool = True                    # like praise/emoji comments where the API allows it
    llm: str = "none"
    llm_model: str | None = None
    posts_file: str | None = None               # optional {platform: {post_id: {title,...}}}

    @property
    def db_path(self) -> Path:
        return Path(self.data_dir) / "state.db"

    @property
    def log_path(self) -> Path:
        return Path(self.data_dir) / "log.jsonl"


def load_settings(path: str | None = None) -> EngageSettings:
    settings = EngageSettings()
    candidate = Path(path or os.environ.get("ENGAGE_CONFIG", "engage.config.json"))
    if candidate.exists():
        data = json.loads(candidate.read_text(encoding="utf-8"))
        for key, value in data.items():
            if not hasattr(settings, key):
                raise ValueError(f"Unknown setting '{key}' in {candidate}")
            setattr(settings, key, value)
    return settings
