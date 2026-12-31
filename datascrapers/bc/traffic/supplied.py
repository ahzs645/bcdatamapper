"""Import counts from accessible copies of the Ministry surveys.

The only fields retained are identifiers, dates and numeric measurements.
Raw workbooks and the accompanying reports stay outside the repository.
"""

import csv
from collections import defaultdict
from datetime import datetime
import io
import re
import sys
from zipfile import ZipFile

import xlrd
from recovered import extract_rows
from sources import ROOT, CACHE, DOWNLOAD, survey_points
from turns import workbook, counts, ORDER, key

OUTPUT = ROOT / "supplied_counts.csv"
REGIONAL = ROOT / "recovered_counts.csv"
REGIONAL_IDS = {
    41,
    43,
    46,
    47,
    51,
    52,
    54,
    55,
    56,
    57,
    58,
    59,
    60,
    61,
    63,
    64,
    76,
    77,
    80,
    81,
    85,
    86,
    94,
    99,
    105,
    131,
}
IDS = {48, 49, 50, 53, 62, 65, 66, 67, 68, 69, 70, 72, 73, 75, 78}
MOVES = [f"{leg}_{move}" for leg in ORDER for move in ("left", "through", "right")]
FIELDS = (
    ["survey", "survey_number", "date", "minute"]
    + [
        f"{group}_{move}"
        for group in ("cars", "rv_or_light_bus_rv", "heavy")
        for move in MOVES
    ]
    + [f"ped_{leg}" for leg in ORDER]
)


def groups(year):
    return [
        "Cars",
        "RVs" if year in (2001, 2003) else "Light trucks, buses & RVs",
        "Heavy trucks",
    ]


def extract(path, *, regional=False):
    points = {p["properties"]["SURVEY_ID"]: p for p in survey_points(province=True)}
    result = []
    with ZipFile(path) as supplied:
        for sid in sorted(REGIONAL_IDS if regional else IDS):
            p = points[sid]
            fields = p["properties"]
            number = int(fields["SURVEY_NUMBER"])
            date = datetime.strptime(fields["START_DATE"], "%b %d %Y").date()
            name = f"{date.year}-{number}.xls"
            with ZipFile(CACHE / f"{sid}.zip") as original:
                if name not in original.namelist():
                    raise ValueError(f"Unexpected source for {sid}")
            data = supplied.read("decrypted/" + name)
            if regional:
                result.extend(extract_rows(data, sid, number, date))
                continue
            study = workbook(p, supplied=data)
            rows, classes, bikes, pedestrians, warnings = study[-5:]
            if (
                len(rows) != 32
                or set(classes) != set(groups(date.year))
                or bikes
                or warnings
            ):
                raise ValueError(f"Check class and interval layout in {name}")
            book = xlrd.open_workbook(file_contents=data, logfile=io.StringIO())
            total, ped = book.sheet_by_name("TOTAL"), book.sheet_by_name("PED")
            dates = [
                xlrd.xldate_as_datetime(total.cell_value(i, 1), book.datemode).date()
                for i in range(7)
                if key(total.cell_value(i, 0)) == "date"
            ]
            if dates != [date] or [v[0] for v in ped.row_values(7)[1:5]] != list(ORDER):
                raise ValueError(f"Date or crossing order differs in {name}")
            # TOTAL includes zero-valued formulas when the PED sheet is blank.
            # Preserve missing observations in those two studies.
            indices = [
                i
                for i in range(9, 47)
                if re.match(r"^\d+:\d\d", str(total.cell_value(i, 0)))
            ]
            filled = any(
                isinstance(v, float) for i in indices for v in ped.row_values(i)[1:5]
            )
            if bool(pedestrians) != filled:
                raise ValueError(f"Review unobserved versus zero counts in {name}")
            for m, i in zip(sorted(rows), indices, strict=True):
                crossing = pedestrians[m] if filled else [0] * 4
                if (
                    total.cell_value(i, 0) != ped.cell_value(i, 0)
                    or counts(ped.row_values(i), range(1, 5)) != crossing
                    or sum(crossing) != ped.cell_value(i, 5)
                ):
                    raise ValueError(f"Pedestrian mismatch in {name}, row {i+1}")
                result.append(
                    [
                        sid,
                        number,
                        date.isoformat(),
                        m,
                        *(
                            v
                            for category in groups(date.year)
                            for v in classes[category].get(m, [0] * 12)
                        ),
                        *(crossing if filled else [""] * 4),
                    ]
                )
            sums = [sum(column) for column in zip(*rows.values())]
            legs = (
                [sum(column) for column in zip(*pedestrians.values())]
                if filled
                else [0] * 4
            )
            # Two PED footers omit the north leg. All 32 individual PED rows
            # and the four printed TOTAL leg sums still agree.
            footer = ped.row_values(47)[1:5]
            expected = ([""] + legs[1:]) if sid in (50, 69) else legs
            if (
                sums != total.row_values(47)[1:13]
                or sum(sums) != total.cell_value(47, 13)
                or legs != total.row_values(47)[16:20]
                or footer != expected
                or sum(n for n in expected if n != "") != ped.cell_value(47, 5)
            ):
                raise ValueError(f"Printed totals differ in {name}")
    with (REGIONAL if regional else OUTPUT).open("w", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(FIELDS)
        writer.writerows(result)


def read_counts(path, ids):
    surveys = defaultdict(list)
    with path.open() as f:
        reader = csv.reader(f)
        if next(reader) != FIELDS:
            raise ValueError("Unexpected survey supplement header")
        for row in reader:
            surveys[int(row[0])].append(row)
    if set(surveys) != ids:
        raise ValueError("Unexpected survey supplement inventory")
    return surveys


def read_supplied():
    return read_counts(OUTPUT, IDS) | read_counts(REGIONAL, REGIONAL_IDS)


def restored(point, data):
    p = point["properties"]
    sid = p["SURVEY_ID"]
    day = datetime.strptime(p["START_DATE"], "%b %d %Y").date()
    rows, pedestrians = {}, {}
    classes = {}
    seen = set()
    for record in data:
        minute = int(record[3])
        if (
            len(record) != len(FIELDS)
            or record[:3] != [str(sid), str(p["SURVEY_NUMBER"]), day.isoformat()]
            or minute in seen
            or minute % 15
            or not 0 <= minute < 1440
        ):
            raise ValueError(f"Invalid supplied record for {sid}")
        seen.add(minute)
        for i, category in enumerate(groups(day.year)):
            block = record[4 + i * 12 : 16 + i * 12]
            if sid == 131 or (i == 1 and sid in (43, 85)):
                if any(block):
                    raise ValueError(f"Unexpected vehicle data for {sid}")
                continue
            values = list(map(int, block))
            if min(values) < 0:
                raise ValueError(f"Invalid vehicle count for {sid}")
            classes.setdefault(category, {})[minute] = values
        if classes:
            rows[minute] = [sum(v) for v in zip(*(c[minute] for c in classes.values()))]
        if any(record[40:]):
            pedestrians[minute] = list(map(int, record[40:]))
            if min(pedestrians[minute]) < 0:
                raise ValueError(f"Invalid pedestrian count for {sid}")
    if (
        (sid in IDS and len(rows) != 32)
        or (sid == 131 and len(pedestrians) != 17)
        or (sid == 86 and set(rows) - set(pedestrians) != set(range(840, 900, 15)))
        or (sid not in (86, 131) and pedestrians and rows.keys() != pedestrians.keys())
    ):
        raise ValueError(f"Incomplete supplied survey {sid}")
    note = "Counts from a supplied readable copy of the encrypted Ministry workbook."
    if sid == 86:
        note += (
            " Vehicle sheets record 5,400 vehicles. The printed TOTAL of 4,655 skips 731 from 14:00 to 15:00"
            " and uses the 14:00 heavy trucks at 15:00. The 15:00 south left turn count is 6 instead of 5"
            " and west through is 64 instead of 51. The pedestrian sheet omits the extra hour."
        )
    if sid == 131:
        note += (
            " Pedestrians only. The PED sheet records 389 crossings. The printed TOTAL of 359"
            " places the 8 crossings from 14:30 at 15:00 and skips 2 at 14:45 and 28 at 15:00."
        )
    if sid in (43, 85):
        note += " The light truck, bus and RV sheet is blank."
    if sid == 43:
        note += " Crossings combine three age groups per approach."
    if sid in (50, 69):
        note += " PED footer omits north leg. All 32 interval rows match TOTAL, including north."
    if sid == 57:
        note += " PED shows only partial zeros. No confirmed pedestrian coverage."
    elif not pedestrians:
        note += " PED inputs blank. Formula totals report zero."
    title = re.sub(r"^\d{4} Survey at ", "", p["NAME"], flags=re.I)
    return (
        str(sid),
        title,
        day.isoformat(),
        *point["geometry"]["coordinates"],
        DOWNLOAD + str(sid),
        rows,
        classes,
        {},
        pedestrians,
        [note],
    )


if __name__ == "__main__":
    extract(sys.argv[1], regional="--regional" in sys.argv[2:])
