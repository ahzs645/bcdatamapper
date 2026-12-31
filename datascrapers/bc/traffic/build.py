"""Build PGMaps' static SQLite database from cached traffic reports and pinned map snapshots."""

import csv
import gzip
import io
import json
import math
import re
import sqlite3
import subprocess
from collections import defaultdict
from datetime import date, datetime
from supplied import read_supplied, restored
from review import review_archives
from junctions import import_junctions
from scans import PAGES, read_scan
from series import read_series
from extracts import extract_archive
from history import historical
from zipfile import ZipFile
from pathlib import Path
import xlrd
from sources import (
    CACHE,
    ROOT,
    STATION,
    LAYERS,
    WFS,
    DOWNLOAD,
    STUDY,
    DOWNTOWN,
    reports,
    survey_points,
    stations,
    station_url,
    local,
)
from turns import workbook, municipal, ORDER

CITY = ROOT / "../../citypg/output"
ICBC = ROOT / "../../icbc/output"
WARS = ROOT / "../wars/output"


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def source(db, key, url, note):
    db.execute("INSERT INTO sources VALUES(?,?,?)", (key, url, note))


def number(value):
    return int(value.strip().replace(",", ""))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def layers(db):
    names = {
        "roads": "SEGMENT_NUMBER",
        "stations": "TMS_EXT_ID",
        "history": "TMP_ID",
        "city": "gisuid",
        "surveys": "SURVEY_ID",
    }
    roads = {}
    for layer, field in names.items():
        if layer == "city":
            path = CITY / "traffic_counts.geojson"
            url = "https://gishub.princegeorge.ca/server/rest/services/GroupMapServices/Transportation_Infrastructure/FeatureServer/35"
        else:
            path = CACHE / f"{layer}.json"
            url = WFS.format(LAYERS[layer])
        source(
            db,
            layer,
            url,
            (
                "WGS84. City points give locations only."
                if layer == "city"
                else "BC Traffic Data Program WFS · WGS84"
            ),
        )
        for f in json.loads(path.read_text())["features"]:
            p = f["properties"]
            fid = str(p[field])
            if layer == "stations":
                fid += "-" + str(p["PDB_SITE_ID"] or "")
            if layer == "roads":
                roads[fid] = f["geometry"]["coordinates"]
            db.execute(
                "INSERT INTO map_features VALUES(?,?,?,?)",
                (layer, fid, compact(f["geometry"]), compact(p)),
            )
    corridors = json.loads((ROOT / "corridors.json").read_text())
    for sid, c in corridors.items():
        db.execute(
            "INSERT INTO corridors VALUES(?,?,?,?,?,?,?)",
            (sid, c["highway"], c["station"], c["reportId"], c["name"], *c["anchor"]),
        )
        source(
            db,
            "segment-" + sid,
            "https://prdoas6.pub-apps.th.gov.bc.ca/tig-public/UTVSIdentify.do?SEGMENT_NUMBER="
            + sid,
            "Reviewed segment report. AADT and SADT in vehicles/day.",
        )
        db.executemany(
            "INSERT INTO volumes VALUES(?,?,?,?)",
            [(sid, *row) for row in c["readings"]],
        )
    return {k: roads[k] for k in corridors}


def summaries(db):
    for pid, code in sorted(stations().items()):
        source(
            db, "station-" + str(pid), station_url(pid), "Ten-year summary for " + code
        )
        text = subprocess.check_output(
            ["pdftotext", "-layout", "-f", "1", "-l", "1", CACHE / f"{pid}.pdf", "-"],
            text=True,
        )
        lines = text.splitlines()
        idx = next(
            i
            for i, line in enumerate(lines)
            if len(re.findall(r"\b20\d\d\b", line)) == 10
        )
        years = list(re.finditer(r"\b20\d\d\b", lines[idx]))
        values = defaultdict(dict)
        for line in lines[idx + 1 : idx + 3]:
            kind = line.strip().split()[0]
            require(kind in ("AADT", "SADT"), f"{pid} missing header")
            for n in re.finditer(r"[0-9,]+", line):
                y = int(min(years, key=lambda s: abs(s.end() - n.end()))[0])
                require(kind not in values[y], "ambiguous year")
                values[y][kind] = number(n[0])
        for year, r in values.items():
            db.execute(
                "INSERT INTO station_volumes VALUES (?,?,?,?,?)",
                (code, year, r.get("AADT"), r.get("SADT"), pid),
            )
    require(
        not db.execute(
            """SELECT 1 FROM volumes JOIN corridors USING(segment)
         JOIN station_volumes USING(year,station,report_id)
         WHERE volumes.annual!=station_volumes.annual OR volumes.summer!=station_volumes.summer"""
        ).fetchall(),
        "check segment readings",
    )


def hourly(db, rows, year, month):
    for row in rows:
        if "Monthly Hourly Volume" in str(row):
            channel = row[0]
            total = 0
        elif row and re.fullmatch(r"\d{2}", row[0]):
            day = date(year, month, int(row[0])).isoformat()
            values = list(map(number, row[1:]))
            require(
                len(values) == 25 and sum(values[:24]) == values[24],
                f"{day} {channel}: inconsistent hourly total",
            )
            total += values[24]
            db.executemany(
                "INSERT INTO hourly VALUES (?,?,?,?,?)",
                [
                    (STATION, day, channel, h, count)
                    for h, count in enumerate(values[:24])
                ],
            )
        elif row and row[0] == "Month Total":
            require(
                number(row[-1]) == total,
                f"{year} {month} {channel}: inconsistent monthly total",
            )


def tradas(db):
    for file in reports():
        path = CACHE / file
        kind, y, m = path.stem.split("-")
        year = int(y)
        rows = [
            [s.strip() for s in r if s.strip()]
            for r in csv.reader(path.open(encoding="latin1"))
        ]
        require(y in str(rows[1]) and STATION in str(rows[2]), file)
        source(db, path.stem, path.with_suffix(".url").read_text(), "TRADAS " + STATION)
        if kind == "MV03":
            hourly(db, rows, year, int(m))
        elif kind == "AV04":
            require(
                rows[6] == ["SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT"]
                and rows[33][0] == "N Days",
                file,
            )
            for h, row in enumerate(rows[8:32]):
                require(row[0] == f"{h:02d}:00" and len(row) == 22, file)
                for i in range(7):
                    j = 1 + 3 * i
                    db.execute(
                        "INSERT INTO weekly VALUES(?,?,?,?,?,?,?,?)",
                        (
                            STATION,
                            year,
                            i,
                            h,
                            number(row[j]),
                            number(rows[33][j]),
                            number(row[j + 1]),
                            number(row[j + 2]),
                        ),
                    )
        else:
            metric = "speed" if kind == "AS01" else "length"
            for i, row in enumerate(rows[8:]):
                if not row or row[0] == "Total":
                    break
                for channel, val in zip(rows[7], row[1:], strict=True):
                    if "-" in row[0]:
                        n, percent = val.splitlines()
                        db.execute(
                            "INSERT INTO distribution VALUES(?,?,?,?,?,?,?,?)",
                            (
                                STATION,
                                year,
                                metric,
                                channel,
                                i,
                                row[0],
                                number(n),
                                float(percent.rstrip("%")),
                            ),
                        )
                    elif metric == "speed":
                        db.execute(
                            "INSERT INTO speed_summary VALUES(?,?,?,?)",
                            (year, channel, row[0], float(val)),
                        )
    require(
        not db.execute(
            """SELECT year,metric,channel FROM distribution GROUP BY 1,2,3 HAVING abs(sum(percent)-100)>0.15"""
        ).fetchall(),
        "distribution does not sum to 100",
    )


def add_study(db, data, agency):
    sid, title, day, lon, lat, url, rows, classes, bicycles, pedestrians, warnings = (
        data
    )
    db.execute(
        "INSERT INTO studies VALUES(?,?,?,?,?,?,?)",
        (sid, title, day, lon, lat, url, agency),
    )
    if warnings:
        db.execute("INSERT INTO import_notes VALUES(?,?)", (sid, " ".join(warnings)))
    for m, ped in sorted(pedestrians.items()):
        db.executemany(
            "INSERT INTO pedestrian_crossings VALUES(?,?,?,?)",
            [(sid, m, d, ped[i]) for i, d in enumerate(ORDER)],
        )
    for m, cells in sorted(rows.items()):
        for i, d in enumerate(ORDER):
            db.execute(
                "INSERT INTO turns VALUES(?,?,?,?,?,?)",
                (sid, m, d, *cells[i * 3 : i * 3 + 3]),
            )
            if m in bicycles:
                db.execute(
                    "INSERT INTO bicycle_turns VALUES(?,?,?,?,?,?)",
                    (sid, m, d, *bicycles[m][i * 3 : i * 3 + 3]),
                )
        for label, values in classes.items():
            db.execute(
                "INSERT INTO vehicle_classes VALUES(?,?,?,?)",
                (sid, m, label, sum(values.get(m, []))),
            )


def short_counts(db, p, sid):
    with ZipFile(CACHE / f"{sid}.zip") as z:
        data = z.read(next(f for f in z.namelist() if f.endswith(".xls")))
    b = xlrd.open_workbook(file_contents=data, logfile=io.StringIO())
    if sid == 111:
        s = b.sheet_by_name("total")
        day = "2005-03-04"
        db.execute(
            "INSERT INTO studies VALUES(?,?,?,?,?,?,?)",
            (
                "111",
                "Highway 16 east of Blackwater",
                day,
                *p["geometry"]["coordinates"],
                DOWNLOAD + "111",
                "BC",
            ),
        )
        for i in range(96):
            row = s.row_values(9 + i)
            require(sum(row[1:8]) == row[9], "classification sum")
            db.execute(
                "INSERT INTO short_counts VALUES(?,?,?,?,?)",
                ("111", day, 15 * i, "Both", row[9]),
            )
            for label, value in zip(s.row_values(8)[1:8], row[1:8], strict=True):
                db.execute(
                    "INSERT INTO vehicle_classes VALUES(?,?,?,?)",
                    ("111", 15 * i, label, value),
                )
    else:
        for s in b.sheets():
            for i in range(96):
                row = s.row_values(12 + i + i // 4)
                for j, value in enumerate(row[1:8], 1):
                    if isinstance(value, float):
                        day = (
                            xlrd.xldate_as_datetime(s.cell_value(11, j), b.datemode)
                            .date()
                            .isoformat()
                        )
                        db.execute(
                            "INSERT INTO short_counts VALUES(?,?,?,?,?)",
                            ("927", day, 15 * i, s.name, value),
                        )


def downtown(db):
    # These are published aggregates, with no counts by approach or confirmed
    # count dates. Do not include these in the dated intersection or safety views.
    source(
        db,
        "downtown",
        DOWNTOWN + "#page=128",
        "2007 Downtown Transportation and Parking Study, Table 7.1. Reported percentages retained as printed.",
    )
    text = subprocess.check_output(
        ["pdftotext", "-layout", "-f", "128", "-l", "128", CACHE / "downtown.pdf", "-"],
        text=True,
    )
    # Transcribed double-headed arrows from Figures 6.7 and 6.8. The
    # legend separates on-site February counts and mixed-date City counts.
    with (ROOT / "downtown.csv").open() as f:
        sites = list(csv.DictReader(f))
    for period, page in [("pm", 109), ("midday", 110)]:
        key = f"downtown-{period}"
        source(
            db,
            key,
            DOWNTOWN + f"#page={page}",
            f"2007 downtown pedestrian map, {period}.",
        )
        for site in sites:
            if not site[f"{period}_street"]:
                continue
            db.execute(
                "INSERT INTO downtown_pedestrians VALUES(?,?,?,?,?,?,?)",
                (
                    key,
                    site["street"],
                    site["cross_street"],
                    site["legend"],
                    period,
                    int(site[f"{period}_street"]),
                    int(site[f"{period}_cross_street"]),
                ),
            )
    locations = ("Victoria St & 4th Ave", "1st Ave & Quebec St", "1st Ave & Queensway")
    counts = [
        list(map(int, re.findall(r"\d+", line.split("Truck Volume")[1])))
        for line in text.splitlines()
        if "Truck Volume" in line
    ]
    shares = [
        list(map(int, re.findall(r"(\d+)%", line)))
        for line in text.splitlines()
        if "% of All Vehicles" in line
    ]
    for label, values, percents in zip(locations, counts, shares, strict=True):
        for period, value, percent in zip(
            ("morning", "midday", "afternoon", "average"), values, percents, strict=True
        ):
            db.execute(
                "INSERT INTO downtown_trucks VALUES(?,?,?,?)",
                (label, period, value, percent),
            )


def surveys(db):
    supplied = read_supplied()
    source(
        db,
        "municipal",
        STUDY,
        "2008 City survey sheets, PDF pages 103–113. Approximate junction locations.",
    )
    for p in sorted(
        survey_points(province=True), key=lambda f: f["properties"]["SURVEY_ID"]
    ):
        prop = p["properties"]
        sid = prop["SURVEY_ID"]
        kind = prop["SURVEY_TYPE_DESCRIPTION"]
        source(db, "survey-" + str(sid), DOWNLOAD + str(sid), prop["NAME"])
        status = "review"
        detail = ""
        if sid in supplied:
            study = restored(p, supplied[sid])
            add_study(db, study, "BC")
            status = "turns" if study[-5] else "pedestrian observations"
            detail = study[-1][0]
        elif sid in (927, 111):
            short_counts(db, p, sid)
            status = "short count"
        else:
            try:
                if kind not in ("Signalized Controller Data Dump", "Inland Ferry"):
                    try:
                        roads = {}
                        study = workbook(p, roads=roads)
                    except ValueError as err:
                        if local(p):
                            raise
                        detail = str(err)
                    else:
                        add_study(db, study, "BC")
                        db.executemany(
                            "INSERT INTO survey_roads VALUES(?,?,?)",
                            [(study[0], label, road) for label, road in roads.items()],
                        )
                        if sid in (90, 91):
                            add_study(db, workbook(p, saturday=True), "BC")
                        status = "turns" if study[-5] else "pedestrian observations"
                if status == "review":
                    day = (
                        datetime.strptime(prop["START_DATE"], "%b %d %Y")
                        .date()
                        .isoformat()
                    )
                    count = read_series(db, sid, day)
                    if count:
                        status = "ferry" if kind == "Inland Ferry" else "channels"
                        detail = str(count) + " source rows"
                    elif not detail:
                        detail = "No supported dated interval or ferry table"
            except xlrd.XLRDError as err:
                detail = str(err).split(": Expected")[0][:110]
                if "encrypted" in detail:
                    status = "encrypted"
                elif local(p):
                    raise
        db.execute(
            "INSERT INTO survey_imports VALUES(?,?,?,?,?,?,?)",
            (
                str(sid),
                int(local(p)),
                prop["SURVEY_NUMBER"],
                kind,
                status,
                detail,
                (CACHE / f"{sid}.zip").stat().st_size,
            ),
        )
        if status == "review":
            if sid in PAGES:
                n = read_scan(db, sid)
                if not n:
                    raise ValueError(f"No OCR results for survey {sid}")
                status = "unverified OCR"
                detail = (
                    f"{n} numeric tokens on scanned pages. Verify against the original."
                )
            elif n := extract_archive(db, sid):
                status = "source rows"
                detail = (
                    f"{n} source rows. Verify the sheet and units before comparing."
                )
            else:
                detail = {
                    1218: "Archive contains metadata only",
                    636: "Workbook contains three empty worksheets",
                }.get(sid, detail)
            db.execute(
                "UPDATE survey_imports SET status=?,detail=? WHERE survey=?",
                (status, detail, str(sid)),
            )
        if status in ("encrypted", "review", "unverified OCR"):
            db.execute("INSERT INTO import_notes VALUES(?,?)", (str(sid), detail))
        if sid % 100 == 0:
            print("survey", sid, flush=True)
    for row in municipal():
        add_study(db, row, "City")
    db.executemany(
        "INSERT INTO import_notes VALUES(?,?)",
        [
            (
                "471,474",
                "Queue reports overlap. Compare their columns separately and never sum them.",
            ),
            (
                "553",
                "Lions Gate Bridge shifts include incomplete dates and conflicting totals. North and south are kept separately.",
            ),
            (
                "pg-106",
                "Omitted duplicate 13:00 labels, copied subtotal at 15:30 and empty 15:45.",
            ),
            (
                "90,91,92",
                "Separate Saturday studies for 90 and 91. The Saturday label in 92 has a weekday date and remains excluded.",
            ),
            (
                "BC",
                "Omitted zero-only slots from prefilled templates. Class counts retained only when totals reconcile.",
            ),
        ],
    )


def road_matcher(roads):
    # Local equirectangular projection. Grid buckets limit exact point-to-line
    # calculations to road edges within a conservative 75 metre neighbourhood.
    grid = defaultdict(list)

    def project(p):
        return (p[0] + 123) * 111320 * math.cos(math.radians(53.91)), (
            p[1] - 54
        ) * 111320

    for sid, lines in roads.items():
        for line in lines:
            for a, b in zip(line, line[1:]):
                x, y = project(a)
                u, v = project(b)
                for i in range(
                    math.floor((min(x, u) - 75) / 200),
                    math.floor((max(x, u) + 75) / 200) + 1,
                ):
                    for j in range(
                        math.floor((min(y, v) - 75) / 200),
                        math.floor((max(y, v) + 75) / 200) + 1,
                    ):
                        grid[i, j].append((sid, x, y, u - x, v - y))

    def nearest(lon, lat):
        px, py = project((lon, lat))
        candidates = []
        for sid, x, y, dx, dy in grid[math.floor(px / 200), math.floor(py / 200)]:
            t = max(
                0, min(1, ((px - x) * dx + (py - y) * dy) / (dx * dx + dy * dy or 1))
            )
            distance = math.hypot(px - x - dx * t, py - y - dy * t)
            if distance <= 75:
                candidates.append((distance, sid))
        dist, segment = min(candidates, default=(None, None))
        return segment, dist

    return nearest


def safety(db, roads):
    for entry in json.loads((ICBC / "manifest.json").read_text())["datasets"]:
        if entry["id"] == "all_crashes":
            continue
        mode = entry["id"].removesuffix("_crashes")
        source(
            db,
            "ICBC-" + mode,
            entry["sourceUrl"],
            entry["title"] + ". Overlaps other crash records.",
        )
        with (ICBC / Path(entry["csv"]).name).open() as f:
            for i, r in enumerate(csv.DictReader(f)):
                db.execute(
                    "INSERT INTO crash_modes VALUES(?,?,?,?,?,?,?,?)",
                    (
                        mode,
                        i,
                        r["year"],
                        r["location"],
                        r["crashCount"],
                        r["longitude"] or None,
                        r["latitude"] or None,
                        r["geocodeMatchType"],
                    ),
                )
    nearest = road_matcher(roads)
    source(
        db,
        "ICBC",
        "https://public.tableau.com/views/NorthCentralCrashes/NCDashboard.csv?:showVizHome=no",
        "All crashes location-year rows, including unmapped rows. Pinned ICBC snapshot.",
    )
    with (ICBC / "prince_george_crash_locations.csv").open() as f:
        for i, r in enumerate(csv.DictReader(f)):
            mapped = bool(r["longitude"] and r["latitude"])
            x, y = (
                (float(r["longitude"]), float(r["latitude"]))
                if mapped
                else (None, None)
            )
            match = nearest(x, y) if mapped else (None, None)
            db.execute(
                "INSERT INTO safety VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    "ICBC",
                    str(i),
                    r["year"],
                    r["location"],
                    r["crashCount"],
                    x,
                    y,
                    int(mapped),
                    *match,
                    r["geocodeMatchType"],
                ),
            )
    source(
        db,
        "WARS",
        json.loads((WARS / "manifest.json").read_text())["sourcePage"],
        "Northern region wildlife reports. Amount is animal quantity.",
    )
    with gzip.open(WARS / "northern_region_wildlife_accidents.geojson.gz") as f:
        for feature in json.load(f)["features"]:
            x, y = feature["geometry"]["coordinates"]
            r = feature["properties"]
            inside = local(feature)
            match = nearest(x, y) if inside else (None, None)
            db.execute(
                "INSERT INTO safety VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    "WARS",
                    r["id"],
                    r["year"],
                    r["species"],
                    r["quantity"],
                    x,
                    y,
                    int(inside),
                    *match,
                    r["accidentDate"],
                ),
            )


def build():
    path = CACHE / "traffic.sqlite"
    db = sqlite3.connect(":memory:")
    db.executescript((ROOT / "schema.sql").read_text())
    roads = layers(db)
    summaries(db)
    tradas(db)
    historical(db)
    surveys(db)
    review_archives(db, add_study)
    import_junctions(db)
    downtown(db)
    safety(db, roads)
    db.commit()
    require(
        db.execute("PRAGMA integrity_check").fetchone() == ("ok",), "invalid database"
    )
    require(not db.execute("PRAGMA foreign_key_check").fetchall(), "invalid relations")
    require(
        db.execute(
            "SELECT count(*) FROM hourly WHERE day LIKE '2025-%' AND channel='Road'"
        ).fetchone()[0]
        == 8184,
        "missing 2025 hours",
    )
    for (name,) in db.execute(
        "SELECT name FROM sqlite_master WHERE type IN ('table','view') ORDER BY name"
    ):
        print(name, db.execute(f"SELECT count(*) FROM {name}").fetchone()[0])
    db.execute("VACUUM")
    path.write_bytes(db.serialize())
    db.close()
    out = ROOT / "output"
    out.mkdir(exist_ok=True)
    dest = out / "traffic.sqlite.gz"
    dest.with_suffix(".tmp").write_bytes(
        gzip.compress(path.read_bytes(), compresslevel=7, mtime=0)
    )
    dest.with_suffix(".tmp").replace(dest)
    print(path.stat().st_size, dest.stat().st_size)


if __name__ == "__main__":
    build()
