import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import date
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote

from tests.test_engine import CARD, CRACK, DOCS, HOME, TODAY, WARRANTY
from whopays import engine, pdf, remind, web


class FakeBox:
    def __init__(self):
        self.saved, self.stored, self.forgotten = [], [], []

    def save_to_box(self, name, content):
        self.saved.append((name, content.decode()))
        return "file1"

    def call(self, provider, path, body=None, *args, **options):
        self.stored.append(body)

    def json(self, provider, path, body=None, *args, **options):
        self.forgotten.append(body)

    def speak(self, text):
        return b"mp3"


def found(*proposals):
    decisions = engine.who_pays(CRACK, proposals, DOCS, TODAY)
    return CRACK, decisions, {d.doc: [] for d in decisions}, []


class Web(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.box = FakeBox()
        self.app = web.App(self.box, DOCS, Path(self.folder.name), lambda: TODAY, pdf.parse)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), web.handler(self.app))
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": .01}, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.folder.cleanup()

    def call(self, path, body=None, kind="application/json", who="a" * 32, **more):
        data = None if body is None else body if isinstance(body, bytes) else json.dumps(body).encode()
        request = urllib.request.Request(f"http://127.0.0.1:{self.server.server_port}{path}", data,
                                         {"Content-Type": kind, "Cookie": f"who={who}", **more})
        try:
            with urllib.request.urlopen(request) as reply:
                raw = reply.read()
                return reply.status, json.loads(raw) if reply.headers["Content-Type"] == "application/json" else raw
        except urllib.error.HTTPError as error:
            with error:
                return error.code, json.loads(error.read())

    def open_case(self, *proposals):
        with patch.object(web.agent, "investigate", return_value=found(*proposals)):
            return self.call("/api/cases", {"said": "I dropped my phone"})[1]

    def test_claim_is_saved_only_after_approval_and_only_once(self):
        case = self.open_case(WARRANTY, HOME, CARD)
        self.assertIn("about $240 is payable", case["letter"])
        self.assertIn("send by February 23, 2027", case["letter"])
        self.assertIn("Item: Phone\nWhat happened: Dropped\nDate: December 25, 2026", case["letter"])
        self.assertEqual(self.box.saved, [])
        for _ in range(2):
            self.assertEqual(self.call("/api/approve", {"id": case["id"]})[0], 200)
        self.assertEqual(len(self.box.saved), 1)

    def upload(self, content, name="My plan.pdf", who="a" * 32):
        return self.call("/api/documents", content, "application/octet-stream", who, **{"X-Name": quote(name)})

    def test_visitors_cannot_see_each_other(self):
        other = "b" * 32
        case = self.open_case(CARD)["id"]
        status, mine = self.upload(b"2.1 We cover theft of headphones, up to $350 per claim.", "plan.txt")
        self.assertEqual(status, 200)
        doc = mine["documents"][-1]["id"]
        self.assertEqual(self.call("/api/approve", {"id": case}, who=other)[0], 404)
        self.assertEqual(self.call("/api/approve", {"id": case})[0], 200)
        for path in (f"/api/documents/{doc}", f"/api/calendar/{case}.ics", f"/api/voice/{case}"):
            self.assertEqual(self.call(path, who=other)[0], 404, path)
        self.assertEqual(self.call("/api/remove", {"id": doc}, who=other)[0], 404)
        self.assertEqual(self.call("/api/done", {"id": case}, who=other)[0], 404)
        theirs = self.call("/api/mine", who=other)[1]
        self.assertEqual((len(theirs["documents"]), theirs["claims"]), (4, []))
        self.assertEqual(self.call(f"/api/documents/{doc}")[0], 200)

    def test_new_visitor_gets_a_private_cookie(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.server.server_port}/") as reply:
            cookie = reply.headers["Set-Cookie"]
        self.assertRegex(cookie, r"^who=[a-f0-9]{32};.*HttpOnly; Secure; SameSite=Lax$")

    def test_upload_limits_and_removal(self):
        self.assertEqual(self.upload(b"\xff\xfe\x00binary" * 20)[0], 422)
        self.assertEqual(self.upload(b"%PDF-1.4 not really a pdf")[0], 422)
        self.assertEqual(self.upload(b"tiny", "a.txt")[0], 422)
        for n in range(3):
            status, mine = self.upload(b"1.1 This plan covers accidental damage to phones.", "../<b>Plan</b>.txt")
            self.assertEqual(status, 200)
        self.assertNotIn("<", mine["documents"][-1]["title"])
        self.assertEqual(self.upload(b"1.1 This plan covers accidental damage to phones.", "x.txt")[0], 409)
        doc = mine["documents"][-1]["id"]
        self.assertEqual(len(self.call("/api/remove", {"id": doc})[1]["documents"]), 6)
        self.assertEqual(self.box.forgotten[0]["namespace"], "a" * 32)
        self.assertEqual(self.call("/api/remove", {"id": "harbor-card-benefits"})[0], 404)

    def test_tracking_reminders_and_done(self):
        case = self.open_case(CARD)["id"]
        cases = self.app.cases
        self.assertEqual(remind.run(cases, self.box, date(2027, 2, 22)), 0)  # not approved yet
        self.call("/api/approve", {"id": case})
        self.assertEqual(remind.run(cases, self.box, date(2027, 2, 8)), 0)   # 15 days left
        self.assertEqual(remind.run(cases, self.box, date(2027, 2, 9)), 1)   # 14
        self.assertEqual(remind.run(cases, self.box, date(2027, 2, 10)), 0)  # no repeats
        self.assertEqual(remind.run(cases, self.box, date(2027, 2, 21)), 1)  # missed days: caught up once
        self.assertIn("due in 2 days, on February 23", self.call("/api/mine")[1]["claims"][0]["reminder"]["text"])
        self.assertEqual(self.call(f"/api/voice/{case}")[1], b"mp3")
        self.assertTrue(self.call("/api/done", {"id": case})[1]["claims"][0]["done"])
        self.assertEqual(remind.run(cases, self.box, date(2027, 2, 23)), 0)

    def test_no_reminder_after_the_deadline(self):
        case = self.open_case(CARD)["id"]
        self.call("/api/approve", {"id": case})
        self.assertEqual(remind.run(self.app.cases, self.box, date(2027, 2, 24)), 0)

    def test_calendar_file(self):
        case = self.open_case(CARD)["id"]
        text = self.call(f"/api/calendar/{case}.ics")[1].decode()
        self.assertIn("DTSTART;VALUE=DATE:20270223\r\n", text)
        self.assertEqual(text.count("BEGIN:VALARM"), 3)
        self.assertLessEqual(max(len(line.encode()) for line in text.split("\r\n")), 75)

    def test_visitors_own_date(self):
        self.assertEqual(self.app.visitors_day("2026-12-27"), date(2026, 12, 27))
        for wrong in ("2027-06-01", "soon", None, 5):
            self.assertEqual(self.app.visitors_day(wrong), TODAY)

    def test_no_letter_when_nobody_pays(self):
        case = self.open_case(WARRANTY, HOME)
        self.assertIsNone(case["letter"])
        self.assertEqual(self.call("/api/approve", {"id": case["id"]})[0], 400)

    def test_bad_requests(self):
        self.assertEqual(self.call("/api/approve", {"id": "../../etc/passwd"})[0], 404)
        self.assertEqual(self.call("/api/approve", {"id": "0" * 16})[0], 404)
        self.assertEqual(self.call("/api/cases", {"said": ""})[0], 400)
        self.assertEqual(self.call("/api/cases", {"said": 7})[0], 400)
        self.assertEqual(self.call("/api/cases", b"[1]")[0], 400)
        self.assertEqual(self.call("/api/cases", {"said": "I dropped it"}, "text/plain")[0], 415)
        self.assertEqual(self.call("/api/hear", b"x", "text/plain")[0], 415)
        self.assertEqual(self.call("/api/documents/nope")[0], 404)

    def test_hourly_limit(self):
        self.app.limits["case"] = web.Limit(1)
        self.open_case(CARD)
        self.assertEqual(self.call("/api/cases", {"said": "I dropped my phone"})[0], 429)

    def test_drill(self):
        self.assertEqual(sum(not r["accepted"] for r in self.call("/api/drill")[1]), 4)

    def test_page_and_documents_load(self):
        self.assertIn(b"Who Pays?", self.call("/")[1])
        self.assertEqual(len(self.call("/api/documents/harbor-card-benefits")[1]["pages"]), 4)


if __name__ == "__main__":
    unittest.main()
