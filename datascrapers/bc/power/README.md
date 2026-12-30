# British Columbia electricity

The 30 December 2026 review in [sources.json](output/sources.json) associates 48 resources with 18 independent map layers. The browser result applies to the tested endpoint type from PGMaps, including GIS files and sample tiles. It says nothing about publication rights. The endpoint link identifies the resource without query parameters. Do not add layers from access-only records, member services or utility diagrams without permission.

## Refresh

Use Node 22+ and a Python virtual environment with the packages in requirements.txt. Keep source archives and the intermediate folder outside Git. From this directory, download the [Geofabrik BC extract](https://download.geofabrik.de/north-america/canada/british-columbia.html), [DNV towers](https://www.geoweb.dnv.org/Products/Data/SHP/ElcTransmissionTower_shp.zip), [DNV lights](https://www.geoweb.dnv.org/Products/Data/SHP/LgtStreetLightPoles_shp.zip) and [CanVec BC Res_MGT](https://ftp.maps.canada.ca/pub/nrcan_rncan/vector/canvec/shp/Res_MGT/canvec_50K_BC_Res_MGT_shp.zip). Verify the extract against the provider checksum.

    python3 extract.py /tmp/power --pbf bc.osm.pbf --dnv-towers towers.zip --dnv-lights lights.zip --canvec canvec.zip
    node sync.mjs /tmp/power
    node --test sources.test.mjs

To refresh selected layers pass the output names after the folder, for example `node sync.mjs /tmp/power transmission pg-poles`. Review any drop over 20% before supplying --allow-drop. Each successful file replaces its predecessor atomically. Inspect the exit status before committing. Update the dated review and labels manually when dates, counts or rights change.

## Data contracts and attribution

- The five OSM files (lines, minor, cables, poles, towers) are separate derivative databases © OpenStreetMap contributors under [ODbL 1.0](https://www.openstreetmap.org/copyright). Redistribute these files under that licence. The untrimmed Geofabrik 2026-12-29 extract at 21:22:51 UTC (MD5 8f1d716b497837b39137d70d988d3352) extends past BC. Ways preserve vertex order. Raw VOLTAGE is in volts. BAND groups by the highest semicolon-separated numeric value. Unknown or ambiguous tags remain unknown. Never infer voltage from a tower.
- Contains information licensed under the [Open Government Licence – British Columbia](https://www2.gov.bc.ca/gov/content/data/open-data/open-government-licence-bc). The provincial WFS supplies route IDs and circuit names only. The Crown layer selects power line subpurposes. Seven of 3,531 records had null geometry and are counted in unlocated. Tenure and [BC Energy Regulator](https://www.bc-er.ca/files/gis/BCER-Open-Data-Licence.pdf) application polygons describe interests, not installed conductors. Contains information licensed under the BC Energy Regulator Open Data Licence.
- Municipal inventories are separate open data from the City of Prince George, District of North Vancouver, City of White Rock and City of Abbotsford under their respective licences linked in the review. The Prince George subset represents active power poles and separately reported light fixtures. BC Hydro ownership codes are municipal classifications. These are not utility exports. CanVec 50K © Natural Resources Canada under the [Open Government Licence – Canada](https://open.canada.ca/en/open-government-licence-canada) supplies three older comparison layers.
- Coordinates are WGS84 longitude, latitude. DNV and CanVec SHP coordinates use the original PRJ and pyproj with seven decimal places. No simplification, geometry merging or deduplication across layers. Source IDs are scoped to their dataset. Check coverage before use. Never use these records for safe clearances or excavation.
- Native clients can import powerSources and readPowerSource from sources.mjs for the eight fixed GIS queries. They use the same filters as the snapshots. Only the response data is shared with a renderer. The Geofabrik and SHP files remain offline conversions. No part of this process uses OpenInfraMap hosting.
