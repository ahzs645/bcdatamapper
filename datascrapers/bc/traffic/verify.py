"""Check the shipped bytes without needing the source cache."""

from pathlib import Path
import gzip
import sqlite3
import unittest


class TrafficSnapshot(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect(":memory:")
        path = Path(__file__).resolve().parent / "output/traffic.sqlite.gz"
        cls.db.deserialize(gzip.decompress(path.read_bytes()))

    def scalar(self, sql):
        return self.db.execute(sql).fetchone()[0]

    def test_integrity(self):
        self.assertEqual(self.scalar("PRAGMA integrity_check"), "ok")
        self.assertFalse(self.db.execute("PRAGMA foreign_key_check").fetchall())
        self.assertEqual(self.scalar("SELECT count(*) FROM city_sites"), 169)
        self.assertEqual(self.scalar("SELECT count(*) FROM monitoring_stations"), 915)
        self.assertEqual(
            self.scalar("SELECT count(*) FROM survey_index WHERE has_turns"), 81
        )
        self.assertEqual(self.scalar("SELECT count(*) FROM historical_counts"), 3229)

    def test_road_totals(self):
        self.assertEqual(
            self.scalar("SELECT count(*) FROM road_hours WHERE day LIKE '2025-%'"), 8184
        )
        self.assertEqual(
            self.scalar("SELECT count(*) FROM road_hours WHERE day LIKE '2026-07-%'"), 0
        )
        self.assertEqual(
            self.scalar(
                "SELECT vehicles FROM weekly WHERE year=2025 AND hour=16 AND weekday=5"
            ),
            2170,
        )
        self.assertEqual(
            self.scalar("""SELECT count(*) FROM (
            SELECT day,hour FROM hourly GROUP BY day,hour HAVING count(*)!=8
            OR sum(CASE WHEN channel='Road' THEN vehicles ELSE 0 END)
            !=sum(CASE WHEN channel IN ('S','N') THEN vehicles ELSE 0 END))"""),
            0,
        )

    def test_turns_and_classes(self):
        self.assertEqual(
            self.scalar("SELECT count(*) FROM survey_index WHERE has_classes"), 78
        )
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM import_notes WHERE note='Workbook is encrypted'"
            ),
            15,
        )
        self.assertEqual(
            self.scalar("""SELECT vehicles FROM vehicle_classes
            WHERE study='103' AND minute=1065 AND category='Trucks'"""),
            7,
        )
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM import_notes WHERE source='103' AND note LIKE '%printed volume 0%'"
            ),
            1,
        )
        self.assertEqual(
            self.scalar("""SELECT count(*) FROM (
            SELECT study,minute FROM turns GROUP BY 1,2 HAVING count(*)!=4)"""),
            0,
        )
        self.assertEqual(
            self.scalar("""SELECT count(*) FROM
            (SELECT study,minute,sum(vehicles) AS v FROM vehicle_classes GROUP BY 1,2)
            JOIN (SELECT study,minute,sum(turn_left+through+turn_right) AS n FROM turns GROUP BY 1,2)
            USING(study,minute) WHERE v!=n"""),
            0,
        )
        self.assertEqual(
            self.scalar("SELECT sum(vehicles) FROM vehicle_classes WHERE study='912'"),
            39690,
        )
        self.assertEqual(
            self.scalar("SELECT count(*) FROM turns WHERE study LIKE 'pg-%'"), 392 * 4
        )
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM turns WHERE study LIKE 'pg-106-%' AND minute IN (780,930,945)"
            ),
            0,
        )

    def test_bicycles(self):
        self.assertEqual(
            self.scalar("SELECT count(*) FROM survey_index WHERE has_bicycle_turns"), 4
        )
        self.assertEqual(
            self.db.execute("""SELECT study,count(*),sum(turn_left+through+turn_right)
            FROM bicycle_turns GROUP BY study ORDER BY study""").fetchall(),
            [("933", 112, 24), ("945", 112, 23), ("947", 112, 45), ("952", 112, 12)],
        )
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM vehicle_classes WHERE category='Bicycles'"
            ),
            0,
        )

    def test_safety(self):
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM matched_safety WHERE metres>75 OR local!=1"
            ),
            0,
        )
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM matched_safety WHERE year=2024 AND segment!='544'"
            ),
            0,
        )
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM safety WHERE source='ICBC' AND lon IS NULL"
            ),
            1284,
        )


if __name__ == "__main__":
    unittest.main()
