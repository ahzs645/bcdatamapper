"""Preserve timed numeric observations when no common movement layout fits."""

from datetime import time, datetime
import io
import re
import subprocess
import xml.etree.ElementTree as ET
from zipfile import ZipFile

import openpyxl
import xlrd

from sources import CACHE
from series import compact

PERIOD = re.compile(
    r"^(?:[01]?\d|2[0-3]):?[0-5]\d(?:[:.]00)?(?:\s*[aApP][mM])?(?:\s*(?:-|–|to)\s*\d\d?:?\d\d)?$"
)


def timed_row(row):
    # The ordinal is the source column, including omitted/blank cells.
    for i, v in enumerate(row[:4]):
        if isinstance(v, (datetime, time)):
            period = v.isoformat()
        elif isinstance(v, str) and PERIOD.fullmatch(v.strip()):
            period = v.strip()
        else:
            continue
        cells = {
            j + 1: int(c)
            for j, c in enumerate(row)
            if j > i
            and isinstance(c, (int, float))
            and 0 <= c <= 999999
            and int(c) == c
        }
        if len(cells) >= 2:
            return period, cells


def typed_rows(sheet, mode):
    for r in range(sheet.nrows):
        values = sheet.row_values(r)
        for i in range(min(4, len(values))):
            if sheet.cell_type(r, i) == xlrd.XL_CELL_DATE and 0 <= values[i] < 1:
                values[i] = xlrd.xldate_as_datetime(values[i], mode).time()
        yield values


def sheets(data):
    if data.startswith(b"PK"):
        book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        for sheet in book:
            yield sheet.title, sheet.values
        book.close()
    elif data.startswith(b"\xd0\xcf"):
        book = xlrd.open_workbook(
            file_contents=data, logfile=io.StringIO(), on_demand=True
        )
        for sheet in book.sheets():
            yield sheet.name, typed_rows(sheet, book.datemode)
    elif data.lstrip(b"\xef\xbb\xbf").startswith(b"<?xml"):
        for sh in ET.fromstring(data).findall(".//{*}Worksheet"):
            rows = []
            for r in sh.findall(".//{*}Row"):
                row = []
                for cell in r.findall("{*}Cell"):
                    idx = int(
                        next(
                            (v for k, v in cell.attrib.items() if k.endswith("}Index")),
                            len(row) + 1,
                        )
                    )
                    row.extend([None] * max(0, idx - len(row) - 1))
                    value = cell.findtext("{*}Data") or ""
                    row.append(
                        float(value)
                        if re.fullmatch(r"\d+(?:\.\d+)?", value)
                        else value.split("T")[-1].split(".")[0]
                    )
                rows.append(row)
            yield next(v for k, v in sh.attrib.items() if k.endswith("}Name")), rows


def pdf_rows(data):
    raw = subprocess.check_output(
        ["pdftotext", "-q", "-bbox", "-", "-"], input=data, timeout=60
    )
    for page_no, page in enumerate(ET.fromstring(raw).findall(".//{*}page"), 1):
        words = [
            (w.text or "", float(w.get("xMax")), float(w.get("yMin")))
            for w in page.findall(".//{*}word")
        ]
        seen = set()
        for v, x, y in words:
            if ":" not in v or not PERIOD.fullmatch(v) or round(y) in seen:
                continue
            cells = {
                round(a, 1): int(n.replace(",", ""))
                for n, a, b in words
                if a > x
                and abs(b - y) < 2.5
                and re.fullmatch(r"[\d,]+", n)
                and n.replace(",", "").isdigit()
            }
            if len(cells) >= 2:
                seen.add(round(y))
                yield f"Page {page_no}", round(y), v, cells


def extract_archive(db, sid):
    rows = []
    with ZipFile(CACHE / f"{sid}.zip") as z:
        for file in sorted(z.namelist()):
            if file.lower().endswith((".html", ".jpg", ".ppt", ".doc")):
                continue
            data = z.read(file)
            if sid == 471 and data.startswith(b"%PDF"):
                text = subprocess.check_output(
                    ["pdftotext", "-layout", "-", "-"], input=data
                ).decode()
                period = None
                for i, line in enumerate(text.splitlines(), 1):
                    if re.search(r"\(\d\d:\d\d-\d\d:\d\d\)", line):
                        period = " ".join(line.split())
                    fields = line.split()
                    if (
                        period
                        and len(fields) > 6
                        and all(
                            re.fullmatch(r"(?:[0-9.]+%?|n/a)", v) for v in fields[-6:]
                        )
                    ):
                        rows.append(
                            (
                                sid,
                                file,
                                "Queue report",
                                i,
                                period,
                                compact(
                                    {
                                        "metric": " ".join(fields[:-6]),
                                        "lanes": fields[-6:],
                                    }
                                ),
                            )
                        )
                continue
            if data.startswith(b"%PDF"):
                for label, i, period, cells in pdf_rows(data):
                    rows.append((sid, file, label, i, period, compact(cells)))
            else:
                for label, records in sheets(data):
                    period = None
                    for i, row in enumerate(records, 1):
                        if sid == 976 and label == "Sheet1":
                            if i == 3:
                                years = row
                            if i == 4:
                                for year, v in zip(years, row):
                                    if isinstance(v, float):
                                        rows.append(
                                            (
                                                sid,
                                                file,
                                                label,
                                                int(year),
                                                str(int(year)),
                                                compact({"value": int(v)}),
                                            )
                                        )
                            continue
                        if sid == 474 and label == "Sheet2":
                            if "Eastbound" in str(row):
                                period = " ".join(str(row[0]).split())
                            elif (
                                period
                                and row[1]
                                and any(isinstance(v, float) for v in row[4:])
                            ):
                                rows.append(
                                    (
                                        sid,
                                        file,
                                        label,
                                        i,
                                        period,
                                        compact({"metric": row[1], "lanes": row[4:]}),
                                    )
                                )
                            continue
                        reading = timed_row(row)
                        if reading:
                            rows.append(
                                (sid, file, label, i, reading[0], compact(reading[1]))
                            )
    db.executemany("INSERT INTO survey_extracts VALUES(?,?,?,?,?,?)", rows)
    return len(rows)
