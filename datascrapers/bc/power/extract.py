"""Extract open power data from an unmodified Geofabrik extract and municipal/federal archives."""
import argparse
import io
import json
import zipfile
from pathlib import Path

import osmium
import shapefile
from pyproj import Transformer

SUPPORTS = {"tower": "towers", "pole": "poles"}
ROUTES = {"line": "lines", "minor_line": "minor", "cable": "cables"}
TAGS = ("power", "ref", "material", "design", "height", "name", "location", "voltage", "circuits", "cables")


def voltage_band(value):
    # Keep raw volts for identification. Classify a shared way once by highest reported voltage.
    values = [v.strip() for v in value.split(";")]
    if not all(v.isdecimal() and int(v) > 0 for v in values):
        return "unknown"
    volts = max(map(int, values))
    for threshold in (500000, 230000, 138000, 69000):
        if volts >= threshold:
            return str(threshold)
    return "low"


def feature(kind, coords, props):
    return {"type": "Feature", "geometry": {"type": kind, "coordinates": coords}, "properties": props}


def write(folder, key, features):
    print(key, len(features), flush=True)
    (folder / (key + ".json")).write_text(json.dumps(features, separators=(",", ":"), allow_nan=False))


def extract_osm(pbf, folder):
    groups = {key: [] for key in [*SUPPORTS.values(), *ROUTES.values()]}
    needed = set()
    ways = []
    tags = osmium.filter.TagFilter(*[("power", key) for key in [*SUPPORTS, *ROUTES]])
    source = osmium.FileProcessor(pbf, osmium.osm.NODE | osmium.osm.WAY).with_filter(tags)
    print("OSM timestamp", source.header.get("osmosis_replication_timestamp"), flush=True)
    for obj in source:
        kind = obj.tags["power"]
        props = {key: obj.tags[key] for key in TAGS if key in obj.tags}
        props["osm_id"] = str(obj.id)
        if obj.is_node() and kind in SUPPORTS:
            groups[SUPPORTS[kind]].append(feature("Point", [obj.location.lon, obj.location.lat], props))
        elif obj.is_way() and kind in ROUTES:
            refs = [n.ref for n in obj.nodes]
            needed.update(refs)
            props["band"] = voltage_band(props.get("voltage", ""))
            ways.append((ROUTES[kind], refs, props))

    # Second pass holds only nodes used by power ways. Never join across a missing node.
    nodes = osmium.FileProcessor(pbf, osmium.osm.NODE).with_filter(osmium.filter.IdFilter(list(needed)))
    points = {n.id: (n.location.lon, n.location.lat) for n in nodes}
    for key, refs, props in ways:
        groups[key].append(feature("LineString", [points[ref] for ref in refs], props))
    for key, features in groups.items():
        write(folder, key, features)


def extract_shape(archive, folder, key, name, fields):
    with zipfile.ZipFile(archive) as z:
        def part(ext):
            return io.BytesIO(z.read(name + "." + ext))
        transform = Transformer.from_crs(part("prj").read().decode(), "EPSG:4326", always_xy=True)

        def coordinates(values):
            if isinstance(values[0], (float, int)):
                return [round(c, 7) for c in transform.transform(*values[:2], errcheck=True)]
            return [coordinates(v) for v in values]

        rows = []
        with shapefile.Reader(shp=part("shp"), dbf=part("dbf"), encoding="latin1") as reader:
            for record in reader.iterShapeRecords():
                geo = record.shape.__geo_interface__
                props = {k: record.record[k] for k in fields}
                rows.append(feature(geo["type"], coordinates(geo["coordinates"]), props))
        write(folder, key, rows)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--pbf")
    ap.add_argument("--dnv-towers")
    ap.add_argument("--dnv-lights")
    ap.add_argument("--canvec")
    args = ap.parse_args()
    args.folder.mkdir(parents=True, exist_ok=True)
    if args.pbf:
        extract_osm(args.pbf, args.folder)
    if args.dnv_towers:
        extract_shape(args.dnv_towers, args.folder, "dnv-towers", "ElcTransmissionTower", ["GLOBALID", "MET_GATHER"])
    if args.dnv_lights:
        extract_shape(args.dnv_lights, args.folder, "dnv-lights", "LgtStreetLightPoles", ["ASSET_ID", "POLE_MATER", "POLE_TYPE_"])
    if args.canvec:
        for key, name in [("lines", "power_line_1"), ("stations", "transformer_station_0"), ("sites", "transformer_station_2")]:
            fields = ["feature_id", "datemin", "datemax"]
            if key == "lines":
                fields.append("liloc_en")
            extract_shape(args.canvec, args.folder, "canvec-" + key, "canvec_50K_BC_Res_MGT/" + name, fields)
