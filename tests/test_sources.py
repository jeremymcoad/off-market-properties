import json
import pathlib
import unittest

from collector.enrich import king_assessor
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


class KingAssessor(unittest.TestCase):
    def parcels(self):
        return king_assessor.parse_parcels(json.loads((FIX / "king_parcels.json").read_text()))

    def test_parse_parcels(self):
        p = self.parcels()
        land = p["012105-9036"]
        self.assertEqual(land["type"], "land")
        self.assertEqual(land["city"], "Unincorporated King County")
        self.assertEqual(land["acres"], 1.89)
        self.assertEqual(land["assessed_value"], 201000)
        self.assertEqual(land["zoning"], "RA-5")
        self.assertAlmostEqual(land["lat"], 47.3375, places=3)
        self.assertAlmostEqual(land["lng"], -122.1207, places=3)
        house = p["022202-9066"]
        self.assertEqual(house["type"], "house")
        self.assertEqual(house["address"], "19425 131st Ave SW")
        self.assertEqual(house["city"], "Vashon")            # postal city when unincorporated
        self.assertEqual(house["assessed_value"], 263000 + 866000)
        self.assertEqual(p["012406-9051"]["city"], "Sammamish")

    def test_property_types(self):
        t = king_assessor.property_type
        self.assertEqual(t("Vacant(Multi-family)"), "land")
        self.assertEqual(t("Condominium(Residential)"), "condo")
        self.assertEqual(t("Mobile Home"), "manufactured")
        self.assertEqual(t("Duplex"), "multifamily")
        self.assertEqual(t("Townhouse Plat"), "house")
        self.assertEqual(t("Warehouse"), "unknown")

    def test_names(self):
        self.assertEqual(king_assessor._title("15705 NE 18TH ST"), "15705 NE 18th St")
        self.assertEqual(king_assessor._title("SEATAC"), "SeaTac")

    def test_centroid_of_square(self):
        sq = [[[-122.0, 47.0], [-121.0, 47.0], [-121.0, 48.0], [-122.0, 48.0], [-122.0, 47.0]]]
        self.assertEqual(king_assessor.centroid(sq), (47.5, -121.5))

    def test_condo_unit_uses_building_location_only(self):
        units = king_assessor.condo_units(["142000-0290", "999999-0001"], self.parcels())
        self.assertEqual(list(units), ["142000-0290"])
        u = units["142000-0290"]
        self.assertEqual((u["type"], u["city"], u["address"]), ("condo", "Bellevue", "15705 NE 18th St"))
        self.assertIsNotNone(u["lat"])
        self.assertIsNone(u["assessed_value"])               # building value is not the unit's

    def test_parse_delinquency(self):
        owed = king_assessor.parse_delinquency((FIX / "king_delinquency.txt").read_text())
        self.assertEqual(owed, {"012105-9036": 10725.49, "182205-9132": 1234.00, "142000-0290": 10972.84})

    def test_certificate_link(self):
        html = '<a href="https://cdn.kingcounty.gov/x/2025-action/cert-of-delinquency.pdf?rev=1&amp;hash=2">C</a>'
        self.assertEqual(king_assessor.certificate_url(html),
                         "https://cdn.kingcounty.gov/x/2025-action/cert-of-delinquency.pdf?rev=1&hash=2")
        self.assertIsNone(king_assessor.certificate_url("<p>nothing</p>"))

    def test_apply_join(self):
        recs = [r.to_dict() for r in king_foreclosure.parse([{"parcels": "0121059036"}])]
        recs += [r.to_dict() for r in king_tax_title.parse((FIX / "king_tax_title.html").read_text())]
        res = king_assessor.apply(recs, self.parcels(), {"012105-9036": 10725.49, "187140-0205": 5.0})
        self.assertEqual(res, {"joined": 2, "priced": 1})
        fc = recs[0]
        self.assertEqual((fc["type"], fc["acres"], fc["price"]), ("land", 1.89, 10725.49))
        self.assertEqual(fc["price_label"], king_assessor.OWED_LABEL)
        self.assertIsNotNone(fc["lat"])
        tt = next(r for r in recs if r["parcel"] == "187140-0205")
        self.assertEqual(tt["price"], 225000)                # source's own price is kept
        self.assertEqual(tt["address"], "355XX 312th Way SE")  # and its own address
        self.assertIsNotNone(tt["lat"])
        # running twice does not repeat the note
        king_assessor.apply(recs, self.parcels())
        self.assertEqual(fc["notes"].count(king_assessor.JOIN_NOTE), 1)

    def test_carry_forward_when_join_fails(self):
        old = [r.to_dict() for r in king_foreclosure.parse([{"parcels": "0121059036"}])]
        king_assessor.apply(old, self.parcels(), {"012105-9036": 10725.49})
        new = [r.to_dict() for r in king_foreclosure.parse([{"parcels": "0121059036"}])]
        self.assertEqual(king_assessor.carry_forward(new, old), 1)
        self.assertEqual((new[0]["lat"], new[0]["price"], new[0]["type"]),
                         (old[0]["lat"], 10725.49, "land"))
        self.assertEqual(new[0]["notes"], old[0]["notes"])

    def test_carry_forward_price_when_only_certificate_fails(self):
        old = [r.to_dict() for r in king_foreclosure.parse([{"parcels": "0121059036"}])]
        king_assessor.apply(old, self.parcels(), {"012105-9036": 10725.49}, "https://x/cert.pdf")
        new = [r.to_dict() for r in king_foreclosure.parse([{"parcels": "0121059036"}])]
        king_assessor.apply(new, self.parcels())             # GIS worked, certificate did not
        king_assessor.carry_forward(new, old)
        self.assertEqual(new[0]["price"], 10725.49)
        self.assertEqual(new[0]["notes"], old[0]["notes"])


class Schema(unittest.TestCase):
    def test_rejects_unknown_deal(self):
        with self.assertRaises(ValueError):
            Listing(id="x", source="x", source_url="", county="King", parcel="1", deal="nope")


if __name__ == "__main__":
    unittest.main()
