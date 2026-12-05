"""C5 Rule Checker.

Every AI result passes through here before anything is saved (interface I4).
It enforces:
  * exactly four fields: label, flag_category, reason, reply_draft (NFR-02).
    Anything extra is blocked, because extra fields are how an AI could try
    to change review text or trigger an action.
  * valid label / category combinations and a one-sentence reason (FR-03, NFR-08)
  * reply drafts of 1-3 sentences, no banned phrases, no repeat of the
    opening sentence of the last 10 drafts, and no contact details (NFR-08)

Format problems and draft problems are reported separately: a bad format
means the whole result is thrown away; a bad draft means the label can still
be kept without a draft (Assignment 2, Section 7.5, rule 5).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

ALLOWED_FIELDS = {"label", "flag_category", "reason", "reply_draft"}
LABELS = {"RECOMMENDED", "FLAGGED"}
CATEGORIES = {"SPAM", "OFFENSIVE", "PERSONAL_INFO", "OFF_TOPIC"}

PHONE_RE = re.compile(r"(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def split_sentences(text: str) -> list[str]:
    """Split on . ! ? followed by space/end. Pieces without letters are dropped."""
    parts = re.split(r"(?<=[.!?])\s+", (text or "").strip())
    return [p.strip() for p in parts if re.search(r"[A-Za-z]", p)]


def normalize_opening(text: str) -> str:
    sentences = split_sentences(text)
    first = sentences[0] if sentences else ""
    return re.sub(r"[^a-z0-9 ]", "", first.lower()).strip()


@dataclass
class CheckResult:
    format_ok: bool = True
    draft_ok: bool = True
    blocked_fields: list[str] = field(default_factory=list)
    format_errors: list[str] = field(default_factory=list)
    draft_errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.format_ok and self.draft_ok


def check(
    output: object,
    banned_phrases: list[str],
    recent_openings: list[str],
) -> CheckResult:
    res = CheckResult()
    if not isinstance(output, dict):
        res.format_ok = False
        res.format_errors.append("AI output is not a JSON object")
        return res

    extra = sorted(set(output) - ALLOWED_FIELDS)
    missing = sorted(ALLOWED_FIELDS - set(output))
    if extra:
        res.format_ok = False
        res.blocked_fields = extra
        res.format_errors.append(f"blocked extra fields: {extra}")
    if missing:
        res.format_ok = False
        res.format_errors.append(f"missing fields: {missing}")
    if not res.format_ok:
        return res

    label = output["label"]
    category = output["flag_category"]
    reason = output["reason"] or ""
    if label not in LABELS:
        res.format_errors.append(f"bad label {label!r}")
    if label == "FLAGGED":
        if category not in CATEGORIES:
            res.format_errors.append(f"flagged with bad category {category!r}")
        if not reason.strip():
            res.format_errors.append("flag has no reason")
        elif len(split_sentences(reason)) != 1 or len(reason) > 200:
            res.format_errors.append("reason must be one short sentence")
    elif label == "RECOMMENDED" and category not in (None, "", "null"):
        res.format_errors.append("recommended review cannot have a flag category")
    if res.format_errors:
        res.format_ok = False
        return res

    draft = output["reply_draft"] or ""
    if not isinstance(draft, str):
        res.draft_ok = False
        res.draft_errors.append("draft is not text")
        return res
    if not draft.strip():
        if category != "SPAM":
            res.draft_ok = False
            res.draft_errors.append("missing draft")
        return res
    n = len(split_sentences(draft))
    if not 1 <= n <= 3:
        res.draft_errors.append(f"draft has {n} sentences (allowed 1-3)")
    if len(draft) > 600:
        res.draft_errors.append("draft is too long")
    lowered = draft.lower()
    for phrase in banned_phrases:
        if phrase.lower() in lowered:
            res.draft_errors.append(f"banned phrase: {phrase!r}")
    opening = normalize_opening(draft)
    if opening and opening in {normalize_opening(o) for o in recent_openings}:
        res.draft_errors.append("opening sentence repeats one of the last 10 drafts")
    if PHONE_RE.search(draft) or EMAIL_RE.search(draft):
        res.draft_errors.append("draft contains contact details")
    if res.draft_errors:
        res.draft_ok = False
    return res
