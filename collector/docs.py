"""Turn county PDF and Word files into text, and pull links out of web pages."""
from __future__ import annotations

import html
import io
import re
import shutil
import subprocess
import tempfile
import urllib.parse
import zipfile

from .net import get_bytes


def pdf_text(data: bytes) -> str:
    """PDF bytes -> text, keeping the page layout (needs poppler's pdftotext)."""
    if not shutil.which("pdftotext"):
        raise RuntimeError("pdftotext not installed (apt-get install poppler-utils)")
    with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
        f.write(data)
        f.flush()
        return subprocess.run(["pdftotext", "-layout", f.name, "-"], check=True,
                              capture_output=True, text=True, timeout=120).stdout


def docx_text(data: bytes) -> str:
    """Word (.docx) bytes -> text, one paragraph per line."""
    xml = zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml").decode("utf-8")
    paras = re.findall(r"(?s)<w:p[ >].*?</w:p>", xml)
    return "\n".join(html.unescape("".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", p))) for p in paras)


def fetch_text(url: str) -> str:
    """Download a PDF or Word file and return its text."""
    data = get_bytes(url)
    if data[:4] == b"%PDF":
        return pdf_text(data)
    if data[:2] == b"PK":
        return docx_text(data)
    raise RuntimeError(f"{url} is neither a PDF nor a Word file")


def links(page_html: str, base: str) -> list[tuple[str, str]]:
    """[(link text, absolute url)] for every <a href> on a page."""
    out = []
    for m in re.finditer(r'(?is)<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>', page_html):
        text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", m.group(2)))).strip()
        out.append((text, urllib.parse.urljoin(base, html.unescape(m.group(1)))))
    return out


def page_text(page_html: str) -> str:
    """Web page -> its visible text on one line."""
    t = re.sub(r"(?is)<(script|style).*?</\1>", " ", page_html)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t))).strip()
