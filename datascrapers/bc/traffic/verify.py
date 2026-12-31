"""Check the shipped bytes without needing the source cache."""

import gzip
import sqlite3
import unittest
from pathlib import Path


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
            self.scalar(
                "SELECT count(*) FROM survey_index JOIN survey_imports ON survey=feature_id WHERE local=1 AND has_turns"
            ),
            96,
        )
        self.assertEqual(self.scalar("SELECT count(*) FROM historical_counts"), 3229)

    def test_historical_layouts(self):
        self.assertEqual(
            self.scalar("SELECT count(*) FROM study_layouts WHERE layout IS NOT NULL"),
            94,
        )
        self.assertEqual(
            self.scalar("SELECT count(DISTINCT study) FROM survey_roads"), 278
        )
        self.assertEqual(
            self.scalar("SELECT count(*) FROM survey_roads WHERE street IS NULL"), 108
        )
        self.assertFalse(self.db.execute("""
            SELECT study FROM survey_approaches JOIN junction_evidence USING(layout)
            GROUP BY study HAVING count(DISTINCT approach)<>count(DISTINCT ordinal)
            OR cast(substr(day,1,4) as integer) NOT BETWEEN min(year) AND max(year)
        """).fetchall())
        self.assertFalse(self.db.execute("""
            SELECT study FROM survey_approaches JOIN survey_roads USING(study,approach)
            WHERE survey_roads.street IS NULL
        """).fetchall())
        self.assertFalse(self.db.execute("""
            SELECT study FROM study_layouts s JOIN junction_changes c ON s.layout=c.earlier
            WHERE cast(substr(day,1,4) as integer)>=year
        """).fetchall())
        self.assertEqual(
            self.db.execute("""
            SELECT day,a.kind,c.year,b.kind FROM study_layouts s
            JOIN junction_layouts a ON s.layout=a.id JOIN junction_changes c ON a.id=c.earlier
            JOIN junction_layouts b ON b.id=c.later WHERE study='101'
        """).fetchone(),
            ("2001-02-08", "four-way", 2009, "roundabout"),
        )
        self.assertEqual(
            list(self.db.execute("""
            SELECT approach,street FROM survey_approaches WHERE study='87' ORDER BY ordinal
        """)),
            [("N", "River Road"), ("E", "1st Avenue"), ("S", "Carney Street")],
        )
        self.assertEqual(
            self.scalar(
                "SELECT sum(pedestrians) FROM pedestrian_crossings WHERE study='87' AND approach='W'"
            ),
            7,
        )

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
            self.scalar(
                "SELECT count(*) FROM survey_index JOIN survey_imports ON survey=feature_id WHERE local=1 AND has_classes"
            ),
            93,
        )
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM survey_imports WHERE local=1 AND status='encrypted'"
            ),
            0,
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
            self.scalar(
                "SELECT count(*) FROM survey_index JOIN survey_imports ON survey=feature_id WHERE local=1 AND has_bicycle_turns"
            ),
            4,
        )
        self.assertEqual(
            self.db.execute(
                """SELECT study,count(*),sum(turn_left+through+turn_right)
            FROM bicycle_turns JOIN survey_imports ON survey=study WHERE local=1 GROUP BY study ORDER BY study"""
            ).fetchall(),
            [("933", 112, 24), ("945", 112, 23), ("947", 112, 45), ("952", 112, 12)],
        )
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM vehicle_classes WHERE category='Bicycles'"
            ),
            0,
        )

    def test_supplied_surveys(self):
        records = self.db.execute("""
            WITH volumes AS (
              SELECT study,count(distinct minute) AS periods,sum(turn_left+through+turn_right) AS vehicles
              FROM turns GROUP BY study
            ), crossings AS (
              SELECT study,sum(pedestrians) AS pedestrians FROM pedestrian_crossings GROUP BY study
            )
            SELECT CAST(survey AS INTEGER),periods,vehicles,pedestrians
            FROM survey_imports JOIN volumes ON survey=volumes.study
            LEFT JOIN crossings USING(study)
            WHERE detail LIKE 'Counts from a supplied readable copy%' AND local=1
            ORDER BY CAST(survey AS INTEGER)""").fetchall()
        self.assertEqual(
            records,
            [
                (48, 32, 7885, 11),
                (49, 32, 5312, 2),
                (50, 32, 9629, 14),
                (53, 32, 19774, 43),
                (62, 32, 7171, 24),
                (65, 32, 9510, 245),
                (66, 32, 21756, 143),
                (67, 32, 15563, 124),
                (68, 32, 20731, 198),
                (69, 32, 16499, 151),
                (70, 32, 11415, 1),
                (72, 32, 9383, 15),
                (73, 32, 8831, None),
                (75, 32, 4637, 5),
                (78, 32, 6025, None),
            ],
        )
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM survey_imports WHERE local AND status IN ('turns','short count')"
            ),
            98,
        )
        self.assertEqual(
            self.scalar("SELECT count(*) FROM survey_imports WHERE status='encrypted'"),
            0,
        )

    def test_regional_surveys(self):
        records = self.db.execute("""
            WITH volumes AS (
                SELECT study,count(distinct minute) AS periods,sum(turn_left+through+turn_right) AS vehicles
                FROM turns GROUP BY study
            ), crossings AS (
                SELECT study,count(distinct minute) AS walking_periods,sum(pedestrians) AS pedestrians
                FROM pedestrian_crossings GROUP BY study
            )
            SELECT CAST(survey AS INTEGER),periods,vehicles,walking_periods,pedestrians
            FROM survey_imports LEFT JOIN volumes ON survey=volumes.study
            LEFT JOIN crossings ON survey=crossings.study
            WHERE detail LIKE 'Counts from a supplied readable copy%' AND local=0
            ORDER BY CAST(survey AS INTEGER)""").fetchall()
        self.assertEqual(
            records,
            [
                (41, 5, 496, 5, 2),
                (43, 16, 791, 16, 50),
                (46, 32, 1503, 32, 1),
                (47, 32, 3198, 32, 11),
                (51, 32, 3357, 32, 23),
                (52, 32, 3327, 32, 9),
                (54, 34, 3394, 34, 306),
                (55, 8, 1612, 8, 41),
                (56, 8, 1539, 8, 35),
                (57, 32, 1573, None, None),
                (58, 32, 2699, 32, 3),
                (59, 32, 2100, 32, 2),
                (60, 32, 1531, 32, 1),
                (61, 32, 2714, 32, 1),
                (63, 32, 3215, 32, 21),
                (64, 32, 2822, 32, 16),
                (76, 22, 3429, 22, 292),
                (77, 32, 1622, None, None),
                (80, 36, 5726, 36, 113),
                (81, 31, 3453, None, None),
                (85, 26, 5242, None, None),
                (86, 36, 5400, 32, 54),
                (94, 32, 4479, 32, 125),
                (99, 32, 4022, 32, 87),
                (105, 32, 6028, 32, 23),
                (131, None, None, 17, 389),
            ],
        )
        self.assertEqual(
            self.db.execute("""
            SELECT survey FROM survey_imports JOIN survey_index ON feature_id=survey
            WHERE detail LIKE 'Counts from a supplied readable copy%' AND local=0
            AND (has_classes<>has_turns OR has_turns<>(survey<>'131')
            OR has_pedestrians<>(survey NOT IN ('57','77','81','85'))
            OR status<>CASE WHEN survey='131' THEN 'pedestrian observations' ELSE 'turns' END
            OR has_bicycle_turns)""").fetchall(),
            [],
        )
        self.assertEqual(
            self.scalar("""SELECT count(*) FROM vehicle_classes WHERE
            study IN ('43','85') AND category='Light trucks, buses & RVs'"""),
            0,
        )

    def test_reconciled_intervals(self):
        self.assertEqual(
            self.db.execute("""
            SELECT minute,sum(turn_left+through+turn_right) FROM turns
            WHERE study='86' AND minute BETWEEN 840 AND 900 GROUP BY minute ORDER BY minute
            """).fetchall(),
            [(840, 185), (855, 186), (870, 178), (885, 182), (900, 169)],
        )
        self.assertEqual(
            self.scalar("""SELECT count(*) FROM pedestrian_crossings
            WHERE study='86' AND minute>=840 AND minute<900"""),
            0,
        )
        self.assertEqual(
            self.db.execute("""
            SELECT minute,sum(pedestrians) FROM pedestrian_crossings
            WHERE study='131' AND minute BETWEEN 870 AND 915 GROUP BY minute ORDER BY minute
            """).fetchall(),
            [(870, 8), (885, 2), (900, 28), (915, 119)],
        )
        self.assertEqual(
            self.scalar(
                """SELECT count(*) FROM import_notes
            WHERE (source='86' AND note LIKE '%4,655%') OR (source='131' AND note LIKE '%359%')"""
            ),
            2,
        )

    def test_walk(self):
        self.assertEqual(
            self.scalar(
                "SELECT sum(pedestrians) FROM pedestrian_crossings WHERE study='912'"
            ),
            99,
        )
        self.assertEqual(
            self.scalar(
                "SELECT sum(pedestrians) FROM pedestrian_crossings WHERE study LIKE 'pg-%'"
            ),
            2162,
        )
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM (SELECT study,minute FROM pedestrian_crossings GROUP BY 1,2 HAVING count(*)<>4 OR minute%15<>0)"
            ),
            0,
        )
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM (SELECT study,minute FROM bicycle_turns GROUP BY 1,2 HAVING count(*)<>4)"
            ),
            0,
        )
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM studies WHERE id IN ('90-sat','91-sat') AND day='2003-03-15'"
            ),
            2,
        )

    def test_archive(self):
        self.assertEqual(self.scalar("SELECT count(*) FROM survey_imports"), 1785)
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM survey_imports WHERE local=1 AND status='review'"
            ),
            0,
        )
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM count_days WHERE NOT json_valid(readings)"
            ),
            0,
        )
        self.assertEqual(
            self.scalar("SELECT sum(intervals) FROM count_series"),
            self.scalar("SELECT sum(json_array_length(readings)) FROM count_days"),
        )
        self.assertEqual(
            self.scalar("SELECT sum(crashes) FROM crash_modes WHERE mode='pedestrian'"),
            115,
        )
        self.assertEqual(
            self.scalar("SELECT sum(crashes) FROM crash_modes WHERE mode='cyclist'"), 50
        )
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM survey_index JOIN survey_imports ON survey=feature_id WHERE status='encrypted' AND (has_turns OR has_classes OR has_pedestrians OR has_bicycle_turns)"
            ),
            0,
        )

    def test_scans_and_reports(self):
        self.assertEqual(
            self.scalar("SELECT count(DISTINCT survey) FROM scan_tokens"), 6
        )
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM scan_tokens WHERE x<0 OR y<0 OR x+width>page_width OR y+height>page_height OR confidence<55"
            ),
            0,
        )
        self.assertEqual(
            self.scalar("SELECT count(*) FROM survey_imports WHERE status='review'"), 2
        )
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM detector_readings WHERE survey IN ('1429','1430','1431','1432')"
            ),
            4 * 2 * 24 * 3,
        )
        self.assertEqual(
            self.db.execute(
                "SELECT period,count(*) FROM downtown_pedestrians GROUP BY period ORDER BY period"
            ).fetchall(),
            [("midday", 15), ("pm", 23)],
        )
        self.assertEqual(
            self.db.execute(
                "SELECT street_axis,cross_street_axis FROM downtown_pedestrians WHERE street='George St' AND cross_street='4th Ave' AND period='midday'"
            ).fetchone(),
            (309, 216),
        )

    def test_review_coverage(self):
        self.assertEqual(
            self.db.execute("""
            SELECT original_status,status,count(*) FROM survey_reviews
            JOIN survey_imports USING(survey) GROUP BY 1,2 ORDER BY 1,2
        """).fetchall(),
            [
                ("source rows", "channels", 66),
                ("source rows", "pedestrian observations", 1),
                ("source rows", "reviewed tables", 47),
                ("source rows", "turns", 90),
                ("unverified OCR", "reviewed tables", 3),
                ("unverified OCR", "turns", 3),
            ],
        )
        self.assertEqual(
            self.scalar("""
            SELECT count(*) FROM survey_reviews r
            WHERE NOT EXISTS(SELECT 1 FROM reviewed_tables WHERE survey=r.survey)
              AND NOT EXISTS(SELECT 1 FROM count_series WHERE survey=r.survey)
        """),
            0,
        )
        self.assertEqual(
            self.db.execute("""
            SELECT count(*),count(distinct survey),sum(json_array_length(labels)!=json_array_length(counts))
            FROM reviewed_counts
        """).fetchone(),
            (44547, 144, 0),
        )
        self.assertEqual(
            self.db.execute("""
            SELECT count(*),count(distinct survey),count(distinct study) FROM reviewed_studies
        """).fetchone(),
            (128, 94, 128),
        )
        self.assertEqual(
            self.scalar("""
            SELECT count(*) FROM reviewed_studies JOIN survey_imports USING(survey)
            WHERE status NOT IN ('turns','pedestrian observations') OR local
        """),
            0,
        )
        self.assertEqual(
            self.scalar("""
            SELECT count(*) FROM detector_readings JOIN survey_reviews USING(survey)
        """),
            42518,
        )
        self.assertFalse(self.db.execute("""
            SELECT survey,day,minute FROM detector_readings JOIN survey_reviews USING(survey)
            GROUP BY 1,2,3 HAVING count(*)>1
        """).fetchall())

    def test_reviewed_measurements(self):
        for table, measure, expected in [
            ("turns", "turn_left+through+turn_right", (127, 4730, 943712)),
            ("pedestrian_crossings", "pedestrians", (42, 1567, 7445)),
            ("bicycle_turns", "turn_left+through+turn_right", (23, 980, 194)),
        ]:
            self.assertEqual(
                self.db.execute(f"""
                SELECT count(distinct study),count(*)/4,sum({measure}) FROM {table}
                JOIN reviewed_studies USING(study)
            """).fetchone(),
                expected,
            )
        self.assertEqual(
            self.scalar(
                "SELECT count(distinct study) FROM vehicle_classes JOIN reviewed_studies USING(study)"
            ),
            87,
        )
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM turns WHERE study='1925' AND minute IN (600,780,1080)"
            ),
            0,
        )
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM reviewed_studies WHERE survey IN ('732','737','1251','1372')"
            ),
            0,
        )
        self.assertEqual(
            self.db.execute(
                "SELECT day FROM reviewed_studies WHERE survey='1951' ORDER BY day"
            ).fetchall(),
            [(f"2016-02-{d}",) for d in range(12, 16)],
        )
        self.assertEqual(
            self.scalar("""SELECT count(*) FROM reviewed_counts a JOIN reviewed_counts b
            USING(subject,period) JOIN json_each(a.counts) x JOIN json_each(b.counts) y ON x.key=y.key
            WHERE a.survey='471' AND b.survey='474' AND x.value IS y.value"""),
            240,
        )
        self.assertEqual(
            self.scalar(
                "SELECT sum(pedestrians) FROM pedestrian_crossings WHERE study='731'"
            ),
            503,
        )

    def test_transcribed_scans(self):
        self.assertEqual(
            self.db.execute("""
            SELECT survey,count(*) FROM reviewed_counts
            WHERE survey IN (SELECT survey FROM scan_tokens)
            GROUP BY 1 ORDER BY CAST(survey AS INTEGER)
        """).fetchall(),
            [
                ("492", 4),
                ("493", 48),
                ("759", 8),
                ("782", 43),
                ("973", 4),
                ("1510", 160),
            ],
        )
        self.assertEqual(
            self.db.execute("""
            SELECT study,count(distinct minute),sum(turn_left+through+turn_right)
            FROM turns JOIN reviewed_studies USING(study)
            WHERE survey IN (SELECT survey FROM scan_tokens) GROUP BY study ORDER BY study
        """).fetchall(),
            [("1510", 28, 1897), ("492", 4, 1546), ("493", 48, 14651)],
        )
        self.assertEqual(
            self.db.execute("""
            SELECT approach,sum(pedestrians) FROM pedestrian_crossings
            WHERE study='493' GROUP BY approach ORDER BY approach
        """).fetchall(),
            [("E", 558), ("N", 239), ("S", 556), ("W", 473)],
        )
        self.assertEqual(
            self.scalar("""
            SELECT sum(json_extract(counts,'$[#-1]')) FROM reviewed_counts WHERE survey='759'
        """),
            8388,
        )
        self.assertEqual(
            self.db.execute("""
            SELECT sum(j.value) FROM reviewed_counts,json_each(counts) j
            WHERE survey='973' GROUP BY table_id ORDER BY table_id
        """).fetchall(),
            [(94726,), (95058,)],
        )
        self.assertEqual(
            self.db.execute("""
            SELECT json_extract(counts,'$[#-1]') FROM reviewed_counts
            WHERE survey='782' AND subject='Full survey by approach' ORDER BY sequence
        """).fetchall(),
            [(11254,), (115,), (47,)],
        )

    def test_history(self):
        self.assertEqual(self.scalar("SELECT count(*) FROM historical_volumes"), 15649)
        self.assertEqual(
            self.scalar("SELECT count(distinct feature_id) FROM historical_volumes"),
            3229,
        )
        self.assertEqual(
            self.scalar(
                """SELECT count(*) FROM historical_counts c LEFT JOIN historical_volumes v
            ON c.feature_id=v.feature_id AND c.last_year=v.year WHERE c.annual IS NOT v.annual"""
            ),
            0,
        )
        self.assertEqual(
            self.db.execute(
                """SELECT year,annual,summer FROM historical_volumes WHERE feature_id='42-005N' AND year BETWEEN 1995 AND 1997 ORDER BY year"""
            ).fetchall(),
            [(1995, 4401, 4988), (1997, 4728, 5635)],
        )
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM historical_volumes WHERE year=1993 AND summer IS NOT NULL"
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
