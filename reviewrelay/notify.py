"""Owner notifications (part of C6, interface I7).

In the prototype, emails are written to the outbox table (shown on the queue
screen) and to .eml files in outbox/ instead of being sent through a mail
server. That keeps the demo self-contained and avoids storing email
credentials. A real SMTP sender would replace `_deliver` only.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from .store import PENDING, Store

OUTBOX_DIR: Path | None = None  # set by the app; None = database only


def _deliver(store: Store, review_id: str | None, kind: str, subject: str, body: str) -> None:
    store.add_email(review_id, kind, subject, body)
    if OUTBOX_DIR is not None:
        OUTBOX_DIR.mkdir(parents=True, exist_ok=True)
        n = len(store.emails())
        (OUTBOX_DIR / f"{n:04d}-{kind.lower()}.eml").write_text(
            f"To: owner@afters.example\nSubject: {subject}\n\n{body}\n", encoding="utf-8"
        )
    store.log(review_id, "system", f"EMAIL_{kind}", subject)


def urgent_alert(store: Store, row) -> None:
    why = []
    if row["source_rating"] <= 2:
        why.append(f"{row['source_rating']}-star rating")
    if row["screening_category"] == "PERSONAL_INFO":
        why.append("contains personal information")
    if row["screening_result"] == "NOT_SCREENED":
        why.append("AI could not screen it")
    subject = f"Review Relay: urgent review needs you ({', '.join(why) or 'urgent'})"
    body = (
        f"A new review is at the top of your queue.\n"
        f"Rating: {row['source_rating']} stars\nReason: {', '.join(why)}\n\n"
        "It will not appear on your website unless you approve it.\n"
        "Open Review Relay to decide."
    )
    _deliver(store, row["review_id"], "URGENT_ALERT", subject, body)
    store.set_flag(row["review_id"], "alert_sent")


def send_reminders(store: Store, days: int = 3, now: datetime | None = None) -> int:
    """Email once about reviews waiting more than `days` days (Section 7.5 rule 9)."""
    now = now or datetime.now(timezone.utc)
    waiting = [
        r for r in store.all(PENDING)
        if not r["reminder_sent"]
        and now - datetime.fromisoformat(r["status_changed_at"]) > timedelta(days=days)
    ]
    if not waiting:
        return 0
    body = f"{len(waiting)} review(s) have been waiting more than {days} days:\n" + "\n".join(
        f"- {r['source_rating']} stars, posted {r['source_posted_at'][:10]}" for r in waiting
    )
    _deliver(store, None, "REMINDER", f"Review Relay: {len(waiting)} review(s) waiting", body)
    for r in waiting:
        store.set_flag(r["review_id"], "reminder_sent")
    return len(waiting)
