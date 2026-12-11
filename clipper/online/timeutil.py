"""Small time helpers: ISO 8601 durations, RFC 3339 timestamps, H:MM:SS formatting."""

from __future__ import annotations

import re
from datetime import datetime, timezone

_DURATION_RE = re.compile(
    r"^P(?:(?P<days>\d+(?:\.\d+)?)D)?"
    r"(?:T(?:(?P<hours>\d+(?:\.\d+)?)H)?(?:(?P<minutes>\d+(?:\.\d+)?)M)?(?:(?P<seconds>\d+(?:\.\d+)?)S)?)?$"
)


def parse_iso_duration(text: str | None) -> float:
    """'PT3H2M10S' -> 10930.0 seconds. Returns 0.0 for empty or unknown values (e.g. 'P0D')."""
    if not text:
        return 0.0
    match = _DURATION_RE.match(text.strip())
    if not match:
        return 0.0
    parts = {k: float(v) if v else 0.0 for k, v in match.groupdict().items()}
    return parts["days"] * 86400 + parts["hours"] * 3600 + parts["minutes"] * 60 + parts["seconds"]


def parse_rfc3339(text: str | None) -> datetime | None:
    """'2026-12-01T14:03:22.123Z' -> aware datetime (UTC). None if missing or invalid."""
    if not text:
        return None
    value = text.strip()
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    # Python < 3.11 only accepts 0, 3 or 6 fraction digits; normalise to 6
    match = re.match(r"^(.*T\d{2}:\d{2}:\d{2})(?:\.(\d+))?(.*)$", value)
    if match:
        head, frac, tail = match.groups()
        value = head + ("." + (frac + "000000")[:6] if frac else "") + tail
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def fmt_hms(seconds: float) -> str:
    """3725.4 -> '1:02:05'; 65 -> '1:05'. Rounds down to whole seconds, like YouTube does."""
    total = max(0, int(seconds))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def parse_timestamp(text: str) -> float:
    """'01:02:03,450' / '01:02:03.450' / '1:02.5' / '0:01:02.000' -> seconds."""
    value = text.strip().replace(",", ".")
    parts = value.split(":")
    try:
        numbers = [float(p) for p in parts]
    except ValueError as exc:
        raise ValueError(f"Bad timestamp: {text!r}") from exc
    seconds = 0.0
    for number in numbers:
        seconds = seconds * 60 + number
    return seconds
