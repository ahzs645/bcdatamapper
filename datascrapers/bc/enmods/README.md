# EnMoDS sampling locations

Every sampling location in the BC Environmental Monitoring Data System (EnMoDS), with the authorizations (permits) each belongs to. These are the records the province's [EnMoDS Location Viewer](https://experience.arcgis.com/experience/4a3bef7e2fe548ae8ec345af94611028) draws from its two hosted layers, read here from the BC Data Catalogue's CSVs (Open Government Licence – British Columbia):

- [EnMoDS Spatial Sampling Locations](https://catalogue.data.gov.bc.ca/dataset/environmental-monitoring-data-system-enmods-spatial-sampling-locations) (warehouse layer `WHSE_ENVIRONMENTAL_MONITORING.EMDS_MONITORING_LOCNS_SP`)
- [EnMoDS Spatial Sampling Location Groups](https://catalogue.data.gov.bc.ca/dataset/environmental-monitoring-data-system-enmods-spatial-sampling-location-groups) (`EMDS_MONITORING_LOCN_GROUPS_SP`)

```sh
npm run bc:enmods:sync   # writes output/
npm run test:enmods
```

## Output

| File | Holds |
|---|---|
| `output/enmods_locations.geojson.gz` | One point per location, sorted by `ID`. `GROUP_NAMES` is an array of authorization numbers; dates are `YYYY-MM-DD`; a location the source gives no coordinates for keeps a null geometry. |
| `output/enmods_authorizations.json.gz` | Authorization number → `{ description, type }`. The description is the holder as the catalogue prints it. |
| `output/manifest.json` | Source packages, resource URLs and their last-modified dates, counts and file sizes. |

The catalogue's groups table has one row per (authorization, location) pair. It is exactly the locations' `GROUP_NAMES` (split on `;`) plus each authorization's description, so it is not stored again: `buildEnmods` refuses a pair of tables for which that is not true, and an authorization with two descriptions.

The two `.gz` files are deterministic for the same source CSVs; `manifest.json` carries the run time.

## Joins

- **Legacy EMS.** EnMoDS keeps the EMS monitoring location IDs (`E…` and the numeric ones), so the EMS sample results (`environmental-burden/build-bcenviroscreen-ems-*.py`) and the EnMoDS results join on `ID`. On 4 December 2026, 31,442 EnMoDS locations were EMS locations and 1,724 were new; the 12,184 EMS locations not carried over had recorded 7 samples between them.
- **Air stations.** 101 of the 106 `EMS_ID`s in `datascrapers/air/output/bc/bc_air_monitoring_stations.csv` are EnMoDS locations.
- **Freshwater Atlas.** `WATERSHED_GROUP_CD` is the FWA watershed group code.

## Not here

The EnMoDS sample results (four CSVs, about 3.4 GB) are not in this snapshot. Nothing here is published on the Pages data site until a PGMaps page loads it.
