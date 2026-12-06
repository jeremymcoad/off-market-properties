"""Washington's 39 counties, and what this project collects for each.

FIPS numbers are the keys of the statewide parcel layer (enrich/wa_parcels).
COVERAGE says, for every county, which sale lists we read or why we don't
read one yet. run.py writes it to data/coverage.json for the site.

To add a county: write a module in collector/sources/ that returns Listing
records with county=<name> and the county's own parcel number, register it
in run.py, and update its entry here. The statewide parcel join, pictures
and availability rules then work for it with no other changes.
"""
from __future__ import annotations

FIPS = {
    "Adams": "001", "Asotin": "003", "Benton": "005", "Chelan": "007", "Clallam": "009",
    "Clark": "011", "Columbia": "013", "Cowlitz": "015", "Douglas": "017", "Ferry": "019",
    "Franklin": "021", "Garfield": "023", "Grant": "025", "Grays Harbor": "027",
    "Island": "029", "Jefferson": "031", "King": "033", "Kitsap": "035", "Kittitas": "037",
    "Klickitat": "039", "Lewis": "041", "Lincoln": "043", "Mason": "045", "Okanogan": "047",
    "Pacific": "049", "Pend Oreille": "051", "Pierce": "053", "San Juan": "055",
    "Skagit": "057", "Skamania": "059", "Snohomish": "061", "Spokane": "063",
    "Stevens": "065", "Thurston": "067", "Wahkiakum": "069", "Walla Walla": "071",
    "Whatcom": "073", "Whitman": "075", "Yakima": "077",
}

NOT_CHECKED = ("Sale lists not read yet. Parcel records and pictures already work statewide, "
               "so this county needs only a source for its sale list.")

# county -> (sources we read, note). Checked December 2026.
COVERAGE: dict[str, tuple[list[str], str]] = {
    "King": (["king-foreclosure", "king-tax-title"],
             "Tax foreclosure list and county surplus sales, with deeds checked on the assessor's site."),
    "Thurston": (["thurston-foreclosure", "thurston-tax-title"],
                 "Tax foreclosure list (auction on Bid4Assets from January 11, 2027) and the "
                 "Treasurer's tax-title list (land parcels only; road strips, mineral rights and "
                 "underwater parcels are left out)."),
    "Okanogan": (["okanogan-foreclosure"],
                 "Tax foreclosure list, less parcels the Treasurer marks redeemed. Auction on "
                 "Public Surplus."),
    "Kitsap": (["kitsap-tax-title"],
               "Tax-title inventory, sold by application. The tax foreclosure auction (January 26, "
               "2027, on Public Surplus) has no parcel list on the county's site."),
    "Pierce": ([], "The county's website refuses automated requests. Its 2026 auction ran "
                   "November 9-10 on Bid4Assets."),
    "Snohomish": ([], "The parcel list is only on Bid4Assets (auction about December 3, 2026); the "
                      "county says it publishes no other list."),
    "Clark": ([], "Auction on Bid4Assets in February; the county posts its list in December. "
                  "Not posted yet."),
    "Franklin": ([], "The list is in a scanned court order with no readable text. Auction "
                     "December 11, 2026 on GovEase."),
    "Walla Walla": ([], "Auction December 1, 2026 on GovEase; no list on the county's site."),
    "Chelan": ([], "The list is only on Public Surplus, which doesn't allow automated access. "
                   "Auction December 7-9, 2026."),
    "Clallam": ([], "2026 auction already held (November 17-19)."),
    "Spokane": ([], "No current list found on the county's site."),
}


def coverage() -> list[dict]:
    """One entry per county, for data/coverage.json."""
    out = []
    for name, fips in FIPS.items():
        sources, note = COVERAGE.get(name, ([], NOT_CHECKED))
        out.append({"county": name, "fips": fips, "sources": sources,
                    "covered": bool(sources), "note": note})
    return out
