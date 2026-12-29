"""Readers for older controller and hand-count workbook layouts."""

import re
from collections import defaultdict
from datetime import datetime, time

from review import check, movements, reorder, sums
from series import clean, day, minute, save

LOOPS = {
    352,
    411,
    441,
    1256,
    1333,
    1349,
    1433,
    1460,
    1531,
    1547,
    *range(1263, 1320),
} - {1274}


def number(x):
    if clean(x).replace(".", "", 1).isdigit():
        n = float(x)
        return int(n) if int(n) == n else n
    return None


def date_value(v):
    d = day(v, 0)
    if d is None and re.fullmatch(r"\d\d-\d\d-\d{4}", clean(v)):
        d = datetime.strptime(v, "%m-%d-%Y").date().isoformat()
    return d


def loops(report):
    i = report.sid
    ((file, book),) = report.books()
    summary = 1263 <= i <= 1319 or i == 1547
    sheet = list(book)[int(summary)]
    v = book[sheet]
    # First data row, date column, clock, meridiem column, first channel.
    start, dc, tc, ap, left = {
        352: (5, 1, 0, 2, 3),
        411: (4, 1, 2, 3, 4),
        441: (5, 2, 3, 4, 5),
        1256: (2, 0, 1, None, 2),
        1349: (2, 0, 1, None, 2),
        1333: (2, 0, 1, None, 3),
        1433: (1, 0, 1, None, 2),
        1460: (1, 0, 1, None, 2),
        1531: (10, 0, 1, None, 3),
    }.get(i, ({1282: 6, 1293: 8}.get(i, 5), 0, 2, None, 3))
    heads = v[start - 2 : start] if start > 1 else v[:1]
    if i == 1293:
        heads = v[5:8]
    if i in (1270, 1272):
        heads = v[2:5]
    if i == 1531:
        heads = v[8:9]
    cols = []
    labels = []
    for col in range(left, 22 if i == 1531 else len(v[start])):
        tag = " ".join(
            clean(h[col]) for h in heads if col < len(h) and isinstance(h[col], str)
        ).strip()
        if not tag or "peak" in tag.lower() or (i == 1293 and col in (8, 9, 17, 18)):
            continue
        cols.append(col)
        labels.append(" ".join(tag.split()))
    check(cols and len(cols) == len(labels), "Missing detector header")
    days = defaultdict(list)
    skipped = 0
    for index, r in enumerate(v[start:], start):
        m = minute(r[tc], r[ap] if ap is not None else None)
        if m is None:
            continue
        vals = [number(r[j]) for j in cols]
        if not any(n is not None for n in vals):
            continue
        d = date_value(r[dc])
        if not d or m % 15:
            skipped += 1
            continue
        if i == 1271 and 359 <= index <= 362:
            check(
                d == "2008-05-30" and [m, vals] in days[d],
                "Expected duplicate Friday block",
            )
            continue
        if i == 1317 and index == 439:
            check(
                (d, m) == ("2008-06-03", 1410)
                and (
                    date_value(v[index - 1][0]),
                    tm(v[index - 1][2]),
                    date_value(v[index + 1][0]),
                    tm(v[index + 1][2]),
                )
                == ("2008-06-02", 675, "2008-06-02", 705),
                "Misplaced timestamp",
            )
            d, m = "2008-06-02", 690
        days[d].append([m, vals])
    check(
        all(len(rows) == len({m for m, _ in rows}) for rows in days.values()),
        "Repeated detector time",
    )
    check(days, "No dated readings")
    notes = []
    if skipped:
        notes.append(f"{skipped} rows lack an aligned date or time.")
    if any(
        abs((datetime.fromisoformat(d) - datetime.fromisoformat(report.day)).days) > 35
        for d in days
    ):
        notes.append(
            "Workbook dates differ from the survey index. Original row dates retained."
        )
    if i in (1256, 1349):
        notes.append("Identical records in 1256 and 1349. Use one archive.")
    if i in (1281, 1284, 1296, 1299, 1301, 1319):
        notes.append(
            "Overlapping files exist for this site. Compare times before combining."
        )
    if i == 1271:
        notes.append(
            "Four Friday rows repeated inside Monday 15:45–16:30 are included only on Friday. Monday has a gap."
        )
    if i == 1317:
        notes.append(
            "June 2 at 11:30 is labelled June 3 at 23:30. Neighbouring times and both daily totals confirm the correction."
        )
    if i == 1306:
        notes.append(
            "The summary prints February dates. The December readings match the survey index and the summary volumes in sequence."
        )
    if i == 1333:
        notes.append("Fractional allocations retained as reported.")
    checks = "Checked dated quarter-hours and channel labels against the original rows."
    if i in (352, 411, 441):
        totals = sums(r for rows in days.values() for m, r in rows)
        check(totals == [number(v[-1][j]) for j in cols], "Detector column totals")
        checks += " Channel sums match the footer."
    if summary:
        scols = [c - int(c >= 10) - int(c >= 19) for c in cols] if i == 1293 else cols
        daily = {
            date_value(r[0]): [number(r[c]) if c < len(r) else None for c in scols]
            for r in next(iter(book.values()))[:23]
            if date_value(r[0])
        }
        if i == 1306:
            daily = dict(zip(sorted(days)[:8], daily.values(), strict=True))
        if i == 1317:
            check(
                all(
                    sums(row for m, row in days[d]) == daily[d]
                    for d in ("2008-06-02", "2008-06-03")
                ),
                "Detector correction totals",
            )
        matches = sum(
            sums(r for m, r in rows) == daily.get(d) for d, rows in days.items()
        )
        checks += f" {matches} of {len(days)} day totals match all summary columns."
        if i == 1306:
            check(matches == 7, "Summary sequence")
        if len(days) > matches:
            notes.append("Unmatched or partial days are channel observations only.")
    report.records = save(report.db, i, file, sheet, labels, days)
    report.status = "channels"
    report.finish(checks, " ".join(notes))


SHIFTS = {
    500,
    598,
    616,
    617,
    618,
    619,
    665,
    666,
    719,
    *range(1157, 1171),
    1691,
    1692,
    1694,
}
TRANSTECH = {
    884,
    1001,
    1015,
    1251,
    1372,
    1426,
    1427,
    1428,
    1455,
    1533,
    1584,
    1585,
    1909,
    1910,
    1914,
}


def cells(row, cols):
    values = []
    for j in cols:
        x = clean(row[j])
        if x.upper() in ("", "-", "N/A", "N.A."):
            values.append(0)
        else:
            v = number(x)
            check(isinstance(v, int), f"Not a count {j} {x}")
            values.append(v)
    return values


def tm(v):
    if isinstance(v, time):
        return v.hour * 60 + v.minute
    return minute(v, None)


def clock(m):
    return f"{m//60:02}:{m%60:02}"


def positive(d):
    return d if any(map(sum, d.values())) else {}


def class_check(groups, rows):
    return bool(groups) and all(
        rows[m] == sums(c[m] for c in groups.values()) for m in rows
    )


def shifts(r):
    i = r.sid
    ((file, b),) = r.books()
    modern = i in (1691, 1692, 1694)
    split = i in (618, 619)
    parts = defaultdict(dict)
    walking = {}
    for name, v in b.items():
        match = re.fullmatch(
            r"(AM|Noon|PM|MD)\s*(?:\(([^)]+)\))?", name.strip(), re.IGNORECASE
        )
        if not match:
            continue
        group = match[2] or "All"
        foot = next(
            j
            for j, row in enumerate(v)
            if clean(row[0]).lower() in ("survey total", "total")
        )
        h = 41 if modern else 8
        if split:
            width = 20
            labels = [
                clean(v[h - 1][1 + j // 4 * 4]) + " " + clean(v[h][1 + j])
                for j in range(width)
            ]
            pc = []
        else:
            width = 12
            check(
                i in (1165, 1167)
                or [clean(x).lower() for x in v[h][1:13]]
                == ["left", "thru", "right"] * 4,
                "Shift header",
            )
            labels = movements("NSWE")
            if i == 1165:
                labels[3:6] = ["NB fast", "NB slow", "NB HOV"]
            if i == 1167:
                labels[:3] = ["SB 2-GP", "SB HOV", "SB right"]
            pc = [j for j, x in enumerate(v[h]) if clean(x) in list("NSWE")]
        vol = 17 if modern else width + 1
        cols = [*range(1, width + 1), vol] + (pc if group == "All" else [])
        rows = {}
        for row in (v[foot + 1 :] if modern else v[h + 1 : foot]):
            m = tm(row[0])
            if m is None:
                continue
            values = cells(row, cols)
            check(sum(values[:width]) == values[width], f"{name} interval total {m}")
            check(m not in rows, "Duplicate shift minute")
            rows[m] = values
        check(sums(rows.values()) == cells(v[foot], cols), f"{name} total")
        r.table(
            file,
            name,
            "15 min " + group,
            labels
            + ["Total"]
            + ([clean(v[h][c]) + " crossing" for c in pc] if group == "All" else []),
            [(clock(m), z) for m, z in rows.items()],
            r.day,
        )
        if not split:
            for m, vals in rows.items():
                check(m not in parts[group], "Overlapping shifts")
                parts[group][m] = reorder(vals, "NSWE")
                if group == "All" and pc:
                    walking[m] = reorder(vals[13:], "NSWE", 1)
    if split:
        r.finish(
            "All 20 individual routes checked against each interval and shift total.",
            "Offset junction with five approaches. Four-leg arrows would merge distinct routes.",
        )
        return
    rows = parts.pop("All")
    bikes = parts.pop("Bike", {})
    if (
        bikes
        and not class_check(parts, rows)
        and class_check({**parts, "Bike": bikes}, rows)
    ):
        rows = {m: sums(g[m] for g in parts.values()) for m in rows}
    check(not parts or class_check(parts, rows), "Unbalanced survey classes")
    occupancy = 1158 <= i <= 1167
    if not occupancy:
        names = {
            "P": "Passenger cars",
            "LT": "Light trucks",
            "HT": "Heavy trucks",
            "B": "Buses",
            "T": "Trucks",
            "Bus": "Buses",
            "Oth": "Other",
            "Car": "Passenger cars",
            "Truck": "Heavy trucks",
        }
        r.study(
            rows,
            positive(walking),
            {names[k]: v for k, v in parts.items()},
            positive(bikes),
        )
    notes = []
    if occupancy:
        notes.append(
            "Occupancy groups count vehicles by people aboard and are separate from vehicle classes."
        )
    if i in (1166, 1170):
        notes.append(
            "Surveys 1166 and 1170 cover the same site and date. Do not add them together."
        )
    r.finish(
        "Checked interval volumes and shift totals against the source sheets.",
        " ".join(notes),
    )


def tech_grid(v):
    h = next(
        j
        for j, row in enumerate(v)
        if clean(row[0]) in ("Begins", "Period") and clean(row[1]).lower() == "left"
    )
    stride = 4 if clean(v[h][4]).lower() == "total" else 3
    base = [1 + j * stride + k for j in range(4) for k in range(3)]
    vol = 1 + 4 * stride
    pc = [j for j, x in enumerate(v[h][:25]) if clean(x) in list("NSWE")]
    check(
        [clean(v[h][j]).lower() for j in base] == ["left", "thru", "right"] * 4
        and len(pc) in (0, 4),
        "Tech header",
    )
    rows = {}
    walk = {}
    block = []
    for row in v[h + 1 :]:
        text = clean(row[0]).lower()
        if text in ("time", "period", "begins"):
            break
        if text == "total" and block:
            check(sums(block) == cells(row, base + [vol] + pc), "Tech footer")
            block = []
        m = tm(row[0])
        if m is None:
            continue
        values = cells(row, base + [vol] + pc)
        check(sum(values[:12]) == values[12], f"Tech interval {m}")
        check(m not in rows, "Repeated time")
        block.append(values)
        rows[m] = reorder(values, "NSWE")
        if pc:
            walk[m] = reorder(values[13:], "NSWE", 1)
    check(rows and not block, "Incomplete tech survey")
    return rows, walk


def tech(r):
    i = r.sid
    batches = []
    for file, b in r.books():
        first = next(iter(b.values()))
        value = next(
            x
            for row in first[:23]
            if "Date:" in row
            for x in row[row.index("Date:") + 1 :]
            if clean(x)
        )
        d = date_value(value) or date_value(
            clean(value).replace("`", "").replace(" ", "")
        )
        if not d:
            d = datetime.strptime(value.strip(), "%B %d, %Y").date().isoformat()
        groups = {}
        rows = {}
        peds = {}
        bikes = {}
        for name, v in b.items():
            if name == "Synchro" or name == "Percentage":
                continue
            grid, walk = tech_grid(v)
            if name.startswith(("Total", "All Vehicles")):
                rows = grid
                peds = walk
            elif name in ("Cyclists & Peds", "Bicycles"):
                bikes = grid
            else:
                groups[name] = grid
            r.table(
                file,
                name,
                "15 min turns and crossing columns",
                movements("NSEW") + ([l + " crossing" for l in "NSEW"] if walk else []),
                [(clock(m), z + walk.get(m, [])) for m, z in grid.items()],
                d,
            )
        if not rows:
            rows = {m: sums(g[m] for g in groups.values()) for m in grid}
            peds = walk
        if bikes and class_check({**groups, "Bikes": bikes}, rows):
            rows = {m: sums(g[m] for g in groups.values()) for m in rows}
        check(class_check(groups, rows), "Combined sheet differs from classes")
        batches.append((d, rows, peds, groups, bikes))
    if i == 1914:
        r.title = "Route 97/Vista Rd"
    for index, (d, rows, peds, groups, bikes) in enumerate(
        sorted(batches, key=lambda z: z[0])
    ):
        if i not in (1251, 1372):
            r.study(
                rows,
                positive(peds),
                groups,
                positive(bikes),
                d,
                "-" + d if index else "",
            )
    r.finish(
        "Checked individual class movements and shift totals. Repeated peak pages excluded.",
        (
            "The workbook location and date appear exchanged between 1251 and 1372. Original file and sheet dates retained without a map assignment."
            if i in (1251, 1372)
            else (
                "The workbook identifies Route 97 at Vista Road. The index says Route 5."
                if i == 1914
                else (
                    "The workbook dates the survey January 31, one day after the index."
                    if i == 884
                    else ""
                )
            )
        ),
    )


CLASSIC = {
    1,
    12,
    13,
    14,
    15,
    17,
    44,
    45,
    171,
    209,
    210,
    211,
    212,
    213,
    215,
    216,
    877,
    1556,
    1821,
    1822,
    1825,
    1826,
    1829,
    1830,
    1831,
}


def classic(r):
    i = r.sid
    file, b = next(r.books())
    old = i in (1, 12, 13, 14, 15)
    order = "NSWE" if i in (44, 45, 877) else "NSEW"
    combined = (
        next(iter(b))
        if i == 877
        else "Summary" if i in (44, 45) else "Total" if 209 <= i <= 216 else "TOTAL"
    )
    groups = {}
    walk = {}
    rows = {}
    for name, v in b.items():
        if name in (
            "PEAK HOURS",
            "PERCENTAGES",
            "TOTALS",
            "PED",
            "Field Template",
            "Comments",
            "Sheet1",
            "Sheet2",
            "Sheet3",
        ) or (name == "Summary" and i not in (44, 45)):
            continue
        if not any(re.match(r"^\d+:", clean(row[0])) for row in v[7:60]):
            continue
        pc = (
            range(15 if i in (44, 45, 877) else 16, 19 if i in (44, 45, 877) else 20)
            if name == combined
            else []
        )
        data = {}
        for row in v[7:60]:
            if clean(row[0]).lower() == "total":
                break
            if not re.match(r"^\d+:", clean(row[0])):
                continue
            m = tm(row[0])
            check(m is not None and m not in data, "Repeated time")
            values = cells(row, range(1, 14))
            if i == 1 and name == "PEDS" and m == 1020:
                check(
                    values[-1] == 0 and sum(values[:-1]) == 3, "Pedestrian correction"
                )
                values[-1] = 3
            check(sum(values[:12]) == values[12], f"Row volume {name}")
            data[m] = values + cells(row, pc)
        footer = cells(row, [*range(1, 14), *pc])
        delta = [a - b for a, b in zip(sums(data.values()), footer, strict=True)]
        if i == 877:
            delta[9] -= {combined: 19, "TRFCOUNT-Truck": 1, "TRFCOUNT-Passenger": 18}[
                name
            ]
            delta[12] -= {combined: 53, "TRFCOUNT-Truck": 6, "TRFCOUNT-Passenger": 47}[
                name
            ]
        if i in (209, 210) and name == combined:
            check(
                delta[13:] == ([0, 2, 0, 0] if i == 209 else [2, 2, 2, 0])
                and not any(footer[13:]),
                "Unconfirmed pedestrian entries",
            )
            delta = delta[:13]
        if i == 45 and name == "Cars, Pickups...":
            delta[0] -= 17
        check(not any(delta), f"{name} footer {delta}")
        grid = {m: reorder(z, order) for m, z in data.items()}
        if name == combined:
            rows = grid
            walk = {m: reorder(z[13:], order, 1) for m, z in data.items()}
        elif name != "PEDS":
            label = {
                "School Buses & Peds": "School buses",
                "TRFCOUNT-Truck": "Trucks",
                "TRFCOUNT-Passenger": "Passenger vehicles",
                "LT_TRUCKS": "Light trucks",
                "LT TRUCKS": "Light trucks",
                "LT": "Light trucks",
                "LTTRUCKS": "Light trucks",
                "HTRUCKS": "Heavy trucks",
            }.get(name, name)
            groups[label] = grid
        r.table(
            file,
            name,
            "15 min source grid",
            movements(order)
            + ["Total"]
            + ([l + " crossing" for l in order] if pc else []),
            [(clock(m), z) for m, z in data.items()],
            r.day,
        )
        if name == combined and i != 877:
            break
    notes = []
    if old:
        rows = {m: sums(c[m] for c in groups.values()) for m in grid}
        notes.append(
            "The printed summary includes pedestrians. Only vehicle class rows enter the turn count. Pedestrian movements do not identify crossing legs."
        )
        if i == 1:
            notes.append(
                "Three pedestrian entries at 17:00 match the column totals despite a blank or zero row total."
            )
    if 209 <= i <= 216:
        notes.append("The main workbook reconciles. Alternate copies excluded.")
    if i in (209, 210):
        notes.append("An isolated pedestrian row has no footer. Retained off map.")
        walk = {}
    if i in (17, 1556) or i >= 1821:
        rows = {m: z for m, z in rows.items() if sum(z) or sum(walk[m])}
    if groups:
        diff = {m for m, z in rows.items() if sums(c[m] for c in groups.values()) != z}
        check(
            len(diff) == {44: 2, 45: 3, 877: 2, 1821: 6}.get(i, 0),
            f"Unexpected class mismatches {diff}",
        )
        if diff:
            notes.append(
                "The following conflicting class intervals stay in the source tables only. "
                + ", ".join(clock(m) for m in sorted(diff))
                + "."
            )
            rows = {m: z for m, z in rows.items() if m not in diff}
        groups = {k: {m: v[m] for m in rows} for k, v in groups.items()}
    if i == 877:
        notes.append(
            "The printed footer omits 19 east left turns and understates the interval sum by 53."
        )
    if i == 45:
        notes.append("The passenger footer understates the north left column by 17.")
    if i == 1556:
        age = b["PED"]
        age_rows = []
        for m, p in walk.items():
            row = next(row for row in age if tm(row[0]) == m)
            age_rows.append((clock(m), cells(row, range(1, 13))))
            check(
                p == [sum(cells(row, range(j, j + 3))) for j in range(1, 13, 3)],
                "Age group mismatch",
            )
        r.table(
            file,
            "PED",
            "15 min crossing breakdown",
            [
                leg + " " + band
                for leg in "NSEW"
                for band in ("≤12 incl. disability category", "13–64", "≥65")
            ],
            age_rows,
            r.day,
        )
    r.study(rows, positive(walk), groups)
    r.finish("Checked the interval volumes and printed column totals.", " ".join(notes))
