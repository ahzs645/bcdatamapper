# Climate by area: bc-climate-u6 averaged over boundary polygons

Small tables, no geometry: every band of the pinned `bc-climate-u6` release (CanDCS-U6, SSP5-8.5;
see `../bc-climate/README.md`) averaged over each polygon of a boundary set. They feed PGMaps'
climate-by-area views and area profiles, synced to `/data/climate-areas`. The grid layers themselves
stay on R2 as that README says; only these derived tables are committed.

```bash
node build.mjs                 # rebuild from the release pinned in output/manifest.json
node build.mjs --release <id>  # move to another release
node --test geometry.test.mjs
```

The first run downloads the release's 17 U6 products (about 130 MB) into the ignored
`../cache/bc-climate-u6/`, checking each tile's SHA-256 against the product file.

**Method.** Each grid cell (1/12°) is weighted by the area of the polygon it covers: the polygon is
cut into the grid's columns and rows (Sutherland–Hodgman), areas planar in degrees scaled by
cos(latitude) per cell, holes subtracted. A cell with no value in a band is left out and the others
re-weighted. Not population-weighted: the facilities report's regional tables are population-weighted
and are not what these are.

**Bands.** All 117 per product (468 for seasonal precipitation): 13 thirty-year horizons
(1951–1980 … 2071–2100) × p10/p50/p90 of the ensemble, for absolute values and for the source's own
change ensembles against 1971–2000 and 1991–2020. Use the change bands for change: the median change
is not the difference of the medians. Snow (`PAS`, archived ClimateBC on its own grid, no
percentiles) is not included.

**Checks (FSA, release 01b4b7e982f9b2e6d042).** The 191 FSA polygons sum to 945,764 km², 0.11%
over BC's 944,735 km². A one-cell FSA (V6B) reads 15.2 °C mean annual temperature for 2071–2100 p50,
the release decoder's own value for that cell 15.1995. V7Z, V8J and V9C reach past the grid's
coastal cells (98.4–98.9% coverage); every area's `coverage` is in the table.

`output/<boundary>.json.gz`: `products[].bands[]` (horizon, percentile, measure, baseline, season),
and per area `code`, `name`, `areaKm2`, `cells`, `coverage`, `values[product][band]` (5 significant
digits, null where no cell has a value). Add a boundary set as one entry in `BOUNDARIES`.
