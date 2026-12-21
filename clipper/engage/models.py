"""Plain data types shared by the engage modules."""

from __future__ import annotations

from dataclasses import dataclass, field

PLATFORMS = ("youtube", "facebook", "instagram")

# Triage categories
SPAM, TOXIC, SENSITIVE, QUESTION, PRAISE, EMOJI, FOREIGN, NEUTRAL = (
    "spam", "toxic", "sensitive", "question", "praise", "emoji", "foreign", "neutral")

# Statuses of a stored comment
NEW, SKIPPED, FLAGGED, DRAFTED, APPROVED, SENT, REJECTED, FAILED = (
    "new", "skipped", "flagged", "drafted", "approved", "sent", "rejected", "failed")


@dataclass
class Comment:
    platform: str
    comment_id: str
    post_id: str
    author: str
    text: str
    ts: str = ""
    post_title: str = ""
    likes: int = 0
    can_like: bool = False
    can_hide: bool = False


@dataclass
class Decision:
    category: str
    risk: str            # low | medium | high
    action: str          # draft | like | flag | skip
    auto_ok: bool        # may be sent without a human in auto mode
    reason: str
    hide_candidate: bool = False


@dataclass
class ReplyDraft:
    text: str
    source: str = "template"   # template | llm
    notes: list = field(default_factory=list)
