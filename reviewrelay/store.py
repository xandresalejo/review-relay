"""C2 Review Store and Audit Log.

One table holds each review in three parts (Assignment 2, Section 7.3):
  source_*     written only by intake (C1), straight from Google
  screening_*  written only after the Rule Checker (C5) passes AI output
  decision_*   written only by the owner's actions (C6)

Every state change goes through `transition()`, which enforces the four
statuses and the allowed moves from Section 7.3 (NFR-07), and every action
is written to the audit log with a timestamp (FR-09).
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

PENDING, APPROVED, REJECTED, REMOVED = "PENDING", "APPROVED", "REJECTED", "REMOVED"
STATUSES = (PENDING, APPROVED, REJECTED, REMOVED)

# Allowed moves (Assignment 2, Section 7.3 status table, plus FR-11 edits).
ALLOWED = {
    PENDING: {APPROVED, REJECTED, REMOVED},
    APPROVED: {REMOVED, PENDING},
    REJECTED: {APPROVED, REMOVED, PENDING},
    REMOVED: {APPROVED, PENDING},
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS reviews (
    review_id          TEXT PRIMARY KEY,
    source_name        TEXT NOT NULL,
    source_rating      INTEGER NOT NULL,
    source_text        TEXT NOT NULL,
    source_posted_at   TEXT NOT NULL,
    source_updated_at  TEXT,
    source_google_url  TEXT,
    on_google          INTEGER NOT NULL DEFAULT 1,
    screening_label    TEXT,
    screening_category TEXT,
    screening_reason   TEXT,
    screening_draft    TEXT,
    screening_urgent   INTEGER NOT NULL DEFAULT 0,
    screening_model    TEXT,
    screening_prompt   TEXT,
    screening_result   TEXT,          -- SCREENED | NOT_SCREENED | NULL (not tried yet)
    screening_note     TEXT,          -- e.g. "Draft didn't pass checks"
    alert_sent         INTEGER NOT NULL DEFAULT 0,
    reminder_sent      INTEGER NOT NULL DEFAULT 0,
    decision_action    TEXT,
    decision_reply     TEXT,
    decision_at        TEXT,
    status             TEXT NOT NULL DEFAULT 'PENDING',
    created_at         TEXT NOT NULL,
    status_changed_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    at         TEXT NOT NULL,
    review_id  TEXT,
    actor      TEXT NOT NULL,      -- owner | system | ai | rule_checker
    action     TEXT NOT NULL,
    detail     TEXT
);
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS outbox (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    at         TEXT NOT NULL,
    review_id  TEXT,
    kind       TEXT NOT NULL,      -- URGENT_ALERT | REMINDER
    subject    TEXT NOT NULL,
    body       TEXT NOT NULL
);
"""

DEFAULT_SETTINGS = {"display_threshold": "3", "last_synced": "", "last_sync_error": ""}


class TransitionError(ValueError):
    """Raised when a status move is not allowed."""


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class Store:
    def __init__(self, db_path: Path | str):
        self.db_path = str(db_path)
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        for key, value in DEFAULT_SETTINGS.items():
            self.conn.execute(
                "INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (key, value)
            )
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    # ---------- audit log (FR-09) ----------
    def log(self, review_id: str | None, actor: str, action: str, detail: Any = "") -> None:
        if not isinstance(detail, str):
            detail = json.dumps(detail, ensure_ascii=False)
        self.conn.execute(
            "INSERT INTO audit_log(at, review_id, actor, action, detail) VALUES (?,?,?,?,?)",
            (now_iso(), review_id, actor, action, detail),
        )
        self.conn.commit()

    def audit(self, review_id: str | None = None) -> list[sqlite3.Row]:
        if review_id:
            cur = self.conn.execute(
                "SELECT * FROM audit_log WHERE review_id=? ORDER BY id", (review_id,)
            )
        else:
            cur = self.conn.execute("SELECT * FROM audit_log ORDER BY id")
        return cur.fetchall()

    # ---------- settings ----------
    def get_setting(self, key: str) -> str:
        row = self.conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else ""

    def set_setting(self, key: str, value: Any) -> None:
        self.conn.execute(
            "INSERT INTO settings(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, str(value)),
        )
        self.conn.commit()

    @property
    def display_threshold(self) -> int:
        return int(self.get_setting("display_threshold") or 3)

    # ---------- reviews ----------
    def get(self, review_id: str) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM reviews WHERE review_id=?", (review_id,)
        ).fetchone()

    def all(self, status: str | None = None) -> list[sqlite3.Row]:
        if status:
            return self.conn.execute(
                "SELECT * FROM reviews WHERE status=? ORDER BY source_posted_at", (status,)
            ).fetchall()
        return self.conn.execute("SELECT * FROM reviews ORDER BY source_posted_at").fetchall()

    def insert_source(self, src: dict) -> None:
        ts = now_iso()
        self.conn.execute(
            """INSERT INTO reviews(review_id, source_name, source_rating, source_text,
               source_posted_at, source_updated_at, source_google_url, status,
               created_at, status_changed_at)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (
                src["review_id"], src["reviewer_name"], int(src["rating"]), src["text"],
                src["posted_at"], src.get("updated_at"), src.get("google_url"),
                PENDING, ts, ts,
            ),
        )
        self.conn.commit()

    def update_source(self, src: dict) -> None:
        """Replace source fields after an edit on Google and clear old screening."""
        self.conn.execute(
            """UPDATE reviews SET source_name=?, source_rating=?, source_text=?,
               source_updated_at=?, source_google_url=?, on_google=1,
               screening_label=NULL, screening_category=NULL, screening_reason=NULL,
               screening_draft=NULL, screening_urgent=0, screening_model=NULL,
               screening_prompt=NULL, screening_result=NULL, screening_note=NULL,
               alert_sent=0, decision_reply=NULL
               WHERE review_id=?""",
            (
                src["reviewer_name"], int(src["rating"]), src["text"],
                src.get("updated_at"), src.get("google_url"), src["review_id"],
            ),
        )
        self.conn.commit()

    def mark_off_google(self, review_id: str) -> None:
        self.conn.execute("UPDATE reviews SET on_google=0 WHERE review_id=?", (review_id,))
        self.conn.commit()

    def set_screening(self, review_id: str, **fields: Any) -> None:
        allowed = {
            "label", "category", "reason", "draft", "urgent", "model",
            "prompt", "result", "note",
        }
        bad = set(fields) - allowed
        if bad:
            raise KeyError(f"unknown screening fields: {bad}")
        cols = ", ".join(f"screening_{k}=?" for k in fields)
        values = [int(v) if k == "urgent" else v for k, v in fields.items()]
        self.conn.execute(f"UPDATE reviews SET {cols} WHERE review_id=?", (*values, review_id))
        self.conn.commit()

    def set_flag(self, review_id: str, column: str, value: int = 1) -> None:
        if column not in {"alert_sent", "reminder_sent"}:
            raise KeyError(column)
        self.conn.execute(f"UPDATE reviews SET {column}=? WHERE review_id=?", (value, review_id))
        self.conn.commit()

    def set_reply(self, review_id: str, reply: str) -> None:
        self.conn.execute(
            "UPDATE reviews SET decision_reply=? WHERE review_id=?", (reply, review_id)
        )
        self.conn.commit()

    def transition(
        self,
        review_id: str,
        new_status: str,
        actor: str,
        action: str,
        detail: Any = "",
    ) -> None:
        """Move a review to a new status if the move is allowed, and log it."""
        row = self.get(review_id)
        if row is None:
            raise KeyError(review_id)
        old = row["status"]
        if new_status not in STATUSES:
            raise TransitionError(f"unknown status {new_status}")
        if new_status == old:
            return
        if new_status not in ALLOWED[old]:
            raise TransitionError(f"{old} -> {new_status} is not allowed")
        if new_status == APPROVED:
            if row["source_rating"] < self.display_threshold:
                raise TransitionError("below the display threshold; use Keep off site")
            if not row["on_google"]:
                raise TransitionError("review no longer exists on Google")
        ts = now_iso()
        sets = "status=?, status_changed_at=?"
        params: list[Any] = [new_status, ts]
        if actor == "owner":
            sets += ", decision_action=?, decision_at=?"
            params += [action, ts]
        self.conn.execute(f"UPDATE reviews SET {sets} WHERE review_id=?", (*params, review_id))
        self.conn.commit()
        self.log(review_id, actor, action, {"from": old, "to": new_status, "note": detail})

    # ---------- outbox (email alerts in the prototype) ----------
    def add_email(self, review_id: str | None, kind: str, subject: str, body: str) -> None:
        self.conn.execute(
            "INSERT INTO outbox(at, review_id, kind, subject, body) VALUES (?,?,?,?,?)",
            (now_iso(), review_id, kind, subject, body),
        )
        self.conn.commit()

    def emails(self) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM outbox ORDER BY id").fetchall()


def rows_to_dicts(rows: Iterable[sqlite3.Row]) -> list[dict]:
    return [dict(r) for r in rows]
