#!/usr/bin/env python3
"""Hazard overlays for the delivery route maps, as PMTiles (tippecanoe).

    python3 build_hazards.py

- Flood: GloFAS 200-year depth classes 2-4 (1 m and deeper), as Interior
  Health showed them, polygonized on the 90 m grid inside BC.
- Wildfire: fire perimeters since 2006 with their year.
- Landslides: the landslide database's points in BC, fewer fields.
- Closures: closures-by-road.geojson (closures.py).

Inputs from fetch_sources.py and closures.py; writes output/tiles/*.pmtiles.
"""
from __future__ import annotations

import gzip
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import rasterio
from rasterio.features import geometry_mask, shapes
from shapely.geometry import box, mapping, shape
from shapely.ops import unary_union

HERE = Path(__file__).resolve().parent
CACHE, OUT = HERE / "cache", HERE / "output"
TILES = OUT / "tiles"
HA_BOUNDARIES = HERE.parents[1] / "bc" / "boundaries" / "output" / "BCMoH" / "health_authorities.json"
FLOOD_CLASSES = {2: "1-3 m", 3: "3-10 m", 4: "over 10 m"}
LANDSLIDE_FIELDS = ["LS_ID", "Name", "Type", "Material", "Size_class", "Timing", "Trigger",
                    "Event_verification", "Location_confidence"]


def tippecanoe(name: str, layers: list[tuple[str, Path]], *extra: str) -> None:
    TILES.mkdir(parents=True, exist_ok=True)
    target = TILES / f"{name}.pmtiles"
    args = ["tippecanoe", "-o", str(target), "--force", "--quiet", "-zg", "--drop-densest-as-needed",
            "--extend-zooms-if-still-dropping", *extra]
    for layer, path in layers:
        args += ["-L", f"{layer}:{path}"]
    subprocess.run(args, check=True)
    print(f"  {target.relative_to(HERE)}: {target.stat().st_size / 1e6:.1f} MB")


def flood() -> None:
    bc = unary_union([shape(f["geometry"]) for f in json.loads(HA_BOUNDARIES.read_text())["features"]])
    features = []
    for path in sorted((CACHE / "glofas" / "RP200").glob("*_reclass.tif")):
        with rasterio.open(path) as src:
            left, bottom, right, top = src.bounds
            clip = bc.intersection(box(left, bottom, right, top))
            if clip.is_empty:
                continue
            data = src.read(1)
            inside = ~geometry_mask([mapping(clip)], data.shape, src.transform, all_touched=True)
            wanted = np.isin(data, list(FLOOD_CLASSES)) & inside
            for geom, value in shapes(np.where(wanted, data, 0).astype(np.uint8), mask=wanted, transform=src.transform):
                features.append({"type": "Feature", "geometry": geom,
                                 "properties": {"depth_class": int(value), "depth": FLOOD_CLASSES[int(value)]}})
        print(f"  {path.name}: {len(features):,} polygons so far")
    tmp = CACHE / "flood-rp200.geojson"
    tmp.write_text(json.dumps({"type": "FeatureCollection", "features": features}))
    tippecanoe("flood-rp200", [("flood", tmp)], "--coalesce-densest-as-needed", "--simplification=2")


def wildfire() -> None:
    source = next((CACHE / "wildfire").glob("fire-perimeters-*.geojson.gz"))
    tmp = CACHE / "wildfire.geojson"
    with gzip.open(source, "rb") as fin, open(tmp, "wb") as fout:
        shutil.copyfileobj(fin, fout)
    tippecanoe("wildfire-perimeters", [("wildfire", tmp)], "--coalesce-densest-as-needed")


def landslides() -> None:
    data = json.loads((OUT / "landslides.geojson").read_text())
    for f in data["features"]:
        f["properties"] = {k: f["properties"].get(k) for k in LANDSLIDE_FIELDS}
    tmp = CACHE / "landslides-slim.geojson"
    tmp.write_text(json.dumps(data))
    tippecanoe("landslides", [("landslides", tmp)], "-r1")


def closures() -> None:
    tippecanoe("closures-by-road", [("closures", OUT / "closures-by-road.geojson")], "--no-line-simplification")


if __name__ == "__main__":
    for step in (flood, wildfire, landslides, closures):
        print(step.__name__)
        step()
