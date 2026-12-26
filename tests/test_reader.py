import json
import unittest

from whopays import reader
from whopays.gateway import ServiceError


class FakeGateway:
    def __init__(self, *replies):
        self.replies, self.paths = list(replies), []

    def json(self, provider, path, body, **options):
        self.paths.append(path)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return {"candidates": [{"content": {"parts": [{"text": reply}]}}]}


class Fallback(unittest.TestCase):
    def test_busy_or_garbled_model_falls_through(self):
        gateway = FakeGateway(ServiceError("gemini", 503, "busy"), "not json", json.dumps({"ok": 1}))
        self.assertEqual(reader.ask(gateway, "", "", {}), {"ok": 1})
        self.assertEqual(len(set(gateway.paths)), 3)

    def test_refused_key_is_not_retried(self):
        gateway = FakeGateway(ServiceError("gemini", 403, "denied"))
        with self.assertRaises(ServiceError):
            reader.ask(gateway, "", "", {})

    def test_all_busy_raises(self):
        with self.assertRaises(ServiceError):
            reader.ask(FakeGateway(*[ServiceError("gemini", 503, "busy")] * 3), "", "", {})


class Parsing(unittest.TestCase):
    def test_money_and_days(self):
        self.assertEqual(reader._term({"value": 49.99, "page": 1, "quote": "x"}, True).value, 4999)
        self.assertEqual(reader._term({"value": 1.5, "page": 1, "quote": "x"}).value, -1)

    def test_bad_date_becomes_unknown(self):
        self.assertIsNone(reader._day("last Tuesday"))


if __name__ == "__main__":
    unittest.main()
