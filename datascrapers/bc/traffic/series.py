"""Separate channel readings from comparable approach surveys and ferry legs."""

from collections import defaultdict
import csv
from datetime import date, datetime, time
import io
import json
import re
import subprocess
from zipfile import ZipFile
import openpyxl
import xlrd
from sources import CACHE


def compact(data):
    return json.dumps(data, separators=(",", ":"), ensure_ascii=False)


def day(value, mode):
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and 31000 <= value <= 50000:
        return xlrd.xldate_as_datetime(value, mode).date().isoformat()
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%d-%b-%y", "%d-%b-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(str(value).strip(), fmt).date().isoformat()
        except ValueError:
            pass
    return None


def minute(value, meridiem):
    if isinstance(value, time):
        return value.hour * 60 + value.minute
    if isinstance(value, (float, int)) and 0 <= value < 1:
        return round(value * 1440)
    m = re.match(
        r"^\s*(\d\d?):?(\d\d)(?::\d\d)?\s*(AM|PM)?(?:$|\s*[-–])", str(value).upper()
    )
    if not m:
        return None
    h = int(m[1])
    mm = int(m[2])
    am = m[3] or str(meridiem).strip().upper()
    if am in ("AM", "PM"):
        h = h % 12 + 12 * (am == "PM")
    if h < 24 and mm < 60:
        return 60 * h + mm


def clean(value):
    if value is None:
        return ""
    return str(value).strip()


def channel(v):
    if isinstance(v, (int, float)) and int(v) == v and v >= 0:
        return int(v)
    if isinstance(v, str) and v.strip().isdigit():
        return int(v)
    return None


def save(db, sid, file, sheet, labels, days):
    n = sum(map(len, days.values()))
    if n == 0:
        return 0
    # A second worksheet can give the same observations by loop rather
    # than by turn. Keep both with their labels, never sum across sheets.
    series = db.execute(
        "INSERT INTO count_series(survey,file,sheet,labels,intervals) VALUES(?,?,?,?,?)",
        (sid, file, sheet, compact(labels), n),
    ).lastrowid
    db.executemany(
        "INSERT INTO count_days VALUES(?,?,?)",
        [(series, k, compact(v)) for k, v in sorted(days.items())],
    )
    return n


def parse_rows(db, sid, file, sheet, rows, mode, default_day):
    labels = None
    days = defaultdict(list)
    for i, r in enumerate(rows):
        if len(r) < 3:
            continue
        if labels is None:
            if i > 65:
                break
            header = [clean(v).lower() for v in r[:6]]
            if header[0] == "date/time":
                idx = 0
                date_idx = 0
                labels = [clean(v) for v in r[1:]]
                continue
            if header[0] == "date" and not header[1]:
                header[1] = "time"
            if "time" not in header:
                continue
            idx = header.index("time")
            if idx > 0 and "date" in header[:idx]:
                date_idx = header.index("date")
            elif (
                idx == 0
                and "total" in [clean(v).lower() for v in r]
                and sheet.lower().endswith(("bound", " eb", " wb", " nb", " sb"))
            ):
                date_idx = None
            else:
                continue
            labels = [clean(v) for v in r[idx + 1 :]]
            if not any(labels):
                labels = None
                continue
            continue
        if len(r) <= idx:
            continue
        # Some legacy controllers concatenate YYYY-MM-DD and hh:mm:ss,
        # with AM/PM in the nominal Time column.
        joined = re.fullmatch(r"(\d{4}-\d{2}-\d{2})(\d+:\d+:\d+)", clean(r[0]))
        if joined and idx == 1 and clean(r[1]) in ("AM", "PM"):
            r = [joined[1], joined[2] + clean(r[1]), *r[2:]]
        combined = (
            re.fullmatch(r"(\d+/\d+/\d{4})-[A-Za-z]{3}-(\d+:\d+)", clean(r[idx]))
            if idx == date_idx
            else None
        )
        t = minute(
            combined[2] if combined else r[idx],
            r[idx + 1] if len(r) > idx + 1 else None,
        )
        if t is None:
            if (
                not days
                and any(clean(v) for v in r[idx + 1 :])
                and all(isinstance(v, (str, type(None))) for v in r)
            ):
                more = [clean(w) for w in r[idx + 1 :]]
                labels = [" ".join(filter(None, [v, w])) for v, w in zip(labels, more)]
            continue
        d = (
            day(combined[1] if combined else r[date_idx], mode)
            if date_idx is not None
            else default_day
        )
        if not d:
            continue
        if not days:
            while (
                labels
                and not labels[-1]
                and (len(r) <= idx + len(labels) or not clean(r[idx + len(labels)]))
            ):
                labels.pop()
        values = [channel(v) for v in r[idx + 1 : idx + 1 + len(labels)]]
        if all(v is None for v in values):
            continue
        days[d].append([t, values + [None] * (len(labels) - len(values))])
    return save(db, sid, file, sheet, labels, days)


def ferry(db, sid, data):
    doc = (
        data.decode("latin1").replace("\r", "").replace("\n", "").replace(r"\tab", "|")
    )
    doc = re.sub(r"\\par(?![a-zA-Z])", "\n", doc)
    text = re.sub(r"\\[a-zA-Z]+-?\d* ?|[{}]", "", doc)
    n = 0
    for row in text.splitlines():
        fields = [v.strip().replace(",", "") for v in row.split("|")]
        if (
            len(fields) < 8
            or not re.fullmatch(r"\d{4}-\d\d", fields[0])
            or not fields[1].isdigit()
        ):
            continue
        if not all(re.fullmatch(r"(?:[\d.]+%?|-)", v) for v in fields[2:7]):
            continue
        values = [float(v.rstrip("%")) if v != "-" else None for v in fields[2:7]]
        db.execute(
            "INSERT INTO ferry_counts VALUES(?,?,?,?,?,?,?,?,?,?)",
            (sid, n, *fields[:2], *values, compact(fields[7:])),
        )
        n += 1
    return n


def weekly_grid(db, sid, name, s, mode):
    if s.ncols != 26 or s.nrows != 55 or s.cell_value(4, 9) != "15-Minute Volumes":
        return 0
    days = defaultdict(list)
    for start in (9, 18):
        for row in range(7, 55):
            t = minute(s.cell_value(row, start), None)
            if t != (row - 7) * 15 + (720 if start == 18 else 0):
                raise ValueError("shifted weekly grid")
            for col in range(start + 1, start + 8):
                d = day(s.cell_value(6, col), mode)
                v = channel(s.cell_value(row, col))
                if d and v is not None:
                    days[d].append([t, [v]])
    return save(db, sid, name, s.name, ["15-minute vehicles"], days)


def classified(db, sid, name, s):
    n = 0
    for row in s.iter_rows(min_row=9, values_only=True):
        if len(row) < 6 or not isinstance(row[1], datetime) or channel(row[5]) is None:
            continue
        db.execute(
            "INSERT INTO classified_intervals VALUES(?,?,?,?,?,?,?,?)",
            (sid, name, s.title, row[1].isoformat(), *row[2:5], channel(row[5])),
        )
        n += 1
    return n


def tubes(db, sid, name, data):
    text = subprocess.check_output(
        ["pdftotext", "-layout", "-", "-"], input=data
    ).decode()
    n = 0
    for page_no, page in enumerate(text.split("\f"), 1):
        direction = re.search(r"DIRECTION:\s*([^\r\n]+)", page)
        if "24 HOUR ROAD TUBE COUNT - VOLUME" not in page or not direction:
            continue
        if " and " in direction[1]:
            continue  # Combined copy of the two directional pages.
        days = defaultdict(list)
        dates = []
        for line in page.splitlines():
            if re.fullmatch(r"(?:\s*\d+-[A-Za-z]+-\d\d)+\s*", line):
                dates = [day(v, 0) for v in line.split()]
            m = re.fullmatch(r"\s*(\d+)\s*-\s*(\d+)\s+([ 0-9,]+)", line)
            if not m or not dates or int(m[2]) != int(m[1]) + 1:
                continue
            nums = m[3].split()
            if len(nums) != len(dates):
                continue
            for d, v in zip(dates, nums):
                if d:
                    days[d].append([int(m[1]) * 60, [int(v.replace(",", ""))]])
        totals = re.search(r"Daily Total +([0-9, ]+)", page)
        if (
            not totals
            or not dates
            or any(len(days[d]) != 24 for d in dates)
            or [sum(values[0] for _, values in days[d]) for d in dates]
            != [int(v.replace(",", "")) for v in totals[1].split()]
        ):
            raise ValueError(f"Daily tube count mismatch in {sid} on page {page_no}")
        n += save(
            db,
            sid,
            name,
            f"Page {page_no}",
            [direction[1].strip() + " hourly vehicles"],
            days,
        )
    return n


def read_series(db, sid, default_day):
    n = 0
    with ZipFile(CACHE / f"{sid}.zip") as z:
        for name in sorted(z.namelist()):
            if sid in (1429, 1430, 1431, 1432) and z.read(name)[:4] == b"%PDF":
                n += tubes(db, sid, name, z.read(name))
                continue
            if name.lower().endswith((".html", ".jpg", ".ppt", ".pdf")):
                continue
            data = z.read(name)
            if data.startswith(b"{\\rtf"):
                n += ferry(db, sid, data)
            elif name.lower().endswith(".csv"):
                n += parse_rows(
                    db,
                    sid,
                    name,
                    "CSV",
                    csv.reader(io.StringIO(data.decode("latin1"))),
                    0,
                    default_day,
                )
            elif data.startswith(b"PK"):
                book = openpyxl.load_workbook(
                    io.BytesIO(data), data_only=True, read_only=True
                )
                for s in book:
                    if s.title in ("TMV Data", "Ped Data"):
                        n += classified(db, sid, name, s)
                        continue
                    n += parse_rows(
                        db,
                        sid,
                        name,
                        s.title,
                        s.values,
                        int(book.epoch.year == 1904),
                        default_day,
                    )
                book.close()
            elif data.startswith((b"\xd0\xcf", b"\x09\x04")):
                book = xlrd.open_workbook(
                    file_contents=data, logfile=io.StringIO(), on_demand=True
                )
                for s in book.sheets():
                    if sid == 1532 and s.name in ("Class", "Speed"):
                        end = s.row_values(8).index("Total")
                        labels = [
                            str(v).removesuffix(".0") for v in s.row_values(8)[2:end]
                        ]
                        lanes = defaultdict(lambda: defaultdict(list))
                        for i in range(9, s.nrows):
                            r = s.row_values(i)
                            if not isinstance(r[1], float):
                                continue
                            dt = xlrd.xldate_as_datetime(r[1], book.datemode)
                            counts = [channel(v) for v in r[2:end]]
                            if sum(counts) != r[end]:
                                raise ValueError("Westside lane total")
                            lanes[r[0]][dt.date().isoformat()].append(
                                [dt.hour * 60 + dt.minute, counts]
                            )
                        for lane, days in lanes.items():
                            n += save(db, sid, name, s.name + " " + lane, labels, days)
                        continue
                    if s.name.startswith("Vol"):
                        n += weekly_grid(db, sid, name, s, book.datemode)
                    if sid == 553 and s.name == "Shift Summary":
                        for i in range(5, 27):
                            r = s.row_values(i)
                            if not isinstance(r[0], float):
                                continue
                            db.execute(
                                "INSERT INTO bridge_counts VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                                (
                                    sid,
                                    i + 1,
                                    int(r[0]),
                                    r[1],
                                    r[2],
                                    str(r[3]),
                                    r[5],
                                    r[6],
                                    *[channel(r[j]) for j in (7, 8, 10, 11)],
                                ),
                            )
                            n += 1
                    n += parse_rows(
                        db,
                        sid,
                        name,
                        s.name,
                        (s.row_values(j) for j in range(s.nrows)),
                        book.datemode,
                        default_day,
                    )
    return n
