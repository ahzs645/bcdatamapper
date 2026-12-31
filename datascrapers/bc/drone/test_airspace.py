import gzip
import hashlib
import json
import unittest
from collections import Counter

import airspace


def rectangle(west, south, east, north):
    return [[west, south], [east, south], [east, north], [west, north], [west, south]]


def example():
    return {
        "type": "Feature",
        "geometry": {"type": "Polygon", "coordinates": [rectangle(-130, 52, -119, 58)]},
        "properties": {
            "_id": "one",
            "name": "Example",
            "country": "CA",
            "type": 0,
            "icaoClass": 3,
            "lowerLimit": {"value": 0, "unit": 1, "referenceDatum": 0},
            "upperLimit": {"value": 5500, "unit": 1, "referenceDatum": 1},
            "updatedAt": "2023-03-10T12:00:00Z",
            "byNotam": False,
        },
    }


def raw(*features):
    return json.dumps({"type": "FeatureCollection", "features": features}).encode()


class AirspaceTests(unittest.TestCase):
    def test_intersection_includes_crossings_and_boundary_contacts(self):
        outer = rectangle(-150, 40, -110, 70)
        self.assertTrue(airspace.intersects([outer]))
        self.assertTrue(airspace.intersects([rectangle(-145, 52, -103, 54)]))
        self.assertTrue(airspace.intersects([rectangle(-113, 61, -110, 63)]))
        self.assertFalse(airspace.intersects([outer, rectangle(-141, 47, -112, 62)]))
        self.assertFalse(airspace.intersects([[[-145, 50], [-138, 44], [-145, 44], [-145, 50]]]))

    def test_by_notam_is_not_an_activation_flag(self):
        p = example()["properties"]
        self.assertIsNone(airspace.normalize(p)["byNotam"])
        self.assertIs(airspace.normalize({**p, "name": "TEST OCSL BY NOTAM"})["byNotam"], True)
        self.assertIs(airspace.normalize({**p, "byNotam": True})["byNotam"], True)

    def test_openair_cross_check(self):
        local = example()
        labels = "AC D\nAY NONE\nAN Example\nAL GND\nAH 5500ft AMSL\n"
        airspace.check_openair([local], labels)
        with self.assertRaisesRegex(ValueError, "mismatch"):
            airspace.check_openair([local], labels.replace("AMSL", "AGL"))
        with self.assertRaisesRegex(ValueError, "counts"):
            airspace.check_openair([local], labels * 2)
        self.assertEqual(airspace.limit_label({"value": 180, "unit": 6, "referenceDatum": 2}), "FL180")
        self.assertEqual(airspace.limit_label({"value": 700, "unit": 1, "referenceDatum": 0}), "700 ft AGL")
        with self.assertRaisesRegex(ValueError, "Unverified"):
            airspace.limit_label({"value": 700, "unit": 7, "referenceDatum": 1})

    def test_determinism_identifiers_and_unchanged_geometry(self):
        local, far = example(), example()
        local["geometry"]["coordinates"] = [rectangle(-150, 52, -119, 58)]
        far["properties"]["_id"] = "two"
        far["geometry"]["coordinates"] = [rectangle(-74, 44, -73, 45)]
        result = airspace.build(raw(local, far))
        self.assertEqual(result, airspace.build(raw(local, far)))
        features = json.loads(gzip.decompress(result["airspace.geojson.gz"]))["features"]
        self.assertEqual([f["id"] for f in features], ["one"])
        self.assertEqual(features[0]["geometry"], local["geometry"])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            airspace.build(raw(local, local))
        with self.assertRaisesRegex(ValueError, "No airspace"):
            airspace.build(raw(far))

    def test_checked_in_snapshot(self):
        payload = (airspace.OUTPUT / "airspace.geojson.gz").read_bytes()
        metadata = json.loads((airspace.OUTPUT / "airspace-metadata.json").read_bytes())
        self.assertEqual(hashlib.sha256(payload).hexdigest(), metadata["gzipSha256"])
        collection = json.loads(gzip.decompress(payload))
        for key, expected in airspace.NOTICE.items():
            self.assertEqual(metadata[key], expected)
            self.assertEqual(collection[key], expected)
        features = collection["features"]
        self.assertEqual(len({f["id"] for f in features}), metadata["featureCount"])
        self.assertTrue(all(f["id"] == f["properties"]["id"] for f in features))
        self.assertTrue(all(airspace.intersects(f["geometry"]["coordinates"]) for f in features))
        props = [f["properties"] for f in features]
        self.assertEqual(Counter(p["category"] for p in props), metadata["categories"])
        self.assertEqual(Counter(p["updated"] for p in props), metadata["recordUpdateDates"])
        self.assertEqual(sum(p["byNotam"] is True for p in props), metadata["notamMentions"])
        self.assertTrue(any(p["name"] == "PRINCE GEORGE CZ" and p["lower"] == "GND" for p in props))


if __name__ == "__main__":
    unittest.main()
