# Limitations and next steps

## What the prototype demonstrates

The full workflow from Assignment 2, end to end, on synthetic data: intake with edits and deletions, AI screening with a rule checker, an owner queue that is the only way to publish, a public feed and website widget, alerts, an audit log, and safe behavior when the source or the AI fails.

## Limitations

| Limitation | Why it matters | Next step |
|---|---|---|
| No live Google connection | FR-01 is only shown with files | Apply for Business Profile API access; implement `GoogleBusinessProfileAdapter` with OAuth and an encrypted token |
| Offline flag rules were written alongside the 30 test reviews | Their 7/7 score is not evidence they work on real reviews | Run `evaluate --claude`; build a second, unseen test set |
| FR-04 voice quality not yet judged by people | It is the main thing Carolina asked for | Carolina rates 10 drafts; classmate does the blind test in `docs/blind-test/` |
| NFR-10 ease of use not timed | Target is 30 s and 3 clicks | Timed walkthrough with Carolina on her phone |
| Banned-phrase list not confirmed by Carolina | NFR-08 says "agreed with Carolina" | Review the list with her |
| No examples of her replying to bad reviews | Low-star drafts are generic | Ask Carolina for 2-3 examples |
| Emails stay in the outbox | She won't actually be alerted | Add an SMTP sender behind `notify._deliver` |
| Local only, HTTP, one shared password | Not safe on the internet | Deploy behind HTTPS with proper accounts |
| Hourly sync isn't scheduled | Syncs run from a button or command | Add a scheduler (cron or a background thread) |
| Feed is served by the app | Her Netlify site would need the app running somewhere | Host the app, or push `feed.json` to her Netlify site on each publish |

## Out of scope (same as Assignment 1)

Posting replies to Google automatically, editing or summarizing review text, other review sites (Yelp, Instagram), and redesigning her website.
