# Traffic database for PGMaps

Build the database from this directory in bcdatamapper. Use Python 3.12 with SQLite JSON functions, curl and Poppler's pdftotext. The other input files come from the existing City of Prince George, ICBC and WARS outputs in this checkout.

```sh
python -m pip install -r requirements.txt
python sources.py
python build.py
python verify.py
```

The download step populates ignored `cache/`. It keeps existing files. For a new source check, move the cache aside, edit the explicit year and month ranges in `reports()` if needed and download into a fresh cache. Each CSV has a companion file with its original URL. Review the station year and PDF page alignment before replacing a snapshot. The 13 road sections in `corridors.json` were checked against the Ministry's summary reports and segment pages. The importer cross-checks overlapping station and section values. Older last readings sometimes exist only on the segment page.

The builder writes a plain `cache/traffic.sqlite` and a deterministic `output/traffic.sqlite.gz`. Only the gzip file goes through the PGMaps data sync. Do not redistribute raw reports in the app. Check each publisher's terms for external reuse.

## Reading the database

- Start with `sources` and `import_notes`. The map layers in `map_features` have GeoJSON geometry and JSON properties, in longitude/latitude (WGS84). The views `monitoring_stations`, `survey_index`, `historical_counts` and `city_sites` expose searchable fields. Survey availability flags refer to the local import.
- Join `corridors` with `volumes` on segment. Annual and summer are vehicles per day. Use the station reports in `station_volumes` separately. Only measured years are stored. The undated Ministry rendering estimates stay in the road features.
- `road_hours` gives total vehicles in each local clock hour. `hourly` also has lane and direction rows. Filter for one channel. `weekly` contains Ministry weekday profiles, with Sunday numbered zero. The Ministry averages can differ from re-aggregated raw observations.
- `distribution` contains reported band counts and percentages. Order bands by ordinal and choose one metric, year and channel. `speed_summary` has report statistics. Annual distribution totals can differ from reported AADT. The single permanent station is P-42-1NS.
- Join `studies.id` to `turns.study` or `vehicle_classes.study`. Minute is the start of a 15-minute interval, measured from local midnight. Approach refers to the side vehicles arrive from. Count all four approaches once. The class split covers those same vehicles. Class names can have different definitions across studies. `short_counts` holds surveys 111 and 927. `downtown_trucks` preserves the separate 2007 report's aggregate table, including its published averages and rounded shares. Its exact count dates are uncertain.
- `safety` includes all-crash location-year rows from Prince George and WARS Northern Region reports. ICBC amount is crashes, WARS amount is animals, and one WARS row is one report. Unmapped ICBC locations have null coordinates. The local flag limits maps to the PG window. The nearest line calculation uses a local equirectangular approximation at 53.91° N. `matched_safety` requires a section within 75 metres and same-year AADT. Nearby intersections can include cross-street crashes. Do not add the two reporting sources or infer a risk rate from AADT alone.

## Checks

Survey workbooks with inaccessible encrypted sheets remain indexed without observations. Older spreadsheets can repeat the same observations in peak summaries. Only the original interval table is used. Empty pre-filled slots are excluded. The City study's weekday and Saturday windows use different dates. The page-106 duplicate times, copied subtotal and blank row are left out. The program fails on an unexpected workbook layout, an ambiguous report, or totals outside the checks in the importer.
