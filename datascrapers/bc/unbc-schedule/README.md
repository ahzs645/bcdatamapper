# UNBC timetables

Public [UNBC Browse Classes](https://selfservice.unbc.ca/StudentRegistrationSsb/ssb/term/termSelection?mode=search) records for regular semesters. Verify an assignment with UNBC before travelling. A blank timetable or an unlisted meeting does not establish room availability.

## Use the data

Read [the index](output/index.json), choose an entry, then read `<term>.json.gz`. Each SHA-256 in the index covers the decompressed JSON bytes. A semester's `retrieved` is the UTC retrieval time. The January 2, 2027 snapshot covers 47 semesters from January 2005 through May 2009 and May 2016 through January 2027. The gap reflects the semesters absent from the public search. Continuing Studies is outside this series.

- Filter `sections` by campus. A section is identified by term and CRN together. One meeting may recur throughout the semester. Check the meeting campus and building as well as the section campus before matching a room. The map owns its own list of valid destinations.
- Meeting dates are inclusive. Weekdays run from Monday 1 to Sunday 7. Times use local 24-hour HHMM. Use America/Vancouver for Prince George. Empty fields are unspecified. Only a single dated meeting can be interpreted without weekdays. Apply university breaks and closures separately.
- Always check `exam`. Older exams can carry CLAS. The reader recognizes exam meeting types EXAM and OREX, and schedule types E, OE, Q and QE.
- `firstMeeting` and `lastMeeting` bound timed Prince George meetings. Include semesters that overlap the requested day when looking up current classes.
- `catalogue/index.json` describes optional [UNBC course catalogue](https://tools.unbc.ca/course-catalogue) text. Each subject file groups identical versions and lists their terms. Only a matching course code and term qualify. The dated catalogue supplies descriptions only. The timetable owns all rooms and times.

## Maintain

Use Python 3.10+ with the standard library, from the repository root.

```sh
npm run unbc:check
npm run unbc:sync
python3 datascrapers/bc/unbc-schedule/schedule.py --term 202701
python3 datascrapers/bc/unbc-schedule/catalogue.py /path/to/catalogue.json.gz
```

The check runs offline. The sync fetches new and active terms and those newly marked view only. Review changes to counts and dates before publishing. The reader uses UNBC's public session and checks pagination, course references and semester identity before replacing files. It stores no faculty, contact, student or enrolment information.

The optional catalogue command accepts an unbcclass JSON export or its gzip copy. Keep the input outside the repository. The May 2026 export's flattened weekday text includes inactive days. Never use it for meeting dates. The importer selects only matching course descriptions for Prince George. Updates to one source do not require re-downloading the other.

The files under output are public. Keep any material with access restrictions out of this folder.
