#!/usr/bin/env python3
"""Delivery route criticality for each BC health authority.

    python3 route_criticality.py [--authority Interior ...] [--destinations FILE] [--out DIR]

For every origin-destination (OD) pair, after Interior Health's method:

1. Route 1 is the shortest road route (by length, as IH's figures are).
2. Along route 1 a closure is tried every CANDIDATE_SPACING_M: the road
   between two intersections at that point is closed in both directions and
   the shortest detour found. Its length is that point's road importance.
   The point with the longest finite detour is route 1's critical point.
3. Route 2 avoids route 1's critical point; step 2 is repeated on it.
4. Route 3 avoids both critical points.

A closure that leaves no route at all is kept as "no alternative" (a single
road in), never as a large number, and is never chosen as the critical point,
because no route 2 could avoid it. Ferries are routed over and flagged but
never closed. A ferry costs the search more than its length (FERRY_ROAD_KMH,
ferry_waits.json): by length alone the shortest route takes a small ferry to save
a few kilometres (Brentwood Bay-Mill Bay instead of the Malahat) or a
day-long seasonal sailing instead of a highway (Port Hardy-Bella Coola).
Reported lengths are always real kilometres, ferries included. Every result is a model of public road data with stated
assumptions, not the health authority's own analysis.

Routes use paved roads, numbered BC highways and the gravel roads the BC
Ministry of Transportation maintains (--network moti, the default: Interior
Health's own routes keep to that network), in BC, the Yukon and Alberta.

Inputs: cache/graph.npz (build_graph.py), cache/moti/edge_moti-*.npz
(moti_roads.py), output/origins.geojson and output/destinations.geojson
(fetch_sources.py).
"""
from __future__ import annotations

import argparse
import os
import heapq
import json
import math
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.spatial import cKDTree
from shapely.geometry import LineString, mapping

HERE = Path(__file__).resolve().parent
GRAPH = Path(os.environ.get("ROUTE_GRAPH", HERE / "cache" / "graph.npz"))  # as in build_graph.py
CANDIDATE_SPACING_M = 2000
SNAP_WARN_M = 1000
SAME_SITE_M = 300
# A detour longer than this is reported as no practical alternative (and the search stops there).
DETOUR_CAP_FACTOR = 3.0
DETOUR_CAP_MIN_M = 1_000_000
# A ferry crossing is costed as the road a van would cover in its time plus a wait at the terminal.
FERRY_ROAD_KMH = 80.0
# The wait at each boarding comes from the crossing's schedule (ferry_waits.json); --ferry-wait H
# sets one wait for every crossing instead (0 is Interior Health's figure: no wait).
FERRY_WAITS = HERE / "ferry_waits.json"
FERRY_WAIT_H: float | None = None
SIMPLIFY_DEG = 0.0002  # about 15-20 m in BC; display geometry only
BUDGET = object()  # A* gave up: the detour is long, finish it with detour_length
ASTAR_MAX_POPS = 20_000
BLOCKED_M = 1e13
CLOSURE_RADIUS_M = 0.0  # --closure-radius: 0 closes the one road
CANDIDATES = "junctions"  # --candidates: every stretch between junctions, every CANDIDATE_SPACING_M, or closed roads
TIE_M = 100.0  # closures whose detours cost within this of the worst are one critical stretch
TIE_MAX_STRETCHES = 60  # how far the critical stretch is followed each way, in stretches between junctions
BYPASS_MAX_POPS = 20_000  # the local search that rules a stretch out without routing the whole trip
RANK_LABELS = {
    1: "Primary (shortest route)",
    2: "Secondary (shortest route avoiding route 1's critical point)",
    3: "Tertiary (shortest route avoiding both critical points)",
}


# Unpaved roads kept on each network, by OSM class. Paved roads are always kept, and so is a
# numbered BC highway (a "BC " ref) whatever its surface.
NETWORKS = {
    "paved": ("trunk", "primary"),
    # The larger gravel connectors (OSM secondary and tertiary, with their links) but not
    # unclassified, residential or service roads, where most forest spurs sit.
    "connectors": ("trunk", "primary", "secondary", "secondary_link", "tertiary", "tertiary_link"),
    "all": (),
    # Paved roads, BC highways and the gravel roads the Ministry of Transportation maintains
    # (moti_roads.py), but no forest service or other resource road.
    "moti": ("trunk", "primary"),
    # As moti, less the gravel MoTI roads with no winter or no summer maintenance (class F or 8).
    "year-round": ("trunk", "primary"),
}
MOTI_DIR = Path(__file__).resolve().parent / "cache" / "moti"  # edge_moti-<graph fingerprint>.npz


def ferry_wait_table() -> tuple[dict[str, float | None], float, float]:
    """Each listed crossing's wait in hours (None: no interval read), the default and the on-demand wait."""
    data = json.loads(FERRY_WAITS.read_text())
    on_demand_h = data["on_demand_wait_min"] / 60
    table: dict[str, float | None] = {}
    for crossing in data["crossings"]:
        if crossing.get("on_demand"):
            hours = on_demand_h
        elif crossing.get("interval_min") is None:
            hours = None
        else:
            hours = (crossing["interval_min"] / 2 + (crossing.get("check_in_min") or 0)) / 60
        for name in crossing["names"]:
            table[name] = hours
    return table, float(data["default_wait_h"]), on_demand_h


def ferry_boarding_waits(graph: "Graph", eu: np.ndarray, ev: np.ndarray, ferry: np.ndarray,
                         road_node: np.ndarray, arc_from: np.ndarray, arc_edge: np.ndarray):
    """Hours of terminal wait on each arc, and the wait used for each crossing by name.

    A crossing ferry_waits.json lists is charged on the arcs that board it: leaving a node a road
    or another ferry reaches. A ferry way it does not list is a berth approach or link when it
    meets a listed crossing (the crossing charges the wait), and otherwise its own crossing,
    charged the default wait on leaving a road. A stop at an intermediate terminal counts as a
    new boarding: the search cannot tell a through sailing from a change of ship.
    """
    table, default_h, _ = ferry_wait_table()
    names = graph.way_names
    edges = np.nonzero(ferry)[0]
    name_of = {int(e): str(names[graph.edge_way[e]]) for e in edges}
    parent: dict[int, int] = {}

    def find(x: int) -> int:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    meeting: dict[int, set[str]] = defaultdict(set)
    for e in edges:
        u, v = int(eu[e]), int(ev[e])
        parent[find(u)] = find(v)
        meeting[u].add(name_of[int(e)])
        meeting[v].add(name_of[int(e)])
    with_crossing = {find(int(eu[e])) for e in edges if name_of[int(e)] in table}
    wait = np.zeros(len(arc_edge))
    used: dict[str, float] = {}
    for k in np.nonzero(ferry[arc_edge])[0]:
        e, a = int(arc_edge[k]), int(arc_from[k])
        name = name_of[e]
        if name in table:
            boards = bool(road_node[a]) or bool(meeting[a] - {name})
            hours = default_h if table[name] is None else table[name]
        elif find(a) in with_crossing:
            continue
        else:
            boards, hours = bool(road_node[a]), default_h
        if FERRY_WAIT_H is not None:
            hours = FERRY_WAIT_H
        if boards:
            wait[k] = hours
            used[name or "unnamed ferry"] = round(hours, 2)
    return wait, used


class Graph:
    def __init__(self, path: Path, *, paved_only: bool = False, network: str | None = None) -> None:
        g = np.load(path)
        self.node_lon, self.node_lat = g["node_lon"], g["node_lat"]
        eu, ev, el = g["edge_u"], g["edge_v"], g["edge_len"]
        oneway, eclass = g["edge_oneway"], g["edge_class"]
        self.edge_class, self.edge_way = eclass, g["edge_way"]
        self.class_names = [str(c) for c in g["class_names"]]
        self.way_names = g["way_names"]
        self.geom_start, self.geom_lon, self.geom_lat = g["edge_geom_start"], g["geom_lon"], g["geom_lat"]
        self.edge_len = el
        self.fingerprint = Graph.fingerprint_of(g)
        self.ferry_class = self.class_names.index("ferry")
        network = network or ("paved" if paved_only else "all")
        if network not in NETWORKS:
            raise ValueError(f"network must be one of {sorted(NETWORKS)}")
        self.network = network
        self.paved_only = network != "all"
        n = len(self.node_lon)
        usable = np.ones(len(eu), bool)
        if self.paved_only:
            # A numbered provincial highway stays in where it is gravel (BC 20's Hill, BC 51, BC 52):
            # it is the public road in, maintained year-round. Other unpaved roads are left out,
            # except, on the connectors network, the gravel roads OSM classes secondary or tertiary.
            kept = [self.class_names.index(c) for c in NETWORKS[network]]
            highway = np.char.startswith(self.way_names.astype(str), "BC ")[self.edge_way] | np.isin(eclass, kept)
            usable = (g["edge_unpaved"] == 0) | highway
            if network in ("moti", "year-round"):
                path = MOTI_DIR / f"edge_moti-{self.fingerprint}.npz"
                if not path.exists():
                    raise SystemExit(f"--network moti needs {path.name}: run moti_roads.py fetch (once), then match")
                moti = np.load(path)
                kept = moti["moti"] | moti["moti_paved"]
                if network == "year-round":
                    if "winter" not in moti.files:
                        raise SystemExit(f"--network year-round needs maintenance classes: run moti_roads.py fetch, then match")
                    kept &= (moti["winter"] != "F") & (moti["summer"] != "8")
                usable |= kept
        # Gravel MoTI roads with no winter or no summer maintenance, reported on each route (seasonal_km).
        self.seasonal = np.zeros(len(eu), bool)
        moti_path = MOTI_DIR / f"edge_moti-{self.fingerprint}.npz"
        if moti_path.exists() and "winter" in np.load(moti_path).files:
            m = np.load(moti_path)
            self.seasonal = (g["edge_unpaved"] == 1) & m["moti"] & ~m["moti_paved"] & ((m["winter"] == "F") | (m["summer"] == "8"))
        # Roads meeting at each node, on this network: a node with two is no junction.
        self.degree = np.bincount(eu[usable], minlength=n) + np.bincount(ev[usable], minlength=n)
        fwd = (oneway >= 0) & usable
        bwd = (oneway <= 0) & usable
        edge_ids = np.arange(len(eu))
        arc_from = np.concatenate([eu[fwd], ev[bwd]])
        arc_to = np.concatenate([ev[fwd], eu[bwd]])
        arc_edge = np.concatenate([edge_ids[fwd], edge_ids[bwd]])
        arc_reversed = np.concatenate([np.zeros(fwd.sum(), bool), np.ones(bwd.sum(), bool)])
        order = np.lexsort((arc_to, arc_from))
        arc_from, arc_to, arc_edge, arc_reversed = arc_from[order], arc_to[order], arc_edge[order], arc_reversed[order]
        self.arc_from, self.arc_to, self.arc_edge, self.arc_reversed = arc_from, arc_to, arc_edge, arc_reversed
        by_edge = np.argsort(arc_edge, kind="stable")
        self.edge_arc_order = by_edge
        self.edge_arc_ptr = np.searchsorted(arc_edge[by_edge], np.arange(len(eu) + 1))
        self.indptr = np.searchsorted(arc_from, np.arange(n + 1))
        # Search cost: length, except that a ferry costs its crossing time as road, and a terminal wait
        # once a boarding (ferry_boarding_waits). OSM draws one crossing as several ferry ways (berth
        # approaches, the crossing, short links), so a wait charged per way was charged three or four
        # times at a BC Ferries terminal.
        is_ferry = eclass == self.ferry_class
        self.is_ferry = is_ferry
        self.zero_h = None  # a zero heuristic, made on first use: A* as plain Dijkstra
        cost = np.where(is_ferry, np.maximum(g["edge_time"] * FERRY_ROAD_KMH / 3.6, el), el)
        self.edge_cost = cost
        road = usable & ~is_ferry
        road_node = np.zeros(n, bool)
        road_node[eu[road]] = True
        road_node[ev[road]] = True
        wait_h, self.ferry_waits = ferry_boarding_waits(self, eu, ev, usable & is_ferry, road_node, arc_from, arc_edge)
        weight = cost[arc_edge] + wait_h * 3600 * FERRY_ROAD_KMH / 3.6
        # Plain lists for the A* loop.
        self.l_indptr = self.indptr.tolist()
        self.l_to = arc_to.tolist()
        self.l_w = weight.tolist()
        self.l_len = el[arc_edge].tolist()  # plain length, for matching geometry (closures.py)
        self.l_edge = arc_edge.tolist()
        # Parallel arcs between one pair of nodes are summed by scipy; keep the shortest for it.
        key = arc_from.astype(np.int64) * n + arc_to
        uniq, first = np.unique(key, return_index=True)
        best = np.minimum.reduceat(weight, first)
        self.simple = csr_matrix((best, (uniq // n, uniq % n)), shape=(n, n))
        self.simple_t = self.simple.T.tocsr()
        _, labels = connected_components(self.simple, directed=True, connection="strong")
        main = np.bincount(labels).argmax()
        self.routable = np.flatnonzero(labels == main)
        lat0 = math.radians(54.0)
        self.kx = math.cos(lat0)
        self.tree = cKDTree(np.c_[self.node_lon[self.routable] * self.kx, self.node_lat[self.routable]])
        # Edge midpoints (between end nodes), for closing every road round a point (--closure-radius).
        self.edge_tree = cKDTree(np.c_[(self.node_lon[eu] + self.node_lon[ev]) / 2 * self.kx,
                                       (self.node_lat[eu] + self.node_lat[ev]) / 2])
        print(f"graph: {n:,} nodes, {len(arc_to):,} arcs, {len(self.routable):,} in the main connected network")

    @staticmethod
    def fingerprint_of(g) -> str:
        import hashlib
        return hashlib.sha1(g["edge_u"].tobytes() + g["edge_v"].tobytes() + g["edge_len"].tobytes()).hexdigest()[:16]

    def snap(self, lon: float, lat: float) -> tuple[int, float]:
        _, i = self.tree.query([lon * self.kx, lat])
        node = int(self.routable[i])
        return node, haversine_m(lon, lat, self.node_lon[node], self.node_lat[node])

    def distance_to(self, target: int) -> list[float]:
        return dijkstra(self.simple_t, indices=target).tolist()

    def astar(self, source: int, target: int, h: list[float], blocked: set[int],
              limit: float = math.inf, max_pops: int | None = None):
        """Shortest path avoiding blocked edges; h is the distance to target with nothing closed."""
        indptr, to, w, edge = self.l_indptr, self.l_to, self.l_w, self.l_edge
        g = {source: 0.0}
        via: dict[int, tuple[int, int]] = {}
        heap = [(h[source], source)]
        done = set()
        while heap:
            f, u = heapq.heappop(heap)
            if u in done:
                continue
            if f > limit:
                return None
            if max_pops is not None and len(done) >= max_pops:
                return BUDGET
            if u == target:
                arcs, node = [], u
                while node != source:
                    prev, arc = via[node]
                    arcs.append(arc)
                    node = prev
                return g[u], arcs[::-1]
            done.add(u)
            gu = g[u]
            for a in range(indptr[u], indptr[u + 1]):
                if edge[a] in blocked:
                    continue
                v = to[a]
                hv = h[v]
                if hv == math.inf:
                    continue
                nd = gu + w[a]
                if nd < g.get(v, math.inf):
                    g[v] = nd
                    via[v] = (u, a)
                    heapq.heappush(heap, (nd + hv, v))
        return None

    def closure(self, edge: int) -> set[int]:
        """The roads one closure shuts: the edge, and with CLOSURE_RADIUS_M every road whose middle lies that close."""
        if CLOSURE_RADIUS_M <= 0:
            return {edge}
        u, v = int(self.arc_from[self.edge_arc_order[self.edge_arc_ptr[edge]]]), int(self.arc_to[self.edge_arc_order[self.edge_arc_ptr[edge]]])
        x = (self.node_lon[u] + self.node_lon[v]) / 2 * self.kx
        y = (self.node_lat[u] + self.node_lat[v]) / 2
        near = self.edge_tree.query_ball_point([x, y], CLOSURE_RADIUS_M / 111_320)
        return {edge, *map(int, near)}

    def path_length(self, arcs: list[int]) -> float:
        """Real length of a path in metres, ferries at their length."""
        return float(sum(self.edge_len[self.l_edge[a]] for a in arcs))

    def detour_length(self, source: int, target: int, blocked: set[int], limit: float) -> tuple[float, float] | None:
        """Cheapest detour avoiding blocked edges, in compiled code: for detours too long for A*.

        Returns (search cost, real length), both in metres."""
        data, indptr, indices = self.simple.data, self.simple.indptr, self.simple.indices
        saved = []
        for edge in blocked:
            for arc in self.edge_arc_order[self.edge_arc_ptr[edge]:self.edge_arc_ptr[edge + 1]]:
                u, v = int(self.arc_from[arc]), int(self.arc_to[arc])
                alt = min((self.l_w[a] for a in range(self.l_indptr[u], self.l_indptr[u + 1])
                           if self.l_to[a] == v and self.l_edge[a] not in blocked), default=BLOCKED_M)
                pos = indptr[u] + int(np.searchsorted(indices[indptr[u]:indptr[u + 1]], v))
                saved.append((pos, data[pos]))
                data[pos] = alt
        try:
            dists, pred = dijkstra(self.simple, indices=source, limit=limit, return_predecessors=True)
        finally:
            for pos, value in reversed(saved):
                data[pos] = value
        dist = dists[target]
        if not math.isfinite(dist) or dist >= BLOCKED_M:
            return None
        length, node = 0.0, target
        while node != source:
            prev = int(pred[node])
            arc = min((a for a in range(self.l_indptr[prev], self.l_indptr[prev + 1])
                       if self.l_to[a] == node and self.l_edge[a] not in blocked), key=lambda a: self.l_w[a])
            length += float(self.edge_len[self.l_edge[arc]])
            node = prev
        return float(dist), length

    def arc_coords(self, arc: int) -> list[tuple[float, float]]:
        e = int(self.arc_edge[arc])
        a, b = self.geom_start[e], self.geom_start[e + 1]
        coords = list(zip(self.geom_lon[a:b].tolist(), self.geom_lat[a:b].tolist()))
        return coords[::-1] if self.arc_reversed[arc] else coords

    def path_line(self, arcs: list[int]) -> list[tuple[float, float]]:
        coords: list[tuple[float, float]] = []
        for arc in arcs:
            part = self.arc_coords(arc)
            coords.extend(part[1:] if coords else part)
        return coords

    def edge_label(self, edge: int) -> str:
        name = str(self.way_names[int(self.edge_way[edge])])
        return name or self.class_names[int(self.edge_class[edge])]


def haversine_m(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    r = 6371008.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


CLOSED_EDGES: set[int] | None = None  # set by --candidates closures
CLOSURES: dict[int, dict] = {}  # DriveBC closures by edge, from closures.py on the same graph
CLOSURE_FIELDS = ["hazard_closures", "all_closures", "first_year", "last_year"]
HAZARD_GROUPS = ["smoke", "fire", "landslide", "flooding", "snow_avalanche_cold", "wind_weather"]  # closures.py


def load_closures(graph: "Graph") -> None:
    """Closure history per road, joined only when closures.py counted it on this very graph."""
    report_path = HERE / "output" / "closures-report.json"
    layer = HERE / "output" / "closures-by-road.geojson"
    if not (report_path.exists() and layer.exists()):
        print("closure history: none (run closures.py)")
        return
    report = json.loads(report_path.read_text())
    if report.get("graph_fingerprint") != graph.fingerprint:
        print("closure history: left out, closures.py ran on another graph; run it again")
        return
    for f in json.loads(layer.read_text())["features"]:
        p = f["properties"]
        groups = {k[:-len("_closures")]: v for k, v in p.items()
                  if k.endswith("_closures") and k not in ("all_closures", "hazard_closures", "other_closures")}
        top = max(groups, key=groups.get) if any(groups.values()) else None
        CLOSURES[int(p["edge"])] = {**{k: p[k] for k in CLOSURE_FIELDS},
                                    "hazard_days": sum(p[f"{g}_days"] for g in HAZARD_GROUPS), "main_hazard": top}
    print(f"closure history: {len(CLOSURES):,} roads, {report['years'][0]}-{report['years'][1]}")


def candidates(graph: Graph, arcs: list[int]) -> list[tuple[int, float]]:
    """Roads (edges) to close along the route, with their chainage.

    By default one every CANDIDATE_SPACING_M. With --candidates closures, as
    Interior Health did: every road on the route with a recorded hazard closure.
    """
    picked: list[tuple[int, float]] = []
    seen: set[int] = set()
    chainage, next_at = 0.0, CANDIDATE_SPACING_M / 2
    if CLOSED_EDGES is not None:
        for arc in arcs:
            edge = int(graph.arc_edge[arc])
            length = float(graph.edge_len[edge])
            if edge in CLOSED_EDGES and edge not in seen:
                picked.append((edge, chainage + length / 2))
                seen.add(edge)
            chainage += length
        return picked
    for arc in arcs:
        edge = int(graph.arc_edge[arc])
        length = float(graph.edge_len[edge])
        while chainage + length >= next_at:
            if edge not in seen and graph.edge_class[edge] != graph.ferry_class:
                picked.append((edge, chainage + length / 2))
                seen.add(edge)
            next_at += CANDIDATE_SPACING_M
        chainage += length
    return picked


def edge_midpoint(graph: Graph, edge: int) -> tuple[float, float]:
    a, b = graph.geom_start[edge], graph.geom_start[edge + 1]
    line = LineString(list(zip(graph.geom_lon[a:b].tolist(), graph.geom_lat[a:b].tolist())))
    point = line.interpolate(0.5, normalized=True)
    return round(point.x, 5), round(point.y, 5)


def ferry_km(graph: Graph, arcs: list[int]) -> float:
    return sum(float(graph.edge_len[graph.arc_edge[a]]) for a in arcs
               if graph.edge_class[graph.arc_edge[a]] == graph.ferry_class) / 1000


def importance(graph, source, target, h, arcs, base, base_len, closed, od, rank, out):
    """Close each candidate in turn; record its detour; return the critical edge.

    base is the route's search cost, base_len its real length. The critical
    point is the closure that costs most; the lengths reported are real."""
    critical, critical_extra = None, -1.0
    limit = max(DETOUR_CAP_FACTOR * base, base + DETOUR_CAP_MIN_M)
    for edge, chainage in candidates(graph, arcs):
        blocked = closed | graph.closure(edge)
        found = graph.astar(source, target, h, blocked, limit=limit, max_pops=ASTAR_MAX_POPS)
        if found is BUDGET:
            detour = graph.detour_length(source, target, blocked, limit)
            found = None if detour is None else (detour[0], None, detour[1])
        elif found is not None:
            found = (found[0], found[1], graph.path_length(found[1]))
        lon, lat = edge_midpoint(graph, edge)
        # Compact: one of these per 2 km of every route. The pair is (origin_id, destination_id).
        props = {"origin_id": od[0], "destination_id": od[1], "route_rank": rank,
                 "chainage_km": round(chainage / 1000, 1), "road": graph.edge_label(edge)}
        closures = CLOSURES.get(edge)
        if closures:
            props["hazard_closures"] = closures["hazard_closures"]
        if found is None:
            props["extra_km"] = None  # no practical alternative (see the report's method)
        else:
            extra = (found[0] - base) / 1000
            props["extra_km"] = round((found[2] - base_len) / 1000, 1)
            if extra > critical_extra:
                critical, critical_extra = (edge, chainage, found, blocked), extra
        out.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]}, "properties": props})
    if critical is not None and critical[2][1] is None:
        edge, chainage, _, blocked = critical
        cost, path = graph.astar(source, target, h, blocked, limit=limit)
        critical = (edge, chainage, (cost, path, graph.path_length(path)), blocked)
    return None if critical is None else critical[:3]


def stretches(graph: Graph, arcs: list[int], target: int) -> list[dict]:
    """The route cut at junctions: runs of roads whose inner nodes join nothing else.

    Every path through a run uses all of it, so closing any one of its roads closes the run: one
    closure a run tries every place on the route, short stretches between close junctions included."""
    out, run, chainage = [], [], 0.0
    for arc in arcs:
        edge = int(graph.arc_edge[arc])
        length = float(graph.edge_len[edge])
        run.append((arc, edge, chainage, length))
        chainage += length
        v = int(graph.arc_to[arc])
        if graph.degree[v] != 2 or v == target:
            roads = [r for r in run if not graph.is_ferry[r[1]]]
            if roads:  # ferries are never closed
                mid = (run[0][2] + chainage) / 2
                rep_edge = min(roads, key=lambda r: abs(r[2] + r[3] / 2 - mid))[1]
                out.append({"from_m": run[0][2], "to_m": chainage, "u": int(graph.arc_from[run[0][0]]), "v": v,
                            "arcs": [r[0] for r in run], "edges": {r[1] for r in run}, "edge": rep_edge,
                            "cost": sum(graph.l_w[r[0]] for r in run)})
            run = []
    return out


def importance_by_stretch(graph, source, target, h, arcs, base, base_len, closed, od, rank, out):
    """As importance(), closing each stretch between junctions once (CANDIDATES "junctions").

    The importance points stay one every CANDIDATE_SPACING_M, at the detour of the stretch they lie
    on. A stretch no sample lands on is first tried locally: if the roads round it, from one end to
    the other, cost no more than the worst detour found so far, closing it cannot be worse, and the
    whole trip is not routed. The critical stretch is the run of stretches whose detours cost within
    TIE_M of the worst; it is closed at its middle for the next route."""
    if CLOSURE_RADIUS_M > 0:
        raise SystemExit("--candidates junctions closes one road; use --candidates spacing with --closure-radius")
    limit = max(DETOUR_CAP_FACTOR * base, base + DETOUR_CAP_MIN_M)
    runs = stretches(graph, arcs, target)
    if not runs:
        return None
    exact: dict[int, tuple | None] = {}  # run index -> (cost, path or None, length) or None (no alternative)
    bound: dict[int, float] = {}  # run index -> an upper bound on its extra cost

    def detour(i):
        if i not in exact:
            blocked = closed | {runs[i]["edge"]}
            found = graph.astar(source, target, h, blocked, limit=limit, max_pops=ASTAR_MAX_POPS)
            if found is BUDGET:
                d = graph.detour_length(source, target, blocked, limit)
                found = None if d is None else (d[0], None, d[1])
            elif found is not None:
                found = (found[0], found[1], graph.path_length(found[1]))
            exact[i] = found
        return exact[i]

    def extra(i):
        found = detour(i)
        return None if found is None else found[0] - base

    def ruled_out(i, best):
        """Whether the roads round stretch i, end to end, show its detour costs no more than best."""
        r = runs[i]
        if r["u"] == r["v"]:
            return False
        if graph.zero_h is None:
            graph.zero_h = [0.0] * len(graph.node_lon)
        found = graph.astar(r["u"], r["v"], graph.zero_h, closed | r["edges"], limit=r["cost"] + best,
                            max_pops=BYPASS_MAX_POPS)
        if found is None or found is BUDGET:
            return False
        bound[i] = found[0] - r["cost"]
        return bound[i] <= best

    # Samples every CANDIDATE_SPACING_M: each is routed, and each is an importance point.
    sampled, chainage, next_at, at = {}, 0.0, CANDIDATE_SPACING_M / 2, 0
    for arc in arcs:
        edge = int(graph.arc_edge[arc])
        length = float(graph.edge_len[edge])
        while chainage + length >= next_at:
            while at < len(runs) and runs[at]["to_m"] < next_at:
                at += 1
            if at < len(runs) and edge in runs[at]["edges"] and edge not in sampled:
                sampled[edge] = (at, chainage + length / 2)
            next_at += CANDIDATE_SPACING_M
        chainage += length
    for edge, (i, ch) in sampled.items():
        found = detour(i)
        lon, lat = edge_midpoint(graph, edge)
        props = {"origin_id": od[0], "destination_id": od[1], "route_rank": rank,
                 "chainage_km": round(ch / 1000, 1), "road": graph.edge_label(edge)}
        closures = CLOSURES.get(edge)
        if closures:
            props["hazard_closures"] = closures["hazard_closures"]
        props["extra_km"] = None if found is None else round((found[2] - base_len) / 1000, 1)
        out.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]}, "properties": props})
    best = max((x for x in (extra(i) for i in exact) if x is not None), default=-1.0)
    for i in range(len(runs)):
        if i in exact or ruled_out(i, best):
            continue
        x = extra(i)
        if x is not None and x > best:
            best = x
    worst = [i for i in exact if exact[i] is not None and exact[i][0] - base >= best - 1e-6]
    if not worst:
        return None
    first = min(worst)
    lo = hi = first

    def tied(i):
        if bound.get(i, math.inf) < best - TIE_M:
            return False
        if i not in exact and ruled_out(i, best - TIE_M - 1.0):
            return False
        x = extra(i)
        return x is not None and x >= best - TIE_M
    while lo > 0 and first - lo < TIE_MAX_STRETCHES and tied(lo - 1):
        lo -= 1
    while hi < len(runs) - 1 and hi - first < TIE_MAX_STRETCHES and tied(hi + 1):
        hi += 1
    from_m, to_m = runs[lo]["from_m"], runs[hi]["to_m"]
    mid = (from_m + to_m) / 2
    middle = min(range(lo, hi + 1), key=lambda i: abs((runs[i]["from_m"] + runs[i]["to_m"]) / 2 - mid))
    found = detour(middle)
    if found is None:
        middle, found = first, detour(first)
    if found[1] is None:
        cost, path = graph.astar(source, target, h, closed | {runs[middle]["edge"]}, limit=limit)
        found = (cost, path, graph.path_length(path))
    stretch_arcs = [a for i in range(lo, hi + 1) for a in runs[i]["arcs"]]
    return runs[middle]["edge"], (runs[middle]["from_m"] + runs[middle]["to_m"]) / 2, found[:3], {
        "from_m": from_m, "to_m": to_m, "arcs": stretch_arcs}


def closure_exposure(graph: Graph, arcs: list[int]) -> dict:
    """How much of a route runs on roads DriveBC has closed for a hazard, and its most-closed stretch."""
    if not CLOSURES:
        return {}
    edges = {int(graph.arc_edge[a]) for a in arcs}
    closed = [e for e in edges if CLOSURES.get(e, {}).get("hazard_closures")]
    worst = max(closed, key=lambda e: CLOSURES[e]["hazard_closures"], default=None)
    return {"km_on_closed_roads": round(sum(float(graph.edge_len[e]) for e in closed) / 1000, 1),
            "most_closed_road": None if worst is None else {"road": graph.edge_label(worst), **CLOSURES[worst]}}


def route_feature(graph, arcs, length, od, origin, dest, rank, closed):
    line = LineString(graph.path_line(arcs)).simplify(SIMPLIFY_DEG, preserve_topology=False)
    geometry = mapping(line)
    geometry["coordinates"] = [[round(x, 5), round(y, 5)] for x, y in geometry["coordinates"]]
    return {"type": "Feature", "geometry": geometry, "properties": {
        "od_route": od, "origin_id": origin["origin_id"], "origin": origin["name"],
        "destination_id": dest["facility_id"], "destination": dest["name"], "destination_kind": dest.get("kind"),
        "route_rank": rank, "route_label": RANK_LABELS[rank], "length_km": round(length / 1000, 1),
        "ferry_km": round(ferry_km(graph, arcs), 1), **seasonal(graph, arcs),
        "closed_roads": len(closed), **closure_exposure(graph, arcs)}}


def seasonal(graph: Graph, arcs: list[int]) -> dict:
    """Kilometres on gravel roads MoTI does not maintain in winter or in summer, and their names."""
    edges = [graph.l_edge[a] for a in arcs if graph.seasonal[graph.l_edge[a]]]
    km: dict[str, float] = {}
    for e in edges:
        name = str(graph.way_names[graph.edge_way[e]]) or "unnamed road"
        km[name] = km.get(name, 0.0) + graph.edge_len[e] / 1000
    return {"seasonal_km": round(sum(km.values()), 1),
            "seasonal_roads": "; ".join(n for n, _ in sorted(km.items(), key=lambda kv: -kv[1]) if km[n] >= 1) or None}


def run(paved: Graph, origins: list[dict], destinations: list[dict], authorities: list[str] | None, out_dir: Path,
        full: Graph | None = None) -> None:
    """Route every pair on `paved`; a pair whose site no paved road reaches goes on `full` (all roads), flagged."""
    by_ha: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    report: dict[str, dict] = defaultdict(lambda: {"od_pairs": 0, "routed": 0, "unreachable": [], "snap_warnings": []})
    snapped: dict[tuple[int, float, float], tuple[int, float]] = {}

    def snap(g: Graph, feature):
        lon, lat = feature["geometry"]["coordinates"]
        key = (id(g), lon, lat)
        if key not in snapped:
            snapped[key] = g.snap(lon, lat)
        return snapped[key]

    started = time.time()
    for origin_f in origins:
        origin = origin_f["properties"]
        ha = origin["health_authority"]
        if authorities and ha not in authorities:
            continue
        for dest_f in destinations:
            dest = dest_f["properties"]
            if dest.get("health_authority") != ha:
                continue
            olon, olat = origin_f["geometry"]["coordinates"]
            dlon, dlat = dest_f["geometry"]["coordinates"]
            if haversine_m(olon, olat, dlon, dlat) < SAME_SITE_M:
                continue
            od = f"{origin['name']} - {dest['name']}"
            report[ha]["od_pairs"] += 1
            graph, network = paved, None
            (source, source_off), (target, target_off) = snap(paved, origin_f), snap(paved, dest_f)
            if max(source_off, target_off) > SNAP_WARN_M and full is not None and full is not paved:
                (s2, s2_off), (t2, t2_off) = snap(full, origin_f), snap(full, dest_f)
                if max(s2_off, t2_off) < max(source_off, target_off):
                    far = origin["name"] if source_off > target_off else dest["name"]
                    graph, network = full, f"all roads: no paved road reaches {far}"
                    (source, source_off), (target, target_off) = (s2, s2_off), (t2, t2_off)
            for name, off in ((origin["name"], source_off), (dest["name"], target_off)):
                if off > SNAP_WARN_M:
                    report[ha]["snap_warnings"].append({"facility": name, "nearest_road_m": round(off)})
            if network:
                report[ha].setdefault("routed_on_all_roads", []).append(od)
            h = graph.distance_to(target)
            closed: set[int] = set()
            first = graph.astar(source, target, h, closed)
            if first is None:
                report[ha]["unreachable"].append(od)
                continue
            report[ha]["routed"] += 1
            cost, arcs = first
            length = graph.path_length(arcs)
            for rank in (1, 2, 3):
                feature = route_feature(graph, arcs, length, od, origin, dest, rank, closed)
                if network:
                    feature["properties"]["network"] = network
                by_ha[ha]["routes"].append(feature)
                if rank == 3:
                    break
                base, base_len = cost, length
                pick = importance_by_stretch if CANDIDATES == "junctions" else importance
                critical = pick(graph, source, target, h, arcs, base, base_len, closed,
                                (origin["origin_id"], dest["facility_id"]), rank, by_ha[ha]["importance"])
                if critical is None:
                    break
                edge, chainage, (cost, next_arcs, length), *rest = critical
                stretch = rest[0] if rest else None
                lon, lat = edge_midpoint(graph, edge)
                span = {} if stretch is None else {"stretch_from_km": round(stretch["from_m"] / 1000, 2),
                                                   "stretch_to_km": round(stretch["to_m"] / 1000, 2),
                                                   "stretch_km": round((stretch["to_m"] - stretch["from_m"]) / 1000, 2)}
                by_ha[ha]["critical"].append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]},
                    "properties": {"od_route": od, "origin_id": origin["origin_id"], "destination_id": dest["facility_id"],
                                   "route_rank": rank, "road": graph.edge_label(edge),
                                   **({"closures": CLOSURES[edge]} if edge in CLOSURES else {"closures": None}),
                                   "chainage_km": round(chainage / 1000, 2),
                                   **span,
                                   "detour_length_km": round(length / 1000, 1),
                                   "extra_km": round((length - base_len) / 1000, 1)}})
                if stretch is not None:
                    line = LineString(graph.path_line(stretch["arcs"])).simplify(SIMPLIFY_DEG, preserve_topology=False)
                    geometry = mapping(line)
                    geometry["coordinates"] = [[round(x, 5), round(y, 5)] for x, y in geometry["coordinates"]]
                    by_ha[ha]["critical-stretches"].append({"type": "Feature", "geometry": geometry, "properties": {
                        "od_route": od, "origin_id": origin["origin_id"], "destination_id": dest["facility_id"],
                        "route_rank": rank, "road": graph.edge_label(edge), **span,
                        "extra_km": round((length - base_len) / 1000, 1)}})
                arcs = next_arcs
                closed = closed | graph.closure(edge)
            print(f"  {ha}: {od} ({time.time() - started:.0f} s)", flush=True)

    out_dir.mkdir(parents=True, exist_ok=True)
    for ha, layers in by_ha.items():
        slug = ha.lower().replace(" ", "-")
        for layer, features in layers.items():
            path = out_dir / slug / f"{layer}.geojson"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"type": "FeatureCollection", "features": features}, separators=(",", ":")) + "\n")
    (out_dir / "routing-report.json").write_text(json.dumps({
        "method": (("shortest length, a ferry costed as %.0f km/h over its crossing time plus " % FERRY_ROAD_KMH)
                   + ("a wait at each boarding of half its sailing interval and its check-in (ferry_waits.json; "
                      "%.1f h where no schedule was read)" % ferry_wait_table()[1] if FERRY_WAIT_H is None
                      else "a %.1f h wait at each boarding" % FERRY_WAIT_H)
                   + "; lengths reported are real; closures tried " + (
            "on every road with a recorded DriveBC hazard closure" if CANDIDATES == "closures"
            else "on every stretch between junctions (the critical stretch: those within %.0f m of the worst "
                 "detour)" % TIE_M if CANDIDATES == "junctions"
            else "every %d m" % CANDIDATE_SPACING_M) + " along routes 1 and 2"
            + ("" if CLOSURE_RADIUS_M <= 0 else ", each shutting every road within %.0f m" % CLOSURE_RADIUS_M)
            + "; ferries never closed; "
            "a detour past %.0f x the route (at least +%d km) is no practical alternative"
            % (DETOUR_CAP_FACTOR, DETOUR_CAP_MIN_M // 1000)),
        "importance_points": ("one every %d m along the route; extra_km is the detour's extra real length, null where no "
                              "practical alternative exists; hazard_closures is the road's DriveBC count" % CANDIDATE_SPACING_M),
        "closure_history": "DriveBC closures counted by closures.py" if CLOSURES else None,
        "ferry_waits_h": dict(sorted(paved.ferry_waits.items())),
        "graph_fingerprint": paved.fingerprint,
        "network": "OpenStreetMap (ODbL), classes in build_graph.DRIVABLE"
                   + {"all": "",
                      "paved": "; roads OSM marks unpaved left out unless trunk, primary or a numbered BC highway",
                      "connectors": "; roads OSM marks unpaved left out unless trunk, primary, secondary, tertiary "
                                    "or a numbered BC highway",
                      "moti": "; roads OSM marks unpaved left out unless trunk, primary, a numbered BC highway or a "
                              "road the BC Ministry of Transportation maintains (Road Features Inventory, OGL-BC)",
                      "year-round": "; roads OSM marks unpaved left out unless trunk, primary, a numbered BC highway or "
                                    "a road the BC Ministry of Transportation maintains in winter and summer (Road "
                                    "Features Inventory and maintenance classes, OGL-BC)"}[paved.network],
        "authorities": report}, indent=2) + "\n")
    print(f"done in {time.time() - started:.0f} s")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--authority", nargs="+")
    parser.add_argument("--origins", default=str(HERE / "output" / "origins.geojson"))
    parser.add_argument("--destinations", default=str(HERE / "output" / "destinations.geojson"))
    parser.add_argument("--out", default=str(HERE / "output" / "routes"))
    parser.add_argument("--candidates", choices=["junctions", "spacing", "closures"], default=CANDIDATES,
                        help="close each stretch of the route between junctions once (junctions, the default), "
                             "a road every %d m (spacing), or only roads with recorded hazard closures "
                             "(closures; needs output/closures-by-road.geojson)" % CANDIDATE_SPACING_M)
    parser.add_argument("--network", choices=sorted(NETWORKS), default="moti",
                        help="paved roads and the gravel roads MoTI maintains (moti, the default: Interior Health's "
                             "network); year-round, the same less gravel roads MoTI does not maintain in winter or "
                             "summer; paved roads only; also the gravel connectors OSM classes secondary or "
                             "tertiary; or every road, forest spurs included")
    parser.add_argument("--include-unpaved", action="store_true", help="the same as --network all")
    parser.add_argument("--closure-radius", type=float, default=0.0, metavar="M",
                        help="a closure shuts every road whose middle lies within M metres, not only the one road")
    parser.add_argument("--ferry-wait", type=float, default=None, metavar="H",
                        help="hours of terminal wait at every ferry boarding, in place of each crossing's "
                             "schedule (ferry_waits.json); 0 matches Interior Health")
    args = parser.parse_args()
    CLOSURE_RADIUS_M = args.closure_radius
    FERRY_WAIT_H = args.ferry_wait
    network = "all" if args.include_unpaved else args.network
    graph = Graph(GRAPH, network=network)
    load_closures(graph)
    full = Graph(GRAPH) if network != "all" else graph
    CANDIDATES = args.candidates
    if args.candidates == "closures":
        closures = json.loads((HERE / "output" / "closures-by-road.geojson").read_text())["features"]
        CLOSED_EDGES = {f["properties"]["edge"] for f in closures if f["properties"]["hazard_closures"] > 0}
        print(f"closing only the {len(CLOSED_EDGES):,} roads with recorded hazard closures")
    origins = json.loads(Path(args.origins).read_text())["features"]
    destinations = json.loads(Path(args.destinations).read_text())["features"]
    run(graph, origins, destinations, args.authority, Path(args.out), full=full)
