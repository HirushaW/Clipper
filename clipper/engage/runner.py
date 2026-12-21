"""The engage workflow: fetch -> triage -> draft -> (human approval) -> send, with a full log."""

from __future__ import annotations

import json
import random
import time
from pathlib import Path

from . import models as m
from .platforms import Platform, PlatformError, Unsupported, get_platform
from .settings import EngageSettings
from .store import Store
from .triage import triage
from .voice import draft_reply, validate


def _post_titles(settings: EngageSettings) -> dict:
    if settings.posts_file and Path(settings.posts_file).exists():
        return json.loads(Path(settings.posts_file).read_text(encoding="utf-8"))
    return {}


def ingest(store: Store, comments: list, settings: EngageSettings) -> dict:
    """Store new comments, triage them and draft replies. Returns counts. Sends nothing."""
    titles = _post_titles(settings)
    counts = {"new": 0, "drafted": 0, "flagged": 0, "skipped": 0, "like_only": 0}
    for c in comments:
        c.post_title = c.post_title or titles.get(c.platform, {}).get(c.post_id, {}).get("title", "")
        if not store.add_if_new(c):
            continue
        counts["new"] += 1
        d = triage(c, tuple(settings.own_names))
        base = dict(category=d.category, risk=d.risk, action=d.action, auto_ok=int(d.auto_ok),
                    reason=d.reason, hide_candidate=int(d.hide_candidate))
        if d.action == "draft":
            draft = draft_reply(c, d, store.recent_replies(c.platform), settings.llm, settings.llm_model)
            problems = validate(draft.text) if draft else ["no draft"]
            if draft and not problems:
                store.update(c.platform, c.comment_id, status=m.DRAFTED, draft=draft.text, source=draft.source, **base)
                counts["drafted"] += 1
            else:
                store.update(c.platform, c.comment_id, status=m.FLAGGED, **base)
                counts["flagged"] += 1
        elif d.action == "flag":
            store.update(c.platform, c.comment_id, status=m.FLAGGED, **base)
            counts["flagged"] += 1
        elif d.action == "like":
            store.update(c.platform, c.comment_id, status=m.SKIPPED, **base)
            counts["like_only"] += 1
        else:
            store.update(c.platform, c.comment_id, status=m.SKIPPED, **base)
            counts["skipped"] += 1
        store.log("triaged", platform=c.platform, comment_id=c.comment_id, **base)
    return counts


def fetch(store: Store, settings: EngageSettings, platforms: list, limit_posts: int) -> dict:
    """Read-only against the platforms: pull comments and triage them."""
    result = {}
    for name in platforms:
        try:
            comments = get_platform(name).fetch_new(limit_posts)
        except PlatformError as exc:
            store.log("fetch_error", platform=name, error=str(exc))
            result[name] = {"error": str(exc)}
            continue
        result[name] = ingest(store, comments, settings)
    return result


def approve(store: Store, platform: str, comment_id: str, text: str | None = None) -> str:
    row = store.get(platform, comment_id)
    if not row or row["status"] not in (m.DRAFTED, m.APPROVED, m.FLAGGED):
        return "not found or not approvable"
    if row["category"] in (m.TOXIC, m.SENSITIVE, m.SPAM):
        return "refused: toxic, sensitive and spam comments are never replied to"
    final = (text or row["final"] or row["draft"] or "").strip()
    problems = validate(final)
    if problems:
        return "refused: " + ", ".join(problems)
    store.update(platform, comment_id, status=m.APPROVED, final=final)
    store.log("approved", platform=platform, comment_id=comment_id, text=final)
    return "approved"


def reject(store: Store, platform: str, comment_id: str) -> None:
    store.update(platform, comment_id, status=m.REJECTED)
    store.log("rejected", platform=platform, comment_id=comment_id)


def auto_approve(store: Store, settings: EngageSettings) -> int:
    """Opt-in: approve only low-risk drafts in the allowed categories. Needs auto_send in settings."""
    if not settings.auto_send:
        return 0
    n = 0
    for row in store.rows(m.DRAFTED):
        if row["auto_ok"] and row["risk"] == "low" and row["category"] in settings.auto_categories:
            if approve(store, row["platform"], row["comment_id"]) == "approved":
                store.log("auto_approved", platform=row["platform"], comment_id=row["comment_id"])
                n += 1
    return n


def send_approved(store: Store, settings: EngageSettings, dry_run: bool = False, sleep=time.sleep,
                  platform_factory=get_platform) -> dict:
    """Post every approved reply, honouring daily caps and pausing a human-like time between posts."""
    out = {"sent": 0, "failed": 0, "capped": 0, "dry_run": dry_run}
    clients: dict[str, Platform] = {}
    for row in store.rows(m.APPROVED):
        plat, cid = row["platform"], row["comment_id"]
        if store.sent_today(plat) >= settings.daily_cap.get(plat, 10):
            out["capped"] += 1
            continue
        text = row["final"] or row["draft"]
        if validate(text):
            store.update(plat, cid, status=m.FAILED, error="failed final safety check")
            out["failed"] += 1
            continue
        if dry_run:
            out["sent"] += 1
            store.log("dry_run_send", platform=plat, comment_id=cid, text=text)
            continue
        try:
            client = clients.setdefault(plat, platform_factory(plat))
            reply_id = client.reply(cid, text)
            store.update(plat, cid, status=m.SENT, sent_at=time.time(), error=None)
            store.log("sent", platform=plat, comment_id=cid, reply_id=reply_id, text=text)
            out["sent"] += 1
            if settings.like_praise and row["category"] in (m.PRAISE, m.EMOJI):
                _try_like(store, client, row)
        except PlatformError as exc:
            store.update(plat, cid, status=m.FAILED, error=str(exc))
            store.log("send_error", platform=plat, comment_id=cid, error=str(exc))
            out["failed"] += 1
            if "HTTP 429" in str(exc) or "quota" in str(exc).lower():
                break                         # stop everything when a platform says slow down
        lo, hi = settings.delay_seconds
        sleep(random.uniform(lo, hi))
    return out


def _try_like(store: Store, client: Platform, row) -> None:
    if not row["can_like"]:
        return
    try:
        client.like(row["comment_id"])
        store.update(row["platform"], row["comment_id"], liked=1)
        store.log("liked", platform=row["platform"], comment_id=row["comment_id"])
    except (Unsupported, PlatformError) as exc:
        store.log("like_skipped", platform=row["platform"], comment_id=row["comment_id"], why=str(exc))


def hide_flagged(store: Store, settings: EngageSettings, platform_factory=get_platform) -> int:
    """Hide spam/toxic comments. Off unless hide_flagged is true in the settings."""
    if not settings.hide_flagged:
        return 0
    n = 0
    for row in store.rows(m.FLAGGED):
        if row["hide_candidate"] and row["can_hide"] and not row["hidden"]:
            try:
                platform_factory(row["platform"]).hide(row["comment_id"])
                store.update(row["platform"], row["comment_id"], hidden=1)
                store.log("hidden", platform=row["platform"], comment_id=row["comment_id"], category=row["category"])
                n += 1
            except (Unsupported, PlatformError) as exc:
                store.log("hide_error", platform=row["platform"], comment_id=row["comment_id"], error=str(exc))
    return n


def import_comments(store: Store, settings: EngageSettings, path: str) -> dict:
    """Browser/agent fallback: a JSON list of {platform, comment_id, post_id, author, text, ...}."""
    items = json.loads(Path(path).read_text(encoding="utf-8"))
    comments = [m.Comment(i["platform"], str(i["comment_id"]), str(i.get("post_id", "")), i.get("author", ""),
                          i.get("text", ""), i.get("ts", ""), i.get("post_title", "")) for i in items]
    return ingest(store, comments, settings)


def export_approved(store: Store, path: str) -> int:
    """Approved replies as JSON, for a browser session to post where there is no API."""
    rows = [{"platform": r["platform"], "comment_id": r["comment_id"], "post_id": r["post_id"],
             "author": r["author"], "comment": r["text"], "reply": r["final"] or r["draft"]}
            for r in store.rows(m.APPROVED)]
    Path(path).write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    return len(rows)


def mark_sent(store: Store, platform: str, comment_ids: list) -> int:
    n = 0
    for cid in comment_ids:
        row = store.get(platform, cid)
        if row and row["status"] == m.APPROVED:
            store.update(platform, cid, status=m.SENT, sent_at=time.time())
            store.log("sent_manually", platform=platform, comment_id=cid, text=row["final"] or row["draft"])
            n += 1
    return n
