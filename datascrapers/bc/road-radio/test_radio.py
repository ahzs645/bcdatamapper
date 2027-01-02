"""Run with python -m unittest from this directory. No network or PDF required."""

import gzip
import json
import os
import unittest
from collections import Counter, defaultdict
from pathlib import Path

import shapely as sh
from shapely.geometry import shape

from extract import ROOT, SOURCES, paths, road_palette
from references import compare, markers


class TestRadio(unittest.TestCase):
    def test_legend_ambiguity(self):
        swatches = [["fff", 10.08, "-", "", [2843, y, 2885, y]] for y in range(35)]
        self.assertEqual(len(road_palette(12, swatches)["fff"]), 35)
        with self.assertRaises(ValueError):
            road_palette(12, swatches[:-1])

    def test_keep_separate_subpaths(self):
        mark = [None] * 5 + [False, [["l", [0, 1], [1, 1]], ["l", [9, 1], [10, 1]]]]
        self.assertEqual([line.length for line in paths(mark)], [1, 1])

    def test_conflicting_and_missing(self):
        bank = {"RR-01": "150.080", "LD-6": "151.88"}
        self.assertEqual(compare(bank, [("RR1", "150.08")])["missing"], ["LD-6"])
        with self.assertRaises(ValueError):
            compare(bank, [("RR01", "150.09")])

    def test_observations(self):
        row = '<wpt lat="50" lon="-117"><name>0</name></wpt>'
        self.assertEqual(
            markers("<gpx>" + row * 2 + "</gpx>"), [dict(point=[-117, 50], km="0")]
        )
        self.assertEqual(len(self.snapshot("kilometres")["points"]), 138)

    def snapshot(self, name):
        return json.loads((ROOT / "output" / (name + ".json")).read_text())

    def test_inventory(self):
        release = self.snapshot("coverage")
        self.assertEqual({r["sheet"] for r in release}, set(range(1, 28)))
        self.assertEqual(len({s["sha256"] for s in SOURCES}), 27)
        self.assertEqual(
            [sum(r[k] for r in release) for k in ("zones", "roads")], [745, 528]
        )
        self.assertEqual([r["sheet"] for r in release if not r["referenced"]], [1, 25])
        self.assertTrue(all(r["metrics"]["maxAreaChangePct"] <= 2 for r in release))
        refs = self.snapshot("references")
        self.assertEqual(len(refs["signs"]), 18)
        self.assertEqual(refs["checks"]["TobGrab"]["matched"], 40)

    @unittest.skipUnless(
        os.getenv("RADIO_GEOMETRY"), "Pass RADIO_GEOMETRY to validate private output"
    )
    def test_private_geometry(self):
        raw = json.loads(
            gzip.decompress(Path(os.environ["RADIO_GEOMETRY"]).read_bytes())
        )
        self.assertEqual(raw["sources"], SOURCES)
        ids = set()
        polygons = defaultdict(list)
        totals = Counter()
        for row in raw["features"]:
            p = row["properties"]
            geom = shape(row["geometry"])
            self.assertNotIn(p["id"], ids)
            ids.add(p["id"])
            self.assertTrue(geom.is_valid and not geom.is_empty)
            self.assertTrue(sh.box(-140, 47, -113, 61).covers(geom))
            self.assertIn(p["channel"], {f"RR-{i:02}" for i in range(1, 36)})
            totals[p["sheet"], p["kind"]] += 1
            if p["kind"] == "zone":
                polygons[p["sheet"]].append(geom)
            if p["sheet"] == 27:
                self.assertEqual(p["status"], "Proposed")
        for row in self.snapshot("coverage"):
            i = row["sheet"]
            self.assertEqual(
                [totals[i, "zone"], totals[i, "road"]], [row["zones"], row["roads"]]
            )
            if polygons[i]:
                self.assertTrue(sh.coverage_is_valid(polygons[i]))
                tree = sh.STRtree(polygons[i])
                for j, g in enumerate(polygons[i]):
                    for k in tree.query(g, predicate="intersects"):
                        if j < k:
                            self.assertEqual(g.intersection(polygons[i][k]).area, 0)
