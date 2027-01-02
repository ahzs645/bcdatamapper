"""Add optional subject files from a local unbcclass catalogue export."""
import argparse
from collections import defaultdict
import gzip
import json
from hashlib import sha256
from pathlib import Path
import re

from schedule import INDEX, OUTPUT, PG, encode, existing, replace

SOURCE = "https://tools.unbc.ca/course-catalogue"


def collect(cards, courses):
    """Match descriptions by course and semester only. Banner owns all meetings."""
    grouped = defaultdict(lambda: defaultdict(list))
    seen = set()
    for card in cards:
        term, subject = card["termCode"], card["subjectCode"]
        number = card["courseCode"].split()[-1]
        if (card["sourceUrl"] != SOURCE or not re.fullmatch("[A-Z]{2,8}", subject)
                or not re.fullmatch(r"[0-9]+[A-Z]?", number)):
            raise ValueError("Unexpected catalogue source or course code")
        key = (term, subject + " " + number)
        if key in seen:
            raise ValueError(f"Duplicate course {key}")
        seen.add(key)
        if courses is not None and (key not in courses or not card["description"].strip()):
            continue
        version = (key[1], card["courseTitle"], card["level"], card["description"].strip())
        grouped[subject][version].append(term)
    return {subject: [dict(course=c, title=t, level=l, description=d, terms=sorted(terms))
                      for (c, t, l, d), terms in sorted(versions.items())]
            for subject, versions in sorted(grouped.items())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, help="Full catalogue export, JSON or gzip")
    args = parser.parse_args()
    raw = args.path.read_bytes()
    if raw.startswith(b"\x1f\x8b"):
        raw = gzip.decompress(raw)
    cards = json.loads(raw)
    courses = {(entry["term"], s["course"])
               for entry in json.loads(INDEX.read_bytes())["terms"]
               for s in existing(entry)["sections"] if s["campus"] == PG and s["meetings"]}
    subjects = collect(cards, courses)
    if not subjects:
        raise ValueError("No matching catalogue descriptions")
    target = OUTPUT / "catalogue"
    target.mkdir(parents=True, exist_ok=True)
    hashes = {}
    matched = set()
    for subject, versions in subjects.items():
        payload = encode(versions)
        hashes[subject] = sha256(payload).hexdigest()
        matched.update((term, v["course"]) for v in versions for term in v["terms"])
        replace(target / (subject + ".json.gz"), gzip.compress(payload, mtime=0))
    info = dict(source=SOURCE, sourceSHA256=sha256(raw).hexdigest(),
                retrieved=max(x["scrapedAt"] for x in cards), terms=sorted({t for t, _ in matched}),
                subjects=hashes)
    replace(target / "index.json", (json.dumps(info, indent=2) + "\n").encode())
    print(len(cards), "source cards,", len(subjects), "subjects,", len(info["terms"]), "semesters,",
          len(matched), "matched course/term pairs,", sum(map(len, subjects.values())), "versions")


if __name__ == "__main__":
    main()
