"""C1 Review Intake.

Pulls the current review list from a source adapter and reconciles it with
the store (FR-01, FR-02, FR-11):
  * new review            -> stored as Pending
  * text/rating changed   -> source replaced, back to Pending, off the site
  * missing from source   -> Removed
If the source fails, nothing in the store changes and the error is recorded
so the owner sees a "last synced" time (NFR-13).

Adapters are swappable (Assignment 2, Section 7.2). The prototype uses
FileAdapter with synthetic reviews. GoogleBusinessProfileAdapter is the slot
for the real connection once Google approves API access.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Protocol

from .store import APPROVED, PENDING, REJECTED, REMOVED, Store, now_iso

REQUIRED_FIELDS = ("review_id", "reviewer_name", "rating", "text", "posted_at")


class SourceError(RuntimeError):
    """The review source could not be reached or returned bad data."""


class ReviewSource(Protocol):
    name: str

    def fetch(self) -> list[dict]: ...


class FileAdapter:
    """Reads a JSON list of reviews shaped like Google's (synthetic data)."""

    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.name = f"file:{self.path.name}"

    def fetch(self) -> list[dict]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SourceError(f"could not read {self.path.name}: {exc}") from exc
        reviews = data["reviews"] if isinstance(data, dict) else data
        for r in reviews:
            missing = [f for f in REQUIRED_FIELDS if f not in r]
            if missing:
                raise SourceError(f"review {r.get('review_id', '?')} missing {missing}")
            if not 1 <= int(r["rating"]) <= 5:
                raise SourceError(f"review {r['review_id']} has rating {r['rating']}")
        return reviews


class FailingAdapter:
    """Simulates a Google outage for the injected-failure tests (NFR-13)."""

    name = "failing"

    def fetch(self) -> list[dict]:
        raise SourceError("simulated Google outage")


class GoogleBusinessProfileAdapter:
    """Placeholder for the real Google Business Profile API connection.

    Not implemented in the prototype: Google must approve API access (about
    14 days) and Carolina must sign in with OAuth. Keeping it behind the same
    interface means only this class changes when access is granted.
    """

    name = "google"

    def fetch(self) -> list[dict]:
        raise SourceError(
            "Google Business Profile access is not configured in the prototype; "
            "use FileAdapter with the synthetic review files in data/"
        )


def sync(store: Store, source: ReviewSource) -> dict:
    """Reconcile the store with the source. Returns counts for display/logging."""
    try:
        incoming = source.fetch()
    except SourceError as exc:
        store.set_setting("last_sync_error", f"{now_iso()} {exc}")
        store.log(None, "system", "SYNC_FAILED", {"source": source.name, "error": str(exc)})
        return {"ok": False, "error": str(exc), "new": 0, "edited": 0, "removed": 0}

    counts = {"ok": True, "new": 0, "edited": 0, "removed": 0, "unchanged": 0}
    seen: set[str] = set()
    for src in incoming:
        rid = src["review_id"]
        seen.add(rid)
        row = store.get(rid)
        if row is None:
            store.insert_source(src)
            store.log(rid, "system", "INTAKE_NEW", {"source": source.name})
            counts["new"] += 1
            continue
        changed = (
            row["source_text"] != src["text"]
            or row["source_rating"] != int(src["rating"])
            or row["source_name"] != src["reviewer_name"]
        )
        if not row["on_google"]:
            # It came back after being deleted; the owner decides again.
            changed = True
        if changed:
            store.update_source(src)
            if row["status"] != PENDING:
                store.transition(rid, PENDING, "system", "EDITED_ON_GOOGLE",
                                 "returned to Pending for re-approval (FR-11)")
            else:
                store.log(rid, "system", "EDITED_ON_GOOGLE", "still Pending; re-screen needed")
            counts["edited"] += 1
        else:
            counts["unchanged"] += 1

    for row in store.all():
        if row["review_id"] in seen or row["status"] == REMOVED and not row["on_google"]:
            continue
        store.mark_off_google(row["review_id"])
        if row["status"] in (PENDING, APPROVED, REJECTED):
            store.transition(row["review_id"], REMOVED, "system", "DELETED_ON_GOOGLE",
                             "no longer on Google (FR-11)")
        counts["removed"] += 1

    store.set_setting("last_synced", now_iso())
    store.set_setting("last_sync_error", "")
    store.log(None, "system", "SYNC_OK", {"source": source.name, **counts})
    return counts


__all__ = [
    "FileAdapter", "FailingAdapter", "GoogleBusinessProfileAdapter", "SourceError",
    "sync", "APPROVED", "REJECTED",
]
