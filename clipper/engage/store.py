"""SQLite state (dedupe, drafts, status) plus an append-only JSONL audit log."""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

from .models import NEW, Comment

SCHEMA = """
CREATE TABLE IF NOT EXISTS comments (
  platform TEXT, comment_id TEXT, post_id TEXT, post_title TEXT, author TEXT, text TEXT, ts TEXT,
  likes INTEGER DEFAULT 0, can_like INTEGER DEFAULT 0, can_hide INTEGER DEFAULT 0,
  category TEXT, risk TEXT, action TEXT, auto_ok INTEGER DEFAULT 0, reason TEXT, hide_candidate INTEGER DEFAULT 0,
  status TEXT DEFAULT 'new', draft TEXT, final TEXT, source TEXT,
  liked INTEGER DEFAULT 0, hidden INTEGER DEFAULT 0, error TEXT,
  first_seen REAL, sent_at REAL,
  PRIMARY KEY (platform, comment_id)
);
CREATE INDEX IF NOT EXISTS idx_status ON comments(status);
"""


class Store:
    def __init__(self, db_path: Path, log_path: Path):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(db_path))
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.log_path = log_path

    def log(self, event: str, **fields) -> None:
        record = {"t": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "event": event, **fields}
        with open(self.log_path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    def add_if_new(self, c: Comment) -> bool:
        cur = self.db.execute(
            "INSERT OR IGNORE INTO comments (platform, comment_id, post_id, post_title, author, text, ts, likes,"
            " can_like, can_hide, status, first_seen) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (c.platform, c.comment_id, c.post_id, c.post_title, c.author, c.text, c.ts, c.likes,
             int(c.can_like), int(c.can_hide), NEW, time.time()))
        self.db.commit()
        if cur.rowcount:
            self.log("seen", platform=c.platform, comment_id=c.comment_id, author=c.author, text=c.text)
        return bool(cur.rowcount)

    def update(self, platform: str, comment_id: str, **fields) -> None:
        cols = ", ".join(f"{k}=?" for k in fields)
        self.db.execute(f"UPDATE comments SET {cols} WHERE platform=? AND comment_id=?",
                        (*fields.values(), platform, comment_id))
        self.db.commit()

    def rows(self, status: str | None = None, platform: str | None = None) -> list:
        sql, args = "SELECT * FROM comments WHERE 1=1", []
        if status:
            sql += " AND status=?"
            args.append(status)
        if platform:
            sql += " AND platform=?"
            args.append(platform)
        return list(self.db.execute(sql + " ORDER BY first_seen", args))

    def get(self, platform: str, comment_id: str):
        return self.db.execute("SELECT * FROM comments WHERE platform=? AND comment_id=?",
                               (platform, comment_id)).fetchone()

    def find(self, short_id: str):
        """Accept the full comment id or a unique prefix/suffix of at least 6 characters."""
        rows = list(self.db.execute("SELECT * FROM comments WHERE comment_id LIKE ? OR comment_id LIKE ?",
                                    (short_id + "%", "%" + short_id)))
        return rows[0] if len(rows) == 1 else None

    def sent_today(self, platform: str) -> int:
        since = time.time() - 24 * 3600
        return self.db.execute("SELECT COUNT(*) FROM comments WHERE platform=? AND status='sent' AND sent_at>?",
                               (platform, since)).fetchone()[0]

    def recent_replies(self, platform: str, limit: int = 12) -> set:
        rows = self.db.execute("SELECT final FROM comments WHERE platform=? AND status='sent' "
                               "ORDER BY sent_at DESC LIMIT ?", (platform, limit))
        return {r[0] for r in rows}

    def counts(self) -> dict:
        return {r[0]: r[1] for r in self.db.execute("SELECT status, COUNT(*) FROM comments GROUP BY status")}
