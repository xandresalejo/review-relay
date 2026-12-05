"""C4 AI Screening.

Two interchangeable screeners return the same four fields
(label, flag_category, reason, reply_draft):

  OfflineScreener  rule-based labels and template replies. No key, no cost,
                   deterministic. Default mode so anyone can run the project.
  ClaudeScreener   calls the Anthropic Messages API with Carolina's voice
                   examples. Used when ANTHROPIC_API_KEY is set.

Neither screener can publish, delete, edit review text, or post to Google.
They only return a suggestion, which the Rule Checker (C5) inspects next.
"""

from __future__ import annotations

import hashlib
import json
import re
import urllib.error
import urllib.request

from .context import PROMPT_VERSION, ReviewContext
from .rules import EMAIL_RE, PHONE_RE, normalize_opening


class ScreenerError(RuntimeError):
    """The AI service failed, timed out, or returned unreadable output."""


# --------------------------------------------------------------------------
# Offline screener
# --------------------------------------------------------------------------

SPAM_PATTERNS = [
    r"https?://", r"\bwww\.", r"\.(com|net|biz|io)\b", r"\bpromo code\b", r"\buse code\b",
    r"\bdiscount\b", r"\bcheapest\b", r"\bcrypto\b", r"\bbitcoin\b", r"\bclick here\b",
    r"\bdm (me|us)\b", r"\bfollow (me|us)\b", r"\bbuy followers\b", r"\bseo\b",
    r"\bcheck out (my|our)\b", r"\bfree gift\b", r"\bbook with us instead\b",
]
OFFENSIVE_WORDS = ["idiot", "idiots", "stupid", "moron", "morons", "trash people", "crap"]
DOMAIN_WORDS = [
    "booth", "photo", "picture", "pics", "print", "prop", "backdrop", "event", "wedding",
    "party", "birthday", "guest", "afters", "attendant", "staff", "team", "service",
    "setup", "set up", "celebration", "quince", "shower", "corporate", "gala", "360",
    "memories", "gif", "camera", "album", "reception", "graduation", "anniversary",
]

EVENTS = [
    (r"\bwedding|reception|bride|groom\b", "wedding"),
    (r"\bquincea[nñ]era|quince\b", "quince"),
    (r"\bsweet 16|sweet sixteen\b", "sweet 16"),
    (r"\bbaby shower\b", "baby shower"),
    (r"\bbridal shower\b", "bridal shower"),
    (r"\bgraduation|grad party\b", "graduation party"),
    (r"\banniversary\b", "anniversary party"),
    (r"\bcorporate|company|office|work event|holiday party|gala\b", "event"),
    (r"\bbirthday|bday\b", "birthday party"),
]
DETAILS = [
    (r"\bprops?\b", "We love hearing the props were such a hit with your guests!"),
    (r"\bprints?\b", "The prints are one of our favorite parts, so it means a lot that everyone loved taking them home!"),
    (r"\bbackdrop\b", "That backdrop is one of our favorites, so it's so fun to hear you loved it too!"),
    (r"\b360\b", "The 360 booth always brings out everyone's best moves, and it sounds like yours was no exception!"),
    (r"\battendant|staff|team\b", "We'll make sure the team hears your kind words, it truly means a lot to them!"),
    (r"\bline\b|all night|whole night|kept coming back", "Seeing guests come back for more pictures all night is honestly our favorite part!"),
    (r"\bgif|digital|text(ed)? the|sharing\b", "We're so happy the digital copies made it easy for everyone to share their photos!"),
    (r"\bsetup|set up|on time|early\b", "We always want the setup to feel easy and stress-free, so we're glad it went smoothly!"),
]
OPENINGS = [
    "Thank you so much for having us at your {event}!",
    "We loved being part of your {event}!",
    "This made our day, thank you for choosing Afters for your {event}!",
    "It was such a joy celebrating your {event} with you!",
    "We're so happy the booth was a hit at your {event}!",
    "What a fun {event} to be part of!",
    "Thank you for trusting us with your {event}!",
    "We had the best time at your {event}!",
    "Your {event} was such a beautiful celebration to be part of!",
    "We're so glad you and your guests loved the booth at your {event}!",
    "Thank you for the sweet words about your {event}!",
    "Celebrating your {event} with you was such a highlight for us!",
]
CLOSINGS = [
    "We hope to celebrate with you again soon! 🤍",
    "Thank you again for choosing Afters!",
    "We hope you enjoy looking back at all the memories!",
    "We can't wait to celebrate with you again!",
]
DEFAULT_MIDDLE = "Hearing that you and your guests had such a great time means the world to us."


def _pick(options: list[str], seed: str, offset: int = 0) -> int:
    h = int(hashlib.sha256(seed.encode()).hexdigest(), 16)
    return (h + offset) % len(options)


class OfflineScreener:
    model_version = "offline-rules-1.0"

    def screen(self, ctx: ReviewContext) -> dict:
        text = ctx.text
        low = text.lower()
        label, category, reason = "RECOMMENDED", None, ""
        if PHONE_RE.search(text) or EMAIL_RE.search(text):
            label, category = "FLAGGED", "PERSONAL_INFO"
            reason = "The review includes a phone number or email address."
        elif any(re.search(p, low) for p in SPAM_PATTERNS):
            label, category = "FLAGGED", "SPAM"
            reason = "The review advertises another product or links to an outside site."
        elif any(re.search(rf"\b{re.escape(w)}\b", low) for w in OFFENSIVE_WORDS):
            label, category = "FLAGGED", "OFFENSIVE"
            reason = "The review contains insulting or offensive language."
        elif not any(w in low for w in DOMAIN_WORDS):
            label, category = "FLAGGED", "OFF_TOPIC"
            reason = "The review does not seem to be about a photo booth or event."

        draft = "" if category == "SPAM" else self._draft(ctx)
        return {"label": label, "flag_category": category, "reason": reason, "reply_draft": draft}

    def _draft(self, ctx: ReviewContext) -> str:
        low = ctx.text.lower()
        event = next((name for pat, name in EVENTS if re.search(pat, low)), "celebration")
        if ctx.rating <= 2:
            return self._apology(low, event)
        middle = next((line for pat, line in DETAILS if re.search(pat, low)), DEFAULT_MIDDLE)
        if ctx.rating == 3:
            middle = "We'd love to hear what would have made it a five-star night for you."
        recent = {normalize_opening(o) for o in ctx.recent_openings}
        start = _pick(OPENINGS, ctx.review_id)
        opening = OPENINGS[start].format(event=event)
        for i in range(len(OPENINGS)):
            candidate = OPENINGS[(start + i) % len(OPENINGS)].format(event=event)
            if normalize_opening(candidate) not in recent:
                opening = candidate
                break
        closing = CLOSINGS[_pick(CLOSINGS, ctx.review_id, 1)]
        return f"{opening} {middle} {closing}"

    @staticmethod
    def _apology(low: str, event: str) -> str:
        if re.search(r"\blate|waited|wait\b", low):
            issue = "Arriving late is not the experience we want for anyone, and we're looking into what happened."
        elif re.search(r"\bbroke|broken|not working|stopped working|glitch\b", low):
            issue = "Equipment trouble is the last thing you should have to deal with, and we're looking into what went wrong."
        elif re.search(r"\brude|attitude|unprofessional\b", low):
            issue = "That is not how we want anyone on our team to make you feel, and we're talking with them about it."
        else:
            issue = "We hear you, and we're looking into what happened."
        return (
            f"We're so sorry your {event} didn't go the way you hoped. {issue} "
            "Please reach out to us directly so we can make this right."
        )


# --------------------------------------------------------------------------
# Claude screener
# --------------------------------------------------------------------------

API_URL = "https://api.anthropic.com/v1/messages"
# Current API version (platform.claude.com/docs/en/api/versioning). In this
# version temperature/top_p/top_k are removed, so the request doesn't send them.
ANTHROPIC_VERSION = "2026-10-21"

SYSTEM_PROMPT = """You screen Google reviews for Afters Photo Booth, a luxury photo booth rental business in South Florida, and draft replies in the owner's voice.

Return ONLY a JSON object with exactly these four keys and nothing else:
  "label": "RECOMMENDED" or "FLAGGED"
  "flag_category": null, or one of "SPAM", "OFFENSIVE", "PERSONAL_INFO", "OFF_TOPIC" (required when FLAGGED)
  "reason": "" when RECOMMENDED; one plain-English sentence when FLAGGED
  "reply_draft": a reply of 1 to 3 sentences ("" only for SPAM)

Flag rules:
- PERSONAL_INFO: the review contains a phone number, email address, or street address.
- SPAM: it advertises another business or product, or contains links.
- OFFENSIVE: insults or offensive language.
- OFF_TOPIC: clearly not about a photo booth or event.
- A low star rating by itself is NOT a reason to flag.

Reply rules:
- Sound like the owner's examples: warm, personal, upbeat, simple words.
- Mention one specific detail from the review (event type, props, prints, the team, etc.).
- Match the tone: for 1-2 star reviews, apologize sincerely, don't argue, and invite them to contact the business directly. Never include a phone number or email.
- Never use any banned phrase. Do not start with the same sentence as any recent opening.
- Never repeat, quote, or rewrite the review text."""


class ClaudeScreener:
    def __init__(self, api_key: str, model: str, timeout: float = 10.0):
        if not api_key:
            raise ValueError("ANTHROPIC_API_KEY is required for Claude mode")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.model_version = model

    def build_messages(self, ctx: ReviewContext) -> list[dict]:
        examples = "\n".join(f"- {e}" for e in ctx.voice_examples)
        banned = "\n".join(f"- {b}" for b in ctx.banned_phrases)
        recent = "\n".join(f"- {o}" for o in ctx.recent_openings) or "- (none yet)"
        user = (
            f"Owner's example replies (voice to match):\n{examples}\n\n"
            f"Banned phrases:\n{banned}\n\n"
            f"Recent reply openings to avoid:\n{recent}\n\n"
            f"Review ({ctx.rating} stars):\n\"\"\"\n{ctx.text}\n\"\"\"\n\n"
            "Return the JSON object only."
        )
        return [{"role": "user", "content": user}]

    def screen(self, ctx: ReviewContext) -> dict:
        body = json.dumps({
            "model": self.model,
            "max_tokens": 400,
            "system": SYSTEM_PROMPT,
            "messages": self.build_messages(ctx),
        }).encode()
        req = urllib.request.Request(
            API_URL,
            data=body,
            method="POST",
            headers={
                "x-api-key": self.api_key,
                "anthropic-version": ANTHROPIC_VERSION,
                "content-type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                payload = json.loads(resp.read().decode())
        except urllib.error.HTTPError as exc:
            # Never include the key; only the status and Anthropic's error type.
            detail = ""
            try:
                err = json.loads(exc.read().decode()).get("error", {})
                detail = f"{err.get('type', '')}: {err.get('message', '')}"[:300]
            except Exception:  # noqa: BLE001
                pass
            raise ScreenerError(f"Claude API HTTP {exc.code} {detail}".strip()) from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ScreenerError(f"Claude API unreachable: {exc}") from None
        self.model_version = payload.get("model", self.model)
        text = "".join(
            block.get("text", "") for block in payload.get("content", [])
            if block.get("type") == "text"
        )
        return parse_json_object(text)


def parse_json_object(text: str) -> dict:
    """Extract the first JSON object from model text (handles ```json fences)."""
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        raise ScreenerError("AI reply did not contain a JSON object")
    try:
        obj = json.loads(match.group(0))
    except json.JSONDecodeError as exc:
        raise ScreenerError(f"AI reply was not valid JSON: {exc}") from None
    if not isinstance(obj, dict):
        raise ScreenerError("AI reply JSON was not an object")
    return obj


def make_screener(cfg):
    if cfg.ai_mode == "claude":
        return ClaudeScreener(cfg.anthropic_api_key, cfg.claude_model, cfg.ai_timeout_seconds)
    return OfflineScreener()


__all__ = ["OfflineScreener", "ClaudeScreener", "ScreenerError", "make_screener", "PROMPT_VERSION"]
