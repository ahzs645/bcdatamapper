"""Build and check small, dated UNBC timetable snapshots. Python 3.10+."""
import argparse
from datetime import date, datetime
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
import time

import banner

OUTPUT = Path(__file__).resolve().parent / "output"
INDEX = OUTPUT / "index.json"
PG = "Prince George"
CODE = re.compile(r"20\d\d0[135]")
CLOCK = re.compile(r"(?:[01]\d|2[0-3])[0-5]\d")


def encode(obj):
    return (json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n").encode()


def replace(path, raw):
    if path.exists() and path.read_bytes() == raw:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(raw)
    os.replace(tmp.name, path)


def normal_date(value):
    if not value:
        return ""
    if "/" in value:
        return datetime.strptime(value, "%m/%d/%Y").date().isoformat()
    return date.fromisoformat(value).isoformat()


def snapshot(data):
    """Whitelist public fields. Keep room/building evidence independent of any map."""
    code = data["term"]
    if (not CODE.fullmatch(code) or data["source"] != banner.SOURCE or not data["sections"]):
        raise ValueError(f"Missing or unexpected schedule {code}")
    sections = []
    seen = set()
    for s in data["sections"]:
        if not s["crn"] or s["crn"] in seen:
            raise ValueError(f"Missing or duplicate CRN in {code}")
        seen.add(s["crn"])
        section = {k: s[k] for k in ("crn", "course", "section", "title", "campus", "type")}
        section["meetings"] = []
        for m in s["meetings"]:
            item = {k: m[k] for k in ("campus", "campusDescription", "building", "buildingDescription",
                                     "room", "meetingType", "meetingTypeDescription", "meetingScheduleType",
                                     "beginTime", "endTime", "days")}
            for k in ("startDate", "endDate"):
                item[k] = normal_date(m[k])
            if any(v not in range(1, 8) for v in item["days"]) or any(
                    item[k] and not CLOCK.fullmatch(item[k]) for k in ("beginTime", "endTime")):
                raise ValueError(f"Bad time or weekday in {code} {s['crn']}")
            item["exam"] = (m["meetingType"] in ("EXAM", "OREX") or
                            m["meetingScheduleType"] in ("E", "OE", "Q", "QE"))
            section["meetings"].append(item)
        sections.append(section)
    return dict(term=code, description=data["description"], source=banner.SOURCE,
                retrieved=data["retrieved"], sections=sorted(sections, key=lambda s: (s["course"], s["section"], s["crn"])))


def metadata(data, raw):
    meetings = [m for s in data["sections"] if s["campus"] == PG for m in s["meetings"]]
    timed = [m for m in meetings if m["startDate"] and m["endDate"] and m["beginTime"] and
             m["endTime"] and (m["days"] or m["startDate"] == m["endDate"])]
    return dict(term=data["term"], description=data["description"], retrieved=data["retrieved"],
                firstMeeting=min((m["startDate"] for m in timed), default=""),
                lastMeeting=max((m["endDate"] for m in timed), default=""),
                sections=len(data["sections"]), meetings=sum(len(s["meetings"]) for s in data["sections"]),
                pgClasses=sum(not m["exam"] for m in meetings), sha256=sha256(raw).hexdigest())


def existing(entry):
    code = entry["term"]
    if not CODE.fullmatch(code):
        raise ValueError("Invalid term")
    raw = gzip.decompress((OUTPUT / (code + ".json.gz")).read_bytes())
    data = json.loads(raw)
    if sha256(raw).hexdigest() != entry["sha256"] or data["term"] != code:
        raise ValueError(f"Digest or term mismatch for {code}")
    return data


def build(updates, check=False):
    prior = json.loads(INDEX.read_bytes()) if INDEX.exists() else {}
    terms = {item["term"]: item for item in prior.get("terms", [])}
    result = dict(version=1, source=banner.SOURCE, terms=[])
    files = {}
    for code in sorted(terms.keys() | updates.keys(), reverse=True):
        data = snapshot(updates.get(code) or existing(terms[code]))
        if data["term"] != code:
            raise ValueError("Wrong semester")
        raw = encode(data)
        entry = metadata(data, raw)
        result["terms"].append(entry)
        if entry != terms.get(code):
            files[code] = gzip.compress(raw, mtime=0)
    if not result["terms"]:
        raise ValueError("No snapshots. Run --refresh first.")
    if check:
        if result != prior:
            raise ValueError("Stale index or unexpected fields in stored data")
    else:
        for code, raw in files.items():
            replace(OUTPUT / (code + ".json.gz"), raw)
        replace(INDEX, (json.dumps(result, indent=2) + "\n").encode())
    print(len(result["terms"]), "semesters,", sum(e["sections"] for e in result["terms"]), "sections,",
          sum(e["meetings"] for e in result["terms"]), "meetings")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--refresh", action="store_true", help="Fetch new, changed and current semesters")
    mode.add_argument("--term", action="append", help="Fetch one listed semester. Repeatable.")
    mode.add_argument("--check", action="store_true", help="Verify snapshots offline")
    args = parser.parse_args()
    updates = {}
    if not args.check:
        listing = banner.semesters()
        prior = json.loads(INDEX.read_bytes()) if INDEX.exists() else {}
        known = {t["term"]: t["description"] for t in prior.get("terms", [])}
        terms = args.term or [code for code, name in listing.items()
                              if "View Only" not in name or known.get(code) != name]
        if set(terms) - listing.keys():
            parser.error("Choose a semester listed in UNBC Browse Classes")
        for i, code in enumerate(dict.fromkeys(terms)):
            if i:
                time.sleep(1)
            print("Reading", listing[code], flush=True)
            updates[code] = banner.fetch_term(code, listing[code])
    build(updates, args.check)


if __name__ == "__main__":
    main()
