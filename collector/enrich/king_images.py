"""Pictures for King County listings: aerial photos, terrain and assessor photos.

Runs after king_assessor, which gives each listing its parcel extent (bbox).

Map pictures are image URLs on the county's GIS server: an export of the
area around the parcel, with the parcel outlined in yellow on top. The
browser loads them directly; the collector only writes the URLs.
- Aerial photo, 2025 (BaseMaps/KingCo_Aerial_2025)
- Terrain: lidar hillshade (BaseMaps/KingCo_Hillshade) with elevation
  contours (Topo/KingCo_Contours, 5 ft below 1,000 ft, 10 ft above)
- Aerial photo, 1936 (BaseMaps/KingCo_Aerial_1936), to show past land use

Assessor pictures come from the parcel's eRealProperty page: the building
photo and floor plan sketch the assessor keeps for improved parcels. These
need one page download per parcel, so only parcels with a building (or condo
units) are checked. If a page cannot be read, last run's pictures are kept.
"""
from __future__ import annotations

import html
import json
import math
import re
import time
import urllib.parse

from ..net import get_text
from ..schema import king_assessor_url

STEP = "king-images"
GIS = "https://gismaps.kingcounty.gov/arcgis/rest/services/"
PARCEL_MAP = GIS + "Property/KingCo_PropertyInfo/MapServer/export"
VIEWER = "https://gismaps.kingcounty.gov/parcelviewer2/?pin={pin}"
ASSESSOR_BASE = "https://blue.kingcounty.com/Assessor/eRealProperty/"
SIZE = (800, 600)            # pixels, 4:3
MIN_SPAN = 160.0             # metres: small lots still show their street
PAD = 1.8                    # area shown, as a multiple of the parcel's size
PAGE_DELAY = 0.5             # seconds between assessor page downloads

AERIAL_CREDIT = "Aerial imagery: King County, EagleView Technologies"
TERRAIN_CREDIT = "Hillshade and contours from King County lidar"
HISTORIC_CREDIT = "1936 aerial photography: King County"
ASSESSOR_CREDIT = "King County Department of Assessments"


def mercator(lng: float, lat: float) -> tuple[float, float]:
    r = 6378137.0
    return (math.radians(lng) * r,
            r * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)))


def view_box(bbox: list[float], min_span: float = MIN_SPAN) -> list[float]:
    """Parcel extent in degrees -> padded 4:3 box in web mercator metres."""
    x0, y0 = mercator(bbox[0], bbox[1])
    x1, y1 = mercator(bbox[2], bbox[3])
    # mercator metres are stretched by 1/cos(lat); keep MIN_SPAN in ground metres
    k = 1 / math.cos(math.radians((bbox[1] + bbox[3]) / 2))
    w = max((x1 - x0) * PAD, min_span * k)
    h = max((y1 - y0) * PAD, min_span * k)
    aspect = SIZE[0] / SIZE[1]
    if w / h < aspect:
        w = h * aspect
    else:
        h = w / aspect
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    return [round(cx - w / 2, 1), round(cy - h / 2, 1), round(cx + w / 2, 1), round(cy + h / 2, 1)]


def export_url(service: str, box: list[float], fmt: str = "jpg", **extra) -> str:
    q = {"bbox": ",".join(str(v) for v in box), "bboxSR": "3857", "imageSR": "3857",
         "size": f"{SIZE[0]},{SIZE[1]}", "format": fmt, "f": "image", **extra}
    return GIS + service + "/MapServer/export?" + urllib.parse.urlencode(q)


def outline_url(pin: str, box: list[float]) -> str:
    """Transparent image with just this parcel's outline, in yellow."""
    layer = [{
        "id": 2, "source": {"type": "mapLayer", "mapLayerId": 2},
        "definitionExpression": f"PIN='{pin}'",
        "drawingInfo": {"renderer": {"type": "simple", "symbol": {
            "type": "esriSFS", "style": "esriSFSNull",
            "outline": {"type": "esriSLS", "style": "esriSLSSolid", "color": [255, 214, 10, 255], "width": 3}}}},
    }]
    q = {"bbox": ",".join(str(v) for v in box), "bboxSR": "3857", "imageSR": "3857",
         "size": f"{SIZE[0]},{SIZE[1]}", "format": "png32", "transparent": "true",
         "dynamicLayers": json.dumps(layer, separators=(",", ":")), "f": "image"}
    return PARCEL_MAP + "?" + urllib.parse.urlencode(q)


def map_images(parcel: str, bbox: list[float] | None, building: bool = False) -> list[dict]:
    """Aerial, terrain and historic pictures for one parcel."""
    if not bbox:
        return []
    pin = parcel.replace("-", "")
    box = view_box(bbox)
    # a condo unit has no outline of its own; outline the building's parcel
    outline = outline_url(pin[:6] + "0000" if building else pin, box)
    link = VIEWER.format(pin=pin)
    what = "Building outlined" if building else "Parcel outlined"
    return [
        {"kind": "aerial", "title": f"Aerial photo, 2025. {what} in yellow.",
         "layers": [export_url("BaseMaps/KingCo_Aerial_2025", box), outline],
         "credit": AERIAL_CREDIT, "link": link},
        {"kind": "terrain", "title": f"Terrain: lidar hillshade with elevation contours in feet. {what}.",
         "layers": [export_url("BaseMaps/KingCo_Hillshade", box),
                    export_url("Topo/KingCo_Contours", box, fmt="png32", transparent="true"), outline],
         "credit": TERRAIN_CREDIT, "link": link},
        {"kind": "historic", "title": f"Aerial photo, 1936. {what}.",
         "layers": [export_url("BaseMaps/KingCo_Aerial_1936", box), outline],
         "credit": HISTORIC_CREDIT, "link": link},
    ]


MEDIA_IMG = re.compile(r"<img\b[^>]*>", re.I)


def assessor_images(page_html: str, parcel: str) -> list[dict]:
    """Building photo and floor plan links from an eRealProperty page."""
    out, seen = [], set()
    for tag in MEDIA_IMG.findall(page_html):
        src = re.search(r'src="([^"]*MediaHandler\.aspx\?Media=\d+)"', tag, re.I)
        if not src or src.group(1) in seen:
            continue
        seen.add(src.group(1))
        alt = html.unescape((re.search(r'alt="([^"]*)"', tag, re.I) or [None, ""])[1]).lower()
        ident = (re.search(r'id="([^"]*)"', tag, re.I) or [None, ""])[1].lower()
        plan = "floor" in alt or "floorplan" in ident or "sketch" in alt
        out.append({
            "kind": "sketch" if plan else "photo",
            "title": "Floor plan sketch from the assessor" if plan else "Building photo from the assessor",
            "layers": [urllib.parse.urljoin(ASSESSOR_BASE, html.unescape(src.group(1)))],
            "credit": ASSESSOR_CREDIT,
            "link": king_assessor_url(parcel),
        })
    out.sort(key=lambda i: i["kind"] != "photo")   # photo first, then sketches
    return out


def has_building(r: dict) -> bool:
    return bool(r.get("improvement_value")) or r.get("present_use") == "Condominium unit" \
        or r.get("type") in ("house", "condo", "multifamily", "manufactured")


def run(records: list[dict], previous: list[dict] | None = None, fetch=get_text,
        delay: float = PAGE_DELAY, page_html: dict[str, str | None] | None = None) -> dict:
    """page_html: assessor pages already downloaded (king_records); None = fetch here."""
    prev = {r["id"]: r for r in previous or []}
    king = [r for r in records if r.get("county") == "King" and r.get("parcel")]
    pages: dict[str, list[dict] | None] = {}       # parcel -> assessor pictures (None = failed)
    failed = 0
    for r in king:
        p = r["parcel"]
        if p in pages or not has_building(r):
            continue
        if page_html is not None:
            got = page_html.get(p)
            pages[p] = assessor_images(got, p) if got is not None else None
            failed += got is None
            continue
        try:
            pages[p] = assessor_images(fetch(king_assessor_url(p)), p)
        except Exception:
            pages[p] = None
            failed += 1
        if delay:
            time.sleep(delay)
    with_images = photos = 0
    for r in king:
        imgs = map_images(r["parcel"], r.get("bbox"), r.get("present_use") == "Condominium unit")
        assessor = pages.get(r["parcel"])
        if assessor is None:   # not checked, or the page failed: keep last run's
            assessor = [i for i in prev.get(r["id"], {}).get("images", [])
                        if i.get("kind") in ("photo", "sketch")]
        photos += bool(assessor)
        r["images"] = assessor[:1] + imgs + assessor[1:]   # building photo leads, if any
        with_images += bool(r["images"])
    status = {"ok": True, "listings": len(king), "with_images": with_images,
              "with_assessor_photos": photos, "assessor_pages": len(pages)}
    if failed:
        status["error"] = f"{failed} assessor pages could not be read; kept previous pictures"
    return status
