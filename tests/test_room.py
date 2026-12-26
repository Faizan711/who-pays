import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from whopays import room
from whopays.pdf import Unreadable


class FakeSealed(BaseHTTPRequestHandler):
    status, body = 200, b""

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.send_response(self.status)
        self.send_header("Content-Length", str(len(self.body)))
        self.end_headers()
        self.wfile.write(self.body)

    def log_message(self, *args):
        pass


class RoomTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.handler = type("Sealed", (FakeSealed,), {})
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), self.handler)
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": .01}, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.wipes, self.broken = 0, False
        self.room = self.new_room()

    def new_room(self):
        return room.Room(self.folder.name, f"http://127.0.0.1:{self.server.server_port}/", self.wipe)

    def wipe(self):
        if self.broken:
            raise OSError("no wipe")
        self.wipes += 1

    def settle(self):
        with self.room.lock:
            pass

    def test_wiped_after_every_file(self):
        self.handler.body = json.dumps({"pages": ["one", "two"]}).encode()
        for count in (1, 2):
            self.assertEqual(self.room.read(b"%PDF-"), ["one", "two"])
            self.settle()
            self.assertEqual(self.wipes, count)
        self.assertFalse(self.room.used.exists())

    def test_wiped_after_bad_files_and_strange_replies(self):
        for status, body in ((422, b"{}"), (500, b"x"), (200, b"not json"), (200, b'{"pages": "text"}'),
                             (200, b'{"pages": [1]}'), (200, b"[]"), (200, b" " * (room.MAX_REPLY + 1))):
            self.handler.status, self.handler.body = status, body
            before = self.wipes
            with self.assertRaises(Unreadable):
                self.room.read(b"%PDF-")
            self.settle()
            self.assertEqual(self.wipes, before + 1)

    def test_nothing_is_opened_until_a_failed_wipe_succeeds(self):
        self.handler.body = json.dumps({"pages": ["one"]}).encode()
        self.broken = True
        self.room.read(b"%PDF-")
        self.settle()
        self.room = self.new_room()  # the page restarted in between
        with self.assertRaises(Unreadable):
            self.room.read(b"%PDF-")
        self.settle()
        self.broken = False
        self.assertEqual(self.room.read(b"%PDF-"), ["one"])
        self.settle()
        self.assertEqual(self.wipes, 2)


if __name__ == "__main__":
    unittest.main()
