"""All user-controllable settings in one place, with validation."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Optional

ASPECTS = {"9:16": (1080, 1920), "1:1": (1080, 1080), "16:9": (1920, 1080)}
CROP_MODES = ("center", "face", "fit")
LLM_PROVIDERS = ("none", "ollama", "groq", "gemini")
WHISPER_MODELS = ("tiny", "base", "small", "medium", "large-v3", "turbo", "distil-large-v3")
CAPTION_POSITIONS = ("lower", "middle", "upper")

DEFAULT_WEIGHTS = {"chat": 0.40, "heatmap": 0.30, "audio": 0.20, "text": 0.10}


@dataclass
class Settings:
    # what to make
    clips: int = 5
    min_len: float = 20.0
    max_len: float = 60.0
    aspect: str = "9:16"
    crop: str = "center"
    # captions
    captions: bool = True
    caption_pos: str = "lower"
    caption_size: float = 1.0          # multiplier on the default font size
    caption_color: str = "white"       # base text colour
    highlight_color: str = "yellow"    # colour of the word being spoken
    words_per_caption: int = 3
    # webcam (x, y, w, h) as fractions 0-1 of the source frame, or pixels
    webcam: Optional[tuple[float, float, float, float]] = None
    webcam_height: float = 0.35
    # music
    music: Optional[str] = None
    music_volume: float = 0.12
    # analysis
    whisper_model: str = "small"
    language: Optional[str] = None
    device: str = "auto"
    chat_delay: float = 8.0
    weights: dict = field(default_factory=lambda: dict(DEFAULT_WEIGHTS))
    # optional LLM
    llm: str = "none"
    llm_model: Optional[str] = None
    # download
    max_height: int = 1080
    cookies_from_browser: Optional[str] = None
    cookies_file: Optional[str] = None
    # output
    out_dir: str = "output"

    def validate(self) -> "Settings":
        if not 1 <= int(self.clips) <= 30:
            raise ValueError("Number of clips must be between 1 and 30.")
        self.clips = int(self.clips)
        if not 5 <= self.min_len <= self.max_len <= 180:
            raise ValueError("Clip length must satisfy 5 <= min length <= max length <= 180 seconds.")
        if self.aspect not in ASPECTS:
            raise ValueError(f"Aspect must be one of {list(ASPECTS)}.")
        if self.crop not in CROP_MODES:
            raise ValueError(f"Crop mode must be one of {CROP_MODES}.")
        if self.caption_pos not in CAPTION_POSITIONS:
            raise ValueError(f"Caption position must be one of {CAPTION_POSITIONS}.")
        if self.llm not in LLM_PROVIDERS:
            raise ValueError(f"LLM must be one of {LLM_PROVIDERS}.")
        if not 0.15 <= self.webcam_height <= 0.6:
            raise ValueError("Webcam height must be between 0.15 and 0.6 of the output height.")
        if not 0 <= self.music_volume <= 1:
            raise ValueError("Music volume must be between 0 and 1.")
        if not 1 <= int(self.words_per_caption) <= 6:
            raise ValueError("Words per caption must be between 1 and 6.")
        if self.webcam is not None:
            if len(self.webcam) != 4 or any(v < 0 for v in self.webcam) or self.webcam[2] <= 0 or self.webcam[3] <= 0:
                raise ValueError("Webcam region must be x,y,w,h with positive width and height.")
        bad = set(self.weights) - set(DEFAULT_WEIGHTS)
        if bad:
            raise ValueError(f"Unknown weight names: {bad}. Use {list(DEFAULT_WEIGHTS)}.")
        return self

    @property
    def output_size(self) -> tuple[int, int]:
        return ASPECTS[self.aspect]

    def to_dict(self) -> dict:
        return asdict(self)


def parse_webcam(text: str | None) -> Optional[tuple[float, float, float, float]]:
    """Parse 'x,y,w,h' (fractions like 0.7,0,0.3,0.3 or pixels like 1500,0,420,240)."""
    if not text or not str(text).strip():
        return None
    parts = [p for p in str(text).replace(" ", "").split(",") if p]
    if len(parts) != 4:
        raise ValueError("Webcam region must have 4 numbers: x,y,w,h")
    return tuple(float(p) for p in parts)  # type: ignore[return-value]


def parse_weights(text: str | None) -> dict:
    weights = dict(DEFAULT_WEIGHTS)
    if not text:
        return weights
    for item in text.split(","):
        if not item.strip():
            continue
        k, _, v = item.partition("=")
        k = k.strip()
        if k not in DEFAULT_WEIGHTS:
            raise ValueError(f"Unknown weight '{k}'. Use {list(DEFAULT_WEIGHTS)}.")
        weights[k] = float(v)
    return weights
