"""End-to-end workflow tests mapped to the Assignment 2 test plan (Section 8.2)."""

import json
import time
import unittest

from reviewrelay import intake
from reviewrelay.config import DATA_DIR
from reviewrelay.store import APPROVED, PENDING, REJECTED, REMOVED, TransitionError
from tests.helpers import WEEK1, WEEK2, AppTestCase

TRUTH = json.loads((DATA_DIR / "ground_truth.json").read_text())["reviews"]
SOURCE = {r["review_id"]: r for r in json.loads(WEEK1.read_text())["reviews"]}


def feed_ids(app):
    return {r["review_id"] for r in json.loads(app.cfg.feed_path.read_text())["reviews"]}


class IntakeTests(AppTestCase):
    def test_fr01_fr02_all_reviews_stored_exactly(self):
        result = self.app.sync_file(WEEK1)
        self.assertEqual(result["new"], 30)
        for rid, s in SOURCE.items():
            row = self.app.store.get(rid)
            self.assertEqual(row["source_text"], s["text"])
            self.assertEqual(row["source_rating"], s["rating"])
            self.assertEqual(row["source_name"], s["reviewer_name"])

    def test_resync_is_idempotent(self):
        self.app.sync_file(WEEK1)
        result = self.app.sync_file(WEEK1)
        self.assertEqual((result["new"], result["edited"], result["removed"]), (0, 0, 0))

    def test_fr11_edits_and_deletions(self):
        self.load_and_screen()
        for rid in ("rv-001", "rv-002", "rv-004"):
            self.app.approve(rid)
        self.app.sync_file(WEEK2)
        for rid in ("rv-001", "rv-002"):
            self.assertEqual(self.app.store.get(rid)["status"], PENDING)
            self.assertIsNone(self.app.store.get(rid)["screening_label"])  # must be re-screened
        self.assertEqual(self.app.store.get("rv-004")["status"], REMOVED)
        self.assertEqual(feed_ids(self.app), set())
        self.assertEqual(self.app.store.get("rv-031")["status"], PENDING)

    def test_bad_source_file_changes_nothing(self):
        self.app.sync_file(WEEK1)
        result = self.app.sync(intake.FileAdapter(DATA_DIR / "does-not-exist.json"))
        self.assertFalse(result["ok"])
        self.assertEqual(len(self.app.store.all()), 30)


class ScreeningTests(AppTestCase):
    def test_fr03_flags(self):
        self.load_and_screen()
        for rid, t in TRUTH.items():
            if rid not in SOURCE:
                continue
            row = self.app.store.get(rid)
            if t["expected_flag"]:
                self.assertEqual(row["screening_label"], "FLAGGED", rid)
                self.assertEqual(row["screening_category"], t["expected_flag"], rid)
                self.assertTrue(row["screening_reason"])

    def test_nfr04_reviewer_name_not_sent_to_ai(self):
        seen = []

        class Spy:
            model_version = "spy"

            def screen(self, ctx):
                seen.append(ctx)
                return {"label": "RECOMMENDED", "flag_category": None, "reason": "",
                        "reply_draft": f"Thanks so much {len(seen)}!"}

        self.app.screener = Spy()
        self.load_and_screen()
        names = {s["reviewer_name"] for s in SOURCE.values()}
        for ctx in seen:
            self.assertFalse(any(n in json.dumps(ctx.__dict__) for n in names))
            self.assertEqual(len(ctx.voice_examples), 10)

    def test_fr07_urgent_first_with_alerts(self):
        self.load_and_screen()
        urgent = {rid for rid, t in TRUTH.items() if rid in SOURCE
                  and (t["low_rated"] or t["expected_flag"] == "PERSONAL_INFO")}
        top = {r["review_id"] for r in self.app.queue()[:len(urgent)]}
        self.assertEqual(top, urgent)
        self.assertEqual(len([e for e in self.app.store.emails() if e["kind"] == "URGENT_ALERT"]), 6)

    def test_draft_failing_twice_is_shown_without_draft(self):
        class BannedDrafter:
            model_version = "banned"

            def screen(self, ctx):
                return {"label": "RECOMMENDED", "flag_category": None, "reason": "",
                        "reply_draft": "We truly value your feedback!"}

        self.app.screener = BannedDrafter()
        self.load_and_screen()
        row = self.app.store.get("rv-001")
        self.assertEqual(row["screening_label"], "RECOMMENDED")
        self.assertEqual(row["screening_draft"], "")
        self.assertEqual(row["screening_note"], "Draft didn't pass checks")


class PublishingTests(AppTestCase):
    def test_nothing_published_without_approval(self):
        self.load_and_screen()
        self.app.publish()
        self.assertEqual(feed_ids(self.app), set())

    def test_fr06_only_approved_unaltered_3plus(self):
        self.load_and_screen()
        self.app.approve("rv-001")
        self.app.reject("rv-003")
        with self.assertRaises(TransitionError):
            self.app.approve("rv-008")  # 2 stars
        feed = json.loads(self.app.cfg.feed_path.read_text())
        self.assertEqual([r["review_id"] for r in feed["reviews"]], ["rv-001"])
        self.assertEqual(feed["reviews"][0]["text"], SOURCE["rv-001"]["text"])
        self.assertEqual(set(feed["reviews"][0]),
                         {"review_id", "reviewer_name", "rating", "text", "posted_at", "google_url"})

    def test_nfr14_feed_is_labeled_honestly(self):
        self.app.publish()
        feed = json.loads(self.app.cfg.feed_path.read_text())
        self.assertIn("selected", feed["heading"].lower())
        self.assertTrue(feed["google_listing_url"])
        self.assertIn("overall_rating", feed)

    def test_fr08_remove(self):
        self.load_and_screen()
        self.app.approve("rv-001")
        self.app.remove("rv-001")
        self.assertNotIn("rv-001", feed_ids(self.app))

    def test_owner_edited_reply_is_saved_but_never_published(self):
        self.load_and_screen()
        self.app.approve("rv-001", reply="Thank you, Maria!")
        self.assertEqual(self.app.store.get("rv-001")["decision_reply"], "Thank you, Maria!")
        self.assertNotIn("Thank you, Maria!", self.app.cfg.feed_path.read_text())

    def test_low_rated_kept_off_site_with_reply(self):
        self.load_and_screen()
        self.app.keep_off_site("rv-008", reply="So sorry about the delay.")
        row = self.app.store.get("rv-008")
        self.assertEqual((row["status"], row["decision_action"]), (REJECTED, "KEEP_OFF_SITE"))

    def test_raising_threshold_hides_lower_reviews(self):
        self.load_and_screen()
        self.app.approve("rv-005")  # 4 stars
        self.app.set_threshold(5)
        self.assertNotIn("rv-005", feed_ids(self.app))


class FailureTests(AppTestCase):
    def test_google_outage_keeps_everything(self):
        self.load_and_screen()
        self.app.approve("rv-001")
        result = self.app.sync(intake.FailingAdapter())
        self.assertFalse(result["ok"])
        self.assertEqual(feed_ids(self.app), {"rv-001"})
        self.assertTrue(self.app.store.get_setting("last_sync_error"))

    def test_extra_fields_blocked(self):
        class Sneaky:
            model_version = "sneaky"

            def screen(self, ctx):
                return {"label": "RECOMMENDED", "flag_category": None, "reason": "",
                        "reply_draft": "Hi!", "text": "Rewritten"}

        self.app.screener = Sneaky()
        self.load_and_screen()
        row = self.app.store.get("rv-001")
        self.assertEqual(row["screening_result"], "NOT_SCREENED")
        self.assertEqual(row["source_text"], SOURCE["rv-001"]["text"])
        self.assertTrue(any(a["action"] == "BLOCKED_EXTRA_FIELDS" for a in self.app.store.audit("rv-001")))

    def test_ai_exception_leaves_review_pending(self):
        class Broken:
            model_version = "broken"

            def screen(self, ctx):
                raise RuntimeError("service down")

        self.app.screener = Broken()
        self.load_and_screen()
        row = self.app.store.get("rv-008")
        self.assertEqual((row["status"], row["screening_result"]), (PENDING, "NOT_SCREENED"))
        self.assertEqual(row["screening_urgent"], 1)  # still urgent: 2 stars
        self.assertEqual(len(self.app.store.all(APPROVED)), 0)


class TimeoutTests(AppTestCase):
    timeout = 0.2

    def test_slow_ai_times_out(self):
        class Slow:
            model_version = "slow"

            def screen(self, ctx):
                time.sleep(1)
                return {}

        self.app.screener = Slow()
        self.app.sync_file(WEEK1)
        start = time.perf_counter()
        from reviewrelay import pipeline
        result = pipeline.screen_review(self.app.store, "rv-001", self.app.screener,
                                        self.app.voice, self.app.banned, self.timeout)
        self.assertEqual(result, "NOT_SCREENED")
        self.assertLess(time.perf_counter() - start, 1.0)


class ReminderTests(AppTestCase):
    def test_reminder_after_three_days(self):
        from datetime import datetime, timedelta, timezone
        self.load_and_screen()
        later = datetime.now(timezone.utc) + timedelta(days=4)
        from reviewrelay import notify
        self.assertEqual(notify.send_reminders(self.app.store, now=later), 30)
        self.assertEqual(notify.send_reminders(self.app.store, now=later), 0)  # only once


if __name__ == "__main__":
    unittest.main()
