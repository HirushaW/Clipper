"""Tiny HTTP helpers (stdlib only) shared by the autopilot modules."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

UA = "clutchclipz-autopilot/1.0"


class ApiError(RuntimeError):
    pass


def env(name: str, default: str | None = None) -> str:
    value = os.environ.get(name, default)
    if not value:
        raise ApiError(f"{name} is not set")
    return value


def request(url: str, *, data: bytes | None = None, headers: dict | None = None, method: str | None = None,
            timeout: int = 120, retries: int = 3, raw: bool = False):
    """Return parsed JSON (or bytes when raw). Retries 5xx and network blips with a short backoff."""
    last = None
    for attempt in range(retries):
        req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, **(headers or {})}, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read()
                if raw:
                    return body, dict(resp.headers)
                return json.loads(body.decode("utf-8", "replace")) if body.strip() else {}
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:500]
            last = ApiError(f"HTTP {exc.code} from {urllib.parse.urlparse(url).netloc}: {detail}")
            if exc.code < 500 and exc.code != 429:
                raise last from None
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            last = ApiError(f"network error: {exc}")
        time.sleep(2 ** attempt * 2)
    raise last


def form(url: str, fields: dict, headers: dict | None = None, method: str = "POST"):
    return request(url, data=urllib.parse.urlencode(fields).encode(), method=method,
                   headers={"Content-Type": "application/x-www-form-urlencoded", **(headers or {})})
