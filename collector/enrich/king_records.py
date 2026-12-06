"""Read each King County parcel's assessor page once, and check its deeds.

The assessor's eRealProperty page for a parcel has a Sales History table:
every recorded deed, with its date, seller, buyer and instrument. That is
how we can tell what happened to a parcel after it went on a sale list:

- A deed from the King County Treasury ("King County Finance & Business
  Operations" or "... Finance and Treasury") recorded after the auction is a
  tax deed. If the buyer is King County, nobody bid and the county took the
  parcel; otherwise it sold at the auction.
- Any other deed recorded after the parcel went on the list means the owner
  sold it, which pays off the taxes and takes it out of the foreclosure.

Only dates, the instrument, the recording number and whether the buyer was
the county are kept. Buyer and seller names are not stored.

The pages fetched here are also used by king_images for building photos, so
each page is downloaded once per run.
"""
from __future__ import annotations

import html
import re
import time
from datetime import date, datetime

from ..net import get_text
from ..schema import king_assessor_url

STEP = "king-deeds"
PAGE_DELAY = 0.5   # seconds between assessor page downloads
TREASURY = re.compile(r"KING\s+COUNTY.*(FINANCE|TREASUR)", re.I)
COUNTY = re.compile(r"\bKING\s+COUNTY\b", re.I)
RECORDER = "https://recordsearch.kingcounty.gov/Landmarkweb/Document/GetTifDocumentByCFN/?cfn={n}"


def fetch_pages(records: list[dict], fetch=get_text, delay: float = PAGE_DELAY) -> dict[str, str | None]:
    """{parcel: page html, or None if it could not be read} for King parcels."""
    pages: dict[str, str | None] = {}
    for r in records:
        p = r.get("parcel")
        if r.get("county") != "King" or not p or p in pages:
            continue
        try:
            pages[p] = fetch(king_assessor_url(p))
        except Exception:
            pages[p] = None
        if delay:
            time.sleep(delay)
    return pages


def _cells(row: str) -> list[str]:
    return [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", c))).strip()
            for c in re.findall(r"(?is)<td[^>]*>(.*?)</td>", row)]


def parse_sales(page_html: str) -> list[dict]:
    """Sales History table -> [{date, recording, instrument, seller, buyer}], newest first."""
    m = re.search(r'(?is)id="cphContent_GridViewSales".*?</table>', page_html)
    if not m:
        return []
    out = []
    for row in re.findall(r'(?is)<tr class="GridView(?:Row|AlternatingRow)Style">(.*?)</tr>', m.group(0)):
        c = _cells(row)
        if len(c) < 7:
            continue
        try:
            d = datetime.strptime(c[2], "%m/%d/%Y").date()
        except ValueError:
            continue
        out.append({"date": d.isoformat(), "recording": c[1], "instrument": c[6],
                    "seller": c[4], "buyer": c[5]})
    return sorted(out, key=lambda s: s["date"], reverse=True)


def transfer_since(sales: list[dict], since: str | None) -> dict | None:
    """The deed that took the parcel off the list, if any, recorded on or after `since`.

    Returns {"kind": "tax_deed_buyer" | "tax_deed_county" | "owner_sale",
             "date", "instrument", "recording_url"}. Names are dropped.
    """
    if not since:
        return None
    later = [s for s in sales if s["date"] >= since]
    if not later:
        return None
    tax = [s for s in later if TREASURY.search(s["seller"])]
    s = tax[0] if tax else later[0]
    kind = ("tax_deed_county" if COUNTY.search(s["buyer"]) else "tax_deed_buyer") if tax else "owner_sale"
    return {"kind": kind, "date": s["date"], "instrument": s["instrument"],
            "recording_url": RECORDER.format(n=s["recording"]) if s["recording"].isdigit() else ""}


def run(records: list[dict], pages: dict[str, str | None], previous: list[dict] | None = None) -> dict:
    """Set `transfer` on foreclosure listings from their assessor pages."""
    prev = {r["id"]: r for r in previous or []}
    checked = failed = 0
    found: dict[str, int] = {}
    for r in records:
        if r.get("county") != "King" or r.get("deal") != "taxAuction":
            continue
        page = pages.get(r.get("parcel", ""))
        if page is None:                         # couldn't read it: keep what we knew
            failed += 1
            r["transfer"] = prev.get(r["id"], {}).get("transfer")
        else:
            checked += 1
            # the list date is when the parcel was known to be in foreclosure;
            # anything recorded after it took the parcel off the list
            r["transfer"] = transfer_since(parse_sales(page), r.get("list_date") or r.get("sale"))
        if r.get("transfer"):
            k = r["transfer"]["kind"]
            found[k] = found.get(k, 0) + 1
    status = {"ok": True, "checked": checked, **found}
    if failed:
        status["error"] = f"{failed} assessor pages could not be read; kept previous results"
    return status
