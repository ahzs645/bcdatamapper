"""Parse the measured 15-minute tables only. Never combine repeated peak summaries."""

from datetime import datetime
from io import StringIO, BytesIO
import openpyxl
import re
import subprocess
from zipfile import ZipFile
import xlrd
from junctions import worksheet_roads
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
    "passenger": "Passenger vehicles",
    "lttrucks": "Light trucks",
    "htrucks": "Heavy trucks",
    "lighttrucksrvs": "Light trucks & RVs",
    "loggingtrucksunloaded": "Unloaded logging",
    "loggingtrucksloaded": "Loaded logging",
    "carsmotorcycles": "Cars & motorcycles",
    "lighttrucksbusesrvs": "Light trucks, buses & RVs",
    "pvs": "Passenger vehicles",
    "trucks": "Trucks",
    "tractortrailer": "Tractor + trailer",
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


def table(sheet, *, class_warnings=None, pedestrians=None):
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
        if left[0] == 3 and vol is None:
            vol = 17
        ped_indices = []
        if pedestrians is not None:
            for j, label in enumerate(prev):
                directions = header[j : j + 4]
                if label in ("pedestrian", "pedestrians") and sorted(
                    directions
                ) == list("ensw"):
                    ped_indices = [j + directions.index(d.lower()) for d in ORDER]
                    break
        data = {}
        for i in range(h + 1, sheet.nrows):
            row = sheet.row_values(i)
            if key(row[0]) == "peakhour":
                continue
            clock = row[1 if left[0] == 3 and vol == 17 else 0]
            m = re.match(r"^\s*(\d\d?):(\d\d)", str(clock))
            if m:
                minute = int(m[1]) * 60 + int(m[2])
            elif isinstance(clock, float) and 0 <= clock < 1:
                minute = round(clock * 96) * 15
            elif key(row[0]) in ("time", "period", "begins"):
                break
            else:
                continue
            if not 0 <= minute < 1440 or minute % 15:
                raise ValueError("non-quarter-hour observation")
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
            if ped_indices and any(
                isinstance(row[j], (int, float)) for j in ped_indices
            ):
                pedestrians[minute] = counts(row, ped_indices)
            data[minute] = cells
        return data
    return {}


class ModernSheet:
    """Use the same movement checks for the later XML workbook templates."""

    def __init__(self, sheet, epoch):
        from openpyxl.utils.datetime import to_excel

        self.name = sheet.title
        self.rows = [
            [
                (
                    to_excel(v, epoch)
                    if hasattr(v, "isoformat")
                    else "" if v is None else float(v) if isinstance(v, int) else v
                )
                for v in r
            ]
            for r in sheet.iter_rows(max_row=450, max_col=48, values_only=True)
        ]
        self.nrows = len(self.rows)

    def row_values(self, i):
        return self.rows[i]


def workbook(point, *, saturday=False, supplied=None, roads=None):
    p = point["properties"]
    sid = p["SURVEY_ID"]
    with ZipFile(CACHE / f"{sid}.zip") as z:
        files = [
            n
            for n in z.namelist()
            if re.search(r"\.(?:xl[s0-9]x?|ped)$", n, re.I) or not "." in n
        ]
        if len(files) != 1:
            raise ValueError("no single survey workbook")
        data = z.read(files[0]) if supplied is None else supplied
    if data.startswith(b"%PDF"):
        raise ValueError("PDF report")
    if data.startswith(b"PK"):
        book = openpyxl.load_workbook(BytesIO(data), read_only=True, data_only=True)
        mode = int(book.epoch.year == 1904)
        sheets = [
            ModernSheet(sh, book.epoch)
            for sh in book.worksheets
            if key(sh.title) in CLASS
            or key(sh.title)
            in ("allvehiclescombined", "total", "bicycles", "bikes", "dataoutput")
        ]
        book.close()
    else:
        book = xlrd.open_workbook(file_contents=data, logfile=StringIO())
        mode = book.datemode
        sheets = book.sheets()
    total = next(
        (
            s
            for s in sheets
            if key(s.name)
            in (
                "total",
                "totals",
                "allvehiclescombined",
                "allvehicles",
                "totalvehicles",
                "transtem",
                "dataoutput",
                "combined",
            )
        ),
        None,
    )
    if total is None and len(sheets) == 1:
        total = sheets[0]
    if not total:
        raise ValueError("no combined sheet")
    if roads is not None:
        roads.update(worksheet_roads(total))
    pedestrians = {}
    rows = table(total, pedestrians=pedestrians)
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
        rows = {m: v for m, v in rows.items() if (660 <= m < 900) == saturday}
    # Older templates prefill unsurveyed time slots with zero. Only retain active intervals.
    rows = {m: v for m, v in rows.items() if sum(v) > 0}
    # A pedestrian-only sheet can have no vehicle counts. Retain positive
    # pedestrian slots even if the motor volume is zero. Entirely empty
    # slots outside vehicle windows cannot establish observation time.
    pedestrians = {m: v for m, v in pedestrians.items() if m in rows or sum(v)}
    if pedestrians and not any(sum(v) for v in pedestrians.values()):
        # A blank template often contains formulas returning zero in all slots.
        pedestrians = {}
    if not rows and not pedestrians:
        raise ValueError("no supported turning table")
    date = datetime.strptime(p["START_DATE"], "%b %d %Y").date()
    for i in range(min(15, total.nrows)):
        row = total.row_values(i)
        if len(row) > 6 and key(row[1]) == "date" and isinstance(row[6], float):
            if xlrd.xldate_as_datetime(row[6], mode).date() != date:
                raise ValueError("workbook date differs from survey index")
    if saturday:
        if sid not in (90, 91) or "March 15 2003" not in str(total.row_values(10)):
            raise ValueError("ambiguous Saturday date")
        date = date.replace(day=15)
    classes = {}
    bicycles = {}
    warnings = []
    for s in sheets:
        if "%" in s.name:
            continue
        if key(s.name) in ("bicycles", "bikes"):
            bicycles = table(s)
            bicycles = {m: v for m, v in bicycles.items() if m in rows}
            if not any(sum(v) for v in bicycles.values()):
                bicycles = {}
            continue
        name = {"Tractor + 2 Trailers": "Tractor + 2 trailers"}.get(
            s.name, CLASS.get(key(s.name))
        )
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
        str(sid) + ("-sat" if saturday else ""),
        title,
        date.isoformat(),
        *point["geometry"]["coordinates"],
        DOWNLOAD + str(sid),
        rows,
        classes,
        bicycles,
        pedestrians,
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


def city_crossings(page):
    # Read the ends of the four right-aligned columns. Spaces in the
    # -layout text alone cannot distinguish several adjacent E and W cells.
    import xml.etree.ElementTree as ET

    words = [
        (w.text, float(w.get("xMax")), float(w.get("yMin")))
        for w in ET.fromstring(
            subprocess.check_output(
                [
                    "pdftotext",
                    "-bbox",
                    "-f",
                    str(page),
                    "-l",
                    str(page),
                    CACHE / "golf.pdf",
                    "-",
                ]
            )
        ).findall(".//{*}word")
    ]
    columns = {v: x for v, x, y in words if v in ORDER and x > 490 and 150 < y < 170}
    if set(columns) != set(ORDER):
        raise ValueError(f"Missing pedestrian columns on {page}")

    def numbers(y):
        row = {}
        for v, x, h in words:
            if abs(h - y) > 2 or x < columns["N"] - 6 or not v.isdigit():
                continue
            d = min(ORDER, key=lambda d: abs(x - columns[d] - 5))
            if d in row or abs(x - columns[d] - 5) > 9:
                raise ValueError((page, y, d, x, v))
            row[d] = int(v)
        return [row.get(d, 0) for d in ORDER]

    slots = sorted(
        (y, v) for v, x, y in words if x < 82 and re.fullmatch(r"\d{1,2}:\d{2}", v)
    )
    totals = numbers(max(y for v, x, y in words if v == "TOTAL" and x < 105))
    result = [numbers(y) for y, v in slots]
    if len(result) != 36 or [sum(v) for v in zip(*result)] != totals:
        raise ValueError((page, len(slots), [sum(v) for v in zip(*result)], totals))
    return iter(zip([v for y, v in slots], result))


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
        ped_rows = city_crossings(page)
        days = {}
        crossings = {}
        for line in lines:
            tm = re.match(r"^\s*(\d+):(\d+)\s*-\s*\d+:\d+", line)
            if not tm:
                continue
            minute = int(tm[1]) * 60 + int(tm[2])
            label, ped = next(ped_rows)
            if label != tm[1] + ":" + tm[2]:
                raise ValueError("unaligned periods")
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
            crossings.setdefault(date, {})[minute] = ped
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
                crossings[date],
                [],
            )
