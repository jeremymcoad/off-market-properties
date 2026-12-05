"""Join King County parcels to the county's assessor and GIS records.

For every King County listing this fills in address, city, property type,
lot size, assessed value, zoning, present use and a map point (lat/lng).
For parcels on the tax foreclosure list it also adds the taxes, interest and
penalties owed, which is the floor for the auction's minimum bid.

Sources
- Parcels layer of the county's property map service (KingCo_PropertyInfo,
  layer 2). One record per parcel with the assessor's situs address, lot
  size, appraised land and improvement values, present use and zoning, plus
  the parcel outline, from which we take the center point.
- The Certificate of Delinquency the Treasurer files in Superior Court for
  each year's foreclosure action (a PDF linked from the county's auctions
  page). It lists "Tax,Interest,Penalties" owed for each parcel. The minimum
  bid at the auction is that amount plus foreclosure costs (RCW 84.64.080),
  so the published figure is a lower bound, not the exact bid. The exact
  bids are only on the auction vendor's site, which does not allow
  automated access.

Each part has a pure parse function (tested with fixtures) and a fetch
function. A failure in one part leaves the other's data in place.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import urllib.parse
import urllib.request

from ..net import USER_AGENT, TIMEOUT, get_json, get_text
from ..schema import king_parcel

STEP = "king-assessor"
PARCEL_LAYER = ("https://gismaps.kingcounty.gov/arcgis/rest/services/Property/"
                "KingCo_PropertyInfo/MapServer/2/query")
AUCTIONS_PAGE = ("https://kingcounty.gov/en/dept/executive-services/buildings-property/"
                 "treasury-operations/tax-foreclosures/auctions")
GIS_FIELDS = ("PIN,ADDR_FULL,CTYNAME,POSTALCTYNAME,ZIP5,PROPTYPE,LOTSQFT,KCA_ACRES,"
              "APPRLNDVAL,APPR_IMPR,PREUSE_DESC,KCA_ZONING")
BATCH = 100  # parcels per GIS query; the layer returns at most 1000 records

UNINC = "Unincorporated King County"
OWED_LABEL = "taxes owed (minimum bid is at least this)"


# ---------------------------------------------------------------- GIS parcels

def _clean(v) -> str:
    return re.sub(r"\s+", " ", str(v)).strip() if v is not None else ""


DIRECTIONS = {"N", "S", "E", "W", "NE", "NW", "SE", "SW"}
CITY_NAMES = {"SEATAC": "SeaTac"}


def _word(w: str) -> str:
    if w.upper() in DIRECTIONS:
        return w.upper()
    if re.fullmatch(r"\d+(ST|ND|RD|TH)", w, re.I):    # 18TH -> 18th
        return w.lower()
    if re.search(r"\d", w):                          # 1234, 10A, #B-2
        return w.upper()
    return re.sub(r"[A-Za-z]+", lambda m: m.group(0).capitalize(), w)


def _title(s: str) -> str:
    """'15705 NE 18TH ST' -> '15705 NE 18th St', 'SEATAC' -> 'SeaTac'."""
    if s.upper() in CITY_NAMES:
        return CITY_NAMES[s.upper()]
    return " ".join(_word(w) for w in s.split())


def property_type(present_use: str, proptype: str = "") -> str:
    """Map the assessor's present use description to the site's types."""
    u = present_use.lower()
    if u.startswith("vacant"):
        return "land"
    if "condo" in u or proptype.upper() == "K":
        return "condo"
    if "mobile home park" in u:
        return "unknown"
    if "mobile home" in u or "manufactured" in u:
        return "manufactured"
    if any(w in u for w in ("duplex", "triplex", "4-plex", "apartment")):
        return "multifamily"
    if any(w in u for w in ("single family", "townhouse", "houseboat")):
        return "house"
    return "unknown"


def centroid(rings: list[list[list[float]]]) -> tuple[float, float] | None:
    """Area-weighted center of the largest ring, as (lat, lng)."""
    best, best_area = None, 0.0
    for ring in rings or []:
        if len(ring) < 3:
            continue
        a = cx = cy = 0.0
        for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]):
            cross = x0 * y1 - x1 * y0
            a += cross
            cx += (x0 + x1) * cross
            cy += (y0 + y1) * cross
        if abs(a) > best_area:
            best_area = abs(a)
            best = (cy / (3 * a), cx / (3 * a))
    if best is None:
        pts = [p for ring in rings or [] for p in ring]
        if not pts:
            return None
        best = (sum(p[1] for p in pts) / len(pts), sum(p[0] for p in pts) / len(pts))
    return round(best[0], 6), round(best[1], 6)


def bbox(rings: list[list[list[float]]]) -> list[float] | None:
    """[west, south, east, north] of all rings, in degrees."""
    pts = [p for ring in rings or [] for p in ring]
    if not pts:
        return None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return [round(min(xs), 6), round(min(ys), 6), round(max(xs), 6), round(max(ys), 6)]


def parse_parcels(response: dict) -> dict[str, dict]:
    """GIS query response (outSR=4326) -> {"123456-7890": fields}."""
    if "error" in response:
        raise RuntimeError(f"GIS query error: {response['error']}")
    out: dict[str, dict] = {}
    for feat in response.get("features", []):
        a = feat.get("attributes") or {}
        try:
            parcel = king_parcel(a.get("PIN") or "")
        except ValueError:
            continue
        land, impr = a.get("APPRLNDVAL"), a.get("APPR_IMPR")
        acres = a.get("KCA_ACRES")
        if not acres and a.get("LOTSQFT"):
            acres = a["LOTSQFT"] / 43560
        present_use = _clean(a.get("PREUSE_DESC"))
        rings = (feat.get("geometry") or {}).get("rings")
        point = centroid(rings)
        out[parcel] = {
            "address": _title(_clean(a.get("ADDR_FULL"))),
            # CTYNAME is the city the parcel is in; blank means unincorporated
            "city": _title(_clean(a.get("CTYNAME")) or _clean(a.get("POSTALCTYNAME"))) or UNINC,
            "zip": _clean(a.get("ZIP5")),
            "type": property_type(present_use, _clean(a.get("PROPTYPE"))),
            "present_use": present_use,
            "zoning": _clean(a.get("KCA_ZONING")),
            "acres": round(acres, 2) if acres else None,
            "land_value": land,
            "improvement_value": impr,
            "assessed_value": (land or 0) + (impr or 0) if land is not None or impr is not None else None,
            "lat": point[0] if point else None,
            "lng": point[1] if point else None,
            "bbox": bbox(rings),
        }
    return out


def fetch_parcels(parcels: list[str]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    pins = sorted({p.replace("-", "") for p in parcels})
    for i in range(0, len(pins), BATCH):
        chunk = pins[i:i + BATCH]
        q = {
            "where": "PIN IN (%s)" % ",".join(f"'{p}'" for p in chunk),
            "outFields": GIS_FIELDS,
            "returnGeometry": "true",
            "outSR": "4326",
            "geometryPrecision": "6",
            "f": "json",
        }
        out.update(parse_parcels(get_json(PARCEL_LAYER, data=q)))
    # Condo units have no outline of their own; the building's parcel is the
    # same major number with minor 0000. Take location only from it.
    missing = [p for p in parcels if p not in out]
    if missing:
        buildings = fetch_parcels(sorted({p[:6] + "-0000" for p in missing})) \
            if any(not p.endswith("-0000") for p in missing) else {}
        out.update(condo_units(missing, buildings))
    return out


def condo_units(parcels: list[str], buildings: dict[str, dict]) -> dict[str, dict]:
    """Location-only records for condo units, from their building's parcel."""
    out = {}
    for p in parcels:
        b = buildings.get(p[:6] + "-0000")
        if not b or "condo" not in b["present_use"].lower():
            continue
        out[p] = {**{k: None for k in ("acres", "land_value", "improvement_value", "assessed_value")},
                  "address": b["address"], "city": b["city"], "zip": b["zip"], "type": "condo",
                  "present_use": "Condominium unit", "zoning": b["zoning"],
                  "lat": b["lat"], "lng": b["lng"], "bbox": b["bbox"], "building": True}
    return out


# ------------------------------------------------- Certificate of Delinquency

PIN_LINE = re.compile(r"^(\d{6}-\d{4})-\d{2}\b")
OWED = re.compile(r"Tax,\s*Interest,\s*Penalties:\s*\$\s*([\d,]+\.\d\d)")


def parse_delinquency(text: str) -> dict[str, float]:
    """pdftotext -layout output -> {"123456-7890": amount owed}.

    Each parcel block starts with a line like "012105-9036-08" and has one
    "Tax,Interest,Penalties: $10,725.49" line. Owner names and mailing
    addresses in the filing are deliberately not kept.
    """
    out: dict[str, float] = {}
    current = None
    for line in text.splitlines():
        m = PIN_LINE.match(line.strip())
        if m:
            current = m.group(1)
            continue
        m = OWED.search(line)
        if m and current:
            out[current] = float(m.group(1).replace(",", ""))
            current = None
    return out


def certificate_url(auctions_html: str) -> str | None:
    m = re.search(r'href="([^"]*cert-of-delinquency[^"]*\.pdf[^"]*)"', auctions_html, re.I)
    if not m:
        return None
    url = m.group(1).replace("&amp;", "&")
    return urllib.parse.urljoin(AUCTIONS_PAGE, url)


def fetch_delinquency() -> tuple[dict[str, float], str]:
    """Returns ({parcel: owed}, certificate url). Needs poppler's pdftotext."""
    if not shutil.which("pdftotext"):
        raise RuntimeError("pdftotext not installed (apt-get install poppler-utils)")
    url = certificate_url(get_text(AUCTIONS_PAGE))
    if not url:
        raise RuntimeError("no Certificate of Delinquency link on the auctions page")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=TIMEOUT * 2) as resp, \
            tempfile.NamedTemporaryFile(suffix=".pdf") as pdf:
        pdf.write(resp.read())
        pdf.flush()
        text = subprocess.run(["pdftotext", "-layout", pdf.name, "-"], check=True,
                              capture_output=True, text=True, timeout=120).stdout
    return parse_delinquency(text), url


# ---------------------------------------------------------------- the join

JOIN_NOTE = "Address, type, lot size, value and map point from the King County Assessor parcel map."
CONDO_NOTE = ("Condo unit: address and map point are the building's, from the King County "
              "Assessor parcel map; unit size and value are on the county record.")
OWED_NOTE = ("Taxes owed are from the Treasurer's Certificate of Delinquency ({url}); "
             "the auction's minimum bid adds foreclosure costs, so it will be somewhat higher.")


def apply(records: list[dict], parcels: dict[str, dict],
          owed: dict[str, float] | None = None, owed_url: str = "") -> dict:
    """Merge assessor fields into King County records in place.

    Fields a source already filled are kept (a county sale page knows its own
    price and wording best), except that an "unknown" type is replaced and
    the map point always comes from the parcel outline.
    """
    owed = owed or {}
    joined = priced = 0
    for r in records:
        if r.get("county") != "King":
            continue
        p = parcels.get(r.get("parcel", ""))
        if p:
            joined += 1
            for k in ("address", "city", "acres", "zip"):
                if not r.get(k) and p[k]:
                    r[k] = p[k]
            if r.get("type", "unknown") == "unknown":
                r["type"] = p["type"]
            for k in ("assessed_value", "land_value", "improvement_value",
                      "zoning", "present_use", "lat", "lng", "bbox"):
                r[k] = p[k]
            note = CONDO_NOTE if p.get("building") else JOIN_NOTE
            if note not in r.get("notes", ""):
                r["notes"] = (r.get("notes", "").rstrip() + " " + note).strip()
        amount = owed.get(r.get("parcel", ""))
        if amount is not None and r.get("deal") == "taxAuction" and r.get("price") is None:
            priced += 1
            r["price"] = amount
            r["price_label"] = OWED_LABEL
            note = OWED_NOTE.format(url=owed_url or AUCTIONS_PAGE)
            if note not in r.get("notes", ""):
                r["notes"] = (r.get("notes", "").rstrip() + " " + note).strip()
    return {"joined": joined, "priced": priced}


CARRY = ("address", "city", "zip", "acres", "type", "assessed_value", "land_value",
         "improvement_value", "zoning", "present_use", "lat", "lng", "bbox", "notes")


def carry_forward(records: list[dict], previous: list[dict], fields=CARRY) -> int:
    """Copy last run's joined fields onto records the join could not reach."""
    prev = {r["id"]: r for r in previous}
    n = 0
    for r in records:
        old = prev.get(r["id"])
        if old is None:
            continue
        if r.get("lat") is None and old.get("lat") is not None:   # parcel map failed
            n += 1
            for k in fields:
                if k not in old:
                    continue
                if k == "type":
                    if r.get("type", "unknown") == "unknown":
                        r["type"] = old["type"]
                elif k == "notes":
                    if old["notes"].startswith(r.get("notes", "")):   # source note + join notes
                        r["notes"] = old["notes"]
                elif not r.get(k):
                    r[k] = old[k]
        if r.get("price") is None and old.get("price_label") == OWED_LABEL:  # certificate failed
            r["price"], r["price_label"] = old["price"], OWED_LABEL
            m = re.search(r"Taxes owed are from .*$", old.get("notes", ""))
            if m and m.group(0) not in r.get("notes", ""):
                r["notes"] = (r.get("notes", "").rstrip() + " " + m.group(0)).strip()
    return n


def run(records: list[dict], previous: list[dict] | None = None) -> dict:
    """Fetch and join. Returns a status dict for data/sources.json."""
    king = [r["parcel"] for r in records if r.get("county") == "King" and r.get("parcel")]
    status: dict = {"parcels": len(set(king))}
    errors = []
    try:
        parcels = fetch_parcels(king)
    except Exception as exc:
        parcels = {}
        errors.append(f"parcel map: {exc}")
    owed: dict[str, float] = {}
    owed_url = ""
    if any(r.get("deal") == "taxAuction" and r.get("county") == "King" for r in records):
        try:
            owed, owed_url = fetch_delinquency()
        except Exception as exc:
            errors.append(f"certificate of delinquency: {exc}")
    status.update(apply(records, parcels, owed, owed_url))
    if errors and previous:  # keep last run's joined data rather than lose it
        status["carried_forward"] = carry_forward(records, previous)
    status["mapped"] = sum(1 for r in records if r.get("county") == "King" and r.get("lat") is not None)
    if errors:
        status["error"] = "; ".join(errors)
    status["ok"] = bool(parcels) or not king
    return status
