"""Settings loaded from environment variables and an optional .env file.

Nothing secret is hard-coded. The .env file is listed in .gitignore so an
API key or password never reaches GitHub (NFR-05).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"


def load_dotenv(path: Path | None = None) -> None:
    """Read KEY=VALUE lines from .env into os.environ (without overriding)."""
    path = path or PROJECT_ROOT / ".env"
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key.strip(), value)


@dataclass
class Config:
    db_path: Path = field(default_factory=lambda: PROJECT_ROOT / "reviewrelay.db")
    feed_path: Path = field(default_factory=lambda: PROJECT_ROOT / "widget" / "feed.json")
    outbox_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "outbox")
    ai_mode: str = "offline"              # "offline" or "claude"
    anthropic_api_key: str = ""
    claude_model: str = "claude-sonnet-5-5"
    ai_timeout_seconds: float = 10.0      # NFR-09 / NFR-13
    owner_password: str = ""
    host: str = "127.0.0.1"
    port: int = 8000
    business_name: str = "Afters Photo Booth"
    google_listing_url: str = "https://www.google.com/maps/search/Afters+Photo+Booth"
    overall_rating: float = 4.9           # synthetic; shown next to the filtered set (NFR-14)
    total_google_reviews: int = 30

    @classmethod
    def from_env(cls) -> "Config":
        load_dotenv()
        cfg = cls()
        env = os.environ
        if env.get("RR_DB_PATH"):
            cfg.db_path = Path(env["RR_DB_PATH"])
        if env.get("RR_FEED_PATH"):
            cfg.feed_path = Path(env["RR_FEED_PATH"])
        if env.get("RR_OUTBOX_DIR"):
            cfg.outbox_dir = Path(env["RR_OUTBOX_DIR"])
        cfg.anthropic_api_key = env.get("ANTHROPIC_API_KEY", "")
        # Claude mode is used only when asked for AND a key exists.
        requested = env.get("RR_AI_MODE", "").lower()
        if requested == "claude" or (not requested and cfg.anthropic_api_key):
            cfg.ai_mode = "claude" if cfg.anthropic_api_key else "offline"
        cfg.claude_model = env.get("RR_CLAUDE_MODEL", cfg.claude_model)
        cfg.owner_password = env.get("RR_OWNER_PASSWORD", "")
        cfg.host = env.get("RR_HOST", cfg.host)
        cfg.port = int(env.get("RR_PORT", cfg.port))
        return cfg
