"""Small HTTP helper: standard library only, polite defaults."""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request

USER_AGENT = "off-market-properties/0.1 (personal research project; once-daily collection)"
TIMEOUT = 30


def get_text(url: str, retries: int = 2, data: dict | None = None) -> str:
    """GET url, or POST data as a form when data is given."""
    last: Exception | None = None
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, data=body, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                charset = resp.headers.get_content_charset() or "utf-8"
                return resp.read().decode(charset, errors="replace")
        except Exception as exc:  # network errors, HTTP errors
            last = exc
            if attempt < retries:
                time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"{'POST' if body else 'GET'} {url} failed: {last}")


def get_bytes(url: str, retries: int = 2, timeout: int = TIMEOUT * 2) -> bytes:
    """GET url as raw bytes (PDF and Word files)."""
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except Exception as exc:
            last = exc
            if attempt < retries:
                time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"GET {url} failed: {last}")


def get_json(url: str, data: dict | None = None):
    return json.loads(get_text(url, data=data))
