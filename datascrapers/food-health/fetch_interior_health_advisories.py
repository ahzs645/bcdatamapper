#!/usr/bin/env python3
"""
Fetch Interior Health's drinking water advisories.

Interior Health publishes every water system it regulates, with its current
advisory, on the map at https://drinkingwaterforeveryone.ca/advisorymap/. The map
reads a GeoJSON feed whose CORS rules admit only that site, so PGMaps cannot read
it from the browser; this script keeps a snapshot beside the HealthSpace and
WaterToday notices instead.

Only systems with an advisory are kept, with the fields the map shows. Phone
numbers and street addresses are left out.
"""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen


FEED_URL = "https://api.drinkingwaterforeveryone.ca/points"
MAP_URL = "https://drinkingwaterforeveryone.ca/advisorymap/"
SOURCE = "Interior Health"
DEFAULT_OUTPUT = Path(__file__).resolve().parent / "output" / "water" / "interior_health_advisories.json"


def text(value):
    if value is None:
        return ""
    return " ".join(str(value).split())


def iso_date(value):
    value = text(value)
    return value[:10] if len(value) >= 10 and value[4] == "-" else ""


def fetch_feed(url, timeout):
    request = Request(url, headers={
        "User-Agent": "bcdatamapper water notice snapshot",
        "Accept": "application/geo+json, application/json",
    })
    with urlopen(request, timeout=timeout) as response:
        return json.load(response)


def advisory_from_feature(feature):
    props = feature.get("properties") or {}
    if not props.get("has_advisory"):
        return None
    coordinates = (feature.get("geometry") or {}).get("coordinates") or []
    if len(coordinates) < 2:
        return None
    longitude, latitude = coordinates[0], coordinates[1]
    population = props.get("population")
    return {
        "site_id": text(props.get("site_id") or feature.get("id")),
        "advisory_id": text(props.get("advisory_id")),
        "nexus_number": text(props.get("advisory_nexus_number")),
        "name": text(props.get("name")),
        "notice_type": text(props.get("advisory_type")),
        "reason": text(props.get("advisory_reason")),
        "start_date_iso": iso_date(props.get("advisory_occurrence_date_time")),
        "occurred_at": text(props.get("advisory_occurrence_date_time")),
        "modified_at": text(props.get("modified_date_time")),
        "region": text(props.get("region")),
        "zone": text(props.get("zone")),
        "community": text(props.get("community")),
        "city": text(props.get("city")),
        "population": population if isinstance(population, (int, float)) else None,
        "latitude": latitude,
        "longitude": longitude,
    }


def build_snapshot(feed, scraped_at):
    features = feed.get("features") or []
    advisories = [row for row in (advisory_from_feature(f) for f in features) if row]
    advisories.sort(key=lambda row: (row["start_date_iso"], row["name"], row["site_id"]), reverse=True)
    counts = {}
    for row in advisories:
        counts[row["notice_type"]] = counts.get(row["notice_type"], 0) + 1
    return {
        "source": SOURCE,
        "source_url": FEED_URL,
        "map_url": MAP_URL,
        "scraped_at": scraped_at,
        "system_count": len(features),
        "advisory_count": len(advisories),
        "advisory_type_counts": dict(sorted(counts.items())),
        "advisories": advisories,
    }


def main():
    parser = argparse.ArgumentParser(description="Fetch Interior Health's drinking water advisories.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Output JSON file")
    parser.add_argument("--input", type=Path, help="Read a saved copy of the feed instead of fetching it")
    parser.add_argument("--timeout", type=float, default=60, help="Request timeout in seconds")
    args = parser.parse_args()

    if args.input:
        with args.input.open("r", encoding="utf-8") as f:
            feed = json.load(f)
    else:
        feed = fetch_feed(FEED_URL, args.timeout)
    if feed.get("type") != "FeatureCollection" or not feed.get("features"):
        raise SystemExit("The feed did not return a feature collection; nothing written.")

    snapshot = build_snapshot(feed, datetime.now(timezone.utc).replace(microsecond=0).isoformat())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as f:
        json.dump(snapshot, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print(
        f"{snapshot['advisory_count']} advisories of {snapshot['system_count']} systems "
        f"written to {args.output}"
    )


if __name__ == "__main__":
    main()
