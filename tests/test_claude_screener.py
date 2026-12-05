"""Claude screener, tested without network or a real key (the HTTP call is faked)."""

import io
import json
import unittest
import urllib.error
from unittest import mock

from reviewrelay.context import ReviewContext
from reviewrelay.screening import ClaudeScreener, ScreenerError, parse_json_object

CTX = ReviewContext("r1", "Loved the props at our wedding!", 5,
                    voice_examples=["Thank you so much!"], banned_phrases=["rest assured"])


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def api_reply(text):
    return FakeResponse(json.dumps({
        "model": "claude-test-model",
        "content": [{"type": "text", "text": text}],
    }).encode())


class ClaudeScreenerTests(unittest.TestCase):
    def setUp(self):
        self.s = ClaudeScreener("test-key", "claude-test-model", timeout=5)

    def test_requires_key(self):
        with self.assertRaises(ValueError):
            ClaudeScreener("", "m")

    def test_parses_fenced_json_and_records_model(self):
        out = '```json\n{"label":"RECOMMENDED","flag_category":null,"reason":"","reply_draft":"Yay!"}\n```'
        with mock.patch("urllib.request.urlopen", return_value=api_reply(out)) as m:
            result = self.s.screen(CTX)
        self.assertEqual(result["label"], "RECOMMENDED")
        self.assertEqual(self.s.model_version, "claude-test-model")
        req = m.call_args[0][0]
        body = json.loads(req.data)
        self.assertEqual(req.get_header("X-api-key"), "test-key")
        self.assertIn("Loved the props", body["messages"][0]["content"])
        self.assertNotIn("temperature", body)  # removed in API version 2026-10-21
        self.assertEqual(req.get_header("Anthropic-version"), "2026-10-21")

    def test_http_error_does_not_leak_key(self):
        err = urllib.error.HTTPError("u", 401, "no", {}, io.BytesIO(b'{"error":{"type":"authentication_error"}}'))
        with mock.patch("urllib.request.urlopen", side_effect=err):
            with self.assertRaises(ScreenerError) as cm:
                self.s.screen(CTX)
        self.assertNotIn("test-key", str(cm.exception))
        self.assertIn("401", str(cm.exception))

    def test_non_json_reply_raises(self):
        with self.assertRaises(ScreenerError):
            parse_json_object("I think this review is great.")


if __name__ == "__main__":
    unittest.main()
