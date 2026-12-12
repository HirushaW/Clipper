"""Settings dataclass and validation."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

ASPECTS = {
    "9:16": (1080, 1920),
    "1:1": (1080, 1080),
    "16:9": (1920, 1080),
}
# frame = whole video in the middle with blur, camera on top and captions below; the rest fill the frame
CROPS = ("frame", "center", "face", "fit")
CAPTION_POSITIONS = ("lower", "middle", "upper")
WHISPER_MODELS = ("tiny", "base", "small", "medium", "large-v3", "turbo")
LLM_PROVIDERS = ("none", "groq", "gemini")
# heatmap = public "most replayed"; retention = your own channel's Analytics curve (replaces heatmap)
DEFAULT_WEIGHTS = {
    "chat": 0.35, "heatmap": 0.25, "retention": 0.25, "audio": 0.20,
    "transcript": 0.15, "viewers": 0.05, "markers": 0.50,
}

# ASS colours are &HBBGGRR&
COLORS = {
    "white": "FFFFFF",
    "yellow": "00FFFF",
    "green": "00FF00",
    "cyan": "FFFF00",
    "red": "0000FF",
    "pink": "B469FF",
    "orange": "00A5FF",
    "black": "000000",
}


def parse_weights(text: str | dict | None) -> dict:
    """'chat=0.4,heatmap=0.3' -> dict. Missing keys keep their defaults."""
    weights = dict(DEFAULT_WEIGHTS)
    if not text:
        return weights
    if isinstance(text, dict):
        items = list(text.items())
    else:
        items = []
        for part in str(text).split(","):
            part = part.strip()
            if not part:
                continue
            if "=" not in part:
                raise ValueError(f"Bad weight '{part}'. Use the form chat=0.35,heatmap=0.25,audio=0.2")
            key, value = part.split("=", 1)
            items.append((key.strip(), value.strip()))
    for key, value in items:
        if key not in DEFAULT_WEIGHTS:
            raise ValueError(f"Unknown signal '{key}' in weights. Allowed: {', '.join(DEFAULT_WEIGHTS)}")
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"Weight for '{key}' must be a number, got '{value}'") from None
        if number < 0:
            raise ValueError(f"Weight for '{key}' cannot be negative")
        weights[key] = number
    if sum(weights.values()) <= 0:
        raise ValueError("At least one signal weight must be greater than zero")
    return weights


def parse_webcam(text: str | tuple | list | None) -> tuple[float, float, float, float] | None:
    """'x,y,w,h' as fractions (0-1) or pixels of the source frame."""
    if text is None or text == "":
        return None
    if isinstance(text, (tuple, list)):
        parts = list(text)
    else:
        parts = [p.strip() for p in str(text).split(",")]
    if len(parts) != 4:
        raise ValueError("Webcam region must be four numbers: x,y,w,h (fractions 0-1 or pixels)")
    try:
        x, y, w, h = (float(p) for p in parts)
    except (TypeError, ValueError):
        raise ValueError(f"Webcam region must be four numbers, got '{text}'") from None
    if min(x, y) < 0 or w <= 0 or h <= 0:
        raise ValueError("Webcam region needs x,y >= 0 and w,h > 0")
    fractional = all(v <= 1.0 for v in (x, y, w, h))
    if fractional and (x + w > 1.0 + 1e-6 or y + h > 1.0 + 1e-6):
        raise ValueError("Webcam region (as fractions) goes outside the frame")
    return (x, y, w, h)


def webcam_to_pixels(region, src_w: int, src_h: int) -> tuple[int, int, int, int]:
    """Convert a parsed webcam region to even pixel values inside the source frame."""
    x, y, w, h = region
    if all(v <= 1.0 for v in region):
        x, w = x * src_w, w * src_w
        y, h = y * src_h, h * src_h
    x, y = int(round(x)), int(round(y))
    w, h = int(round(w)) // 2 * 2, int(round(h)) // 2 * 2
    if w < 16 or h < 16:
        raise ValueError("Webcam region is too small")
    if x + w > src_w or y + h > src_h:
        raise ValueError(
            f"Webcam region {x},{y},{w},{h} goes outside the {src_w}x{src_h} source frame"
        )
    return x, y, w, h


@dataclass
class Settings:
    source: str = ""
    clips: int = 8
    min_len: float = 20.0
    max_len: float = 60.0
    min_gap: float = 120.0
    aspect: str = "9:16"
    crop: str = "frame"
    top_title: bool = True
    captions: bool = True
    caption_size: int = 80
    caption_color: str = "white"
    caption_highlight: str = "yellow"
    caption_pos: str = "lower"
    webcam: tuple | None = None
    webcam_height: float = 0.35
    music: str | None = None
    music_volume: float = 0.12
    use_audio: bool = True
    whisper_model: str = "base"
    language: str | None = None
    device: str = "auto"
    llm: str = "none"
    llm_key: str | None = None
    llm_model: str | None = None
    weights: dict = field(default_factory=lambda: dict(DEFAULT_WEIGHTS))
    chat_delay: float = 8.0
    max_height: int = 1080
    cookies_from_browser: str | None = None
    cookies: str | None = None
    out: str = "output"

    def __post_init__(self) -> None:
        self.validate()

    @property
    def output_size(self) -> tuple[int, int]:
        return ASPECTS[self.aspect]

    def validate(self) -> None:
        try:
            self.clips = int(self.clips)
            self.min_len = float(self.min_len)
            self.max_len = float(self.max_len)
            self.caption_size = int(self.caption_size)
            self.webcam_height = float(self.webcam_height)
            self.music_volume = float(self.music_volume)
            self.chat_delay = float(self.chat_delay)
            self.min_gap = float(self.min_gap)
            self.max_height = int(self.max_height)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"A numeric setting has a non-numeric value: {exc}") from None

        if not 1 <= self.clips <= 100:
            raise ValueError("Number of clips must be between 1 and 100")
        if not (5 <= self.min_len <= self.max_len <= 900):
            raise ValueError("Clip length needs 5 <= min_len <= max_len <= 900 seconds")
        if not 0 <= self.min_gap <= 3600:
            raise ValueError("Gap between clips must be between 0 and 3600 seconds")
        if self.aspect not in ASPECTS:
            raise ValueError(f"Aspect must be one of {', '.join(ASPECTS)}")
        if self.crop not in CROPS:
            raise ValueError(f"Crop mode must be one of {', '.join(CROPS)}")
        if self.caption_pos not in CAPTION_POSITIONS:
            raise ValueError(f"Caption position must be one of {', '.join(CAPTION_POSITIONS)}")
        if not 20 <= self.caption_size <= 300:
            raise ValueError("Caption size must be between 20 and 300")
        for name in (self.caption_color, self.caption_highlight):
            if name not in COLORS:
                raise ValueError(f"Unknown caption colour '{name}'. Allowed: {', '.join(COLORS)}")
        self.webcam = parse_webcam(self.webcam)
        if not 0.15 <= self.webcam_height <= 0.7:
            raise ValueError("Webcam height must be between 0.15 and 0.7 of the output height")
        if not 0 <= self.music_volume <= 1:
            raise ValueError("Music volume must be between 0 and 1")
        if self.whisper_model not in WHISPER_MODELS:
            raise ValueError(f"Whisper model must be one of {', '.join(WHISPER_MODELS)}")
        if self.device not in ("auto", "cpu", "cuda"):
            raise ValueError("Device must be auto, cpu or cuda")
        if self.llm not in LLM_PROVIDERS:
            raise ValueError(f"LLM must be one of {', '.join(LLM_PROVIDERS)}")
        self.weights = parse_weights(self.weights)
        if not 0 <= self.chat_delay <= 60:
            raise ValueError("Chat delay must be between 0 and 60 seconds")
        if not 144 <= self.max_height <= 4320:
            raise ValueError("Max video height must be between 144 and 4320")
        self.language = (self.language or None)
        if self.language in ("auto", "Auto"):
            self.language = None
        self.music = self.music or None
        self.llm_model = self.llm_model or None
        self.llm_key = self.llm_key or None
        self.captions = bool(self.captions)
        self.top_title = bool(self.top_title)
        self.use_audio = bool(self.use_audio)

    def to_dict(self, secrets: bool = False) -> dict:
        data = asdict(self)
        if not secrets:
            for key in ("llm_key", "cookies", "cookies_from_browser"):
                data.pop(key, None)
        return data
