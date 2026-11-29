"""HTTP to the Flagsmith admin API (imperative shell). Stdlib only.

Invariant I1: a read-only client (what `diff` and `plan` get) cannot send a non-GET request.
Invariant I7: the API key lives only in the Authorization header; it never appears in
errors, return values or logs.
"""

import http.client
import json
import urllib.error
import urllib.request
from collections.abc import Callable
from urllib.parse import urlsplit

from . import __version__


class ApiError(Exception):
    def __init__(self, method: str, path: str, status: int, body: str):
        super().__init__(f"{method} {path} -> HTTP {status}: {body[:300]}")
        self.status = status


class Client:
    def __init__(self, base_url: str, api_key: str, *, read_only: bool = True,
                 opener: Callable = urllib.request.urlopen):
        self.base_url = base_url.rstrip("/")
        self._key = api_key
        self.read_only = read_only
        self._open = opener

    def get(self, path: str):
        return self._send("GET", path)

    def get_all(self, path: str) -> list:
        """GET a list endpoint, following DRF `next` links; plain lists pass through."""
        out, page = [], self.get(path)
        while isinstance(page, dict) and "results" in page:
            out += page["results"]
            if not page.get("next"):
                return out
            # Path + query only: behind a TLS proxy DRF may build `http://` links; never follow another host.
            nxt = urlsplit(page["next"])
            page = self.get(nxt.path.removeprefix(urlsplit(self.base_url).path) + (f"?{nxt.query}" if nxt.query else ""))
        return out + list(page or [])

    def write(self, method: str, path: str, body=None):
        if self.read_only:
            raise PermissionError(f"read-only client refused {method} {path}")
        return self._send(method, path, body)

    def _send(self, method: str, path: str, body=None):
        req = urllib.request.Request(
            self.base_url + path, method=method,
            data=json.dumps(body).encode() if body is not None else None,
            # An explicit User-Agent: some firewalls block urllib's default "Python-urllib/3.x".
            headers={"Authorization": f"Api-Key {self._key}", "Content-Type": "application/json",
                     "Accept": "application/json", "User-Agent": f"driftsmith/{__version__}"},
        )
        try:
            with self._open(req, timeout=30) as r:
                raw = r.read()
        except urllib.error.HTTPError as e:
            raise ApiError(method, path, e.code, e.read().decode(errors="replace")) from None
        except urllib.error.URLError as e:
            raise ApiError(method, path, 0, f"cannot reach {self.base_url}: {e.reason}") from None
        except (OSError, http.client.HTTPException) as e:  # e.g. a timeout waiting for the response
            raise ApiError(method, path, 0, f"no complete response from {self.base_url}: {type(e).__name__}") from None
        return json.loads(raw) if raw else None
