# Fish observations by blue line (not published)

A compact copy of [bcfishobs](https://github.com/smnorris/bcfishobs)' `observations.parquet`: the Province's Known BC
Fish Observations matched to the Freshwater Atlas stream network, rebuilt weekly by bcfishpass' workflows. For PGMaps'
road designer it would answer "which fish have been seen on this stream, and where along it".

**Not published.** The output folder is git-ignored and not in `pages/site.json`, because the licence of the
bcfishobs output is not established (below). The scraper and its check are here so it can be published the day it is.

## Licence

- The input, [Known BC Fish Observations and BC Fish Distributions](https://catalogue.data.gov.bc.ca/dataset/known-bc-fish-observations-and-bc-fish-distributions)
  (`WHSE_FISH.FISS_FISH_OBSRVTN_PNT_SP`), is **Open Government Licence – British Columbia** (catalogue API,
  `package_show`, 2026-12-17). The Freshwater Atlas it is matched to is OGL-BC too.
- The published `observations.parquet` states no licence: its key/value metadata holds only GDAL's schema and the
  GeoParquet `geo` record, and the object store lists no licence. The bcfishobs repository's `LICENSE` is Apache-2.0
  and covers the scripts; its README says nothing about the data. The file is produced by bcfishpass' scheduled
  job, and bcfishpass' `LICENSE` puts *its* database under ODbL 1.0, but it doesn't say whether that covers
  bcfishobs' output.
- So: the observations themselves are OGL-BC; the stream matching (blue line, measure, the snapped point,
  `observation_key`) is bcfishobs' work with no stated data licence. AGENTS.md says never to publish data with access
  conditions, and unknown terms aren't known to be free of them. Publishing needs one of: a data licence from the
  author (most likely ODbL like bcfishpass, then publish with bcfishpass' attribution and share-alike), or a
  rebuild from the OGL-BC source with our own stream matching.

## Output (built locally)

`output/v1/groups/<WATERSHED_GROUP_CODE>.json`, 246 files:

```json
{"fields": ["observation_key", "lon", "lat", "species_code", "observation_date", "blue_line_key", "downstream_route_measure"],
 "rows": [["0299eff724", -124.478095, 54.010832, "CSU", "2010-05-13", 355992625, 809], ...]}
```

Rows sorted by `blue_line_key`, `downstream_route_measure`, `observation_key`. `lon`/`lat` are the point snapped to
its stream (EPSG:3005 → lon/lat, 6 decimals), measures whole metres as in the source, dates as in the source (a few
are placeholders: 1007, 9999). Left out: agencies, sources and references (database and survey names), activity and
life stage text, waterbody names and codes, `wscode`/`localcode` (two ~40-character strings per row, which would
double the size), match type and distance.

Size: 375,962 observations, 26.3 MB (5.6 MB gzipped). Source as downloaded 2026-12-17: 41.8 MB, `Last-Modified`
2026-12-15.

## Build and check

```bash
uv run --no-project --with pyarrow --with pyproj python -I datascrapers/bc/fish-observations/build-fish-observations.py --download /path/outside/the/repo
uv run --no-project --with pyarrow python -I datascrapers/bc/fish-observations/validate-fish-observations.py --parquet /path/observations.parquet
```

~5 s. Deterministic (two runs, identical files). The check reads every source observation back: 375,962 of 375,962
matched (species, date, blue line, measure), none missing or twice, lon/lat within 5.0e-7 degrees of an independent
standard-library Albers inverse (the crossings build's), row order and every file's hash as in the manifest.
