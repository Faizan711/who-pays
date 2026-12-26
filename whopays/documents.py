"""Turn a policy document into numbered clauses that remember their page."""
import re
from dataclasses import dataclass
from pathlib import Path

PAGE_BREAK = "\f"
CLAUSE_START = re.compile(r"^(\d+(?:\.\d+)+)\s+", re.M)


@dataclass(frozen=True)
class Clause:
    doc: str
    page: int
    section: str
    text: str

    @property
    def id(self):
        return f"{self.doc}:p{self.page}:{self.section}"


@dataclass(frozen=True)
class Document:
    id: str
    title: str
    pages: tuple

    def clauses(self):
        found = []
        for number, page in enumerate(self.pages, 1):
            starts = list(CLAUSE_START.finditer(page))
            if not starts:
                if page.strip():
                    found.append(Clause(self.id, number, "page", page.strip()))
                continue
            intro = page[: starts[0].start()].strip()
            if intro:
                found.append(Clause(self.id, number, "intro", intro))
            for i, start in enumerate(starts):
                end = starts[i + 1].start() if i + 1 < len(starts) else len(page)
                found.append(Clause(self.id, number, start[1], page[start.end():end].strip()))
        return found


def from_text(doc_id, text):
    pages = tuple(p.strip() for p in text.split(PAGE_BREAK))
    title = next((line.strip() for line in text.splitlines() if line.strip()), doc_id)
    return Document(doc_id, title, pages)


def load_folder(folder):
    return {p.stem: from_text(p.stem, p.read_text(encoding="utf-8"))
            for p in sorted(Path(folder).glob("*.txt"))}
