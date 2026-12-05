# Changes from Assignment 2

The brief asks that changes found during implementation be recorded with their reason and effect.

| # | Change | Why | Effect |
|---|---|---|---|
| 1 | Standard-library web server instead of FastAPI | Anyone (including graders) can run it with only Python installed. No dependency versions to break. | Slightly more hand-written routing code in `web.py`. Same features. |
| 2 | Two AI modes: offline (default) and Claude | The prototype must run without a paid key, and tests must be repeatable. Claude mode is still there for the real voice test. | Both modes return the same four fields and go through the same Rule Checker. Offline flag accuracy is not meaningful evidence (see limitations). |
| 3 | Emails go to an outbox, not a mail server | Avoids storing email credentials for a demo. | FR-07 alerts are verified by count in the outbox; real sending is a next step. |
| 4 | Google connection stays a placeholder | Business Profile API approval takes about 14 days and wasn't available before the deadline. This was already the A2 fallback plan. | FR-01 is verified with file-based syncs. The adapter interface is ready for the real connection. |
| 5 | Spam reviews get no draft reply | Replying to an ad makes no sense, and an empty draft is clearer for Carolina. | The Rule Checker allows an empty draft only when the category is SPAM. |
| 6 | Urgency decided by the system, not the AI | Rating and personal-info flags are facts the system already has; it shouldn't depend on the AI. | A review stays urgent even if the AI fails (a 1-star review marked Not screened is still at the top). |
| 7 | "Keep off site" button for 1-2 star reviews | A2 rule 2 described it; building it showed it should still let her save a reply. | Low-star reviews are Rejected with action `KEEP_OFF_SITE`, reply saved. |
| 8 | Badge says "AI found no content problems" for low-star reviews | "Recommended to show" next to "stays off site" was confusing on screen. | Label stored is still RECOMMENDED (FR-03); only the screen text changed. |
| 9 | An edited review loses its old draft and must be re-screened | Old drafts may refer to text that no longer exists. | Edited reviews show "Waiting for AI screening" until screened again. |
