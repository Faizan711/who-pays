"""Get the text out of an uploaded file.

PDFs are untrusted. They are opened only on the sealed Sprite, in a separate
process with an empty environment and limits on time and memory.
"""
import io
import json
import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

MAX_PAGES, MAX_CHARS, MEMORY = 60, 100_000, 512 * 1024 * 1024


class Unreadable(Exception):
    pass


def tidy(page):
    page = unicodedata.normalize("NFKC", page).replace("\x00", "")
    page = re.sub(r"(?<=[a-z])-\n(?=[a-z])", "", page)  # words split across lines
    return re.sub(r"[ \t]+", " ", page).strip()


def parse(content):
    """Used on the sealed Sprite. Returns the text of each page."""
    try:
        done = subprocess.run([sys.executable, "-m", "whopays.pdf"], input=content, capture_output=True,
                              timeout=25, cwd=Path(__file__).parent.parent,
                              env={"PYTHONPATH": os.environ.get("PYTHONPATH", "")})
        pages = json.loads(done.stdout)
    except (subprocess.TimeoutExpired, ValueError):
        raise Unreadable("I couldn't read that PDF.") from None
    if isinstance(pages, int):
        raise Unreadable(f"That PDF has {pages} pages. The limit is {MAX_PAGES}.")
    return pages


def read_pages(content, open_pdf):
    """`open_pdf` turns PDF bytes into pages somewhere safe; see room.py."""
    if content.startswith(b"%PDF-"):
        pages = open_pdf(content)
    else:
        try:
            pages = content.decode("utf-8").split("\f")
        except UnicodeDecodeError:
            raise Unreadable("Please upload a PDF or a plain text file.") from None
    pages = [tidy(p) for p in pages]
    size = sum(map(len, pages))
    if size < 40:
        raise Unreadable("I found no text in that file. Scanned pages aren't supported yet.")
    if size > MAX_CHARS or len(pages) > MAX_PAGES:
        raise Unreadable("That document is too long for this demo.")
    return pages


def _child():
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))
    resource.setrlimit(resource.RLIMIT_CPU, (20, 20))
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(sys.stdin.buffer.read()))
    count = len(reader.pages)
    print(json.dumps(count if count > MAX_PAGES else [p.extract_text() or "" for p in reader.pages]))


if __name__ == "__main__":
    _child()
