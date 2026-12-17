# Integrated roads, Prince George area (openly licensed sources only)

Road centrelines for a box round Prince George (lon -123.3 to -122.2, lat 53.6 to 54.3), merged by the method of
[bcgov/CE_integratedroads](https://github.com/bcgov/CE_integratedroads) (formerly smnorris/roadintegrator,
Apache-2.0). The code here is our own, following that project's README and SQL.

**This is not a complete "existing roads" layer.** The two sources that hold most roads, the Digital Road Atlas and
the forest tenure road sections, are *Access Only* on the BC Data Catalogue, so they can't be republished and are
left out. What's published is the openly licensed remainder: roads mapped as polygons in RESULTS openings (mostly
in-block roads) and the Energy Regulator's road permits. Most of it is the same roads the DRA and FTEN already show:
merged with them locally, 72% of the RESULTS centreline length falls within 7 m of a DRA or FTEN road (below).
PGMaps can show the DRA and FTEN from the DataBC WMS (viewing is allowed) and this layer over them.

Committed here, not published on the Pages site: PGMaps does not load it yet (add it to `pages/site.json` and the workflow's `paths` once a page reads it). Files:

- `prince-george.geojson`: 12,835 LineStrings, lon/lat 6 decimals, sorted by rank, source id, coordinates.
  Properties: `source` (RESULTS, OGC_SEG, OGC_ROW), `rank` (the CE priority, 1–7), `source_id` (the source's own id:
  FOREST_COVER_ID, OG_ROAD_SEGMENT_PERMIT_ID, OG_ROAD_AREA_PERMIT_ID) and, where the source has them, `road_class`,
  `surface`, `status`. No road names, no client, tenure holder, proponent or company names.
- `manifest.json`: method, sources with licence, feature counts and length before and after the merge, what was left
  out and why, the file's size and SHA-256.

4.6 MB (0.85 MB gzipped), so plain GeoJSON, no PMTiles.

## Sources and licences

From the catalogue (CKAN `package_show` and `bcdata info`, 2026-12-17):

| rank | source | layer | licence | here |
|---|---|---|---|---|
| 1 | DRA | `WHSE_BASEMAPPING.DRA_DGTL_ROAD_ATLAS_MPAR_SP` | Access Only | left out |
| 2 | FTEN (active, retired) | `WHSE_FOREST_TENURE.FTEN_ROAD_SECTION_LINES_SVW` | Access Only | left out |
| 3 | RESULTS road polygons | `WHSE_FOREST_VEGETATION.RSLT_FOREST_COVER_INV_SVW` (stocking status NP/U, type RD/UNN, not landings) | OGL-BC | yes |
| 4 | As Built Roads | `ABR_ROAD_SECTION_LINE` | not on the DataBC WFS or the catalogue | left out |
| 5 | OGC petroleum development roads pre-2006 | `WHSE_MINERAL_TENURE.OG_PETRLM_DEV_RDS_PRE06_PUB_SP` | Access Only (and none in the box) | left out |
| 6 | OGC road segment permits | `WHSE_MINERAL_TENURE.OG_ROAD_SEGMENT_PERMIT_SP` | OGL-BC | yes |
| 7 | OGC road right-of-way permits | `WHSE_MINERAL_TENURE.OG_ROAD_AREA_PERMIT_SP` | OGL-BC | yes |

CE_integratedroads' own output ("BC Cumulative Effects Framework Integrated Roads", catalogue) is Access Only too,
and its object-store bucket is private, so there was nothing to reuse. The ranks above follow its `metadata.md`
(it splits FTEN active / retired into ranks 2 and 3, and has no ABR); keeping rank numbers stable lets the
Access Only sources be merged in locally with `--all-sources`.

Licence of the published file: Open Government Licence – British Columbia. Attribution: *Contains information
licensed under the Open Government Licence – British Columbia.*

## Method

- Downloads: `bcdata.get_data` (DataBC WFS, paged, EPSG:3005) for each layer's features intersecting the box, cached
  as JSON in `--cache` (outside the repo); clipped to the box. See `docs/bcdata-evaluation.md`.
- Polygons (RESULTS, OGC right-of-way) to centrelines: an approximate medial axis, made valid and simplified 0.5 m,
  the outline densified every width/4 (0.5–2 m), Voronoi edges inside the polygon line-merged, dangling spurs under
  1.5 × the strip's width (2 × area / perimeter, at least 7 m) pruned, simplified 1 m, lines of 7 m or less dropped.
  Checked on every 12th RESULTS polygon: the centreline length is 0.98 × half the perimeter at the median (0.84–1.02
  for 90% of them); only polygons wider than ~30 m (landings, pits) come out shorter.
- Merge in rank order, as `sql/load_difference.sql`: a line touching the 7 m buffer of the roads already loaded is
  cut by it, pieces of 7 m or less dropped, a piece's start or end within 7.01 m of a loaded road extended with a
  new vertex at its nearest point, pieces of 5 m or less dropped. Lines of one source don't cut each other. FTEN
  endpoints within 7 m of another FTEN road are first snapped to it (`preprocess_ften.sql`).

## Numbers

Published build (OGL-BC sources only):

| source | input | centrelines / lines | kept |
|---|---|---|---|
| RESULTS | 2,420 polygons, 4,237 ha in the box | 12,830 lines, 3,807.2 km | 3,807.2 km |
| OGC_SEG | 4 lines | 1.7 km | 1.5 km |
| OGC_ROW | 4 polygons, 2.2 ha | 7 lines, 1.7 km | 0.1 km |

Local test with every source (`--all-sources`, written outside the repository, not committed or published):

| source | input km | kept km |
|---|---|---|
| DRA | 14,359.4 (44,473 features) | 14,359.4 |
| FTEN | 3,335.1 (2,904 features) | 712.6 |
| RESULTS | 3,807.2 | 1,075.6 |
| OGC_SEG | 1.7 | 0.2 |
| OGC_ROW | 1.7 | 0.0 |

## Build and check

```bash
npm run integrated-roads:build -- --cache /path/outside/the/repo
npm run integrated-roads:validate -- --cache /path/outside/the/repo
```

~5 minutes (the centrelines), deterministic: two runs from the same cache gave identical files. Note the WFS data
changes daily, so a new download gives a new snapshot.

`validate-integrated-roads.py` checks the manifest's hash, the property names, that every line is inside the box,
that every line's `source_id` is in its source and the line lies on it (within 1.5 m of the source line or inside the
source polygon + 1.5 m, apart from its first and last 7.1 m where a snap connector can be; 14.2 m for FTEN), that no
lower-ranked line comes within 6.9 m of a higher-ranked one apart from those ends, and the kept length per source.
Published build: 12,835 lines, 12,538 line cores checked, no problems. All-sources test: 56,378 lines, 55,257 checked,
no problems.
