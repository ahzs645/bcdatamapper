# Fish access by blue line

A compact copy of the province's
[Freshwater Fish Habitat Accessibility MODEL – Pacific Salmon and Steelhead](https://catalogue.data.gov.bc.ca/dataset/freshwater-fish-habitat-accessibility-model-pacific-salmon-and-steelhead)
(built with bcfishpass), for PGMaps' road designer. It answers one question at a stream crossing: can salmon and
steelhead reach this point, and is there a dam or a human-made barrier below it?

Published at `https://projects.ahmadjalil.com/bcdatamapper/data/fish-access/v1/`:

- `manifest.json`: source, date, licence, the encoding, and every group file with its size and SHA-256.
- `groups/<WATERSHED_GROUP>.json`: `{"<blue_line_key>": [measure_m, code, measure_m, code, ...]}`.

A crossing on a Freshwater Atlas stream has a watershed group, a blue line key and a route measure (the stream
segment's `DOWNSTREAM_ROUTE_MEASURE` plus the distance along it). Its answer is the code of the last breakpoint at or
below that measure. The code packs salmon access (bits 0–1) and steelhead access (bits 2–3) as 0 not modelled,
1 natural barrier downstream, 2 inferred accessible, 3 observed; bit 4 a human-made barrier downstream, bit 5 a dam,
bit 6 a hydro dam, bit 7 a remediated crossing downstream. A blue line that isn't listed isn't modelled.

This is context for a person, not a fish-stream determination: the model only covers salmon and steelhead, and
resident fish (trout, char) live above many of its natural barriers.

## Size

The source is a 3.1 GB zip, 7.0 GB unzipped: 4.27 million stream pieces, two-thirds of the bytes their line shapes.
The answer at a crossing needs none of the shapes, so the published copy is 24 MB in 188 files (5 MB gzipped; the
largest group, SETN, 568 kB). 44 watershed groups have nothing modelled and have no file. See PGMaps'
`docs/research/stream-class-methods-2026-12-17.md` for where the source's bytes go.

## Build

Needs Python 3 (standard library only), `curl` and `unzip`, and ~10 GB of free disk for the download.

```bash
python3 -I datascrapers/bc/fish-access/build-fish-access.py --download /path/outside/the/repo
# or, with the GeoPackage already unzipped:
npm run fish-access:build -- --gpkg /path/to/freshwater_fish_habitat_accessibility_MODEL.gpkg
npm run fish-access:validate -- --gpkg /path/to/freshwater_fish_habitat_accessibility_MODEL.gpkg
```

The build is deterministic (same input, same bytes) and takes ~11 s once unzipped. The check reads every piece of
the model at its middle from the published files: 4,261,089 pieces matched, 10,804 under 2 m skipped (measures are
rounded to whole metres).

## Licence

Contains information licensed under the Open Government Licence – British Columbia.
