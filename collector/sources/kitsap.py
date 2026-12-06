"""Kitsap County tax-title inventory.

Parcels the county took at past tax foreclosures. The Treasurer sells them
by application, with the Board of Commissioners' approval. The inventory is
a one-page PDF linked from the Treasurer's foreclosure page: parcel number,
levy code, location, city, acres, date of foreclosure and recording number.
Rows with no acreage (lake beds and road ends) are left out.
"""
from __future__ import annotations

import re
from datetime import datetime

from ..docs import fetch_text, links
from ..net import get_text
from ..schema import Listing

SOURCE = "kitsap-tax-title"
PAGE = "https://www.kitsap.gov/treasurer/Pages/Foreclosure.aspx"
INVENTORY = "https://www.kitsap.gov/treasurer/Documents/Tax_Title_Inventory.pdf"
APPLICATION = "https://www.kitsap.gov/treasurer/Documents/Tax_Title_Instructions_Application.pdf"
ROW = re.compile(r"^\s*(\d{6}-\d-\d{3}-\d{4}|\d{4}-\d{3}-\d{3}-\d{4})\s+(\d{4})\s+(.+?)\s{2,}(\S.*?)\s{2,}"
                 r"([\d.]+)(?:\s+(\d{1,2}/\d{1,2}/\d{4}))?")


def _title(s: str) -> str:
    return " ".join(w if re.search(r"\d", w) or w in ("N", "S", "E", "W", "NE", "NW", "SE", "SW")
                    else w.capitalize() for w in s.split())


def inventory_link(page_html: str, base: str = PAGE) -> str:
    for label, url in links(page_html, base):
        if "tax title inventory" in label.lower():
            return url
    return INVENTORY


def parse(text: str, list_url: str = INVENTORY) -> list[Listing]:
    u = re.search(r"Updated\s+(\d{1,2}/\d{1,2}/\d{4})", text)
    updated = datetime.strptime(u.group(1), "%m/%d/%Y").date().isoformat() if u else None
    out: dict[str, Listing] = {}
    for line in text.splitlines():
        m = ROW.match(line)
        if not m or not float(m.group(5)):
            continue
        parcel, situs, city, acres, took = m.group(1), m.group(3).strip(), m.group(4).strip(), m.group(5), m.group(6)
        out[parcel] = Listing(
            id=f"{SOURCE}:{parcel}",
            source=SOURCE,
            source_url=list_url,
            county="Kitsap",
            parcel=parcel,
            deal="taxTitle",
            type="land",
            status="Owned by Kitsap County; sold by application, with the Board of Commissioners' approval.",
            address=_title(situs),   # a street or crossing when there is no house number
            city="" if city.upper() == "KITSAP" else _title(city),
            acres=float(acres),
            list_date=updated,
            notes=(f"On the Kitsap County Treasurer's tax-title inventory ({list_url}"
                   + (f", updated {updated}" if updated else "") + f"). Location: {_title(situs)}."
                   + (f" Taken by the county {took}." if took else "")
                   + f" Application: {APPLICATION}"),
        )
    return sorted(out.values(), key=lambda l: l.parcel)


def collect() -> list[Listing]:
    url = inventory_link(get_text(PAGE))
    return parse(fetch_text(url), url)
