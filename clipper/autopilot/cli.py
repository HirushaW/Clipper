"""python -m clipper.autopilot <post|report|check>. Built to run unattended in GitHub Actions."""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

from . import copy as copywriter
from . import guard, publish
from .google import Google
from .http import ApiError
from .ledger import Ledger
from .report import collect, markdown
from .settings import load


def _alert(msg: str) -> None:
    print(f"::error::{msg}")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(f"\n**ALERT:** {msg}\n")


def cmd_post(args) -> int:
    s = load(args.config)
    g = Google()
    ledger = Ledger(args.ledger)
    root = os.environ.get("DRIVE_FOLDER_ID")
    if not root:
        _alert("DRIVE_FOLDER_ID is not set")
        return 1
    clips = g.scan(root)
    problems = 0
    for c in ledger.pending(clips):
        why = guard.check(c, s)
        if why:
            ledger.set_status(c, "blocked", why)
            print(f"BLOCKED {c['name']}: {why}")
    waiting = ledger.pending(clips)
    if len(waiting) < s.queue_low_warning:
        _alert(f"Clip queue is low: {len(waiting)} clip(s) left in Drive. Generate more with Clipper.")
        ledger.data["alerts"]["queue_low"] = len(waiting)
        out = os.environ.get("GITHUB_OUTPUT")
        if out:
            with open(out, "a", encoding="utf-8") as f:
                f.write(f"queue_low={len(waiting)}\n")
    posted = 0
    for c in waiting:
        if posted >= s.clips_per_run:
            break
        todo = [p for p in s.platforms if not ledger.done(c, p) and ledger.attempts(c, p) < s.max_attempts]
        if not todo:
            if all(ledger.done(c, p) for p in s.platforms):
                ledger.set_status(c, "posted")
            else:
                ledger.set_status(c, "failed", "gave up after repeated errors")
                _alert(f"Gave up on '{c['name']}' after {s.max_attempts} tries: {ledger.entry(c).get('last_error')}")
                problems += 1
            continue
        meta = copywriter.build(c, s, index=len(ledger.data["clips"]))
        ledger.entry(c)["title"] = meta["title"]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / c["name"]
            print(f"Downloading {c['name']} ({c['size'] // 1024} KB)")
            g.download(c["id"], path)
            for p in todo:
                try:
                    if args.dry_run:
                        print(f"[dry-run] would post to {p}: {meta['title']}")
                        continue
                    if p == "youtube":
                        pid, url = publish.youtube(g, path, meta)
                    elif p == "facebook":
                        pid, url = publish.facebook(path, meta)
                    else:
                        pid, url = publish.instagram(path, meta)
                    ledger.record(c, p, pid, url)
                    print(f"POSTED {p}: {url}")
                except ApiError as exc:
                    n = ledger.fail(c, p, str(exc))
                    _alert(f"{p} failed for '{c['name']}' (attempt {n}/{s.max_attempts}): {exc}")
                    problems += 1
                ledger.save()
        if all(ledger.done(c, p) for p in s.platforms):
            ledger.set_status(c, "posted")
        posted += 1
    if not args.dry_run:
        ledger.save()
    return 1 if problems else 0


def cmd_report(args) -> int:
    ledger = Ledger(args.ledger)
    text = markdown(collect(Google(), ledger))
    print(text)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        Path(summary).write_text(text, encoding="utf-8")
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text, encoding="utf-8")
    return 2 if "not public" in text or "not found" in text else 0


def cmd_check(args) -> int:
    """Verify every secret works without posting anything."""
    g, bad = Google(), 0
    try:
        g.headers()
        n = len(g.scan(os.environ["DRIVE_FOLDER_ID"]))
        print(f"Google OK. {n} clip(s) found in Drive.")
    except (ApiError, KeyError) as exc:
        print(f"Google FAILED: {exc}")
        bad += 1
    from .http import env, request
    import urllib.parse
    try:
        base = publish._meta_base()
        t = env("META_PAGE_TOKEN")
        fb = request(f"{base}/{env('FB_PAGE_ID')}?" + urllib.parse.urlencode({"fields": "name", "access_token": t}))
        ig = request(f"{base}/{env('IG_USER_ID')}?" + urllib.parse.urlencode({"fields": "username", "access_token": t}))
        print(f"Meta OK. Page '{fb.get('name')}', Instagram @{ig.get('username')}")
    except ApiError as exc:
        print(f"Meta FAILED: {exc}")
        bad += 1
    return 1 if bad else 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="clipper.autopilot")
    p.add_argument("--config", default=None)
    p.add_argument("--ledger", default=os.environ.get("AUTOPILOT_LEDGER", "autopilot_state/ledger.json"))
    sub = p.add_subparsers(dest="cmd", required=True)
    post = sub.add_parser("post", help="post the next clip(s) from Drive to every platform")
    post.add_argument("--dry-run", action="store_true")
    rep = sub.add_parser("report", help="daily performance report")
    rep.add_argument("--out")
    sub.add_parser("check", help="test the secrets without posting")
    args = p.parse_args(argv)
    return {"post": cmd_post, "report": cmd_report, "check": cmd_check}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
