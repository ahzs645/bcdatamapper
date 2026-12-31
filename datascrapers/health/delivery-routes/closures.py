#!/usr/bin/env python3
"""DriveBC road closures 2006 onward, counted on the road graph by hazard group.

    python3 closures.py [--first-year 2006] [--last-year 2025]

Reads the annual archive in data-sources/drivebc/historical (BC Data Catalogue
`historical-drivebc-events`, OGL-BC). Writes output/closures-by-road.geojson
(every road stretch with at least one closure) and output/closures-report.json.

What counts as a closure differs by era, because the source does:

- 2006-2017: `trafficpattern` is "Closed".
- 2018: `ROAD_STATE` is CLOSED.
- 2019 on: no closure field is filled, so a MAJOR event whose description says
  the road is closed (CLOSED_TEXT). A lane closure does not count.

An event is one DriveBC id (its updates merged). Its extent (head to tail) is
snapped to the road graph and joined along the shortest road between; an
extent that no road joins within DETOUR_LIMIT is counted as unsnapped and
listed, never dropped. Hazard groups are a display taxonomy (GROUP_RULES)
built from the legacy `cause`, the Open511 `EVENT_SUBTYPE` and the
description, after Interior Health's rollups; the source fields are kept apart.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import heapq
import json
import math
import re
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from route_criticality import GRAPH, Graph, haversine_m  # noqa: E402

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE.parents[2] / "data-sources" / "drivebc" / "historical"
CLOSED_TEXT = re.compile(r"\b(road|highway|bridge|route)( is)? closed\b|\bclosed in both directions\b|\bfull closure\b", re.I)
DETOUR_LIMIT = 1.6  # a snapped extent may be this many times its straight-line length (+2 km)
MAX_EVENT_DAYS = 120  # a longer span is an unclosed record; counted to this many days and flagged

# First matching group wins; matched against "cause | subtype | description", lower case.
GROUP_RULES = [
    ("smoke", r"smoke"),
    # A wildfire; a vehicle or structure fire is an incident ("other"), whatever word order the text uses.
    ("fire", r"forest fire|wild ?fire|grass fire|fire travel advisory"
             r"|^(?!.*(vehicle|structur|house|building|residential|car fire|truck fire|semi|commercial)).*\bfire\b"),
    ("landslide", r"mud ?slide|rock ?slide|landslide|falling rock|\bslide\b|\bmud\b|debris flow"),
    ("flooding", r"flood|wash ?out|washed out|water pooling|high water|surface water"),
    ("snow_avalanche_cold", r"avalanche|snow|freezing rain|black ice|winter|ice covered|almost_impassable|icy"),
    ("wind_weather", r"wind|adverse weather|tree on road|trees down|hydro lines down|storm|heavy rain"),
]
HAZARD_GROUPS = [g for g, _ in GROUP_RULES]
COMPILED = [(g, re.compile(p)) for g, p in GROUP_RULES]


def group_of(text: str) -> str:
    for group, pattern in COMPILED:
        if pattern.search(text):
            return group
    return "other"


def parse_time(value: str) -> datetime | None:
    """2006-2017 write month/day/year (checked: the first field never passes 12); 2018 on, ISO."""
    value = (value or "").strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%m/%d/%Y %H:%M:%S"):
        try:
            return datetime.strptime(value[:19], fmt)
        except ValueError:
            continue
    return None


def read_year(path: Path):
    with gzip.open(path, "rt", encoding="cp1252", errors="replace", newline="") as handle:
        reader = csv.DictReader(handle)
        key = {name.strip().lstrip("﻿").lstrip("ï»¿").upper(): name for name in reader.fieldnames}
        for row in reader:
            yield {k: row[v] for k, v in key.items()}


def closure_events(first_year: int, last_year: int) -> dict[str, dict]:
    events: dict[str, dict] = {}
    for year in range(first_year, last_year + 1):
        path = ARCHIVE / f"drivebc_events_hist_{year}.csv.gz"
        if not path.exists():
            print(f"  missing {path.name}")
            continue
        count = 0
        for r in read_year(path):
            if "TRAFFICPATTERN" in r:
                closed = r["TRAFFICPATTERN"] == "Closed"
                text = f"{r.get('CAUSE', '')} | {r.get('TYPE', '')} | {r.get('ADVISORYMESSAGE', '')}"
                times = [r.get("STARTTIME"), r.get("CREATEDTIME"), r.get("LOCALUPDATETIME"), r.get("ENDTIME")]
                road = r.get("ROUTE", "")
            else:
                closed = r.get("ROAD_STATE") == "CLOSED" or (
                    r.get("SEVERITY") == "MAJOR" and bool(CLOSED_TEXT.search(r.get("DESCRIPTION", ""))))
                text = f"{r.get('EVENT_SUBTYPE', '')} | {r.get('EVENT_TYPE', '')} | {r.get('DESCRIPTION', '')}"
                times = [r.get("START_DATETIME"), r.get("CREATED"), r.get("UPDATED"), r.get("END_DATETIME")]
                road = r.get("ROAD_NAME", "")
            if not closed:
                continue
            try:
                head = (float(r["HEAD_LONGITUDE"]), float(r["HEAD_LATITUDE"]))
                tail = (float(r["TAIL_LONGITUDE"]), float(r["TAIL_LATITUDE"]))
            except (KeyError, ValueError):
                continue
            event_id = r.get("ID", "")
            parsed = [t for t in (parse_time(x) for x in times if x) if t]
            event = events.setdefault(event_id, {"id": event_id, "year": year, "head": head, "tail": tail,
                                                 "road": road, "text": text.lower(), "start": None, "end": None})
            for t in parsed:
                event["start"] = t if event["start"] is None or t < event["start"] else event["start"]
                event["end"] = t if event["end"] is None or t > event["end"] else event["end"]
            count += 1
        print(f"  {year}: {count} closure records")
    return events


def astar_geo(graph: Graph, source: int, target: int, limit_m: float) -> list[int] | None:
    lon, lat = graph.node_lon, graph.node_lat
    tx, ty = float(lon[target]), float(lat[target])
    indptr, to, w = graph.l_indptr, graph.l_to, graph.l_len  # length, never the ferry-weighted search cost
    g = {source: 0.0}
    via: dict[int, tuple[int, int]] = {}
    heap = [(0.0, source)]
    done = set()
    while heap:
        f, u = heapq.heappop(heap)
        if u in done:
            continue
        if u == target:
            arcs, node = [], u
            while node != source:
                prev, arc = via[node]
                arcs.append(arc)
                node = prev
            return arcs[::-1]
        if f > limit_m:
            return None
        done.add(u)
        for a in range(indptr[u], indptr[u + 1]):
            v = to[a]
            nd = g[u] + w[a]
            if nd < g.get(v, math.inf):
                g[v] = nd
                via[v] = (u, a)
                heapq.heappush(heap, (nd + haversine_m(float(lon[v]), float(lat[v]), tx, ty), v))
    return None


def event_days(event: dict) -> tuple[int, bool]:
    if not event["start"] or not event["end"]:
        return 1, False
    days = (event["end"].date() - event["start"].date()).days + 1
    return (min(days, MAX_EVENT_DAYS), True) if days > MAX_EVENT_DAYS else (max(days, 1), False)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--first-year", type=int, default=2006)
    parser.add_argument("--last-year", type=int, default=date.today().year - 1)
    args = parser.parse_args()
    graph = Graph(GRAPH)
    events = closure_events(args.first_year, args.last_year)
    print(f"{len(events):,} closure events")
    counts: dict[int, Counter] = defaultdict(Counter)
    days: dict[int, Counter] = defaultdict(Counter)
    years: dict[int, set] = defaultdict(set)
    unsnapped, capped, by_group = [], 0, Counter()
    for n, event in enumerate(events.values()):
        group = group_of(event["text"])
        by_group[group] += 1
        span, was_capped = event_days(event)
        capped += was_capped
        head, _ = graph.snap(*event["head"])
        tail, _ = graph.snap(*event["tail"])
        if head == tail:
            # A point event: the road leaving its nearest intersection.
            arcs = [graph.l_indptr[head]] if graph.l_indptr[head] < graph.l_indptr[head + 1] else []
        else:
            straight = haversine_m(*event["head"], *event["tail"])
            arcs = astar_geo(graph, head, tail, DETOUR_LIMIT * straight + 2000)
            if arcs is None:
                arcs = astar_geo(graph, tail, head, DETOUR_LIMIT * straight + 2000)
        if not arcs:
            unsnapped.append({"id": event["id"], "year": event["year"], "road": event["road"], "group": group})
            continue
        for edge in {int(graph.arc_edge[a]) for a in arcs}:
            for key in (group, "all"):
                counts[edge][key] += 1
                days[edge][key] += span
            years[edge].add(event["year"])
        if n and n % 5000 == 0:
            print(f"  snapped {n:,}")

    features = []
    for edge in sorted(counts):
        a, b = graph.geom_start[edge], graph.geom_start[edge + 1]
        coords = [[round(x, 5), round(y, 5)] for x, y in zip(graph.geom_lon[a:b].tolist(), graph.geom_lat[a:b].tolist())]
        props = {"edge": edge, "road": graph.edge_label(edge),
                 "first_year": min(years[edge]), "last_year": max(years[edge])}
        for key in ["all", *HAZARD_GROUPS, "other"]:
            props[f"{key}_closures"] = counts[edge][key]
            props[f"{key}_days"] = days[edge][key]
        props["hazard_closures"] = sum(counts[edge][g] for g in HAZARD_GROUPS)
        features.append({"type": "Feature", "geometry": {"type": "LineString", "coordinates": coords}, "properties": props})
    out = HERE / "output" / "closures-by-road.geojson"
    out.write_text(json.dumps({"type": "FeatureCollection", "features": features}, separators=(",", ":")) + "\n")
    report = {
        "graph_fingerprint": graph.fingerprint,
        "years": [args.first_year, args.last_year], "events": len(events), "by_group": dict(by_group),
        "unsnapped": len(unsnapped), "unsnapped_by_group": dict(Counter(u["group"] for u in unsnapped)),
        "spans_capped_at_days": {"limit": MAX_EVENT_DAYS, "events": capped},
        "road_stretches": len(features), "group_rules": dict(GROUP_RULES), "closure_text_rule": CLOSED_TEXT.pattern,
        "unsnapped_events": unsnapped[:500],
    }
    (HERE / "output" / "closures-report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"wrote {out} ({out.stat().st_size / 1e6:.1f} MB), {len(features):,} stretches, {len(unsnapped):,} unsnapped")


if __name__ == "__main__":
    main()
