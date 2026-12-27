import json
import threading
import time
import unittest
from unittest import mock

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

    def test_hanging_model_is_overtaken(self):
        release, paths = threading.Event(), []
        self.addCleanup(release.set)

        class Hanging:
            def json(self, provider, path, body, **options):
                paths.append(path)
                if len(paths) == 1:
                    release.wait(10)
                return {"candidates": [{"content": {"parts": [{"text": json.dumps({"call": len(paths)})}]}}]}

        started = time.monotonic()
        with mock.patch.object(reader, "HEDGE", 0.05):
            self.assertEqual(reader.ask(Hanging(), "", "", {}), {"call": 2})
        self.assertLess(time.monotonic() - started, 5)
        self.assertEqual(len(paths), 2)

    def test_quick_answer_uses_one_model(self):
        gateway = FakeGateway(json.dumps({"ok": 1}))
        reader.ask(gateway, "", "", {})
        self.assertEqual(len(gateway.paths), 1)

    def test_all_hanging_gives_up(self):
        release = threading.Event()
        self.addCleanup(release.set)

        class Hanging:
            def json(self, *args, **options):
                release.wait(10)
                raise ServiceError("gemini", 0, "timed out")

        with mock.patch.object(reader, "HEDGE", 0.02), mock.patch.object(reader, "GIVE_UP", 0.2):
            with self.assertRaises(ServiceError):
                reader.ask(Hanging(), "", "", {})


class Parsing(unittest.TestCase):
    def test_money_and_days(self):
        self.assertEqual(reader._term({"value": 49.99, "page": 1, "quote": "x"}, True).value, 4999)
        self.assertEqual(reader._term({"value": 1.5, "page": 1, "quote": "x"}).value, -1)

    def test_bad_date_becomes_unknown(self):
        self.assertIsNone(reader._day("last Tuesday"))


if __name__ == "__main__":
    unittest.main()
