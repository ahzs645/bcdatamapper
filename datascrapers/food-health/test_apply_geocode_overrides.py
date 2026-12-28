import copy
import unittest

import apply_geocode_overrides as geocode

OVERRIDE = {
    "name": "Pumphouse",
    "city": "Dease Lake",
    "latitude": 58.4,
    "longitude": -129.9,
    "formatted_address": "2nd Ave, Dease Lake, BC",
    "location_type": "GEOMETRIC_CENTER",
    "quality": "review",
    "notes": "Checked by hand",
    "sources": ["https://example.org"],
}


class ApplyOverridesTest(unittest.TestCase):
    def test_moves_a_record_once_and_drops_what_described_the_old_point(self):
        records = [
            {"name": "Pumphouse", "city": "Dease Lake", "latitude": 54.0, "longitude": -128.6,
             "google_place_id": "old", "google_expected_city_distance_km": 493.8},
            {"name": "Pumphouse", "city": "Kitimat", "latitude": 54.0, "longitude": -128.6},
        ]
        elsewhere = copy.deepcopy(records[1])
        self.assertEqual(geocode.apply_to_records(records, [OVERRIDE]), 1)
        self.assertEqual((records[0]["latitude"], records[0]["longitude"]), (58.4, -129.9))
        self.assertIsNone(records[0]["google_place_id"])
        self.assertNotIn("google_expected_city_distance_km", records[0])
        self.assertEqual(records[1], elsewhere)
        self.assertEqual(geocode.apply_to_records(records, [OVERRIDE]), 0)

    def test_moves_a_merged_notice_with_its_sources(self):
        place = {"latitude": 54.0, "longitude": -128.6}
        notice = {"name": "Pumphouse", "location_summary": "Dease Lake", **place,
                  "sources": [{"name": "Pumphouse", **place, "raw": {"name": "Pumphouse", **place}}]}
        self.assertEqual(geocode.apply_to_combined([notice], [OVERRIDE]), 1)
        for record in (notice, notice["sources"][0], notice["sources"][0]["raw"]):
            self.assertEqual(record["latitude"], 58.4)

    def test_every_committed_file_holds_the_committed_overrides(self):
        geocoding = geocode.OUTPUT / "geocoding"
        water = geocode.OUTPUT / "water"
        overrides = geocode.read_json(geocoding / "geocode_location_overrides.json")
        files = {name: geocode.read_json(water / name) for name in (*geocode.WATER_FILES, geocode.COMBINED_NOTICES)}
        files["lookup"] = geocode.read_json(geocoding / "geocoded_locations.json")["locations"]
        for override in overrides:
            found = [(name, record) for name, records in files.items() for record in records
                     if geocode.matches(record, override)]
            self.assertIn("drinking_water_facilities.json", {name for name, _ in found}, override["name"])
            for name, record in found:
                self.assertTrue(geocode.is_placed(record, override), f"{override['name']} in {name}")


if __name__ == "__main__":
    unittest.main()
