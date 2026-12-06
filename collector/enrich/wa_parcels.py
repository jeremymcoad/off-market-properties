"""Join listings outside King County to Washington's statewide parcel layer.

WaTech's "Current Parcels" layer (Washington Geospatial Open Data Portal)
merges every county assessor's parcels into one service, refreshed yearly:
county FIPS number, the county's own parcel number (ORIG_PARCEL_ID), situs
address, city and ZIP, the state Department of Revenue land use code, land
and building values, a link to the county's assessor record, and the parcel
outline. One query per county and batch fills in address, city, property
type, lot size, assessed value and map point for every listing outside
King County, which has richer records of its own (king_assessor).

The outlines are handed to wa_images to draw on the pictures.
"""
from __future__ import annotations

import re

from ..counties import FIPS
from ..net import get_json
from .king_assessor import _clean, _title, bbox, carry_forward, centroid

STEP = "wa-parcels"
LAYER = ("https://services.arcgis.com/jsIt88o09Q0r1j8h/ArcGIS/rest/services/"
         "Current_Parcels/FeatureServer/0/query")
PORTAL = "https://geo.wa.gov/datasets/wa-geoservices::current-parcels"
FIELDS = ("FIPS_NR,ORIG_PARCEL_ID,SITUS_ADDRESS,SITUS_CITY_NM,SITUS_ZIP_NR,LANDUSE_CD,"
          "VALUE_LAND,VALUE_BLDG,DATA_LINK,Shape__Area")
BATCH = 100
SQFT_PER_ACRE = 43560
JOIN_NOTE = ("Address, type, lot size, value and map point from Washington's statewide parcel "
             "layer (WaTech, compiled from county assessors).")

# Department of Revenue two-digit land use codes
LAND_USE = {
    11: "Single family residence", 12: "Residential, 2-4 units", 13: "Residential, 5 or more units",
    14: "Residential condominium", 15: "Mobile home park", 16: "Hotel/motel",
    18: "Other residential", 19: "Vacation and cabin", 45: "Highway and street right of way",
    46: "Parking", 48: "Utilities", 81: "Agriculture", 83: "Agriculture (current use)",
    88: "Designated forest land", 91: "Undeveloped land", 92: "Noncommercial forest",
    93: "Water area", 94: "Open space (current use)", 95: "Timberland (current use)",
    99: "Other undeveloped land",
}
TYPE_BY_USE = {11: "house", 19: "house", 12: "multifamily", 13: "multifamily", 14: "condo",
               15: "manufactured"}
LAND_USES = {81, 83, 88, 91, 92, 93, 94, 95, 99}


def property_type(code, building_value) -> str:
    if code in TYPE_BY_USE:
        return TYPE_BY_USE[code]
    if code in LAND_USES and not building_value:
        return "land"
    return "unknown"


def present_use(code) -> str:
    if code is None:
        return ""
    if code in LAND_USE:
        return LAND_USE[code]
    if 21 <= code <= 39:
        return "Manufacturing"
    if 41 <= code <= 49:
        return "Transportation, communication or utilities"
    if 50 <= code <= 59:
        return "Commercial (retail or wholesale)"
    if 61 <= code <= 69:
        return "Services"
    if 71 <= code <= 79:
        return "Cultural, entertainment or recreational"
    return f"Land use code {code}"


def parse(response: dict) -> dict[tuple[str, str], dict]:
    """Query response (outSR=4326) -> {(fips, county parcel number): fields}."""
    if "error" in response:
        raise RuntimeError(f"parcel layer error: {response['error']}")
    out = {}
    for feat in response.get("features", []):
        a = feat.get("attributes") or {}
        pid, fips = _clean(a.get("ORIG_PARCEL_ID")), _clean(a.get("FIPS_NR"))
        if not pid or not fips:
            continue
        rings = (feat.get("geometry") or {}).get("rings") or []
        point = centroid(rings)
        land, bldg = a.get("VALUE_LAND"), a.get("VALUE_BLDG")
        code = a.get("LANDUSE_CD")
        area = a.get("Shape__Area")
        out[(fips, pid)] = {
            "address": _title(_clean(a.get("SITUS_ADDRESS"))),
            "city": _title(_clean(a.get("SITUS_CITY_NM"))),
            "zip": _clean(a.get("SITUS_ZIP_NR"))[:5],
            "type": property_type(code, bldg),
            "present_use": present_use(code),
            "acres": round(area / SQFT_PER_ACRE, 2) if area else None,
            "land_value": land or None,
            "improvement_value": bldg if land or bldg else None,
            "assessed_value": (land or 0) + (bldg or 0) or None,
            "lat": point[0] if point else None,
            "lng": point[1] if point else None,
            "bbox": bbox(rings),
            "parcel_url": _clean(a.get("DATA_LINK")),
            "rings": rings,
        }
    return out


def fetch(wanted: dict[str, set[str]], get=get_json) -> dict[tuple[str, str], dict]:
    """wanted: {fips: {parcel numbers}} -> parse() results."""
    out = {}
    for fips, pids in sorted(wanted.items()):
        pids = sorted(pids)
        for i in range(0, len(pids), BATCH):
            ids = ",".join("'" + p.replace("'", "''") + "'" for p in pids[i:i + BATCH])
            out.update(parse(get(LAYER, data={
                "where": f"FIPS_NR='{fips}' AND ORIG_PARCEL_ID IN ({ids})",
                "outFields": FIELDS, "returnGeometry": "true", "outSR": "4326",
                "geometryPrecision": "6", "f": "json"})))
    return out


def apply(records: list[dict], parcels: dict[tuple[str, str], dict]) -> tuple[int, dict[str, list]]:
    """Merge fields into records outside King County. Returns (joined, {id: rings})."""
    joined, rings = 0, {}
    for r in records:
        fips = FIPS.get(r.get("county", ""))
        if r.get("county") == "King" or not fips:
            continue
        p = parcels.get((fips, r.get("parcel", "")))
        if not p:
            continue
        joined += 1
        if p["address"]:   # the parcel layer's address is cleaner than the lists'
            r["address"], r["city"] = p["address"], p["city"] or r.get("city", "")
        elif not r.get("city") and p["city"]:
            r["city"] = p["city"]
        for k in ("acres", "zip", "parcel_url"):
            if not r.get(k) and p[k]:
                r[k] = p[k]
        if r.get("type", "unknown") == "unknown":
            r["type"] = p["type"]
        for k in ("assessed_value", "land_value", "improvement_value", "present_use", "lat", "lng", "bbox"):
            r[k] = p[k]
        if JOIN_NOTE not in r.get("notes", ""):
            r["notes"] = (r.get("notes", "").rstrip() + " " + JOIN_NOTE).strip()
        rings[r["id"]] = p["rings"]
    return joined, rings


CARRY = ("address", "city", "zip", "acres", "type", "assessed_value", "land_value",
         "improvement_value", "present_use", "lat", "lng", "bbox", "parcel_url", "notes")


def run(records: list[dict], previous: list[dict] | None = None, get=get_json) -> tuple[dict, dict]:
    """Returns (status for data/sources.json, {listing id: parcel outline rings})."""
    wanted: dict[str, set[str]] = {}
    for r in records:
        fips = FIPS.get(r.get("county", ""))
        if fips and r.get("county") != "King" and r.get("parcel"):
            wanted.setdefault(fips, set()).add(r["parcel"])
    status: dict = {"parcels": sum(len(v) for v in wanted.values()), "counties": len(wanted)}
    try:
        parcels = fetch(wanted, get)
    except Exception as exc:
        parcels = {}
        status["error"] = f"statewide parcel layer: {exc}"
    joined, rings = apply(records, parcels)
    status["joined"] = joined
    if status.get("error") and previous:
        status["carried_forward"] = carry_forward(records, previous, CARRY)
    status["mapped"] = sum(1 for r in records if r.get("county") != "King" and r.get("lat") is not None)
    status["ok"] = "error" not in status or not wanted
    return status, rings
