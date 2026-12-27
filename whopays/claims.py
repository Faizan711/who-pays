"""Claim letters and saved cases. Letters are filled in by code, not written by
the model, so they can only contain confirmed facts and quotes."""
import fcntl
import json
import re
import secrets
from contextlib import contextmanager
from datetime import date
from pathlib import Path

from .engine import LIKELY, dollars


def _day(text):
    day = date.fromisoformat(text)
    return f"{day:%B} {day.day}, {day.year}"


def _start(text):
    return text[:1].upper() + text[1:]


def letter(case, documents):
    best = next((d for d in case["decisions"] if d["status"] == LIKELY), None)
    if best is None:
        return None
    facts, doc = case["facts"], documents[best["doc"]]
    lines = [f"Claim under: {doc.title}", "", "To whom it may concern,", "",
             "I would like to make a claim for the following incident.", "",
             f"Item: {_start(facts['item'])}", f"What happened: {_start(facts['cause'])}",
             f"Date: {_day(facts['happened'])}"]
    if facts["purchased"]:
        lines.append(f"Bought on: {_day(facts['purchased'])}")
    lines += [f"Cost: {dollars(facts['cost'])}", "", "I believe these terms apply:"]
    lines += [f'- Page {q["page"]}: "{q["text"]}"' for q in best["evidence"]]
    lines += ["", f"By my reading, about {dollars(best['payout'])} is payable. Please confirm the amount.",
              "", "Please tell me if you need anything else.", "", "[Your name]", "[Policy or card reference]"]
    if best["deadline"]:
        lines += ["", "---", f"Note to self: send by {_day(best['deadline'])}."]
    if best["conditions"]:
        lines += ["Check before sending:"] + [f'- Page {q["page"]}: "{q["text"]}"' for q in best["conditions"]]
    return "\n".join(lines) + "\n"


class Cases:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)

    def _path(self, case_id):
        if not re.fullmatch(r"[a-f0-9]{16}", case_id):
            raise KeyError(case_id)
        return self.folder / f"{case_id}.json"

    def ids(self):
        return sorted(p.stem for p in self.folder.glob("*.json"))

    def voice(self, case_id):
        return self._path(case_id).with_suffix(".mp3")

    @contextmanager
    def lock(self):
        """Held by the web page and the daily reminder run while changing a case."""
        with open(self.folder / ".lock", "w") as file:
            fcntl.flock(file, fcntl.LOCK_EX)
            yield

    def save(self, case):
        case.setdefault("id", secrets.token_hex(8))
        path = self._path(case["id"])
        draft = path.with_suffix(".tmp")
        draft.write_text(json.dumps(case, indent=1))
        draft.replace(path)
        return case

    def get(self, case_id):
        try:
            return json.loads(self._path(case_id).read_text())
        except FileNotFoundError:
            raise KeyError(case_id) from None
