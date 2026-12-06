"""King County tax-title and surplus property offered by Real Estate Services.

Source: the county's "Sales" web page, which lists each property as a block
of text: a heading (e.g. "Vacant Land"), "Parcel Number 187140-0205", an
address line, a location line and a price.

The page is plain HTML with no API, so this parser works on the page text and
is deliberately forgiving. If the county redesigns the page, the parser
returns nothing rather than bad data, and run.py records the source as empty.
"""
from __future__ import annotations

import html
import re

from ..net import get_text
from ..schema import Listing, king_parcel, king_assessor_url

SOURCE = "king-tax-title"
PAGE_URL = ("https://cd.kingcounty.gov/en/dept/executive-services/buildings-property/"
            "facilities-management/real-estate-services/sales")

PARCEL_RE = re.compile(r"Parcel\s+Number\s*:?\s*(\d{6}-?\d{4})", re.I)
PRICE_RE = re.compile(r"\$\s?([\d,]{3,})")


def page_text(raw_html: str) -> list[str]:
    """HTML -> list of non-empty text lines."""
    txt = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw_html)
    txt = re.sub(r"(?i)<br\s*/?>|</(p|div|li|h\d|tr|td)>", "\n", txt)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = html.unescape(txt)
    return [re.sub(r"\s+", " ", ln).strip() for ln in txt.splitlines() if ln.strip()]


def parse(raw_html: str) -> list[Listing]:
    lines = page_text(raw_html)
    out: list[Listing] = []
    for i, line in enumerate(lines):
        m = PARCEL_RE.search(line)
        if not m:
            continue
        parcel = king_parcel(m.group(1))
        heading = lines[i - 1] if i > 0 else ""
        after = lines[i + 1:i + 6]
        price = None
        detail: list[str] = []
        for ln in after:
            if PARCEL_RE.search(ln):
                break
            pm = PRICE_RE.search(ln)
            if pm and price is None:
                price = float(pm.group(1).replace(",", ""))
                break
            detail.append(ln)
        address = detail[0] if detail else ""
        location = detail[1] if len(detail) > 1 else ""
        city = ""
        near = re.search(r"near\s+([A-Z][A-Za-z .]+)$", location)
        if near:
            city = near.group(1).strip()
        elif "," in location:            # e.g. "Seattle, 98109"
            city = location.split(",")[0].strip()
        elif "," in address:
            city = address.split(",")[1].strip()
        status = "Pending sale" if "pending" in heading.lower() else "Offered by King County"
        out.append(Listing(
            id=f"{SOURCE}:{parcel}",
            source=SOURCE,
            source_url=king_assessor_url(parcel),
            county="King",
            parcel=parcel,
            deal="taxTitle",
            type="land" if re.search(r"\bland\b", heading, re.I) else "unknown",  # not "Island"
            status=status,
            address=address,
            city=city,
            price=price,
            price_label="list price" if price else "",
            notes=f"{heading}. {location}".strip(". ") + f". Listed on {PAGE_URL}",
        ))
    return out


def collect() -> list[Listing]:
    return parse(get_text(PAGE_URL))
