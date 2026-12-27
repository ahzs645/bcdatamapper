#!/usr/bin/env python3
"""Build the Northern Region wildlife collision snapshot from the ministry's workbooks.

The five workbooks overlap by a year, so each record of 1988, 1998, 2008 and 2018 is in
two of them. A record is counted once, by its ministry id.

    sync-bc-wars.py             download the workbooks and rebuild the snapshot
    sync-bc-wars.py --rebuild   rebuild it from the committed CSV, without downloading
"""
import csv
import gzip
import io
import json
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import Request, urlopen

OUTPUT_DIR = Path(__file__).resolve().parent / "output"
SOURCE_PAGE = "https://www2.gov.bc.ca/gov/content/transportation/transportation-infrastructure/engineering-standards-guidelines/environmental-management/wildlife-management/wildlife-accident-reporting-system"
SOURCE_LICENSE = "WARS Data Use Licence Agreement 2026"
SOURCE_CITATION = "British Columbia Ministry of Transportation and Transit Wildlife Accident Reporting System, © 2025 Province of British Columbia. All rights reserved."

# Ministry maintenance service areas 18 through 28 make up the Northern
# Region. Filtering on this stable source field avoids the spelling and casing
# variants present in Nearest.Town while covering the full highway corridors
# around Quesnel, Prince George, Vanderhoof, Burns Lake, and Mackenzie.
NORTHERN_REGION_SERVICE_AREAS = set(range(18, 29))

SOURCE_FILES = [
    {
        "id": "2018_2025",
        "title": "WARS 2018 to 2025",
        "url": "https://www2.gov.bc.ca/assets/gov/driving-and-transportation/transportation-infrastructure/engineering-standards-and-guidelines/environment/wars/historical-data/2018_to_2025_wars_historic_data.xlsx",
    },
    {
        "id": "2008_2018",
        "title": "WARS 2008 to 2018",
        "url": "https://www2.gov.bc.ca/assets/gov/driving-and-transportation/transportation-infrastructure/engineering-standards-and-guidelines/environment/wars/historical-data/2008_to_2018_wars_historic_data.xlsx",
    },
    {
        "id": "1998_2008",
        "title": "WARS 1998 to 2008",
        "url": "https://www2.gov.bc.ca/assets/gov/driving-and-transportation/transportation-infrastructure/engineering-standards-and-guidelines/environment/wars/historical-data/1998_to_2008_wars_historic_data.xlsx",
    },
    {
        "id": "1988_1998",
        "title": "WARS 1988 to 1998",
        "url": "https://www2.gov.bc.ca/assets/gov/driving-and-transportation/transportation-infrastructure/engineering-standards-and-guidelines/environment/wars/historical-data/1988_to_1998_wars_historic_data.xlsx",
    },
    {
        "id": "1978_1988",
        "title": "WARS 1978 to 1988",
        "url": "https://www2.gov.bc.ca/assets/gov/driving-and-transportation/transportation-infrastructure/engineering-standards-and-guidelines/environment/wars/historical-data/1978_to_1988_wars_historic_data.xlsx",
    },
]

FIELDNAMES = [
    "id",
    "accidentDate",
    "year",
    "timeOfKill",
    "nearestTown",
    "species",
    "sex",
    "age",
    "quantity",
    "latitude",
    "longitude",
    "serviceArea",
    "dataSet",
    "sourceFile",
]


NUMBER_FIELDS = ("year", "quantity", "latitude", "longitude", "serviceArea")


def clean_text(value):
    if value is None:
        return ""
    return str(value).strip()


def parse_date(value):
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = clean_text(value)
    if not text:
        return ""
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            pass
    return text


def parse_number(value):
    if value is None or value == "":
        return ""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return ""
    if number.is_integer():
        return int(number)
    return number


def download(url, path):
    request = Request(url, headers={"User-Agent": "PGMaps data sync (https://github.com/) Python"})
    with urlopen(request) as response:
        path.write_bytes(response.read())


def rows_from_workbook(path, source_file):
    # Imported here so --rebuild and the tests need only the standard library.
    from openpyxl import load_workbook

    workbook = load_workbook(path, read_only=True, data_only=True)
    sheet = workbook[workbook.sheetnames[0]]
    rows = sheet.iter_rows(values_only=True)
    headers = [clean_text(value) for value in next(rows)]
    index = {header: offset for offset, header in enumerate(headers)}

    for row in rows:
        service_area = parse_number(row[index["Service.Area"]])
        if service_area not in NORTHERN_REGION_SERVICE_AREAS:
            continue

        nearest_town = clean_text(row[index["Nearest.Town"]])
        latitude = parse_number(row[index["Latitude"]])
        longitude = parse_number(row[index["Longitude"]])
        if latitude == "" or longitude == "":
            continue

        yield {
            "id": clean_text(row[index["ID"]]),
            "accidentDate": parse_date(row[index["Accident.Date"]]),
            "year": parse_number(row[index["Year"]]),
            "timeOfKill": clean_text(row[index["Time.of.Kill"]]),
            "nearestTown": nearest_town,
            "species": clean_text(row[index["Species"]]) or "Unknown",
            "sex": clean_text(row[index["Sex"]]),
            "age": clean_text(row[index["Age"]]),
            "quantity": parse_number(row[index["Quantity"]]) or 1,
            "latitude": latitude,
            "longitude": longitude,
            "serviceArea": service_area,
            "dataSet": clean_text(row[index["Data.Set"]]),
            "sourceFile": source_file["id"],
        }


def drop_repeats(rows):
    """Keep the first row of each id, so list the newest workbook first.

    Rows that share an id must agree in everything but the workbook they came from: a
    ministry that corrects a record in one workbook, or reuses an id, is for a person to
    look at, not for this script to settle by order.
    """
    kept = {}
    for row in rows:
        if not row["id"]:
            raise ValueError(f"A row of {row['sourceFile']} dated {row['accidentDate']} has no id")
        first = kept.setdefault(row["id"], row)
        differs = [name for name in FIELDNAMES if name != "sourceFile" and first[name] != row[name]]
        if differs:
            raise ValueError(
                f"Record {row['id']} differs between {first['sourceFile']} and {row['sourceFile']}: {', '.join(differs)}"
            )
    return list(kept.values())


def rows_from_snapshot(path):
    """The committed CSV as rows, with the same types a workbook gives."""
    text = gzip.decompress(path.read_bytes()).decode("utf-8")
    order = {source["id"]: position for position, source in enumerate(SOURCE_FILES)}
    rows = [
        {**row, **{name: parse_number(row[name]) for name in NUMBER_FIELDS}}
        for row in csv.DictReader(io.StringIO(text))
    ]
    return sorted(rows, key=lambda row: order[row["sourceFile"]])


def to_geojson(rows):
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "id": row["id"],
                "geometry": {
                    "type": "Point",
                    "coordinates": [row["longitude"], row["latitude"]],
                },
                "properties": {
                    "id": row["id"],
                    "accidentDate": row["accidentDate"],
                    "year": row["year"],
                    "timeOfKill": row["timeOfKill"],
                    "nearestTown": row["nearestTown"],
                    "species": row["species"],
                    "sex": row["sex"],
                    "age": row["age"],
                    "quantity": row["quantity"],
                    "serviceArea": row["serviceArea"],
                    "dataSet": row["dataSet"],
                    "sourceFile": row["sourceFile"],
                },
            }
            for row in rows
        ],
    }


def download_rows():
    all_rows = []
    source_summaries = []

    with TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        for source_file in SOURCE_FILES:
            xlsx_path = tmp_path / f"{source_file['id']}.xlsx"
            print(f"Downloading {source_file['title']}")
            download(source_file["url"], xlsx_path)
            file_rows = list(rows_from_workbook(xlsx_path, source_file))
            all_rows.extend(file_rows)
            source_summaries.append({
                **source_file,
                "rows": len(file_rows),
            })
            print(f"{source_file['title']}: {len(file_rows)} Northern Region rows")

    return all_rows, source_summaries


def write_snapshot(source_rows, source_summaries, generated_at, output_dir=OUTPUT_DIR):
    all_rows = drop_repeats(source_rows)
    # From the workbooks' own row counts, so a rebuild of a clean snapshot still says it.
    repeated_rows = sum(source["rows"] for source in source_summaries) - len(all_rows)
    all_rows.sort(key=lambda row: (int(row["year"] or 0), row["accidentDate"], row["id"]))

    csv_buffer = io.StringIO(newline="")
    writer = csv.DictWriter(csv_buffer, fieldnames=FIELDNAMES)
    writer.writeheader()
    writer.writerows(all_rows)
    csv_path = output_dir / "northern_region_wildlife_accidents.csv.gz"
    csv_path.write_bytes(gzip.compress(csv_buffer.getvalue().encode("utf-8"), compresslevel=9, mtime=0))

    geojson_bytes = f"{json.dumps(to_geojson(all_rows), separators=(',', ':'))}\n".encode("utf-8")
    geojson_path = output_dir / "northern_region_wildlife_accidents.geojson.gz"
    geojson_path.write_bytes(gzip.compress(geojson_bytes, compresslevel=9, mtime=0))

    species_counts = Counter()
    year_counts = Counter()
    total_quantity = 0
    for row in all_rows:
        quantity = int(row["quantity"] or 0)
        species_counts[row["species"]] += quantity
        year_counts[str(row["year"])] += quantity
        total_quantity += quantity

    years = sorted(int(year) for year in year_counts if year.isdigit())
    manifest = {
        "source": "BC Ministry of Transportation and Transit Wildlife Accident Reporting System",
        "sourcePage": SOURCE_PAGE,
        "sourceLicense": SOURCE_LICENSE,
        "sourceCitation": SOURCE_CITATION,
        "coverage": "BC Ministry of Transportation and Transit Northern Region service areas 18-28 with coordinates",
        "serviceAreas": sorted(NORTHERN_REGION_SERVICE_AREAS),
        "generatedAt": generated_at,
        "csv": "/data/wars/northern_region_wildlife_accidents.csv.gz",
        "geojson": "/data/wars/northern_region_wildlife_accidents.geojson.gz",
        "rows": len(all_rows),
        "repeatedRowsDropped": repeated_rows,
        "totalQuantity": total_quantity,
        "yearStart": years[0] if years else None,
        "yearEnd": years[-1] if years else None,
        "species": [{"name": name, "count": count} for name, count in species_counts.most_common()],
        "years": [{"year": int(year), "count": count} for year, count in sorted(year_counts.items()) if year.isdigit()],
        "sourceFiles": source_summaries,
        "fields": FIELDNAMES,
    }
    (output_dir / "manifest.json").write_text(f"{json.dumps(manifest, indent=2)}\n", encoding="utf-8")
    print(f"Wrote {len(all_rows)} rows to {output_dir}, without {repeated_rows} repeated between workbooks")


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for stale_name in (
        "prince_george_wildlife_accidents.csv",
        "prince_george_wildlife_accidents.geojson",
        "northern_region_wildlife_accidents.csv",
        "northern_region_wildlife_accidents.geojson",
    ):
        (OUTPUT_DIR / stale_name).unlink(missing_ok=True)

    if "--rebuild" in sys.argv[1:]:
        # The records are as old as the download they came from, so its date stays.
        manifest = json.loads((OUTPUT_DIR / "manifest.json").read_text(encoding="utf-8"))
        rows = rows_from_snapshot(OUTPUT_DIR / "northern_region_wildlife_accidents.csv.gz")
        write_snapshot(rows, manifest["sourceFiles"], manifest["generatedAt"])
        return
    rows, source_summaries = download_rows()
    write_snapshot(rows, source_summaries, datetime.now(timezone.utc).isoformat())


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(exc, file=sys.stderr)
        sys.exit(1)
