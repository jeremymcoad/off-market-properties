"""Small HTTP helper: standard library only, polite defaults."""
from __future__ import annotations

import json
import time
import urllib.request

USER_AGENT = "off-market-properties/0.1 (personal research project; once-daily collection)"
TIMEOUT = 30


def get_text(url: str, retries: int = 2) -> str:
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                charset = resp.headers.get_content_charset() or "utf-8"
                return resp.read().decode(charset, errors="replace")
        except Exception as exc:  # network errors, HTTP errors
            last = exc
            if attempt < retries:
                time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"GET {url} failed: {last}")


def get_json(url: str):
    return json.loads(get_text(url))
