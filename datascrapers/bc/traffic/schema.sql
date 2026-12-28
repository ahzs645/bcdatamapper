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
         EXISTS (SELECT 1 FROM bicycle_turns WHERE study=feature_id) AS has_bicycle_turns,
         EXISTS (SELECT 1 FROM short_counts WHERE survey=feature_id) AS has_short_counts
  FROM point_index WHERE layer='surveys';
CREATE VIEW road_hours AS
  SELECT station,day,hour,vehicles FROM hourly WHERE channel='Road';
CREATE TABLE downtown_trucks (
  intersection TEXT, period TEXT, heavy_vehicles_per_hour INTEGER, percent REAL,
  PRIMARY KEY(intersection,period)
) WITHOUT ROWID;
