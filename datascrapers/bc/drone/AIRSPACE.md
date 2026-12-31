# B.C. regional airspace reference

These polygons are a historical community reference. A polygon can start far
above the ground, overlap another volume, or apply only at certain times.
Neither the presence nor absence of a polygon establishes permission to fly.
Check [NAV Drone](https://portal.navdrone.ca/) and
[current NAV CANADA NOTAMs and flight planning information](https://www.navcanada.ca/en/flight-planning/flight-planning-and-reporting.aspx)
before flight.

## Source and redistribution

Airspace data © [OpenAIP contributors, Garrecht Avionik GmbH](https://www.openaip.net/),
licensed under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/).
The data retains that licence separately from the code. Keep attribution,
the licence link and a description of changes with the data. Review rights
with the provider before commercial use. The GeoJSON and metadata both
include the credit, licence, changes and warnings.

The source is the [Canadian airspace export](https://www.openaip.net/data/exports?country=CA).
The builder keeps complete source polygons intersecting the closed rectangle
140°W to 113°W, 48°N to 61°N. This extends beyond B.C. to include border
areas and adjacent airspace. The source covers Canadian records only. A
polygon can extend beyond the rectangle. This is a regional selection, not a
province boundary or a comprehensive cross-border dataset.

## Refresh and verify

From the public export page, download the Canadian **airspace** GeoJSON
(`ca_asp.geojson`) and the matching OpenAIR version 2 file
(`ca_asp_v2.txt`). Download links are temporary. Keep the raw files outside
the repository. The first command only needs the GeoJSON. Supplying the
second file checks the source labels before writing.

```sh
cd datascrapers/bc/drone
python3 airspace.py --input /path/to/ca_asp.geojson --openair /path/to/ca_asp_v2.txt
python3 airspace.py --input /path/to/ca_asp.geojson --check
python3 -B -m unittest -v test_airspace
```

The script uses only the Python standard library. It sorts by source ID and
sets the gzip modification time to zero. The metadata records the original
file hash, per-record update dates, category counts, byte sizes and compressed
file hash. A later export may have different content. For byte comparisons,
use the same source bytes and compression runtime. Review count, date, name
and unit changes before accepting a refreshed snapshot.

## Interpreting the fields

Each feature's `id` is the OpenAIP `_id`, also available as a property.
Different volumes often have the same `name`. The `updated` date is the UTC
date of the source record edit. It supplies no validity period.

The cross-check compares every GeoJSON record to the OpenAIR record in the
same position using name (AN), class (AC), type (AY), lower limit (AL) and
upper limit (AH). It stops on a count, order or label mismatch. Review any
new codes against the paired export before extending these mappings.

| GeoJSON type | OpenAIR AY | Output category | Meaning |
| --- | --- | --- | --- |
| 0 | NONE | class | Retain the supplied ICAO class without inferring a subtype from the name |
| 1 | R | restricted | Restricted area |
| 2 | Q | danger | Danger area |
| 10 | FIR | fir | Flight information region |
| 15 | AWY | airway | Airway |

`icaoClass` corresponds to AC. Source values 1 through 5 map to B through F,
and 8 maps to UNC. `detail` displays the class for type 0 and the type name
otherwise. `lower` and `upper` retain the source vertical references. Unit 1
and datum 0 mean feet above ground (zero becomes GND), unit 1 and datum 1
mean feet above mean sea level, and unit 6 and datum 2 mean flight level.
There is no conversion between vertical references.

`byNotam` is true when the source flag is true or the name explicitly says
“BY NOTAM”. Otherwise it is null. This marks a notice reference only. The
source flag was false even for named “OCSL BY NOTAM” areas. No current
notices, schedules or activation states are included.

## Snapshot validation

The paired exports used here contained 2,272 matching airspace records. Of
the 840 retained polygons, 838 were last edited on 2023-03-10. The two
flight information regions were edited on 2026-08-20. Thirty names mention
NOTAMs. OpenAIR v2 SHA-256 was
`a746f2ef6d8000bdf648ff3317e54314b1f7860c139f0db5f8392ebf8f4b9b0c`.
See [metadata](output/airspace-metadata.json) for the GeoJSON hash.

Airspace volumes intentionally overlap. Their footprints do not form a
planar partition. Coordinates stay in WGS 84 longitude and latitude with
no simplification, rounding, clipping or reprojection. An independent
Turf polygon intersection check selected the same 840 IDs, and each
selected geometry matched the source exactly with zero area change.
