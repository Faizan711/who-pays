"""The web page and its small JSON API. Standard library only."""
import json
import os
import threading
import time
import secrets
import urllib.parse
from collections import deque
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import agent, claims, drill, pdf, remind, search
from .documents import load_folder
from .gateway import Gateway, ServiceError
from .room import Room
from .shelf import MOST, VISITOR, Shelf

ROOT = Path(__file__).parent.parent
PAGE = Path(__file__).parent / "page.html"
KEYTERMS = ("dropped", "cracked", "stolen", "delayed", "repair")
MAX_AUDIO, MAX_UPLOAD, MAX_JSON, MAX_SAID = 5_000_000, 4_000_000, 20_000, 1500


class Limit:
    """At most `most` uses an hour, so a public page can't drain the free quotas."""

    def __init__(self, most):
        self.most, self.used, self.lock = most, deque(), threading.Lock()

    def take(self):
        with self.lock:
            now = time.monotonic()
            while self.used and now - self.used[0] > 3600:
                self.used.popleft()
            if len(self.used) >= self.most:
                return False
            self.used.append(now)
            return True


class Refused(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class App:
    def __init__(self, gateway, documents, folder, today=date.today, open_pdf=None):
        self.gateway, self.documents, self.today = gateway, documents, today
        self.cases = claims.Cases(Path(folder) / "cases")
        self.shelf, self.shelving = Shelf(Path(folder) / "shelf"), threading.Lock()
        self.open_pdf = open_pdf or Room(folder).read
        self.limits = {"hear": Limit(40), "case": Limit(40), "box": Limit(15), "upload": Limit(20)}

    def use(self, name):
        if not self.limits[name].take():
            raise Refused(429, "The demo is busy. Please try again in a while.")

    def hear(self, audio, kind):
        self.use("hear")
        text, confidence = self.gateway.transcribe(audio, kind, KEYTERMS)
        return {"text": text, "confidence": confidence}

    def library(self, visitor):
        return {**self.documents, **self.shelf.all(visitor)}

    def owned(self, visitor, case_id):
        case = self.cases.get(case_id)
        if case.get("owner") != visitor:
            raise KeyError(case_id)
        return case

    def mine(self, visitor):
        tracked = []
        for case_id in self.cases.ids():
            case = self.cases.get(case_id)
            if case.get("owner") == visitor and case["box_file"]:
                best = next(d for d in case["decisions"] if d["status"] == "likely")
                tracked.append({"id": case_id, "item": case["facts"]["item"], "title": best["title"],
                                "payout": best["payout"], "deadline": best["deadline"],
                                "done": case.get("done", False), "reminder": case.get("reminder")})
        tracked.sort(key=lambda c: (c["done"], c["deadline"] or "9"))
        return {"documents": [{"id": d.id, "title": d.title, "pages": len(d.pages), "yours": d.id not in self.documents}
                              for d in self.library(visitor).values()], "claims": tracked, "room": MOST}

    def upload(self, visitor, name, content):
        self.use("upload")
        try:
            pages = pdf.read_pages(content, self.open_pdf)
        except pdf.Unreadable as error:
            raise Refused(422, str(error)) from None
        with self.shelving:
            if len(self.shelf.all(visitor)) >= MOST:
                raise Refused(409, f"You can add {MOST} documents. Remove one first.")
            document = self.shelf.add(visitor, name, pages)
        try:
            search.store(self.gateway, {document.id: document}, visitor)
        except ServiceError:
            self.shelf.remove(visitor, document.id)
            raise
        return self.mine(visitor)

    def remove(self, visitor, doc_id):
        document = self.shelf.all(visitor)[doc_id]
        search.forget(self.gateway, document, visitor)
        self.shelf.remove(visitor, doc_id)
        return self.mine(visitor)

    def done(self, visitor, case_id):
        with self.cases.lock():
            case = self.owned(visitor, case_id)
            case["done"] = True
            self.cases.save(case)
        return self.mine(visitor)

    def visitors_day(self, sent):
        """The browser's date, since the visitor may be a day ahead or behind."""
        here = self.today()
        try:
            day = date.fromisoformat(sent)
        except (TypeError, ValueError):
            return here
        return day if abs((day - here).days) <= 1 else here

    def investigate(self, visitor, said, today=None):
        today = self.visitors_day(today)
        said = said.strip() if isinstance(said, str) else ""
        if not 5 <= len(said) <= MAX_SAID:
            raise Refused(400, "Tell me what happened in a sentence or two.")
        self.use("case")
        documents = self.library(visitor)
        incident, decisions, conditions, skipped = agent.investigate(
            self.gateway, said, documents, today,
            ("demo", visitor) if len(documents) > len(self.documents) else ("demo",),
            self.shelf.recent(visitor))
        text = lambda day: day.isoformat() if day else None
        quotes = lambda found: [{"page": q.page, "text": q.text} for q in found]
        case = {"owner": visitor, "said": said, "opened": today.isoformat(), "box_file": None, "not_read": skipped,
                "facts": {"item": incident.item, "cause": incident.cause, "happened": text(incident.happened),
                          "purchased": text(incident.purchased), "cost": incident.cost},
                "decisions": [{"doc": d.doc, "title": documents[d.doc].title, "status": d.status,
                               "why": d.why, "payout": d.payout, "deadline": text(d.deadline),
                               "evidence": quotes(d.evidence),
                               "conditions": quotes(q for q in conditions[d.doc] if q not in d.evidence)}
                              for d in decisions]}
        case["letter"] = claims.letter(case, documents)
        return self.cases.save(case)

    def approve(self, visitor, case_id):
        with self.cases.lock():
            case = self.owned(visitor, case_id)
            if not case["letter"]:
                raise Refused(400, "There is no claim to save for this case.")
            if not case["box_file"]:
                self.use("box")
                name = f"claim-{case['opened']}-{case['id']}.txt"
                case["box_file"] = self.gateway.save_to_box(name, case["letter"].encode())
                self.cases.save(case)
        return case


def handler(app):
    class Handler(BaseHTTPRequestHandler):
        def visitor(self):
            """A random id in a cookie. Whoever holds it sees only their own things."""
            if not getattr(self, "who", None):
                sent = [c.strip()[4:] for c in self.headers.get("Cookie", "").split(";") if c.strip().startswith("who=")]
                self.fresh = not (sent and VISITOR.fullmatch(sent[0]))
                self.who = secrets.token_hex(16) if self.fresh else sent[0]
            return self.who

        def handle_one_request(self):
            self.who, self.fresh = None, False
            super().handle_one_request()

        def send(self, status, body, kind="application/json"):
            body = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(status)
            for name, value in (("Content-Type", kind), ("Content-Length", str(len(body))),
                                ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"),
                                ("Content-Security-Policy", "default-src 'self'; script-src 'unsafe-inline'; "
                                 "style-src 'unsafe-inline'; frame-ancestors 'none'")):
                self.send_header(name, value)
            self.send_header("Cache-Control", "no-store")
            if self.fresh:
                self.send_header("Set-Cookie", f"who={self.who}; Path=/; Max-Age=31536000; HttpOnly; Secure; SameSite=Lax")
            self.end_headers()
            self.wfile.write(body)

        def body(self, most):
            try:
                size = int(self.headers.get("Content-Length", ""))
            except ValueError:
                raise Refused(411, "Missing length.") from None
            if not 0 < size <= most:
                self.close_connection = True
                raise Refused(413, "That is too large.")
            return self.rfile.read(size)

        def answer(self, work, kind="application/json"):
            try:
                self.send(200, work(), kind)
            except Refused as error:
                self.send(error.status, {"error": str(error)})
            except KeyError:
                self.send(404, {"error": "Not found."})
            except ServiceError as error:
                print("service error:", error, flush=True)
                self.send(502, {"error": f"{error.service.title()} isn't answering right now. Please try again."})

        def do_GET(self):
            path = self.path.split("?")[0]
            who = self.visitor()
            if path == "/api/mine":
                self.answer(lambda: app.mine(who))
            elif path == "/api/drill":
                self.answer(lambda: drill.run(app.documents))
            elif path.startswith("/api/calendar/"):
                self.answer(lambda: remind.calendar(app.owned(who, path[14:].removesuffix(".ics"))).encode(),
                            "text/calendar; charset=utf-8")
            elif path.startswith("/api/voice/"):
                def voice():
                    note = app.cases.voice(app.owned(who, path[11:])["id"])
                    if not note.exists():
                        raise KeyError(path)
                    return note.read_bytes()
                self.answer(voice, "audio/mpeg")
            elif path == "/":
                self.send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            elif path.startswith("/api/documents/"):
                self.answer(lambda: {"title": app.library(who)[path[15:]].title,
                                     "pages": app.library(who)[path[15:]].pages})
            else:
                self.send(404, {"error": "Not found."})

        def do_POST(self):
            who = self.visitor()

            def work():
                if self.path == "/api/documents":
                    # A custom header can't be sent from another website without permission.
                    if "X-Name" not in self.headers:
                        raise Refused(400, "Please send a file name.")
                    return app.upload(who, urllib.parse.unquote(self.headers["X-Name"]), self.body(MAX_UPLOAD))
                if self.path == "/api/hear":
                    kind = self.headers.get("Content-Type", "")
                    if not kind.startswith("audio/"):
                        raise Refused(415, "Please send audio.")
                    return app.hear(self.body(MAX_AUDIO), kind)
                # Requiring JSON stops other websites from posting here with a plain form.
                if not self.headers.get("Content-Type", "").startswith("application/json"):
                    raise Refused(415, "Please send JSON.")
                try:
                    sent = json.loads(self.body(MAX_JSON))
                    first = sent["said" if self.path == "/api/cases" else "id"]
                except (ValueError, KeyError, TypeError):
                    raise Refused(400, "I couldn't read that.") from None
                if self.path == "/api/cases":
                    return app.investigate(who, first, sent.get("today"))
                if self.path == "/api/approve":
                    return app.approve(who, str(first))
                if self.path == "/api/done":
                    return app.done(who, str(first))
                if self.path == "/api/remove":
                    return app.remove(who, str(first))
                raise KeyError(self.path)
            self.answer(work)

        def log_message(self, *args):
            pass  # requests can contain personal details

    return Handler


def main():
    app = App(Gateway(), load_folder(ROOT / "samples"), ROOT / "data")
    ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", 8080))), handler(app)).serve_forever()


if __name__ == "__main__":
    main()
