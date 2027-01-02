"""Pin input editions and isolate the cartographic marks needed by extract.py."""

import gzip
import hashlib
import json
import subprocess
from pathlib import Path
from urllib.request import urlopen

import pymupdf

ROOT = Path(__file__).resolve().parent
SOURCES = json.loads((ROOT / "sources.json").read_text())
OUTLINES = {
    2: ("343434", 4.03),
    3: ("e60000", 1.92),
    4: ("a80000", 3.12),
    6: ("ffff00", 5.04),
    7: ("ffff00", 5.04),
    8: ("a80000", 1.92),
    23: ("005ce6", 2.88),
    24: ("ff00c5", 2.16),
    26: ("ff00c5", 1.92),
    27: ("c500ff", 3),
}
ROADS = {12: 10.08, 14: 2.4, 15: 2.4, 17: 2.4, 20: 3.12, 21: 3, 22: 3, 26: 6}
FILLS = {5, 13, 14, 15, 16, 18, 20, 21, 22}


def rgb(c):
    return "".join("%02x" % round(v * 255) for v in c[:3]) if c else "-"


def scan(sheet, maps, work, download=False):
    i = sheet["id"]
    path = maps / f"{i-1:02}.pdf"
    if not path.exists() and download:
        with urlopen(sheet["url"], timeout=120) as response:
            path.write_bytes(response.read())
    if hashlib.sha256(path.read_bytes()).hexdigest() != sheet["sha256"]:
        raise ValueError(
            f"Sheet {i} changed. Review the legend, labels and registration before repinning."
        )
    cache = work / f"{sheet['sha256']}.json.gz"
    if cache.exists():
        with gzip.open(cache) as file:
            return json.load(file)
    meta = json.loads(subprocess.check_output(["gdalinfo", "-json", str(path)]))
    data = {
        "meta": {k: meta.get(k) for k in ("geoTransform", "size", "coordinateSystem")},
        "marks": [],
    }
    with pymupdf.open(path) as doc:
        p = doc[0]
        data["size"] = list(p.rect)[2:]
        if meta.get("geoTransform") and (i in OUTLINES or i in ROADS or i in FILLS):
            for r in p.get_cdrawings():
                w = round(r.get("width") or 0, 2)
                stroke, fill = rgb(r.get("color")), rgb(r.get("fill"))
                if (
                    (stroke, w) == OUTLINES.get(i)
                    or w == ROADS.get(i)
                    or (
                        i in FILLS
                        and fill != "-"
                        and max(
                            r["rect"][2] - r["rect"][0], r["rect"][3] - r["rect"][1]
                        )
                        > 15
                        and fill not in ("ffffff", "000000")
                    )
                ):
                    data["marks"].append(
                        [
                            stroke,
                            w,
                            fill,
                            r.get("layer"),
                            r["rect"],
                            r.get("closePath"),
                            r["items"],
                        ]
                    )
    pymupdf.TOOLS.store_shrink(100)
    with gzip.open(cache, "wt", compresslevel=2) as file:
        json.dump(data, file)
    return data
