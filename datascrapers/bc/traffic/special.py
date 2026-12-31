"""Source-specific nonstandard measurements kept at their actual resolution."""

import itertools
import json
import re
from datetime import datetime, timedelta

from review import check, movements, reorder, sums
from reviewed_sheets import cells, clean, clock, day, number, tm


def lions_gate(r, file, b):
    labels = [
        f"{mode} {d} {side}"
        for mode in ("Cyclist", "Pedestrian")
        for d in ("NB", "SB")
        for side in ("east", "west")
    ]
    for name, v in b.items():
        if not re.search(r"20\d\d", name):
            continue
        d = (
            datetime.strptime(
                (
                    name.split(" ", 1)[-1].replace("Sept", "Sep")
                    if r.sid >= 551
                    else name.replace("Sept", "Sep")
                ),
                "%B %d %Y" if "July" in name else "%b %d %Y",
            )
            .date()
            .isoformat()
        )
        data = []
        for row in v:
            if clean(row[0]).lower().startswith("total") and data:
                break
            m = re.match(r"^(\d\d)(\d\d)\s*-\s*(\d\d)(\d\d)", clean(row[0]))
            if not m:
                continue
            h, t, h2, t2 = map(int, m.groups())
            check(
                (h2 - h) * 60 + t2 - t == 15
                or (m[0] == "1630-1345" and data[-1][0] == "16:15"),
                "Interval length",
            )
            vals = cells(row, range(1, 9))
            if number(row[9]) is not None:
                check(sum(vals) == row[9], "Bridge interval")
            data.append((clock(60 * h + t), vals))
        check(
            sums(z for _, z in data) == cells(row, range(1, 9)), f"Bridge totals {name}"
        )
        r.table(file, name, "15 min bridge crossings", labels, data, d)
    r.finish(
        "Cyclist and pedestrian side and direction totals checked against each sheet.",
        "A 16:30–13:45 typo is read as 16:30–16:45 between consecutive intervals. September 2002 dates overlap archives 546–552. Use the individual day files first."
        + (
            " July 2001 weekday labels conflict with the calendar."
            if r.sid >= 551
            else ""
        ),
    )


def walkers(r, file, b):
    v = b["Sheet1"]
    labels = [
        clean(v[7][3 + (j // 4) * 4]) + " " + clean(v[9][j + 3]) for j in range(16)
    ]
    data = {}
    part = []
    for row in v[10:]:
        if clean(row[1]).lower() == "total":
            check(sums(part) == cells(row, range(3, 20)), "Pedestrian footer")
            part = []
            continue
        m = tm(row[1])
        if m is None:
            continue
        z = cells(row, range(3, 20))
        check(sum(z[:16]) == z[16] and m not in data, "Pedestrian interval")
        data[m] = z
        part.append(z)
    check(not part, "Missing pedestrian footer")
    r.table(
        file,
        "Sheet1",
        "15 min pedestrians by group",
        labels + ["Total"],
        [(clock(m), z) for m, z in data.items()],
        r.day,
    )
    if r.sid == 731:
        r.study(
            {},
            {
                m: reorder([sum(z[j : j + 4]) for j in range(0, 16, 4)], "NWES", 1)
                for m, z in data.items()
            },
        )
    r.finish(
        "Checked all 16 pedestrian groups against interval and column totals.",
        "Walking direction does not specify the crossing leg." if r.sid == 730 else "",
    )


def headway(r, file, b):
    for name, v in b.items():
        data = []
        last = None
        for row in v:
            if not isinstance(row[1], float) or not 36000 < row[1] < 38000:
                continue
            check(day(row[1], 0) == r.day, "Headway day")
            t = round((row[1] % 1) * 86400)
            gap = None if last is None else t - last
            check(gap is None or gap == round(row[3]), f"Headway at {t}")
            data.append((clock(t // 60) + f":{t%60:02}", [int(row[0]), gap]))
            last = t
        count, seconds = map(round, v[-3][2:4])
        check(
            len(data) == count + 1 and sum(z[1] or 0 for _, z in data) == seconds,
            "Gap totals",
        )
        r.table(
            file,
            name,
            "Southbound vehicle arrivals",
            ["Vehicle sequence", "Headway seconds"],
            data,
            r.day,
        )
    r.finish(
        "Timestamps checked against headways, number of gaps and elapsed seconds. The first arrival has no preceding gap."
    )


def weekly(r, file, b):
    short = r.sid == 620
    matched = 0
    days = 0
    for name, v in b.items():
        if name.startswith("Unformated"):
            continue
        cols = {}
        for j, x in enumerate(v[12 if short else 13]):
            d = (
                datetime.strptime(x, "%d/%m/%y").date().isoformat()
                if short and isinstance(x, str) and re.fullmatch(r"\d+/\d+/\d+", x)
                else day(x, 0) if isinstance(x, float) else None
            )
            if d:
                cols[j] = d
        check(len(cols) == (7 if short else 17), "Day count")
        start = 13 if short else 15
        readings = []
        for n in range(96):
            row = v[start + n + n // 4]
            m = 15 * (n + 1)
            check(
                tm(row[0]) == m
                or (m == 1440 and clean(row[0]) in ("1.0", "24:00", "00:00:00")),
                f"Clock {name} {row[0]} {m}",
            )
            readings.append([number(row[j]) for j in cols])
        for j, vals in zip(cols, zip(*readings)):
            data = [
                (clock(15 * (n + 1)), [x]) for n, x in enumerate(vals) if x is not None
            ]
            if not data:
                continue
            total = number(v[136 if short else 137][j])
            matched += sum(z[0] for _, z in data) == total
            days += 1
            r.table(file, name, "15 min ending, vehicles", ["Vehicles"], data, cols[j])
    r.finish(
        f"Checked quarter-hour end times. {matched} of {days} nonempty direction-days match printed 24-hour totals.",
        "Missing readings excluded. "
        + (
            "Combined, through and channel counts overlap."
            if short
            else "Some days are partial."
        ),
    )


def class_counts(r, file, b):
    for name, v in b.items():
        if r.sid == 531:
            labels = []
            for j in range(1, 20):
                if clean(v[7][j]):
                    group = clean(v[7][j])
                labels.append((group + " " + clean(v[8][j])).strip())
            start = 9
        else:
            labels = ["Passenger", "Single unit trucks", "Articulated trucks", "Total"]
            start = 16
        data = []
        part = []
        for row in v[start:]:
            if clean(row[0]).lower() == "total":
                check(
                    sums(part) == cells(row, range(1, 1 + len(labels))), "Class totals"
                )
                part = []
                continue
            if tm(row[0]) is None:
                continue
            z = cells(row, range(1, 1 + len(labels)))
            check(sum(z[:-1]) == z[-1], f"Class sum {row[0]}")
            data.append((clean(row[0]), z))
            part.append(z)
        check(not part, "Missing classification total")
        r.table(file, name, "Vehicle classification", labels, data, r.day)
    r.finish("Checked class counts against the printed interval volumes.")


def queue(r):
    labels = [
        "EB outer left",
        "EB median left",
        "EB curb right",
        "WB outer left",
        "WB median right",
        "WB curb right",
    ]
    data = {}
    for file, period, s in r.db.execute(
        "SELECT file,period,cells FROM survey_extracts WHERE survey=? ORDER BY row_number",
        (str(r.sid),),
    ):
        metric = json.loads(s)
        lanes = metric["lanes"]
        vals = [number(clean(v).rstrip("%")) for v in lanes]
        if metric["metric"].startswith("Percentage") and r.sid == 474:
            vals = [round(100 * v, 1) if v is not None else None for v in vals]
        p = period[period.index("(") + 1 : period.index(")")]
        data.setdefault(p, []).append((metric["metric"], vals))
    check(len(data) == 4, "Queue shifts")
    for p, rows in data.items():
        check(len(rows) == 10, "Queue measures")
        for cleared, delayed, pct in zip(rows[5][1], rows[8][1], rows[9][1]):
            check(
                (
                    round(100 * delayed / cleared, 1) == pct
                    if cleared
                    else delayed == pct == 0
                ),
                "Queue delay share",
            )
        r.table(
            file,
            "Queue report" if r.sid == 471 else "Sheet2",
            "Queue and delay " + p,
            labels,
            rows,
            "2005-10-15" if p == "11:00-14:00" else "2005-10-05",
        )
    r.finish(
        "Delay percentages recalculated for all four shifts, in percentage points.",
        "471 and 474 describe the same lanes. Both print 20005 for 2005. Unavailable lanes are null.",
    )


SPECIAL = {
    546: lions_gate,
    547: lions_gate,
    548: lions_gate,
    549: lions_gate,
    550: lions_gate,
    551: lions_gate,
    552: lions_gate,
    730: walkers,
    731: walkers,
    700: headway,
    701: headway,
    620: weekly,
    971: weekly,
    972: weekly,
    531: class_counts,
    683: class_counts,
}


def special(r):
    if r.sid in (471, 474):
        return queue(r)
    ((file, b),) = r.books()
    SPECIAL[r.sid](r, file, b)


def old_turns(r, file, b):
    i = r.sid
    bound = i in (760, 860, 881)
    order = "SNEW" if i == 881 else "SNWE" if bound else "NSWE"
    collected = {}
    for name, v in b.items():
        if len(v) < 55:
            continue
        cols = list(range(3, 16)) + list(range(16, 20) if bound else range(17, 21))
        data = {}
        for row in v[9:127]:
            if clean(row[0]).lower() == "total":
                break
            if not hasattr(row[0], "hour"):
                continue
            m = tm(row[0])
            z = [number(row[c]) or 0 for c in cols]
            check(m not in data and sum(z[:12]) == z[12], f"Movement subtotal {m}")
            data[m] = z
        check(
            sums(data.values()) == [number(row[c]) or 0 for c in cols], "Survey total"
        )
        d = "2001-06-05" if name == "June5-01" else r.day
        grid = {m: reorder(z, order) for m, z in data.items() if z[12]}
        walking = {
            m: reorder(z[13:], "NSWE", 1)
            for m, z in data.items()
            if z[12] or sum(z[13:])
        }
        r.table(
            file,
            name,
            "Four-day average" if i == 760 else "15 min counts",
            movements(order) + ["Total"] + [leg + " crossing" for leg in "NSWE"],
            [(clock(m), z) for m, z in data.items() if any(z)],
            "2001-02-20 to 2001-02-23" if i == 760 else d,
        )
        if i == 760:
            continue
        if i == 475:
            if name == "All Vehicles":
                crossings = walking
            collected[name] = grid
            if name == "PV's":
                combined = collected["All Vehicles"]
                groups = {
                    label: {m: collected[k].get(m, [0] * 12) for m in combined}
                    for k, label in [
                        ("PV's", "Passenger vehicles"),
                        ("TRUCKS", "Trucks"),
                    ]
                }
                r.study(combined, crossings, groups)
        elif i != 855 or name == "X223":
            r.study(
                grid,
                walking if sum(sums(walking.values())) else {},
                day=d,
                suffix="-june" if name == "June5-01" else "",
            )
    r.finish(
        "Checked 12 movements against interval volumes and all printed column totals.",
        {
            760: "Four-day averages kept at original precision. No single-day count inferred.",
            855: "Other truck and van sheets can overlap. Excluded from map classes.",
            475: "Only three populated vehicle intervals. Empty template times omitted.",
        }.get(i, ""),
    )


def four_way(r, file, b):
    """Vendor export with four blocks of left, through, right and U-turn."""
    if r.sid == 1951:
        r.title = "Route 3/Fernie Ski Hill Rd"
    start = datetime.strptime(b["Totals"][1][1], "%m/%d/%Y").date()
    days = 4 if r.sid == 1951 else 1
    for j in range(days):
        d = (start + timedelta(days=j)).isoformat()
        part = {k: v[:14] + v[14 + 96 * j : 14 + 96 * (j + 1)] for k, v in b.items()}
        four_way_day(r, file, part, d, "" if not j else "-" + d)
    r.finish(
        "All 16 movements checked against light, medium and articulated vehicle sheets.",
        "U-turn columns kept separately from left, through and right turns."
        + (
            " Four days from February 12–15 per workbook, indexed February 16."
            if days == 4
            else ""
        ),
    )


def four_way_day(r, file, b, d, suffix):
    groups = {}
    full = {}
    for name, v in b.items():
        check(
            [clean(x) for x in v[12] if clean(x)]
            == ["Southbound", "Westbound", "Northbound", "Eastbound"],
            "Direction block",
        )
        data = {}
        for row in v[14:]:
            m = tm(row[0])
            check(m is not None and m not in data, "Movement time")
            data[m] = cells(row, range(1, 17))
        r.table(
            file,
            name,
            "15 min movement grid",
            [
                d + " " + s
                for d in "NESW"
                for s in ("left", "through", "right", "U-turn")
            ],
            [(clock(m), z) for m, z in data.items()],
            d,
        )
        if name == "Totals":
            full = data
        else:
            groups[name] = data
    check(
        len(full) == (96 if r.sid == 1951 else 33 if r.sid == 1912 else 35)
        and all(sums(v[m] for v in groups.values()) == z for m, z in full.items()),
        "Class counts",
    )

    def regular(rows):
        return {
            m: reorder([x for j, x in enumerate(rows[m]) if j % 4 != 3], "NESW")
            for m, z in full.items()
            if sum(z)
        }

    r.study(
        regular(full),
        classes={k: regular(z) for k, z in groups.items()},
        day=d,
        suffix=suffix,
    )


def route93(r, file, b):
    name = {
        977: "WILLS RD",
        978: "Juniper Heights",
        979: "EACRETT RD",
        986: "BENCH RD",
    }[r.sid]
    v = b[name]
    cols = [j for j, x in enumerate(v[2]) if clean(x)]
    data = []
    for row in v[3:-1]:
        m = tm(row[0])
        if m is None:
            continue
        data.append((clock(m + 720 if m < 420 else m), cells(row, cols)))
    check(
        len(data) == 28 and sums(z for _, z in data) == cells(v[-1], cols),
        "Truck columns",
    )
    r.table(file, name, "Truck-only count", [clean(v[2][c]) for c in cols], data, r.day)
    r.finish(
        "Truck column totals match the location sheet. Each matching site read once from the common four-site file.",
        "Truck-only observations excluded from combined vehicle maps.",
    )


def bench(r, file, b):
    groups = {}
    for name, v in b.items():
        data = {}
        for row in v[8:68]:
            m = tm(row[0])
            if m is None:
                continue
            if m < 420:
                m += 720
            data[m] = cells(row, range(1, 17))
        for j in range(8, 68, 5):
            check(
                sums(cells(row, range(1, 17)) for row in v[j : j + 4])
                == cells(v[j + 4], range(1, 17)),
                "Hourly subtotal",
            )
        check(
            [x * (2 if name == "Foods Access" else 1) for x in sums(data.values())]
            == cells(v[68], range(1, 17)),
            "Bench footer",
        )
        check(sorted(data) == list(range(420, 1140, 15)), "Bench time")
        r.table(
            file,
            name,
            "15 min approach counts",
            [
                d + " " + m
                for d in "NESW"
                for m in ("right", "through", "left", "pedestrian column")
            ],
            [(clock(m), z) for m, z in data.items()],
            r.day,
        )
        if name != "Foods Access":
            groups[name] = {
                m: reorder(
                    [z[j + k] for j in range(0, 16, 4) for k in (2, 1, 0)], "NESW"
                )
                for m, z in data.items()
            }
    r.study({m: sums(v[m] for v in groups.values()) for m in data}, classes=groups)
    r.finish(
        "Checked all 48 periods against hourly subtotals and the Bench Road totals.",
        "Separate Foods Access sheet excluded from Bench Road turns. Its footer doubles each column by including the hourly subtotals.",
    )


def golden(r, file, b):
    groups = {}
    for name in ("cars", "trucks"):
        v = b[name]
        data = {
            tm(row[0]): cells(row, range(1, 13))
            for row in v[10:32]
            if tm(row[0]) is not None
        }
        check(
            len(data) == 16 and sums(data.values()) == cells(v[32], range(1, 13)),
            "Golden totals",
        )
        groups[name] = {
            m: reorder([z[j + k] for j in range(0, 12, 3) for k in (2, 1, 0)], "ESWN")
            for m, z in data.items()
        }
    for d, start in (("2005-06-23", 900), ("2005-06-24", 450)):
        part = {
            k: {m: v[m] for m in range(start, start + 120, 15)}
            for k, v in groups.items()
        }
        for label, values in part.items():
            r.table(
                file,
                label,
                "15 min movements",
                movements("NSEW"),
                [(clock(m), z) for m, z in values.items()],
                d,
            )
        r.study(
            {m: sums(v[m] for v in part.values()) for m in part["cars"]},
            classes=part,
            day=d,
            suffix="" if start == 900 else "-fri",
        )
    r.finish(
        "Car and truck column totals checked. Thursday afternoon and Friday morning are separate counts."
    )


def offset(r, file, b):
    totals = []
    layout = None
    for name, v in list(b.items())[1:]:
        if "Class" in name:
            check(
                layout and len(totals) == 3, "Missing count sheets for class breakdown"
            )
            d, labels = layout
            rows = [(clean(row[0]), cells(row, range(2, 18))) for row in v[9:17]]
            check(
                sums(z for _, z in rows) == cells(v[17], range(2, 18)), "Class subtotal"
            )
            check(
                sums(totals)
                == cells(v[18], range(2, 18))
                == sums([cells(v[19], range(2, 18))] + [z for _, z in rows[1:]]),
                "Class reconciliation",
            )
            rows.append(("Passenger & Light Pickup", cells(v[19], range(2, 18))))
            r.table(
                file,
                name,
                "Full survey by class",
                [x for x in labels if not x.lower().endswith("total")],
                rows,
                d,
            )
            continue
        d = (
            datetime.strptime(
                re.search(r"\w+ \d+, 2008", clean(v[1][9]))[0], "%B %d, %Y"
            )
            .date()
            .isoformat()
        )
        labels = []
        tag = ""
        for j, x in enumerate(v[6][1:], 1):
            if not clean(x):
                continue
            if clean(x).lower() == "left":
                tag = clean(v[5][j]) or clean(v[4][j])
            if clean(x).lower() == "left in":
                tag = clean(v[4][j])
            check(tag, "Missing approach name")
            labels.append(tag + " " + clean(x))
        data = []
        for row in v[7:]:
            if clean(row[0]).lower() == "totals":
                break
            m = tm(row[0])
            if m is None:
                continue
            z = cells(row, range(1, len(labels) + 1))
            k = 0
            while k < len(labels):
                count = 4 if "left in" in labels[k].lower() else 3
                check(sum(z[k : k + count]) == z[k + count], "Approach total")
                k += count + 1
            if r.sid == 1389 and "even" in name:
                m += 720
            data.append((clock(m), z))
        if r.sid == 1389:
            check(
                layout is None or layout == (d, labels),
                "Inconsistent classification windows",
            )
            layout = d, labels
            totals.append(
                [
                    z
                    for k, z in zip(labels, sums(z for _, z in data))
                    if not k.lower().endswith("total")
                ]
            )
        check(
            sums(z for _, z in data) == cells(row, range(1, len(labels) + 1)),
            "Period totals",
        )
        r.table(file, name, "15 min from printed start time", labels, data, d)
    r.finish(
        "Approach and period totals checked. Dates and nonstandard start minutes retained from each sheet.",
        "Windows are not rounded onto the map time grid."
        + (
            " May 27, 2008 was a Tuesday despite the Monday label."
            if r.sid == 1388
            else (
                " Evening times interpreted as PM. Cyclists excluded from the combined motor count. Swan and Leadenhall are distinct approaches."
                if r.sid == 1389
                else ""
            )
        ),
    )


def route13(r, file, b):
    turns = {}
    walk = {}
    for name, v in b.items():
        data = {}
        for row in v[44:]:
            if clean(row[0]) == "Total":
                break
            m = tm(row[0])
            if m is None:
                continue
            z = cells(row, range(1, 18))
            check(sum(z[:12]) == z[12], "Volume")
            data[m] = z
            if "Sat" not in name:
                turns[m] = reorder(z, "SNEW")
                walk[m] = reorder(z[13:], "NSWE", 1)
        check(sums(data.values()) == cells(row, range(1, 18)), "Shift total")
        r.table(
            file,
            name,
            "15 min movements",
            movements("SNEW") + ["Total"] + [d + " crossing" for d in "NSWE"],
            [(clock(m), z) for m, z in data.items()],
            None if "Sat" in name else r.day,
        )
    r.study(turns, walk)
    r.finish(
        "Checked shift totals, turns and crossings.",
        "The Saturday tab gives a weekday date and is retained without a confirmed date.",
    )


def simple(r, file, b):
    if r.sid == 436:
        v = b["Sheet2"]
        check(
            len(v) == 27 and all(tm(row[1]) == 60 * j for j, row in enumerate(v[3:])),
            "Hourly labels",
        )
        r.table(
            file,
            "Sheet2",
            "Hourly vehicle counts",
            v[2][2:14],
            [(clock(60 * j), cells(row, range(2, 14))) for j, row in enumerate(v[3:])],
            r.day,
        )
        r.finish(
            "Checked all 24 hourly time labels and twelve movement columns.",
            "No independent printed total.",
        )
    elif r.sid == 976:
        v = b["Sheet1"]
        data = [
            (str(int(y)), [int(n)]) for y, n in zip(v[2], v[3]) if number(n) is not None
        ]
        check(
            [x for _, (x,) in data] == [7840, 8021, 7631, 7854, 8037, 8348, 9909],
            "Annual values",
        )
        r.table(file, "Sheet1", "Route 93 summary", ["Published value"], data)
        r.finish(
            "Seven populated year columns confirmed.",
            "The source does not specify the measure or units.",
        )
    else:
        for name, v in b.items():
            if not v:
                continue
            labels = [clean(x) for x in v[6] if clean(x)]
            data = [(clean(row[0]), cells(row, range(1, 7))) for row in v[8:]]
            check(
                len(data) == 12
                and all(
                    a.split(" - ")[1] == c.split(" - ")[0]
                    for (a, _), (c, _) in itertools.pairwise(data)
                )
                and tm(data[-1][0].split(" - ")[1]) - tm(data[0][0]) == 180,
                "Minto times",
            )
            r.table(file, name, "Interval volumes", labels, data, day(v[1][1], 0))
        r.finish(
            "Checked two dated three-hour windows with six channels each.",
            "The March 31 07:25 boundary splits two intervals into 10 and 20 minutes. No independent printed total.",
        )


SPECIAL.update(
    {
        436: simple,
        475: old_turns,
        649: route13,
        745: old_turns,
        760: old_turns,
        855: old_turns,
        860: old_turns,
        881: old_turns,
        974: golden,
        976: simple,
        977: route93,
        978: route93,
        979: route93,
        986: route93,
        1212: bench,
        1324: offset,
        1387: offset,
        1388: offset,
        1389: offset,
        1475: simple,
        1912: four_way,
        1913: four_way,
        1951: four_way,
    }
)
