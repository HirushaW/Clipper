"""python -m clipper.engage <command>. Review-first: nothing is posted without approval."""

from __future__ import annotations

import argparse
import sys

from . import runner
from .models import APPROVED, DRAFTED, FLAGGED, PLATFORMS
from .settings import load_settings
from .store import Store


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="clipper.engage", description="ClutchClipz comment reply agent")
    p.add_argument("--config", default=None, help="settings JSON (default engage.config.json if present)")
    sub = p.add_subparsers(dest="cmd", required=True)

    f = sub.add_parser("fetch", help="read new comments from the platform APIs, triage, draft (posts nothing)")
    f.add_argument("--platform", choices=PLATFORMS, action="append", help="default: all three")
    f.add_argument("--posts", type=int, default=10, help="how many recent posts to read (use 100 for the backlog)")

    imp = sub.add_parser("import", help="load comments from a JSON file (browser/agent fallback)")
    imp.add_argument("file")

    sub.add_parser("review", help="step through drafts: approve, edit, reject, skip")
    sub.add_parser("list", help="show drafts, flagged comments and approved replies")

    a = sub.add_parser("approve", help="approve drafts by id, or --safe for all low-risk drafts")
    a.add_argument("ids", nargs="*")
    a.add_argument("--safe", action="store_true", help="approve every low-risk praise/emoji draft")

    s = sub.add_parser("send", help="post approved replies (daily caps and pauses apply)")
    s.add_argument("--dry-run", action="store_true")
    s.add_argument("--auto", action="store_true", help="also auto-approve safe drafts; needs auto_send=true in settings")

    run = sub.add_parser("run", help="fetch then send; review-first unless --auto and auto_send=true")
    run.add_argument("--auto", action="store_true")
    run.add_argument("--posts", type=int, default=10)

    sub.add_parser("export", help="write approved replies to approved.json for a browser session")
    ms = sub.add_parser("mark-sent", help="record replies you posted by hand")
    ms.add_argument("platform", choices=PLATFORMS)
    ms.add_argument("ids", nargs="+")
    sub.add_parser("status", help="counts by status")
    return p


def _show(row) -> str:
    return (f"[{row['platform']}] {row['comment_id'][-10:]}  {row['category']}/{row['risk']}  {row['author']}: "
            f"{row['text'][:120]!r}\n      -> {row['final'] or row['draft'] or '(no reply)'}")


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    settings = load_settings(args.config)
    store = Store(settings.db_path, settings.log_path)

    if args.cmd == "fetch":
        print(runner.fetch(store, settings, args.platform or list(PLATFORMS), args.posts))
    elif args.cmd == "import":
        print(runner.import_comments(store, settings, args.file))
    elif args.cmd == "list":
        for status in (DRAFTED, APPROVED, FLAGGED):
            rows = store.rows(status)
            print(f"\n== {status} ({len(rows)})")
            for r in rows:
                print(_show(r))
    elif args.cmd == "review":
        for r in store.rows(DRAFTED):
            print("\n" + _show(r))
            choice = input("[a]pprove  [e]dit  [r]eject  [s]kip  [q]uit > ").strip().lower()
            if choice == "q":
                break
            if choice == "a":
                print(runner.approve(store, r["platform"], r["comment_id"]))
            elif choice == "e":
                print(runner.approve(store, r["platform"], r["comment_id"], input("new reply: ")))
            elif choice == "r":
                runner.reject(store, r["platform"], r["comment_id"])
    elif args.cmd == "approve":
        if args.safe:
            for r in store.rows(DRAFTED):
                if r["auto_ok"] and r["risk"] == "low":
                    runner.approve(store, r["platform"], r["comment_id"])
        for cid in args.ids:
            row = store.find(cid)
            print(cid, runner.approve(store, row["platform"], row["comment_id"]) if row else "not found")
    elif args.cmd == "send":
        if args.auto:
            print("auto-approved:", runner.auto_approve(store, settings))
        print(runner.send_approved(store, settings, args.dry_run))
        runner.hide_flagged(store, settings)
    elif args.cmd == "run":
        print(runner.fetch(store, settings, list(PLATFORMS), args.posts))
        if args.auto:
            print("auto-approved:", runner.auto_approve(store, settings))
        print(runner.send_approved(store, settings))
        runner.hide_flagged(store, settings)
    elif args.cmd == "export":
        print(runner.export_approved(store, "approved.json"), "replies written to approved.json")
    elif args.cmd == "mark-sent":
        print(runner.mark_sent(store, args.platform, args.ids))
    elif args.cmd == "status":
        print(store.counts())
    return 0


if __name__ == "__main__":
    sys.exit(main())
