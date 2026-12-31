"""Build an offline, non-operational B.C. reference from OpenAIP's Canadian export."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
import math
from pathlib import Path
import re


OUTPUT = Path(__file__).resolve().parent / "output"
BBOX = (-140, 48, -113, 61)
SOURCE = "https://www.openaip.net/data/exports?country=CA"
NOTICE = {
    "source": SOURCE,
    "attribution": "Airspace data © OpenAIP contributors, Garrecht Avionik GmbH.",
    "license": "CC BY-NC 4.0",
    "licenseUrl": "https://creativecommons.org/licenses/by-nc/4.0/",
    "changes": "Selected Canadian polygons intersecting the B.C. region. Retained original geometry, "
    "normalized labels and dates and removed unused attributes.",
    "warnings": [
        "Historical community reference only. Not for navigation or flight authorization.",
        "Coverage can be incomplete or outdated. The region includes areas outside B.C.",
        "Areas overlap in plan and at different altitudes. A footprint alone does not establish a restriction.",
        "Activation, schedules and current NOTAMs are not evaluated. Check NAV CANADA before flying.",
    ],
}
# Cross-checked against AC, AY, AL and AH in ca_asp_v2.txt. See AIRSPACE.md.
CLASSES = {1: "B", 2: "C", 3: "D", 4: "E", 5: "F", 8: "UNC"}
TYPES = {
    0: ("class", "NONE", ""),
    1: ("restricted", "R", "Restricted area"),
    2: ("danger", "Q", "Danger area"),
    10: ("fir", "FIR", "Flight information region"),
    15: ("airway", "AWY", "Airway"),
}


def intersects(rings):
    """Test polygon against a closed rectangle without clipping. Handle holes and boundary contacts."""
    west, south, east, north = BBOX
    for ring in rings:
        if len(ring) < 4 or ring[0] != ring[-1]:
            raise ValueError("Invalid or open polygon ring")
        for i, (x, y) in enumerate(ring):
            if not (-180 <= x <= 180 and -90 <= y <= 90):
                raise ValueError("Invalid lon/lat")
            if abs(x - ring[i - 1][0]) > 180:
                raise ValueError("Antimeridian crossing requires review")
    # If no edge touches the box, its southwest corner is representative of the entire box.
    inside = False
    for ring in rings:
        for (x, y), (u, v) in zip(ring, ring[1:]):
            if west <= x <= east and south <= y <= north:
                return True
            if (y > south) != (v > south) and x + (south - y) * (u - x) / (v - y) > west:
                inside = not inside
            if max(x, u) < west or min(x, u) > east or max(y, v) < south or min(y, v) > north:
                continue
            # Clip the segment's parameter interval to [0,1] and the box on both axes.
            low, high = 0, 1
            for start, delta, lo, hi in ((x, u - x, west, east), (y, v - y, south, north)):
                if delta:
                    a, b = (lo - start) / delta, (hi - start) / delta
                    low, high = max(low, min(a, b)), min(high, max(a, b))
            if low <= high:
                return True
    return inside


def limit_label(limit):
    value = limit["value"]
    if not math.isfinite(value):
        raise ValueError("Invalid limit")
    key = (limit["unit"], limit["referenceDatum"])
    if key == (6, 2):
        return f"FL{value}"
    if key == (1, 0):
        return "GND" if value == 0 else f"{value} ft AGL"
    if key == (1, 1):
        return f"{value} ft AMSL"
    raise ValueError(f"Unverified unit/datum {key}")


def normalize(p):
    if p["country"] != "CA" or not p["_id"] or not p["name"].strip():
        raise ValueError("Expected a named Canadian airspace with a source identifier")
    category, _, title = TYPES[p["type"]]
    icao = CLASSES[p["icaoClass"]]
    updated = datetime.fromisoformat(p["updatedAt"].replace("Z", "+00:00"))
    if updated.tzinfo is None:
        raise ValueError("Missing timezone in update time")
    # OpenAIP's false byNotam field also appears on areas named “OCSL BY NOTAM”.
    # Unknown must not be interpreted as continuously active (or inactive).
    mentioned = p.get("byNotam") is True or re.search(r"\bBY NOTAM\b", p["name"], re.I)
    return {
        "id": p["_id"],
        "name": p["name"],
        "category": category,
        "icaoClass": icao,
        "detail": title or f"Class {icao}",
        "lower": limit_label(p["lowerLimit"]),
        "upper": limit_label(p["upperLimit"]),
        "updated": updated.astimezone(timezone.utc).date().isoformat(),
        "byNotam": True if mentioned else None,
    }


def check_openair(source, text):
    """Verify the crosswalk with the independently labelled same-release OpenAIR v2 export."""
    records = re.split(r"(?m)^(?=AC )", text.replace("\r\n", "\n"))[1:]
    if len(records) != len(source):
        raise ValueError("OpenAIR and GeoJSON counts differ")
    for feature, record in zip(source, records):
        row = dict(re.findall(r"^(AC|AY|AN|AL|AH) (.+)$", record, re.M))
        p = feature["properties"]
        props = normalize(p)
        expected = {
            "AN": props["name"],
            "AC": props["icaoClass"],
            "AY": TYPES[p["type"]][1],
            "AL": props["lower"].replace(" ft", "ft"),
            "AH": props["upper"].replace(" ft", "ft"),
        }
        if expected != row:
            raise ValueError(f"OpenAIR mismatch at {p['_id']}: {expected} vs {row}")


def build(raw, openair=None):
    data = json.loads(raw)
    if data["type"] != "FeatureCollection" or not data["features"]:
        raise ValueError("Expected Canadian airspace GeoJSON")
    if openair is not None:
        check_openair(data["features"], openair)

    features = []
    seen = set()
    for feature in data["features"]:
        geom = feature["geometry"]
        if geom["type"] != "Polygon" or not geom["coordinates"]:
            raise ValueError("Unexpected airspace geometry")
        p = normalize(feature["properties"])
        if p["id"] in seen:
            raise ValueError(f"Duplicate source id: {p['id']}")
        seen.add(p["id"])
        if intersects(geom["coordinates"]):
            features.append({"type": "Feature", "id": p["id"], "properties": p, "geometry": geom})
    if not features:
        raise ValueError("No airspace intersects the B.C. region")
    features.sort(key=lambda f: f["id"])
    collection = {"type": "FeatureCollection", **NOTICE, "features": features}
    encoded = json.dumps(collection, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    compressed = io.BytesIO()
    with gzip.GzipFile(fileobj=compressed, mode="wb", mtime=0) as stream:
        stream.write(encoded)
    payload = compressed.getvalue()
    props = [f["properties"] for f in features]
    dates = Counter(p["updated"] for p in props)
    metadata = {
        **NOTICE,
        "sourceFile": "ca_asp.geojson",
        "sourceSha256": hashlib.sha256(raw).hexdigest(),
        "sourceBytes": len(raw),
        "sourceCount": len(seen),
        "selectionBbox": BBOX,
        "sourceCrs": "WGS 84 longitude, latitude (OGC:CRS84)",
        "outputCrs": "WGS 84 longitude, latitude (OGC:CRS84)",
        "geometry": "Unmodified source polygons, including any extent outside the selection box. "
        "No simplification or clipping. Overlaps are intentional.",
        "featureCount": len(features),
        "categories": Counter(p["category"] for p in props),
        "recordUpdateDates": dates,
        "notamMentions": sum(p["byNotam"] is True for p in props),
        "geojsonBytes": len(encoded),
        "gzipBytes": len(payload),
        "gzipSha256": hashlib.sha256(payload).hexdigest(),
    }
    return {
        "airspace.geojson.gz": payload,
        "airspace-metadata.json": (json.dumps(metadata, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="OpenAIP CA ca_asp.geojson")
    parser.add_argument("--openair", type=Path, help="Check against the matching ca_asp_v2.txt")
    parser.add_argument("--check", action="store_true", help="Compare with saved output without writing")
    args = parser.parse_args()
    results = build(args.input.read_bytes(), args.openair.read_text(encoding="utf-8") if args.openair else None)
    if args.check:
        for name, content in results.items():
            if (OUTPUT / name).read_bytes() != content:
                raise SystemExit(f"Snapshot differs: {name}")
    else:
        OUTPUT.mkdir(exist_ok=True)
        for name, content in results.items():
            (OUTPUT / name).write_bytes(content)
    print(results["airspace-metadata.json"].decode(), end="")


if __name__ == "__main__":
    main()
