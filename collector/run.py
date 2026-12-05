"""Run every source and write data/listings.json.

Usage:  python -m collector.run            (from the repo root)
        python -m collector.run --only king-foreclosure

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
    out_path.write_text(json.dumps(listings, indent=1) + "\n")
    status_path.write_text(json.dumps(status, indent=1, sort_keys=True) + "\n")
    print(f"wrote {len(listings)} listings to {out_path.relative_to(ROOT)}")
    return 0 if ok_any else 1


if __name__ == "__main__":
    sys.exit(main())
