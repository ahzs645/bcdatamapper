# Health delivery route criticality: data plan for every BC health authority

Status: trial built 4 December 2026 in `datascrapers/health/delivery-routes/`
(its README has the run order, the method as built and the check against
Interior Health). What changed from this plan while building it:

- Roads are OpenStreetMap (Geofabrik BC extract, ODbL), not the Digital Road
  Atlas: the BC Data Catalogue lists the DRA as "Access Only", so routes drawn
  on it could not be published.
- Routes use paved roads only by default; OSM's unpaved forest roads gave
  closed highways implausibly short detours.
- Origins for the four other authorities are assumptions from PHSA's public
  warehouse list and each authority's hospitals (`origins_assumed.csv`),
  marked as such, until each authority confirms its pharmacy hubs.
- GloFAS (ODbL) and the landslide database (CC BY 4.0) have licences that
  allow publishing with credit.

## What this recreates

Interior Health's *Climate-Hazard Mapping Dashboard: Assessing Impacts to
Delivery Routes in Pharmacy Services* (source app `geocvt/IHWebmapRouting`,
data on the public ArcGIS Online services under
`services9.arcgis.com/oomh8HZ3HzM4fYHL`). It is a viewer over routes computed
ahead of time in ArcGIS Pro:

| IH layer | What it holds | Count |
| --- | --- | --- |
| `Routes` | Origin-destination (OD) pairs, three options each: best, best after the worst closure point, best after the worst closure point on both earlier routes (`OD_Route`, `Route_Ranking`, `RouteLength_KM`) | 28 OD × 3 = 84 |
| `HubsAndFacilities` | The OD pairs' origin and destination points | 60 |
| `Barriers` | The single point on each route whose closure causes the longest reroute (`Deflected_Length`, `Length_Difference`, `Critical`) | 56 |
| `BarrierTable_alts`, `BarrierTable_alts2` | Points along the routes, each with the detour length if that point closes ("road importance"), for the first and second routes | 2,824 and 3,076 |
| `RoadsWithClosures` | Highway segments with DriveBC closure counts by cause, 2006-2024, rolled up as all / fire / flooding / landslide / smoke / snow-avalanche-cold / wind-weather | 2,606 |
| `FloodModelReclassed` | Copernicus GloFAS 200-year flood depth, categories 2/3/4 | 3 polygons (26 MB GeoJSON) |
| Historic landslides | Preliminary Canadian Landslide Database points | 2,649 |
| Historic wildfire burns | Burn areas 2015-2023, by year | 9 |
| `InteriorHealthBoundary` | Interior Health boundary | 1 |

Nothing in it is specific to Interior Health except the list of origins and
destinations. Every other input exists province-wide, so the same analysis can
be run for all five regional health authorities.

## Inputs, and where each comes from

| Input | Source | Province-wide? | Already here? | Licence |
| --- | --- | --- | --- | --- |
| Health authority boundaries | BCMoH health authorities | Yes, 5 regional HAs | `datascrapers/bc/boundaries/output/BCMoH/health_authorities.json` | OGL-BC |
| Destinations: hospitals | `WHSE_IMAGERY_AND_BASE_MAPS.GSR_HOSPITALS_SVW` (WFS, 91 hospitals); cross-check against `data-sources/healthdata/statcan_odhf` | Yes; HA assigned by point in polygon | ODHF yes; the GSR hospitals layer no | OGL-BC / OGL-Canada |
| Origins: pharmacy distribution hubs | Each HA's pharmacy services. IH's three are named in its app: Kelowna General, Kelowna Warehouse (KWH), Royal Inland | **No: not public for the other four HAs** | IH only, from its `HubsAndFacilities`; the others assumed in `origins_assumed.csv` | To confirm per HA |
| Road network to route on | OpenStreetMap, Geofabrik BC extract (class, one-way, surface, ferries). Not the Digital Road Atlas, which is Access Only | Yes | Downloaded per run, not kept | ODbL |
| Ferries | OSM `route=ferry` (vehicle ferries only); each crossing's wait from BC Ferries' Current Conditions and the province's inland ferry pages, `ferry_waits.json` | Yes | The waits and their sources, yes | ODbL; schedules read, not copied |
| Road closures 2006-2025 | DriveBC historical events, BC Data Catalogue `historical-drivebc-events` | Yes | **Yes**: `data-sources/drivebc/historical/` (41 files, 216 MB) and `docs/drivebc-events-normalization.md` | OGL-BC |
| Flood hazard | Copernicus CEMS GloFAS flood hazard v2.1, `RP200_depth_category` (90 m tiles) | Yes (global) | No | ODbL |
| Landslides | Preliminary Canadian Landslide Database (Zenodo, latest version; v15 has 36,000 entries, 19,389 in BC) | Yes | No | CC BY 4.0; it says it is not for formal hazard assessments |
| Wildfire burns | `WHSE_LAND_AND_NATURAL_RESOURCE.PROT_HISTORICAL_FIRE_POLYS_SP` (24,751 perimeters, all years) | Yes | No | OGL-BC |
| Current perimeters (optional) | `PROT_CURRENT_FIRE_POLYS_SP` | Yes | No | OGL-BC |

Do not use BC Hazard Insights for any of these: its services are Access Only
(`datascrapers/bc/hazard-insights/README.md`).

## Steps

### 1. Facilities (`datascrapers/health/delivery-routes/facilities`)

- Read the GSR hospitals layer, assign each to its HA by point in polygon,
  and match each to ODHF and the health place registry where a name matches.
  Keep the source ids.
- Origins come from a hand-kept, sourced table (`origins.csv`: HA, name,
  kind, coordinates, source, date confirmed). IH's three are taken from its
  public app. For the other four the table stays empty until each HA confirms
  its hubs. A placeholder origin (for example an HA's tertiary hospital) may
  be used only when marked as an assumption in the table and in the app.
- OD pairs: every origin to every hospital in the same HA, plus any
  cross-HA pairs an HA names. IH had 28 pairs; check that the rebuild reaches
  exactly IH's list when given IH's origins.

### 2. Road graph (`.../graph`)

- Build a routable graph from OSM: road class, one-way flag, speed
  (posted where present, else by class, stated), ferry segments flagged.
  Clip to each HA plus a buffer, so a detour may leave the HA.
- Cost is length, as IH's figures are (`RouteLength_KM`,
  `Deflected_Length`). Travel time is a second measure, never a replacement.
- Ferries: Island Health, Vancouver Coastal and Northern (Haida Gwaii)
  depend on them. Keep a route that uses a ferry marked as such, and report
  the ferry crossings; a ferry is never a closure point.

### 3. Criticality (`.../routes`)

This is the IH method as its layers show it. Confirm it with IH before calling
the results equivalent:

1. Route 1: shortest path for each OD pair.
2. For each segment on route 1, block it and find the shortest detour. That
   segment's detour length is its importance (`BarrierTable_alts`). The
   segment with the largest detour is the critical point (`Barriers`).
3. Route 2: shortest path with that point blocked. Repeat step 2 on route 2
   (`BarrierTable_alts2`).
4. Route 3: shortest path with both critical points blocked.
5. A segment whose closure disconnects the OD pair has no detour. Record it
   as "no alternative", never as a large number.

Use bidirectional Dijkstra on the clipped graph. The number of shortest-path
runs is about OD pairs × segments per route × 2, which stays small.

Check: run the method with IH's origins and compare its routes, critical
points and lengths with IH's published layers. Report each difference.

### 4. Closure history on roads (`.../closures`)

- Normalize the DriveBC archive as `docs/drivebc-events-normalization.md`
  says. The legacy `cause` and the Open511 `EVENT_SUBTYPE` stay separate
  fields.
- Hazard groups (fire, flooding, landslide, smoke, snow/avalanche/cold,
  wind/weather) are a documented UI taxonomy (`displayCategory`), built from
  both vocabularies. IH's rollup field names (`Fire_Rollup` …) give the
  groups; the value lists must be written down, never inferred silently.
- Count closures, and closure days, per road stretch. An event's head and tail
  are its extent, not road geometry, so snap the extent onto the road graph along
  the shortest road between. Keep unsnapped events counted and listed, never dropped.
- Output: one province-wide layer of segments with counts by group and year,
  and a manifest of years read and events left unsnapped.

### 5. Hazard overlays (`.../hazards`)

- Flood: GloFAS RP200 category tiles over BC, polygonized by category in
  BC Albers or served as raster tiles. Either way it is too large for GeoJSON
  in the browser: PMTiles.
- Wildfire: historical perimeters, keeping `FIRE_YEAR`. The year range is a
  setting; IH used 2015-2023.
- Landslides: points with type, trigger and year, only after the licence is
  confirmed.

### 6. Per-HA package outputs

```text
output/health-delivery-routes/
  manifest.json                # sources, dates, licences, method version, counts per HA
  origins.csv                  # hand-kept, sourced
  <ha>/facilities.geojson
  <ha>/routes.geojson          # OD_Route, rank 1-3, length_km, uses_ferry
  <ha>/critical-points.geojson
  <ha>/road-importance-1.geojson
  <ha>/road-importance-2.geojson
  closures-by-segment.pmtiles  # province-wide
  flood-rp200.pmtiles          # province-wide
  wildfire-history.pmtiles     # province-wide
  landslides.geojson           # after licence check
```

Deterministic output, rounded coordinates, and the run recorded in
`manifest.json`, as the other scrapers do.

## Hosting

The Pages site is 541 MB of its 1 GB limit (PGMaps `AGENTS.md`). The routes
and points are small. Flood, closures and wildfire PMTiles may be large, so
measure them before adding them to `pages/site.json`. If they are too large,
put them on R2 as the Canada admin story's tiles are, and only once their
licences allow it.

## PGMaps side

The current `map-explorer-v1` and `story-map-v1` cannot show this. It needs:

- An HA picker, then cascading origin and destination pickers.
- Route options 1-3 with swatches and a length table.
- Line layers: routes by rank, and closures in quantile classes with growing
  width (the class rule in a shared helper).
- Heatmaps for road importance and landslides.
- Overlay toggles with their descriptions.

Build these as reusable explorer capabilities, one per file, as
`docs/project-map-explorer.md` requires.

## Open questions for the owner and the health authorities

1. Each HA's pharmacy distribution origins: the one input that is not public.
   The trial uses `origins_assumed.csv` until each HA confirms.
2. IH's exact criticality method (sampling interval, cost, whether closure
   history weighted the critical point: its `Barriers` layer carries
   `sum_unique_days`), and above all the road network it routed on. The
   variants tried (README, **Checked against Interior Health**) put IH's
   routes 2 and 3 between our paved and all-roads runs, and closing only
   roads with closure history matched worse. IH's own route lines answer
   most of it: their gravel kilometres lie 90% on roads MoTI maintains, almost
   none on forest service roads, and three East Kootenay backup routes run
   through Alberta. `--network moti` with Alberta in the graph matches route 3
   to a median 1.1%, and is the default since 5 December 2026; each route
   reports its kilometres on gravel roads MoTI does not maintain all year
   (`seasonal_km`). Since then: IH most likely charged no ferry wait
   (`--ferry-wait 0` reproduces it; the default waits by each ferry's
   schedule); IH's rule is the worst detour, as ours; closures are tried on
   every stretch between junctions, and the result is a critical stretch,
   which brings our points to a median 18 km from IH's. Still open: why IH's
   points sit where they do inside long stretches of equal detour, and the
   few single roads (Lillooet's last 67 km among them) on which the two
   networks differ.
3. Licences: settled (GloFAS ODbL, landslides CC BY 4.0, OSM ODbL); each
   needs its credit on the pages.
4. Whether IH, or the dashboard's authors, want credit and a link on the
   rebuilt pages.
