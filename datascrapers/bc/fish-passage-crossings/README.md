# Fish passage stream crossings

Every road, rail and trail stream crossing (and dam) that [bcfishpass](https://github.com/smnorris/bcfishpass) knows in
British Columbia, per watershed group, with what PGMaps' forestry road designer needs at a crossing: where it is, which
Freshwater Atlas stream and route measure, whether it's a culvert or an open-bottom structure (and why the model thinks
so), its barrier and PSCIS assessment status, the stream order, gradient and modelled channel width.

Published at `https://projects.ahmadjalil.com/bcdatamapper/data/fish-passage-crossings/v1/`:

- `manifest.json`: sources and their dates, licence, attribution, field descriptions, the code lists, and every group
  file with its crossing count, size and SHA-256.
- `groups/<WATERSHED_GROUP_CODE>.json` (236 files):

  ```json
  {"fields": ["id", "lon", "lat", "crossing_source", "crossing_feature_type", "crossing_type_code",
              "crossing_subtype_code", "modelled_crossing_type_source", "barrier_status", "pscis_status",
              "blue_line_key", "downstream_route_measure", "stream_order", "gradient", "channel_width"],
   "codes": {"crossing_source": ["CABD", "MODELLED CROSSINGS", "PSCIS", "USER_CROSSINGS_MISC"], ...},
   "rows": [["1024733369", -124.475652, 54.010853, 1, 3, 0, null, null, 2, null, 355992625, 971.5, 3, 0.0016, 98.99], ...]}
  ```

  The seven text fields listed in `codes` hold an index into their list (null stays null): writing the strings out
  made the snapshot 75 MB, the codes 47 MB. The lists are the same in every file and in the manifest. Rows are sorted
  by `blue_line_key`, `downstream_route_measure`, `id`.

| field | source column | notes |
|---|---|---|
| `id` | `aggregated_crossings_id` | text: the PSCIS `stream_crossing_id`; 1000000000 + `modelled_crossing_id`; 1200000000 + misc id; or the CABD dam's UUID |
| `lon`, `lat` | `geom` | EPSG:3005 reprojected to lon/lat, 6 decimals (NAD83, within ~1 m of WGS84) |
| `crossing_source` | same | PSCIS, MODELLED CROSSINGS, CABD (dams), USER_CROSSINGS_MISC |
| `crossing_feature_type` | same | ROAD, RESOURCE/OTHER; ROAD, DEMOGRAPHIC; RAIL; TRAIL; DAM; WEIR |
| `crossing_type_code` | same | OBS open bottom (bridge, ford), CBS closed bottom (culvert), OTHER (dam, weir) |
| `crossing_subtype_code` | same | PSCIS / CABD structure (ROUND, OVAL, PIPEARCH, CRTBOX, WOODBOX, BRIDGE, FORD, DAM...); null when modelled |
| `modelled_crossing_type_source` | same | why a modelled crossing is OBS: `FWA_EDGE_TYPE` (double-line river), `FWA_STREAM_ORDER` (order 6+), `TRANSPORT_LINE_STRUCTURE_CODE` (a DRA bridge), `MOT_ROAD_STRUCTURE_SP`, `GBA_RAILWAY_STRUCTURE_LINES_SP`, `MANUAL FIX`; `;`-joined. These are the bridge-or-culvert rules of bcfishpass' `modelled_stream_crossings`, already applied. There is no DRA structure column in either source. |
| `barrier_status` | same | BARRIER, POTENTIAL (an unassessed modelled culvert), PASSABLE, UNKNOWN |
| `pscis_status` | same | ASSESSED, HABITAT CONFIRMATION, DESIGN, REMEDIATED; null if not in PSCIS |
| `blue_line_key` | same | Freshwater Atlas blue line |
| `downstream_route_measure` | same | metres, 1 decimal |
| `stream_order` | same | |
| `gradient` | same | rise/run at the crossing, 4 decimals as in the source (a few are negative in the source and kept) |
| `channel_width` | `channel_width` of the bcfishpass release | metres, 2 decimals; joined by the crossing's stream segment (`linear_feature_id`); null where bcfishpass has no width (408k of 524k crossings). bcfishpass models it from upstream area and precipitation, so side channels of a big river carry the river's width. |

Left out on purpose: road, stream, dam and rail names, FTEN file ids, client numbers and names, OGC proponents, dam
owners, PSCIS assessment comments and scores, and the habitat summaries. Never add a licensee's road or block name.

## Sources

1. **Crossings**: layer `crossings` of the Province's
   [Freshwater Fish Habitat Accessibility MODEL](https://catalogue.data.gov.bc.ca/dataset/freshwater-fish-habitat-accessibility-model-pacific-salmon-and-steelhead)
   (`freshwater_fish_habitat_accessibility_MODEL.gpkg.zip`, 3.1 GB, built with bcfishpass; this build: 2026-12-16,
   524,309 crossings), Open Government Licence – British Columbia. It is the same run `fish-access` is built from, so
   the two agree.
2. **Channel width**: bcfishpass' own crossings release. Its documented address,
   `https://nrs.objectstore.gov.bc.ca/bchamp/bcfishpass_crossings.gpkg.zip`, returned 404 on 2026-12-17; the release job
   now uploads to `bchamp/test/bcfishpass_crossings.gpkg.zip` (148 MB zip, 2026-05-28, 530,163 crossings, 276 columns).
   Only `channel_width` is taken from it, by stream segment: a segment has one width there (checked), and for the
   115,974 crossings in both files with a width the segment's width equals the crossing's own in 115,931 (43 moved
   segment between the two runs).

The model's crossings layer has no `channel_width`, `upstream_area_ha` or `mad_m3s`; the release has them, but is six
months older. If bcfishpass republishes its release at the documented address, point `WIDTHS_URL` there.

## Licence

The snapshot is a derived database of bcfishpass under the
[Open Database License (ODbL) 1.0](https://opendatacommons.org/licenses/odbl/1-0/) (bcfishpass' `LICENSE`: code
Apache-2.0, database ODbL, contents DbCL). ODbL is share-alike: a database built from this one and conveyed must carry
the same licence. No access conditions. Attribution:

> Contains information from BCFISHPASS, which is made available here under the Open Database License (ODbL).
> Contains information licensed under the Open Government Licence – British Columbia.

## Size

47.3 MB in 236 files (11.8 MB gzipped; the largest, KETL, 1.15 MB). The manifest is 56 kB.

## Build

Needs Python 3 (standard library only; the Albers inverse is in the script), `curl` and `unzip`, ~11 GB free for the
model download.

```bash
python3 -I datascrapers/bc/fish-passage-crossings/build-fish-passage-crossings.py --download /path/outside/the/repo
# or, with both GeoPackages unzipped:
npm run fish-passage-crossings:build -- --model /path/freshwater_fish_habitat_accessibility_MODEL.gpkg --widths /path/bcfishpass_crossings.gpkg
npm run fish-passage-crossings:validate -- --model ... --widths ...
```

The build takes ~8 s once unzipped and is deterministic (two runs, every file the same SHA-256).

## Validation

`validate-fish-passage-crossings.py` (pyproj) reads every source crossing back from the published files: 524,309 of
524,309 matched in every field, none missing or listed twice, lon/lat within 5.0e-7 degrees of pyproj's EPSG:3005 →
EPSG:4326 (the 6-decimal rounding), channel widths equal to the release's, row order and every file's size and hash
as in the manifest.
