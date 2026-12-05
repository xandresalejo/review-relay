"""C3 Context Prep.

Packages what the AI needs for one review: the review text and rating, 10 of
Carolina's sample replies as voice examples, the banned-phrase list, and the
openings of the last 10 drafts (so it can avoid repeating them).

The reviewer's name is never included (NFR-04, interface I3). Samples 11-15
are held out for the FR-04 blind test and are never loaded here.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .config import DATA_DIR

PROMPT_VERSION = "v1.0"


def load_voice_examples(path: Path | None = None) -> list[str]:
    data = json.loads((path or DATA_DIR / "voice_examples.json").read_text(encoding="utf-8"))
    return data["examples"]


def load_banned_phrases(path: Path | None = None) -> list[str]:
    data = json.loads((path or DATA_DIR / "banned_phrases.json").read_text(encoding="utf-8"))
    return data["phrases"]


@dataclass
class ReviewContext:
    review_id: str
    text: str
    rating: int
    voice_examples: list[str] = field(default_factory=list)
    banned_phrases: list[str] = field(default_factory=list)
    recent_openings: list[str] = field(default_factory=list)


def build_context(row, voice_examples, banned_phrases, recent_openings) -> ReviewContext:
    """Build the AI input from a stored review row. Deliberately omits the name."""
    return ReviewContext(
        review_id=row["review_id"],
        text=row["source_text"],
        rating=int(row["source_rating"]),
        voice_examples=list(voice_examples)[:10],
        banned_phrases=list(banned_phrases),
        recent_openings=list(recent_openings)[-10:],
    )
