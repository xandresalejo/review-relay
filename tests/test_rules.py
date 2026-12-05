"""C5 Rule Checker (NFR-02, NFR-08)."""

import unittest

from reviewrelay import rules

BANNED = ["We truly value your feedback", "rest assured"]
GOOD = {"label": "RECOMMENDED", "flag_category": None, "reason": "",
        "reply_draft": "We loved being part of your wedding! Thank you again for choosing Afters!"}


class RuleCheckerTests(unittest.TestCase):
    def test_valid_output_passes(self):
        self.assertTrue(rules.check(GOOD, BANNED, []).ok)

    def test_extra_fields_are_blocked(self):
        out = dict(GOOD, text="rewritten review", publish=True)
        res = rules.check(out, BANNED, [])
        self.assertFalse(res.format_ok)
        self.assertEqual(res.blocked_fields, ["publish", "text"])

    def test_missing_field_fails(self):
        out = {k: v for k, v in GOOD.items() if k != "reason"}
        self.assertFalse(rules.check(out, BANNED, []).format_ok)

    def test_non_dict_fails(self):
        self.assertFalse(rules.check("looks fine to me", BANNED, []).format_ok)

    def test_flag_needs_valid_category_and_one_sentence_reason(self):
        out = dict(GOOD, label="FLAGGED", flag_category="SPAM", reason="")
        self.assertFalse(rules.check(out, BANNED, []).format_ok)
        out["reason"] = "It is an ad. It has a link."
        self.assertFalse(rules.check(out, BANNED, []).format_ok)
        out["reason"] = "It advertises another business."
        out["reply_draft"] = ""
        self.assertTrue(rules.check(out, BANNED, []).ok)
        out["flag_category"] = "BAD_VIBES"
        self.assertFalse(rules.check(out, BANNED, []).format_ok)

    def test_recommended_cannot_have_category(self):
        self.assertFalse(rules.check(dict(GOOD, flag_category="SPAM"), BANNED, []).format_ok)

    def test_draft_sentence_limits(self):
        four = "One! Two! Three! Four!"
        res = rules.check(dict(GOOD, reply_draft=four), BANNED, [])
        self.assertTrue(res.format_ok)
        self.assertFalse(res.draft_ok)

    def test_banned_phrase_case_insensitive(self):
        res = rules.check(dict(GOOD, reply_draft="Thanks! we TRULY value your feedback."), BANNED, [])
        self.assertFalse(res.draft_ok)

    def test_repeated_opening_fails(self):
        recent = ["We loved being part of your wedding!"]
        self.assertFalse(rules.check(GOOD, BANNED, recent).draft_ok)

    def test_contact_details_in_draft_fail(self):
        res = rules.check(dict(GOOD, reply_draft="Call us at 561-555-0100!"), BANNED, [])
        self.assertFalse(res.draft_ok)

    def test_non_spam_needs_draft(self):
        self.assertFalse(rules.check(dict(GOOD, reply_draft=""), BANNED, []).draft_ok)


if __name__ == "__main__":
    unittest.main()
