# Corridor views

Generated files behind the city, mining, forests, energy, screening and tabletop
views of PGMaps' `/dev/corridor`, published at `/data/corridor/`
(docs/pages-site.md). The live app loads a file when its view opens.

PGMaps holds the code that builds them (`scripts/corridor` and
`src/pages/dev-corridor/tabletop/*.py`, which write here through its
`vendor/bcdatamapper` submodule), the readers and their tests. A reader refuses a
file from another edition, and some files only match each other: `city-8km/downtown.json`
with everything else under `city-8km`, each `tabletop/grids/<site>.json` with that
site's other files, `resources/fire/reports-2026.json` with the `season.json` in
PGMaps. Publish a changed set under new names, and keep the old one until PGMaps'
`main` has stopped asking for it.

| Folder | Contents | Source |
| --- | --- | --- |
| `city-8km` | Prince George, 8 × 8 km: buildings, sewer depths, utilities, places, terrain, new-build completions, the December 2024 outlines | City of Prince George open data; Statistics Canada ODB v3; LidarBC |
| `city-8km/departures` | Scheduled buses, 29 December 2026 to 24 April 2027 | BC Transit GTFS |
| `city` | The 4 × 4 km edition before it. Delete it once PGMaps' `main` asks for `city-8km` | As `city-8km` |
| `resources` | Mines, bedrock overview, harvest openings, power plants, turbines, dams, lines, solar yield, rivers, calls for power | NRCan, BC Geological Survey, DataBC, BC Hydro |
| `resources/fire` | Incidents and perimeters, 1917 to 2025, and the 2026 season to 29 December | BC Wildfire Service |
| `resources/loss` | Canopy loss by 1.2 to 1.6 km cell and year | Hansen/UMD/Google/USGS/NASA Global Forest Change v1.13 (CC BY 4.0) |
| `screening` | Province-wide wind and solar screening grid | Global Wind Atlas 4.0 (DTU, World Bank Group and Vortex, CC BY 4.0), NRCan, DataBC, Mapzen Terrain Tiles |
| `tabletop` | Terrain at five mines, with map lines, bedrock, a repeat survey and satellite photographs | LidarBC, NRCan MRDEM-30, BC Geological Survey, OpenStreetMap (ODbL 1.0), Copernicus Sentinel-2 |

BC Assessment improvement years are not here and must not be added without BC
Assessment's permission. PGMaps keeps an empty `parcel-years.json` in their place.

Contains information licensed under the Open Government Licence – British
Columbia, the Open Government Licence – Canada and the Open Government License –
City of Prince George. Contains modified Copernicus Sentinel data 2019, 2024 and 2025. Map
lines © OpenStreetMap contributors, available under the Open Database License.
Full credits: PGMaps `docs/corridor-live-city.md` and `docs/corridor-views.md`.
