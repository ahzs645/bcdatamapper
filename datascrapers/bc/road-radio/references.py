"""Keep OSM points and project comparisons independent of the PDF geometries."""

import argparse
import csv
import json
import re
from decimal import Decimal
from io import StringIO
from pathlib import Path
from urllib.request import urlopen
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parent
INPUTS = [
    [
        "quimby5/KootenayLake_FSR_kms",
        "b422420e78f33fc4c1a87cdd79386c5400384742",
        "KL_FSR_kms.gpx",
    ],
    ["FerriteFW/data", "08254880720b2c8918ce0f1174882feb6343d68d", "fixed/src/CA.json"],
    [
        "spudsurvival/spud",
        "a5a20d1e4ef5fab4e9156b75ff185db17148d13c",
        "spud-knowledge/AB_BC_Road_Channels_CHIRP.csv",
    ],
    [
        "TobGrab/repeater-map",
        "1bd87f53c362434f71f455fbc94f3381a5424bbf",
        "app/src/main/java/ca/grabmann/repeatermap/rr/RrChannels.kt",
    ],
    [
        "ahzs645/PofBC",
        "31eabff79901f72a5888332ef7f20f64f48baf77",
        "research/road-signs/forest-roads/BC-Forest-Sign-Register.csv",
    ],
]


def code(name):
    kind, n = re.fullmatch(r"(RR|LD)-?(\d+)", name).groups()
    return f"{kind}-{int(n):02}" if kind == "RR" else f"LD-{int(n)}"


def compare(expected, pairs):
    records = {}
    for name, value in pairs:
        key = code(name)
        if key in records or key not in expected:
            raise ValueError("Unknown or duplicate frequency " + key)
        records[key] = Decimal(str(value))
    mismatch = [k for k, v in records.items() if v != Decimal(expected[k])]
    if mismatch:
        raise ValueError(f"Review channel differences {mismatch}")
    return dict(matched=len(records), missing=sorted(expected.keys() - records.keys()))


def markers(gpx):
    result = {}
    for row in ElementTree.fromstring(gpx).findall("{*}wpt"):
        lng, lat = float(row.attrib["lon"]), float(row.attrib["lat"])
        name = row.findtext("{*}name", "")
        if not (
            -140 < lng < -113
            and 47 < lat < 61
            and (not name or re.fullmatch(r"\d+(\.\d+)?", name))
        ):
            raise ValueError("Check waypoint")
        point = [lng, lat]
        result[(lng, lat, name)] = dict(point=point, km=name)
    return list(result.values())


def build(catalogue, work):
    sources, texts = [], []
    for i, (repo, ref, path) in enumerate(INPUTS):
        sources.append("https://github.com/" + repo + "/blob/" + ref + "/" + path)
        file = work / f"ref{i}"
        if not file.exists():
            with urlopen(
                f"https://raw.githubusercontent.com/{repo}/{ref}/{path}", timeout=60
            ) as response:
                file.write_bytes(response.read())
        texts.append(file.read_text())
    points = markers(texts[0])
    expected = {r["code"]: r["mhz"] for r in catalogue["channels"]}
    ferrite = next(
        r for r in json.loads(texts[1])["sets"] if r["id"] == "ca-bc-resource-road"
    )
    spud = csv.DictReader(StringIO(texts[2]))
    arrays = re.findall(r"private val (RR|LD) = doubleArrayOf\(([^)]+)\)", texts[3])
    checks = {
        "FerriteFW": compare(
            expected, ((r["name"], r["rx"]) for r in ferrite["frequencies"])
        ),
        "SPUD": compare(
            expected,
            (
                (r["Name"], r["Frequency"])
                for r in spud
                if re.fullmatch(r"(RR|LD)\d+", r["Name"])
            ),
        ),
        "TobGrab": compare(
            expected,
            (
                (k + str(i), v)
                for k, raw in arrays
                for i, v in enumerate(raw.strip().strip(",").split(","), 1)
            ),
        ),
    }
    if [r["matched"] for r in checks.values()] != [49, 49, 40] or len(points) != 138:
        raise ValueError("Unexpected project coverage")
    signs = [
        dict(
            id=r["Part ID"],
            road=r["Study"],
            panel=r["Panel"],
            location=r["Location"],
            date=r["Record date"],
            basis=r["Meaning of date"],
            form=r["Comparison"],
        )
        for r in csv.DictReader(StringIO(texts[4]))
        if r["Part ID"] != "managed-forest/information"
    ]
    result = dict(signs=signs, checks=checks, sources=sources)
    osm = dict(
        points=points,
        source=sources[0],
        credit="© OpenStreetMap contributors",
        licence="https://www.openstreetmap.org/copyright",
    )
    (ROOT / "output").mkdir(exist_ok=True)
    for name, obj in [("kilometres", osm), ("references", result)]:
        (ROOT / "output" / (name + ".json")).write_text(
            json.dumps(obj, indent=2, ensure_ascii=False) + "\n"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--catalogue", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    args = parser.parse_args()
    args.work.mkdir(parents=True, exist_ok=True)
    build(json.loads(args.catalogue.read_text()), args.work)
