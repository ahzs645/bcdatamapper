# Climate & health portals: gap review against bcdatamapper / PGMaps

Reviewed 2026-12-14. Every endpoint below was fetched live that day; Prince George (PG) values are from real responses.
The raw extracts were working files and are not kept; re-fetch from the endpoints named here. Sizes, consolidation targets, which indices can be computed, and where each feature goes in PGMaps are in [climate-health-sizes-and-plan.md](climate-health-sizes-and-plan.md).

## What we already have (relevant to these sites)

- Climate projections: BC-wide CanDCS-U6 SSP585 (16 Northern Health indicators: tg_mean, CDD/HDD, txgt_29, tx_max, tn_min, tr_18, frost/ice days, frost-free season, precip annual/seasonal, ClimateBC snow); CanDCS-M6 fixed products (60, ClimateData.ca); EchoScreen consultant days>29 °C and precip change; CCISS; forest drought.
- Hazards: BC drought, RFC flood advisories, flood studies index, Snow Survey, Hazard Insights (local cache only, Access Only).
- Air: monitors, BC CAAQS 2022-24 (PM2.5/O3/NO2/SO2 stations + air zones), ECCC modelled PM2.5, fire danger, CANUE.
- MHCCA CVI: input CSV (193 FSAs x 76 vars), 80-row source catalogue, audit — no final scores.
- Water: Northern Health drinking water facilities, notices, bacteriological/chemical samples, IH advisories; EnMoDS sampling locations.
- Geography: HA / HSDA / LHA / CHSA, regional districts, municipalities, FSA, DA/DB (PG + BC DA chunks), CSD/CD, economic regions, BCFWA watersheds, CIMD.
- UX already in PGMaps: bivariate legend (scorebuilder), side-by-side/swipe, rankings, share links.

## 1. Missing datasets (by priority)

| # | Dataset | Source | Licence | Geography / hierarchy | Effort | Notes |
|---|---|---|---|---|---|---|
| 1 | **Drinking Water Sources** (intakes/wellheads 1,937; protection zones 931; source areas 532) + Community Watersheds (466) | BC WSS branch via openmaps WFS | OGL-BC | HA > RD (text); system > intake > zone; system > source area (aquifer / contributing watershed); links to GWELLS, water rights PODs, EnMoDS | S | One WFS GeoJSON request each. FFG RD has 82 intakes but **no protection zones** (PG CWS wells link to aquifers AQ_0087/0090/0092/1017). |
| 2 | **BC Radon Map** (% homes >200 Bq/m³, P50, P95, n, 4 risk classes) | BCCDC (BCRDR) | none stated; credit BCRDR | HA 5 > HSDA 16 > LHA 89 > CHSA 218; plus Municipality 160, RD 28; n<20 suppressed | S | Shiny-only: xlsx export via headless session (37 KB, 376 rows). Joins to our existing CHSA/LHA boundaries. PG City Central CHSA: 41% >200, P95 880. |
| 3 | **Heat-wave vulnerability & exposure** (12 sensitivity vars, 10 coping distances, vulnerability, exposure °C, 40 m SUHII raster) | Université Laval / CMHC | attribution | Canada > Prov > CMA/CA (28 in BC) > DA 2021 clipped to ecumene (PG 155) | S–M | ArcGIS FeatureServer GeoJSON (`Vul_exp_EN/FeatureServer/26`) + per-CMA zip (PG 18 MB). **PG coping data is broken** (pools/community centres 500-750 km away) — show with caveat or recompute coping from our own facility layers. Classes are per-province quintiles. |
| 4 | **MHCCA CVI final scores** (observed + projected CVI, E/S/AC 0-1, pop-weighted ranks, climate anxiety, discrepancy) | SFU HEAL / MHCCA | none stated | FSA 193 | S (already extracted) | Recovered from the live Shiny session; raw sub-index scores not recoverable (only 0-1). PG FSAs rank #1,2,3,5,7 observed (driven by Exposure). App's projected Top-10 list disagrees with its own map. |
| 5 | **StatCan CISV + CISR** (Social Vulnerability / Resilience Index 2021, 4 + 3 dimensions) | Statistics Canada | OGL-Canada | DA | S | Pull from StatCan directly (ClimateInsight just repackages it). Complements CIMD. |
| 6 | **Energy poverty index** (≥6% income on energy) | Efficiency Canada / StatCan custom tab | check | DA | S | Seen in ClimateInsight; source from Efficiency Canada. |
| 7 | **NAPS full archive**: hourly continuous 1974-2024, annual percentile summaries, integrated PM2.5 ions/metals, VOC (110 species incl. benzene), station classification, 8 historical PG sites | ECCC | OGL-Canada | Station > CMA/CA > Air zone; pollutant tree DB > group > analysis > parameter (341 params) | M | Quick-download zips (BC integrated 5.4 MB, BC continuous 517 MB) + Data Catalogue annual summaries. Enables time series and exceedance counts. |
| 8 | **Plan2Adapt regional summaries + impacts rules** (tas, pr, snow, GDD, HDD, CDD, FFD; p10/p50/p90; 2030s/50s/80s; 64-76 rules by sector) | PCIC | open, AS IS | BC 1, RD 29, HA 5, Ecoprovince 9, Forestry Region 8, FN Language Family 8, Territory by exonym 34 (94 polygons) | S | Static files: `plan2adapt/files/stats/{slug}.csv`, `impacts/{slug}_{period}.json`, regions GeoJSON. FFG 2050s: +2.69 °C, FFD +31, 38/64 rules true. |
| 9 | **SCIP salmon exposure indicators** (peak flow & day, high/low-flow days, days water >19 °C, monthly/daily flow & water temp) | PCIC | PCIC terms | Basin 13 > FWA watershed group 246 > DFO Conservation Unit 389 (7 species); upstream-of-point | M | PG Fraser: days >19 °C 2 -> 76 by 2080s; peak day 165 -> 144. CU boundaries/outlets via `scip-api/region`. |
| 10 | **PCIC weather anomaly** (monthly tmin/tmax/precip vs 1971-2000, ~1,400 stations, 1970-now) | PCIC PCDS | PCDS + agency terms | Station; network | S | Live JSON API with CORS — can be called from the browser, no scraper needed. |
| 11 | **PCIC Climate Explorer extras** beyond U6 list: fdd, rain, rx2/5day, cwd, sdii, r10/r95p/r99p, gsl, wsdi/csdi, dtr, tx90p/tn10p, return levels rl10-50; all 4 SSPs; flood return periods (rp2-rp200) for Fraser/Peace/Columbia | PCIC | open | 1/16° grid; any polygon via `pcex/api/data` | M | ncWMS for raster display. |
| 12 | **PCIC hydrology**: CHYP reach-scale streamflow / water temp / dissolved O2 (48k reaches, 455 lakes, CMIP6); VIC-GL gridded SWE/runoff/soil moisture; ~190 station naturalized flows | PCIC | open | Reach > upstream/downstream network (OGC API Features + MVT) | M–L | Large NetCDF; query per point. |
| 13 | **BC PRISM 800 m normals** (1971-2000, 1981-2010, 1991-2020; pr, tmax, tmin) + BC Station Data (6,977 stations, 22 networks, observations API) | PCIC | open | grid / station | S–M | THREDDS (server-side only). PG 1991-2020 precip 635 mm. |
| 14 | **ClimateInsight hazard likelihood** (flood, heat, wildfire, permafrost, 1-5, 3 periods) and DA infra counts | ICLEI Canada | **no open licence** | DA | — | Don't copy; their climate values are CSD values pasted onto DAs anyway. Use as a design reference, rebuild from open sources (ODHF, ODRSF, ODEF, Can-BICS, RNF, CPTND). |
| 15 | **Yale CCOM 2018 climate opinion** (9 questions, 17 columns) | YPCCC / UdeM | **no redistribution** | National > Province 10 > Federal riding 335 (2013 order; BC 42) | — | Needs permission. PG-Peace River-N.Rockies riding is lowest in BC on most questions (carbon tax support 45.9%). Federal electoral districts are also a missing geography. |
| 16 | **MHCCA CDMS survey** (climate anxiety, K6, heat dome / atmospheric river impacts; 3 waves, 1,704 rows) | MHCCA | none stated | FSA, HSDA | M | Contains **full postal codes**: aggregate to FSA and suppress small cells. PG FSA n = 5-23. |
| 17 | First Nations Climate Action Network listings (247 orgs, 11 themes, 8 regions) | ArcGIS (RCAN) | none stated | 8 custom BC regions | S | Contact fields present: do not ingest them. |
| 18 | Leads from NCCEH June 2024 scan | — | — | — | — | StatCan household A/C prevalence (heat indicator); ECCC extreme-weather attribution; POLIS wildfire report; Health Canada wildfire smoke effects. No new BC datasets besides radon. |

## 2. Missing hierarchies / geographies

- **Federal electoral districts** (2013 and 2023 orders) — Yale CCOM.
- **CMA/CA** level (PG CA 59970) — Laval heat, NAPS stations carry CMA_CA.
- **DA clipped to ecumene** (dasymetric) — Laval; we have an `ecumene` folder in census output, could reuse.
- **Ecoprovinces, Forestry Regions, First Nations Language Families, Territory by exonym** (Plan2Adapt's 94 regions).
- **DFO salmon Conservation Units** (389) and **SCIP basin > FWA watershed group** chain; **upstream/downstream reach networks** (CHYP).
- **Air zones** exist; NAPS adds station classification (site type, urbanization, land use, scale, core tier).
- **Drinking-water system hierarchy** (system > intake > protection zone; source area) with ID joins to GWELLS / water rights / EnMoDS.
- Indicator hierarchies to model: CVI (Exposure / Sensitivity / Adaptive capacity > dimensions > variables, observed vs projected); Laval (Vulnerability = Sensitivity + Coping; Exposure separate); CISV 4 dims / CISR 3 dims; NAPS pollutant tree (database > group > analysis > parameter); Plan2Adapt rules (category > sector > effect).

## 3. Visualizations / features we may be missing

- **Climate x socio bivariate map** (ClimateInsight: 4x4, Lab-blended, fixed national climate breaks; Laval: vulnerability x exposure 4x4). We have a bivariate legend in scorebuilder — check it can pair a climate layer with a socio layer.
- **Period switcher** baseline / mid / end with a small 3-point chart per area (ClimateInsight); **percentile fan/band graph** p10-p90 over periods (Plan2Adapt).
- **Rules-based impacts panel** (Plan2Adapt: which impacts fire for this region/period, by sector, with "show false rules").
- **Synced side-by-side maps** historical vs projected (Plan2Adapt) and vulnerability vs heat-island raster (Laval).
- **Per-area profile page** with PDF export (ClimateInsight community profile).
- **Area export**: selected DAs + their infrastructure to GeoJSON/CSV (ClimateInsight); custom station/pollutant/date query download (NAPS).
- **Station time-series and anomaly views**: monthly anomaly markers with diverging scale and month/year stepper (PCIC WAV); hourly NAPS series and percentile summaries.
- **Upstream watershed from a click** + downstream path (SCIP/CHYP), with indicator graphs at the outlet.
- **Population-weighted ranking table** and Top/Bottom-10 maps (MHCCA) — and showing actual values, which MHCCA's dashboard never does.
- **Suppression display** ("insufficient data", n<20) and sample-size tooltips (radon).
- **Drill-down navigation** national > province > riding with "+x from national average" tooltip (Yale).
- **Postal-code / FSA lookup** to area (ClimateInsight, radon search).
- Print/export at 300 dpi with title (Laval), light/dark app variants.

## 4. Data-quality cautions found

- ClimateInsight climate values are CSD-level copied to every DA; its `socio=econ_dependency` URL id is legacy (the code no longer recognizes it, so the map probably shows the climate layer only; read from the code, not confirmed in a browser).
- Laval PG coping capacity is driven by missing facilities in the source.
- MHCCA projected Top-10 list does not match its own map; report Table 4 mean and Table 7 bottom-10 look wrong.
- Yale riding `TotalPop` is ~24x the adult population; ridings use the 2013 boundaries.
- Provincial DWS has no protection zones for Fraser-Fort George.
- Radon "last updated" is generated at request time; the lung-cancer risk estimates mentioned in its welcome text are not in the data.
