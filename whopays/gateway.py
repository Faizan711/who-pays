"""Calls to outside services through the Sprites gateway. No keys live here."""
import json
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

LIST_URL = "http://sprite.internal/v1/gateway/list"


class ServiceError(RuntimeError):
    def __init__(self, service, status, detail):
        super().__init__(f"{service} returned {status}: {detail[:300]}")
        self.service, self.status = service, status


class Gateway:
    def __init__(self, bases=None):
        self._bases = bases

    def base(self, provider):
        if self._bases is None:
            with urllib.request.urlopen(LIST_URL, timeout=20) as reply:
                found = json.load(reply)["connections"]
            self._bases = {c["provider"]: c["gateway_base_url"] for c in found}
        if provider not in self._bases:
            raise ServiceError(provider, 0, "no connector is available to this Sprite")
        return self._bases[provider]

    def call(self, provider, path, body=None, headers=None, method=None, tries=3, timeout=45):
        headers = dict(headers or {})
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
            headers.setdefault("content-type", "application/json")
        request = urllib.request.Request(self.base(provider) + path, body, headers, method=method)
        for attempt in range(tries):
            try:
                with urllib.request.urlopen(request, timeout=timeout) as reply:
                    return reply.read()
            except urllib.error.HTTPError as error:
                detail = error.read().decode(errors="replace")
                if error.code not in (429, 500, 502, 503, 504) or attempt == tries - 1:
                    raise ServiceError(provider, error.code, detail) from None
            except OSError as error:  # URLError and timeouts
                if attempt == tries - 1:
                    raise ServiceError(provider, 0, str(error) or "no reply") from None
            time.sleep(3 * 2 ** attempt)

    def json(self, *args, **kwargs):
        raw = self.call(*args, **kwargs)
        return json.loads(raw) if raw else {}

    # Deepgram
    def transcribe(self, audio, content_type, keyterms=()):
        query = urllib.parse.urlencode(
            [("model", "nova-3"), ("smart_format", "true")] + [("keyterm", k) for k in keyterms])
        heard = self.json("deepgram", f"/v1/listen?{query}", audio, {"content-type": content_type})
        best = heard["results"]["channels"][0]["alternatives"][0]
        return best["transcript"], best.get("confidence", 0.0)

    def speak(self, text):
        return self.call("deepgram", "/v1/speak?model=aura-2-thalia-en", {"text": text})

    # Box
    def save_to_box(self, name, content, folder="0"):
        edge = uuid.uuid4().hex
        attributes = json.dumps({"name": name, "parent": {"id": folder}})
        body = (f'--{edge}\r\nContent-Disposition: form-data; name="attributes"\r\n\r\n{attributes}\r\n'
                f'--{edge}\r\nContent-Disposition: form-data; name="file"; filename="upload"\r\n'
                f'Content-Type: application/octet-stream\r\n\r\n').encode() + content + f"\r\n--{edge}--\r\n".encode()
        sent = self.json("box", "/upload/files/content", body,
                         {"content-type": f"multipart/form-data; boundary={edge}"}, tries=1)
        return sent["entries"][0]["id"]
