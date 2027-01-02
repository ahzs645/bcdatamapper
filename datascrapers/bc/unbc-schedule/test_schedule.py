"""Offline tests of the public data and timetable import."""
import json
import gzip
from hashlib import sha256
import unittest
from unittest.mock import patch

import banner
import catalogue
import schedule


class ClassSearchTests(unittest.TestCase):
    def test_pages_are_counted_by_returned_rows(self):
        def page(crn):
            row = dict(term="202401", courseReferenceNumber=crn, subject="EX", courseNumber="100",
                       sequenceNumber="A1", courseTitle="Rock &amp; Water", campusDescription="Prince George",
                       scheduleTypeDescription="Lecture", faculty=[{"emailAddress": "omit"}],
                       meetingsFaculty=[], enrollment=39)
            return dict(data=[row], success=True, totalCount=2)

        selected = dict(fwdURL="/classSearch/classSearch")
        with patch.object(banner, "request", side_effect=[selected, page("10001"), page("10002")]) as req:
            result = banner.fetch_term("202401", "January")
            self.assertIn("pageOffset=1", req.call_args.args[1])
        self.assertEqual(len(result["sections"]), 2)
        self.assertEqual(result["sections"][0]["title"], "Rock & Water")
        self.assertNotIn("faculty", result["sections"][0])
        self.assertNotIn("enrollment", result["sections"][0])
        for bad in [page("10001"), dict(success=True, data=None), {**page("10002"), "totalCount": 3}]:
            with patch.object(banner, "request", side_effect=[selected, page("10001"), bad]):
                with self.assertRaises(ValueError):
                    banner.fetch_term("202401", "January")

    def test_mismatched_meeting_rejected(self):
        with self.assertRaises(ValueError):
            banner.meeting({"meetingTime": {"term": "202405"}}, "202401", "10001")

    def test_catalogue_only_matches_exact_versions(self):
        item = dict(termCode="202701", courseCode="Computer Science 101", subjectCode="CPSC",
                    sourceUrl=catalogue.SOURCE, level="Undergraduate", courseTitle="Programming",
                    description="A course", rawHtml="unused", sections=[{"room": "stale"}])
        cards = [item, {**item, "termCode": "202605"}, {**item, "termCode": "202601"},
                 {**item, "termCode": "202501", "description": "Earlier course"}]
        courses = {(t, "CPSC 101") for t in ["202701", "202601", "202501"]}
        versions = catalogue.collect(cards, courses)["CPSC"]
        self.assertEqual(len(versions), 2)
        self.assertEqual(versions[0]["terms"], ["202601", "202701"])
        self.assertNotIn("sections", versions[0])
        self.assertNotIn("rawHtml", versions[0])
        with self.assertRaises(ValueError):
            catalogue.collect([item, item], courses)


    def test_dates_privacy_and_old_exam_codes(self):
        item = schedule.existing(json.loads(schedule.INDEX.read_bytes())["terms"][-1])
        item["sections"][0]["faculty"] = "omitted"
        item["sections"][0]["meetings"][0].update(startDate="04/10/2005", meetingScheduleType="E",
                                                 meetingType="CLAS", instructor="omitted")
        clean = schedule.snapshot(item)
        self.assertNotIn(b"omitted", schedule.encode(clean))
        exam = clean["sections"][0]["meetings"][0]
        self.assertTrue(exam["exam"])
        self.assertEqual(exam["startDate"], "2005-04-10")

    def test_digest_and_match(self):
        index = json.loads(schedule.INDEX.read_bytes())
        courses = set()
        for entry in index["terms"]:
            data = schedule.existing(entry)
            self.assertEqual(schedule.metadata(data, schedule.encode(schedule.snapshot(data))), entry)
            courses.update((s["course"], data["term"]) for s in data["sections"]
                           if s["campus"] == "Prince George" and s["meetings"])
        with self.assertRaises(ValueError):
            schedule.existing({**entry, "sha256": "0" * 64})
        target = schedule.OUTPUT / "catalogue"
        manifest = json.loads((target / "index.json").read_bytes())
        seen = set()
        for subject, expected in manifest["subjects"].items():
            raw = gzip.decompress((target / (subject + ".json.gz")).read_bytes())
            self.assertEqual(sha256(raw).hexdigest(), expected)
            for version in json.loads(raw):
                for term in version["terms"]:
                    pair = version["course"], term
                    self.assertIn(pair, courses)
                    self.assertNotIn(pair, seen)
                    seen.add(pair)


if __name__ == "__main__":
    unittest.main()
