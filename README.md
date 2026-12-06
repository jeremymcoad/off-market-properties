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
| `collector/enrich/` | Steps that run after the sources. `king_assessor.py` joins each King County parcel to the assessor's records. |
| `tests/` | Unit tests for the parsers, using saved sample pages in `tests/fixtures/`. |
| `.github/workflows/collect.yml` | Runs the tests and the collector once a day on GitHub Actions and commits any new data. |
| `data/` | Output: `listings.json` (all records) and `sources.json` (when each source last ran, how many rows, or the error). |

## Sources

| Key | County | What | Status |
|---|---|---|---|
| `king-foreclosure` | King | Parcels in property-tax foreclosure, from the county's open data API (dataset `nx4x-daw6`). The auction date (first offer, plus the second and third offer dates) is read from the Treasury's auctions page. | Running daily |
| `king-tax-title` | King | Tax-title and surplus property the county is selling directly (parcel, address, price). | Running daily |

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

Recorded land surveys (Records of Survey) are filed with the county Recorder and aren't
available through a public API, so they aren't included; the "Open county map" link on each
picture opens the county's parcel viewer, which has more map layers.

## Map

The map view is a tiled web map: OpenStreetMap streets for the whole state, or King County's
2025 aerial photos (King County only, drawn over the street map). Drag, scroll, double-click,
pinch, the zoom buttons, the north/south/east/west pad, or the arrow keys (Shift for bigger
steps, + and − to zoom) all move the map. Tiles load straight from
`tile.openstreetmap.org` and `gismaps.kingcounty.gov` in the visitor's browser; the
[OpenStreetMap tile policy](https://operations.osmfoundation.org/policies/tiles/) allows light
use like this with the attribution shown on the map.

Planned next: Pierce, Snohomish and Kitsap tax foreclosure and tax-title
lists; Bid4Assets auction listings for those counties; notices of trustee's
sale from county auditor recordings; assessor joins for those counties.

## Run it

```sh
python -m unittest discover -s tests -t .   # tests, no network needed
python -m collector.run                      # all sources
python -m collector.run --only king-tax-title
python -m collector.run --no-enrich          # skip the assessor join
```

A failing source never stops the others; check `data/sources.json` for errors.

## Notes on the data

- Parcels in tax foreclosure can be redeemed by the owner up to the day before
  the auction, so many listings disappear before sale day.
- Everything is sold as is. Each record carries `source_url` so a person can
  check it against the county's own page.
- Some county lists carry reuse restrictions (for example, "not to be used for
  commercial purposes"). Check each source's terms before using the data
  beyond personal research.
