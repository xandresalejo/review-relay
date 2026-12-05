"""C7 Publisher.

Builds the public feed the website widget reads (interface I8). The feed
contains ONLY:
  * reviews that are Approved AND rated at or above the display threshold
    (FR-06, NFR-01)
  * their source fields exactly as stored from Google (NFR-03) and a link
    back to each review (NFR-06)
  * the overall Google rating and a link to the full listing, with a label
    that never claims to show all reviews (NFR-14)
Nothing the AI wrote (labels, reasons, drafts) is ever included.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from .store import APPROVED, Store, now_iso

FEED_FIELDS = ("review_id", "reviewer_name", "rating", "text", "posted_at", "google_url")


def build_feed(store: Store, business: str, overall_rating: float,
               total_reviews: int, listing_url: str) -> dict:
    threshold = store.display_threshold
    reviews = [
        {
            "review_id": r["review_id"],
            "reviewer_name": r["source_name"],
            "rating": r["source_rating"],
            "text": r["source_text"],
            "posted_at": r["source_posted_at"],
            "google_url": r["source_google_url"],
        }
        for r in store.all(APPROVED)
        if r["source_rating"] >= threshold and r["on_google"]
    ]
    reviews.sort(key=lambda x: x["posted_at"], reverse=True)
    return {
        "business": business,
        "heading": "Selected reviews from Google",
        "disclosure": (
            f"Showing selected {threshold}-5 star reviews chosen by the owner, "
            f"not all {total_reviews} reviews."
        ),
        "overall_rating": overall_rating,
        "total_google_reviews": total_reviews,
        "google_listing_url": listing_url,
        "generated_at": now_iso(),
        "reviews": reviews,
    }


def publish(store: Store, feed_path: Path, **feed_kwargs) -> dict:
    """Write the feed atomically so the widget never reads a half-written file."""
    feed = build_feed(store, **feed_kwargs)
    feed_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=feed_path.parent, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(feed, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, feed_path)
    store.log(None, "system", "FEED_PUBLISHED", {"count": len(feed["reviews"])})
    return feed
