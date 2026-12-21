"""Comment engagement agent for ClutchClipz: fetch, triage, draft, review, send, log.

Safe by default: nothing is posted until a human approves it, and the opt-in auto mode only
sends low-risk replies (praise and emoji) within daily caps.
"""

from __future__ import annotations
