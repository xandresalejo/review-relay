"""C2 Review Store: four statuses and allowed moves (NFR-07), audit log (FR-09)."""

import tempfile
import unittest
from pathlib import Path

from reviewrelay.store import APPROVED, PENDING, REJECTED, REMOVED, Store, TransitionError

SRC = {"review_id": "r1", "reviewer_name": "A", "rating": 5, "text": "Great booth",
       "posted_at": "2026-11-01T10:00:00+00:00", "google_url": "https://example.com/r1"}


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "s.db")
        self.store.insert_source(SRC)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_new_review_is_pending(self):
        self.assertEqual(self.store.get("r1")["status"], PENDING)

    def test_allowed_moves_are_logged(self):
        self.store.transition("r1", APPROVED, "owner", "APPROVE")
        self.store.transition("r1", REMOVED, "owner", "REMOVE")
        actions = [a["action"] for a in self.store.audit("r1")]
        self.assertEqual(actions, ["APPROVE", "REMOVE"])
        self.assertEqual(self.store.get("r1")["decision_action"], "REMOVE")

    def test_disallowed_move_raises(self):
        self.store.transition("r1", APPROVED, "owner", "APPROVE")
        with self.assertRaises(TransitionError):
            self.store.transition("r1", REJECTED, "owner", "REJECT")

    def test_below_threshold_cannot_be_approved(self):
        self.store.insert_source(dict(SRC, review_id="r2", rating=2))
        with self.assertRaises(TransitionError):
            self.store.transition("r2", APPROVED, "owner", "APPROVE")

    def test_threshold_is_a_setting(self):
        self.store.insert_source(dict(SRC, review_id="r2", rating=2))
        self.store.set_setting("display_threshold", 2)
        self.store.transition("r2", APPROVED, "owner", "APPROVE")
        self.assertEqual(self.store.get("r2")["status"], APPROVED)

    def test_deleted_on_google_cannot_be_approved(self):
        self.store.mark_off_google("r1")
        with self.assertRaises(TransitionError):
            self.store.transition("r1", APPROVED, "owner", "APPROVE")

    def test_unknown_screening_field_rejected(self):
        with self.assertRaises(KeyError):
            self.store.set_screening("r1", text="changed")


if __name__ == "__main__":
    unittest.main()
