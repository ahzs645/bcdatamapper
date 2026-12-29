"""Reconcile the 26 regional Ministry workbooks against their printed summaries."""

from io import StringIO

import xlrd

from turns import counts, key, table


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def footer(sheet):
    (row,) = [
        sheet.row_values(i)
        for i in range(sheet.nrows)
        if key(sheet.cell_value(i, 0)) == "total"
    ]
    return row


def sums(rows):
    return [sum(column) for column in zip(*rows.values())]


def check_volume(sheet, rows):
    reported = footer(sheet)
    values = sums(rows) or [0] * 12
    check(
        values == reported[1:13] and sum(values) == reported[13],
        f"Unexpected movement totals on {sheet.name}",
    )


def reconcile_houston(classes, raw, summary):
    # The combined sheet jumps from 13:45 to 15:00. At 15:00 it uses
    # the 14:00 heavy trucks alongside the correct cars and light vehicles.
    cars, light, heavy = classes
    missing = range(840, 900, 15)
    check(
        len(summary) == 32
        and sum(sums(summary)) == 4655
        and [sum(sums(group)) for group in classes] == [4749, 280, 371]
        and set(raw) - set(summary) == set(missing)
        and [sum(raw[m]) for m in missing] == [185, 186, 178, 182]
        and summary[900] == [sum(v) for v in zip(cars[900], light[900], heavy[840])]
        and [
            (i, a, b) for i, (a, b) in enumerate(zip(summary[900], raw[900])) if a != b
        ]
        == [(3, 5, 6), (10, 51, 64)],
        "Unexpected Houston discrepancy",
    )
    summary.update({m: raw[m] for m in (*missing, 900)})


def vehicles(book, total, number, day):
    middle = "RV'S" if day.year in (2001, 2003) else "LT+Bus+RV"
    classes = []
    for name in ("CARS", middle, "HEAVY TRUCKS"):
        sheet = book.sheet_by_name(name)
        rows = table(sheet)
        if number == 100130:
            check(not any(map(sum, rows.values())), "Expected pedestrian survey")
            continue
        check(
            xlrd.xldate_as_datetime(sheet.cell_value(4, 1), book.datemode).date()
            == day,
            f"Date on {name}",
        )
        check(
            bool(rows) != (name == middle and number in (100042, 100084)),
            f"Unexpected coverage on {name}",
        )
        classes.append(rows)
        printed = rows
        if number == 100085 and name != "HEAVY TRUCKS":
            # These two class footers also exclude the extra hour.
            printed = {m: v for m, v in rows.items() if not 840 <= m < 900}
        check_volume(sheet, printed)

    summary = {m: v for m, v in table(total).items() if sum(v)}
    check_volume(total, summary)
    raw, detail = {}, {}
    for m in sorted(set().union(*classes)):
        moves = [sum(v) for v in zip(*(group.get(m, [0] * 12) for group in classes))]
        if sum(moves):
            raw[m] = moves
            detail[m] = [
                n
                for group in classes
                for n in (group.get(m, [0] * 12) if group else [""] * 12)
            ]
    if number == 100085:
        reconcile_houston(classes, raw, summary)
    check(summary == raw, "Class movements differ from TOTAL")
    return detail


def clock(value):
    h, m = map(int, value.split(":"))
    check(0 <= h <= 24 and m in (0, 15, 30, 45), "Invalid interval")
    return h * 60 + m


def crossings(sheet, total, number, vehicle_minutes):
    # Beaver Road reports three age groups per approach.
    width = 3 if number == 100042 else 1
    check(
        [key(sheet.cell_value(7, 1 + i * width)) for i in range(4)]
        == [d + "approach" for d in ("north", "south", "east", "west")],
        "Unexpected PED order",
    )
    legs = {}
    for i in range(9, sheet.nrows):
        row = sheet.row_values(i)
        label = str(row[0])
        if ":" not in label:
            continue
        if number == 100130:
            label = label.replace("15 ;15", "15:15")
        start, end = map(clock, label.split("-"))
        check(start not in legs and end - start == 15, f"Invalid PED time {label}")
        cells = counts(row, range(1, 1 + 4 * width))
        legs[start] = [sum(cells[j : j + width]) for j in range(0, len(cells), width)]
        # Two inserted rows at Burns Lake have the leg counts but no subtotal.
        expected = "" if number == 100130 and start in (885, 900) else sum(cells)
        check(row[1 + 4 * width] == expected, f"PED subtotal at {label}")
    reported = footer(sheet)
    check(
        sums(legs)
        == [sum(reported[j : j + width]) for j in range(1, 1 + 4 * width, width)]
        and sum(sums(legs)) == reported[1 + 4 * width],
        "PED totals differ",
    )
    copied = {}
    table(total, pedestrians=copied)
    check(
        (not copied and number == 100084 and not footer(total)[16:20])
        or sums(copied) == footer(total)[16:20],
        "Pedestrian totals differ on TOTAL",
    )
    source = {m: v for m, v in legs.items() if sum(v)}
    summary = {m: v for m, v in copied.items() if sum(v)}
    if number == 100130:
        # Burns Lake copies 14:30 to 15:00, skipping 14:45 and 15:00.
        check(
            sums(source) == [21, 218, 140, 10]
            and sums(summary) == [19, 193, 137, 10]
            and [sum(source[m]) for m in (870, 885, 900, 915)] == [8, 2, 28, 119]
            and summary[900] == source[870]
            and set(source) - set(summary) == {870, 885},
            "Unexpected Burns Lake discrepancy",
        )
        summary.update({m: source[m] for m in (870, 885, 900)})
    check(summary == source, "Crossings differ from TOTAL")
    if not source:
        return {}
    return {m: v for m, v in legs.items() if sum(v) or m in vehicle_minutes}


def extract_rows(data, sid, number, day):
    book = xlrd.open_workbook(file_contents=data, logfile=StringIO())
    total = book.sheet_by_name("TOTAL")
    (ped,) = [s for s in book.sheets() if key(s.name) == "ped"]
    check(
        xlrd.xldate_as_datetime(ped.cell_value(4, 1), book.datemode).date() == day,
        "Date on PED",
    )
    if number != 100130:
        check(
            xlrd.xldate_as_datetime(total.cell_value(4, 1), book.datemode).date()
            == day,
            "Date on TOTAL",
        )
    detail = vehicles(book, total, number, day)
    walking = crossings(ped, total, number, detail)
    for m in sorted(detail.keys() | walking.keys()):
        yield [
            sid,
            number,
            day.isoformat(),
            m,
            *detail.get(m, [""] * 36),
            *walking.get(m, [""] * 4),
        ]
