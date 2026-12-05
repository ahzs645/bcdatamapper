#!/usr/bin/env python3
"""Check this method against Interior Health's published routing layers.

    python3 compare_ih.py fetch     # IH's destinations, routes and critical points into cache/ih/
    python3 route_criticality.py --authority Interior --destinations cache/ih/destinations.geojson --out cache/ih/run
    python3 compare_ih.py compare   # writes output/ih-comparison.json
    python3 compare_ih.py compare cache/ih/run-connectors   # another run, written beside it
    python3 compare_ih.py network   # which of our roads IH's route lines run on (output/ih-network.json)

IH's layers are public ArcGIS Online services. They are read only to check the
method; nothing from them is published here.
"""
from __future__ import annotations

import json
import math
from collections import defaultdict
import statistics
import sys
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
IH = HERE / "cache" / "ih"
SERVICES = "https://services9.arcgis.com/oomh8HZ3HzM4fYHL/arcgis/rest/services"
RANKS = {
    "Business as usual route (best option)": 1,
    "Direct Route if critical area closed (second best option)": 2,
    "Reroute if both critical areas are closed (third option)": 3,
}


def query(service: str, **params: str) -> dict:
    base = {"where": "1=1", "outFields": "*", "outSR": "4326", "f": "json", **params}
    url = f"{SERVICES}/{service}/FeatureServer/0/query?{urllib.parse.urlencode(base)}"
    with urllib.request.urlopen(url, timeout=120) as response:
        return json.loads(response.read())


ORIGIN_CODES = {"Kelowna Warehouse": "KWH", "Kelowna General": "KGH", "Royal Inland": "RIH"}


def code_of(name: str) -> str | None:
    return next((code for prefix, code in ORIGIN_CODES.items() if name.strip().startswith(prefix)), None)


def fetch() -> None:
    IH.mkdir(parents=True, exist_ok=True)
    facilities = query("HubsAndFacilities")["features"]
    seen, destinations = set(), []
    for f in facilities:
        a = f["attributes"]
        if a["Sequence"] != 2 or a["FacilityName"] in seen:
            continue
        seen.add(a["FacilityName"])
        destinations.append({"type": "Feature",
                             "geometry": {"type": "Point", "coordinates": [f["geometry"]["x"], f["geometry"]["y"]]},
                             "properties": {"facility_id": a["FacilityName"], "name": a["FacilityName"],
                                            "health_authority": "Interior"}})
    (IH / "destinations.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": destinations}))
    routes = query("Routes", returnGeometry="false", outFields="Route_ID,OD_Route,Route_Ranking,RouteLength_KM")["features"]
    (IH / "routes.json").write_text(json.dumps([r["attributes"] for r in routes]))
    lines = query("Routes", outFields="Route_ID,OD_Route,Route_Ranking", f="geojson")
    (IH / "routes-geometry.geojson").write_text(json.dumps(lines))
    barriers = query("Barriers", outFields="Route_ID,Route_Ranking,Deflected_Length,Length_Difference,Name")["features"]
    (IH / "barriers.json").write_text(json.dumps(barriers))
    print(f"{len(destinations)} destinations, {len(routes)} routes, {len(barriers)} critical points")


def haversine_km(a, b) -> float:
    (lon1, lat1), (lon2, lat2) = a, b
    p1, p2 = math.radians(lat1), math.radians(lat2)
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 12742.0176 * math.asin(math.sqrt(h))


def compare(run: Path | None = None) -> None:
    run = run or IH / "run"
    ours = json.loads((run / "interior" / "routes.geojson").read_text())["features"]
    by_key = {(r["properties"]["origin_id"], r["properties"]["destination"], r["properties"]["route_rank"]): r["properties"]
              for r in ours}
    rows = []
    for r in json.loads((IH / "routes.json").read_text()):
        origin_name, dest = [s.strip() for s in r["OD_Route"].split(" - ", 1)]
        rank = RANKS[r["Route_Ranking"]]
        mine = by_key.get((code_of(origin_name), dest, rank))
        rows.append({"od_route": r["OD_Route"], "rank": rank, "ih_km": round(r["RouteLength_KM"], 1),
                     "ours_km": mine["length_km"] if mine else None,
                     "difference_pct": round(100 * (mine["length_km"] - r["RouteLength_KM"]) / r["RouteLength_KM"], 1)
                     if mine else None})
    summary = {}
    for rank in (1, 2, 3):
        diffs = [abs(x["difference_pct"]) for x in rows if x["rank"] == rank and x["difference_pct"] is not None]
        summary[f"route_{rank}"] = {
            "compared": len(diffs),
            "missing": sum(1 for x in rows if x["rank"] == rank and x["difference_pct"] is None),
            "median_abs_difference_pct": round(statistics.median(diffs), 1) if diffs else None,
            "within_2_pct": sum(d <= 2 for d in diffs),
            "within_10_pct": sum(d <= 10 for d in diffs),
        }
    critical = json.loads((run / "interior" / "critical.geojson").read_text())["features"]
    ours_critical = {}
    for c in critical:
        p = c["properties"]
        origin_name, dest = p["od_route"].split(" - ", 1)
        ours_critical[(code_of(origin_name), dest.strip(), p["route_rank"])] = c["geometry"]["coordinates"]
    od_of = {r["Route_ID"]: r["OD_Route"] for r in json.loads((IH / "routes.json").read_text())}
    distances = []
    for b in json.loads((IH / "barriers.json").read_text()):
        a = b["attributes"]
        # IH labels a critical point with the route it causes: "second best" is route 1's.
        rank = RANKS[a["Route_Ranking"]] - 1
        origin_name, dest = [x.strip() for x in od_of[a["Route_ID"]].split(" - ", 1)]
        mine = ours_critical.get((code_of(origin_name), dest, rank))
        if mine:
            distances.append(haversine_km((b["geometry"]["x"], b["geometry"]["y"]), mine))
    summary["critical_points"] = {
        "ih_points": len(json.loads((IH / "barriers.json").read_text())),
        "matched": len(distances),
        "within_5_km": sum(d <= 5 for d in distances),
        "within_25_km": sum(d <= 25 for d in distances),
        "median_km": round(statistics.median(distances), 1) if distances else None,
    }
    points, summary["critical_points_by_road"] = by_road(run, od_of)
    out = HERE / "output" / ("ih-comparison.json" if run == IH / "run" else f"ih-comparison-{run.name}.json")
    out.write_text(json.dumps({"summary": summary, "routes": rows, "critical_points": points}, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


KM_X, KM_Y = 111.32 * math.cos(math.radians(50.5)), 110.57  # km per degree in the Interior
ON_ROUTE_KM = 1.0


def _plane(coords):
    return [(lon * KM_X, lat * KM_Y) for lon, lat in coords]


def _roads(label: str | None) -> set[str]:
    return {part.strip() for part in (label or "").split(";") if part.strip()}


def by_road(run: Path, od_of: dict) -> tuple[list[dict], dict]:
    """Where IH's critical point falls on our own route of the same rank, and what our method makes of it.

    IH's point is placed on our route (if it lies on it), and read against the closures our run
    tried there: the road it is on, and the extra length our run found for closing it, against
    the extra length at our own critical point. IH gives a point no road name, so the road is ours.
    """
    from shapely.geometry import LineString, Point

    routes, critical, tried = {}, {}, defaultdict(list)
    for f in json.loads((run / "interior" / "routes.geojson").read_text())["features"]:
        p = f["properties"]
        routes[(p["origin_id"], p["destination_id"], p["route_rank"])] = LineString(_plane(f["geometry"]["coordinates"]))
    for f in json.loads((run / "interior" / "critical.geojson").read_text())["features"]:
        p = f["properties"]
        critical[(p["origin_id"], p["destination_id"], p["route_rank"])] = p
    for f in json.loads((run / "interior" / "importance.geojson").read_text())["features"]:
        p = f["properties"]
        tried[(p["origin_id"], p["destination_id"], p["route_rank"])].append(
            (Point(_plane([f["geometry"]["coordinates"]])[0]), p))
    ih_len = {(r["Route_ID"], RANKS[r["Route_Ranking"]]): r["RouteLength_KM"]
              for r in json.loads((IH / "routes.json").read_text())}
    rows = []
    for b in json.loads((IH / "barriers.json").read_text()):
        a = b["attributes"]
        rank = RANKS[a["Route_Ranking"]] - 1
        origin_name, dest = [x.strip() for x in od_of[a["Route_ID"]].split(" - ", 1)]
        key = (code_of(origin_name), dest, rank)
        line, mine = routes.get(key), critical.get(key)
        if line is None or mine is None:
            continue
        ih = Point(_plane([(b["geometry"]["x"], b["geometry"]["y"])])[0])
        off = line.distance(ih)
        # IH's Length_Difference sits on the next point (the "third option" point carries route 2 less
        # route 1), so the extra length is read from IH's route lengths instead.
        ih_extra = (ih_len.get((a["Route_ID"], rank + 1)) or 0) - (ih_len.get((a["Route_ID"], rank)) or 0)
        row = {"od_route": od_of[a["Route_ID"]], "rank": rank, "ih_extra_km": round(ih_extra, 1),
               "ours_road": mine["road"], "ours_extra_km": mine["extra_km"], "ih_off_our_route_km": round(off, 2)}
        if off <= ON_ROUTE_KM:
            chainage = line.project(ih)
            row["along_route_gap_km"] = round(abs(chainage - mine["chainage_km"]), 1)
            if "stretch_from_km" in mine:
                # Our critical stretch, with 1 km for the planar chainage against the real one.
                row["in_our_stretch"] = mine["stretch_from_km"] - 1 <= chainage <= mine["stretch_to_km"] + 1
            near = min(tried[key], key=lambda t: t[0].distance(ih), default=None)
            if near and near[0].distance(ih) <= ON_ROUTE_KM + 1.5:
                row["ih_road_on_ours"] = near[1]["road"]
                row["ours_extra_at_ih_km"] = near[1]["extra_km"]
                row["same_road"] = bool(_roads(near[1]["road"]) & _roads(mine["road"]))
        rows.append(row)
    on = [r for r in rows if r["ih_off_our_route_km"] <= ON_ROUTE_KM]
    read = [r for r in on if "same_road" in r]
    gaps = [r["along_route_gap_km"] for r in on]
    ratio = [r["ours_extra_at_ih_km"] / r["ours_extra_km"] for r in read
             if r["ours_extra_at_ih_km"] is not None and r["ours_extra_km"]]
    ih_vs_ours = [abs(r["ih_extra_km"] - r["ours_extra_km"]) for r in rows if r["ours_extra_km"] is not None and r["ih_extra_km"] is not None]
    summary = {
        "compared": len(rows),
        "ih_point_on_our_route": len(on),
        "same_road": sum(r["same_road"] for r in read),
        "along_route_gap_median_km": round(statistics.median(gaps), 1) if gaps else None,
        "along_route_within_10_km": sum(g <= 10 for g in gaps),
        "in_our_critical_stretch": sum(r.get("in_our_stretch", False) for r in on) if any("in_our_stretch" in r for r in on) else None,
        # How much of our worst closure IH's point achieves on our network: 1 means it is as bad.
        "ours_extra_at_ih_vs_our_max_median": round(statistics.median(ratio), 2) if ratio else None,
        "ih_point_at_least_90pct_as_bad": sum(x >= 0.9 for x in ratio),
        "extra_km_ih_vs_ours_median_abs": round(statistics.median(ih_vs_ours), 1) if ih_vs_ours else None,
    }
    return rows, summary


SAMPLE_M = 25.0  # IH's lines are read every 25 m
MATCH_M = 30.0  # and a sample is on the nearest graph road within this


def network() -> None:
    """Sum IH's route kilometres by the graph road each lies on: class, surface, MoTI, forest service."""
    import re  # noqa: PLC0415
    import numpy as np  # noqa: PLC0415
    from scipy.spatial import cKDTree  # noqa: PLC0415
    sys.path.insert(0, str(HERE))
    from moti_roads import MOTI, densify, KX, DEG_M  # noqa: PLC0415
    from route_criticality import GRAPH, Graph  # noqa: PLC0415
    g = np.load(GRAPH)
    classes, names = [str(c) for c in g["class_names"]], g["way_names"].astype(str)
    moti_path = MOTI / f"edge_moti-{Graph.fingerprint_of(g)}.npz"
    on_moti = np.load(moti_path)["moti"] if moti_path.exists() else None
    routes = json.loads((IH / "routes-geometry.geojson").read_text())["features"]
    xy, metres, route = [], [], []
    for i, f in enumerate(routes):
        geometry = f["geometry"]
        for line in geometry["coordinates"] if geometry["type"] == "MultiLineString" else [geometry["coordinates"]]:
            p = densify([c[:2] for c in line], SAMPLE_M)[:-1]
            step = np.hypot(np.diff(p[:, 0], append=line[-1][0]) * KX, np.diff(p[:, 1], append=line[-1][1])) * DEG_M
            xy.append(p); metres.append(step); route += [i] * len(p)
    xy, metres, route = np.vstack(xy), np.concatenate(metres), np.asarray(route)
    near = cKDTree(np.c_[xy[:, 0] * KX, xy[:, 1]])
    start, lon, lat = g["edge_geom_start"], g["geom_lon"], g["geom_lat"]
    close = near.query(np.c_[lon * KX, lat], distance_upper_bound=3000 / DEG_M)[0] < np.inf
    vertex_edge = np.repeat(np.arange(len(start) - 1), np.diff(start))
    points, point_edge = [], []
    for e in np.unique(vertex_edge[close[:len(vertex_edge)]]):
        p = densify(list(zip(lon[start[e]:start[e + 1]], lat[start[e]:start[e + 1]])), 15.0)
        points.append(p); point_edge.append(np.full(len(p), e))
    points, point_edge = np.vstack(points), np.concatenate(point_edge)
    d, i = cKDTree(np.c_[points[:, 0] * KX, points[:, 1]]).query(np.c_[xy[:, 0] * KX, xy[:, 1]],
                                                                    distance_upper_bound=MATCH_M / DEG_M)
    edge = np.where(d < np.inf, point_edge[np.minimum(i, len(point_edge) - 1)], -1)
    found = edge >= 0
    e = np.where(found, edge, 0)
    unpaved = found & (g["edge_unpaved"][e] == 1) & ~np.char.startswith(names[g["edge_way"][e]], "BC ")
    forest = found & np.array([bool(re.search(r"FSR|Forest Service|Mainline", n)) for n in names[g["edge_way"][e]]])
    km = lambda mask: round(float(metres[mask].sum()) / 1000, 1)  # noqa: E731
    by_class: dict[str, float] = defaultdict(float)
    for c, m in zip(np.asarray(classes)[g["edge_class"][e[found]]], metres[found]):
        by_class[c] += m / 1000
    off = defaultdict(float)
    for r in np.unique(route[~found]):
        off[routes[r]["properties"]["OD_Route"] + " | " + routes[r]["properties"]["Route_Ranking"]] = km(~found & (route == r))
    result = {"graph": str(GRAPH.name), "ih_km": km(metres > 0), "off_graph_km": km(~found),
              "by_class_km": {k: round(v, 1) for k, v in sorted(by_class.items(), key=lambda kv: -kv[1])},
              "unpaved_not_bc_highway_km": km(unpaved),
              "of_which_on_moti_roads_km": km(unpaved & on_moti[e]) if on_moti is not None else None,
              "forest_service_roads_km": km(forest),
              "off_graph_by_route_km": {k: v for k, v in sorted(off.items(), key=lambda kv: -kv[1]) if v >= 50}}
    (HERE / "output" / "ih-network.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k != "by_class_km"}, indent=2))


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else "fetch"
    if command == "compare":
        compare(Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else None)
    elif command == "network":
        network()
    else:
        fetch()
