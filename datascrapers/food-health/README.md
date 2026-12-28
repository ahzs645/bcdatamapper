# Food Health Scrapers

These scripts were brought over from `PGFoodHealth` so `PGMaps` can refresh its Northern Health Authority HealthSpace restaurant inspection dataset directly.

## Setup

```bash
python3 -m venv .venv-food-health
source .venv-food-health/bin/activate
pip install -r datascrapers/food-health/requirements.txt
```

## Refresh Prince George Inspection Data

```bash
npm run food-health:refresh
```

This runs the incremental scraper for Prince George and writes to `datascrapers/food-health/output/restaurants.json`. The scraper resumes from existing records and saves progress after each restaurant.

`--refresh-older-than 30` re-fetches any record last fetched more than 30 days ago. Without it the scraper skips every record it already holds and only adds new premises, so existing restaurants never gain new inspections. A re-fetch merges into the stored record: geocoding and inspections the source no longer lists are kept, and a failed fetch leaves the record untouched.

Records fetched before 22 December 2026 hold HealthSpace's non-critical count in `critical_violations_count` and 0 in `non_critical_violations_count`, because the scraper mixed up the two labels. Re-fetching a record corrects the inspections HealthSpace still lists. PGMaps counts the violations marked "Critical" instead, so it reads either form.

`npm run test:food-health` checks the report parser against a saved-shape page, without calling HealthSpace.

## Geocode Missing Restaurant Coordinates

```bash
npm run food-health:geocode
```

This uses OpenStreetMap Nominatim, skips restaurants that already have coordinates, and saves progress back to `datascrapers/food-health/output/restaurants.json`.

## Correct a Location by Hand

A geocoder given "Highway 37, Dease Lake" may answer with the middle of the whole highway. Add the right place to `output/geocoding/geocode_location_overrides.json`, with its source and `"quality": "review"` when it is only near the facility, then run:

```bash
python3 datascrapers/food-health/apply_geocode_overrides.py
```

This writes it to every file that places the facility, including the lookup and the merged notices PGMaps reads, and changes nothing when run again. Run it after any scrape or geocoding.

## Refresh Interior Health Water Advisories

```bash
python3 datascrapers/food-health/fetch_interior_health_advisories.py
```

Reads the feed behind Interior Health's advisory map (https://drinkingwaterforeveryone.ca/advisorymap/) and writes the systems with an advisory to `output/water/interior_health_advisories.json`. The feed admits browsers only from that site, so PGMaps reads this snapshot; it joins each advisory to the WaterToday notice for the same system (`src/maps/pgdata/water/noticeMerge.ts`). Phone numbers and street addresses are left out.

## Useful Direct Commands

```bash
python3 datascrapers/food-health/healthspace_pg_restaurants.py --list-cities
python3 datascrapers/food-health/fetch_incremental.py --city "Prince George" --output datascrapers/food-health/output/restaurants.json --delay 5 --refresh-older-than 30
python3 datascrapers/food-health/geocode_restaurants.py --file datascrapers/food-health/output/restaurants.json --delay 1.5
```

The HealthSpace scraper writes `healthspace_response.html` and `healthspace_debug.html` while debugging parser responses; those files are ignored by git.
