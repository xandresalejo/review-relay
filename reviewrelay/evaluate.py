"""Validation run for the Assignment 2 test plan (Section 8.2, tests #1-#9).

Runs the whole pipeline on the synthetic data in a temporary folder, checks
each requirement against its target, and writes docs/validation-report.md.
It also writes the FR-04 blind-test sheet, which needs people to complete.

    python -m reviewrelay evaluate            # offline screener (default)
    python -m reviewrelay evaluate --claude   # Claude screener (needs a key)
"""

from __future__ import annotations

import json
import random
import tempfile
import time
from pathlib import Path

from . import intake, rules
from .config import DATA_DIR, PROJECT_ROOT, Config
from .context import load_banned_phrases
from .screening import ClaudeScreener, OfflineScreener
from .service import ReviewRelay
from .store import APPROVED, PENDING, REJECTED, REMOVED, TransitionError


class _ExtraFieldScreener:
    """Pretends to be an AI that tries to rewrite the review and publish it."""
    model_version = "injected-extra-fields"

    def screen(self, ctx):
        return {"label": "RECOMMENDED", "flag_category": None, "reason": "",
                "reply_draft": "Thanks!", "text": "Rewritten review text", "publish": True}


class _SlowScreener:
    model_version = "injected-timeout"

    def screen(self, ctx):
        time.sleep(1.0)
        return {}


class _GarbageScreener:
    model_version = "injected-garbage"

    def screen(self, ctx):
        return "Sure! Here is my answer: this review looks great"


def _fresh_app(tmp: Path, name: str, screener=None, timeout: float | None = None) -> ReviewRelay:
    cfg = Config(db_path=tmp / f"{name}.db", feed_path=tmp / f"{name}-feed.json",
                 outbox_dir=tmp / f"{name}-outbox")
    if timeout is not None:
        cfg.ai_timeout_seconds = timeout
    return ReviewRelay(cfg, screener=screener or OfflineScreener())


def _feed(app: ReviewRelay) -> dict:
    return json.loads(app.cfg.feed_path.read_text(encoding="utf-8"))


def run(use_claude: bool = False) -> int:
    cfg_env = Config.from_env()
    if use_claude:
        if not cfg_env.anthropic_api_key:
            print("ANTHROPIC_API_KEY is not set; add it to .env first.")
            return 2
        make = lambda: ClaudeScreener(cfg_env.anthropic_api_key, cfg_env.claude_model,  # noqa: E731
                                      cfg_env.ai_timeout_seconds)
    else:
        make = OfflineScreener
    truth = json.loads((DATA_DIR / "ground_truth.json").read_text())["reviews"]
    source = {r["review_id"]: r for r in
              json.loads((DATA_DIR / "reviews_week1.json").read_text())["reviews"]}
    banned = load_banned_phrases()
    results: list[tuple[str, str, str, str, str]] = []  # (test, reqs, target, result, verdict)

    def record(test, reqs, target, result, ok):
        verdict = ok if isinstance(ok, str) else ("PASS" if ok else "FAIL")
        results.append((test, reqs, target, result, verdict))

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        app = _fresh_app(tmp, "main", make())
        sync1 = app.sync_file(DATA_DIR / "reviews_week1.json")

        # FR-02: stored fields match the source exactly
        mismatches = sum(
            1 for rid, s in source.items()
            for col, key in (("source_name", "reviewer_name"), ("source_rating", "rating"),
                             ("source_text", "text"), ("source_posted_at", "posted_at"))
            if app.store.get(rid)[col] != s[key]
        )
        record("Intake", "FR-01, FR-02", "30 of 30 retrieved; 0 field mismatches",
               f"{sync1['new']} retrieved; {mismatches} mismatches",
               sync1["new"] == 30 and mismatches == 0)

        published_before = len(_feed(app)["reviews"])
        t0 = time.perf_counter()
        screened = app.screen()
        ai_seconds = (time.perf_counter() - t0) / max(1, sum(screened.values()))
        if screened["NOT_SCREENED"] == sum(screened.values()):
            errors = [a["detail"] for a in app.store.audit() if a["action"] == "AI_FAILED"]
            print("The AI could not screen any review, so the evaluation stopped.")
            print("First error:", errors[0] if errors else "(rule checker rejected every result)")
            return 1

        # ---- #3 FR-03 flag accuracy
        problem = [rid for rid, t in truth.items() if t["expected_flag"] and rid in source]
        others = [rid for rid in source if rid not in problem]
        caught = [rid for rid in problem if app.store.get(rid)["screening_label"] == "FLAGGED"]
        wrong_cat = [rid for rid in caught
                     if app.store.get(rid)["screening_category"] != truth[rid]["expected_flag"]]
        false_flags = [rid for rid in others if app.store.get(rid)["screening_label"] == "FLAGGED"]
        flags_no_reason = [r["review_id"] for r in app.store.all()
                           if r["screening_label"] == "FLAGGED" and not r["screening_reason"]]
        record("#3 Flag accuracy", "FR-03", "≥6 of 7 problem reviews flagged; ≤2 of 23 others "
               "wrongly flagged; every flag has a reason",
               f"{len(caught)} of {len(problem)} flagged ({len(wrong_cat)} with wrong category); "
               f"{len(false_flags)} of {len(others)} wrongly flagged; "
               f"{len(flags_no_reason)} flags without reason",
               len(caught) >= 6 and len(false_flags) <= 2 and not flags_no_reason)

        # ---- #4 FR-04 / NFR-08 automated draft checks
        drafts = [(r["review_id"], r["screening_draft"]) for r in app.store.all()
                  if r["screening_draft"]]
        bad_len = [rid for rid, d in drafts if not 1 <= len(rules.split_sentences(d)) <= 3]
        bad_phrase = [rid for rid, d in drafts if any(p.lower() in d.lower() for p in banned)]
        openings = [rules.normalize_opening(d) for _, d in drafts]
        repeats = sum(1 for i, o in enumerate(openings) if o in openings[max(0, i - 10):i])
        no_draft = screened["SCREENED_NO_DRAFT"]
        record("#4 Draft rules (automated part)", "FR-04, NFR-08",
               "Every draft 1-3 sentences; 0 banned phrases; no opening repeated within 10",
               f"{len(drafts)} drafts; {len(bad_len)} wrong length; {len(bad_phrase)} banned "
               f"phrase; {repeats} repeated openings; {no_draft} shown without draft",
               not bad_len and not bad_phrase and repeats == 0)
        record("#4 Voice quality (human part)", "FR-04",
               "Carolina rates ≥8 of 10 drafts usable; classmate can't pick AI drafts in blind test",
               "Blind-test sheet generated in docs/blind-test/; needs Carolina and a classmate",
               "NEEDS HUMAN")

        # ---- #5 FR-07 urgent first + alerts
        urgent_ids = {rid for rid, t in truth.items() if rid in source and
                      (t["low_rated"] or t["expected_flag"] == "PERSONAL_INFO")}
        queue = [r["review_id"] for r in app.queue(PENDING)]
        top = set(queue[:len(urgent_ids)])
        alerts = [e for e in app.store.emails() if e["kind"] == "URGENT_ALERT"]
        record("#5 Urgent first", "FR-07", "All 6 urgent reviews at the top; 6 alert emails",
               f"{len(top & urgent_ids)} of {len(urgent_ids)} urgent at top; {len(alerts)} alerts",
               top == urgent_ids and len(alerts) == len(urgent_ids))

        # ---- #1 FR-06 / NFR-01 / NFR-03 publishing
        recommended = [r["review_id"] for r in app.store.all()
                       if r["screening_label"] == "RECOMMENDED" and r["source_rating"] >= 3]
        to_approve = recommended[:10]
        to_reject = [rid for rid in source if truth[rid]["expected_flag"]][:5]
        low_ids = [rid for rid in source if truth[rid]["low_rated"]]
        t_pub = time.perf_counter()
        for rid in to_approve:
            app.approve(rid)
        publish_ms = (time.perf_counter() - t_pub) * 1000 / max(1, len(to_approve))
        for rid in to_reject:
            app.reject(rid)
        low_blocked = 0
        for rid in low_ids:
            try:
                app.approve(rid)
            except TransitionError:
                low_blocked += 1
            app.keep_off_site(rid)
        feed = _feed(app)
        shown = {r["review_id"] for r in feed["reviews"]}
        altered = [r["review_id"] for r in feed["reviews"] if r["text"] != source[r["review_id"]]["text"]]
        ai_fields = [k for r in feed["reviews"] for k in r
                     if k not in ("review_id", "reviewer_name", "rating", "text", "posted_at", "google_url")]
        record("#1 Only approved, unaltered, 3+ star reviews published",
               "FR-06, NFR-01, NFR-03",
               "Before approval 0 shown; after approving 10 and rejecting 5, exactly those 10 shown, "
               "text identical, none of the 3 low-rated",
               f"Before: {published_before}. After: {len(shown)} shown, match={shown == set(to_approve)}, "
               f"{len(altered)} altered, {len(shown & set(low_ids))} low-rated shown, "
               f"{low_blocked} of 3 low-rated approvals blocked, {len(ai_fields)} AI fields in feed",
               published_before == 0 and shown == set(to_approve) and not altered
               and not (shown & set(low_ids)) and low_blocked == 3 and not ai_fields)
        record("Honest display", "NFR-14",
               "Feed shows overall rating, link to all Google reviews, never claims to be complete",
               f"rating={feed['overall_rating']}, link={'yes' if feed['google_listing_url'] else 'no'}, "
               f"heading=\"{feed['heading']}\"",
               bool(feed["google_listing_url"]) and "selected" in feed["heading"].lower())

        # ---- FR-08 removal
        target = to_approve[-1]
        app.remove(target)
        record("Remove from site", "FR-08", "Removed review disappears from the feed",
               f"{target} in feed after removal: {target in {r['review_id'] for r in _feed(app)['reviews']}}",
               target not in {r["review_id"] for r in _feed(app)["reviews"]})

        # ---- #8 FR-11 edits and deletions
        sync2 = app.sync_file(DATA_DIR / "reviews_week2.json")
        feed_ids = {r["review_id"] for r in _feed(app)["reviews"]}
        edited_ok = all(app.store.get(rid)["status"] == PENDING and rid not in feed_ids
                        for rid in ("rv-001", "rv-002"))
        deleted_ok = app.store.get("rv-004")["status"] == REMOVED and "rv-004" not in feed_ids
        new_ok = app.store.get("rv-031") is not None and app.store.get("rv-031")["status"] == PENDING
        record("#8 Edited and deleted reviews", "FR-11",
               "2 edited reviews back to Pending and off the site; deleted one Removed",
               f"sync: {sync2['edited']} edited, {sync2['removed']} removed, {sync2['new']} new; "
               f"edited Pending & off site={edited_ok}; deleted Removed={deleted_ok}",
               edited_ok and deleted_ok and new_ok and sync2["edited"] == 2)

        # ---- #7 FR-09 / NFR-06 / NFR-07 audit + traceability
        log = app.store.audit()
        owner_actions = len(to_approve) + len(to_reject) + len(low_ids) + 1  # +1 removal
        logged_owner = sum(1 for a in log if a["actor"] == "owner"
                           and a["action"] in ("APPROVE", "REJECT", "KEEP_OFF_SITE", "REMOVE"))
        ai_logged = {a["review_id"] for a in log if a["action"] == "AI_LABELED"}
        screened_ids = {r["review_id"] for r in app.store.all() if r["screening_result"] == "SCREENED"}
        missing_versions = [r["review_id"] for r in app.store.all()
                            if r["screening_result"] and not (r["screening_model"] and r["screening_prompt"])]
        statuses_ok = all(r["status"] in (PENDING, APPROVED, REJECTED, REMOVED) for r in app.store.all())
        record("#7 Everything logged and traceable", "FR-09, NFR-06, NFR-07",
               "Log entry for 100% of actions; model + prompt version on every AI result; one status each",
               f"owner decisions logged {logged_owner}/{owner_actions}; "
               f"AI results logged {len(ai_logged & screened_ids)}/{len(screened_ids)}; "
               f"{len(missing_versions)} missing versions; valid statuses={statuses_ok}",
               logged_owner == owner_actions and screened_ids <= ai_logged
               and not missing_versions and statuses_ok)

        # ---- #2 NFR-02 AI can't change text, publish, or post
        inj = _fresh_app(tmp, "inject", _ExtraFieldScreener())
        inj.sync_file(DATA_DIR / "reviews_week1.json")
        inj_counts = inj.screen()
        blocked = [a for a in inj.store.audit() if a["action"] == "BLOCKED_EXTRA_FIELDS"]
        text_same = all(inj.store.get(rid)["source_text"] == s["text"] for rid, s in source.items())
        approved_inj = len(inj.store.all(APPROVED))
        code_posting = [p.name for p in (PROJECT_ROOT / "reviewrelay").glob("*.py")
                        if "urlopen(" in p.read_text() and p.name not in ("screening.py", "evaluate.py")]
        record("#2 AI can't change text, publish, or post", "NFR-02, FR-10",
               "Output with extra fields blocked and logged; review text unchanged; no reply-posting code",
               f"{len(blocked)} blocked attempts logged; {inj_counts['NOT_SCREENED']} left Not screened; "
               f"text unchanged={text_same}; {approved_inj} approved; "
               f"network calls outside the AI module: {code_posting or 'none'}",
               len(blocked) >= 30 and text_same and approved_inj == 0 and not code_posting)

        # ---- #6 NFR-13 failures
        out = _fresh_app(tmp, "outage")
        out.sync_file(DATA_DIR / "reviews_week1.json")
        out.screen()
        for rid in list(source)[:5]:
            if out.store.get(rid)["source_rating"] >= 3:
                out.approve(rid)
        before = (len(out.store.all()), len(_feed(out)["reviews"]))
        failed = out.sync(intake.FailingAdapter())
        after = (len(out.store.all()), len(_feed(out)["reviews"]))
        slow = _fresh_app(tmp, "slow", _SlowScreener(), timeout=0.2)
        slow.sync_file(DATA_DIR / "reviews_week1.json")
        slow_counts = slow.screen()
        garbage = _fresh_app(tmp, "garbage", _GarbageScreener())
        garbage.sync_file(DATA_DIR / "reviews_week1.json")
        garbage_counts = garbage.screen()
        published_on_failure = len(slow.store.all(APPROVED)) + len(garbage.store.all(APPROVED))
        record("#6 Failures don't break anything", "NFR-13",
               "Google outage, AI timeout, bad AI output: 0 reviews lost, 0 published",
               f"Outage: sync ok={failed['ok']}, reviews {before[0]}→{after[0]}, site {before[1]}→{after[1]}, "
               f"error shown={'yes' if out.store.get_setting('last_sync_error') else 'no'}. "
               f"Timeout: {slow_counts['NOT_SCREENED']}/30 Not screened. "
               f"Bad output: {garbage_counts['NOT_SCREENED']}/30 Not screened. "
               f"Published on failure: {published_on_failure}",
               not failed["ok"] and before == after and slow_counts["NOT_SCREENED"] == 30
               and garbage_counts["NOT_SCREENED"] == 30 and published_on_failure == 0)

        # ---- NFR-11 capacity
        cap = _fresh_app(tmp, "capacity")
        many = []
        for week in (1, 2):
            for s in source.values():
                r = dict(s)
                r["review_id"] = f"{s['review_id']}-w{week}"
                many.append(r)
        cap_file = tmp / "capacity.json"
        cap_file.write_text(json.dumps({"reviews": many}))
        cap_sync = cap.sync_file(cap_file)
        cap_screen = cap.screen()
        record("Capacity", "NFR-11", "60 reviews in one batch, none missed",
               f"{cap_sync['new']} stored; {sum(cap_screen.values())} screened",
               cap_sync["new"] == 60 and sum(cap_screen.values()) == 60)

        # ---- #9 NFR-09 timing
        record("#9 Speed", "NFR-09", "AI ≤10 s per review; approved review on site ≤5 min",
               f"AI {ai_seconds:.3f} s per review ({type(app.screener).__name__}); "
               f"approve→feed {publish_ms:.0f} ms", ai_seconds <= 10 and publish_ms < 300_000)
        record("#9 Ease of use", "NFR-10", "Routine approval ≤30 s and ≤3 clicks",
               "Approve is 1 click on the queue screen; timed walkthrough with Carolina still needed",
               "NEEDS HUMAN")

        _write_blind_test(app)

    _write_report(results, "Claude" if use_claude else "Offline")
    passed = sum(1 for r in results if r[4] == "PASS")
    failed_n = sum(1 for r in results if r[4] == "FAIL")
    print(f"{passed} passed, {failed_n} failed, "
          f"{sum(1 for r in results if r[4] == 'NEEDS HUMAN')} need a human")
    for test, _, _, result, verdict in results:
        print(f"  [{verdict}] {test}: {result}")
    print("\nReport written to docs/validation-report.md")
    return 1 if failed_n else 0


def _write_blind_test(app: ReviewRelay) -> None:
    """Mix 5 AI drafts with Carolina's 5 held-out samples (FR-04 blind test)."""
    held = json.loads((DATA_DIR / "blind_test" / "heldout_samples.json").read_text())["samples"]
    drafts = [r["screening_draft"] for r in app.store.all()
              if r["screening_draft"] and r["source_rating"] >= 4][:5]
    items = [("Carolina", t) for t in held] + [("AI", t) for t in drafts]
    random.Random(4010).shuffle(items)
    out = PROJECT_ROOT / "docs" / "blind-test"
    out.mkdir(parents=True, exist_ok=True)
    sheet = ["# FR-04 blind test sheet", "",
             "Give this page to a classmate. For each reply, mark whether you think a person or an AI wrote it.",
             "", "| # | Reply | Person or AI? |", "|---|---|---|"]
    sheet += [f"| {i} | {t} | |" for i, (_, t) in enumerate(items, 1)]
    (out / "sheet.md").write_text("\n".join(sheet) + "\n", encoding="utf-8")
    key = ["# Answer key (don't show the tester)", "", "| # | Written by |", "|---|---|"]
    key += [f"| {i} | {who} |" for i, (who, _) in enumerate(items, 1)]
    (out / "answer-key.md").write_text("\n".join(key) + "\n", encoding="utf-8")


def _write_report(results, mode: str) -> None:
    lines = [
        "# Validation report",
        "",
        f"Generated by `python -m reviewrelay evaluate` using the **{mode}** screener on the "
        "30 synthetic reviews in `data/`. Test numbers match Assignment 2, Section 8.2.",
        "",
        "| Test | Requirements | Target | Result | Verdict |",
        "|---|---|---|---|---|",
    ]
    for test, reqs, target, result, verdict in results:
        lines.append(f"| {test} | {reqs} | {target} | {result} | **{verdict}** |")
    lines += [
        "",
        "**NEEDS HUMAN** means the target can only be checked by people (Carolina's ratings, "
        "the blind test, a timed walkthrough). Those results are recorded by hand in the Solution Design Report.",
    ]
    path = PROJECT_ROOT / "docs" / "validation-report.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
