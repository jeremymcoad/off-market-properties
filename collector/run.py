"""Run every source and write data/listings.json.

Usage:  python -m collector.run            (from the repo root)
        python -m collector.run --only king-foreclosure
        python -m collector.run --no-enrich   (skip the assessor join)

One failing source never stops the others. data/sources.json records what
each source returned (or why it failed) so stale or broken sources are easy
to spot.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
import traceback

from . import availability
from .enrich import king_assessor, king_images, king_records
from .schema import now_iso
from .sources import king_foreclosure, king_tax_title

SOURCES = {
    king_foreclosure.SOURCE: king_foreclosure.collect,
    king_tax_title.SOURCE: king_tax_title.collect,
}

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", action="append", help="run just these source keys")
    ap.add_argument("--no-enrich", action="store_true",
                    help="skip joining parcels to assessor records and pictures")
    args = ap.parse_args(argv)

    DATA.mkdir(exist_ok=True)
    out_path, status_path = DATA / "listings.json", DATA / "sources.json"
    previous = json.loads(out_path.read_text()) if out_path.exists() else []
    by_source: dict[str, list[dict]] = {}
    for rec in previous:
        by_source.setdefault(rec["source"], []).append(rec)

    status: dict[str, dict] = json.loads(status_path.read_text()) if status_path.exists() else {}
    ok_any = False
    for key, fn in SOURCES.items():
        if args.only and key not in args.only:
            continue
        try:
            rows = [l.to_dict() for l in fn()]
            if rows:
                by_source[key] = rows  # replace this source's rows
            status[key] = {"ran_at": now_iso(), "ok": True, "count": len(rows),
                           "note": "" if rows else "returned no rows; kept previous data"}
            ok_any = True
            print(f"{key}: {len(rows)} listings")
        except Exception as exc:
            status[key] = {"ran_at": now_iso(), "ok": False, "count": 0, "error": str(exc)}
            print(f"{key}: FAILED - {exc}", file=sys.stderr)
            traceback.print_exc()

    listings = sorted((r for rows in by_source.values() for r in rows), key=lambda r: r["id"])

    def step(name: str, fn, summary) -> None:
        """Run one step after the sources; a failure is recorded, not fatal."""
        try:
            result = fn()
            status[name] = {"ran_at": now_iso(), **result}
            print(f"{name}: {summary(result)}" + (f" ({result['error']})" if result.get("error") else ""))
        except Exception as exc:
            status[name] = {"ran_at": now_iso(), "ok": False, "error": str(exc)}
            print(f"{name}: FAILED - {exc}", file=sys.stderr)
            traceback.print_exc()

    if not args.no_enrich:
        step(king_assessor.STEP, lambda: king_assessor.run(listings, previous),
             lambda r: f"joined {r['joined']} of {r['parcels']} parcels, {r['mapped']} on the map, "
                       f"{r['priced']} with taxes owed")
        pages: dict = {}
        def deeds():
            pages.update(king_records.fetch_pages(listings))
            return king_records.run(listings, pages, previous)
        step(king_records.STEP, deeds,
             lambda r: f"checked {r['checked']} foreclosure parcels: {r.get('tax_deed_buyer', 0)} sold at auction, "
                       f"{r.get('tax_deed_county', 0)} taken by the county, {r.get('owner_sale', 0)} sold by the owner")
        step(king_images.STEP, lambda: king_images.run(listings, previous, page_html=pages),
             lambda r: f"{r['with_images']} of {r['listings']} listings have pictures, "
                       f"{r['with_assessor_photos']} with assessor photos")
    step("availability", lambda: availability.apply(listings),
         lambda r: f"{r['available']} available to buy, {r['not_available']} not")

    out_path.write_text(json.dumps(listings, indent=1) + "\n")
    status_path.write_text(json.dumps(status, indent=1, sort_keys=True) + "\n")
    print(f"wrote {len(listings)} listings to {out_path.relative_to(ROOT)}")
    return 0 if ok_any else 1


if __name__ == "__main__":
    sys.exit(main())
