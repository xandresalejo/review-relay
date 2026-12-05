import tempfile
import unittest
from pathlib import Path

from reviewrelay.config import DATA_DIR, Config
from reviewrelay.screening import OfflineScreener
from reviewrelay.service import ReviewRelay

WEEK1 = DATA_DIR / "reviews_week1.json"
WEEK2 = DATA_DIR / "reviews_week2.json"


class AppTestCase(unittest.TestCase):
    """Gives each test a fresh app with its own temporary database."""

    screener_factory = OfflineScreener
    timeout = 10.0

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        cfg = Config(db_path=tmp / "test.db", feed_path=tmp / "feed.json",
                     outbox_dir=tmp / "outbox")
        cfg.ai_timeout_seconds = self.timeout
        self.app = ReviewRelay(cfg, screener=self.screener_factory())

    def tearDown(self):
        self.app.store.close()
        self._tmp.cleanup()

    def load_and_screen(self):
        self.app.sync_file(WEEK1)
        self.app.screen()
