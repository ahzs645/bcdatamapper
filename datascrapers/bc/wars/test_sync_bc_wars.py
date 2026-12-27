"""Run with: npm run test:wars"""
import csv
import gzip
import importlib.util
import io
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("sync_bc_wars", HERE / "sync-bc-wars.py")
wars = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wars)


def record(**changes):
    row = {name: "" for name in wars.FIELDNAMES}
    return {
        **row,
        "id": "A1",
        "accidentDate": "2018-03-01",
        "year": 2018,
        "species": "Moose",
        "quantity": 1,
        "latitude": 53.9,
        "longitude": -122.7,
        "serviceArea": 20,
        "sourceFile": "2018_2025",
        **changes,
    }


def read_csv(path):
    return list(csv.DictReader(io.StringIO(gzip.decompress(path.read_bytes()).decode("utf-8"))))


class RepeatedRecords(unittest.TestCase):
    def test_a_record_in_two_workbooks_counts_once(self):
        rows = [record(), record(id="B2"), record(sourceFile="2008_2018")]
        kept = wars.drop_repeats(rows)
        self.assertEqual([row["id"] for row in kept], ["A1", "B2"])
        self.assertEqual(kept[0]["sourceFile"], "2018_2025")

    def test_two_records_that_only_look_alike_are_both_kept(self):
        self.assertEqual(len(wars.drop_repeats([record(), record(id="B2")])), 2)

    def test_an_id_with_two_different_records_stops_the_build(self):
        with self.assertRaisesRegex(ValueError, "A1.*quantity"):
            wars.drop_repeats([record(), record(sourceFile="2008_2018", quantity=2)])

    def test_a_record_without_an_id_stops_the_build(self):
        with self.assertRaisesRegex(ValueError, "no id"):
            wars.drop_repeats([record(id="")])

    def test_the_manifest_counts_what_was_written_and_what_was_dropped(self):
        rows = [record(quantity=2), record(quantity=2, sourceFile="2008_2018")]
        sources = [{"id": "2018_2025", "rows": 1}, {"id": "2008_2018", "rows": 1}]
        with TemporaryDirectory() as folder:
            wars.write_snapshot(rows, sources, "2026-01-01", Path(folder))
            manifest = json.loads((Path(folder) / "manifest.json").read_text())
        self.assertEqual((manifest["rows"], manifest["totalQuantity"], manifest["repeatedRowsDropped"]), (1, 2, 1))
        self.assertEqual(manifest["years"], [{"year": 2018, "count": 2}])


class CommittedSnapshot(unittest.TestCase):
    def test_every_id_is_there_once_and_the_manifest_agrees(self):
        output = HERE / "output"
        manifest = json.loads((output / "manifest.json").read_text())
        rows = read_csv(output / "northern_region_wildlife_accidents.csv.gz")
        features = json.loads(gzip.decompress((output / "northern_region_wildlife_accidents.geojson.gz").read_bytes()))
        ids = [row["id"] for row in rows]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(ids, [feature["id"] for feature in features["features"]])
        self.assertEqual(manifest["rows"], len(ids))
        self.assertEqual(manifest["totalQuantity"], sum(int(row["quantity"]) for row in rows))


if __name__ == "__main__":
    unittest.main()
