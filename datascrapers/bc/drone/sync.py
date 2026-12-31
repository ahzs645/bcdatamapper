"""Build optional B.C. reference layers. Uses Python 3.10+ standard library."""
import argparse
import gzip
import json
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
LAYERS = {
    "airports": "WHSE_IMAGERY_AND_BASE_MAPS.GSR_AIRPORTS_SVW",
    "areas": "WHSE_TANTALIS.TA_PARK_ECORES_PA_SVW",
}
WFS = ("https://openmaps.gov.bc.ca/geo/pub/ows?service=WFS&version=1.0.0"
       "&request=GetFeature&typeName=pub:{}&outputFormat=application%2Fjson&srsName=EPSG:4326")


def validate_point(coords):
    x, y = coords
    if not (-140 < x < -113 and 48 < y < 61):
        raise ValueError(f"Expected WGS84 coordinates near BC, got {coords}")


def normalize(layer, data):
    rows = data["features"]
    if not rows or not len(rows) == data["numberMatched"] == data["numberReturned"]:
        raise ValueError("Empty or truncated WFS response")
    if not data["crs"]["properties"]["name"].endswith("::4326"):
        raise ValueError("Expected EPSG:4326")
    features = {}
    for row in rows:
        p, g = row["properties"], row["geometry"]
        if layer == "airports":
            if g["type"] != "Point":
                raise ValueError("Expected airport point")
            validate_point(g["coordinates"])
            key = p["SOURCE_DATA_ID"]
            label = p["DESCRIPTION"]
            props = dict(id=p["ICAO_CODE"] or p["TC_LID_CODE"] or f"BC-{key}",
                         name=p["AIRPORT_NAME"], siteType=label, year=p["DATA_SOURCE_YEAR"],
                         kind="heliport" if "heli" in (label or "").lower() else "airport")
        else:
            if g["type"] not in ("Polygon", "MultiPolygon") or not g["coordinates"]:
                raise ValueError("Expected park polygon")
            polygons = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
            for polygon in polygons:
                if not polygon:
                    raise ValueError("Empty polygon")
                for ring in polygon:
                    if len(ring) < 4 or ring[0] != ring[-1]:
                        raise ValueError("Invalid boundary ring")
                    for position in ring:
                        validate_point(position)
            key = p["ADMIN_AREA_SID"]
            props = dict(id=str(key), name=p["PROTECTED_LANDS_NAME"],
                         category="park", detail=p["PROTECTED_LANDS_DESIGNATION"])
        if not key or key in features or not props["name"]:
            raise ValueError(f"Missing name, missing or duplicate ID {key}")
        features[key] = dict(type="Feature", id=key, properties=props, geometry=g)
    return dict(type="FeatureCollection", features=[features[k] for k in sorted(features)])


def build(input_dir, output):
    files = {}
    metadata = dict(
        attribution="Contains information licensed under the Open Government Licence – British Columbia.",
        licenseUrl="https://www2.gov.bc.ca/gov/content/data/policy-standards/data-policies/"
                   "open-data/open-government-licence-bc",
        sourceCrs="EPSG:4326", outputCrs="WGS84 longitude, latitude",
        geometry="Source points and complete polygons retained. No clipping or simplification.",
        layers={},
    )
    for layer, name in LAYERS.items():
        url = WFS.format(name)
        if input_dir:
            data = json.loads((input_dir / f"{layer}.json").read_bytes())
        else:
            with urlopen(url, timeout=180) as response:
                data = json.load(response)
        collection = normalize(layer, data)
        body = json.dumps(collection, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
        filename = "parks.geojson.gz" if layer == "areas" else "airports.geojson"
        files[filename] = gzip.compress(body, compresslevel=9, mtime=0) if filename.endswith(".gz") else body
        metadata["layers"][filename] = dict(
            source=url, count=len(collection["features"]), rawBytes=len(body), bytes=len(files[filename]),
            sourceDate=data["timeStamp"][:10],
        )
    files["bc-metadata.json"] = (json.dumps(metadata, indent=2, ensure_ascii=False) + "\n").encode()
    output.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        (output / name).write_bytes(content)
        print(name, len(content))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, help="Use saved airports.json and areas.json WFS responses")
    parser.add_argument("--output", type=Path, default=ROOT / "output")
    args = parser.parse_args()
    build(args.input_dir, args.output)
