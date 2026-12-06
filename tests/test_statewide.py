"""Sources and steps outside King County."""
import io
import json
import pathlib
import unittest
import zipfile
from datetime import date

from collector import availability, counties, docs
from collector.enrich import wa_images, wa_parcels
from collector.sources import kitsap, okanogan, thurston

FIX = pathlib.Path(__file__).parent / "fixtures"


class Thurston(unittest.TestCase):
    def test_list_link_and_date(self):
        url, updated = thurston.list_link((FIX / "thurston_page.html").read_text())
        self.assertEqual(url, "https://www.thurstoncountywa.gov/media/34784")
        self.assertEqual(updated, "2026-12-03")
        self.assertEqual(thurston.tax_title_link((FIX / "thurston_page.html").read_text()),
                         "https://www.thurstoncountywa.gov/media/24794")

    def test_parse_foreclosure(self):
        rows = thurston.parse_foreclosure((FIX / "thurston_foreclosure.txt").read_text(), "L", "2026-12-03")
        self.assertEqual([r.parcel for r in rows], ["09300050000", "09680077001", "92045000000"])
        first = rows[0]
        self.assertEqual(first.sale, "2027-01-11")
        self.assertEqual(first.price, 6055.33)          # 3,261.43 + 2,793.90
        self.assertEqual(first.address, "311 Division St NW Olympia")
        self.assertEqual(rows[2].address, "")           # "Not Available"
        self.assertEqual(rows[2].price, 1913.92 + 0.10)  # three years summed
        self.assertTrue(all(r.deal == "taxAuction" and r.county == "Thurston" for r in rows))
        self.assertNotIn("SAMPLE OWNER", json.dumps([r.to_dict() for r in rows]))

    def test_parse_tax_title_keeps_open_land_only(self):
        rows = thurston.parse_tax_title((FIX / "thurston_tax_title.txt").read_text())
        parcels = [r.parcel for r in rows]
        self.assertIn("09010043000", parcels)           # land
        self.assertNotIn("09010022010", parcels)        # encumbered road
        self.assertNotIn("09570004002", parcels)        # underwater
        self.assertNotIn("09860036000", parcels)        # land, but no applications accepted
        r = rows[parcels.index("09010043000")]
        self.assertEqual((r.deal, r.type, r.acres, r.address), ("taxTitle", "land", 0.1, "3300 block Libby Rd"))
        self.assertIn("$917.29", r.notes)


class Okanogan(unittest.TestCase):
    def test_links_pick_newest_year(self):
        files = okanogan.year_links((FIX / "okanogan_page.html").read_text())
        self.assertTrue(files["parcels"].endswith("/9156/2026-FORECLOSURE-PARCELS"))
        self.assertTrue(files["redeemed"].endswith("/9157/2026-Foreclosure-Redeemed"))
        self.assertIn("/9221/", files["notice"])

    def test_sale_dates_include_reopening(self):
        self.assertEqual(okanogan.sale_dates((FIX / "okanogan_notice.txt").read_text()),
                         ("2026-11-16", "2026-12-08"))

    def test_parse_drops_redeemed(self):
        gone = okanogan.redeemed((FIX / "okanogan_redeemed.txt").read_text())
        self.assertIn("3827134005", gone)               # "3827134005- 11-13-2026"
        self.assertEqual(len(gone), 6)
        rows = okanogan.parse((FIX / "okanogan_parcels.txt").read_text(), gone, "2026-11-16", "2026-12-08")
        self.assertEqual([(r.parcel, r.price) for r in rows], [("0800012500", 1795.5)])
        self.assertIn("offered again until December 8, 2026", rows[0].status)
        self.assertNotIn("SAMPLE", json.dumps(rows[0].to_dict()))


class Kitsap(unittest.TestCase):
    def test_parse(self):
        rows = kitsap.parse((FIX / "kitsap_tax_title.txt").read_text())
        by = {r.parcel: r for r in rows}
        self.assertIn("052401-4-162-2008", by)
        self.assertIn("5515-000-029-0004", by)          # second parcel number style
        self.assertEqual(by["052401-4-162-2008"].address, "2932 Erlands Point Rd NW")
        self.assertEqual(by["052401-4-162-2008"].acres, 0.98)
        self.assertNotIn("172401-4-004-2006", by)       # Kitsap Lake, no acreage
        self.assertEqual(by["3749-001-001-0007"].city, "Bremerton")
        self.assertTrue(all(r.list_date == "2023-02-10" for r in rows))


class Docs(unittest.TestCase):
    def test_docx_text(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("word/document.xml", '<w:document><w:body><w:p><w:r><w:t>Parcel </w:t></w:r>'
                       '<w:r><w:t xml:space="preserve">Number: 1</w:t></w:r></w:p><w:p><w:r><w:t>A &amp; B</w:t>'
                       '</w:r></w:p></w:body></w:document>')
        self.assertEqual(docs.docx_text(buf.getvalue()), "Parcel Number: 1\nA & B")


class WaParcels(unittest.TestCase):
    def records(self):
        return [{"id": "t:1", "county": "Thurston", "parcel": "09300050000", "type": "unknown",
                 "address": "311 DIVISION ST NW OLYMPIA", "city": "", "notes": "From the list."},
                {"id": "t:2", "county": "Thurston", "parcel": "09010043000", "type": "land",
                 "address": "3300 block Libby Rd", "city": "", "acres": 0.1, "notes": ""},
                {"id": "k:1", "county": "King", "parcel": "187140-0205"}]

    def test_run_joins_by_county_and_parcel(self):
        calls = []

        def get(url, data):
            calls.append(data["where"])
            return json.loads((FIX / "wa_parcels.json").read_text())
        recs = self.records()
        status, rings = wa_parcels.run(recs, get=get)
        self.assertEqual(calls, ["FIPS_NR='067' AND ORIG_PARCEL_ID IN ('09010043000','09300050000')"])
        self.assertEqual((status["joined"], status["mapped"], status["ok"]), (2, 2, True))
        house = recs[0]
        self.assertEqual((house["address"], house["city"], house["zip"], house["type"]),
                         ("311 Division St NW", "Olympia", "98502", "house"))
        self.assertEqual(house["assessed_value"], 291400)
        self.assertAlmostEqual(house["acres"], 0.12)
        self.assertAlmostEqual(house["lat"], 47.048, places=2)
        self.assertIn("tcproperty.co.thurston.wa.us", house["parcel_url"])
        self.assertIn("statewide parcel layer", house["notes"])
        self.assertEqual(recs[1]["address"], "3300 block Libby Rd")   # no situs: keep the list's
        self.assertEqual(recs[1]["acres"], 0.1)
        self.assertNotIn("lat", recs[2])                               # King is joined elsewhere
        self.assertEqual(set(rings), {"t:1", "t:2"})

    def test_failure_keeps_previous(self):
        prev = [dict(self.records()[0], lat=47.0, lng=-122.9, address="311 Division St NW", city="Olympia")]

        def get(url, data):
            raise RuntimeError("down")
        recs = self.records()
        status, rings = wa_parcels.run(recs, prev, get=get)
        self.assertFalse(status["ok"])
        self.assertEqual(recs[0]["lat"], 47.0)
        self.assertEqual(rings, {})

    def test_land_use(self):
        self.assertEqual(wa_parcels.property_type(91, 0), "land")
        self.assertEqual(wa_parcels.property_type(91, 50000), "unknown")
        self.assertEqual(wa_parcels.property_type(14, 0), "condo")
        self.assertEqual(wa_parcels.present_use(55), "Commercial (retail or wholesale)")


class WaImages(unittest.TestCase):
    def test_pictures_and_outline(self):
        ring = [[[-122.8681, 47.0789], [-122.8666, 47.0789], [-122.8666, 47.0790], [-122.8681, 47.0790], [-122.8681, 47.0789]]]
        recs = [{"id": "t:1", "county": "Thurston", "bbox": [-122.8681, 47.0789, -122.8666, 47.0790], "parcel_url": "u"},
                {"id": "t:2", "county": "Thurston"}]
        prev = [{"id": "t:2", "images": [{"kind": "aerial", "layers": ["old"]}]}]
        status = wa_images.run(recs, {"t:1": ring}, prev)
        self.assertEqual([i["kind"] for i in recs[0]["images"]], ["aerial", "topo", "terrain"])
        aerial = recs[0]["images"][0]["layers"]
        self.assertIn("USGSImageryOnly/MapServer/export", aerial[0])
        self.assertTrue(aerial[1].startswith("data:image/svg+xml,"))
        self.assertNotIn("#", aerial[1])                # would end the URL
        self.assertIn("%23FFD60A", aerial[1])
        self.assertEqual(recs[1]["images"], prev[0]["images"])
        self.assertEqual((status["with_images"], status["kept_previous"]), (2, 1))


class StatewideAvailability(unittest.TestCase):
    TODAY = date(2026, 12, 6)

    def test_reopened_auction(self):
        ok, why = availability.check({"deal": "taxAuction", "county": "Okanogan", "sale": "2026-11-16",
                                      "sale_end": "2026-12-08"}, self.TODAY)
        self.assertTrue(ok)
        self.assertIn("offered again until December 8, 2026", why)
        ok, _ = availability.check({"deal": "taxAuction", "sale": "2026-11-16", "sale_end": "2026-12-08"},
                                   date(2026, 12, 9))
        self.assertFalse(ok)

    def test_old_tax_title_list(self):
        ok, why = availability.check({"deal": "taxTitle", "county": "Kitsap", "list_date": "2023-02-10"}, self.TODAY)
        self.assertTrue(ok)
        self.assertIn("last updated February 10, 2023", why)

    def test_county_named(self):
        ok, why = availability.check({"deal": "taxAuction", "county": "Thurston", "transfer": {
            "kind": "tax_deed_county", "date": "2027-02-01", "instrument": "TD"}}, self.TODAY)
        self.assertIn("Thurston County took ownership", why)


class Coverage(unittest.TestCase):
    def test_all_counties(self):
        c = counties.coverage()
        self.assertEqual(len(c), 39)
        self.assertEqual(len({x["fips"] for x in c}), 39)
        covered = {x["county"] for x in c if x["covered"]}
        self.assertEqual(covered, {"King", "Thurston", "Okanogan", "Kitsap"})
        self.assertTrue(all(x["note"] for x in c))


if __name__ == "__main__":
    unittest.main()
