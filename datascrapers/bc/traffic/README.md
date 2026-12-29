# Traffic database for PGMaps

Build the database from this directory in bcdatamapper. Use Python 3.12 with SQLite JSON functions, curl, Poppler's pdftotext and pdftoppm, and Tesseract with English language data. The other input files come from the existing City of Prince George, ICBC and WARS outputs in this checkout.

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

## Survey coverage

All 98 local Ministry archives are represented by counts. Of these, 96 have turning movements and two have short counts. Fifteen publicly linked workbooks are encrypted. Their counts come from separately supplied readable copies, identified in `survey_imports.detail` and `import_notes`.

There are 93 local surveys with vehicle classes, including short count 111. Four local workbooks list 104 bicycle movements separately from the combined motor vehicles. Use `survey_index.has_bicycle_turns` to find them. The `bicycle_turns` table uses the same time, approach and movement columns as `turns`. Survey IDs 90 and 91 also have distinct Saturday windows with a `-sat` suffix.

Use `pedestrian_crossings` for walking. The approach identifies the leg being crossed. North means crossing the north leg in either direction. An all-zero spreadsheet template alone does not establish that someone counted pedestrians. The importer keeps zero periods inside an observed survey and positive pedestrian observations even when there were no motor movements. The 2008 City PDFs use the aligned N, S, E and W columns. Each page must match its printed pedestrian totals before ambiguous time slots are excluded.

### Reproducing the 41 encrypted surveys

The normal build reads two checked-in extracts. The Prince George extract is `supplied_counts.csv`. It has one row per quarter-hour, vehicle turns in north, south, east and west approach order, and counts by crossing leg. The middle class is RVs in 2003 and light trucks, buses and RVs in 2004. Keep that grouping intact. To regenerate this extract after downloading the public archives, run `python supplied.py /path/to/pg-15-decrypted-workbooks.zip` before `python build.py`. Keep the input ZIP outside version control.

The reader checks the original filenames, dates, each turn by vehicle class, pedestrian intervals and printed totals. It keeps only measurements, dates and survey identifiers. Surveys 50 and 69 have a blank north total in the PED footer. The 32 intervals and the TOTAL sheet agree on all four legs. Surveys 73 and 78 have blank pedestrian inputs and zero-valued formulas, so they contribute vehicles only. The 15 files supply 174,121 vehicle movements, 976 crossings and 120 observed hours.

The other 26 surveys use `recovered_counts.csv`. Recreate it with `python supplied.py /path/to/bc-26-decrypted-workbooks.zip --regional`. Both inputs use `decrypted/YYYY-NNNNNN.xls` inside the ZIP. Only the extraction step requires readable copies. The build reads the two CSVs and checks identifiers and observation times. Run `python verify.py` after building to check each survey against the expected totals.

The regional files supply 75,272 vehicle movements in 702 quarter-hours at 25 surveys and 1,605 crossings in 594 quarter-hours at 22 surveys. The middle category is RVs for 2001 and 2003, and light trucks, buses and RVs elsewhere. A blank category means no data. Surveys 43 and 85 lack the middle class. Survey 43 combines three pedestrian age bands per leg. Surveys 57, 77, 81 and 85 have no confirmed pedestrian observations.

Two printed summaries conflict with the time-stamped source sheets. The extractor checks every discrepancy before using the original intervals. Both notes are saved in `import_notes` and `survey_imports.detail`.

- **Houston, survey 100085 (feature 86)**. The three vehicle sheets give 4,749 cars, 280 light trucks, buses and RVs, and 371 heavy trucks. The car and light vehicle footers skip 14:00–15:00. TOTAL omits all 731 vehicles in that hour and its 15:00 row matches the heavy trucks from 14:00. Adding the missing hour and correcting two movements at 15:00 gives 4,655 + 731 + 14 = 5,400. PED has 32 periods and 54 crossings. No crossing counts were added for the extra hour.
- **Burns Lake, survey 100130 (feature 131)**. PED lists 8, 2, 28 and 119 crossings at 14:30, 14:45, 15:00 and 15:15. TOTAL puts the first 8 at 15:00 and skips the next two counts. The four PED leg totals confirm 359 + 2 + 28 = 389 crossings. Only the 17 recorded pedestrian intervals are included. The vehicle templates are empty.

## B.C. coverage

The downloader reads all 1,785 indexed survey archives. Join `survey_imports.survey` to `survey_index.feature_id` for the status, original number, location and local flag. The original URL is in `sources` under `survey-<id>`. The import status describes the extracted family. A workbook can also contain copies, charts, notes and other tables. Counts from different tables can overlap.

- `historical_volumes` has the measurement point's annual and summer daily averages, weekday and weekend figures, seasonal ratio, and 30th and 50th highest hours as printed. Preserve zeros and nulls. The 1994–2003 report is generated in batches. Only individually identified pages are parsed. The geographic index supplies 82 additional 1993 readings. The last annual figure must match that index at every point.
- `detector_readings` expands daily arrays in `count_days` into local times and aligned channel arrays. Filter by survey, file and sheet. The labels and counts share array indices. Repeated labels can represent different loops. A null means the source value was absent or unusable. Times follow the source's convention. The weekly volume grids use quarter-hour starts, while tube reports use hourly starts. Some direction sheets use the survey start date. Preserve the source order for repeated timestamps.
- `classified_intervals` preserves movement, approach and class labels in long-form studies, including crosswalk bicycles and U-turns. `bridge_counts` keeps partially dated Lions Gate Bridge shifts apart. `ferry_counts` stores the monthly leg rows in file order. A leg may repeat for a different vessel. Percentages use percentage points. The remaining detail fields follow the source column order.
- `survey_extracts` retains the original numeric rows for comparison with reviewed_counts. A sheet name and 1-based row and column numbers identify spreadsheet cells. In PDFs the page, vertical position and horizontal positions identify observations. The queue summaries have metric and lane fields. The Route 93 summary uses the year as the row key. Check the cited original before using these for analysis. Repeated summaries and overlapping reports have not been deduplicated in this table.
- `crash_modes` holds the ICBC pedestrian, cyclist, motorcycle and car series independently of `safety`. A crash can occur in more than one series. Never sum the series together.
- `downtown_pedestrians` uses the paired arrows transcribed in `downtown.csv` from the City's 2007 report, figures 6.7 and 6.8. Each number belongs to the axis parallel to the named street. The legend distinguishes February field counts from City counts collected at various times. Exact dates and individual crossing legs are unavailable.
- `scan_tokens` preserves numeric OCR candidates from six image-only reports. Each token has a Tesseract confidence score and a bounding box on the rotated page at the stored pixel dimensions. This partial transcription includes other numbers such as dates. Check the original before interpreting any digit as traffic. Only independently transcribed and checked grids enter map totals. Different OCR versions can give different results.
- `survey_imports` also identifies the metadata-only archive (1218) and the empty workbook (636). These contribute no observations. All 41 encrypted workbooks now contribute counts. Source IDs here are map feature IDs, which can differ from printed survey numbers.

## Reviewed archives and scans

The build keeps the original numeric extracts and runs a second pass over 204 irregular archives and six scans. Each of the 210 entries in `survey_reviews` records the original import status, the checks performed and any limitations. One successful check does not certify every number in a report. For example, survey 436 has 24 labelled hours and no independent printed total.

| Result | Archives | Where to read it |
| --- | ---: | --- |
| Mapped turns or crossings | 94 | `reviewed_studies` links the archive to one or more dated entries in `studies` |
| Controller channels | 66 | `detector_readings` has 42,518 dated rows with aligned label and count arrays |
| Other measurements only | 50 | `reviewed_counts` preserves the original units and time windows |

The 94 mapped archives supply 128 studies across B.C. including 127 with vehicle turns, 87 with classes, 42 with crossings and 23 with bicycle turns. These groups overlap. The maps add 943,712 vehicle movements, 7,445 crossings and 194 bicycle movements across different places, times and durations. These are observation counts. They do not estimate unique travellers or average daily traffic.

For the 144 non-controller archives, `reviewed_counts` expands 971 tables in `reviewed_tables` into 44,547 rows, including 267 from scans. Read `subject`, `sheet`, `day`, `period` and the checks before using the values. Day can be a date range or null. Each row has a JSON array of labels and a parallel array of numbers. A position can be a movement, subtotal, class, rate, duration or another measure. A zero in a movement grid can represent a structurally absent movement. A null represents an unavailable value. Keep sequence order for events within the same second. Select a single table and measure at a time. Adding across columns, tables or overlapping files can count the same traffic multiple times.

```sql
-- Review one record, with its original archive URL.
SELECT r.*, i.status, a.url
FROM survey_reviews r JOIN survey_imports i USING (survey)
JOIN sources a ON a.id='survey-' || r.survey
WHERE r.survey='493';

-- Read individual columns from the checked Nelson scan.
SELECT c.period, j.value AS movement, json_extract(c.counts,'$[' || j.key || ']') AS observations
FROM reviewed_counts c, json_each(c.labels) j
WHERE c.survey='493'
ORDER BY c.table_id, c.sequence, j.key;
```

### Rebuilding and auditing

`build.py` calls `review_archives` after the general readers. It checks the pending IDs, rejects overlapping readers and fails if any targeted archive produces no data. The second pass uses the cached originals, except for the two queue summaries read from the first pass. `reviewed_sheets.py`, `reviewed_pdf.py` and `special.py` check layouts, approach order, time labels, interval sums, class movements or available subtotals as appropriate. Each mapped study requires quarter-hour times and nonnegative integer counts. Vehicle classes must agree with each individual movement. Survey notes identify corrections and exclusions.

`transcribed.json` contains only the hand-checked numeric grids, page references, dates, labels, totals and source PDF hashes. `review.py` checks the PDF hashes and totals before loading the grids. When a PDF changes, render the cited pages, recheck the numbers and reconcile the totals before updating its transcription. Unverified OCR stays in `scan_tokens`.

| Scan | What was checked | Map coverage |
| --- | --- | --- |
| 492, Nelson | Four intervals, 1,546 vehicles across cars and trucks | One hour of turns and classes |
| 493, Nelson | 48 intervals, 14,651 turns and 1,826 crossings across eight pedestrian directions | Turns and walking |
| 759, Coquihalla | Eight hours of southbound toll categories, 8,388 vehicles | Separate hourly table |
| 782, Kelowna | Full and peak counts plus east approach increments | Only one approach has a detailed interval table |
| 973, Golden | 94,726 speed observations and 95,058 classified vehicles | Separate distributions with unequal totals |
| 1510, Salmo | 1,897 vehicle movements at routes 3 and 6. Curwin and the bridge are separate. The bridge columns sum to 22 active trips despite a printed 21 | Only routes 3 and 6 at the indexed point |

Other safeguards include selecting only matching pages from repeated Langley corridor reports, keeping the two 88 Avenue signals separate, excluding brief end-of-shift counts from full intervals and preserving off-grid time labels. Surveys 1251 and 1372 appear to have exchanged workbooks and have no mapped results. Avoid combining queue surveys 471 and 474, identical detector exports 1256 and 1349, and the repeated Lions Gate Bridge dates. Source notes describe further overlaps, date conflicts and partial days.

## Checks

Older spreadsheets can repeat the same observations in peak summaries. Only the original interval table is used. Empty pre-filled slots are excluded. The City study's weekday and Saturday windows use different dates. The page-106 duplicate times, copied subtotal and blank row are left out.

The importer checks all 12 movements in each interval against the combined sheet before keeping a class split. A conflicting class subtotal is recorded in `import_notes`. In survey 103 at 17:45, the truck sheet prints a zero subtotal. Seven truck movements plus 157 passenger vehicles agree with the combined 164, including every individual turn. The database retains the seven movements. An unexplained mismatch on the combined sheet or a bicycle sheet stops the build.

## Historical junctions

`junctions.json` is a reviewed input. Its 44 survey layouts cover 94 dated surveys around Prince George. One additional layout shows the replacement Cameron Street roundabout for comparison. Rebuild and check these tables with the same commands above. Add an assignment only after checking the original survey diagram or approach headings against City imagery from the count year or matching layouts on either side of it. Store the exact study ID and date, including City and Saturday suffixes. A changed access between photos, a conflicting place name or an ambiguous grade separation should stay unassigned. Unknown construction dates stay unknown.

- Each layout uses a WGS84 centre and clockwise arms. The labels string gives the worksheet slot for each physical arm in order. For example, the same Highway 16 arm has slot E in survey 912 and N in City study pg-103-2008-03-15. Join observations through `survey_approaches` on **both** study and approach. Use a left join so conflicting counts survive.
- Centre, bearing and crossing spans were interpreted from the City of Prince George [orthophotos](https://gishub.princegeorge.ca/image/rest/services/Basemaps) for 1997, 2003, 2006 and 2010. Each check used an EPSG:3857 export of a 200 m square at ground scale, 800 × 800 pixels. The underlying resolution varies. The [National Road Network, B.C.](https://ftp.maps.canada.ca/pub/nrcan_rncan/vector/geobase_nrn_rrn/bc/) provided supplementary street-name and orientation checks only. The approach bearing is approximate degrees clockwise from true north looking outward along the road near the junction. A crossing gives two local east/north pairs in metres relative to the centre. These approximate traverses represent the counted road, with oblique spans at Highways 16 and 97. They are not surveyed crosswalk limits, proof of legal crossings or individual paths. Missing coordinates mean no crossing can be drawn.
- `junction_evidence` links to the City services in `sources`. A photo year is evidence, not a construction date. `junction_changes` records separately documented completion years. The [2009 Cameron Street project](https://www.ubcm.ca/sites/default/files/2021-05/2013_Gas-Tax-Outcomes-Report.pdf#page=13) replaced the bridge and added the north roundabout. Earlier counts do not transfer to it.
- `survey_roads` retains worksheet labels independently of any verified geometry. A null road is accepted only for an explicit tee whose absent arm agrees with the column headings. No row means unknown. A recorded zero has no bearing on whether a road existed. In survey 87 the sheet has seven west crossings and four east through vehicles despite the missing west arm. Do not relocate them.
