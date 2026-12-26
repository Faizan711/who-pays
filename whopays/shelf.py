"""Each visitor's own uploaded documents, kept apart from everyone else's."""
import json
import re
import secrets
import time
from pathlib import Path

from .documents import Document

MOST = 3
VISITOR = re.compile(r"[a-f0-9]{32}")
UPLOAD = re.compile(r"up-[a-f0-9]{12}")


class Shelf:
    def __init__(self, folder):
        self.folder = Path(folder)

    def _home(self, visitor):
        if not VISITOR.fullmatch(visitor):
            raise KeyError(visitor)
        return self.folder / visitor

    def all(self, visitor):
        found = {}
        for path in sorted(self._home(visitor).glob("up-*.json"), key=lambda p: p.stat().st_mtime):
            raw = json.loads(path.read_text())
            found[path.stem] = Document(path.stem, raw["title"], tuple(raw["pages"]))
        return found

    def recent(self, visitor, seconds=120):
        """Just-added documents, which search may not return yet."""
        return [p.stem for p in self._home(visitor).glob("up-*.json")
                if time.time() - p.stat().st_mtime < seconds]

    def add(self, visitor, name, pages):
        title = re.sub(r"\.(pdf|txt)$", "", re.sub(r"[^\w .,&()'-]", " ", name), flags=re.I)
        title = re.sub(r"[\s_]+", " ", title).strip()[:80] or "Uploaded document"
        doc = Document("up-" + secrets.token_hex(6), title, tuple(pages))
        home = self._home(visitor)
        home.mkdir(parents=True, exist_ok=True)
        (home / f"{doc.id}.json").write_text(json.dumps({"title": title, "pages": pages}))
        return doc

    def remove(self, visitor, doc_id):
        if not UPLOAD.fullmatch(doc_id):
            raise KeyError(doc_id)
        try:
            (self._home(visitor) / f"{doc_id}.json").unlink()
        except FileNotFoundError:
            raise KeyError(doc_id) from None
