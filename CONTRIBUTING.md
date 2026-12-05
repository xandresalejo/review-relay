# Contributing

Thanks for taking a look. This started as a course project (CEN 4010 at FAU), so the rules below exist to protect the one thing that matters most: **nothing reaches the website without the owner's approval, and review text is never changed.**

## Setup

```bash
git clone https://github.com/YOUR-USERNAME/review-relay.git
cd review-relay
python3 -m unittest discover -s tests -t .
```

No packages to install. Python 3.10 or newer.

## Before you open a pull request

1. Run the tests: `python3 -m unittest discover -s tests -t .`
2. Run the validation suite: `python3 -m reviewrelay evaluate`. Every line must say PASS or NEEDS HUMAN.
3. If you changed the AI prompt, model, voice examples, banned phrases, or flag categories, say so in the PR. NFR-12 requires re-running the 30-review test set before that change is used.
4. Keep commits small with clear messages (for example `Add FR-11 deletion handling to intake`).

## Ground rules

- Don't add any code path that lets the AI publish, delete, edit review text, or post to Google.
- Don't send reviewer names to the AI.
- Don't commit real customer reviews, `.env` files, API keys, or passwords.
- New features need a test, and if they relate to a requirement, mention its ID (FR-xx / NFR-xx).

## Reporting a problem

Open an issue with what you did, what you expected, and what happened. For anything security-related, see [SECURITY.md](SECURITY.md).
