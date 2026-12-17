# bcdata evaluation (2026-12-17)

[bcdata](https://github.com/bcgov/bcdata_py) (bcgov, Apache-2.0, PyPI `bcdata`, tested at 0.21.0) is a Python
library and CLI for the DataBC WFS (`openmaps.gov.bc.ca`) and the BC Data Catalogue. This compares it with how our
scrapers fetch the same layers, to decide whether new Python scrapers should use it.

Installed with `uv venv` + `uv pip install bcdata` (pulls geopandas, pyarrow, shapely, pyproj, requests). It works
through the agent proxy with no settings. The comparison script is a one-off in the scratch folder; the numbers below
are what it printed.

## What was compared

1. **First Nation Community Locations** (`WHSE_HUMAN_CULTURAL_ECONOMIC.FN_COMMUNITY_LOCATIONS_SP`, 208 points), the
   layer `datascrapers/bc/indigenous/sync-bc-indigenous-sources.mjs` downloads with one WFS 1.0.0 GetFeature
   (`srsName=EPSG:4326`, `maxFeatures=50000`).
2. **Natural Resource Districts** (`WHSE_ADMIN_BOUNDARIES.ADM_NR_DISTRICTS_SPG`, 23 polygons, 168,740 vertices), used by
   the NR admin scrapers.
3. **Digital Road Atlas** in a Prince George box (`WHSE_BASEMAPPING.DRA_DGTL_ROAD_ATLAS_MPAR_SP`, lon -123.3..-122.2,
   lat 53.6..54.3: 44,473 lines), to test paging. Against a hand-written WFS 2.0 pager (`count=10000`, `startIndex`,
   `sortBy=OBJECTID`).

The two small layers' times are medians of 3 runs, the DRA box's of one, all from this container.

| layer | our request | `bcdata dump` | `bcdata dump --typed` | `bcdata parquet` |
|---|---|---|---|---|
| FN communities (208) | 0.5 s | 1.6 s | 1.6 s | 2.2 s |
| NR districts (23 polygons) | 1.1 s | 2.2 s | 2.6 s | 3.2 s |
| DRA box (44,473 lines) | 1.3 s, **10,000 returned** (one request); 14.9 s paged | 11.1 s | | 14.4 s (6.6 MB) |

## What matches

- **Features and ids**: the same 208 / 23 / 44,473 features with the same ids in every method.
- **Attributes**: `bcdata dump` returns exactly the properties the WFS returns (0 differing values). `--typed` only
  drops `SE_ANNO_CAD_DATA` (an always-null ArcSDE blob column) and types dates and whole numbers. The DRA box: all
  44,473 features' properties and geometries identical to the hand pager's.
- **Geometry**: `dump` and `parquet` are in BC Albers (EPSG:3005; `dump` rounds to the millimetre). Reprojected with
  pyproj to lon/lat they match the server's own EPSG:4326 output within 4.5e-8 degrees (~5 mm) on every vertex, with
  the same vertex counts.

## What differs

- **CRS**: `bcdata dump` / `cat` / `parquet` always write EPSG:3005; there is no output-CRS option. Our Node scrapers
  ask the server for EPSG:4326. A Python scraper reprojects with pyproj (which is what the AGENTS.md simplification
  rules want anyway: work in BC Albers, write WGS84 last).
- **Speed**: for small layers bcdata is ~1 s slower (it first reads the layer's schema and count). For big ones it is
  faster than a sequential pager (11.1 vs 14.9 s for 44k lines): it requests pages in parallel.
- **Paging and completeness**: this is the main difference. A single GetFeature returns at most **10,000** features
  however large `maxFeatures` is, and says so only in `totalFeatures`: the DRA box gave 10,000 of 44,473 with no
  error. bcdata pages by the table's sort key, and `bcdata parquet` refuses to write when the count received differs
  from the WFS count or the primary key has duplicates. Several Node scrapers set `maxFeatures` (20,000, 30,000,
  50,000) without `startIndex` (`datascrapers/bc/tenures/sync-bc-*-tenures.mjs`, `bc/indigenous`,
  `bc/environmental-reporting`, ...); their current outputs are under 10,000 features (crown tenures 6,249, mineral
  7,747), so nothing is truncated today, but a layer that grows past 10,000 would be cut silently.
- **Catalogue metadata**: `bcdata info LAYER` prints the catalogue record's licence. That is how the integrated-roads
  build found that the DRA, FTEN road sections and the pre-2006 petroleum roads are *Access Only*. It also shows that
  First Nation Community Locations is *Access Only* on the catalogue (its download audience is Public and the WFS
  serves it openly), though `bc/indigenous` keeps a snapshot of it. It is not in `pages/site.json`, but PGMaps copies
  it into its build (`scripts/ensure-indigenous-data.mjs`) for `/dev/acknowledgement`, so it is served at
  pgmaps.ahmadjalil.com/data/indigenous/first_nation_community_locations.geojson. Its licence needs checking.
- **Dependencies**: bcdata brings geopandas/pandas/pyarrow (~150 MB in a venv). Fine for `uv run --with bcdata`, too
  heavy to vendor.
- **GeoParquet**: `bcdata parquet` writes GeoParquet 2.0 (native Parquet GEOMETRY, zstd, Hilbert-sorted, lowercase
  column names), a good cache format for big downloads. PGMaps doesn't read Parquet, so snapshots stay JSON.

## Recommendation

Use bcdata for **new Python scrapers** that read DataBC WFS layers, as `uv run --with bcdata==0.21.0 ...` (pinned):
`bcdata.get_data(layer, query=..., bounds=..., bounds_crs='EPSG:4326', columns=[...])` for GeoJSON in EPSG:3005,
`bcdata parquet` when the download is big enough to cache. It gets paging right and checks counts, which our own
code doesn't always do. `datascrapers/bc/integrated-roads/build-integrated-roads.py` uses it.

Don't rewrite the Node scrapers. Do give the ones that set `maxFeatures` without paging a check that
`totalFeatures` equals the features received (or page with `startIndex`), so a layer that passes 10,000 fails loudly.
