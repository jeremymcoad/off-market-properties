"""Common listing record that every source converts into.

Field names match what web/index.html expects, so the site can load
data/listings.json without translation.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone

# Deal types the site understands (see DEALS in web/index.html)
DEALS = {"listed", "preforeclosure", "trustee", "sheriff", "taxAuction", "taxTitle", "reo"}
# Property types the site understands (see TYPES in web/index.html)
TYPES = {"house", "condo", "multifamily", "manufactured", "land", "unknown"}


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@dataclass
class Listing:
    id: str                      # stable id: "<source>:<parcel>"
    source: str                  # short source key, e.g. "king-foreclosure"
    source_url: str              # page a person can open to verify the record
    county: str                  # "King", "Pierce", ...
    parcel: str                  # parcel number as the county formats it
    deal: str                    # one of DEALS
    type: str = "unknown"        # one of TYPES
    status: str = ""             # e.g. "In foreclosure - may still be redeemed"
    address: str = ""
    city: str = ""
    price: float | None = None   # list price or minimum bid, when published
    price_label: str = ""        # "minimum bid", "list price", ...
    sale: str | None = None      # ISO date of auction/sale, when known
    sale_end: str | None = None  # last day of the auction (later offers), when known
    list_date: str | None = None # date the county last updated the list this came from
    acres: float | None = None
    lat: float | None = None
    lng: float | None = None
    # Joined from the county assessor (collector/enrich/); None until joined
    assessed_value: float | None = None     # land + improvements, assessor's appraisal
    land_value: float | None = None
    improvement_value: float | None = None
    zip: str = ""                           # ZIP code of the parcel's address
    zoning: str = ""                        # county zoning code, e.g. "RA-5"
    present_use: str = ""                   # assessor's present use, e.g. "Vacant(Single-family)"
    bbox: list[float] | None = None         # parcel extent [west, south, east, north], degrees
    parcel_url: str = ""                    # the county assessor's page for the parcel
    # Pictures of the parcel: aerial photos, terrain maps, assessor photos.
    # Each is {"kind", "title", "layers": [image urls, bottom to top], "credit", "link"}
    images: list[dict] = field(default_factory=list)
    # What happened since the list (see collector/enrich/king_records.py), and
    # whether it can be bought now (collector/availability.py)
    transfer: dict | None = None
    available: bool = True
    availability: str = ""
    notes: str = ""
    pulled_at: str = field(default_factory=now_iso)
    real: bool = True            # lets the site tell real records from samples

    def __post_init__(self) -> None:
        if self.deal not in DEALS:
            raise ValueError(f"unknown deal type {self.deal!r}")
        if self.type not in TYPES:
            raise ValueError(f"unknown property type {self.type!r}")

    def to_dict(self) -> dict:
        return asdict(self)


def king_parcel(raw: str) -> str:
    """King County parcels are 10 digits, shown as 6-4 (e.g. 187140-0205)."""
    digits = "".join(ch for ch in str(raw) if ch.isdigit())
    if len(digits) != 10:
        raise ValueError(f"not a King County parcel number: {raw!r}")
    return f"{digits[:6]}-{digits[6:]}"


def king_assessor_url(parcel: str) -> str:
    digits = parcel.replace("-", "")
    return f"https://blue.kingcounty.com/Assessor/eRealProperty/Detail.aspx?ParcelNbr={digits}"
