PRAGMA foreign_keys=ON;
PRAGMA user_version=1;
CREATE TABLE sources (id TEXT PRIMARY KEY, url TEXT NOT NULL, note TEXT);
CREATE TABLE map_features (
  layer TEXT, feature_id TEXT, geometry TEXT NOT NULL, properties TEXT NOT NULL,
  PRIMARY KEY(layer,feature_id)
) WITHOUT ROWID;
CREATE TABLE corridors (
  segment TEXT PRIMARY KEY, highway INTEGER, station TEXT, report_id INTEGER, name TEXT, lon REAL, lat REAL
);
CREATE TABLE volumes (
  segment TEXT REFERENCES corridors, year INTEGER, annual INTEGER, summer INTEGER,
  PRIMARY KEY(segment,year)
) WITHOUT ROWID;
CREATE TABLE station_volumes (
  station TEXT, year INTEGER, annual INTEGER, summer INTEGER, report_id INTEGER,
  PRIMARY KEY(station,year,report_id)
) WITHOUT ROWID;
-- Road, directions and lanes overlap. Always filter for one channel.
CREATE TABLE hourly (
  station TEXT, day TEXT, channel TEXT, hour INTEGER CHECK(hour BETWEEN 0 AND 23),
  vehicles INTEGER NOT NULL CHECK(vehicles>=0),
  PRIMARY KEY(station,day,channel,hour)
) WITHOUT ROWID;
CREATE TABLE weekly (
  station TEXT, year INTEGER, weekday INTEGER CHECK(weekday BETWEEN 0 AND 6), hour INTEGER,
  vehicles INTEGER, days INTEGER, positive_dir INTEGER, negative_dir INTEGER,
  PRIMARY KEY(station,year,weekday,hour)
) WITHOUT ROWID;
CREATE TABLE distribution (
  station TEXT, year INTEGER, metric TEXT, channel TEXT, ordinal INTEGER, band TEXT,
  vehicles INTEGER, percent REAL CHECK(percent BETWEEN 0 AND 100),
  PRIMARY KEY(station,year,metric,channel,ordinal)
) WITHOUT ROWID;
CREATE TABLE speed_summary (
  year INTEGER, channel TEXT, statistic TEXT, value REAL, PRIMARY KEY(year,channel,statistic)
) WITHOUT ROWID;
CREATE TABLE studies (
  id TEXT PRIMARY KEY, title TEXT, day TEXT, lon REAL, lat REAL, url TEXT, source TEXT
);
-- Approach is the side of the junction the vehicle entered FROM.
CREATE TABLE turns (
  study TEXT REFERENCES studies, minute INTEGER CHECK(minute BETWEEN 0 AND 1439 AND minute%15=0),
  approach TEXT CHECK(approach IN ('N','S','E','W')), turn_left INTEGER, through INTEGER, turn_right INTEGER,
  PRIMARY KEY(study,minute,approach)
) WITHOUT ROWID;
-- The four bicycle sheets are outside the published combined motor vehicle counts.
CREATE TABLE bicycle_turns (
  study TEXT, minute INTEGER, approach TEXT, turn_left INTEGER, through INTEGER, turn_right INTEGER,
  PRIMARY KEY(study,minute,approach),
  FOREIGN KEY(study,minute,approach) REFERENCES turns(study,minute,approach)
) WITHOUT ROWID;
CREATE TABLE vehicle_classes (
  study TEXT REFERENCES studies, minute INTEGER, category TEXT, vehicles INTEGER,
  PRIMARY KEY(study,minute,category)
) WITHOUT ROWID;
CREATE TABLE short_counts (
  survey TEXT, day TEXT, minute INTEGER, direction TEXT, vehicles INTEGER,
  PRIMARY KEY(survey,day,minute,direction)
) WITHOUT ROWID;
CREATE TABLE import_notes (source TEXT, note TEXT);
CREATE TABLE safety (
  source TEXT, ref TEXT, year INTEGER, label TEXT, amount INTEGER, lon REAL, lat REAL,
  local INTEGER, segment TEXT REFERENCES corridors, metres REAL, detail TEXT
);
CREATE INDEX safety_comparison ON safety(local,year,source,segment);
-- Restrict comparisons to same-year observations near the selected highway, inside the PG window.
CREATE VIEW matched_safety AS
  SELECT s.*, v.annual FROM safety s JOIN volumes v USING(segment,year)
  WHERE s.local=1 AND s.metres<=75 AND v.annual>0;

-- Plain SQL access to point inventories without parsing a GeoJSON FeatureCollection.
CREATE VIEW point_index AS
  SELECT layer,feature_id,json_extract(geometry,'$.coordinates[0]') AS lon,
         json_extract(geometry,'$.coordinates[1]') AS lat,properties
  FROM map_features WHERE layer!='roads';
CREATE VIEW city_sites AS
  SELECT feature_id,trim(json_extract(properties,'$.StreetName1')) AS street_1,
         trim(json_extract(properties,'$.StreetName2')) AS street_2,
         json_extract(properties,'$.CountID') AS city_count_id,lon,lat
  FROM point_index WHERE layer='city';
CREATE VIEW monitoring_stations AS
  SELECT feature_id,json_extract(properties,'$.SITE_CODE') AS station,
         json_extract(properties,'$.DESCRIPTION') AS location,
         json_extract(properties,'$.TYPE_DESCRIPTION') AS station_type,
         json_extract(properties,'$.PDB_SITE_ID') AS report_id,lon,lat
  FROM point_index WHERE layer='stations';
CREATE VIEW historical_counts AS
  SELECT feature_id,json_extract(properties,'$.LOCATION_DESCRIPTION') AS location,
         json_extract(properties,'$.ROAD_NAME') AS road,
         json_extract(properties,'$.LAST_YEAR') AS last_year,
         json_extract(properties,'$.AADT') AS annual,
         json_extract(properties,'$.COMPOSITE_FLAG') AS composite,lon,lat
  FROM point_index WHERE layer='history';
CREATE VIEW survey_index AS
  SELECT feature_id,json_extract(properties,'$.NAME') AS title,
         json_extract(properties,'$.START_DATE') AS survey_date, lon,lat,
         EXISTS (SELECT 1 FROM turns WHERE study=feature_id) AS has_turns,
         EXISTS (SELECT 1 FROM vehicle_classes WHERE study=feature_id) AS has_classes,
         EXISTS (SELECT 1 FROM pedestrian_crossings WHERE study=feature_id) AS has_pedestrians,
         EXISTS (SELECT 1 FROM bicycle_turns WHERE study=feature_id) AS has_bicycle_turns,
         EXISTS (SELECT 1 FROM short_counts WHERE survey=feature_id) AS has_short_counts
  FROM point_index WHERE layer='surveys';
CREATE VIEW road_hours AS
  SELECT station,day,hour,vehicles FROM hourly WHERE channel='Road';
CREATE TABLE downtown_trucks (
  intersection TEXT, period TEXT, heavy_vehicles_per_hour INTEGER, percent REAL,
  PRIMARY KEY(intersection,period)
) WITHOUT ROWID;

CREATE TABLE historical_volumes (
  feature_id TEXT, year INTEGER, annual INTEGER, summer INTEGER, weekday INTEGER,
  weekend INTEGER, summer_ratio REAL, hour_30 INTEGER, hour_50 INTEGER,
  PRIMARY KEY(feature_id,year)
) WITHOUT ROWID;

-- A pedestrian crosses this leg, irrespective of their direction of travel.
CREATE TABLE pedestrian_crossings (
  study TEXT, minute INTEGER, approach TEXT, pedestrians INTEGER NOT NULL CHECK(pedestrians>=0),
  PRIMARY KEY(study,minute,approach),
  FOREIGN KEY(study) REFERENCES studies(id)
) WITHOUT ROWID;

CREATE TABLE survey_imports (
  survey TEXT PRIMARY KEY, local INTEGER, survey_number INTEGER, kind TEXT,
  status TEXT, detail TEXT, archive_bytes INTEGER
) WITHOUT ROWID;
CREATE TABLE crash_modes (
  mode TEXT, ref INTEGER, year INTEGER, location TEXT, crashes INTEGER,
  lon REAL, lat REAL, match_type TEXT, PRIMARY KEY(mode,ref)
) WITHOUT ROWID;

-- Preserve lane order (and repeated column names) for detector records.
-- One day's readings per source sheet. The view expands them on demand.
CREATE TABLE count_series (
  id INTEGER PRIMARY KEY, survey TEXT, file TEXT, sheet TEXT, labels TEXT, intervals INTEGER
);
CREATE INDEX series_survey ON count_series(survey);
CREATE TABLE count_days (
  series INTEGER REFERENCES count_series, day TEXT, readings TEXT,
  PRIMARY KEY(series,day)
) WITHOUT ROWID;
CREATE VIEW detector_readings AS
  SELECT s.survey, s.file, s.sheet, d.day, r.key AS sequence,
    json_extract(r.value,'$[0]') AS minute, s.labels, json_extract(r.value,'$[1]') AS counts
  FROM count_series s JOIN count_days d ON s.id=d.series, json_each(d.readings) r;
CREATE TABLE ferry_counts (
  survey TEXT, sequence INTEGER, month TEXT, leg TEXT, trips INTEGER, passengers INTEGER,
  passenger_capacity_pct REAL, vehicle_units REAL, vehicle_capacity_pct REAL, detail TEXT,
  PRIMARY KEY(survey,sequence)
) WITHOUT ROWID;

-- Source-coordinate extracts of non-standard count tables. Do not combine
-- overlapping summaries or assume dates, directions or units for these rows.
CREATE TABLE survey_extracts (
 survey TEXT REFERENCES survey_imports, file TEXT, sheet TEXT, row_number INTEGER,
 period TEXT, cells TEXT, PRIMARY KEY(survey,file,sheet,row_number)
) WITHOUT ROWID;
CREATE TABLE classified_intervals (
  survey TEXT, file TEXT, sheet TEXT, observed_at TEXT, approach TEXT,
  movement TEXT, category TEXT, volume INTEGER
);
-- The Lions Gate report includes partial dates and sometimes inconsistent
-- printed totals. Preserve its separate north/south columns.
CREATE TABLE bridge_counts (
  survey TEXT, row_number INTEGER, year INTEGER, month TEXT, weekday TEXT,
  day_label TEXT, period TEXT, duration TEXT, cyclist_nb INTEGER, cyclist_sb INTEGER,
  pedestrian_nb INTEGER, pedestrian_sb INTEGER,
  PRIMARY KEY(survey,row_number)
) WITHOUT ROWID;

-- Unverified OCR. Coordinates refer to the rendered page after rotation.
CREATE TABLE scan_tokens (
  survey TEXT REFERENCES survey_imports, file TEXT, page INTEGER, rotation INTEGER,
  page_width INTEGER, page_height INTEGER, x INTEGER, y INTEGER, width INTEGER,
  height INTEGER, confidence REAL, token TEXT
);
CREATE INDEX scan_page ON scan_tokens(survey,page);

-- Paired arrows on the 2007 downtown maps. Axes follow the streets, not
-- compass headings. The maps do not identify a survey day or a crossing leg.
CREATE TABLE downtown_pedestrians (
  source TEXT REFERENCES sources, street TEXT, cross_street TEXT, legend TEXT,
  period TEXT, street_axis INTEGER, cross_street_axis INTEGER,
  PRIMARY KEY(street,cross_street,period)
) WITHOUT ROWID;

-- A review covers one archive. Each result table has its own grain and
-- may overlap other tables or studies. Never add tables together.
CREATE TABLE survey_reviews (
  survey TEXT PRIMARY KEY REFERENCES survey_imports,
  original_status TEXT NOT NULL, checks TEXT NOT NULL, limitations TEXT NOT NULL
) WITHOUT ROWID;
CREATE TABLE reviewed_tables (
  id INTEGER PRIMARY KEY, survey TEXT NOT NULL REFERENCES survey_imports,
  file TEXT NOT NULL, sheet TEXT NOT NULL, subject TEXT NOT NULL, day TEXT,
  labels TEXT NOT NULL CHECK(json_valid(labels)),
  readings TEXT NOT NULL CHECK(json_valid(readings))
);
CREATE INDEX reviewed_survey ON reviewed_tables(survey);
CREATE VIEW reviewed_counts AS
  SELECT t.id AS table_id,t.survey,t.file,t.sheet,t.subject,t.day,
         r.key + 1 AS sequence,json_extract(r.value,'$[0]') AS period,
         t.labels,json_extract(r.value,'$[1]') AS counts
  FROM reviewed_tables t,json_each(t.readings) r;

-- Multi-day files can have more than one study. Link via the archive URL
-- so consumers never have to split study IDs or infer a date from a suffix.
CREATE VIEW reviewed_studies AS
  SELECT r.survey,s.id AS study,s.day
  FROM survey_reviews r JOIN sources a ON a.id='survey-'||r.survey
  JOIN studies s ON s.url=a.url;

-- A worksheet heading is useful even when the geographic alignment is unknown.
CREATE TABLE survey_roads (
  study TEXT REFERENCES studies, approach TEXT CHECK(approach IN ('N','E','S','W')),
  street TEXT, PRIMARY KEY(study,approach)
) WITHOUT ROWID;
-- Reconstructed at the junction, never inferred from today's road network.
CREATE TABLE junction_layouts (
  id TEXT PRIMARY KEY, lon REAL NOT NULL, lat REAL NOT NULL,
  kind TEXT NOT NULL CHECK(kind IN ('three-way','four-way','roundabout')),
  skewed INTEGER NOT NULL CHECK(skewed IN (0,1)),
  radius_m REAL CHECK(radius_m>0), note TEXT,
  CHECK((kind='roundabout')=(radius_m IS NOT NULL))
);
CREATE TABLE junction_evidence (
  layout TEXT REFERENCES junction_layouts, year INTEGER, source TEXT NOT NULL REFERENCES sources,
  PRIMARY KEY(layout,year)
) WITHOUT ROWID;
CREATE TABLE junction_legs (
  layout TEXT REFERENCES junction_layouts, ordinal INTEGER CHECK(ordinal BETWEEN 0 AND 3),
  street TEXT NOT NULL, bearing REAL NOT NULL CHECK(bearing>=0 AND bearing<360),
  -- Endpoints of an indicative traverse, metres east/north of the layout centre.
  east1 REAL, north1 REAL, east2 REAL, north2 REAL,
  PRIMARY KEY(layout,ordinal), UNIQUE(layout,bearing)
) WITHOUT ROWID;
CREATE TABLE junction_changes (
  earlier TEXT REFERENCES junction_layouts, later TEXT NOT NULL REFERENCES junction_layouts,
  year INTEGER, description TEXT NOT NULL, source TEXT NOT NULL REFERENCES sources,
  PRIMARY KEY(earlier,year), CHECK(earlier<>later)
) WITHOUT ROWID;
-- Explicit, dated crosswalk between worksheet slots and physical arms, in clockwise order.
CREATE TABLE study_layouts (
  study TEXT PRIMARY KEY REFERENCES studies, day TEXT NOT NULL, layout TEXT REFERENCES junction_layouts,
  labels TEXT, reason TEXT,
  CHECK((layout IS NULL AND labels IS NULL AND reason IS NOT NULL) OR
        (layout IS NOT NULL AND labels IS NOT NULL AND reason IS NULL))
);
CREATE VIEW survey_approaches AS
  SELECT s.study,s.day,substr(s.labels,l.ordinal+1,1) AS approach,l.*
  FROM study_layouts s JOIN studies t ON s.study=t.id AND s.day=t.day
  JOIN junction_legs l ON l.layout=s.layout;
