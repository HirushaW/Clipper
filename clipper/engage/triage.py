"""Rule-based comment triage. Deliberately conservative: when unsure, a human decides.

Order matters: sensitive and toxic are checked first, so a nasty or risky comment can never
fall through to an automatic friendly reply.
"""

from __future__ import annotations

import re
import unicodedata

from .models import (EMOJI, FOREIGN, NEUTRAL, PRAISE, QUESTION, SENSITIVE, SPAM, TOXIC, Comment,
                     Decision)

_LEET = str.maketrans({"0": "o", "1": "i", "!": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s"})

URL_RE = re.compile(r"(https?://|www\.|\b[a-z0-9-]+\.(com|net|org|io|ly|me|gg|tv|xyz|co|link|shop)\b)", re.I)
SPAM_RE = re.compile(
    r"(sub\s*4\s*sub|s4s|check (out )?my (channel|page|profile)|follow (me|back)|dm me|"
    r"telegram|whats\s*app|crypto|bitcoin|forex|invest(ment)?|giveaway|promo ?code|"
    r"click (the )?link|free (v-?bucks|robux|gift)|earn \$|\$\d{3,}|onlyfans|"
    r"(.)\3{7,})", re.I)
# Slurs and direct abuse. Matched on a leet-normalised, letter-only copy of the text.
TOXIC_RE = re.compile(
    r"(kys|kill\s*(your|ur)\s*self|niqq|nigg|fagg?ot|retard|cunt|whore|slut|tranny|"
    r"shut\s*(the\s*)?(up|ur)|go\s*die|hope\s*you\s*die|you\s*suck|trash|garbage|"
    r"idiot|moron|stupid|loser|dumbass|piece\s*of\s*shit)", re.I)
SENSITIVE_RE = re.compile(
    r"(suicid|self\s*harm|kill\s*(myself|him|her|them)|want\s*to\s*die|depress|abuse|rape|"
    r"copyright|dmca|take\s*(it|this|that)\s*down|remove\s*(it|this|that|my)|"
    r"stole|stolen|steal|re-?upload|not\s*(your|ur)\s*(content|clip|video)|no\s*credit|credit\s*(him|her|them|the)|"
    r"lawyer|lawsuit|\bsue\b|report(ed|ing)?\b|scam|fake|"
    r"my\s*(address|number|phone)|doxx?|sponsor|collab|business|inquir|email\s*me|"
    r"politic|trump|biden|israel|palestin|religio|\bgod\b|allah)", re.I)
QUESTION_START = re.compile(r"^\s*(what|which|who|when|where|how|why|is|are|does|do|can|could|will|was|link)\b", re.I)
PRAISE_RE = re.compile(
    r"\b(fire|goat|insane|crazy|cracked|clutch|banger|sick|nuts|cold|clean|wow|omg|w\b|"
    r"lol|lmao|lmfao|haha+|funny|hilarious|dead|cooked|legend|peak|best|love|great|nice|"
    r"epic|goated|unreal|nasty|crazy|bro|damn|bruh|let'?s go|lets go|gg|ez|based)\b", re.I)
EMOJI_ONLY_RE = re.compile(r"^[\W_\d]*$", re.U)


def _letters_only(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text.lower()).translate(_LEET)
    return re.sub(r"[^a-z\s]", "", folded)


def _non_latin_share(text: str) -> float:
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return 0.0
    return sum(1 for c in letters if ord(c) > 0x024F) / len(letters)


def triage(comment: Comment, own_names: tuple = ()) -> Decision:
    text = (comment.text or "").strip()
    flat = _letters_only(text)
    squashed = re.sub(r"\s+", "", flat)

    if not text:
        return Decision(NEUTRAL, "low", "skip", False, "empty comment")
    if comment.author and comment.author.lower().lstrip("@") in {n.lower().lstrip("@") for n in own_names}:
        return Decision(NEUTRAL, "low", "skip", False, "written by our own account")

    if TOXIC_RE.search(flat) or TOXIC_RE.search(squashed):
        return Decision(TOXIC, "high", "flag", False, "slur, insult or abuse; never answered", hide_candidate=True)
    if SENSITIVE_RE.search(text) or SENSITIVE_RE.search(flat):
        return Decision(SENSITIVE, "high", "flag", False,
                        "touches copyright, credit, safety, money, politics or a business ask; human only")
    if SPAM_RE.search(text) or URL_RE.search(text):
        return Decision(SPAM, "medium", "flag", False, "link or promotion; likely spam", hide_candidate=True)
    if _non_latin_share(text) > 0.4:
        return Decision(FOREIGN, "medium", "like", False, "not English; like only, human may reply")
    if EMOJI_ONLY_RE.match(text):
        return Decision(EMOJI, "low", "draft", True, "emoji or symbols only")
    if "?" in text or QUESTION_START.match(text):
        return Decision(QUESTION, "medium", "draft", False, "question; needs a human check before sending")
    if PRAISE_RE.search(text) and len(text) <= 80:
        return Decision(PRAISE, "low", "draft", True, "short positive reaction")
    return Decision(NEUTRAL, "medium", "draft", False, "no clear category; review before sending")
