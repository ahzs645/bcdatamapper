#!/usr/bin/env python3
"""Hazard exposure along each delivery route, added to its routes.geojson.

    python3 route_hazards.py

For every route: kilometres inside GloFAS 200-year flood depth classes 2-4
(1 m and deeper), kilometres through ground burned since 2006 (overlapping
perimeters counted once), and landslide database entries within
LANDSLIDE_NEAR_M. Measured in BC Albers (EPSG:3005). Exposure is context for
the route, not a probability of closure: the flood layer is a 90 m global
model, and the landslide database says it is not for hazard assessment.

Inputs: output/routes/*/routes.geojson (route_criticality.py), cache/flood-rp200.geojson
(build_hazards.py), cache/wildfire.geojson (build_hazards.py), output/landslides.geojson.
"""
from __future__ import annotations

import json
from pathlib import Path

from pyproj import Transformer
from shapely import STRtree
from shapely.geometry import shape
from shapely.ops import transform, unary_union

HERE = Path(__file__).resolve().parent
LANDSLIDE_NEAR_M = 250
TO_ALBERS = Transformer.from_crs(4326, 3005, always_xy=True).transform


def albers(geometry: dict):
    return transform(TO_ALBERS, shape(geometry))


def load(path: Path, keep=lambda p: True):
    data = json.loads(path.read_text())["features"]
    return [(albers(f["geometry"]).buffer(0) if f["geometry"]["type"] != "Point" else albers(f["geometry"]), f["properties"])
            for f in data if f["geometry"] and keep(f["properties"])]


def main() -> None:
    print("loading flood, wildfire and landslide layers")
    flood = load(HERE / "cache" / "flood-rp200.geojson")
    flood_tree = STRtree([g for g, _ in flood])
    fires = load(HERE / "cache" / "wildfire.geojson")
    fire_tree = STRtree([g for g, _ in fires])
    slides = load(HERE / "output" / "landslides.geojson")
    slide_tree = STRtree([g for g, _ in slides])
    for path in sorted((HERE / "output" / "routes").glob("*/routes.geojson")):
        data = json.loads(path.read_text())
        for feature in data["features"]:
            line = albers(feature["geometry"])
            by_class = {}
            for i in flood_tree.query(line):
                geometry, props = flood[i]
                km = line.intersection(geometry).length / 1000
                if km:
                    by_class[props["depth"]] = by_class.get(props["depth"], 0) + km
            burned = [fires[i][0] for i in fire_tree.query(line)]
            burned_km = line.intersection(unary_union(burned)).length / 1000 if burned else 0.0
            years = sorted({int(fires[i][1]["FIRE_YEAR"]) for i in fire_tree.query(line)
                            if line.intersects(fires[i][0])})
            near = [i for i in slide_tree.query(line, predicate="dwithin", distance=LANDSLIDE_NEAR_M)]
            feature["properties"]["hazards"] = {
                "flood_rp200_km": {k: round(v, 1) for k, v in sorted(by_class.items())},
                "burned_since_2006_km": round(burned_km, 1),
                "fire_years_crossed": years,
                "landslides_within_250_m": len(near),
            }
        path.write_text(json.dumps(data, separators=(",", ":")) + "\n")
        print(f"  {path.relative_to(HERE)}: {len(data['features'])} routes")


if __name__ == "__main__":
    main()
