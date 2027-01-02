# BC resource road radio

The pipeline supports [PGMaps PR 251](https://github.com/ahzs645/PGMaps/pull/251). It works through all 27 maps in the [provincial index](https://www2.gov.bc.ca/gov/content/industry/natural-resource-use/resource-roads/radio-communications/channel-maps) captured on 1 January 2027. These are historical planning candidates. Actual posted signs and current local instructions govern.

## Rebuild

Use Python 3.12 with GDAL 3.10.3 including the PDF driver and gdalinfo. In the BC DataMapper root, with the PGMaps checkout two levels up, run the following commands. The catalogue supplies reviewed label positions and ISED reference values. A separate checkout can supply the same JSON by absolute path.

```sh
python3 -m venv /tmp/rr-venv
. /tmp/rr-venv/bin/activate
python3 -m pip install -r datascrapers/bc/road-radio/requirements.txt
catalogue=../../src/pages/dev-road-radio/catalogue.json
work="$(mktemp -d)"
npm run road-radio:references -- --work "$work" --catalogue "$catalogue"
npm run road-radio:extract -- --work "$work" --catalogue "$catalogue" --maps "$work/maps" --download
RADIO_GEOMETRY="$work/BC-Radio-Geometry.geojson.gz" npm run road-radio:check
```

Only use source copies you are entitled to process. Omit `--download` for an existing map directory with zero-based file names from `00.pdf` to `26.pdf`. The one-based sheet IDs, dates, URLs and SHA-256 digests in [sources.json](sources.json) select the exact editions. Use a fresh work directory after any source, label, style or code change. A changed PDF stops the build. Review the page transform, legend order, stroke widths and reference labels together before updating a digest.

Keep the PDFs, cache and generated geometry pack private. No permission for general redistribution of traced maps has been established. In the PGMaps root run `node scripts/sync-bcdatamapper-data.mjs --road-radio` to copy the three public JSON files. In the radio tool, choose **Layers → Open geometry pack** for the private file. Removing it leaves the notebook intact.

## Reading the results

| File | Contents |
| --- | --- |
| coverage.json | Accepted areas, individual road strokes, held marks, gaps and size metrics per edition |
| kilometres.json | 138 distinct field waypoints via [quimby5](https://github.com/quimby5/KootenayLake_FSR_kms). © OpenStreetMap contributors, [ODbL](https://www.openstreetmap.org/copyright). One point has no kilometre number. |
| references.json | PofBC sign panel keys and dated evidence, plus comparisons with FerriteFW, SPUD and TobGrab. Source links pin each revision. |
| BC-Radio-Geometry.geojson.gz | Local review pack with source, sheet, method, channel, proposal or conflict status and supporting label IDs where available |

The GeoPDF approach was informed by [TobGrab/repeater-map](https://github.com/TobGrab/repeater-map/tree/1bd87f53c362434f71f455fbc94f3381a5424bbf/tools). This implementation reads provincial sheets independently. It imports no third-party geometry from that project. The source CRS comes from each PDF's embedded WKT. GDAL's full affine transform includes rotation. Page anchors must agree with previously recorded coordinates within 0.001 degrees. This checks registration consistency only.

Closed boundaries are polygonized. Raster sheets use connected colour patches at 1,500 pixels on the long side, with small gaps closed. Raster margins, holes and thin features can be inaccurate. A patch needs one unambiguous printed assignment or an explicit colour key. Buffered roads use skeletons with short spurs removed. Road strokes use an explicit key when available. Where a key is unavailable or repeated, a printed road label must be within 12 PDF points of one stroke and more than two points closer than the runner-up. This test is cartographic. It cannot establish a road name, on-road distance, an exact kilometre transition, an intersection or a current operating channel. Counts measure shapes, not unique roads. Held counts cover inspected candidates after initial style and size filters.

The output has 745 areas on 22 sheets and 528 road strokes on 10 sheets. Selkirk and Haida Gwaii lack georeferencing, Nadina lacks a reviewed area key, and the Cassiar label alone gives no boundary. North Island proposals retain their status. Label-only evidence remains available in PGMaps.

Polygons within an edition share a topology check. Shapely 2.2 coverage simplification in BC Albers (EPSG:3005) uses 45 m for these small-scale planning maps. The tolerance is below typical printed line widths. The publisher keeps the unsimplified set if validity fails or the area change exceeds 2%. Mapshaper is unused. Coordinates return to WGS84 (EPSG:4326) with six decimals. Geographic overlap across sheets or editions is intentional. Separate editions remain independently selectable. Metrics report sizes of the per-sheet feature arrays before and after processing, compressed size and maximum percentage area change. The private integration test checks all IDs, exact coverage topology and within-sheet pairwise intersections.
