"""Thurston County: tax foreclosure list and tax-title property list.

Both lists are PDFs linked from the Treasurer's pages.

Foreclosure ("2026 Property Tax Foreclosure List"): one block per parcel with
"Property Number", "Property Address" and a table of tax years with a
"Total Due" column. The header gives the auction's start date. Owner names
are in the file but are not kept. The amounts are the delinquent taxes as
published, not including later interest and foreclosure costs, so they are
a floor for the minimum bid. The exact bids are only on Bid4Assets.

Tax title ("Thurston County Tax-Title Property List"): a table of parcels the
county took at past foreclosures, sold by application. Most are road strips,
private-road and stormwater easements, mineral rights or underwater; only
parcels the county lists as land are kept, and not those it marks
"Currently no Applications accepted on this parcel".
"""
from __future__ import annotations

import re
from datetime import datetime

from ..docs import fetch_text, links, page_text
from ..net import get_text
from ..schema import Listing

FORECLOSURE = "thurston-foreclosure"
TAX_TITLE = "thurston-tax-title"
FORECLOSURE_PAGE = ("https://www.thurstoncountywa.gov/departments/treasurer/"
                    "real-property-foreclosure-tax-sale-information")
TAX_TITLE_PAGE = ("https://www.thurstoncountywa.gov/departments/treasurer/"
                  "tax-title-property-sale-information")
RECORD = "https://tcproperty.co.thurston.wa.us/propsql/basic.asp?fe=PR&pn={pn}"
OWED_LABEL = "taxes owed (minimum bid is at least this)"
MONTHS = "JANUARY|FEBRUARY|MARCH|APRIL|MAY|JUNE|JULY|AUGUST|SEPTEMBER|OCTOBER|NOVEMBER|DECEMBER"


def _date(text: str, fmt: str) -> str | None:
    try:
        return datetime.strptime(text.strip().title(), fmt).date().isoformat()
    except ValueError:
        return None


def _title(s: str) -> str:
    return " ".join(w if re.search(r"\d", w) or w in ("N", "S", "E", "W", "NE", "NW", "SE", "SW")
                    else w.capitalize() for w in s.split())


# ------------------------------------------------------------- foreclosure

def list_link(page_html: str, base: str = FORECLOSURE_PAGE) -> tuple[str | None, str | None]:
    """(url of the foreclosure list PDF, date it was updated) from the Treasurer's page."""
    text = page_text(page_html)
    m = re.search(r"Property Tax Foreclosure List\s*\(updated\s*(\d{1,2}/\d{1,2}/\d{4})\)", text, re.I)
    updated = _date(m.group(1), "%m/%d/%Y") if m else None
    for label, url in links(page_html, base):
        if "/media/" in url and (label == "List" or "foreclosure list" in label.lower()):
            return url, updated
    return None, updated


ROW = re.compile(r"^\s*(\d{4})\s+([\d,]+\.\d\d)\s+([\d,]+\.\d\d)\s+([\d,]+\.\d\d)\s+([\d,]+\.\d\d)\s*$")


def parse_foreclosure(text: str, list_url: str = "", updated: str | None = None) -> list[Listing]:
    m = re.search(rf"BEGINNING\s+((?:{MONTHS})\s+\d{{1,2}},\s*\d{{4}})", text, re.I)
    sale = _date(re.sub(r"\s+", " ", m.group(1)), "%B %d, %Y") if m else None
    if not updated:
        u = re.search(r"Updated\s+(\d{1,2}/\d{1,2}/\d{4})", text)
        updated = _date(u.group(1), "%m/%d/%Y") if u else None
    out: dict[str, Listing] = {}
    for block in re.split(r"(?=Property Number:)", text)[1:]:
        pn = re.match(r"Property Number:\s*(\d{6,})", block)
        if not pn:
            continue
        parcel = pn.group(1)
        addr = re.search(r"Property Address:\s*(.+)", block)
        address = addr.group(1).strip() if addr else ""
        if address.lower().startswith("not available"):
            address = ""
        owed = sum(float(r.group(5).replace(",", "")) for r in map(ROW.match, block.splitlines()) if r)
        when = f"{datetime.fromisoformat(sale):%B} {int(sale[8:])}, {sale[:4]}" if sale else ""
        out[parcel] = Listing(
            id=f"{FORECLOSURE}:{parcel}",
            source=FORECLOSURE,
            source_url=RECORD.format(pn=parcel),
            county="Thurston",
            parcel=parcel,
            deal="taxAuction",
            address=_title(address),
            status=(f"Thurston County tax foreclosure auction starts {when} on Bid4Assets. "
                    if when else "On Thurston County's tax foreclosure list. ")
                   + "Owners can pay until the last business day before the sale, so it may drop out.",
            sale=sale,
            list_date=updated,
            price=round(owed, 2) if owed else None,
            price_label=OWED_LABEL if owed else "minimum bid",
            notes=(f"Parcel list from the Thurston County Treasurer ({list_url or FORECLOSURE_PAGE})"
                   + (f", updated {updated}" if updated else "") + ". Taxes owed are the published "
                   "delinquent taxes; the minimum bid on Bid4Assets adds interest and costs."),
        )
    return sorted(out.values(), key=lambda l: l.parcel)


def collect_foreclosure() -> list[Listing]:
    url, updated = list_link(get_text(FORECLOSURE_PAGE))
    if not url:
        raise RuntimeError("no foreclosure list link on the Treasurer's page")
    return parse_foreclosure(fetch_text(url), url, updated)


# --------------------------------------------------------------- tax title

TT_ROW = re.compile(
    r"^\s*(\d{11})\s{2,}(.+?)\s{2,}(.+?)\s{2,}(Yes\S*|No)\s+([\d.]+)\s+(yes|no)\s+"
    r"(\d{2}-\d{2}-\d+[EW])\b(.*)$", re.I)
KEEP_USE = re.compile(r"^(undeveloped\s+)?land\b", re.I)
SKIP_USE = re.compile(r"wetland|strip|sliver|encumbered", re.I)


def tax_title_link(page_html: str, base: str = TAX_TITLE_PAGE) -> str | None:
    for label, url in links(page_html, base):
        if "/media/" in url and "property list" in label.lower():
            return url
    return None


def closed_parcels(lines: list[str]) -> set[str]:
    """Parcels marked "Currently no Applications accepted on this parcel".

    The note sits in the last column, centred on its row: the row is one of
    the three lines after "Currently no".
    """
    out = set()
    for i, line in enumerate(lines):
        if "Currently no" in line:
            for nxt in lines[i + 1:i + 4]:
                m = TT_ROW.match(nxt)
                if m:
                    out.add(m.group(1))
                    break
    return out


def parse_tax_title(text: str, list_url: str = "") -> list[Listing]:
    out: dict[str, Listing] = {}
    lines = text.splitlines()
    closed = closed_parcels(lines)
    for line in lines:
        m = TT_ROW.match(line)
        if not m or m.group(1) in closed:
            continue
        parcel, use, situs, city, acres, bldg = (m.group(i).strip() for i in range(1, 7))
        if not KEEP_USE.match(use) or SKIP_USE.search(use):
            continue
        owed = re.search(r"\$\s*([\d,]+\.\d\d)", m.group(8))
        city_name = city.split("/", 1)[1] if "/" in city else ""
        out[parcel] = Listing(
            id=f"{TAX_TITLE}:{parcel}",
            source=TAX_TITLE,
            source_url=RECORD.format(pn=parcel),
            county="Thurston",
            parcel=parcel,
            deal="taxTitle",
            type="house" if bldg.lower() == "yes" else "land",
            status="Owned by Thurston County; sold by application to the Treasurer.",
            address="" if situs.lower() == "none" else situs,
            city={"Oympia": "Olympia"}.get(city_name, city_name),
            acres=float(acres) or None,
            notes=(f"On the Thurston County Treasurer's tax-title list ({list_url or TAX_TITLE_PAGE}), "
                   f"listed as \"{use}\"." + (f" Back taxes when the county took it: ${owed.group(1)}." if owed else "")
                   + " The county sets the price when it accepts an application."),
        )
    return sorted(out.values(), key=lambda l: l.parcel)


def collect_tax_title() -> list[Listing]:
    url = tax_title_link(get_text(TAX_TITLE_PAGE))
    if not url:
        raise RuntimeError("no property list link on the tax-title page")
    return parse_tax_title(fetch_text(url), url)
