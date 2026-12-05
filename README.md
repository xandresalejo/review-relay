# Review Relay

Google reviews on a small business's website, with AI screening and the owner in control.

Built for Carolina, co-owner of Afters Photo Booth (South Florida). She gets about two dozen Google reviews a week and was copying each one onto her website by hand. Review Relay pulls new reviews in, uses AI to flag spam and personal information and draft replies in her voice, and puts everything in one short queue. **Nothing reaches her website, and no reply is posted, until she approves it.**

> Course project for CEN 4010 (Principles of Software Engineering), FAU, Fall 2026. Author: Andres Aguilar.
> All reviews in this repo are synthetic. No real customer data is used.

![Owner queue](docs/images/owner-queue.png)

## How it works

```mermaid
flowchart LR
    G[Google reviews<br/><i>synthetic file in prototype</i>] --> C1[C1 Review Intake]
    C1 --> C2[(C2 Review Store<br/>+ Audit Log)]
    C2 --> C3[C3 Context Prep<br/>no reviewer names]
    C3 --> C4[C4 AI Screening<br/>offline or Claude]
    C4 --> C5{{C5 Rule Checker}}
    C5 -- passes --> C2
    C5 -- fails twice --> NS[Pending: Not screened]
    C2 --> C6{{C6 Owner Queue<br/>Carolina decides}}
    C6 -- approve --> C7[C7 Publisher]
    C7 --> W[Website widget<br/>approved 3+ star reviews only]
    C6 -. copy reply .-> GR[Carolina posts reply on Google herself]
```

The two hexagons are the control points. The **Rule Checker** inspects everything the AI returns before it is saved. The **Owner Queue** is the only place a review can be approved. The Publisher always uses the text straight from Google, never anything the AI wrote.

| Component | File | What it does |
|---|---|---|
| C1 Review Intake | `reviewrelay/intake.py` | Loads reviews, detects new, edited, and deleted ones |
| C2 Review Store | `reviewrelay/store.py` | SQLite records, the 4 statuses, audit log |
| C3 Context Prep | `reviewrelay/context.py` | Review text + rating + 10 voice examples; never the name |
| C4 AI Screening | `reviewrelay/screening.py` | Label, reason, reply draft |
| C5 Rule Checker | `reviewrelay/rules.py` | Exactly 4 fields, tone rules, banned phrases |
| C6 Owner Queue | `reviewrelay/web.py`, `service.py` | Carolina's screen and actions, email alerts |
| C7 Publisher | `reviewrelay/publisher.py`, `widget/` | Public feed + website widget |

More detail: [docs/architecture.md](docs/architecture.md).

## Quick start

You need **Python 3.10+** and nothing else. No packages to install.

```bash
git clone https://github.com/YOUR-USERNAME/review-relay.git
cd review-relay
python3 -m reviewrelay serve --fresh
```

The terminal prints a link and a one-time password. Open **http://127.0.0.1:8000/queue**, log in, then use the demo buttons at the top:

1. **Load week 1**: 30 synthetic reviews come in.
2. **Run AI screening**: each review gets a label and a draft reply. The 6 urgent ones jump to the top.
3. Approve a few, reject the spam, use **Keep off site** on the 1-2 star ones.
4. Open **http://127.0.0.1:8000/site** to see the demo website show only what you approved.
5. **Load week 2**: two reviews were edited on Google and one was deleted. Watch them leave the site.
6. **Simulate Google outage**: the sync fails, nothing is lost, and the header shows the error.

A full walkthrough with expected results is in [docs/demo-script.md](docs/demo-script.md).

## Configuration

Copy `.env.example` to `.env` (git ignores it):

| Setting | Default | Meaning |
|---|---|---|
| `RR_OWNER_PASSWORD` | random each run | Password for the queue screen |
| `ANTHROPIC_API_KEY` | empty | Set it to use Claude mode |
| `RR_AI_MODE` | `offline` (or `claude` when a key is set) | Force a mode |
| `RR_CLAUDE_MODEL` | `claude-sonnet-5-5` | Model used in Claude mode |
| `RR_PORT` | `8000` | Web port |

### Offline mode vs Claude mode

| | Offline (default) | Claude |
|---|---|---|
| Needs | Nothing | An Anthropic API key (small prepaid credit) |
| Flags | Rules: phone/email patterns, ad keywords and links, a short offensive-word list, off-topic check | The model, following the same four categories |
| Replies | Templates built from Carolina's style, with a detail from the review | Written by the model from her 10 voice examples |
| Use it for | Running and grading without a key, repeatable tests | The real FR-04 voice test |

Both go through the same Rule Checker, so the safety rules are the same in either mode.

## Testing

```bash
python3 -m unittest discover -s tests -t .   # unit and workflow tests
python3 -m reviewrelay evaluate              # Assignment 2 test plan → docs/validation-report.md
python3 -m reviewrelay evaluate --claude     # same, with the Claude screener
```

Latest results: [docs/validation-report.md](docs/validation-report.md). Tests that need people (Carolina's ratings, the blind test, a timed walkthrough) are marked **NEEDS HUMAN**. The blind-test sheet is generated in `docs/blind-test/`.

## Command line

```bash
python3 -m reviewrelay serve [--fresh]                 # web app
python3 -m reviewrelay sync data/reviews_week1.json    # load reviews from a file
python3 -m reviewrelay screen                          # screen Pending reviews
python3 -m reviewrelay reminders                       # 3-day reminder emails
python3 -m reviewrelay evaluate [--claude]             # validation report
```

## Putting the widget on a website

```html
<div id="review-relay" data-feed="https://YOUR-HOST/feed.json"></div>
<script src="https://YOUR-HOST/widget.js" defer></script>
```

If the feed can't load, the widget shows a link to the Google reviews instead.

![Website widget](docs/images/website-widget.png)

## Data

| File | Contents |
|---|---|
| `data/reviews_week1.json` | 30 synthetic reviews: 20 normal, 4 spam, 3 with contact info, 3 one- or two-star |
| `data/reviews_week2.json` | Same list after 2 edits, 1 deletion, 1 new review |
| `data/ground_truth.json` | Expected labels, used only by the evaluation |
| `data/voice_examples.json` | Carolina's sample replies 1-10 (sent to the AI) |
| `data/blind_test/heldout_samples.json` | Samples 11-15 (never sent to the AI) |
| `data/banned_phrases.json` | Phrases drafts must not use |

Carolina gave permission to use her name, her business name, and her sample replies. Don't add real reviews to this repo.

## Known limitations

- **No live Google connection.** The Business Profile API needs Google's approval and Carolina's sign-in. The adapter slot exists (`GoogleBusinessProfileAdapter`); the prototype reads files.
- **Offline flags were written alongside the test data**, so their perfect score on these 30 reviews says little about real reviews. Claude mode is the real test of FR-03.
- **Emails aren't sent.** Alerts and reminders go to the Emails page and `outbox/`.
- **Runs locally only**, over HTTP, with one shared password. See [SECURITY.md](SECURITY.md).
- **Voice quality (FR-04) and ease of use (NFR-10) still need people** to test.
- The banned-phrase list is a starting list that Carolina hasn't confirmed yet.
- No examples of Carolina replying to bad reviews yet, so low-star drafts use a generic apologetic template.

Full list and planned next steps: [docs/limitations-and-next-steps.md](docs/limitations-and-next-steps.md).

## Project docs

- [Architecture and design](docs/architecture.md)
- [Changes from Assignment 2](docs/design-changes.md)
- [AI assistance log](docs/ai-assistance-log.md)
- [Demo script](docs/demo-script.md)
- [Validation report](docs/validation-report.md)

## License

MIT. See [LICENSE](LICENSE). Contributions welcome; see [CONTRIBUTING.md](CONTRIBUTING.md).
