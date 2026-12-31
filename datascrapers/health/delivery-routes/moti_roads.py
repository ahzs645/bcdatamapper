#!/usr/bin/env python3
"""Mark the graph's roads that the BC Ministry of Transportation maintains.

    python3 moti_roads.py fetch   # MoTI's Road Features Inventory, surface types and maintenance classes
    python3 moti_roads.py match   # cache/moti/edge_moti-<graph fingerprint>.npz, for cache/graph.npz

`route_criticality.py --network moti` routes on paved roads and the gravel roads
MoTI maintains (the provincial side roads), and leaves out forest service and
other resource roads. Interior Health's published routes keep to that network:
90% of the kilometres they drive on gravel lie on MoTI roads.
`--network year-round` also leaves out the gravel MoTI roads with no winter
or no summer maintenance (maintenance class F or 8).

The layers are "Open Government Licence - British Columbia" in the BC Data
Catalogue. They only decide which OpenStreetMap roads may be used; every route
is still drawn on OpenStreetMap's geometry. The Digital Road Atlas, which
would say the same, is "Access Only".
"""
from __future__ import annotations

import json
import math
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

HERE = Path(__file__).resolve().parent
MOTI = HERE / "cache" / "moti"
GRAPH = Path(os.environ.get("ROUTE_GRAPH", HERE / "cache" / "graph.npz"))  # as in build_graph.py
WFS = "https://openmaps.gov.bc.ca/geo/pub/wfs"
LAYERS = {
    "rfi": ("WHSE_IMAGERY_AND_BASE_MAPS.MOT_ROAD_FEATURES_INVNTRY_SP",
            "RFI_HIGHWAY_NAME,RFI_HIGHWAY_DESCRIPTION,RFI_HIGHWAY_TYPE,OBJECTID"),
    "surface": ("WHSE_IMAGERY_AND_BASE_MAPS.MOT_ROAD_SURFACE_TYPE_SP", "SURFACE_TYPE,HIGHWAY_NUMBER,OBJECTID"),
    "maintenance": ("WHSE_IMAGERY_AND_BASE_MAPS.MOT_HWY_MAINTENANCE_CLASS_SP",
                    "WINTER_CLASS_RATING,SUMMER_CLASS_RATING,OBJECTID"),
}
NO_WINTER, NO_SUMMER = "F", "8"  # first character of MoTI's class ratings
PAVED_SURFACES = {"Hot Mix", "Cold Mix", "Surface Treated", "Concrete"}
MATCH_M = 25.0  # an OSM road within this of a MoTI line is that road
ON_MOTI_SHARE = 0.5  # an edge is a MoTI road when at least this share of it lies on one
KX = math.cos(math.radians(52.0))
DEG_M = 111_320.0


def fetch() -> None:
    MOTI.mkdir(parents=True, exist_ok=True)
    for name, (layer, fields) in LAYERS.items():
        features, start = [], 0
        while True:
            query = {"service": "WFS", "version": "2.0.0", "request": "GetFeature", "typeNames": layer,
                     "outputFormat": "application/json", "srsName": "EPSG:4326", "count": 10000,
                     "startIndex": start, "sortBy": "OBJECTID", "propertyName": fields + ",GEOMETRY"}
            with urllib.request.urlopen(f"{WFS}?{urllib.parse.urlencode(query)}", timeout=600) as response:
                page = json.loads(response.read())
            features += page["features"]
            start += len(page["features"])
            if not page["features"] or start >= page["numberMatched"]:
                break
        (MOTI / f"{name}.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": features}))
        print(f"{name}: {len(features):,} features")


def densify(coords, step: float) -> np.ndarray:
    parts = []
    for (x1, y1), (x2, y2) in zip(coords, coords[1:]):
        n = max(1, int(math.hypot((x2 - x1) * KX, y2 - y1) * DEG_M // step))
        t = np.arange(n) / n
        parts.append(np.c_[x1 + (x2 - x1) * t, y1 + (y2 - y1) * t])
    parts.append(np.asarray([coords[-1]], float))
    return np.vstack(parts)


def layer_points(name: str, value) -> tuple[cKDTree, np.ndarray]:
    points, values = [], []
    for f in json.loads((MOTI / f"{name}.geojson").read_text())["features"]:
        geometry = f["geometry"]
        lines = geometry["coordinates"] if geometry["type"] == "MultiLineString" else [geometry["coordinates"]]
        for line in lines:
            if len(line) >= 2:
                p = densify([c[:2] for c in line], 15.0)
                points.append(p)
                values += [value(f["properties"])] * len(p)
    p = np.vstack(points)
    return cKDTree(np.c_[p[:, 0] * KX, p[:, 1]]), np.asarray(values, dtype=object)


def match() -> None:
    from route_criticality import Graph  # noqa: PLC0415 (fingerprint only)
    rfi, _ = layer_points("rfi", lambda p: 1)
    surface, surface_of = layer_points("surface", lambda p: p["SURFACE_TYPE"] or "")
    upkeep, upkeep_of = layer_points("maintenance", lambda p: (p["WINTER_CLASS_RATING"] or "?")[0]
                                     + (p["SUMMER_CLASS_RATING"] or "?")[0])
    g = np.load(GRAPH)
    start, lon, lat, length = g["edge_geom_start"], g["geom_lon"], g["geom_lat"], g["edge_len"]
    n = len(g["edge_u"])
    share = np.zeros(n, np.float32)
    moti_paved = np.zeros(n, bool)
    winter, summer = np.full(n, "", "<U1"), np.full(n, "", "<U1")  # MoTI class where it maintains the road
    for e in np.flatnonzero(g["edge_unpaved"]):  # paved roads are on every network already
        a, b = start[e], start[e + 1]
        p = densify(list(zip(lon[a:b], lat[a:b])), 40.0)
        xy = np.c_[p[:, 0] * KX, p[:, 1]]
        d, _ = rfi.query(xy, distance_upper_bound=MATCH_M / DEG_M)
        share[e] = np.mean(d < np.inf)
        d, i = surface.query(xy, distance_upper_bound=MATCH_M / DEG_M)
        found = surface_of[i[d < np.inf]].astype(str)
        if len(found):
            kinds, counts = np.unique(found, return_counts=True)
            moti_paved[e] = kinds[counts.argmax()] in PAVED_SURFACES
        d, i = upkeep.query(xy, distance_upper_bound=MATCH_M / DEG_M)
        found = upkeep_of[i[d < np.inf]].astype(str)
        if len(found):
            kinds, counts = np.unique(found, return_counts=True)
            winter[e], summer[e] = kinds[counts.argmax()]
    moti = share >= ON_MOTI_SHARE
    fingerprint = Graph.fingerprint_of(g)
    out = MOTI / f"edge_moti-{fingerprint}.npz"
    np.savez(out.with_suffix(".tmp.npz"), moti=moti, moti_paved=moti_paved, winter=winter, summer=summer)
    out.with_suffix(".tmp.npz").replace(out)
    unpaved = g["edge_unpaved"] == 1
    print(f"unpaved roads {length[unpaved].sum() / 1000:,.0f} km: on MoTI roads {length[unpaved & moti].sum() / 1000:,.0f} km, "
          f"of which MoTI records paved {length[unpaved & moti_paved].sum() / 1000:,.0f} km, "
          f"not maintained in winter or summer {length[unpaved & moti & ((winter == NO_WINTER) | (summer == NO_SUMMER))].sum() / 1000:,.0f} km")


if __name__ == "__main__":
    {"fetch": fetch, "match": match}[sys.argv[1] if len(sys.argv) > 1 else "match"]()
