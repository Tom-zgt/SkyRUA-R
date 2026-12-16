"""Small dependency-free Chat Completions client. Only the parent holds credentials."""

import http.client
import json
import time
from urllib.parse import urlsplit

from .stream import read_events


class Chat:
    def __init__(self, base_url, key, log):
        self.url = urlsplit(base_url.rstrip("/"))
        if self.url.scheme not in ("http", "https") or not self.url.hostname or self.url.username:
            raise ValueError("Set an HTTP(S) API base, e.g. http://127.0.0.1:8000/v1")
        if (
            self.url.scheme != "https"
            and key
            and self.url.hostname not in ("localhost", "127.0.0.1", "::1")
        ):
            raise ValueError("Use HTTPS for authenticated remote inference")
        if self.url.query or self.url.fragment:
            raise ValueError("Use an API base without query or fragment")
        self.key, self.log = key, log

    def __call__(self, body, left, tag, on_delta):
        started = time.monotonic()
        if left <= 0:
            raise TimeoutError()
        payload = dict(body["payload"], stream=True)
        headers = {"Content-Type": "application/json"}
        if self.key:
            headers["Authorization"] = "Bearer " + self.key
        factory = (
            http.client.HTTPSConnection
            if self.url.scheme == "https"
            else http.client.HTTPConnection
        )
        conn = factory(self.url.hostname, self.url.port, timeout=left)
        meta = {"turn": tag, "model": payload["model"], "start_s": started}
        try:
            conn.request(
                "POST", self.url.path + "/chat/completions", json.dumps(payload).encode(), headers
            )
            res = conn.getresponse()
            meta["status"] = res.status
            if res.status != 200:
                raise RuntimeError(f"Model returned HTTP {res.status}")
            if "text/event-stream" in (res.getheader("Content-Type") or ""):
                reply = read_events(res, started + left, on_delta, meta, started, payload["model"])
            else:
                reply = json.load(res)
            meta["usage"] = reply.get("usage")
            if not reply.get("choices"):
                raise ValueError("No completion choices")
            return reply
        finally:
            meta["end_s"] = time.monotonic()
            meta["elapsed_s"] = round(meta["end_s"] - started, 4)
            with self.log.open("a") as f:
                f.write(json.dumps(meta) + "\n")
            conn.close()
