#!/usr/bin/env python3
"""Build a routable road graph for BC from an OpenStreetMap extract.

    python3 build_graph.py british-columbia-latest.osm.pbf yukon-latest.osm.pbf alberta-latest.osm.pbf

Give the Yukon extract too: Atlin's only road in comes through the Yukon
(Atlin Road from Jake's Corner), and BC's extract stops at the border. Give
Alberta's: a closed BC highway can leave a detour through Alberta (Interior
Health's backup routes to the East Kootenay go by Jasper and the Icefields
Parkway). The United States is left out: a delivery does not cross the
border. A way in more than one extract is read once.

Writes cache/graph.npz: intersections (nodes) and the roads between them
(edges), each edge with its length, an assumed travel time, its direction,
whether it is a ferry, its road class and its OSM way, and its shape.

OSM (ODbL) rather than the Digital Road Atlas, because the DRA is
"Access Only" in the BC Data Catalogue: routes drawn on it could not be
published. The road classes a delivery vehicle may use are stated in
DRIVABLE; tracks, paths and private roads are left out, and ferries are kept
and flagged.
"""
from __future__ import annotations

import math
import os
import sys
from array import array
from pathlib import Path

import numpy as np
import osmium

HERE = Path(__file__).resolve().parent
OUT = Path(os.environ.get("ROUTE_GRAPH", HERE / "cache" / "graph.npz"))  # ROUTE_GRAPH: try another graph

# km/h assumed where a way states no maxspeed. Display only: routing cost is length.
DRIVABLE = {
    "motorway": 100, "motorway_link": 60, "trunk": 90, "trunk_link": 50,
    "primary": 80, "primary_link": 50, "secondary": 70, "secondary_link": 40,
    "tertiary": 60, "tertiary_link": 40, "unclassified": 50, "residential": 40,
    "living_street": 20, "service": 20, "road": 40,
}
CLASS_CODE = {name: i for i, name in enumerate(sorted(DRIVABLE) + ["ferry"])}
FERRY_KMH = 20  # a crossing whose OSM way states no `duration`
NO_ACCESS = {"no", "private"}
VEHICLE_OK = {"yes", "designated", "destination", "permissive"}
SERVICE_SKIP = {"parking_aisle", "drive-through"}
# Kept in the graph but flagged: route_criticality.py leaves them out of delivery routes by default.
UNPAVED = {"unpaved", "gravel", "fine_gravel", "dirt", "ground", "compacted", "earth", "mud", "sand",
           "grass", "rock", "pebblestone", "woodchips", "clay"}


# Ferries that carry passengers only but whose OSM ways say nothing about vehicles. Checked by
# hand in December 2026 against each operator's own description; every other untagged ferry is
# kept, because most vehicle ferries (BC Ferries route 10, the inland ferries) state no tags.
PASSENGER_ONLY_FERRIES = {
    707676764: "Painter's Lodge to April Point, a lodge's passenger boat",
    1025936522: "Gold River to Critter Cove, a passenger and freight water taxi",
    435718450: "Maligne Lake Cruise, a sightseeing boat",
    626030726: "Maligne Lake Cruise, a sightseeing boat",
    24919450: "Canada-USA Border Cruise, a sightseeing boat",
    24919453: "Canada-USA Border Cruise, a sightseeing boat",
    24919462: "Canada-USA Border Cruise, a sightseeing boat",
}
CLOSED_FERRY_ACCESS = {"no", "private", "forestry", "customers", "agricultural", "delivery"}
FOOT_TAGS = {"yes", "designated", "customers", "permissive"}


def ferry_carries_cars(way_id: int, tags: osmium.osm.TagList) -> bool:
    """Whether a `route=ferry` way is one a delivery van can board.

    A stated motor tag decides. Without one, the way is left out when it is closed to the public
    (`access`), a rail or freight barge (`railway=ferry`, the Seaspan rail ferry across Georgia
    Strait), a walkway to a berth (`ferry=footway`), states only foot traffic, or is a known
    passenger boat; otherwise it is kept.
    """
    for key in ("motor_vehicle", "motorcar", "vehicle"):
        value = tags.get(key)
        if value in VEHICLE_OK:
            return True
        if value in {"no", "private"}:
            return False
    if tags.get("access") in CLOSED_FERRY_ACCESS:
        return False
    if "railway" in tags or tags.get("ferry") == "footway":
        return False
    if tags.get("foot") in FOOT_TAGS:
        return False
    return way_id not in PASSENGER_ONLY_FERRIES


def haversine_m(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    r = 6371008.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def duration_s(value: str | None) -> float:
    """OSM `duration` (H:MM or H:MM:SS, hours may pass 24) in seconds; NaN when absent or unreadable."""
    try:
        parts = [float(x) for x in (value or "").strip().split(":")]
    except ValueError:
        return math.nan
    if len(parts) not in (2, 3):
        return math.nan
    return parts[0] * 3600 + parts[1] * 60 + (parts[2] if len(parts) == 3 else 0)


def speed_of(tags: osmium.osm.TagList, default: float) -> float:
    value = tags.get("maxspeed", "")
    try:
        number = float(value.split()[0])
        return number * 1.609344 if "mph" in value else number
    except (ValueError, IndexError):
        return default


class Collector(osmium.SimpleHandler):
    def __init__(self) -> None:
        super().__init__()
        self.seen: set[int] = set()  # ways read from an earlier extract
        self.way_ids = array("q")
        self.way_class = array("b")
        self.way_oneway = array("b")  # 0 both, 1 forward, -1 backward
        self.way_speed = array("f")
        self.way_duration = array("d")  # ferries: the crossing's stated time in seconds, else NaN
        self.way_unpaved = array("b")
        self.way_start = array("q", [0])
        self.node_ids = array("q")
        self.lons = array("d")
        self.lats = array("d")
        self.names: list[str] = []

    def way(self, w: osmium.osm.Way) -> None:
        if w.id in self.seen:
            return
        self.seen.add(w.id)
        tags = w.tags
        highway = tags.get("highway")
        ferry = tags.get("route") == "ferry"
        if ferry:
            if not ferry_carries_cars(w.id, tags):
                return
            klass, speed, oneway = "ferry", FERRY_KMH, 0
        elif highway in DRIVABLE:
            if highway == "service" and tags.get("service") in SERVICE_SKIP:
                return
            access = tags.get("motor_vehicle") or tags.get("motorcar") or tags.get("vehicle") or tags.get("access")
            if access in NO_ACCESS and access not in VEHICLE_OK:
                return
            klass, speed = highway, speed_of(tags, DRIVABLE[highway])
            flag = tags.get("oneway", "")
            if flag in {"yes", "true", "1"}:
                oneway = 1
            elif flag == "-1":
                oneway = -1
            elif flag in {"no", "false", "0"}:
                oneway = 0
            else:
                oneway = 1 if highway in {"motorway", "motorway_link"} or tags.get("junction") == "roundabout" else 0
        else:
            return
        try:
            locations = [(n.ref, n.location.lon, n.location.lat) for n in w.nodes]
        except osmium.InvalidLocationError:
            locations = [(n.ref, n.location.lon, n.location.lat) for n in w.nodes if n.location.valid()]
        if len(locations) < 2:
            return
        for ref, lon, lat in locations:
            self.node_ids.append(ref)
            self.lons.append(lon)
            self.lats.append(lat)
        self.way_ids.append(w.id)
        self.way_class.append(CLASS_CODE[klass])
        self.way_oneway.append(oneway)
        self.way_speed.append(speed)
        self.way_duration.append(duration_s(tags.get("duration")) if ferry else math.nan)
        self.way_unpaved.append(int(not ferry and (tags.get("surface") in UNPAVED or "tracktype" in tags)))
        self.way_start.append(len(self.node_ids))
        self.names.append(tags.get("ref") or tags.get("name") or "")


def main(pbfs: list[str]) -> None:
    collector = Collector()
    for pbf in pbfs:
        collector.apply_file(pbf, locations=True, idx="flex_mem")
    node_ids = np.frombuffer(collector.node_ids, dtype=np.int64)
    lons_np = np.frombuffer(collector.lons, dtype=np.float64)
    lats_np = np.frombuffer(collector.lats, dtype=np.float64)
    starts = np.frombuffer(collector.way_start, dtype=np.int64)
    print(f"ways {len(collector.way_ids):,}, way nodes {len(node_ids):,}")

    # A graph node is a way's end or an OSM node shared by two or more ways.
    unique, inverse, counts = np.unique(node_ids, return_inverse=True, return_counts=True)
    is_graph = counts > 1
    is_graph[inverse[starts[:-1]]] = True
    is_graph[inverse[starts[1:] - 1]] = True
    graph_index = np.full(len(unique), -1, dtype=np.int64)
    graph_index[is_graph] = np.arange(int(is_graph.sum()))
    node_lon = np.zeros(int(is_graph.sum()))
    node_lat = np.zeros(int(is_graph.sum()))
    on_graph = is_graph[inverse]
    node_lon[graph_index[inverse[on_graph]]] = lons_np[on_graph]
    node_lat[graph_index[inverse[on_graph]]] = lats_np[on_graph]
    # Plain lists: the per-point loop below is several times faster on them than on numpy scalars.
    lons, lats = lons_np.tolist(), lats_np.tolist()
    graph_of = graph_index[inverse].tolist()

    edge_u, edge_v, edge_len, edge_time = array("q"), array("q"), array("d"), array("d")
    edge_oneway, edge_class, edge_way, edge_geom_start = array("b"), array("b"), array("q"), array("q", [0])
    edge_unpaved = array("b")
    geom_lon, geom_lat = array("d"), array("d")
    for w in range(len(collector.way_ids)):
        a, b = int(starts[w]), int(starts[w + 1])
        speed = collector.way_speed[w]
        duration = collector.way_duration[w]
        way_length = sum(haversine_m(lons[i - 1], lats[i - 1], lons[i], lats[i]) for i in range(a + 1, b)) \
            if math.isfinite(duration) else 0.0
        start = a
        length = 0.0
        for i in range(a + 1, b):
            length += haversine_m(lons[i - 1], lats[i - 1], lons[i], lats[i])
            if graph_of[i] >= 0 or i == b - 1:
                u, v = graph_of[start], graph_of[i]
                if u != v or length > 0:
                    edge_u.append(int(u))
                    edge_v.append(int(v))
                    edge_len.append(length)
                    if way_length > 0:  # a ferry with a stated crossing time, shared by its edges
                        edge_time.append(duration * length / way_length)
                    else:
                        edge_time.append(length / (speed / 3.6) if speed > 0 else math.inf)
                    edge_oneway.append(collector.way_oneway[w])
                    edge_class.append(collector.way_class[w])
                    edge_unpaved.append(collector.way_unpaved[w])
                    edge_way.append(w)
                    geom_lon.extend(lons[start:i + 1])
                    geom_lat.extend(lats[start:i + 1])
                    edge_geom_start.append(len(geom_lon))
                start, length = i, 0.0
    print(f"graph nodes {len(node_lon):,}, edges {len(edge_u):,}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        OUT,
        node_lon=node_lon, node_lat=node_lat,
        edge_u=np.frombuffer(edge_u, np.int64), edge_v=np.frombuffer(edge_v, np.int64),
        edge_len=np.frombuffer(edge_len, np.float64), edge_time=np.frombuffer(edge_time, np.float64),
        edge_oneway=np.frombuffer(edge_oneway, np.int8), edge_class=np.frombuffer(edge_class, np.int8),
        edge_unpaved=np.frombuffer(edge_unpaved, np.int8),
        edge_way=np.frombuffer(edge_way, np.int64),
        way_osm_id=np.frombuffer(collector.way_ids, np.int64), edge_geom_start=np.frombuffer(edge_geom_start, np.int64),
        geom_lon=np.frombuffer(geom_lon, np.float64), geom_lat=np.frombuffer(geom_lat, np.float64),
        class_names=np.array(sorted(CLASS_CODE, key=CLASS_CODE.get)),
        way_names=np.array(collector.names),
    )
    print(f"wrote {OUT} ({OUT.stat().st_size / 1e6:.0f} MB)")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    main(sys.argv[1:])
