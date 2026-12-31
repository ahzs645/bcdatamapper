# Drone planning reference data

PGMaps uses the files in `output/` for the experimental drone planner. Each source has its own terms. None establishes flight permission or the absence of hazards.

## Aircraft

`output/models.json` is the maintained aircraft table. Each entry identifies a manufacturer specification or manual, configuration notes, takeoff weight in grams, published flight time in minutes, wind resistance in m/s and operating temperature in °C. Weight qualifiers preserve approximate and strict upper bounds. Missing or conflicting values use JSON null. Check the exact model, revision, battery, payload and manual before relying on a figure. The wind rating is distinct from horizontal speed. Where a manufacturer separates flight phases, the table uses the more restrictive takeoff/landing value and records the caveat. Model specifications do not supply precipitation, visibility, geomagnetic or legal limits.

Add rows by hand from individual specifications and record the page and any assumptions. No catalogue or third-party assets from the Android app are redistributed.

## Provincial data

Contains information licensed under the [Open Government Licence – British Columbia](https://www2.gov.bc.ca/gov/content/data/policy-standards/data-policies/open-data/open-government-licence-bc).

* [BC Airports](https://open.canada.ca/data/en/dataset/76b1b7a3-2112-4444-857a-afccf7b20da8). The historical site inventory includes water bases, helipads and airstrips. Facility codes fall back to BC- plus the provincial record ID. Source years can be missing or decades old. Confirm status in current official publications.
* [Parks, Ecological Reserves and Protected Areas](https://catalogue.data.gov.bc.ca/dataset/1130248f-f1a3-4956-8b2e-38d29d3e4af7). These are land boundaries for [permit review](https://bcparks.ca/park-use-permits/activities-that-need-authorization/). They omit federal parks, municipal rules, temporary closures and other land managers.

Run `python3 sync.py` with Python 3.10+ or supply `--input-dir` containing the WFS responses as `airports.json` and `areas.json`. Both layers must pass completeness checks before writing. See `output/bc-metadata.json` for requests, snapshot dates, geometry and sizes. These independent sites and land parcels do not partition the province. Geometry retains every WFS vertex. Identical source files yield identical output. Check refreshes with `python3 -m unittest discover` from this directory.

## Canadian airspace and NOTAMs

[Regional openAIP data](AIRSPACE.md) has **separate non-commercial terms**. The polygons retain their source dates and altitude references. A BY NOTAM label does not indicate activation. There is no feed of live notices here.

Use [NAV Drone](https://portal.navdrone.ca/) for planning and authorization and [NAV CANADA NOTAMs](https://spaces.navcanada.ca/workspace/notam) or [CFPS](https://plan.navcanada.ca/) for current briefings. For automated use, obtain distribution terms and feed access from [NAV CANADA](https://www.navcanada.ca/en/aeronautical-information/data-sales.aspx). A production feed must track cycle and coverage, UTC validity and recurring schedules, altitude datums, replacements, cancellations, textual and area-wide notices, service outages and freshness. A public viewer alone does not establish reuse rights.
