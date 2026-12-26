"""Runs on the sealed Sprite: a PDF comes in, page text goes out.

This Sprite has no connectors and no internet access. Its disk is rebuilt from
a clean copy after every file, so whatever a bad PDF does here is thrown away.
"""
import json
from http.server import BaseHTTPRequestHandler, HTTPServer

from . import pdf

MAX_PDF = 4_000_000


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        size = int(self.headers.get("Content-Length", 0))
        if not 0 < size <= MAX_PDF:
            return self.reply(413, {"error": "That file is too large."})
        try:
            self.reply(200, {"pages": pdf.parse(self.rfile.read(size))})
        except pdf.Unreadable as error:
            self.reply(422, {"error": str(error)})

    def reply(self, status, body):
        body = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    HTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
