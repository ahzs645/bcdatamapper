"""Read UNBC's public Browse Classes results without an account."""
import html
import json
import re
import time
from datetime import datetime, timezone
from http.cookiejar import CookieJar
from urllib.parse import urlencode
from urllib.request import build_opener, HTTPCookieProcessor

BASE = "https://selfservice.unbc.ca/StudentRegistrationSsb/ssb/"
SOURCE = BASE + "term/termSelection?mode=search"
DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def request(client, path, form=None):
    data = urlencode(form).encode() if form else None
    with client.open(BASE + path, data, timeout=60) as response:
        if response.headers.get_content_type() != "application/json":
            raise ValueError("Expected JSON from UNBC Browse Classes")
        return json.load(response)


def semesters():
    terms = request(build_opener(), "classSearch/getTerms?searchTerm=&offset=1&max=200")
    result = {t["code"]: t["description"] for t in terms
              if re.fullmatch(r"20\d{2}0[135]", t["code"]) and "Semester" in t["description"]}
    if not result or len(terms) >= 200:
        raise ValueError("Check UNBC's academic term list and pagination")
    return result


def clean(value):
    return html.unescape(value or "").strip()


def meeting(row, term, crn):
    m = row["meetingTime"]
    if m["term"] != term or m["courseReferenceNumber"] != crn:
        raise ValueError(f"Unexpected meeting in {term} {crn}")
    fields = ("campus", "campusDescription", "building", "buildingDescription", "room",
              "meetingType", "meetingTypeDescription", "meetingScheduleType",
              "startDate", "endDate", "beginTime", "endTime")
    return {**{k: clean(m[k]) for k in fields},
            "days": [i for i, day in enumerate(DAYS, 1) if m[day]]}


def section(row, term):
    # Only keep course and meeting information. Never write full API responses.
    crn = row["courseReferenceNumber"]
    if row["term"] != term or not crn:
        raise ValueError(f"Unexpected section in {term}")
    return dict(crn=crn, course=f'{row["subject"]} {row["courseNumber"]}',
                section=clean(row["sequenceNumber"]), title=clean(row["courseTitle"]),
                campus=clean(row["campusDescription"]), type=clean(row["scheduleTypeDescription"]),
                meetings=[meeting(m, term, crn) for m in row["meetingsFaculty"]])


def fetch_term(term, description):
    client = build_opener(HTTPCookieProcessor(CookieJar()))
    params = dict(term=term, uniqueSessionId="campus" + str(time.time_ns()))
    selected = request(client, "term/search?mode=search", params)
    if not selected.get("fwdURL", "").endswith("/classSearch/classSearch"):
        raise ValueError(f"Could not select {term}")
    sections = {}
    total = None
    while total is None or len(sections) < total:
        query = urlencode(dict(txt_term=term, uniqueSessionId=params["uniqueSessionId"],
                               pageOffset=len(sections), pageMaxSize=500,
                               sortColumn="subjectDescription", sortDirection="asc"))
        page = request(client, "searchResults/searchResults?" + query)
        if not page["success"] or not page["data"] or total not in (None, page["totalCount"]):
            raise ValueError(f"Empty or inconsistent page in {term} at {len(sections)}")
        total = page["totalCount"]
        for row in page["data"]:
            item = section(row, term)
            if item["crn"] in sections:
                raise ValueError(f"Repeated CRN in {term} at {len(sections)}")
            sections[item["crn"]] = item
    if len(sections) != total:
        raise ValueError(f"Section count mismatch in {term}")
    return dict(term=term, description=description, source=SOURCE,
                retrieved=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                sections=sorted(sections.values(), key=lambda s: (s["course"], s["section"], s["crn"])))
