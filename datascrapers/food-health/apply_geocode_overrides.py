#!/usr/bin/env python3
"""Apply the hand-checked locations in geocode_location_overrides.json.

Each override names a facility and its city. It is written to every file that
places the facility: the restaurant and water files, the notices merged from
several sources, and the lookup the PGMaps web map reads (geocoded_locations.json).
Only a record whose override is new or changed is touched, so this can be run
again after a scrape.
"""

import argparse
import json
from pathlib import Path

OUTPUT = Path(__file__).resolve().parent / "output"
WATER_FILES = (
    "active_water_notices.json",
    "drinking_water_facilities.json",
    "bacteriological_samples.json",
    "chemical_samples.json",
)
COMBINED_NOTICES = "combined_water_notices.json"


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, data):
    Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def record_name(record):
    return record.get("source_name") or record.get("facility_name") or record.get("name")


def record_city(record):
    return record.get("source_city") or record.get("city") or record.get("location_summary")


def matches(record, override):
    if record_name(record) != override["name"]:
        return False
    expected_city = override.get("city")
    return not expected_city or record_city(record) == expected_city


def is_placed(record, override):
    return (
        record.get("latitude") == override["latitude"]
        and record.get("longitude") == override["longitude"]
    )


def apply_override(record, override):
    record["latitude"] = override["latitude"]
    record["longitude"] = override["longitude"]
    record["google_geocoded_address"] = override["formatted_address"]
    record["google_location_type"] = override["location_type"]
    record["google_geocode_quality"] = override["quality"]
    record["google_geocode_quality_issues"] = [] if override["quality"] == "ok" else ["manual_review"]
    record["google_partial_match"] = override["quality"] != "ok"
    # The place id and the distance from town describe the point being replaced.
    record["google_place_id"] = override.get("place_id")
    record.pop("google_expected_city_distance_km", None)
    # The lookup file holds no notes: its rows carry a source_name instead.
    if "source_name" not in record:
        record["google_geocode_override"] = {
            "applied": True,
            "notes": override.get("notes"),
            "sources": override.get("sources") or [],
        }


def apply_to_records(records, overrides):
    count = 0
    for record in records:
        override = next((item for item in overrides if matches(record, item)), None)
        if override and not is_placed(record, override):
            apply_override(record, override)
            count += 1
    return count


def apply_to_combined(notices, overrides):
    """A merged notice repeats its location in each source and in that source's raw record."""
    count = 0
    for notice in notices:
        override = next((item for item in overrides if matches(notice, item)), None)
        if not override or is_placed(notice, override):
            continue
        for place in (notice, *notice.get("sources", [])):
            place["latitude"] = override["latitude"]
            place["longitude"] = override["longitude"]
            raw = place.get("raw")
            if raw and "latitude" in raw:
                apply_override(raw, override)
        count += 1
    return count


def update_file(path, change, overrides):
    data = read_json(path)
    records = data["locations"] if isinstance(data, dict) else data
    count = change(records, overrides)
    if count and isinstance(data, dict):
        recount_partial_matches(data)
    if count:
        write_json(path, data)
    return count


def recount_partial_matches(lookup):
    summary = lookup["summary"]
    rows = lookup["locations"]
    summary["partial_matches"] = sum(bool(row["google_partial_match"]) for row in rows)
    for dataset, item in summary["datasets"].items():
        item["partial_matches"] = sum(
            bool(row["google_partial_match"]) for row in rows if row["dataset"] == dataset
        )


def main():
    parser = argparse.ArgumentParser(description="Apply manual geocode overrides")
    parser.add_argument("--output", type=Path, default=OUTPUT, help="the food-health output folder")
    args = parser.parse_args()

    overrides = read_json(args.output / "geocoding" / "geocode_location_overrides.json")
    water = args.output / "water"
    results = {"restaurants.json": update_file(args.output / "restaurants.json", apply_to_records, overrides)}
    for filename in WATER_FILES:
        results[filename] = update_file(water / filename, apply_to_records, overrides)
    results[COMBINED_NOTICES] = update_file(water / COMBINED_NOTICES, apply_to_combined, overrides)
    lookup = args.output / "geocoding" / "geocoded_locations.json"
    results[lookup.name] = update_file(lookup, apply_to_records, overrides)
    print(results)


if __name__ == "__main__":
    main()
