"""Decide whether each listing can actually be bought right now.

The site shows only listings marked available. Every listing keeps its
reason in `availability`, so data/listings.json still explains why a parcel
was left out.

Rules
- Tax foreclosure parcels (deal "taxAuction"):
  - a tax deed or owner sale recorded since the list (see king_records):
    not available: sold at auction, taken by the county, or sold by the owner
  - the auction is over (last offer date has passed) with no deed: not
    available. The owner most likely paid the taxes before the auction.
  - otherwise available: the auction is still ahead (or its date isn't
    posted yet), though owners can still redeem until the day before. If
    the first round is over but unsold parcels are offered again later, it
    stays available until the last day, with a note that it may have sold.
  Deeds are checked only in King County (see king_records); elsewhere the
  county's own list is the record, since counties drop redeemed parcels.
- County tax-title and surplus parcels: available while the county's sales
  page offers them, unless it marks them pending. A list over a year old
  stays available, with a note to confirm it with the county.
- Anything else: available.
"""
from __future__ import annotations

from datetime import date, datetime, timezone


def _day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.strftime('%B')} {d.day}, {d.year}"


def check(r: dict, today: date) -> tuple[bool, str]:
    county = f"{r.get('county') or 'the'} County"
    if r.get("deal") == "taxAuction":
        t = r.get("transfer")
        if t:
            when = _day(t["date"])
            return False, {
                "tax_deed_buyer": f"Sold at the county's tax foreclosure auction; tax deed recorded {when}.",
                "tax_deed_county": (f"Didn't sell at the auction, so {county} took ownership ({when}). "
                                    "It may be offered later as county tax-title property."),
                "owner_sale": f"The owner sold it ({t['instrument'] or 'deed'} recorded {when}), which ended the foreclosure.",
            }.get(t["kind"], f"A deed was recorded {when}.")
        end = r.get("sale_end") or r.get("sale")
        if end and date.fromisoformat(end) < today:
            return False, (f"The auction ended {_day(end)} and no tax deed is on record, so the owner most "
                           "likely paid the taxes and kept it.")
        start = r.get("sale")
        if start and end and start != end and date.fromisoformat(start) < today:
            return True, (f"The auction opened {_day(start)}; parcels that didn't sell are offered again "
                          f"until {_day(end)}. It may already have sold, so check the auction site.")
        return True, ("Auction ahead; the owner can still pay the taxes and keep it until the day before."
                      if end else "On the county's foreclosure list; auction date not posted yet.")
    if r.get("deal") == "taxTitle" and "pending" in (r.get("status") or "").lower():
        return False, f"Sale pending with {county}."
    listed = r.get("list_date")
    if r.get("deal") == "taxTitle" and listed and (today - date.fromisoformat(listed)).days > 365:
        return True, (f"On {county}'s tax-title list, last updated {_day(listed)}. Confirm with the "
                      "Treasurer that it's still for sale.")
    return True, "Offered for sale."


def apply(records: list[dict], today: date | None = None) -> dict:
    today = today or datetime.now(timezone.utc).date()
    counts = {"available": 0, "not_available": 0}
    for r in records:
        ok, why = check(r, today)
        r["available"], r["availability"] = ok, why
        counts["available" if ok else "not_available"] += 1
    return counts
