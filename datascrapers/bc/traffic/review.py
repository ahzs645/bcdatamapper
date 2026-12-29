"""Second pass over irregular reports. Keep the original extracts for audit."""

import hashlib
import json
import math
import re
from datetime import datetime
from zipfile import ZipFile

from series import compact
from sources import CACHE, DOWNLOAD, ROOT
from turns import ORDER


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def minutes(label):
    h, m = map(int, label.split(":"))
    return h * 60 + m


def reorder(values, order, width=3):
    return [
        n
        for leg in ORDER
        for n in values[order.index(leg) * width : (order.index(leg) + 1) * width]
    ]


def sums(rows):
    return [sum(v or 0 for v in col) for col in zip(*rows, strict=True)]


def movements(order):
    return [f"{leg} {move}" for leg in order for move in ("left", "through", "right")]


class Report:
    def __init__(self, db, sid, add_study):
        self.db, self.sid, self.add_study = db, sid, add_study
        self.title, day, self.lon, self.lat, self.original = db.execute(
            """SELECT title,survey_date,lon,lat,status FROM survey_index
               JOIN survey_imports ON feature_id=survey WHERE survey=?""",
            (str(sid),),
        ).fetchone()
        self.day = datetime.strptime(day, "%b %d %Y").date().isoformat()
        self.mapped = []
        self.records = 0
        self.status = "reviewed tables"

    def files(self):
        with ZipFile(CACHE / f"{self.sid}.zip") as z:
            for name in sorted(z.namelist()):
                if not name.lower().endswith(
                    (".htm", ".html", ".jpg", ".gif", ".doc", ".ppt")
                ):
                    yield name, z.read(name)

    def books(self):
        from extracts import sheets

        for file, data in self.files():
            yield file, {k: [list(r) for r in rows] for k, rows in sheets(data)}

    def table(self, file, sheet, subject, labels, readings, day=None):
        rows = list(readings)
        check(rows and labels and all(labels), f"Empty table {sheet}")
        for period, cells in rows:
            check(
                period
                and len(cells) == len(labels)
                and any(v is not None for v in cells)
                and all(
                    v is None or isinstance(v, (float, int)) and math.isfinite(v)
                    for v in cells
                ),
                f"Invalid {sheet} {period}",
            )
        self.db.execute(
            "INSERT INTO reviewed_tables(survey,file,sheet,subject,day,labels,readings) VALUES(?,?,?,?,?,?,?)",
            (str(self.sid), file, sheet, subject, day, compact(labels), compact(rows)),
        )
        self.records += len(rows)

    def study(self, rows, peds=None, classes=None, bikes=None, day=None, suffix=""):
        """Promote only ordinary quarter-hour observations to the maps."""
        classes = classes or {}
        peds = peds or {}
        bikes = bikes or {}
        check((rows or peds) and bikes.keys() <= rows.keys(), "Missing intervals")
        for block, width in [(rows, 12), (bikes, 12), (peds, 4)] + [
            (v, 12) for v in classes.values()
        ]:
            check(
                all(
                    0 <= m < 1440
                    and m % 15 == 0
                    and len(v) == width
                    and all(isinstance(x, int) and x >= 0 for x in v)
                    for m, v in block.items()
                ),
                "Invalid interval",
            )
        if classes:
            check(
                all(c.keys() == rows.keys() for c in classes.values())
                and all(
                    sums(c[m] for c in classes.values()) == v for m, v in rows.items()
                ),
                "Class movements differ",
            )
        code = str(self.sid) + suffix
        self.mapped.append(
            (
                code,
                re.sub(r"^\d{4} Survey (?:at|on) ", "", self.title),
                day or self.day,
                self.lon,
                self.lat,
                DOWNLOAD + str(self.sid),
                rows,
                classes,
                bikes,
                peds,
            )
        )

    def finish(self, checks, limitations=""):
        check(self.records or self.mapped, "No reviewed observations")
        if self.mapped:
            self.status = "turns" if self.mapped[0][6] else "pedestrian observations"
        note = " ".join(filter(None, (checks, limitations)))
        sid = str(self.sid)
        self.db.execute(
            "INSERT INTO survey_reviews VALUES(?,?,?,?)",
            (sid, self.original, checks, limitations),
        )
        self.db.execute(
            "UPDATE survey_imports SET status=?,detail=? WHERE survey=?",
            (self.status, note, sid),
        )
        self.db.execute("DELETE FROM import_notes WHERE source=?", (sid,))
        for data in self.mapped:
            self.add_study(self.db, (*data, [note]), "BC")
        if not self.mapped:
            self.db.execute("INSERT INTO import_notes VALUES(?,?)", (sid, note))


def scanned(report):
    sid = report.sid
    ((file, data),) = [pair for pair in report.files() if pair[1].startswith(b"%PDF")]
    item = json.loads((ROOT / "transcribed.json").read_text())[str(sid)]
    check(
        hashlib.sha256(data).hexdigest() == item["sha256"],
        "Scan changed. Review transcription.",
    )
    tables = item["tables"]
    for t in tables:
        rows = t["counts"]
        check(
            sums(rows) == t["totals"]
            and all(
                v is None or isinstance(v, int) and v >= 0 for r in rows for v in r
            ),
            "Scan totals",
        )
        if "Total" in t["labels"]:
            k = t["labels"].index("Total")
            check(all(sum(r[:k]) == r[k] for r in rows), "Scan row total")
        report.table(
            file,
            "PDF " + t["pages"],
            t["subject"],
            t["labels"],
            zip(t["periods"], rows, strict=True),
            t["day"] or report.day,
        )
    primary = tables[0]
    raw = (
        dict(zip(map(minutes, primary["periods"]), primary["counts"]))
        if sid in (492, 493, 1510)
        else {}
    )
    if sid == 492:
        classes = {
            key: {m: reorder(v[j : j + 12], "SNWE") for m, v in raw.items()}
            for key, j in [("Cars", 0), ("Trucks", 12)]
        }
        rows = {m: sums(c[m] for c in classes.values()) for m in raw}
        check(
            sums(rows.values())
            == reorder([32, 109, 412, 22, 141, 23, 462, 143, 30, 6, 120, 46], "SNWE"),
            "Combined scan",
        )
        report.study(rows, classes=classes)
        report.finish(
            "Scanned peak hour. Car and truck columns match the combined 1,546 vehicles on page 1."
        )
    elif sid == 493:
        peds = {
            m: reorder([sum(v[k : k + 2]) for k in range(12, 20, 2)], "NESW", 1)
            for m, v in raw.items()
        }
        check(sum(sums(peds.values())) == 1826, "Crossing total")
        report.study({m: reorder(v, "NESW") for m, v in raw.items()}, peds)
        report.finish(
            "Scanned pages 1–4. All 12 turn and eight directional crossing columns match the printed totals."
        )
    elif sid == 1510:
        report.study(
            {
                m: [a, 0, b, 0, 0, 0, 0, c, d, e, f, 0]
                for m, (a, b, c, d, e, f, _) in raw.items()
            }
        )
        check(
            sums(
                t["totals"][1:] if j == 0 else t["totals"]
                for j, t in enumerate(tables[2:])
            )
            == [1, 12, 9],
            "Bridge subtotals",
        )
        report.finish(
            "Route 3 at Route 6 matches pages 6 and 8. The Carney/Curwin intersection and bridge are separate tables.",
            "U-turns mentioned in notes are excluded. Bridge columns sum to 13 walkers and 9 cyclists. The printed combined figure is 21.",
        )
    elif sid == 759:
        check(sum(r[-1] for r in primary["counts"]) == 8388, "Toll volume")
        report.finish(
            "Scanned hourly southbound payments and exemptions match the six category totals on pages 2–3. All violations were zero."
        )
    elif sid == 973:
        check(
            [sum(r) for r in primary["counts"]] == [47619, 47107], "Speed distribution"
        )
        report.finish(
            "Directional bins match each printed column total on pages 1 and 5.",
            "Speed and classification totals differ (94,726 and 95,058). Kept separate. Page 6 repeats the classes with different direction labels.",
        )
    else:
        check(
            sid == 782 and [sum(r[:-1]) for r in primary["counts"]] == [11254, 115, 47],
            "Kelowna classes",
        )
        report.finish(
            "Pages 2–5 checked by approach. East leg increments from page 6 match the full survey totals.",
            "The interval table covers only the east approach. Peak diagrams overlap the survey. Annualized estimates excluded.",
        )


def review_archives(db, add_study):
    from reviewed_pdf import PDFS, parse_pdf
    from reviewed_sheets import (
        CLASSIC,
        LOOPS,
        SHIFTS,
        TRANSTECH,
        classic,
        loops,
        shifts,
        tech,
    )
    from scans import PAGES
    from special import SPECIAL, special

    handlers = {}
    for ids, fn in (
        (PAGES, scanned),
        (PDFS, parse_pdf),
        (LOOPS, loops),
        (CLASSIC, classic),
        (SHIFTS, shifts),
        (TRANSTECH, tech),
        ({*SPECIAL, 471, 474}, special),
    ):
        check(handlers.keys().isdisjoint(ids), "Overlapping archive readers")
        handlers.update(dict.fromkeys(ids, fn))
    pending = {
        int(sid): status
        for sid, status in db.execute(
            "SELECT survey,status FROM survey_imports WHERE status IN ('source rows','unverified OCR')"
        )
    }
    check(
        handlers.keys() == pending.keys()
        and len(pending) == 210
        and {i for i, s in pending.items() if s == "unverified OCR"} == PAGES.keys(),
        f"Unexpected review inventory {handlers.keys() ^ pending.keys()}",
    )
    for sid in sorted(handlers):
        try:
            handlers[sid](Report(db, sid, add_study))
        except Exception as e:
            raise ValueError(f"Review failed for archive {sid}") from e
