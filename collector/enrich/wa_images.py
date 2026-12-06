"""Pictures for listings outside King County, from the USGS National Map.

Runs after wa_parcels, which gives each listing its parcel outline. Each
picture is an export of a USGS map service around the parcel, with the
parcel outline drawn on top as a small SVG image (a data: URL) of the same
size, so the site stacks them like the King County pictures.
- Aerial photo: USGSImageryOnly (USDA NAIP orthophotos, cached to about
  2.4 m a pixel, so these show more of the surroundings than King's)
- Topographic map: USGSTopo (contours, roads, streams, place names)
- Terrain: 3D Elevation Program lidar hillshade
The browser loads the images directly; the collector only writes the URLs.
If a parcel's outline could not be fetched this run, last run's pictures
are kept.
"""
from __future__ import annotations

import json
import urllib.parse

from .king_images import SIZE, mercator, view_box

STEP = "wa-images"
NATIONAL_MAP = "https://basemap.nationalmap.gov/arcgis/rest/services/"
ELEVATION = "https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer/exportImage"
AERIAL_CREDIT = "Aerial imagery: USGS National Map, USDA NAIP"
TOPO_CREDIT = "Topographic map: USGS National Map"
TERRAIN_CREDIT = "Hillshade: USGS 3D Elevation Program lidar"
OUTLINE = "#FFD60A"
# USGS imagery is cached to about 2.4 m a pixel, so small lots are shown with
# more of their surroundings than in King County, where photos are sharper.
MIN_SPAN = 400.0   # metres


def _bbox(box: list[float]) -> str:
    return ",".join(str(v) for v in box)


def export_url(service: str, box: list[float]) -> str:
    q = {"bbox": _bbox(box), "bboxSR": "3857", "imageSR": "3857", "size": f"{SIZE[0]},{SIZE[1]}",
         "format": "jpg", "f": "image"}
    return NATIONAL_MAP + service + "/MapServer/export?" + urllib.parse.urlencode(q)


def hillshade_url(box: list[float]) -> str:
    q = {"bbox": _bbox(box), "bboxSR": "3857", "imageSR": "3857", "size": f"{SIZE[0]},{SIZE[1]}",
         "format": "jpgpng", "renderingRule": json.dumps({"rasterFunction": "Hillshade Gray"}),
         "f": "image"}
    return ELEVATION + "?" + urllib.parse.urlencode(q)


def outline_svg(rings: list, box: list[float]) -> str:
    """Parcel outline (rings in degrees) as an SVG data URL over `box` (mercator metres)."""
    w, h = SIZE
    sx, sy = w / (box[2] - box[0]), h / (box[3] - box[1])
    paths = []
    for ring in rings:
        pts = []
        for lng, lat in ring:
            x, y = mercator(lng, lat)
            pts.append(f"{(x - box[0]) * sx:.1f} {(box[3] - y) * sy:.1f}")
        if len(pts) > 2:
            paths.append("M" + " L".join(pts) + "Z")
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
           f'<path d="{" ".join(paths)}" fill="none" stroke="{OUTLINE}" stroke-width="3" '
           'stroke-linejoin="round"/></svg>')
    return "data:image/svg+xml," + urllib.parse.quote(svg, safe=" :/=\"'.,-")


def map_images(rings: list, bbox: list[float], link: str = "") -> list[dict]:
    box = view_box(bbox, MIN_SPAN)
    outline = outline_svg(rings, box)
    return [
        {"kind": "aerial", "title": "Aerial photo. Parcel outlined in yellow.",
         "layers": [export_url("USGSImageryOnly", box), outline], "credit": AERIAL_CREDIT,
         "link": link, "link_label": "Assessor record"},
        {"kind": "topo", "title": "Topographic map with contours, roads and streams. Parcel outlined.",
         "layers": [export_url("USGSTopo", box), outline], "credit": TOPO_CREDIT,
         "link": link, "link_label": "Assessor record"},
        {"kind": "terrain", "title": "Terrain: lidar hillshade. Parcel outlined.",
         "layers": [hillshade_url(box), outline], "credit": TERRAIN_CREDIT,
         "link": link, "link_label": "Assessor record"},
    ]


def run(records: list[dict], rings: dict[str, list], previous: list[dict] | None = None) -> dict:
    prev = {r["id"]: r for r in previous or []}
    listings = with_images = kept = 0
    for r in records:
        if r.get("county") == "King":
            continue
        listings += 1
        ring = rings.get(r["id"])
        if ring and r.get("bbox"):
            r["images"] = map_images(ring, r["bbox"], r.get("parcel_url", ""))
        elif prev.get(r["id"], {}).get("images"):
            r["images"] = prev[r["id"]]["images"]
            kept += 1
        with_images += bool(r.get("images"))
    status = {"ok": True, "listings": listings, "with_images": with_images}
    if kept:
        status["kept_previous"] = kept
    return status
