# Off Market Properties

A property search for Washington State focused on deals the big portals miss:
pre-foreclosures, trustee and sheriff sales, tax foreclosure auctions, county
tax-title and surplus land, and bank-owned homes. Filters cover the usual
price, beds and size, plus land buildability, utilities (power, water, sewer,
internet, gas) and price compared with similar sales.

## What's here

| Path | What it is |
|---|---|
| `web/index.html` | Clickable prototype: search, filters, list and map views, property detail. Runs on **sample data**. Open the file in a browser; no build step. |
| `collector/` | Python (standard library only) that pulls real listings from public county sources into `data/listings.json`. |
| `collector/sources/` | One module per source. Each has `parse()` (pure, tested with fixtures) and `collect()` (does the download). |
| `collector/enrich/` | Steps that run after the sources. `king_assessor.py` joins each King County parcel to the assessor's records. |
| `tests/` | Unit tests for the parsers, using saved sample pages in `tests/fixtures/`. |
| `.github/workflows/collect.yml` | Runs the tests and the collector once a day on GitHub Actions and commits any new data. |
| `data/` | Output: `listings.json` (all records) and `sources.json` (when each source last ran, how many rows, or the error). |

## Sources

| Key | County | What | Status |
|---|---|---|---|
| `king-foreclosure` | King | Parcels in property-tax foreclosure, from the county's open data API (dataset `nx4x-daw6`). | Running daily |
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
