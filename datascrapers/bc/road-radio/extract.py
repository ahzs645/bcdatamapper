"""BC resource road atlas. Emit private, review-only geometry separately from public inventory."""

import argparse
import gzip
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import shapely as sh
from PIL import Image, ImageDraw
from pyproj import Transformer
from shapely.geometry import LineString, Point, mapping
from shapely.ops import polygonize
from skimage.morphology import skeletonize

from raster import RASTER, patches
from scan import OUTLINES, ROADS, ROOT, SOURCES, scan

# Page points and legend order for these exact editions only.
ROAD_KEYS = {
    12: (2843.3, range(1, 36)),
    13: (1889.7, range(1, 36)),
    14: (2602.6, [1, 9, 15, 16, 17, 21, 24, 26, 27, 28, 29, 31, 32, 34]),
    15: (2602.6, [1, 9, 11, 14, 15, 16, 17, 21, 24, 26, 27, 28, 29, 31, 32, 34]),
}
QUESNEL_ZONES = set(
    "0084a8 ffd37f 895a44 e8beff ffbebe d3ffbe ffffbe d7c29e e1e1e1".split()
)
QUESNEL_ROADS = set(
    "e69800 ffff00 70a800 a900e6 e60000 b2b2b2 4ce600 ff00c5 828282 00ffc5".split()
)
LABEL_STROKES = {20: "4c7300", 21: "267300", 22: "267300"}
GAPS = {
    1: "No embedded transformation. PDF review required.",
    16: "Road text over coloured areas. No verified area key.",
    19: "One area label does not establish an extent.",
    25: "No embedded transformation. PDF review required.",
    27: "Proposal only.",
}


def paths(mark, filled=False):
    # Preserve moves between subpaths. Never connect separated cartographic lines.
    seq = []
    for item in mark[6]:
        if item[0] not in ("l", "c"):
            continue
        if seq and seq[-1] != item[1]:
            yield LineString(seq + ([seq[0]] if filled else []))
            seq = []
        if not seq:
            seq.append(item[1])
        if item[0] == "c":
            p, a, b, q = np.asarray(item[1:])
            for t in (0.25, 0.5, 0.75):
                seq.append(
                    (
                        (1 - t) ** 3 * p
                        + 3 * (1 - t) ** 2 * t * a
                        + 3 * (1 - t) * t * t * b
                        + t**3 * q
                    ).tolist()
                )
        seq.append(item[-1])
    if seq:
        yield LineString(seq + ([seq[0]] if filled or mark[5] else []))


def centerlines(mark):
    """Trace buffered road ink only. Preserve junctions, discard short spurs."""
    x, y, u, v = mark[4]
    if (u - x) * (v - y) > 1400000:
        return
    canvas = Image.new("1", (int(2 * (u - x)) + 6, int(2 * (v - y)) + 6))
    for line in paths(mark, True):
        ImageDraw.Draw(canvas).polygon(
            [(2 * (a - x) + 2, 2 * (b - y) + 2) for a, b in line.coords], 1
        )
    mask = skeletonize(np.asarray(canvas.convert("L")) > 0)
    edges = []
    for dx, dy in [(1, 0), (0, 1), (1, 1), (-1, 1)]:
        ok = mask & np.roll(mask, (-dy, -dx), axis=(0, 1))
        if dx and dy:
            ok &= ~(np.roll(mask, -dx, 1) | np.roll(mask, -dy, 0))
        yy, xx = np.where(ok)
        start = np.column_stack((x + (xx - 2) / 2, y + (yy - 2) / 2))
        edges.extend(
            sh.linestrings(np.stack([start, start + [dx / 2, dy / 2]], axis=1))
        )
    if not edges:
        return
    for line in sh.get_parts(sh.line_merge(sh.multilinestrings(edges))):
        if line.length > 30:
            yield line.simplify(0.6)


def road_palette(i, marks):
    if i not in ROAD_KEYS:
        return {}
    x, codes = ROAD_KEYS[i]
    swatches = sorted(
        (r[1], f if i == 13 else s)
        for s, w, f, _, r, *_ in marks
        if abs(x - r[0]) < 1 and (i == 13 or w == ROADS[i])
    )
    key = defaultdict(set)
    for (_, color), number in zip(swatches, codes, strict=True):
        key[color].add(f"RR-{number:02}")
    return key


def road_lines(i, marks):
    palette = road_palette(i, marks)
    for mark in marks:
        s, w, f, layer, rect, *_ = mark
        if i == 13 and layer == "Road Channels":
            for line in centerlines(mark):
                yield line, palette.get(f, set()), "Buffered road key"
        elif i == 5 and f in QUESNEL_ROADS:
            for line in centerlines(mark):
                yield line, None, "Buffered road and label"
        elif i in ROADS and w == ROADS[i]:
            if i in LABEL_STROKES and s != LABEL_STROKES[i]:
                continue
            if palette and rect[0] >= ROAD_KEYS[i][0] - 1:
                continue
            for line in paths(mark):
                if line.length >= 10:
                    yield line, palette.get(s, set()) if palette else None, (
                        "Road key" if palette else "Stroke and label"
                    )


def zones(i, src, labels, maps, work):
    if i in OUTLINES or i == 5:
        edges = [
            path
            for mark in src["marks"]
            if (mark[0], mark[1]) == OUTLINES.get(i)
            or (i == 5 and mark[2] in QUESNEL_ZONES)
            for path in paths(mark, i == 5)
        ]
        for geom in polygonize(sh.union_all(edges, grid_size=0.1)):
            if geom.area > 100:
                yield geom, None, "Outlined area"
    if i in RASTER:
        for shape, code in patches(i, src, labels, maps, work):
            yield shape, code, "Raster key" if code else "Raster and label"


def projection(src):
    meta = src["meta"]
    a, b, c, d, e, f = meta["geoTransform"]
    sx, sy = np.array(meta["size"]) / src["size"]
    trans = Transformer.from_crs(meta["coordinateSystem"]["wkt"], 4326, always_xy=True)

    def convert(x, y):
        return trans.transform(a + b * sx * x + c * sy * y, d + e * sx * x + f * sy * y)

    return convert


def infer(i, src, labels, maps, work, counts):
    width, height = src["size"]
    located = [
        (r, Point(r["page"][0] * width / 100, r["page"][1] * height / 100))
        for r in labels
    ]
    convert = projection(src)
    for row, p in located:
        if np.max(np.abs(np.array(convert(p.x, p.y)) - row["point"])) > 0.001:
            raise ValueError(f"Check map transform for {row['id']}")
    areas = [(r, p) for r, p in located if r["kind"] != "Road"]
    roads = [(r, p) for r, p in located if r["kind"] == "Road"]
    for poly, code, method in zones(i, src, areas, maps, work):
        sh.prepare(poly)
        evidence = [r for r, p in areas if poly.contains(p)]
        codes = {r["channel"] for r in evidence}
        if not code and len(codes) != 1:
            counts["heldZones"] += 1
            continue
        yield poly, code or codes.pop(), method, evidence
    # A label can support at most one stroke. Do not bridge a gap or propagate a
    # label through an intersection. Tied candidates stay out of the output.
    strokes = list(road_lines(i, src["marks"]))
    support = defaultdict(list)
    for r, p in roads:
        distances = sorted(
            (p.distance(line), j) for j, (line, _, _) in enumerate(strokes)
        )
        if (
            distances
            and distances[0][0] <= 12
            and (len(distances) == 1 or distances[1][0] - distances[0][0] > 2)
        ):
            support[distances[0][1]].append(r)
    for j, (line, key, method) in enumerate(strokes):
        evidence = support[j]
        seen = {r["channel"] for r in evidence}
        if key is not None and len(key) == 1:
            code = next(iter(key))
            if seen and seen != key:
                counts["heldRoads"] += 1
                continue
        elif len(seen) == 1 and (key is None or seen.issubset(key)):
            code = seen.pop()
        else:
            counts["heldRoads"] += 1
            continue
        yield line, code, method, evidence


def process(sheet, labels, maps, work, download=False):
    i = sheet["id"]
    src = scan(sheet, maps, work, download)
    counts = Counter(zones=0, roads=0, heldZones=0, heldRoads=0)
    features, seen, polygons = [], set(), []
    if src["meta"]["geoTransform"]:
        convert = projection(src)
        for geom, code, method, rows in infer(i, src, labels, maps, work, counts):
            kind = "zone" if geom.geom_type == "Polygon" else "road"
            xy = sh.transform(geom, convert, interleaved=False)
            xy = sh.set_precision(xy, 0.000001)
            if (
                xy.is_empty
                or not xy.is_valid
                or xy.geom_type != geom.geom_type
                or not sh.box(-140, 47, -113, 61).covers(xy)
            ):
                counts["held" + kind.title() + "s"] += 1
                continue
            key = sh.normalize(xy).wkb
            if key in seen:
                continue
            seen.add(key)
            if kind == "zone":
                polygons.append(xy)
            counts[kind + "s"] += 1
            status = (
                "Proposed"
                if i == 27
                else (
                    "Conflict" if any(r.get("alternate") for r in rows) else "Candidate"
                )
            )
            props = dict(
                id=f"{i}-{kind}-{counts[kind+'s']}",
                sheet=i,
                date=sheet["date"],
                kind=kind,
                channel=code,
                method=method,
                status=status,
                labels=[r["id"] for r in rows],
            )
            features.append(
                dict(type="Feature", geometry=mapping(xy), properties=props)
            )
    if polygons and not sh.coverage_is_valid(polygons):
        raise ValueError(f"Invalid shared boundaries on {i}")
    raw_size = len(json.dumps(features, separators=(",", ":")).encode())
    audit = {"beforeBytes": raw_size, "toleranceMetres": 0, "maxAreaChangePct": 0}
    if polygons:
        forward = Transformer.from_crs(4326, 3005, always_xy=True).transform
        inverse = Transformer.from_crs(3005, 4326, always_xy=True).transform
        projected = sh.transform(polygons, forward, interleaved=False)
        # Simplify once per edition, at a fraction of the width of printed linework.
        reduced = sh.coverage_simplify(projected, 45)
        simplified = sh.set_precision(
            sh.transform(reduced, inverse, interleaved=False), 0.000001
        )
        new_areas = sh.area(sh.transform(simplified, forward, interleaved=False))
        change = max(abs(new_areas / sh.area(projected) - 1)) * 100
        if (
            change <= 2
            and sh.coverage_is_valid(simplified)
            and all(
                g.is_valid and not g.is_empty and g.geom_type == "Polygon"
                for g in simplified
            )
        ):
            audit.update(toleranceMetres=45, maxAreaChangePct=round(float(change), 5))
            for feature, g in zip(features[: len(polygons)], simplified, strict=True):
                if feature["properties"]["kind"] != "zone":
                    raise ValueError("Zone ordering changed")
                feature["geometry"] = mapping(g)
    raw = json.dumps(features, separators=(",", ":")).encode()
    audit.update(bytes=len(raw), gzipBytes=len(gzip.compress(raw, mtime=0)))
    summary = dict(
        metrics=audit,
        sheet=i,
        referenced=bool(src["meta"]["geoTransform"]),
        **counts,
        note=GAPS.get(
            i,
            "Review PDF for gaps." if features else "No unambiguous matching geometry.",
        ),
    )
    return features, summary


def run(args):
    atlas = json.loads(args.catalogue.read_text())
    features, stats = [], []
    for folder in (args.work, args.maps):
        folder.mkdir(parents=True, exist_ok=True)
    for sheet in SOURCES:
        i = sheet["id"]
        if not any(
            all(v[k] == sheet[k] for k in ("id", "date", "url"))
            for v in atlas["sheets"]
        ):
            raise ValueError(f"Catalogue edition mismatch on sheet {i}")
        found, summary = process(
            sheet,
            [r for r in atlas["labels"] if r["sheet"] == i],
            args.maps,
            args.work,
            args.download,
        )
        print(i, sheet["name"], summary, flush=True)
        features.extend(found)
        stats.append(summary)
    data = dict(
        type="FeatureCollection",
        version=1,
        features=features,
        description="BC provincial planning PDFs. Unverified traces for private review. Follow current posted signs.",
        crsNote="EPSG:4326 longitude, latitude. Coverage simplification in EPSG:3005 per edition.",
        sources=SOURCES,
    )
    packed = gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0)
    (args.work / "BC-Radio-Geometry.geojson.gz").write_bytes(packed)
    (ROOT / "output").mkdir(exist_ok=True)
    (ROOT / "output" / "coverage.json").write_text(json.dumps(stats, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for field in ("maps", "catalogue", "work"):
        parser.add_argument("--" + field, type=Path, required=True)
    parser.add_argument("--download", action="store_true")
    run(parser.parse_args())
