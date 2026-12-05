# AI assistance log

The brief asks for a record of material AI assistance, validation work, rejected or revised outputs, and known limitations. I used Claude (Anthropic) as a coding assistant, the same way as in Assignments 1 and 2.

## What I gave the AI

The Final Project brief, my Assignment 1 and Assignment 2 final copies, and my decisions (keep Review Relay, two days to build, offline mode by default with an optional Claude key).

## What the AI produced

| Item | Produced by AI | How I checked it |
|---|---|---|
| Code for components C1-C7 | First version | _TODO (Andres): ran it on my Mac, clicked through the demo script, read the parts listed below_ |
| 30 synthetic reviews + week-2 changes | Generated to match the A1 test-set mix (20/4/3/3) | Counted the mix against Assignment 1 Section 4 |
| Unit tests (42) and `evaluate` command | First version | Ran them; every test maps to an A2 test number |
| README and docs | First drafts | _TODO (Andres): rewrote in my own words where needed_ |

## Parts I read line by line (A2 §8.3)

These are the parts that protect Carolina, so I committed to reviewing them myself:

- [ ] `store.py` `transition()`: status changes and the 3-star rule
- [ ] `publisher.py` `build_feed()`: only approved, source-only fields
- [ ] `rules.py` `check()`: the Rule Checker
- [ ] `config.py` and `.gitignore`: secrets stay out of git

_TODO (Andres): tick each box once read, and note anything I changed._

## Revised or rejected during the build

| What the AI did first | Problem | What changed |
|---|---|---|
| Ordered test reviews with Python's `hash()` | Different order every run, so results weren't repeatable | Fixed positions for the problem reviews |
| Evaluation's "no network code outside the AI module" check | It flagged its own source file | Excluded the evaluation file and searched for actual calls |
| Reply template for prints | Two sentences in a row started with "We're so glad" | Rewrote the prints sentence |
| Low-star cards said "Recommended to show" | Contradicted "stays off site" right next to it | Changed the screen text only (design change #8) |
| Flash messages put HTML-escaped text in the URL | Wrong kind of encoding for a URL | Switched to URL encoding |
| FastAPI, as planned in A2 | Needs installs; graders may not have them | Standard library server (design change #1) |

_TODO (Andres): add anything I changed or rejected after reviewing._

## What the AI did not decide

The problem, the stakeholder, the requirements, and the architecture come from my Assignments 1 and 2. The choices to keep the Google connection as a placeholder, use offline mode by default, and keep every publish decision with Carolina are mine.

## Limitations of AI-produced parts

- The offline screener's rules were written by the AI at the same time as the test data, so its perfect flag score is not real evidence (see [limitations](limitations-and-next-steps.md)).
- The Claude screener's HTTP call is tested with a fake response only. _TODO (Andres): update this after running `evaluate --claude` with my key._
