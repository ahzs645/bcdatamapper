"""Read original count grids, excluding repeated peak tables and diagrams."""

import re
import subprocess
from collections import defaultdict
from datetime import datetime

from review import check, minutes, movements, reorder, sums
from series import minute

LANGLEY = {
    472: [2],
    473: [0],
    732: [1, 3],
    733: [4],
    734: [5],
    735: [6],
    736: [0],
    737: [1, 3],
    738: [4],
    739: [5],
    740: [6],
    741: [2],
}
PDFS = {
    *LANGLEY,
    817,
    1141,
    1489,
    1749,
    1750,
    *range(1921, 1927),
    1931,
    1932,
    1933,
    *range(1941, 1946),
}


def langley(r, file, pages):
    i = r.sid
    n = 1 if i == 1141 else len(pages) // 7
    selected = (
        [pages[1]]
        if i == 1141
        else [pages[k * n + j] for k in LANGLEY[i] for j in range(n)]
    )
    day = r.day if i != 1141 else "2006-07-17"
    for j, p in enumerate(selected):
        check(
            "NORTH Approach SOUTH Approach WEST Approach EAST Approach" in p,
            "Approach order",
        )
        if i != 1141:
            check(
                datetime.fromisoformat(day).strftime("%-d %B %Y") in p, "Langley date"
            )
        # Blank columns in the corridor grids denote movements absent
        # from the junction. Keep their positions in the 12-movement grid.
        selected_site = 0 if i == 1141 else LANGLEY[i][j // n]
        indices = {
            1: [*range(9), *range(12, 17)],
            2: [1, 4, 6, 8, 9, 11, 12],
            3: [*range(6), *range(9, 17)],
            4: [0, 1, 4, 5, 9, 11, *range(12, 17)],
            6: [*range(7), *range(8, 17)],
        }.get(selected_site, range(17))

        def expand(values, indices=indices):
            result = [0] * 17
            for col, value in zip(indices, values, strict=True):
                result[col] = value
            return result

        rows = {}
        current = []
        for line in p.splitlines():
            f = line.split()
            if re.match(r"^\d+:\d\d ", line):
                counts = [int(v) for v in f[1:] if v.isdigit()]
                if i == 1141 and len(counts) == 13:
                    counts += [0] * 4
                counts = expand(counts)
                check(sum(counts[:12]) == counts[12], "Movement total")
                current.append(counts)
                rows[f[0]] = counts
            if line.startswith("Total ") and current:
                check(sums(current) == expand(map(int, f[1:])), "Printed totals differ")
                current = []
        check(not current and rows, "Incomplete PDF page")
        page = 2 if i == 1141 else LANGLEY[i][j // n] * n + j % n + 1
        r.table(
            file,
            f"Page {page}",
            "15 min turns and crossings"
            + (
                " (88 Ave W)"
                if i in (732, 737) and j < n
                else " (88 Ave E)" if i in (732, 737) else ""
            ),
            movements("NSWE") + ["Total"] + [d + " crossing" for d in "NSWE"],
            rows.items(),
            day,
        )
        if j % n == 0:
            allrows = {}
        check(not allrows.keys() & rows.keys(), "Repeated period")
        allrows.update(rows)
        if j % n == n - 1 and i not in (732, 737):
            turns = {minutes(m): reorder(v, "NSWE") for m, v in allrows.items()}
            ped = {minutes(m): reorder(v[13:], "NSWE", 1) for m, v in allrows.items()}
            r.study(turns, ped if sum(sums(ped.values())) else {}, day=day)
    r.finish(
        "Printed turn and crossing totals checked for each period.",
        (
            "Separate west and east signals share the 88 Avenue index point. Both are kept off the map."
            if i in (732, 737)
            else (
                "Page 2 dates the survey July 17, two days before the index."
                if i == 1141
                else "Only the matching intersection from the shared corridor report is used."
            )
        ),
    )


def gordon(r, file, pages):
    shifts = defaultdict(dict)
    for j, p in enumerate(pages, 1):
        date = (
            datetime.strptime(
                re.search(r"Date of Count: (\w+ \d+, \d+)", p)[1], "%B %d, %Y"
            )
            .date()
            .isoformat()
        )
        data = {}
        for line in p.splitlines():
            if not re.match(r"^\d+:\d+ \d+:\d+ ", line):
                continue
            a, b, *f = line.replace(",", "").split()
            if len(f) < 13 or minutes(b) - minutes(a) != 15:
                continue
            v = list(map(int, f[:13]))
            check(sum(v[:12]) == v[12], "Gordon row sum")
            data[a] = v
            shifts[date][minutes(a)] = reorder(v, "NSWE")
        r.table(
            file,
            f"Page {j}",
            "15 min turns",
            movements("NSWE") + ["Total"],
            data.items(),
            date,
        )
    for d, rows in shifts.items():
        r.study(rows, day=d, suffix="" if d == r.day else "-sat")
    r.finish(
        "Each quarter-hour matches the printed vehicle total. Saturday and Tuesday are separate surveys."
    )


def kelowna(r, file, pages):
    data = {}
    for j, leg in enumerate("NESW", 5):
        p = pages[j]
        prev = [0] * 10
        rows = {}
        for line in p.splitlines():
            if not re.match(r"^\d+:\d+:00 ", line):
                continue
            clock, *nums = line.split()
            v = list(map(int, nums))
            check(
                len(v) == 20 and [a + b for a, b in zip(prev, v[1::2])] == v[::2],
                "Cumulative count differs",
            )
            prev = v[::2]
            rows[clock[:-3]] = v[1::2]
        check(
            len(rows) == 24
            and (
                "- "
                + {"N": "North", "S": "South", "W": "West", "E": "East"}[leg]
                + " Approach"
            )
            in p,
            "Count window",
        )
        data[leg] = rows
        r.table(
            file,
            f"Page {j+1}",
            leg + " approach 15 min increments",
            movements(["Car", "Truck", "Bicycle"]) + ["Crossings"],
            rows.items(),
            r.day,
        )
    cars, trucks, bikes, peds, turns = {}, {}, {}, {}, {}
    for t in data["N"]:
        m = minutes(t)
        for k, v in enumerate((cars, trucks, bikes, peds)):
            v[m] = [x for l in "NSEW" for x in data[l][t][k * 3 : k * 3 + 3]]
        turns[m] = sums([cars[m], trucks[m]])
    r.study(turns, peds, {"Cars": cars, "Trucks": trucks}, bikes)
    r.finish(
        "Every 15-minute increment checked against cumulative counts on all four approaches. Bicycles counted separately."
    )


def directional(r, file, text):
    for direction, body in re.findall(
        r"Direction \((\w+)\)(.*?\nTotal [0-9 ]+)", text, re.DOTALL
    ):
        data = {}
        for l in body.splitlines():
            f = l.split()
            if re.match(r"^\d+/\d+/\d+ ", l):
                d = datetime.strptime(f.pop(0), "%m/%d/%Y").date().isoformat()
            if len(f) == 6 and f[1] in ("AM", "PM"):
                vals = list(map(int, f[2:]))
                check(sum(vals[:3]) == vals[3], "Class sum")
                key = (
                    d
                    + " "
                    + datetime.strptime(" ".join(f[:2]), "%I:%M %p").strftime("%H:%M")
                )
                check(key not in data, "Repeated time")
                data[key] = vals
        check(
            sums(data.values()) == list(map(int, body.splitlines()[-1].split()[1:])),
            "Class footer",
        )
        r.table(
            file,
            direction,
            "15 min classification",
            ["Car", "Medium", "Heavy", "Total"],
            data.items(),
        )
    r.finish("Class sums checked against each 15-minute volume and direction total.")


def peak(r, file, text):
    first, tail = text.split("Grand Total ", 1)
    date = re.search(r"Start Date: (\d+/\d+/\d+)", first)[1].replace("/", "-")
    dirs = re.findall(r"(South|North|West|East)bound", first)
    legs = [{"South": "N", "West": "E", "North": "S", "East": "W"}[d] for d in dirs]
    heading = next(l for l in first.splitlines() if "U-Turn" in l)
    names = re.findall(r"Left|Thru|Right|U-Turn|Peds", heading)
    width = len(names) // len(legs)
    groups = [names[k : k + width] for k in range(0, len(names), width)]
    check(len(groups) == len(legs) and len(set(legs)) == len(legs), "PDF header")
    labels = [
        leg + " " + x for leg, group in zip(legs, groups) for x in group + ["Total"]
    ] + ["Intersection"]
    raw = {}
    turns = {}
    ped = {}
    for line in first.splitlines():
        if not re.match(r"^\d+:\d\d [AP]M ", line):
            continue
        clock, ap, *values = line.split()
        m = minute(clock, ap)
        v = list(map(int, values))
        check(
            len(v) == len(labels) and sum(v[width : -1 : width + 1]) == v[-1],
            "Intersection total",
        )
        if not any(v):
            continue
        row = [0] * 12
        cross = [0] * 4
        for k, (leg, g) in enumerate(zip(legs, groups)):
            block = v[k * (width + 1) : (k + 1) * (width + 1)]
            d = dict(zip(g, block[:-1]))
            check(sum(d.values()) - d.get("Peds", 0) == block[-1], "Approach total")
            idx = "NSEW".index(leg)
            row[3 * idx : 3 * idx + 3] = [
                d.get(x, 0) for x in ("Left", "Thru", "Right")
            ]
            cross[idx] = d.get("Peds", 0)
        check(m not in turns, "Duplicate interval")
        turns[m] = row
        ped[m] = cross
        raw[clock + " " + ap] = v
    total = list(map(int, tail.splitlines()[0].split()))
    check(sums(raw.values()) == total, "Grand total")
    classes = {}
    for label in ("Lights", "Mediums", "Articulated Trucks"):
        nums = re.search(r"^" + label + r" ([0-9 -]+)$", tail, re.MULTILINE)[1]
        classes[label] = [None if x == "-" else int(x) for x in nums.split()]
    gaps = {
        key: a - b
        for key, a, b in zip(labels, total, sums(classes.values()), strict=True)
        if a != b and not key.endswith(" Peds")
    }
    check(
        gaps
        == (
            {"N Thru": 1, "N Total": 1, "S Thru": 1, "S Total": 1, "Intersection": 2}
            if r.sid == 1944
            else {}
        ),
        "Full class totals",
    )
    r.table(
        file,
        "Turning Movement Data",
        "15 min counts including U-turns",
        labels,
        raw.items(),
        date,
    )
    r.table(file, "Grand Total", "Full survey by class", labels, classes.items(), date)
    extra = total[-1] - sum(sums(turns.values()))
    # The recorder occasionally kept counting for a few seconds at shift end.
    boundaries = {540, 1080} if r.sid >= 1941 else {600, 780, 1080}
    partial = boundaries & turns.keys()
    for m in partial:
        check(sum(turns.pop(m)) + sum(ped.pop(m)) <= 3, "Unexpected boundary volume")
    check(len(turns) == (20 if r.sid >= 1941 else 32), "Missing shift intervals")
    r.study(turns, ped if sum(sums(ped.values())) else {}, day=date)
    r.finish(
        "Approach, intersection, class and grand totals checked. Full-period classes are separate from the intervals.",
        ("Brief counts at shift boundaries are kept off the map. " if partial else "")
        + (
            f"{extra} U-turns appear only in the original report tables. "
            if extra
            else ""
        )
        + ("Two through movements have no assigned class." if gaps else ""),
    )


def parse_pdf(r):
    ((file, data),) = [
        pair
        for pair in r.files()
        if pair[1].startswith(b"%PDF") and not pair[0].lower().endswith("_a.pdf")
    ]
    text = subprocess.check_output(
        ["pdftotext", "-layout", "-", "-"], input=data
    ).decode()
    pages = [
        "\n".join(" ".join(l.split()) for l in page.splitlines())
        for page in text.split("\f")
        if page.strip()
    ]
    if r.sid in LANGLEY or r.sid == 1141:
        langley(r, file, pages)
    elif r.sid == 817:
        gordon(r, file, pages)
    elif r.sid == 1489:
        kelowna(r, file, pages)
    elif r.sid in (1749, 1750):
        directional(r, file, "\n".join(pages))
    else:
        peak(r, file, "\n".join(pages))
