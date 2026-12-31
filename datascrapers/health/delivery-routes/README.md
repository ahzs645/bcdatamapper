# Health delivery route criticality (all BC health authorities)

A generic, province-wide version of Interior Health's *Climate-Hazard Mapping
Dashboard: Assessing Impacts to Delivery Routes in Pharmacy Services*
(`geocvt/IHWebmapRouting`). Plan: `docs/health-delivery-route-criticality-plan.md`.

**Status: trial.** Every origin outside Interior Health is an assumption until
that health authority confirms its pharmacy distribution sites
(`origins_assumed.csv`, `status` column). The results are a model of public
road data, not any health authority's own analysis.

## Run

Python 3.11+ with `shapely`, `pyproj`, `numpy`, `scipy`, `rasterio`, `osmium`,
and `tippecanoe` on the path.

```sh
python3 fetch_sources.py                      # destinations, origins, landslides, wildfire, flood tiles
curl -LO https://download.geofabrik.de/north-america/canada/british-columbia-latest.osm.pbf
curl -LO https://download.geofabrik.de/north-america/canada/yukon-latest.osm.pbf
curl -LO https://download.geofabrik.de/north-america/canada/alberta-latest.osm.pbf
python3 build_graph.py british-columbia-latest.osm.pbf yukon-latest.osm.pbf alberta-latest.osm.pbf   # cache/graph.npz, ~1 min
python3 moti_roads.py fetch                   # MoTI road inventory, surface and maintenance classes, cache/moti/
python3 moti_roads.py match                   # which graph roads MoTI maintains, cache/moti/edge_moti-<graph fingerprint>.npz
python3 closures.py                           # DriveBC closures on the road graph
python3 build_hazards.py                      # output/tiles/*.pmtiles
python3 route_criticality.py                  # output/routes/<authority>/*.geojson, critical-stretches.geojson among them
python3 route_hazards.py                      # flood, burn and landslide exposure on each route

# Check the method against Interior Health's published layers
python3 compare_ih.py fetch
python3 route_criticality.py --authority Interior --destinations cache/ih/destinations.geojson --out cache/ih/run
python3 compare_ih.py compare                 # output/ih-comparison.json
python3 route_criticality.py --authority Interior --destinations cache/ih/destinations.geojson --ferry-wait 0 --out cache/ih/run-ferry0
python3 compare_ih.py network                 # IH's route lines on this graph's roads, output/ih-network.json
# A variant, compared beside it (output/ih-comparison-run-all.json)
python3 route_criticality.py --authority Interior --destinations cache/ih/destinations.geojson --network all --out cache/ih/run-all
python3 compare_ih.py compare cache/ih/run-all
# Another graph beside cache/graph.npz (each script reads ROUTE_GRAPH), e.g. without Alberta
export ROUTE_GRAPH=$PWD/cache/graph-bc-yukon.npz
python3 build_graph.py british-columbia-latest.osm.pbf yukon-latest.osm.pbf && python3 moti_roads.py match
```

`cache/` (raw downloads, the graph) is git-ignored.

## Sources

| Input | Source | Licence |
| --- | --- | --- |
| Health authority boundaries | `datascrapers/bc/boundaries/output/BCMoH/health_authorities.json` | OGL-BC |
| Destinations: hospitals | HealthLinkBC, `GSR_HOSPITALS_SVW` (91 buildings, one in Whitehorse) | OGL-BC |
| Destinations: emergency departments | HealthLinkBC, `GSR_EMERGENCY_ROOMS_SV` (104) | OGL-BC |
| Destinations: urgent and primary care centres | HealthLinkBC's 41 UPCCs in the Sites Registry (Open Government Licence), `GSR_OCCUPANTS_OGL_SVW` | OGL-BC (see below) |
| Origins | `origins_assumed.csv`, geocoded with the BC Address Geocoder | see each row |
| Road network | OpenStreetMap, Geofabrik BC extract | ODbL |
| Road network outside BC | OpenStreetMap, Geofabrik Yukon and Alberta extracts | ODbL |
| Roads MoTI maintains, their surface and maintenance class | `MOT_ROAD_FEATURES_INVNTRY_SP`, `MOT_ROAD_SURFACE_TYPE_SP`, `MOT_HWY_MAINTENANCE_CLASS_SP` | OGL-BC |
| Closures | DriveBC historical events, `data-sources/drivebc/historical` | OGL-BC |
| Flood | Copernicus CEMS GloFAS global river flood hazard v2.1, RP200 depth classes | ODbL |
| Landslides | Preliminary Canadian Landslide Database (Zenodo, latest version) | CC BY 4.0 |
| Wildfire | BC Wildfire Service historical fire perimeters since 2006 | OGL-BC |

Not used: the Digital Road Atlas, which the BC Data Catalogue lists as
"Access Only" (routes drawn on it could not be published), and BC Hazard
Insights, also Access Only.

## Destinations

`fetch_sources.py destinations` writes `output/destinations.geojson`, 146 sites
in the five authorities:

- Hospitals, one per campus: buildings named "<campus> - <building>" or within
  200 m are one destination (VGH's six pavilions, St. Paul's four buildings,
  UBC Hospital, Peace Arch with the Al Hogg Pavilion, BC Children's with BC
  Women's).
- Health centres with emergency care: the 26 emergency departments that are
  not at a hospital (matched by HealthLinkBC site number or campus). The layer
  gives no name, so `site_names.csv` names each from its authority's own page,
  with the page and any address difference. HealthLinkBC's emergency listing
  may be out of date at Elkford (IH sends emergencies to Sparwood or Fernie)
  and Lytton (a temporary clinic since the 2021 fire).
- Urgent and primary care centres (UPCCs). The same 41 records are published
  twice: in the Sites Registry under the Open Government Licence, and as the
  "urgent-and-primary-care-centres" catalogue record marked Access Only.
  They are read from the open one; confirm with HealthLinkBC or GeoBC before
  publishing.

`site_names.csv` also corrects names: the source gives the Bella Bella
hospital as "?u?xva?la?su'ailas Heiltsuk Hospital", its Heiltsuk letters
lost; it is ƛ̓uxválásu̓ilas Heiltsuk Hospital, as Vancouver Coastal Health
spells it. The source's name stays in `source_name`.

Not covered yet: health centres and primary care centres without an
emergency department (Interior Health's Logan Lake, Clinton). No open
province-wide list has them; StatCan's ODHF is from 2019-2020 and misses
most. Each authority lists them on its website (Interior about 87, Northern
about 50, Island about 28, Fraser a few, VCH about 19), but Interior,
Northern and VCH allow reuse of their text for personal, non-commercial
purposes only, Northern's robots.txt refuses AI crawlers, and VCH's refuses
its listing pages. Ask each authority for its list with its pharmacy hubs.
Interior Health's own 22 destinations also included a long-term care home.

## Origins: what is assumed

Interior Health's dashboard names three source sites: Kelowna General,
Royal Inland, and "Kelowna Warehouse", whose point is PHSA's Reid's Corner
Warehouse (2355 Acland Rd). That is one regional supply warehouse plus the
regional hospital pharmacies. The other authorities follow the same pattern
from what PHSA and the authorities publish:

- Northern: the four PHSA warehouse sites, all at hospitals (UHNBC, Dawson
  Creek, Fort St. John, Ksyen Regional in Terrace).
- Vancouver Island: the two PHSA warehouse sites (Royal Jubilee, Nanaimo
  Regional General).
- Fraser: PHSA's Langley Fulfillment Centre, Royal Columbian and Surrey
  Memorial.
- Vancouver Coastal: Lower Mainland Pharmacy Services' production centre at
  VGH, and the Langley Fulfillment Centre.

PHSA says its warehouses hold *non-pharmaceutical* supplies, so a warehouse
origin is a stand-in for the region's distribution point, as in Interior
Health's own analysis. Replace a row when its authority confirms its sites.

## Method

`route_criticality.py`, after Interior Health's layers:

Routes use paved roads and the gravel roads the Ministry of Transportation
maintains (`--network moti`, the default), Interior Health's own network
(below). OSM roads tagged unpaved (`surface`, `tracktype`; 68,200 km in BC and
the Yukon, mostly gravel forest roads) are left out unless they are trunk,
primary, a numbered BC highway (BC 20's Hill into Bella Coola, BC 51, BC 52,
BC 31) or a MoTI road: `moti_roads.py` takes an OSM road at least half within
25 m of a Road Features Inventory line, about 15,800 km, 4,300 km of which
MoTI records as paved where OSM says unpaved. No forest service or other
resource road is used: with them a closed highway "detours" over roads a
delivery van would not take.

Each route reports `seasonal_km` and `seasonal_roads`: the gravel MoTI roads
on it that MoTI does not maintain in winter (winter class F) or in summer
(summer class 8), from its maintenance classes. IH's routes use such roads
(their route 2 from Royal Inland to Lillooet takes North Spencer and Texas
Creek roads), so the default keeps them and says so; `--network year-round`
leaves them out (about 1,700 km).

In the 5 December 2026 run, routes with at least 1 km of such road, by route
(1, 2, 3):

| Authority | Routes with seasonal road | Roads |
| --- | --- | --- |
| Fraser | 0, 0, 0 | — |
| Interior | 0, 1, 7 | Hickling, Archie Meadow, North Spencer, Texas Creek |
| Northern | 21, 10, 23 | Wanglar Road (7.9 km on every Fort St. John route 1), Pavilion Road, Roads 213 and 223 |
| Vancouver Coastal | 2, 2, 3 | Pavilion Road |
| Vancouver Island | 0, 0, 20 | Pavilion Road (route 3 off the Island by ferry) |

Wanglar Road is the one that matters: it is a shortcut out of Fort St. John
that every route 1 from the hospital takes, and MoTI does not maintain it in
winter. Whether deliveries use it is Northern Health's to say;
`--network year-round` keeps them on the highway.

Other networks, to check against Interior Health: `--network paved` (paved
roads and numbered BC highways only, the published run before 5 December
2026), `connectors` (also the gravel roads OSM classes secondary or
tertiary), `all` (or `--include-unpaved`, every road). `--closure-radius M`
makes a closure shut every road within M metres instead of the one road.

Where no paved road reaches a site (Tahsis and Zeballos, reached only by
forest roads), that pair is routed over all roads and its routes say so
(`network`, and `routed_on_all_roads` in the report); its alternatives may
then use other gravel roads too. The Yukon's roads are in the graph because
Atlin's only road in comes through the Yukon, and Alberta's because a closed
BC highway can leave a detour through Alberta (IH's backup routes to the East
Kootenay go by Jasper and the Icefields Parkway). The United States is left
out: a delivery does not cross the border.

1. Route 1: shortest route by length (IH reports lengths).
2. A closure is tried on every stretch of route 1 between junctions (a node
   where three or more roads of the network meet; `--candidates junctions`,
   the default): the stretch is closed both ways and the shortest detour
   found (A* guided by the unclosed distances, so exact). A stretch whose
   ends a short local search can join more cheaply than the worst detour
   found so far cannot be the worst, and is not routed (`BYPASS_MAX_POPS`).
   The longest finite detour places the critical point. Neighbouring
   stretches whose detours cost within 100 m of it (`TIE_M`) are the same
   closure as far as the trip is concerned, so the result is a **critical
   stretch**, from where it starts to where it ends along the route
   (`stretch_from_km`, `stretch_to_km` on the point, and
   `critical-stretches.geojson`); the point is its middle, and route 2 avoids
   the stretch under it. The map's importance points are still one every
   2 km. `--candidates spacing` tries one closure every 2 km instead
   (`CANDIDATE_SPACING_M`), the method before 5 December 2026.
3. Route 2 avoids route 1's critical point; step 2 repeats on it. Route 3
   avoids both.
4. A closure that leaves no route, or none within 3 times the route (at least
   1,000 km longer), is "no practical alternative" and never the critical
   point. Ferries are routed over, reported (`ferry_km`) and never closed.
5. A ferry costs the search the road a van would cover at 80 km/h in its
   crossing time (OSM `duration`, else 20 km/h) plus a wait at the terminal
   (`FERRY_ROAD_KMH`, `ferry_waits.json`, stated assumptions). By length
   alone, Victoria to Nanaimo took the Brentwood Bay-Mill Bay ferry to save
   5 km and Vancouver to Bella Coola the summer-only Port Hardy sailing.
   Reported lengths are always real kilometres, ferries included.

### Ferries

The wait is half the interval between sailings (a van arriving at no
particular time) plus the vehicle check-in the operator states, crossing by
crossing, in `ferry_waits.json` with its sources: Tsawwassen-Swartz Bay
1.3 h, Horseshoe Bay-Departure Bay 1.9 h, Kootenay Lake 0.8 h, Upper Arrow
Lake 0.5 h, Needles 0.25 h, an on-demand cable or reaction ferry 5 minutes.
The BC Ferries intervals are one Saturday in winter (5 December 2026), read
from its Current Conditions pages because its schedule pages are closed to
automated clients; weekday and summer sailings differ. A crossing with no
interval read (the Southern Gulf Islands, the less-than-daily northern
sailings, a few small routes) and a ferry the file does not list wait one
hour. `--ferry-wait H` sets one wait for every crossing; `--ferry-wait 0` is
Interior Health's figure. Operating hours (Big Bar, Little Fort, McLure, Usk)
and McLure's winter and high-water closures are listed but not modelled.

The wait is charged once a boarding: OSM draws a BC Ferries crossing as
several ways (berth approaches, links, the crossing), and before 5 December
2026 a wait charged per way was charged three or four times at Tsawwassen or
Horseshoe Bay. A stop at an intermediate terminal still counts as a boarding.

`build_graph.py` keeps a ferry only if a van can board it: a stated motor
tag decides; otherwise a ferry closed to the public (`access`), a rail or
freight barge (`railway=ferry`), a walkway to a berth, one tagged for foot
traffic only, or a known passenger boat (`PASSENGER_ONLY_FERRIES`) is left
out. Before 5 December 2026 the graph held Seaspan's rail ferry across the
Strait of Georgia (`access=no`), and 74 routes (Vancouver Island, Vancouver
Coastal and a Northern route 3) crossed on it, along with Alaska Marine Lines' freight barge, two forestry
ferries, a private ferry and foot ferries to the West Coast Trail and Savary
Island.

Interior Health tried closures only on roads with closure history;
`--candidates closures` does the same from `closures-by-road.geojson`. The
default also tests roads with no recorded closure.

## Checked against Interior Health (5 December 2026)

`compare_ih.py`, IH's own 3 origins and 22 destinations, 28 published OD pairs,
defaults (MoTI roads, Alberta in the graph, a closure on every stretch
between junctions, each ferry's own wait):

| | Median length difference | Within 2% | Within 10% |
| --- | --- | --- | --- |
| Route 1 | 0.5% | 21 of 28 | 28 of 28 |
| Route 2 | 1.2% | 19 of 28 | 28 of 28 |
| Route 3 | 1.1% | 15 of 28 | 20 of 28 |

Critical points: median 18 km from IH's (26 km with a closure every 2 km).
The routes reproduce IH's; the critical points agree on the road more often
than on the place.

**Where the critical points differ.** `compare` also places each IH critical
point on our route of the same rank and reads it against the closures our run
tried there (`critical_points_by_road`; IH names no road, so the road is
ours). 49 of IH's 56 points lie on our route, 28 of them on the same road as
our point, a median 22 km along it, and 8 inside our critical stretch.
Closing the road at IH's point costs, on our network, a median 44% of the
detour at our own point, and at least 90% for 20 of the 49. On a highway with no junction for tens of kilometres every
closure gives about the same detour, so there the two methods agree on the
stretch and place the point differently on it; where side roads give partial
bypasses the detour changes along the road, and IH's point is not the worst
closure on our network. What decides the place was tested on 5 December
(below, **What places a critical point**). On the paved network (the run before 5 December) IH's
route 2 detours were 10-40 km where ours had no near alternative (Barriere
745 km extra, Cariboo Memorial 577 and 683 km): IH's network had the gravel
side roads that `moti` now adds.

**Variants tried** (all on IH's pairs; route lengths as median difference):

| Run | Route 1 | Route 2 | Route 3 | Critical points, median | IH's extra km vs ours, median |
| --- | --- | --- | --- | --- | --- |
| `--network paved` (published before 5 December) | 0.8% | 3.8% | 18.2% | 40 km | not rerun |
| `--network connectors` | 0.5% | 2.7% | 20.6% | 42 km | 25 km |
| `--network all` | 1.1% | 3.5% | 8.9% | 35 km | 7.0 km |
| `--network all --closure-radius 1000` | 1.1% | 6.6% | 16.3% | 52 km | 27.5 km |
| `--network all --closure-radius 3000` | 1.1% | 6.0% | 15.7% | 51 km | 30 km |
| `--candidates closures` (paved) | 0.8% | 5.4% | 19.8% | 45 km | 27 km |
| `--network moti` | 0.5% | 1.2% | 2.0% | 28.5 km | 3.4 km |
| Alberta in the graph, paved | 0.8% | 3.4% | 9.6% | 38 km | 22.7 km |
| Alberta in the graph, `--network moti` | 0.5% | 1.2% | 1.1% | 26 km | 3.4 km |
| Alberta in the graph, `--network year-round` | 0.5% | 1.4% | 1.6% | 22 km | 6.1 km |
| Alberta in the graph, `--network moti --ferry-wait 0` | 0.5% | 0.8% | 1.5% | 22 km | 2.9 km |
| Alberta in the graph, `--network moti --closure-radius 500` | 0.5% | 1.2% | 5.8% | 33 km | 8.8 km |
| Alberta in the graph, `--network moti --closure-radius 1000` | 0.5% | 1.6% | 9.1% | 39 km | 12.8 km |
| Alberta in the graph, `--network moti --closure-radius 2000` | 0.5% | 3.5% | 8.4% | 50 km | 22.1 km |
| Drivable ferries, each ferry's wait, `--candidates spacing` | 0.5% | 1.2% | 1.8% | 26 km | 3.0 km |
| Drivable ferries, `--candidates spacing --ferry-wait 0` | 0.5% | 0.8% | 1.5% | 22 km | 2.9 km |
| **Drivable ferries, each ferry's wait, junctions (default)** | **0.5%** | **1.2%** | **1.1%** | **18 km** | **2.0 km** |
| Drivable ferries, junctions, `--ferry-wait 0` | 0.5% | 0.8% | 1.1% | 18 km | 2.0 km |

The first seven rows are on the BC and Yukon graph; the rows before
"Drivable ferries" on a graph that still held freight and passenger ferries
(none on IH's routes) and charged a one-hour wait at every crossing. The last column is
IH's worst detour (its next route's length less this one's) against ours,
per critical point; before 5 December it was read from IH's
`Length_Difference`, which sits on the wrong point (below), and the column
read about 30 km.

Within 10% with the defaults: route 1 28 of 28, route 2 28, route 3 20
(paved: 24, 20, 13). Junctions take about 1.7 times as long as a closure
every 2 km (18 minutes against 11 for IH's 28 pairs).

IH's routes 2 and 3 lie between our paved and all-roads runs: paved, ours run
longer (route 3: 14 longer, 6 shorter by more than 2%); all roads, shorter (4
longer, 20 shorter), because a single closed road is passed on a parallel
local or forest road (Kelowna to Penticton route 3: IH 354 km, ours 180 km).
Closing an area round the point removes that bias (route 3: 11 longer, 11
shorter) but scatters the rest. The gravel connectors alone do not supply the
roads IH used. Closing only roads with closure history matches worse on every
measure, so IH most likely tried closures everywhere, as here. The published
run stays on paved roads: it is the network a delivery van uses, and IH's
network is not known. Asking IH which network they routed on would settle it.

**IH's network, read from their routes.** IH's route layer carries each
route's line. Matched every 25 m to our graph (`compare_ih.py network`,
26,288 km over 84 routes):

- **Gravel.** 1,664 km run on roads OSM marks unpaved, other than numbered BC
  highways, and 1,502 km (90%) of that on roads MoTI maintains, mostly what
  MoTI records as gravel (Skimikin Road, Douglas Lake Road, North Bonaparte
  Road, Dog Creek Road, Pavilion-Clinton Road). Forest service roads carry
  8.5 km in all: IH's network kept public side roads and left resource roads
  out, which `--network moti` reproduces.
- **Alberta.** 1,838 km lie off our BC and Yukon graph, and 214 km (short
  scattered stretches) once Alberta is in it: route 3 from Kelowna and
  Kamloops to the East Kootenay, and routes 2 and 3 to the Elk Valley, go by
  the Yellowhead, Jasper, the Icefields Parkway and Kananaskis. None enters
  the United States.

With both, route 3 comes within 1.1% of IH's (median). The routes still off
are mostly ones whose critical point lands elsewhere, so the backup route
avoids a different road (Royal Inland to Lillooet route 3: IH 288 km, ours
597 km). With a one-hour wait at every crossing, Royal Inland to Creston and to
Kootenay Lake route 1 ran 10% longer than IH's: IH's take the
Needles-Fauquier ferry (and to Creston the Kootenay Lake ferry), which the
hour kept ours off. With no wait (`--ferry-wait 0`; the crossing time still
counts) every route 1 and route 2 came within 10% of IH's and Royal Inland to
Kootenay Lake route 2 was 464.6 km against IH's 464.5: IH most likely charged
no wait. With each ferry's own wait (Needles 15 minutes) Royal Inland to
Kootenay Lake comes within 5%; to Creston route 1 stays 9.9% longer, because
the Kootenay Lake ferry's 50 minutes keep it on the highway. Each ferry's
wait is the default, a stated assumption for a van arriving at no particular
time; `--ferry-wait 0` reproduces IH. `moti` with
Alberta is the default since 5 December 2026. `year-round` moves six of
IH's routes, around Lillooet, Clinton and the Cariboo, where IH's backups use
gravel roads MoTI does not maintain all year (Royal Inland to Lillooet
route 2: IH 236 km, `year-round` 597 km).

**What places a critical point** (5 December 2026; scripts kept outside the
repository, figures here):

- **IH's critical-point layer.** Each OD pair has two points. The one IH
  labels "second best" lies on IH's route 1 and the one labelled "third" on
  route 2 (the comparison has always paired them so). The "third" point's
  `Deflected_Length` is route 2's length and its `Length_Difference` route 2
  less route 1: the figures of the route-1 closure, carried on the next
  point. The "second best" point carries none.
- **The rule is the same.** Our worst detour on a route is a median 3.4 km
  from IH's (2.9 km with no ferry wait). IH, too, kept the closure with the
  longest detour.
- **Where the points still differ** (28 points each on routes 1 and 2):

  | IH's point | Route 1 | Route 2 |
  | --- | --- | --- |
  | On our critical stretch (closures within 1 km of our worst detour) | 7 | 5 |
  | Same worst detour, a few km outside our stretch | 8 | 6 |
  | A different worst detour | 8 | 11 |
  | Not on our route | 5 | 6 |

  On the first row both methods found one stretch and put the point at a
  different place on it; our point is the first worst closure along the
  route. On the second, closing the road at IH's point lets our network pass
  on a local road IH's did not use (Kelowna Warehouse to Royal Inland: Pinaus
  Lake and Barnhartvale roads round BC 97 at Falkland). No tie-break rule
  (first, last or middle of the stretch, most closures, closures times
  detour, closed roads only) brings the points within 5 km of IH's for more
  than 9 of 28.
- **Closing IH's own points on our network** gives routes 2 and 3 within a
  median 1.4% and 2.9% of IH's (no ferry wait; 25 and 21 of 28 within 10%),
  no closer than our own points give: IH's points do not explain the
  remaining route differences, the network does. Royal Inland to Lillooet is
  the exception: with IH's two points closed, our route 3 is 287.8 km against
  IH's 287.9. On our network every closure on route 2's last 67 km into
  Lillooet (North Spencer Road among them, one critical stretch)
  leaves a 597 km detour; IH's point is on BC 12 1.1 km before that stretch
  starts, where the 288 km detour is still open. IH's network must have a
  way round that stretch which ours lacks, or IH did not try a closure on
  it; its points carry no road name to tell which.
- **Area closures** (`--closure-radius`, every road within 500 m to 2 km)
  match worse on every measure (table above): IH closed a road, not an area.
- **Avoiding unpaved roads** (unpaved roads costing 1.3, 2 or 5 times their
  length, the way ArcGIS travel modes avoid them), on the MoTI network or on
  every road, with IH's points closed: plain `moti` matches best (route 3
  2.9%; every road at 5 times, 6.5%).
- **Which gravel roads.** IH's lines run on 663 km of gravel MoTI road, in
  every MoTI winter and summer class (60 km winter F, 46 km summer 8: North
  Spencer and Texas Creek roads). Our shorter detours use 23 km of gravel
  MoTI road that IH's do not (6 Mile Creek, Pinaus Lake, Paxton Valley,
  Martin Prairie roads), in the same classes. No MoTI class separates them;
  the remaining differences are single roads.

DriveBC closures: the most-closed stretch (Highway 1, Rogers Pass) has 236
hazard closures 2006-2025 here (231 snow and avalanche) against IH's 211 for
2006-2024 (210). IH's "all closures" appears to count hazard closures only,
so `hazard_closures` is the comparable figure, not `all_closures`.

Each critical point carries its road's DriveBC closure history (`closures`:
hazard closures, days, years, main hazard), as Interior Health's critical
points carry `sum_unique_days`; each importance point its road's count; each
route the kilometres it runs on roads closed for a hazard and its most-closed
stretch. The join is made only when `closures.py` counted on the same graph
(`graph_fingerprint`). `route_hazards.py` adds each route's kilometres in the
200-year flood depths, through ground burned since 2006, and the landslide
database entries within 250 m: context for the route, not a chance of closure.

`closures.py` counts DriveBC closures on each road stretch. What counts as a
closure differs by era because the source does (see the script). Hazard groups
are a display taxonomy, first match wins, in `GROUP_RULES`.
