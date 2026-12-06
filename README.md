# Off Market Properties

A property search for Washington State focused on deals the big portals miss:
pre-foreclosures, trustee and sheriff sales, tax foreclosure auctions, county
tax-title and surplus land, and bank-owned homes. Filters cover the usual
price, beds and size, plus land buildability, utilities (power, water, sewer,
internet, gas) and price compared with similar sales.

## What's here

| Path | What it is |
|---|---|
| `web/index.html` | The site: search, filters, list and map views, property detail with pictures. Loads `data/listings.json`. No build step; serve the repo folder (for example `python -m http.server`) and open `/web/`. |
| `collector/` | Python (standard library only) that pulls real listings from public county sources into `data/listings.json`. |
| `collector/sources/` | One module per source. Each has `parse()` (pure, tested with fixtures) and `collect()` (does the download). |
| `collector/enrich/` | Steps that run after the sources. `king_assessor.py` joins each King County parcel to the assessor's records; `wa_parcels.py` joins every other county's parcels to the statewide parcel layer. |
| `collector/counties.py` | All 39 Washington counties: FIPS numbers, which have sale lists here, and why the others don't yet. Written to `data/coverage.json`, which the site shows under the results. |
| `tests/` | Unit tests for the parsers, using saved sample pages in `tests/fixtures/`. |
| `.github/workflows/collect.yml` | Runs the tests and the collector once a day at 8:00 am Eastern Standard Time (13:00 UTC; 9:00 am during daylight saving time) on GitHub Actions and commits any new data. |
| `data/` | Output: `listings.json` (all records), `sources.json` (when each source last ran, how many rows, or the error) and `coverage.json` (per-county coverage). |

## Sources

| Key | County | What | Status |
|---|---|---|---|
| `king-foreclosure` | King | Parcels in property-tax foreclosure, from the county's open data API (dataset `nx4x-daw6`). The auction date (first offer, plus the second and third offer dates) is read from the Treasury's auctions page. | Running daily |
| `king-tax-title` | King | Tax-title and surplus property the county is selling directly (parcel, address, price). | Running daily |
| `thurston-foreclosure` | Thurston | The Treasurer's tax foreclosure list (PDF): parcel, address, delinquent taxes by year (summed as the minimum-bid floor) and the auction start date (January 11, 2027 on Bid4Assets). Owner names are not kept. | Running daily |
| `thurston-tax-title` | Thurston | The Treasurer's tax-title list (PDF), sold by application. Only parcels listed as land are kept; road strips, easements, mineral rights, underwater parcels and parcels marked "no applications accepted" are left out. | Running daily |
| `okanogan-foreclosure` | Okanogan | The Treasurer's foreclosure list (Word file) with the minimum bid, less the parcels on its redeemed list; auction dates, including the reopening for unsold parcels, from the public notice. | Running daily |
| `kitsap-tax-title` | Kitsap | The Treasurer's tax-title inventory (PDF), sold by application. The county last updated it in February 2023, so each listing says to confirm it's still for sale. | Running daily |

### All of Washington

Every county's parcels can be joined and pictured; what differs is whether the county posts a
sale list we can read. `collector/counties.py` records this for all 39 counties, and the site
lists it under the results ("Counties covered"). As of December 2026:

- Covered: King, Thurston, Okanogan, Kitsap (tax-title).
- Checked, no readable list: Pierce (its website refuses automated requests), Snohomish and
  Walla Walla (lists only on Bid4Assets or GovEase), Chelan and Kitsap foreclosures (lists only
  on Public Surplus, which doesn't allow automated access), Franklin (a scanned court order),
  Clark (list posted in December), Clallam (auction already held), Spokane (no list found).
- Not checked yet: the other 27 counties.

Adding a county is one module in `collector/sources/` that returns listings with the county's
name and its own parcel numbers, plus its entry in `counties.py`. The statewide parcel join,
pictures and availability rules need no changes.

### Statewide parcel join (`wa-parcels`)

Listings outside King County are joined to WaTech's
[Current Parcels](https://geo.wa.gov/datasets/wa-geoservices::current-parcels) layer, which
merges all 39 county assessors' parcels (refreshed yearly). Matched on county FIPS number and the
county's own parcel number, it gives the situs address, city and ZIP, the Department of Revenue
land use code (mapped to property type and present use), land and building values, lot size
from the parcel outline, the map point, and a link to the county assessor's record. If the layer
can't be reached, last run's values are kept.
### Assessor join (`king-assessor`)

After the sources run, every King County parcel is joined to:

- **The assessor's parcel map** (`gismaps.kingcounty.gov`, KingCo_PropertyInfo layer 2): address,
  city, property type (from the assessor's present use), lot size, assessed value (land plus
  improvements), zoning, and a map point at the center of the parcel outline. Condo units have
  no outline of their own, so they get their building's address and map point, but not its
  lot size or value. Parcels outside a city show as "Unincorporated King County".
- **The Treasurer's Certificate of Delinquency** (PDF linked from the county's tax foreclosure
  auctions page): the taxes, interest and penalties owed on each foreclosure parcel. The
  auction's minimum bid is that amount plus foreclosure costs, so listings show it as
  "taxes owed (minimum bid is at least this)". The exact minimum bids are only on the county's
  auction vendor's site, which does not allow automated access. Reading the PDF needs
  `pdftotext` (`apt-get install poppler-utils`); without it the rest of the join still runs.

Fields a source already filled (a county sale page's own price or address) are kept. If either
lookup fails, the last run's joined values are kept. `data/sources.json` records how many
parcels joined, how many are on the map and how many have taxes owed.

### Deeds (`king-deeds`) and availability

The site shows only listings that can be bought now. To tell, the collector reads each King County
parcel's assessor page (the same pages the pictures step uses) and looks at its Sales History:

- a deed from the King County Treasury after the auction is a **tax deed**: sold at the auction,
  or, if the buyer is King County, nobody bid and the county took it;
- any other deed recorded after the parcel went on the foreclosure list means **the owner sold
  it**, which ends the foreclosure.

Only the date, instrument, recording link and whether the county was the buyer are kept;
buyer and seller names are not stored.

`collector/availability.py` then marks each listing `available` (with the reason in
`availability`):

| Listing | Available when |
|---|---|
| Tax foreclosure | no deed since the list, and the auction is still ahead (or its date isn't posted). Once the auction has ended with no deed, the owner most likely paid the taxes. |
| County tax-title / surplus | the county's sales page still offers it and doesn't mark it pending |

Listings that aren't available stay in `data/listings.json` with their reason; the site leaves
them out and says how many it didn't show.

### Pictures (`king-images`)

Each King County listing gets pictures, shown in a gallery on the listing:

- **Aerial photo, 2025**, **terrain** (lidar hillshade with 5 ft / 10 ft elevation contours) and
  **aerial photo, 1936**, each centered on the parcel with its outline drawn in yellow. These are
  image URLs on the county's GIS server (`gismaps.kingcounty.gov` map exports), so the collector
  stores links, not image files.
- **Building photo** and **floor plan sketch** from the assessor's property page, when the
  assessor has them. Only parcels with a building are checked (one page each, half a second
  apart). If a page can't be read, the last run's pictures are kept.

**Google Street View.** Listings with a real street address (not an approximate one like
"355XX 312th Way SE") show a Street View photo first, once a Google Maps Platform key is set in
`web/config.js`; that file explains how to create one and lock it to this site and the Street
View Static API. The photo is loaded by the visitor's browser from Google and is never stored
here. Addresses Google has no photo for are dropped from the gallery automatically. Every
listing also links to Google Maps and Street View, which needs no key.

**Pictures on the listing cards.** Each card in the results shows the listing's lead picture:
the assessor's building photo when there is one, otherwise the 2025 aerial with the parcel
outlined. Cards load half-size images, and only as they scroll into view. Street View is not
used on cards unless `streetViewOnCards` is turned on in `web/config.js`, because every card
shown would be a billed Google request.

Outside King County, pictures come from the USGS National Map (`wa-images`): an aerial photo
(USDA NAIP), a USGS topographic map and a lidar hillshade, each with the parcel outline drawn on
top as an SVG image. USGS imagery is cached to about 2.4 m a pixel, so these show more of the
surroundings than King County's.

Recorded land surveys (Records of Survey) are filed with the county Recorder and aren't
available through a public API, so they aren't included; the "Open county map" link on each
picture opens the county's parcel viewer, which has more map layers.

## Map

The map view is a tiled web map: OpenStreetMap streets, or aerial photos. The aerial layer is
USGS National Map imagery for the whole state (it stops at zoom 16; closer in, those tiles are
stretched), with King County's sharper 2025 photos on top inside King County. There are no on-map zoom or
pan buttons: drag to pan, scroll, double-click (Shift to zoom out) or pinch to zoom, or use the
arrow keys (Shift for bigger steps, + and − to zoom). Tiles load straight from
`tile.openstreetmap.org`, `basemap.nationalmap.gov` and `gismaps.kingcounty.gov` in the visitor's browser; the
[OpenStreetMap tile policy](https://operations.osmfoundation.org/policies/tiles/) allows light
use like this with the attribution shown on the map.

Planned next: sale lists for the 27 counties not checked yet; notices of
trustee's sale from county auditor recordings.

## Run it

```sh
python -m unittest discover -s tests -t .   # tests, no network needed
python -m collector.run                      # all sources
python -m collector.run --only king-tax-title
python -m collector.run --no-enrich          # skip the parcel joins and pictures
```

A failing source never stops the others; check `data/sources.json` for errors.

## Notes on the data

- Deeds are checked against the assessor only in King County. Elsewhere the
  county's own list is the record: counties drop parcels as owners redeem them,
  and a listing leaves the site once its auction's last day has passed.
- Parcels in tax foreclosure can be redeemed by the owner up to the day before
  the auction, so many listings disappear before sale day.
- Everything is sold as is. Each record carries `source_url` so a person can
  check it against the county's own page.
- Some county lists carry reuse restrictions (for example, "not to be used for
  commercial purposes"). Check each source's terms before using the data
  beyond personal research.
