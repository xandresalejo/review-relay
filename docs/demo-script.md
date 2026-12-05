# Demo script

About 5 minutes. Start with `python3 -m reviewrelay serve --fresh` and log in at http://127.0.0.1:8000/queue.

| Step | Do | Expect | Shows |
|---|---|---|---|
| 1 | Open /site in a second tab | "Selected reviews from Google" with no reviews yet, plus the overall rating and Google link | Nothing is published without approval (NFR-01, NFR-14) |
| 2 | Click **1. Load week 1** | "30 new" | Intake (FR-01, FR-02) |
| 3 | Click **2. Run AI screening** | 6 red "Urgent" cards at the top; spam flagged with no draft | FR-03, FR-04, FR-07 |
| 4 | Click **Emails** | 6 urgent alerts | FR-07 |
| 5 | Approve 3-4 normal reviews (edit one reply first) | "Approved. It is now on the website." Refresh /site: they appear, text unchanged | FR-05, FR-06, NFR-03 |
| 6 | Reject a spam review | Moves to Rejected tab | FR-05 |
| 7 | On a 2-star review, click **Keep off site** | No Approve button exists for it | FR-06, NFR-14 |
| 8 | On any card, click **Copy reply & open on Google** | Reply copied, link opens; nothing posted | FR-10 |
| 9 | Approved tab → **Remove from site** | Gone from /site after refresh | FR-08 |
| 10 | Click **3. Load week 2** | "1 new, 2 edited, 1 removed"; if rv-001/002 were approved they are back in Pending and off the site | FR-11 |
| 11 | Click **Simulate Google outage** | "Nothing changed"; header shows "Last sync failed" | NFR-13 |
| 12 | Open **Audit log** | Every action with time and who did it | FR-09, NFR-06 |

For the failure paths that can't be clicked (AI timeout, AI returning bad or extra fields), run `python3 -m reviewrelay evaluate` and show test #2 and #6 in `docs/validation-report.md`.
