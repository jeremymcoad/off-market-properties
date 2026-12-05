"""King County parcels in property-tax foreclosure.

Source: King County open data, dataset nx4x-daw6 ("Foreclosure parcels"),
a Socrata API that returns one parcel number per record.

These parcels are in the tax foreclosure process. Owners can redeem them
up to the day before the September auction, so many will drop out.
"""
from __future__ import annotations

from datetime import datetime, timezone

from ..net import get_json
from ..schema import Listing, king_parcel, king_assessor_url

SOURCE = "king-foreclosure"
API_URL = "https://data.kingcounty.gov/resource/nx4x-daw6.json?$limit=50000"
DATASET_URL = "https://data.kingcounty.gov/d/nx4x-daw6"
META_URL = "https://data.kingcounty.gov/api/views/nx4x-daw6.json"


def list_date(meta: dict) -> str | None:
    """Date the county last updated the list (Socrata rowsUpdatedAt, epoch seconds)."""
    ts = meta.get("rowsUpdatedAt") or meta.get("dataUpdatedAt")
    if not ts:
        return None
    return datetime.fromtimestamp(int(ts), tz=timezone.utc).date().isoformat()


def parse(records: list[dict], updated: str | None = None) -> list[Listing]:
    status = "On King County's tax foreclosure list"
    status += f" (list updated {updated})" if updated else ""
    status += ". Owners can redeem up to the day before the auction, so check the county record."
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
            price_label="minimum bid",
            notes=f"From King County open data ({DATASET_URL}). Address, type and "
                  "minimum bid not yet joined from the assessor.",
        )
    return sorted(out.values(), key=lambda l: l.parcel)


def collect() -> list[Listing]:
    try:
        updated = list_date(get_json(META_URL))
    except Exception:
        updated = None  # the list is still useful without its date
    return parse(get_json(API_URL), updated)
