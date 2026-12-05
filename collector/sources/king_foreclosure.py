"""King County parcels in property-tax foreclosure.

Source: King County open data, dataset nx4x-daw6 ("Foreclosure parcels"),
a Socrata API that returns one parcel number per record.

These parcels are in the tax foreclosure process. Owners can redeem them
up to the day before the September auction, so many will drop out.
"""
from __future__ import annotations

from ..net import get_json
from ..schema import Listing, king_parcel, king_assessor_url

SOURCE = "king-foreclosure"
API_URL = "https://data.kingcounty.gov/resource/nx4x-daw6.json?$limit=50000"
DATASET_URL = "https://data.kingcounty.gov/d/nx4x-daw6"


def parse(records: list[dict]) -> list[Listing]:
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
            status="In tax foreclosure - may still be redeemed before the auction",
            price_label="minimum bid",
            notes=f"From King County open data ({DATASET_URL}). Address, type and "
                  "minimum bid not yet joined from the assessor.",
        )
    return sorted(out.values(), key=lambda l: l.parcel)


def collect() -> list[Listing]:
    return parse(get_json(API_URL))
