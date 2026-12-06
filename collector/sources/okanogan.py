"""Okanogan County tax foreclosure list.

The Treasurer's "Foreclosure List / Redeemed Parcels" page links three
files a year: the foreclosure parcels (a Word file: "Parcel Number",
"Legal" and "Total due ... including taxes, interest, liens and costs"),
the parcels redeemed or removed since (a PDF of parcel numbers and dates),
and the public notice of the sale (a PDF with the auction dates). Parcels
on the redeemed list are left out. Owner names are in the files but are
not kept.
"""
from __future__ import annotations

import re
from datetime import datetime

from ..docs import fetch_text, links
from ..net import get_text
from ..schema import Listing

SOURCE = "okanogan-foreclosure"
PAGE = "https://www.okanogancounty.gov/542/Foreclosure-List-Redeemed-Parcels"
MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
DAY = re.compile(rf"(\d{{1,2}})(?:st|nd|rd|th)?\s+day\s+of\s+({MONTHS})\s*,?\s*(\d{{4}})", re.I)


def year_links(page_html: str, base: str = PAGE) -> dict[str, str]:
    """Newest year's {"parcels", "redeemed", "notice"} file urls."""
    best: dict[str, tuple[int, str]] = {}
    for label, url in links(page_html, base):
        y = re.match(r"\s*(20\d\d)\b", label)
        if not y or "DocumentCenter" not in url:
            continue
        low = label.lower()
        kind = ("redeemed" if "redeem" in low else "notice" if "notice" in low
                else "parcels" if "foreclosure" in low else None)
        if kind and int(y.group(1)) >= best.get(kind, (0, ""))[0]:
            best[kind] = (int(y.group(1)), url)
    return {k: v[1] for k, v in best.items()}


def _iso(m: re.Match) -> str:
    return datetime.strptime(f"{m.group(1)} {m.group(2).title()} {m.group(3)}", "%d %B %Y").date().isoformat()


def sale_dates(notice: str) -> tuple[str | None, str | None]:
    """(first day of the auction, last day bidding is open, reopening included)."""
    text = re.sub(r"\s+", " ", notice)
    begin = re.search(r"begin on the (.{0,40})", text, re.I)
    start = DAY.search(begin.group(1)) if begin else None
    closes = [DAY.search(m.group(1)) for m in re.finditer(r"close on (?:the )?(.{0,40})", text, re.I)]
    closes = [c for c in closes if c]
    return (_iso(start) if start else None, _iso(closes[-1]) if closes else None)


def redeemed(text: str) -> set[str]:
    return {m.group(1) for m in re.finditer(r"\b(\d{10})\s*-\s*\d{1,2}-\d{1,2}-\d{4}", text)}


def parse(parcels_text: str, gone: set[str] = frozenset(), sale: str | None = None,
          sale_end: str | None = None, list_url: str = "") -> list[Listing]:
    out: dict[str, Listing] = {}

    def day(iso):
        d = datetime.fromisoformat(iso)
        return f"{d:%B} {d.day}, {d.year}"

    if sale and sale_end and sale_end != sale:
        status = (f"Okanogan County's tax foreclosure auction opened {day(sale)} on Public Surplus; "
                  f"parcels that didn't sell are offered again until {day(sale_end)}.")
    elif sale:
        status = f"Okanogan County tax foreclosure auction on Public Surplus, {day(sale)}."
    else:
        status = "On Okanogan County's tax foreclosure list."
    for block in re.split(r"(?=Parcel\s+Number\s*:)", parcels_text)[1:]:
        pn = re.match(r"Parcel\s+Number\s*:\s*(\d{6,})", block)
        if not pn or pn.group(1) in gone:
            continue
        parcel = pn.group(1)
        due = re.search(r"Total due.*?\$\s*([\d,]+\.\d\d)", block, re.S)
        out[parcel] = Listing(
            id=f"{SOURCE}:{parcel}",
            source=SOURCE,
            source_url=list_url or PAGE,
            county="Okanogan",
            parcel=parcel,
            deal="taxAuction",
            status=status,
            sale=sale,
            sale_end=sale_end,
            price=float(due.group(1).replace(",", "")) if due else None,
            price_label="minimum bid",
            notes=(f"Parcel list from the Okanogan County Treasurer ({list_url or PAGE}). The minimum "
                   "bid is the list's total due, including taxes, interest, liens and costs; the "
                   "auction adds a 5% buyer's premium. Parcels the Treasurer lists as redeemed are left out."),
        )
    return sorted(out.values(), key=lambda l: l.parcel)


def collect() -> list[Listing]:
    files = year_links(get_text(PAGE))
    if "parcels" not in files:
        raise RuntimeError("no foreclosure parcel list on the Treasurer's page")
    gone = redeemed(fetch_text(files["redeemed"])) if "redeemed" in files else set()
    sale = sale_end = None
    if "notice" in files:
        sale, sale_end = sale_dates(fetch_text(files["notice"]))
    return parse(fetch_text(files["parcels"]), gone, sale, sale_end, files["parcels"])
