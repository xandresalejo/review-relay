"""Application service: wires the components together and holds the owner's
actions for the queue (C6). The web screen and the CLI both call into this,
so the rules live in one place.

Owner actions are the ONLY way a review becomes Approved (NFR-01). After
every decision the feed is republished right away, so an approved review
reaches the website well inside the 5-minute target (NFR-09).
"""

from __future__ import annotations

from pathlib import Path

from . import intake, notify, pipeline, publisher
from .config import Config
from .context import load_banned_phrases, load_voice_examples
from .screening import make_screener
from .store import APPROVED, PENDING, REJECTED, REMOVED, Store, TransitionError


class ReviewRelay:
    def __init__(self, cfg: Config, screener=None):
        self.cfg = cfg
        self.store = Store(cfg.db_path)
        self.screener = screener or make_screener(cfg)
        self.voice = load_voice_examples()
        self.banned = load_banned_phrases()
        notify.OUTBOX_DIR = cfg.outbox_dir

    # ----- pipeline -----
    def sync(self, source) -> dict:
        result = intake.sync(self.store, source)
        if result["ok"]:
            self.publish()  # edits/deletions take reviews off the site right away
        return result

    def sync_file(self, path: Path | str) -> dict:
        return self.sync(intake.FileAdapter(path))

    def screen(self) -> dict:
        return pipeline.screen_pending(
            self.store, self.screener, self.voice, self.banned, self.cfg.ai_timeout_seconds
        )

    def publish(self) -> dict:
        return publisher.publish(
            self.store, self.cfg.feed_path,
            business=self.cfg.business_name,
            overall_rating=self.cfg.overall_rating,
            total_reviews=self.cfg.total_google_reviews,
            listing_url=self.cfg.google_listing_url,
        )

    # ----- owner actions (C6) -----
    def approve(self, review_id: str, reply: str | None = None) -> None:
        if reply is not None:
            self.save_reply(review_id, reply)
        self.store.transition(review_id, APPROVED, "owner", "APPROVE")
        self.publish()

    def reject(self, review_id: str) -> None:
        self.store.transition(review_id, REJECTED, "owner", "REJECT")
        self.publish()

    def keep_off_site(self, review_id: str, reply: str | None = None) -> None:
        """For reviews below the threshold: she can still save a reply."""
        if reply is not None:
            self.save_reply(review_id, reply)
        self.store.transition(review_id, REJECTED, "owner", "KEEP_OFF_SITE")
        self.publish()

    def remove(self, review_id: str) -> None:
        self.store.transition(review_id, REMOVED, "owner", "REMOVE")
        self.publish()

    def save_reply(self, review_id: str, reply: str) -> None:
        reply = reply.strip()
        self.store.set_reply(review_id, reply)
        self.store.log(review_id, "owner", "REPLY_SAVED", {"length": len(reply)})

    def reply_copied(self, review_id: str) -> None:
        # The system never posts to Google; it only records that she copied it (FR-10).
        self.store.log(review_id, "owner", "REPLY_COPIED_FOR_GOOGLE", "")

    def set_threshold(self, value: int) -> None:
        if not 1 <= value <= 5:
            raise ValueError("threshold must be 1-5")
        self.store.set_setting("display_threshold", value)
        self.store.log(None, "owner", "THRESHOLD_CHANGED", {"value": value})
        self.publish()

    def send_reminders(self) -> int:
        return notify.send_reminders(self.store)

    # ----- queue view -----
    def queue(self, status: str = PENDING) -> list:
        """Urgent first, then oldest first (FR-07)."""
        rows = self.store.all(status)
        return sorted(rows, key=lambda r: (-r["screening_urgent"], r["source_posted_at"]))


__all__ = ["ReviewRelay", "TransitionError", "PENDING", "APPROVED", "REJECTED", "REMOVED"]
