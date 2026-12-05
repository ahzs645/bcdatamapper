#!/usr/bin/env python3
"""Fetch the province-wide inputs for health delivery route criticality.

Everything read here is public and open-licensed (see README.md). Raw downloads
go to cache/ (git-ignored); small normalized files go to output/.

    python3 fetch_sources.py            # everything
    python3 fetch_sources.py --only destinations origins

Steps: destinations, origins, landslides, wildfire, flood.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

from shapely.geometry import Point, shape
from shapely.ops import unary_union
from shapely.prepared import prep

HERE = Path(__file__).resolve().parent
CACHE = HERE / "cache"
OUT = HERE / "output"
HA_BOUNDARIES = HERE.parents[1] / "bc" / "boundaries" / "output" / "BCMoH" / "health_authorities.json"

WFS = "https://openmaps.gov.bc.ca/geo/pub/wfs"
GEOCODER = "https://geocoder.api.gov.bc.ca/addresses.json"
ZENODO_LANDSLIDES = "https://zenodo.org/api/records/17219072/versions/latest"
GLOFAS = "https://jeodpp.jrc.ec.europa.eu/ftp/jrc-opendata/CEMS-GLOFAS/flood_hazard"
GLOFAS_RETURN_PERIOD = "RP200"
# GloFAS tiles that touch British Columbia (from the dataset's tile_extents.geojson).
GLOFAS_BC_TILES = ["ID13_N60_W140", "ID16_N60_W130", "ID17_N50_W130", "ID21_N60_W120", "ID22_N50_W120"]
FIRST_FIRE_YEAR = 2006  # the DriveBC closure archive starts in 2006
USER_AGENT = "bcdatamapper health-delivery-routes"


def get(url: str, retries: int = 4) -> bytes:
    for attempt in range(retries):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=300) as response:
                return response.read()
        except Exception as error:  # noqa: BLE001 - retried, then raised
            if attempt == retries - 1:
                raise
            print(f"  retry {attempt + 1} after {error}", file=sys.stderr)
            time.sleep(2 * (attempt + 1))
    raise AssertionError("unreachable")


def wfs_url(type_name: str, **params: str) -> str:
    query = {
        "service": "WFS",
        "version": "2.0.0",
        "request": "GetFeature",
        "typeNames": type_name,
        "outputFormat": "json",
        "srsName": "EPSG:4326",
        **params,
    }
    return f"{WFS}?{urllib.parse.urlencode(query)}"


def wfs_all(type_name: str, page: int = 2000, sort_by: str = "OBJECTID", **params: str) -> list[dict]:
    features: list[dict] = []
    while True:
        url = wfs_url(type_name, count=str(page), startIndex=str(len(features)), sortBy=sort_by, **params)
        batch = json.loads(get(url))["features"]
        features.extend(batch)
        print(f"  {type_name}: {len(features)}")
        if len(batch) < page:
            return features


def write_json(path: Path, value: object, *, gz: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=False)
    if gz:
        with gzip.GzipFile(path, "wb", mtime=0) as handle:
            handle.write(text.encode())
    else:
        path.write_text(text + "\n")
    print(f"  wrote {path.relative_to(HERE)} ({path.stat().st_size / 1e6:.2f} MB)")


def health_authorities() -> list[tuple[str, object]]:
    data = json.loads(HA_BOUNDARIES.read_text())
    return [(f["properties"]["HLTH_AUTHORITY_NAME"], prep(shape(f["geometry"]))) for f in data["features"]]


def authority_of(point: Point, authorities: list[tuple[str, object]]) -> str | None:
    for name, geometry in authorities:
        if geometry.contains(point):
            return name
    return None


HEALTHLINK_SITE = re.compile(r"SiteResourceAgencyNum=(\d+)")
CAMPUS_M = 200  # buildings this close, or named "<campus> - <building>", are one delivery destination


def site_number(url: str | None) -> str | None:
    match = HEALTHLINK_SITE.search(url or "")
    return match.group(1) if match else None


def metres(a: tuple[float, float], b: tuple[float, float]) -> float:
    kx = 111320 * math.cos(math.radians((a[1] + b[1]) / 2))
    return math.hypot((a[0] - b[0]) * kx, (a[1] - b[1]) * 110540)


def fetch_destinations() -> None:
    """Delivery destinations: hospitals, emergency departments outside them, and UPCCs.

    All three are HealthLinkBC's, through the BC Geographic Warehouse:
    - hospitals: GSR_HOSPITALS_SVW (OGL-BC);
    - emergency departments: GSR_EMERGENCY_ROOMS_SV (OGL-BC). One at a hospital
      (same HealthLinkBC site number, or on its campus) marks that hospital; the
      others are health centres with emergency care. The layer names no site,
      so their names come from site_names.csv, or say they are unnamed;
    - urgent and primary care centres: the Sites Registry (Open Government
      Licence), GSR_OCCUPANTS_OGL_SVW, category "Urgent and Primary Care
      Centres". The UPCC catalogue record itself is Access Only (see README).

    Buildings of one campus (VGH's pavilions, St. Paul's buildings) become one
    destination. site_names.csv corrects or supplies names, each with a source.
    """
    authorities = health_authorities()
    names = {row["site"]: row for row in csv.DictReader(open(HERE / "site_names.csv", newline=""))}
    sites: list[dict] = []

    def add(kind: str, site: str | None, name: str, lon: float, lat: float, address: str | None,
            locality: str | None, source: str, source_id: str) -> None:
        override = names.get(site or "")
        sites.append({"kind": kind, "site": site, "name": override["name"] if override else name,
                      "source_name": name, "name_source": override["source_url"] if override else source,
                      "authority_kind": override.get("authority_kind") if override else None,
                      "lon": lon, "lat": lat, "address": address, "locality": locality,
                      "sources": [f"{source} {source_id}"], "emergency": kind == "hospital_emergency"})

    for f in wfs_all("WHSE_IMAGERY_AND_BASE_MAPS.GSR_HOSPITALS_SVW", page=500, sort_by="SEQUENCE_ID"):
        p = f["properties"]
        add("hospital", site_number(p.get("URL_811")), p["OCCUPANT_NAME"].strip(), float(p["LONGITUDE"]),
            float(p["LATITUDE"]), p.get("STREET_ADDRESS"), p.get("LOCALITY"), "GSR_HOSPITALS_SVW", p["SOURCE_DATA_ID"])

    # One destination per campus: same "<campus> - <building>" prefix, or within CAMPUS_M.
    campuses: list[dict] = []
    for site in sites:
        prefix = site["source_name"].split(" - ")[0]
        here = (site["lon"], site["lat"])
        home = next((c for c in campuses if c["prefix"] == prefix
                     or any(metres(here, b) < CAMPUS_M for b in c["points"])), None)
        if home is None:
            campuses.append({**site, "prefix": prefix, "points": [here], "buildings": [site["name"]],
                             "sites": {site["site"]}})
        else:
            home["points"].append(here)
            home["buildings"].append(site["name"])
            home["sites"].add(site["site"])
            home["sources"] += site["sources"]
            if len(site["name"]) < len(home["name"]):  # the campus is its plainest name
                home["name"] = site["source_name"].split(" - ")[0] if " - " in site["source_name"] else site["name"]
    for c in campuses:
        if len(c["buildings"]) > 1 and " - " in c["name"]:
            c["name"] = c["prefix"]

    emergency = wfs_all("WHSE_IMAGERY_AND_BASE_MAPS.GSR_EMERGENCY_ROOMS_SV", page=500)
    unnamed = []
    for f in emergency:
        p = f["properties"]
        site = site_number(p.get("WEBSITE_HEALTHLINKBC_URL"))
        here = (float(p["LONGITUDE"]), float(p["LATITUDE"]))
        hospital = next((c for c in campuses if site in c["sites"]
                         or any(metres(here, b) < CAMPUS_M for b in c["points"])), None)
        if hospital is not None:
            hospital["emergency"] = True
            continue
        if site not in names:
            unnamed.append(f"{p['LOCALITY']} ({p['STREET_ADDRESS']}, site {site})")
        name = f"Emergency department, {p['STREET_ADDRESS']}, {p['LOCALITY']}"
        before = len(sites)
        add("health_centre_emergency", site, name, *here, p.get("STREET_ADDRESS"), p.get("LOCALITY"),
            "GSR_EMERGENCY_ROOMS_SV", str(p["SERVICE_REF"]))
        entry = sites.pop(before)
        campuses.append({**entry, "emergency": True, "buildings": [entry["name"]], "sites": {site}, "points": [here]})
    if unnamed:
        print(f"  {len(unnamed)} emergency departments outside hospitals have no name in site_names.csv: {unnamed}")

    upcc_filter = "BUSINESS_CATEGORY_DESCRIPTION='Urgent and Primary Care Centres'"
    for f in wfs_all("WHSE_IMAGERY_AND_BASE_MAPS.GSR_OCCUPANTS_OGL_SVW", page=500, CQL_FILTER=upcc_filter):
        p = f["properties"]
        before = len(sites)
        add("upcc", None, p["OCCUPANT_NAME"].strip(), float(p["LONGITUDE"]), float(p["LATITUDE"]),
            p.get("PHYSICAL_ADDRESS"), p.get("LOCALITY"), "GSR_OCCUPANTS_OGL_SVW", str(p["SOURCE_DATA_ID"]))
        entry = sites.pop(before)
        campuses.append({**entry, "buildings": [entry["name"]], "sites": set(), "points": [(entry["lon"], entry["lat"])]})

    features = []
    for c in campuses:
        lon, lat = round(c["lon"], 6), round(c["lat"], 6)
        authority = authority_of(Point(lon, lat), authorities)
        kind = c["kind"]
        features.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]}, "properties": {
            "facility_id": f"{kind}-{(c['sources'][0].split()[-1])}",
            "name": c["name"], "kind": kind, "authority_kind": c.get("authority_kind"), "emergency": c["emergency"],
            "address": c["address"], "locality": c["locality"], "health_authority": authority,
            "buildings": c["buildings"] if len(c["buildings"]) > 1 else None,
            # The name as the source gave it, where site_names.csv replaced it.
            "source_name": c["source_name"] if c["name_source"].startswith("http") else None,
            "name_source": c["name_source"], "sources": c["sources"],
        }})
    features.sort(key=lambda f: (f["properties"]["health_authority"] or "", f["properties"]["kind"], f["properties"]["name"]))
    counts = {}
    for f in features:
        key = (f["properties"]["health_authority"], f["properties"]["kind"])
        counts[key] = counts.get(key, 0) + 1
    for (authority, kind), n in sorted(counts.items(), key=lambda x: (str(x[0][0]), x[0][1])):
        print(f"  {authority}: {n} {kind}")
    write_json(OUT / "destinations.geojson", {"type": "FeatureCollection", "features": features})


def fetch_origins() -> None:
    """Geocode origins_assumed.csv with the BC Address Geocoder."""
    features = []
    with open(HERE / "origins_assumed.csv", newline="") as handle:
        for row in csv.DictReader(handle):
            query = urllib.parse.urlencode({"addressString": row["address"], "maxResults": "1"})
            hit = json.loads(get(f"{GEOCODER}?{query}"))["features"][0]
            lon, lat = hit["geometry"]["coordinates"]
            score = hit["properties"]["score"]
            precision = hit["properties"]["matchPrecision"]
            if score < 90 or precision not in {"CIVIC_NUMBER", "SITE"}:
                print(f"  check {row['origin_id']}: score {score}, {precision}, {hit['properties']['fullAddress']}")
            features.append({
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [round(lon, 6), round(lat, 6)]},
                "properties": {**row, "geocoded_address": hit["properties"]["fullAddress"], "geocode_score": score,
                               "geocode_precision": precision},
            })
    write_json(OUT / "origins.geojson", {"type": "FeatureCollection", "features": features})


def fetch_landslides() -> None:
    """Preliminary Canadian Landslide Database (Zenodo, CC BY 4.0), points in BC."""
    record = json.loads(get(ZENODO_LANDSLIDES))
    version = record["metadata"].get("version")
    files = [f for f in record["files"] if f["key"].strip().endswith(".csv")
             and "additional_processes" not in f["key"] and "InSAR" not in f["key"]]
    if len(files) != 1:
        raise SystemExit(f"Expected one main landslide CSV in Zenodo record {record['id']}, found {[f['key'] for f in files]}")
    entry = files[0]
    raw = get(entry["links"]["self"])
    algorithm, digest = entry["checksum"].split(":")
    if hashlib.new(algorithm, raw).hexdigest() != digest:
        raise SystemExit("Landslide CSV checksum does not match Zenodo's")
    (CACHE / "landslides").mkdir(parents=True, exist_ok=True)
    (CACHE / "landslides" / entry["key"].strip()).write_bytes(raw)
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252")
    rows = list(csv.DictReader(io.StringIO(text)))
    columns = list(rows[0].keys())
    lon_key = next(k for k in columns if k.strip().lower() in {"longitude", "long", "lon"})
    lat_key = next(k for k in columns if k.strip().lower() in {"latitude", "lat"})
    bc = prep(unary_union([shape(f["geometry"]) for f in json.loads(HA_BOUNDARIES.read_text())["features"]]))
    features, unplaced = [], 0
    for row in rows:
        try:
            lon, lat = float(row[lon_key]), float(row[lat_key])
        except ValueError:
            unplaced += 1
            continue
        if not bc.contains(Point(lon, lat)):
            continue
        properties = {k.strip(): (v.strip() if isinstance(v, str) else v) for k, v in row.items() if k}
        features.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [round(lon, 5), round(lat, 5)]},
                         "properties": properties})
    print(f"  {len(rows)} rows, {len(features)} in BC, {unplaced} without coordinates; columns: {columns}")
    write_json(OUT / "landslides.geojson", {
        "type": "FeatureCollection",
        "metadata": {"source": f"Preliminary Canadian Landslide Database v{version}", "zenodo_record": record["id"],
                     "licence": "CC-BY-4.0", "file": entry["key"].strip(), "checksum": entry["checksum"]},
        "features": features,
    })


def fetch_wildfire() -> None:
    """BC Wildfire Service historical fire perimeters from FIRST_FIRE_YEAR (OGL-BC)."""
    features = wfs_all(
        "WHSE_LAND_AND_NATURAL_RESOURCE.PROT_HISTORICAL_FIRE_POLYS_SP",
        page=1000,
        CQL_FILTER=f"FIRE_YEAR >= {FIRST_FIRE_YEAR}",
        propertyName="FIRE_NUMBER,FIRE_YEAR,FIRE_CAUSE,FIRE_SIZE_HECTARES,FIRE_DATE,SHAPE",
    )
    for feature in features:
        feature.pop("id", None)
        feature.pop("geometry_name", None)
    write_json(CACHE / "wildfire" / f"fire-perimeters-{FIRST_FIRE_YEAR}-on.geojson.gz",
               {"type": "FeatureCollection", "features": features}, gz=True)


def fetch_flood() -> None:
    """GloFAS 200-year flood depth classes (ODbL) for the tiles over BC."""
    target = CACHE / "glofas" / GLOFAS_RETURN_PERIOD
    target.mkdir(parents=True, exist_ok=True)
    for tile in GLOFAS_BC_TILES:
        name = f"{tile}_{GLOFAS_RETURN_PERIOD}_depth_reclass.tif"
        path = target / name
        if path.exists():
            print(f"  have {name}")
            continue
        path.write_bytes(get(f"{GLOFAS}/{GLOFAS_RETURN_PERIOD}/{name}"))
        print(f"  {name}: {path.stat().st_size / 1e6:.1f} MB")


STEPS = {
    "destinations": fetch_destinations,
    "origins": fetch_origins,
    "landslides": fetch_landslides,
    "wildfire": fetch_wildfire,
    "flood": fetch_flood,
}

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", nargs="+", choices=STEPS)
    args = parser.parse_args()
    for step in args.only or STEPS:
        print(step)
        STEPS[step]()
