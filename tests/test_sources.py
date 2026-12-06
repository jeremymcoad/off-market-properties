import json
import pathlib
import unittest

from collector import availability
from collector.enrich import king_assessor, king_images, king_records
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


class KingAuctionDates(unittest.TestCase):
    AUCTION = {"action": "2025", "offers": ["2026-09-09", "2026-09-16", "2026-09-23"]}

    def test_parse_auction_page(self):
        self.assertEqual(king_foreclosure.parse_auction((FIX / "king_auctions.html").read_text()), self.AUCTION)
        self.assertEqual(king_foreclosure.parse_auction("<p>Dates coming soon</p>"), {})

    def test_sale_date_and_status(self):
        from datetime import date
        before = king_foreclosure.parse([{"parcels": "1871400205"}], "2026-06-23", self.AUCTION, date(2026, 8, 1))
        self.assertEqual(before[0].sale, "2026-09-09")
        self.assertIn("auction starts September 9, 2026", before[0].status)
        self.assertIn("September 16, 2026 and September 23, 2026", before[0].status)
        after = king_foreclosure.parse([{"parcels": "1871400205"}], "2026-06-23", self.AUCTION, date(2026, 12, 6))
        self.assertIn("was held September 9, 2026 to September 23, 2026", after[0].status)
        self.assertIn("may have been sold", after[0].status)
        none = king_foreclosure.parse([{"parcels": "1871400205"}], "2026-06-23")
        self.assertIsNone(none[0].sale)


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

    def test_island_is_not_land(self):
        page = "<p>Harbor Island/Former Fisher Mills</p><p>Parcel Number 766670-3020</p><p>3235 16th Ave SW</p>"
        self.assertEqual(king_tax_title.parse(page)[0].type, "unknown")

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
        self.assertEqual(fc["zip"], "98042")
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


class KingImages(unittest.TestCase):
    BBOX = [-122.120936, 47.336601, -122.120413, 47.338394]

    def test_view_box_is_padded_and_4_by_3(self):
        x0, y0, x1, y1 = king_images.view_box(self.BBOX)
        self.assertAlmostEqual((x1 - x0) / (y1 - y0), 4 / 3, places=3)
        px0, py0 = king_images.mercator(self.BBOX[0], self.BBOX[1])
        px1, py1 = king_images.mercator(self.BBOX[2], self.BBOX[3])
        self.assertTrue(x0 < px0 and x1 > px1 and y0 < py0 and y1 > py1)

    def test_map_images(self):
        imgs = king_images.map_images("012105-9036", self.BBOX)
        self.assertEqual([i["kind"] for i in imgs], ["aerial", "terrain", "historic"])
        self.assertIn("KingCo_Aerial_2025", imgs[0]["layers"][0])
        self.assertIn("PIN%3D%270121059036%27", imgs[0]["layers"][-1])     # outline of this parcel
        self.assertEqual(len(imgs[1]["layers"]), 3)                         # hillshade, contours, outline
        self.assertEqual(king_images.map_images("012105-9036", None), [])

    def test_condo_outlines_building(self):
        imgs = king_images.map_images("142000-0290", self.BBOX, building=True)
        self.assertIn("PIN%3D%271420000000%27", imgs[0]["layers"][-1])

    def test_assessor_images(self):
        imgs = king_images.assessor_images((FIX / "king_assessor_page.html").read_text(), "022202-9066")
        self.assertEqual([i["kind"] for i in imgs], ["photo", "sketch"])
        self.assertEqual(imgs[0]["layers"], [king_images.ASSESSOR_BASE + "MediaHandler.aspx?Media=2945013"])
        self.assertIn("ParcelNbr=0222029066", imgs[0]["link"])

    def test_run_orders_pictures_and_keeps_old_photos_on_failure(self):
        page = (FIX / "king_assessor_page.html").read_text()
        recs = [{"id": "a", "county": "King", "parcel": "022202-9066", "type": "house",
                 "improvement_value": 1.0, "bbox": self.BBOX},
                {"id": "b", "county": "King", "parcel": "012105-9036", "type": "land",
                 "improvement_value": 0.0, "bbox": self.BBOX}]
        calls = []
        res = king_images.run(recs, fetch=lambda u: calls.append(u) or page, delay=0)
        self.assertEqual(len(calls), 1)                      # vacant land: no assessor page
        self.assertEqual([i["kind"] for i in recs[0]["images"]],
                         ["photo", "aerial", "terrain", "historic", "sketch"])
        self.assertEqual(res["with_assessor_photos"], 1)

        fresh = [dict(r, images=[]) for r in recs]
        def down(_):
            raise OSError("down")
        res = king_images.run(fresh, previous=recs, fetch=down, delay=0)
        self.assertEqual(fresh[0]["images"], recs[0]["images"])
        self.assertIn("error", res)


class KingDeeds(unittest.TestCase):
    def sales(self):
        return king_records.parse_sales((FIX / "king_sales_history.html").read_text())

    def test_parse_sales(self):
        s = self.sales()
        self.assertEqual([x["date"] for x in s], ["2026-11-19", "2014-12-12", "2005-03-01"])
        self.assertEqual(s[0]["instrument"], "DEED")
        self.assertEqual(king_records.parse_sales("<p>no table</p>"), [])

    def test_tax_deed_to_buyer_after_list(self):
        t = king_records.transfer_since(self.sales(), "2026-06-23")
        self.assertEqual((t["kind"], t["date"]), ("tax_deed_buyer", "2026-11-19"))
        self.assertIn("cfn=20261119000101", t["recording_url"])
        self.assertNotIn("buyer", t)                       # names are not kept

    def test_old_county_deed_ignored(self):
        self.assertIsNone(king_records.transfer_since(self.sales()[1:], "2026-06-23"))

    def test_county_took_it_and_owner_sale(self):
        county = [{"date": "2026-10-28", "recording": "1", "instrument": "DEED",
                   "seller": "KING COUNTY FINANCE AND TREASURY", "buyer": "KING COUNTY"}]
        self.assertEqual(king_records.transfer_since(county, "2026-06-23")["kind"], "tax_deed_county")
        owner = [{"date": "2026-08-18", "recording": "2", "instrument": "Warranty Deed",
                  "seller": "SOME OWNER", "buyer": "SOMEONE ELSE"}]
        self.assertEqual(king_records.transfer_since(owner, "2026-06-23")["kind"], "owner_sale")

    def test_run_keeps_previous_when_page_fails(self):
        recs = [{"id": "a", "county": "King", "deal": "taxAuction", "parcel": "012105-9036", "list_date": "2026-06-23"}]
        page = (FIX / "king_sales_history.html").read_text()
        res = king_records.run(recs, {"012105-9036": page})
        self.assertEqual((res["checked"], res["tax_deed_buyer"]), (1, 1))
        again = [dict(recs[0], transfer=None)]
        res = king_records.run(again, {"012105-9036": None}, previous=recs)
        self.assertEqual(again[0]["transfer"], recs[0]["transfer"])
        self.assertIn("error", res)


class Availability(unittest.TestCase):
    from datetime import date
    TODAY = date(2026, 12, 6)

    def check(self, **r):
        return availability.check(r, self.TODAY)

    def test_foreclosure(self):
        self.assertEqual(self.check(deal="taxAuction", transfer={"kind": "tax_deed_buyer", "date": "2026-11-19",
                                                                  "instrument": "DEED"})[0], False)
        ok, why = self.check(deal="taxAuction", sale="2026-09-09", sale_end="2026-09-23")
        self.assertFalse(ok)
        self.assertIn("ended September 23, 2026", why)
        self.assertTrue(self.check(deal="taxAuction", sale="2027-09-08", sale_end="2027-09-22")[0])
        self.assertTrue(self.check(deal="taxAuction")[0])          # date not posted yet

    def test_county_sales(self):
        self.assertTrue(self.check(deal="taxTitle", status="Offered by King County")[0])
        self.assertFalse(self.check(deal="taxTitle", status="Pending sale")[0])

    def test_apply_counts(self):
        recs = [{"deal": "taxTitle", "status": ""}, {"deal": "taxAuction", "sale": "2026-09-09"}]
        self.assertEqual(availability.apply(recs, self.TODAY), {"available": 1, "not_available": 1})
        self.assertEqual([r["available"] for r in recs], [True, False])


class KingImagesSharedPages(unittest.TestCase):
    def test_uses_pages_already_fetched(self):
        page = (FIX / "king_assessor_page.html").read_text()
        recs = [{"id": "a", "county": "King", "parcel": "022202-9066", "type": "house", "improvement_value": 1.0,
                 "bbox": [-122.1, 47.3, -122.09, 47.31]}]
        def no_fetch(_):
            raise AssertionError("should not download")
        king_images.run(recs, fetch=no_fetch, delay=0, page_html={"022202-9066": page})
        self.assertEqual(recs[0]["images"][0]["kind"], "photo")


class Schema(unittest.TestCase):
    def test_rejects_unknown_deal(self):
        with self.assertRaises(ValueError):
            Listing(id="x", source="x", source_url="", county="King", parcel="1", deal="nope")


if __name__ == "__main__":
    unittest.main()
