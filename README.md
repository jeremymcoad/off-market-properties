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
| `tests/` | Unit tests for the parsers, using saved sample pages in `tests/fixtures/`. |
| `.github/workflows/collect.yml` | Runs the tests and the collector once a day on GitHub Actions and commits any new data. |
| `data/` | Output: `listings.json` (all records) and `sources.json` (when each source last ran, how many rows, or the error). |

## Sources

| Key | County | What | Status |
|---|---|---|---|
| `king-foreclosure` | King | Parcels in property-tax foreclosure, from the county's open data API (dataset `nx4x-daw6`). Parcel numbers only for now. | Written and unit-tested; not yet run against the live API |
| `king-tax-title` | King | Tax-title and surplus property the county is selling directly (parcel, address, price). | Written and unit-tested; not yet run against the live page |

Planned next: Pierce, Snohomish and Kitsap tax foreclosure and tax-title
lists; Bid4Assets auction listings for those counties; notices of trustee's
sale from county auditor recordings; then joining assessor data (address,
property type, lot size, coordinates) onto each parcel so listings can show
on the map.

## Run it

```sh
python -m unittest discover -s tests -t .   # tests, no network needed
python -m collector.run                      # all sources
python -m collector.run --only king-tax-title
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
