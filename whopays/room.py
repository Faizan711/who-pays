"""Runs on the main Sprite: sends PDFs to the sealed one and wipes it afterwards.

There is no fallback. If the sealed Sprite can't be used, the PDF isn't opened.
"""
import json
import subprocess
import threading
import urllib.error
import urllib.request
from pathlib import Path

from .pdf import Unreadable

SPRITE = "pdf-room"
URL = f"http://read--{SPRITE}.sprite.internal/"
MAX_REPLY = 2_000_000
UNAVAILABLE = "The PDF reader isn't available right now. Please try again in a minute, or add a text file."


def wipe():
    """A cold stop throws the disk away. The next file starts a clean one."""
    subprocess.run(["sprite-env", "sprite", "stop", SPRITE, "--cold"], check=True, capture_output=True, timeout=40)


class Room:
    def __init__(self, folder, url=URL, wipe=wipe):
        self.used = Path(folder) / "pdf-room-used"  # on disk, so a restart can't forget a wipe
        self.url, self.wipe, self.lock = url, wipe, threading.Lock()

    def _clean(self):
        if self.used.exists():
            self.wipe()
            self.used.unlink()

    def _clean_later(self):
        try:
            self._clean()
        except (OSError, subprocess.SubprocessError) as error:
            print("wipe will be retried before the next file:", error, flush=True)
        finally:
            self.lock.release()

    def read(self, content):
        if not self.lock.acquire(timeout=45):
            raise Unreadable(UNAVAILABLE)
        try:
            self._clean()
            self.used.touch()
            pages = self._send(content)
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
            raise Unreadable(UNAVAILABLE) from None
        finally:
            # The visitor doesn't wait for this, but the next PDF does.
            threading.Thread(target=self._clean_later).start()
        return pages

    def _send(self, content):
        request = urllib.request.Request(self.url, content, {"Content-Type": "application/pdf"})
        try:
            with urllib.request.urlopen(request, timeout=60) as reply:
                raw = reply.read(MAX_REPLY + 1)
        except urllib.error.HTTPError as error:
            with error:
                if error.code != 422:
                    raise ValueError("unexpected reply") from None
            raise Unreadable("I couldn't read that PDF. It may be damaged, too long or password-protected.") from None
        # The sealed Sprite may have been taken over, so its reply is checked too.
        pages = json.loads(raw)["pages"] if len(raw) <= MAX_REPLY else None
        if not isinstance(pages, list) or not all(isinstance(p, str) for p in pages):
            raise ValueError("unexpected reply")
        return pages
