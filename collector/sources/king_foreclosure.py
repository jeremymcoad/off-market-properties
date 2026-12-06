"""King County parcels in property-tax foreclosure.

Source: King County open data, dataset nx4x-daw6 ("Foreclosure parcels"),
a Socrata API that returns one parcel number per record.

These parcels are in the tax foreclosure process. Owners can redeem them
up to the day before the September auction, so many will drop out.
"""
from __future__ import annotations

import html
import re
from datetime import date, datetime, timezone

from ..net import get_json, get_text
from ..schema import Listing, king_parcel, king_assessor_url

SOURCE = "king-foreclosure"
API_URL = "https://data.kingcounty.gov/resource/nx4x-daw6.json?$limit=50000"
DATASET_URL = "https://data.kingcounty.gov/d/nx4x-daw6"
META_URL = "https://data.kingcounty.gov/api/views/nx4x-daw6.json"
AUCTIONS_PAGE = ("https://kingcounty.gov/en/dept/executive-services/buildings-property/"
                 "treasury-operations/tax-foreclosures/auctions")

OFFER_RE = re.compile(r"Auction\s+Date\s*\(\s*(\d)\w*\s+offer[^)]*\)\s*begins\s+"
                      r"([A-Z][a-z]+)\s+(\d{1,2}),\s*(\d{4})", re.I)
ACTION_RE = re.compile(r"(\d{4})\s+Tax\s+Foreclosure\s+Action", re.I)
MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july",
                                      "august", "september", "october", "november", "december"], 1)}


def parse_auction(page_html: str) -> dict:
    """County auctions page -> {"action": "2025", "offers": ["2026-09-09", ...]}.

    The county lists a first offer date and, for parcels that don't sell,
    second and third offer dates a week apart. Returns {} if the page has no
    dates (the parser never guesses).
    """
    txt = html.unescape(re.sub(r"<[^>]+>", " ", page_html))
    txt = re.sub(r"\s+", " ", txt)
    offers = {}
    for n, month, day, year in OFFER_RE.findall(txt):
        mo = MONTHS.get(month.lower())
        if mo:
            try:
                offers[int(n)] = date(int(year), mo, int(day)).isoformat()
            except ValueError:
                continue
    if not offers:
        return {}
    action = ACTION_RE.search(txt)
    return {"action": action.group(1) if action else "",
            "offers": [offers[k] for k in sorted(offers)]}


def _day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.strftime('%B')} {d.day}, {d.year}"


def auction_status(auction: dict, updated: str | None, today: date | None = None) -> str:
    """Status text for a parcel on the list, given the announced auction dates."""
    today = today or datetime.now(timezone.utc).date()
    listed = f" (list updated {updated})" if updated else ""
    offers = auction.get("offers") or []
    if not offers:
        return (f"On King County's tax foreclosure list{listed}. Owners can redeem up to the "
                "day before the auction, so check the county record.")
    first, last = offers[0], offers[-1]
    action = f"{auction['action']} " if auction.get("action") else ""
    later = (f" Parcels that don't sell are offered again on "
             + " and ".join(_day(o) for o in offers[1:]) + ".") if len(offers) > 1 else ""
    if date.fromisoformat(last) < today:
        return (f"King County's {action}tax foreclosure auction was held {_day(first)}"
                + (f" to {_day(last)}" if last != first else "") + f". This parcel was on the "
                f"county's list{listed}; it may have been sold or redeemed. Check the county "
                "record and the next year's list.")
    return (f"King County tax foreclosure auction starts {_day(first)}.{later} Owners can redeem "
            f"up to the day before the auction, so this parcel may drop out before then. On the "
            f"county's list{listed}.")


def list_date(meta: dict) -> str | None:
    """Date the county last updated the list (Socrata rowsUpdatedAt, epoch seconds)."""
    ts = meta.get("rowsUpdatedAt") or meta.get("dataUpdatedAt")
    if not ts:
        return None
    return datetime.fromtimestamp(int(ts), tz=timezone.utc).date().isoformat()


def parse(records: list[dict], updated: str | None = None, auction: dict | None = None,
          today: date | None = None) -> list[Listing]:
    auction = auction or {}
    status = auction_status(auction, updated, today)
    sale = (auction.get("offers") or [None])[0]
    sale_end = (auction.get("offers") or [None])[-1]
    out: dict[str, Listing] = {}
    for rec in records:
        raw = rec.get("parcels") or rec.get("parcel") or ""
        try:
            parcel = king_parcel(raw)
        except ValueError:
            continue  # skip malformed rows rather than failing the whole run
        out[parcel] = Listing(
            id=f"{SOURCE}:{parcel}",
            source=SOURCE,
            source_url=king_assessor_url(parcel),
            county="King",
            parcel=parcel,
            deal="taxAuction",
            status=status,
            sale=sale,
            sale_end=sale_end,
            list_date=updated,
            price_label="minimum bid",
            notes=f"Parcel list from King County open data ({DATASET_URL}).",
        )
    return sorted(out.values(), key=lambda l: l.parcel)


def collect() -> list[Listing]:
    try:
        updated = list_date(get_json(META_URL))
    except Exception:
        updated = None  # the list is still useful without its date
    try:
        auction = parse_auction(get_text(AUCTIONS_PAGE))
    except Exception:
        auction = {}  # listings are still useful without the date
    return parse(get_json(API_URL), updated, auction)
