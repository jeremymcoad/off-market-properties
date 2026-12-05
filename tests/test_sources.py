import json
import pathlib
import unittest

from collector.schema import Listing, king_parcel
from collector.sources import king_foreclosure, king_tax_title

FIX = pathlib.Path(__file__).parent / "fixtures"


class KingParcel(unittest.TestCase):
    def test_formats(self):
        self.assertEqual(king_parcel("1871400205"), "187140-0205")
        self.assertEqual(king_parcel("187140-0205"), "187140-0205")
        with self.assertRaises(ValueError):
            king_parcel("12345")


class KingForeclosure(unittest.TestCase):
    def test_parse_dedupes_and_skips_bad_rows(self):
        rows = king_foreclosure.parse(json.loads((FIX / "king_foreclosure.json").read_text()))
        self.assertEqual([r.parcel for r in rows], ["012105-9036", "012406-9051", "187140-0205"])
        self.assertTrue(all(r.deal == "taxAuction" and r.county == "King" for r in rows))
        self.assertIn("ParcelNbr=0121059036", rows[0].source_url)

    def test_list_date_in_status(self):
        self.assertEqual(king_foreclosure.list_date({"rowsUpdatedAt": 1770595200}), "2026-02-09")
        rows = king_foreclosure.parse([{"parcels": "1871400205"}], "2026-02-09")
        self.assertIn("list updated 2026-02-09", rows[0].status)


class KingTaxTitle(unittest.TestCase):
    def test_parse_blocks(self):
        rows = king_tax_title.parse((FIX / "king_tax_title.html").read_text())
        self.assertEqual(len(rows), 3)
        pending, land, qa = rows
        self.assertEqual(pending.status, "Pending sale")
        self.assertEqual(land.parcel, "187140-0205")
        self.assertEqual(land.price, 225000)
        self.assertEqual(land.type, "land")
        self.assertEqual(land.city, "Enumclaw")
        self.assertEqual(land.address, "355XX 312th Way SE")
        self.assertIsNone(qa.price)
        self.assertEqual(qa.city, "Seattle")

    def test_empty_page_gives_no_rows(self):
        self.assertEqual(king_tax_title.parse("<html><p>No properties right now</p></html>"), [])


class Schema(unittest.TestCase):
    def test_rejects_unknown_deal(self):
        with self.assertRaises(ValueError):
            Listing(id="x", source="x", source_url="", county="King", parcel="1", deal="nope")


if __name__ == "__main__":
    unittest.main()
