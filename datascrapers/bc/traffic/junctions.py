"""Import reviewed aerial measurements separately from survey worksheet labels."""

import json
import math
import re
from sources import ROOT

CITY = "https://gishub.princegeorge.ca/image/rest/services/Basemaps/Ortho"
COMPASS = "NESW"


def worksheet_roads(sheet):
    """Only accept explicit shapes with the matching number of named slots.

    Sheet columns are often N,S,W,E. An empty cell alone says nothing about
    the presence of a road. Null here means an explicitly absent tee arm.
    """
    kind = ""
    directions = {
        "NORTH APPROACH": "N",
        "SOUTH APPROACH": "S",
        "EAST APPROACH": "E",
        "WEST APPROACH": "W",
    }
    previous = []
    for j in range(min(80, sheet.nrows)):
        row = [" ".join(str(cell or "").split()) for cell in sheet.row_values(j)]
        for i, v in enumerate(row):
            if v.lower().rstrip(":") == "intersection type":
                kind = next((c.lower() for c in row[i + 1 :] if c), "")
        cols = {
            directions[v.upper()]: i
            for i, v in enumerate(row)
            if v.upper() in directions
        }
        if len(cols) == 4 and previous and previous[0].lower() == "time":
            labels = {
                d: previous[i] or None for d, i in cols.items() if i < len(previous)
            }
            if len(labels) != 4 or any(
                n and (len(n) > 75 or not any(c.isalnum() for c in n))
                for n in labels.values()
            ):
                return {}
            if kind in ("four approach intersection", "4-leg") and all(labels.values()):
                return labels
            match = re.fullmatch(
                r"(?:three approach intersection - |3-leg )(north|east|south|west) (?:tee|approach)",
                kind,
            )
            if match:
                absent = COMPASS[(COMPASS.index(match[1][0].upper()) + 2) % 4]
                if [d for d in labels if not labels[d]] == [absent]:
                    return labels
            return {}
        previous = row
    return {}


def import_junctions(db):
    catalog = json.loads((ROOT / "junctions.json").read_text())
    studies = {
        sid: (day, x, y)
        for sid, day, x, y in db.execute("SELECT id,day,lon,lat FROM studies")
    }
    for key, layout in catalog["layouts"].items():
        x, y = layout["center"]
        legs = layout["legs"]
        ring = layout.get("radius")
        kind = "roundabout" if ring else "three-way" if len(legs) == 3 else "four-way"
        gaps = [
            (b["bearing"] - a["bearing"]) % 360
            for a, b in zip(legs, legs[1:] + legs[:1])
        ]
        if len(legs) not in (3, 4) or sum(gaps) != 360:
            raise ValueError(f"Check clockwise bearings for layout {key}")
        skew = not ring and any(min(abs(g - 90), abs(g - 180)) >= 15 for g in gaps)
        db.execute(
            "INSERT INTO junction_layouts VALUES(?,?,?,?,?,?,?)",
            (key, x, y, kind, skew, ring, layout.get("note")),
        )
        for year in layout["aerials"]:
            src = f"pg-ortho-{year}"
            db.execute(
                "INSERT OR IGNORE INTO sources VALUES(?,?,?)",
                (
                    src,
                    f"{CITY}{year}/MapServer",
                    f"City of Prince George {year} aerial photography. Approximate road axes interpreted for PGMaps.",
                ),
            )
            db.execute("INSERT INTO junction_evidence VALUES(?,?,?)", (key, year, src))
        for i, leg in enumerate(legs):
            db.execute(
                "INSERT INTO junction_legs VALUES(?,?,?,?,?,?,?,?)",
                (
                    key,
                    i,
                    leg["street"],
                    leg["bearing"],
                    *leg.get("crossing", [None] * 4),
                ),
            )
        for sid, (day, labels) in layout["surveys"].items():
            actual, u, v = studies[sid]
            distance = 111320 * math.hypot((x - u) * math.cos(math.radians(y)), y - v)
            if (
                actual != day
                or distance > 40
                or len(labels) != len(legs)
                or len(set(labels)) != len(legs)
                or not set(labels) <= set(COMPASS)
                or labels not in ("".join(d for d in COMPASS if d in labels) * 2)
                or not min(layout["aerials"]) <= int(day[:4]) <= max(layout["aerials"])
            ):
                raise ValueError(f"Check survey {sid} against layout {key}")
            db.execute(
                "INSERT INTO study_layouts VALUES(?,?,?,?,NULL)",
                (sid, day, key, labels),
            )
    for key, layout in catalog["layouts"].items():
        if change := layout.get("change"):
            src = f"junction-{key}-{change['year']}"
            db.execute(
                "INSERT INTO sources VALUES(?,?,?)",
                (src, change["source"], change["description"]),
            )
            db.execute(
                "INSERT INTO junction_changes VALUES(?,?,?,?,?)",
                (key, change["after"], change["year"], change["description"], src),
            )
    for sid, reason in catalog["unverified"].items():
        db.execute(
            "INSERT INTO study_layouts VALUES(?,?,NULL,NULL,?)",
            (sid, studies[sid][0], reason),
        )
