# Architecture and design

Review Relay follows the **Case and Workflow Intelligence** pattern (pattern 6 in the course's Guide to Canonical Architectures). Each review is a small case: it comes in, gets a status, waits for Carolina, and ends up published, rejected, or removed, with a record of everything that happened.

## Components as built

```mermaid
flowchart TB
    subgraph External
      SRC[Review source<br/>FileAdapter now, Google adapter later]
      AI[AI service<br/>OfflineScreener or Claude API]
      SITE[Carolina's website]
    end
    C1[C1 Intake<br/>intake.py] --> C2[(C2 Store + Audit<br/>store.py, SQLite)]
    SRC --> C1
    C2 --> C3[C3 Context Prep<br/>context.py]
    C3 --> C4[C4 Screening<br/>screening.py]
    C4 <--> AI
    C4 --> C5{{C5 Rule Checker<br/>rules.py}}
    C5 --> C2
    C2 <--> C6{{C6 Owner Queue<br/>web.py + service.py}}
    C6 --> C7[C7 Publisher<br/>publisher.py]
    C7 --> FEED[feed.json] --> WID[widget.js] --> SITE
```

| Planned (Assignment 2) | Built | Notes |
|---|---|---|
| Python + FastAPI | Python standard library `http.server` | Zero installs. See [design-changes.md](design-changes.md) |
| SQLite | SQLite | Same |
| Google Business Profile API | `FileAdapter` + `GoogleBusinessProfileAdapter` placeholder | Google approval not available in time |
| AI screening | `OfflineScreener` (default) and `ClaudeScreener` | Same interface, same Rule Checker |
| Email alerts | Saved to the outbox (screen + `outbox/` files) | No mail server or email credentials |
| JS widget on Netlify | `widget/reviews-widget.js` + demo page | Not yet installed on her real site |

## Record structure

Each review is one row with three parts. Only intake writes `source_*`. Only a result that passed the Rule Checker writes `screening_*`. Only owner actions write `decision_*`. The feed only ever contains `source_*` fields.

| Part | Fields | Written by |
|---|---|---|
| Source | name, rating, text, posted date, updated date, Google URL | C1 only |
| Screening | label, category, reason, draft, urgent, model version, prompt version, result, note | C5-approved AI output |
| Decision | action, final reply, decided at | Owner only |
| Status | PENDING, APPROVED, REJECTED, REMOVED | `Store.transition()` only |

## Status rules

```mermaid
stateDiagram-v2
    [*] --> PENDING: new review
    PENDING --> APPROVED: owner approves (3+ stars only)
    PENDING --> REJECTED: owner rejects / keeps off site
    APPROVED --> REMOVED: owner removes, or deleted on Google
    APPROVED --> PENDING: edited on Google
    REJECTED --> APPROVED: owner changes mind (3+ stars)
    REJECTED --> PENDING: edited on Google
    REJECTED --> REMOVED: deleted on Google
    REMOVED --> APPROVED: owner puts it back (still on Google)
    PENDING --> REMOVED: deleted on Google
```

`Store.transition()` refuses any other move, refuses approval below the display threshold, refuses approval of a review that no longer exists on Google, and logs every move.

## Control rules in code

| Rule (A2 §7.5) | Where it's enforced |
|---|---|
| 1. Review text only comes from Google | `publisher.build_feed` reads `source_*` only; `rules.check` blocks extra AI fields |
| 2. Only 3+ stars on the site | `Store.transition` and `build_feed`; threshold is a setting |
| 3. Urgent reviews first + one alert | `pipeline._save` sets urgency; `ReviewRelay.queue` sorts; `notify.urgent_alert` |
| 4. Flags don't act on their own | No code path from a flag to any status change |
| 5. Drafts must pass tone rules, else shown without draft | `rules.check` + retry in `pipeline.screen_review` |
| 6. AI failure → Pending, "Not screened" | `pipeline.screen_review` (one retry, timeout) |
| 7. Edited → Pending, deleted → Removed | `intake.sync` |
| 8. System never posts replies | No Google write code; "Copy reply & open on Google" only |
| 9. Reminder after 3 days | `notify.send_reminders` |
| 10. Retest after changes | `python -m reviewrelay evaluate`; prompt version recorded on every result |

## Error handling

| If this happens | The system | Carolina sees |
|---|---|---|
| Google (source) fails | Changes nothing, records the error | "Last sync failed, will retry" |
| AI errors, times out (10 s), or returns bad output | Retries once, then Pending + Not screened | "Not screened" badge |
| AI returns extra fields | Blocked and logged as `BLOCKED_EXTRA_FIELDS` | "Not screened" if it happens twice |
| Draft fails tone rules twice | Keeps the label, drops the draft | "Draft didn't pass checks" |
| Website can't load the feed | Widget shows a link to Google reviews | Nothing |
