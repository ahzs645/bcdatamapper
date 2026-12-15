# Climate & health additions: sizes, consolidation, indices, dev-menu features

Measured 2026-12-14/15 (raw = GeoJSON as downloaded, gz = gzip -9; "50 m"/"250 m" = mapshaper 0.6.113 topology-preserving simplification in EPSG:3005, WGS84 6 dp out). "est." = extrapolated. Companion to [climate-health-portal-review.md](climate-health-portal-review.md), which lists what each portal holds and its endpoints.
The measurement scripts and downloads were working files and are not kept; every number here was measured once on those dates.

## 1. Geographies

| Geography | BC features | Raw | gz | 50 m gz | 250 m gz | Consolidate? |
|---|---|---|---|---|---|---|
| Federal ridings 2013 order (cartographic, StatCan 2021) | 42 | 93.9 MB | 29.5 MB | 562 KB | 148 KB | New. IDs = Yale CCOM's, so Yale data joins by ID |
| Federal ridings 2023 order (cartographic, StatCan 2026) | 43 | 63.0 MB | 23.4 MB | 1.10 MB | 256 KB | New. Most of the 50 m size is islands; dropping islets / clipping digital file cuts it |
| CMA/CA 2021 | 28 | 13.9 MB | 5.08 MB | 139 KB | 47 KB | **Derive**: dissolve our CSDs by the CMA code already in `bc_db_population_chsa_crosswalk.json` (area diff 0.0001%) |
| DAs clipped to ecumene — Laval (all attrs) | 6,436 | 74.2 MB | 25.1 MB | 2.34 MB | 1.72 MB | Join attrs to our DAs by DAUID (6,436/6,436) |
| — Laval IDs only | 6,436 | 44.2 MB | 11.1 MB | 1.02 MB | 431 KB | |
| — ours: DAs x StatCan ecumene (all BC) | 7,676 | 14.9 MB | 3.73 MB | 1.00 MB | 481 KB | From existing files, but far coarser (PG: 5,206 km² vs Laval 315 km²) |
| — ours: GHSL rebuild BC (est.) | ~7,800 | — | ~11 MB | ~1 MB | — | PG GHSL pilot already matches Laval 99%; needs 4 GHSL tiles (~64 MB) + full BC DBs (~19 MB gz) |
| Plan2Adapt regions (all 7 groups) | 94 | 1.36 MB | 513 KB | — | — | Mostly duplicates |
| — Regional districts | 29 | 119 KB | 43 KB | 17 KB | 13 KB | **Duplicate** of our CDs (`parents/cd.geojson`, same 29 names) |
| — Health authorities | 5 | 13 KB | 6 KB | 3 KB | 3 KB | **Duplicate** (alias "Vancouver Coast"/"Vancouver Fraser") |
| — Forestry regions | 8 | 19 KB | 7 KB | 4 KB | 4 KB | **Duplicate** of `BCNR/nr_regions.geojson` |
| — Ecoprovinces | 9 | 17 KB | 7 KB | 4 KB | 4 KB | New; use BCGW `ERC_ECOPROVINCES_SP` (11, 397 KB gz at 50 m) for display |
| — FN language families | 8 | 379 KB | 158 KB | 23 KB | 15 KB | Partly FPCC (39 languages, 70 KB gz). Ship P2A's own polygons with P2A stats (licence check FPCC) |
| — Territory by exonym | 34 | 619 KB | 257 KB | 58 KB | 37 KB | Same; dated names |
| Salmon CUs — SCIP simplified | 389 | 908 KB | 323 KB | 241 KB | 239 KB | New; enough for display |
| Salmon CUs — DFO official (7 species, overlapping) | 389 | 543.8 MB | 156.2 MB | 9.14 MB | 2.11 MB | New; same 389 as SCIP (codes differ by zero-padding) |
| CU sites (DFO) | 7,193 pts | 4.51 MB | 392 KB | — | — | New |
| SCIP basins | 13 | 122 KB | 47 KB | 36 KB | 34 KB | **Derive**: dissolve our watershed groups (inland within 0.5%) |
| SCIP watersheds | 246 | 618 KB | 236 KB | 188 KB | 180 KB | **Duplicate** of our FWA watershed groups (same 246 codes) |
| CHYP river reaches | 48,261 lines | 104.8 MB (WGS84) | 29.1 MB | 5.40 MB | 1.80 MB | New; only browser-sized stream network. Download with one `limit=60000` request (offset paging duplicates) |
| CHYP lakes | 455 | 20.0 MB | 4.36 MB | 471 KB | 126 KB | New |
| CHYP vector tiles z4–13 | — | ~243 MB (est.) | — | — | — | BC Albers tile grid, not web mercator |
| FWA stream network (reference) | 4,907,440 | ~9.9 GB (est.) | ~2.0 GB (est.) | — | — | Server tiles only |
| DWS intakes/wellheads | 1,937 pts | 2.30 MB | 147 KB | — | — | New; 233/360 NH systems match our NH facilities (65%); EnMoDS 245/268 |
| DWS protection zones | 931 | 7.67 MB | 1.95 MB | 123 KB | 87 KB | New; none in Fraser-Fort George |
| DWS source areas | 532 | 22.9 MB | 7.37 MB | 967 KB | 251 KB | New |
| Community watersheds | 466 | 6.96 MB | 2.21 MB | 254 KB | 148 KB | New |

Drinking-water hierarchy: 1,347 systems (keyed by name only), 517 intakes → 931 links → 780 zone IDs; 1,160 intakes → 532 source areas; well tags 1,600, POD 885, EnMoDS 268.

Net new geography for the app (sensible simplification): ~6–8 MB gz in total, dominated by DFO CUs (2.1 MB at 250 m), CHYP rivers (1.8 MB), Laval DAs (1–2.3 MB) and ridings (0.4 MB).

## 2. Datasets

| Dataset | Rows | Source size | App-ready | Merge target | Licence |
|---|---|---|---|---|---|
| DWS attributes (4 layers) | 3,866 | 39.8 MB raw | ~2.9 MB gz with polygons at 10 m; ~1.2 MB at 50 m | NH water facilities (name), EnMoDS (ID), GWELLS, water rights | OGL-BC |
| Radon | 376 (+140 suppressed) | 37 KB xlsx | **6 KB gz** | BCMoH HA/HSDA/LHA (100%), RD 28/28, munis 159/160, CHSA 207/218 (2018 vs 2022 edition: 11 splits need crosswalk) | none stated |
| Laval attrs BC | 6,436 x 47 | 2.9 MB CSV | **467 KB gz** | `census/output/bc-da-simplified` by DAUID | attribution |
| Laval SUHII raster | BC 36,916 x 44,906 px | 176 MB tif (141 MB zip) | ~21 MB COG uint8 (PG ~2.5 MB) | new raster layer | attribution |
| MHCCA final scores | 193 x 18 | 33 KB | **15 KB gz** (+91 KB to inputs.json) | `bc/mhcca-cvi/output/inputs.json` rows[].scores | none stated |
| StatCan CISV + CISR | BC 7,848 (491 null) | 282 MB gdb zip | **174 KB gz** | DA variables / beside CIMD | OGL-Canada |
| Energy poverty (Efficiency Canada) | 751 BC CSDs | est. 0.2–0.4 MB | est. 50–100 KB | canada-csd by CSDUID | **unknown** (gated form) |
| NAPS continuous BC | 80.4 M hourly rows, 166 stations, 1974–2024 | 517 MB zip / 3.45 GB CSV | daily mean/n/max **18.9 MB gz** (parquet 13.7 MB); PG only 629 KB gz | `air/output/bc/bc_air_monitoring_stations.csv` (69/73 active stations within 500 m) | OGL-Canada |
| NAPS integrated BC | 541k rows, 12 stations, 2019–2026 | 5.4 MB zip | est. 2–3 MB | same | OGL-Canada |
| NAPS annual summaries | 2005–2024 | national 83 MB | est. 1.4 MB gz BC | derivable from continuous | OGL-Canada |
| Plan2Adapt stats + impacts | 120k rows; 280 impacts files | 42.7 MB | **141 KB gz** p10/p50/p90 table | our RD/CD, HA, NR regions; + P2A FN polygons | open, AS IS |
| SCIP indicators | 616 files | est. 3.4 GB float32 | ~2 MB u16 ensemble medians (15.6 MB all GCMs) | FWA groups + DFO CUs | PCIC terms |
| Weather anomaly (WAV) | ~900 stations x 683 months x 3 | ~748 MB JSON (77 MB gz) | **0** — live CORS API; mirror est. 6–10 MB | none | PCDS + agency |
| Climate Explorer extras (12 new indices) | 240 arrays x 18,012 cells | — | **~8.6 MB u16** (6.1 unique) | **CanDCS-M6 pack** (same MBCn grid; 12 of 28 indices already there) | open |
| Flood return periods (Fraser/Peace/Columbia) | 119 arrays | — | ~4–5.6 MB u16 | new | open (CMIP5 CanESM2 only) |
| PRISM 800 m normals | 21 files | 47.5 GB total | est. ~9 MB (1991–2020 annual 3 layers) / ~110 MB with monthly | beside ClimateBC PAS (same PRISM basis) | open |
| CHYP reach series | 48,261 reaches | est. ~580 GB daily | est. 4–6 MB gz per-reach indicator table | CHYP rivers by subid | open; **series not exposed publicly** |

## 3. Consolidation summary

- **Reuse, don't add:** SCIP watersheds = our FWA watershed groups; SCIP basins = dissolve of them; CMA/CA = dissolve of our CSDs; Plan2Adapt RDs/HAs/forestry regions = our CDs/BCMoH/NR regions (join stats by alias table).
- **Merge into existing files:** MHCCA scores into `mhcca-cvi/output/inputs.json`; CISV/CISR beside CIMD at DA (and extend CIMD from PG-only to BC); radon onto BCMoH/RD/municipality boundaries; Laval attributes onto our DAs; NAPS stations into the BC air-station list by proximity (adds 1974–2024 history + chemistry); 12 Climate Explorer indices into the CanDCS-M6 pack; DWS points linked to NH water facilities, EnMoDS, GWELLS.
- **Genuinely new:** federal ridings, ecoprovinces, P2A First Nations groups, DFO CUs, CHYP rivers/lakes, DWS polygons, SUHII raster, SCIP indicators, flood return periods, PRISM normals.

## 4. Indices: compute or download?

| Index | Compute ourselves? | Evidence | Recommendation |
|---|---|---|---|
| Laval sensitivity + vulnerability | **Yes, exact** | Method reproduced for all 6,396 BC CMA/CA DAs to ~1e-11; quintiles 100% | Compute. Needs 4 housing census vectors our fetch skipped (`v_CA21_4237–4322` range) and BC-wide CMA/CA DA census |
| Laval coping | **Yes (method exact), inputs ours** | PCA reproduced to 4e-11; Laval's BC distances broken (PG median 717 km to a community centre) | Recompute distances with our facilities + `health/delivery-routes/build_graph.py` road graph; rerun BC PCA |
| Laval exposure | Partly | Averaging their raster over the ecumene DA: r = 0.9998, max 0.23 °C | Download raster + aggregate |
| StatCan CISV/CISR | No (method guide behind bot check) | Index = mean of dimensions (verified) | Download published (open) |
| MHCCA CVI | No | Best variant r = 0.944; scores not a linear function of the export (R² 0.994) | Use recovered published scores; update the audit doc |
| Plan2Adapt rules | Not from our data (2 of 83) | Needs seasonal T, FFD, snow, DD, year-to-year SD, p25/p75 | Run PCIC's rules on pcex API stats for our polygons, or download its impacts JSON for 94 regions |
| Energy poverty | No | Needs custom tabulation | Efficiency Canada CSD file (licence unknown) or StatCan request |
| ClimateInsight hazard likelihood | Partly (our own score) | Model undisclosed; M6 covers most climate inputs | Build an open score labelled ours |
| Yale CCOM | No | MRP from survey microdata | Ask permission |
| Radon | No from scratch; upward aggregation approx. | % >200 pooled within 1 point; percentiles approx. (P95 up to 10–24% off) | Download all published levels |

## 5. Dev-menu features (where they go, what exists)

| # | Feature | Reuse | Home | Size |
|---|---|---|---|---|
| 1 | Climate x social bivariate | `scorebuilder/lib/correlationColors.ts`, Correlation Lab, CANUE grid→polygon aggregation | `/dev/climate-vulnerability` (FSA; CVI already has projected temp change), later Correlation Lab | S (CVI-only) / M (grid→polygon tables in bcdatamapper) |
| 2 | Period switch + p10–p90 band chart | bc-climate-u6 bands (13 horizons, p10/50/90), `ClimateStore`, toolkit `LineBandChart`, `Timeline` | new climate-by-area view beside CVI | S switch, M chart |
| 3 | Impacts rules panel | route-card recipe pattern (`lib/forestry/routeCard/report.ts`), kit recipe `if` | same page + area profile | M |
| 4 | Side-by-side maps | `project-story/StoryComparison.tsx` (skips climate grids at :116), toolkit `MapSwipe`, `LinkedGrid` | climate stories + climate-by-area | M |
| 5 | Area profile + PDF | document-kit path below; `project-areas` explorer, region profile dialogs | climate-by-area | M–L |
| 6 | Upstream watershed | nothing yet; FWA codes kept only in PG-area assessment watersheds | `/dev/water-temperature?view=flow`, Nechako | M |
| 7 | Station time series / anomalies | water-temp `SeasonChart` (climatology band), aqmap `MonitorPlotChart`, drought timeseries | water temperature, drought, air | S–M each |
| 8 | Rank tables with values | `regionTable.ts`, `RegionsTab.tsx`, `useMapTable` (CSV/XLSX) | CVI + climate tables | S |
| 9 | Insufficient-data display | scattered (early-learning, census, Index Lab coverage) | shared value-status model | S–M |
| 10 | Postal-code lookup | FSA polygons + boundary search index, BC geocoder calls | CVI page | S |

### PDF exports via document-kit

PGMaps already has the pipeline: `src/lib/documentKit/blocks.ts` (DOM-free block helpers) → `src/branding/kitDocumentFiles.ts` (`kitDocumentHtml`, `kitDocumentDocx`, `kitDocumentPdf` via `docxToPdf`) with Arimo fonts, branded header/footer, provenance tags and `toComplete()` for blanks; export dialog model in `legal-review/ExportDialog.tsx`; map image as a kit `figure` (`parcelReport.ts`).

Area profile outline: `src/lib/areaProfile/facts.ts` (area, climate p10/50/90 by period, social values with rank/n/status, impacts, provenance) → `areaProfileDocument(facts, figures)` (title, map figure, climate table, chart figureGrid, impacts table, social table, methods, sources) → HTML preview / Word / PDF, data as xlsx (`document-kit/xlsx`), facts JSON attached inside the PDF (`layoutDocx(...).toPdf({ attachments })`).

Decisions needed: kit figures are PNG/JPEG only, while `docs/shared-ui.md` says not to rasterise SVG charts for PDFs — either accept high-DPI PNG for kit reports or add SVG figures to document-kit first.

Exports to move onto the kit: Index Lab PDF (jsPDF, `scorebuilder/lib/exportPdfReport.ts`), CCISS HTML reports (`shinyReportExport.ts`, `currentAnalysisExport.ts`), Nechako form reports (jsPDF). Optional: AQ Map image export. Keep: water-temperature svg2pdf chart export.

### Suggested order

1. On `/dev/climate-vulnerability` (no new data): load the recovered scores, rank/percentile/N columns, suppression display, FSA postal lookup, CVI bivariate.
2. Small data adds: radon, DWS + community watersheds, CISV/CISR, Laval attributes (and recomputed coping), Plan2Adapt stats/impacts, federal ridings, CMA/CA dissolve.
3. bcdatamapper build: area-weighted climate tables per boundary (FSA, LHA, CHSA, HSDA, RD) → unlocks period switch, band charts, impacts panel, area profile PDF.
4. Area profile with document-kit; move Index Lab and CCISS exports onto it.
5. NAPS daily archive + station charts; WAV live anomalies; side-by-side climate stories.
6. Larger: SCIP indicators + DFO CUs, CHYP network + upstream, Climate Explorer extras into M6 pack, PRISM, SUHII raster.
