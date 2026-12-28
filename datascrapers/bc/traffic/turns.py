"""Parse the measured 15-minute tables only. Never combine repeated peak summaries."""

from datetime import datetime
from io import StringIO
import re
import subprocess
from zipfile import ZipFile
import xlrd
from sources import CACHE, STUDY, DOWNLOAD

ORDER = "NSEW"
CLASS = {
    "cars": "Cars",
    "passengervehicles": "Passenger vehicles",
    "lighttrucks": "Light trucks",
    "heavytrucks": "Heavy trucks",
    "buses": "Buses",
    "bus": "Buses",
    "lt": "Light trucks",
    "loadedlogging": "Loaded logging",
    "unloadedlogging": "Unloaded logging",
    "loadedloggingtrucks": "Loaded logging",
    "unloadedloggingtrucks": "Unloaded logging",
    "rv": "RVs",
    "rvs": "RVs",
    "lighttrucksbuses": "Light trucks & buses",
    "ltbusrv": "Light trucks, buses & RVs",
    "heavytrucksminuslogging": "Other heavy trucks",
    "motorcycles": "Motorcycles",
    "pickupsvans": "Pickups & vans",
    "carssuvsminivans": "Cars, SUVs & minivans",
    "pvs": "Passenger vehicles",
    "trucks": "Trucks",
}


def key(text):
    return re.sub("[^a-z]", "", str(text).lower())


def counts(row, indices):
    result = []
    for i in indices:
        n = row[i]
        if str(n).strip() in ("", "-"):
            n = 0
        if not isinstance(n, (float, int)) or n < 0 or int(n) != n:
            raise ValueError("invalid movement cell")
        result.append(int(n))
    return result


def table(sheet, *, class_warnings=None):
    for h in range(1, min(70, sheet.nrows)):
        header = [key(c) for c in sheet.row_values(h)]
        left = [i for i, v in enumerate(header) if v == "left"]
        if len(left) != 4:
            continue
        if any(
            header[i + 1] not in ("thru", "through") or header[i + 2] != "right"
            for i in left
        ):
            return {}
        prev = [key(c) for c in sheet.row_values(h - 1)]
        # Some older files label direction of travel, opposite the approach.
        mapping = {
            "eastbound": "W",
            "westbound": "E",
            "northbound": "S",
            "southbound": "N",
        }
        dirs = [
            mapping.get(v, v[:1].upper())
            for v in prev
            if v.endswith(("approach", "bound"))
        ]
        if sorted(dirs) != sorted(ORDER):
            return {}
        indices = [left[dirs.index(d)] + i for d in ORDER for i in range(3)]
        vol = next(
            (i for i in range(left[-1] + 3, len(header)) if header[i] == "volume"), None
        )
        if left[0] == 3:
            vol = 17
        data = {}
        for i in range(h + 1, sheet.nrows):
            row = sheet.row_values(i)
            if key(row[0]) == "peakhour":
                continue
            clock = row[1 if left[0] == 3 else 0]
            m = re.match(r"^\s*(\d\d?):(\d\d)", str(clock))
            if m:
                minute = int(m[1]) * 60 + int(m[2])
            elif isinstance(clock, float) and 0 <= clock < 1:
                minute = round(clock * 96) * 15
            elif key(row[0]) in ("time", "period", "begins"):
                break
            else:
                continue
            if minute in data:
                break
            if not any(isinstance(row[j], (float, int)) for j in indices):
                continue
            cells = counts(row, indices)
            if (
                vol is not None
                and isinstance(row[vol], float)
                and sum(cells) != row[vol]
            ):
                # Only a class sheet has an independent check of all 12 cells
                # against the combined sheet below. Totals and bikes stay strict.
                if class_warnings is None:
                    raise ValueError("turn sum differs from total")
                class_warnings.append(
                    f"{sheet.name} at {minute // 60:02d}:{minute % 60:02d}: "
                    f"individual turns sum to {sum(cells)}, printed volume {row[vol]:g}."
                )
            data[minute] = cells
        return data
    return {}


def workbook(point):
    p = point["properties"]
    sid = p["SURVEY_ID"]
    with ZipFile(CACHE / f"{sid}.zip") as z:
        files = [n for n in z.namelist() if n.lower().endswith(".xls")]
        if len(files) != 1:
            raise ValueError("not a single XLS")
        book = xlrd.open_workbook(file_contents=z.read(files[0]), logfile=StringIO())
    total = next(
        (s for s in book.sheets() if key(s.name) in ("total", "allvehiclescombined")),
        None,
    )
    if total is None and book.nsheets == 1:
        total = book.sheet_by_index(0)
    if not total:
        raise ValueError("no combined sheet")
    rows = table(total)
    if sid == 83:
        # Fifth & Carney has a non-standard W,S,E,N layout with 12-hour times.
        for i in range(21):
            r = total.row_values(i)
            if ":" not in str(r[1]):
                continue
            hr, mm = map(int, r[1].split(":"))
            minute = (hr % 12 + (12 if r[3].strip().lower() == "pm" else 0)) * 60 + mm
            rows[minute] = counts(r, [13, 14, 15, 7, 8, 9, 10, 11, 12, 4, 5, 6])
    if sid in (90, 91, 92):
        # The Saturday study is a separate day (and one date is ambiguous).
        rows = {m: v for m, v in rows.items() if m < 660 or m >= 900}
    # Older templates prefill unsurveyed time slots with zero. Only retain active intervals.
    rows = {m: v for m, v in rows.items() if sum(v) > 0}
    if not rows:
        raise ValueError("no supported turning table")
    date = datetime.strptime(p["START_DATE"], "%b %d %Y").date()
    for i in range(min(15, total.nrows)):
        row = total.row_values(i)
        if len(row) > 6 and key(row[1]) == "date" and isinstance(row[6], float):
            if xlrd.xldate_as_datetime(row[6], book.datemode).date() != date:
                raise ValueError("workbook date differs from survey index")
    classes = {}
    bicycles = {}
    warnings = []
    for s in book.sheets():
        if "%" in s.name:
            continue
        if key(s.name) == "bicycles":
            bicycles = table(s)
            if bicycles.keys() != rows.keys():
                raise ValueError("bicycle periods differ from combined sheet")
            continue
        name = CLASS.get(key(s.name))
        if not name:
            continue
        values = table(s, class_warnings=warnings)
        if values and name not in classes:
            classes[name] = values
    # Publish a class split only if it reconciles for every turn and period.
    if classes and any(
        [sum(c.get(m, [0] * 12)[j] for c in classes.values()) for j in range(12)] != v
        for m, v in rows.items()
    ):
        classes = {}
        warnings.append(
            "Class totals differ from combined movements. Class split omitted."
        )
    elif warnings:
        warnings.append(
            "Kept class movements after checking every turn against the combined sheet."
        )
    title = re.sub(r"^\d{4} Survey at ", "", p["NAME"], flags=re.I)
    return (
        str(sid),
        title,
        date.isoformat(),
        *point["geometry"]["coordinates"],
        DOWNLOAD + str(sid),
        rows,
        classes,
        bicycles,
        warnings,
    )


# Locations from City road intersections and the TSG survey index.
# Former Playhouse access and the ramp use approximate positions.
SITES = [
    ("Highway 16 & Highway 97", -122.768002, 53.897338, 15, 2),
    ("Highway 16 & Playhouse access", -122.767513, 53.892206, 29, 8),
    ("Highway 16 & Ferry", -122.767363, 53.888874, 15, 3),
    ("Highway 16 & Range", -122.769058, 53.884472, 36, 7),
    ("Westwood & Massey", -122.782246, 53.899581, 29, 1),
    ("Westwood & Ferry", -122.77964, 53.888182, 29, 3),
    ("Westwood & Range", -122.779588, 53.884563, 22, 7),
    ("Massey & Pine Centre frontage", -122.776842, 53.900574, 22, 1),
    ("Eastbound ramps & Pine Centre frontage", -122.774352, 53.899092, 22, 2),
    ("Rec Place & Ferry", -122.770836, 53.888759, 29, 8),
    ("Wiebe & Range", -122.773456, 53.88454, 22, 8),
]


def municipal():
    pages = subprocess.check_output(
        ["pdftotext", "-layout", "-f", "103", "-l", "113", CACHE / "golf.pdf", "-"],
        text=True,
    ).split("\f")
    for page, (name, lon, lat, sat, weekday) in enumerate(SITES, 103):
        lines = pages[page - 103].splitlines()
        header = next(l for l in lines if "LEFT" in l)
        centers = [
            (m.start() + m.end()) / 2
            for m in re.finditer("LEFT|THRU|RIGHT|Volume", header, re.I)
        ]
        if len(centers) != 14:
            raise ValueError(f"unknown layout on page {page}")
        days = {}
        for line in lines:
            tm = re.match(r"^\s*(\d+):(\d+)\s*-\s*\d+:\d+", line)
            if not tm:
                continue
            minute = int(tm[1]) * 60 + int(tm[2])
            # Page 106 repeats the entire Saturday subtotal at 15:30, followed by a blank row.
            # Both rows marked 13:00 are ambiguous.
            if page == 106 and minute in (780, 930, 945):
                continue
            numbers = {}
            for match in re.finditer(r"\d+", line[tm.end() :]):
                center = tm.end() + (match.start() + match.end()) / 2
                j = min(range(14), key=lambda k: abs(center - centers[k]))
                if j < 13:
                    if j in numbers:
                        raise ValueError(f"Overlapping fields on {page}: {line}")
                    numbers[j] = int(match[0])
            cells = [numbers.get(k, 0) for k in range(12)]
            if sum(cells) != numbers.get(12):
                raise ValueError(f"Check page {page}: {line}")
            date = (
                ("2008-03-%02d" % sat if sat < 32 else "2008-04-05")
                if 660 <= minute < 840
                else "2008-04-%02d" % weekday
            )
            days.setdefault(date, {})[minute] = cells
        if sorted(map(len, days.values())) != ([10, 22] if page == 106 else [12, 24]):
            raise ValueError(
                f"Missing intervals on {page} {list(map(len,days.values()))}"
            )
        for date, rows in days.items():
            yield (
                f"pg-{page}-{date}",
                name,
                date,
                lon,
                lat,
                STUDY + f"#page={page}",
                rows,
                {},
                {},
                [],
            )
