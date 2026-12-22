"""Pre-flight checks. A clip that fails is parked (never posted) and reported."""

from __future__ import annotations

from .settings import Settings


def _haystack(clip: dict) -> str:
    return " ".join(str(clip.get(k) or "") for k in
                    ("name", "title", "folder", "source", "channel", "video_title")).lower()


def check(clip: dict, s: Settings) -> str | None:
    """Return the reason this clip must not be posted, or None when it is fine."""
    text = _haystack(clip)
    for term in s.blocklist:
        if term.lower() in text:
            return f"blocked source/term '{term}' (copyright guard)"
    if s.allowlist and not any(term.lower() in text for term in s.allowlist):
        return "source is not on the allowlist (no permission on record)"
    if clip["size"] < s.min_bytes:
        return "file is too small to be a real clip"
    if clip["size"] > s.max_bytes:
        return "file is too large"
    return None
