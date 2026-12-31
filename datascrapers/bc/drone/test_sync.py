import gzip
import json
import math
import unittest
from pathlib import Path

from sync import normalize

OUTPUT = Path(__file__).resolve().parent / "output"


class SnapshotTest(unittest.TestCase):
    def test_models(self):
        profiles = json.loads((OUTPUT / "models.json").read_bytes())
        self.assertGreater(len(profiles), 0)
        self.assertEqual(len(profiles), len({p["id"] for p in profiles}))
        for p in profiles:
            self.assertRegex(p["id"], r"^[a-z0-9]+(-[a-z0-9]+)*$")
            self.assertTrue(p["brand"] and p["model"])
            self.assertRegex(p["source"], "^https://")
            self.assertIn(p["weightQualifier"], ("under", "approx", "listed"))
            for key in ("weightG", "minutes", "windMs", "minC", "maxC"):
                value = p[key]
                if value is not None:
                    self.assertTrue(math.isfinite(value))
                    if key in ("weightG", "minutes", "windMs"):
                        self.assertGreater(value, 0)
            if None not in (p["minC"], p["maxC"]):
                self.assertLess(p["minC"], p["maxC"])

    def test_layers(self):
        meta = json.loads((OUTPUT / "bc-metadata.json").read_bytes())
        for filename, layer in meta["layers"].items():
            data = (OUTPUT / filename).read_bytes()
            self.assertEqual(layer["bytes"], len(data))
            if filename.endswith(".gz"):
                data = gzip.decompress(data)
            self.assertEqual(layer["rawBytes"], len(data))
            rows = json.loads(data)["features"]
            self.assertEqual(len(rows), layer["count"])
            self.assertEqual(len({r["id"] for r in rows}), len(rows))
            props = {r["properties"]["id"]: r["properties"] for r in rows}
            self.assertEqual(len(props), len(rows))
            if filename.startswith("airports"):
                self.assertEqual(props["CYXS"]["kind"], "airport")
                self.assertEqual(props["CBG8"]["kind"], "heliport")
            else:
                self.assertTrue(all(p["category"] == "park" for p in props.values()))

    def test_reject_partial_and_broken_geometry(self):
        data = dict(features=[{}], numberMatched=2, numberReturned=1)
        with self.assertRaises(ValueError):
            normalize("areas", data)
        data.update(numberMatched=1, crs=dict(properties=dict(name="EPSG::4326")),
                    features=[dict(properties={}, geometry=dict(type="Polygon", coordinates=[[]]))])
        with self.assertRaises(ValueError):
            normalize("areas", data)


if __name__ == "__main__":
    unittest.main()
