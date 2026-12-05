"""Screening workflow: C3 -> C4 -> C5 -> C2 for each review that needs it.

Failure handling (NFR-13, Assignment 2 Section 7.5 rules 5-6):
  * AI error, timeout, or output that fails the format check -> retry once,
    then leave the review Pending and marked NOT_SCREENED.
  * Draft fails the tone rules -> retry once; if it fails again, keep the
    label but show the review without a draft ("Draft didn't pass checks").
Urgency is decided by the system, not the AI: 1-2 stars, or a
PERSONAL_INFO flag (FR-07).
"""

from __future__ import annotations

import concurrent.futures
import json

from . import notify, rules
from .context import PROMPT_VERSION, build_context
from .screening import ScreenerError
from .store import PENDING, Store

_executor = concurrent.futures.ThreadPoolExecutor(max_workers=4)


def _recent_openings(store: Store) -> list[str]:
    raw = store.get_setting("recent_openings")
    return json.loads(raw) if raw else []


def _remember_opening(store: Store, draft: str) -> None:
    sentences = rules.split_sentences(draft)
    if not sentences:
        return
    recent = _recent_openings(store)
    recent.append(sentences[0])
    store.set_setting("recent_openings", json.dumps(recent[-10:], ensure_ascii=False))


def _call_with_timeout(screener, ctx, timeout: float) -> object:
    future = _executor.submit(screener.screen, ctx)
    try:
        return future.result(timeout=timeout)
    except concurrent.futures.TimeoutError:
        raise ScreenerError(f"AI took longer than {timeout:g} seconds") from None


def screen_review(store: Store, review_id: str, screener, voice, banned, timeout: float) -> str:
    """Screen one review. Returns 'SCREENED', 'SCREENED_NO_DRAFT' or 'NOT_SCREENED'."""
    row = store.get(review_id)
    model = getattr(screener, "model_version", type(screener).__name__)
    kept_label = None  # a result whose label passed but whose draft failed

    for attempt in (1, 2):
        ctx = build_context(row, voice, banned, _recent_openings(store))
        try:
            output = _call_with_timeout(screener, ctx, timeout)
        except Exception as exc:  # noqa: BLE001 - any AI failure is handled the same way
            store.log(review_id, "ai", "AI_FAILED", {"attempt": attempt, "error": str(exc)})
            continue
        result = rules.check(output, banned, ctx.recent_openings)
        if not result.format_ok:
            action = "BLOCKED_EXTRA_FIELDS" if result.blocked_fields else "RULE_CHECK_FAILED"
            store.log(review_id, "rule_checker", action,
                      {"attempt": attempt, "errors": result.format_errors})
            continue
        if not result.draft_ok:
            store.log(review_id, "rule_checker", "DRAFT_FAILED_CHECKS",
                      {"attempt": attempt, "errors": result.draft_errors})
            kept_label = output
            continue
        _save(store, row, output, model, output["reply_draft"], note=None)
        if output["reply_draft"]:
            _remember_opening(store, output["reply_draft"])
        return "SCREENED"

    if kept_label is not None:
        _save(store, row, kept_label, model, "", note="Draft didn't pass checks")
        return "SCREENED_NO_DRAFT"

    store.set_screening(
        review_id, result="NOT_SCREENED", note="Not screened", model=model,
        prompt=PROMPT_VERSION, urgent=row["source_rating"] <= 2,
    )
    store.log(review_id, "system", "NOT_SCREENED", "left Pending after one retry (NFR-13)")
    _maybe_alert(store, review_id)
    return "NOT_SCREENED"


def _save(store: Store, row, output: dict, model: str, draft: str, note: str | None) -> None:
    urgent = row["source_rating"] <= 2 or output["flag_category"] == "PERSONAL_INFO"
    store.set_screening(
        row["review_id"],
        label=output["label"], category=output["flag_category"] or None,
        reason=output["reason"] or "", draft=draft, urgent=urgent,
        model=model, prompt=PROMPT_VERSION, result="SCREENED", note=note,
    )
    store.log(row["review_id"], "ai", "AI_LABELED", {
        "label": output["label"], "category": output["flag_category"],
        "model": model, "prompt": PROMPT_VERSION, "draft": bool(draft),
    })
    _maybe_alert(store, row["review_id"])


def _maybe_alert(store: Store, review_id: str) -> None:
    row = store.get(review_id)
    if row["screening_urgent"] and not row["alert_sent"]:
        notify.urgent_alert(store, row)


def screen_pending(store: Store, screener, voice, banned, timeout: float) -> dict:
    """Screen every Pending review that has not been screened yet."""
    counts = {"SCREENED": 0, "SCREENED_NO_DRAFT": 0, "NOT_SCREENED": 0}
    for row in store.all(PENDING):
        if row["screening_result"] == "SCREENED":
            continue
        counts[screen_review(store, row["review_id"], screener, voice, banned, timeout)] += 1
    return counts
