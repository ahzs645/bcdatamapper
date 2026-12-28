"""How much of each BC Timber Sales operating area lies under LidarBC's published point-cloud tiles.

Reads the BCTS operating areas (WHSE_FOREST_TENURE.BCTS_OPERATING_AREAS_SP) from DataBC's openmaps WFS
and LidarBC's tile index (the feature service behind lidar.gov.bc.ca), measures every area in BC Albers
(EPSG:3005) and writes figures only: the operating areas are licensed Access Only, so no geometry is
written. PGMaps draws the areas live from the Province's ArcGIS copy of the same layer
(`DISPLAY_LAYER`), which this script checks holds the same records, names and areas as the WFS.

A share is the part of an area inside the union of the listed point-cloud tile footprints. A listed tile
can hold only a sliver of points, so each share is the most that can hold data. Bare-earth DEMs are
measured by PGMaps' coverage rule (`src/lib/lidar/lidarBcAreaCoverage.ts`): a DEM holds elevations only
under its own survey's point clouds; a survey with no point clouds anywhere in the index is unchecked.

"Flown, no point cloud listed" is the part of an area inside a LidarBC acquisition footprint (layer 0 of
the same service, the annual LiDAR project extents) that no listed point-cloud tile covers: ground flown
but not yet available to download. "Flown again, newer flight not listed" is ground under a listed tile
that a later footprint covers, with no tile listed from that year or after. Density is the index's own
figure for a tile, the contract's rather than a count of the returns.

Run: npm run bcts-lidar:build [-- --cache <dir>]  (the cache keeps downloads between runs)
"""

import argparse
import collections
import datetime as dt
import json
import os
import sys
import time
import urllib.parse
import urllib.request

from shapely import STRtree, make_valid, union_all
from shapely.geometry import shape

HERE = os.path.dirname(os.path.abspath(__file__))
OUTPUT = os.path.join(HERE, 'output', 'bcts_operating_area_lidar.json')

WFS = 'https://openmaps.gov.bc.ca/geo/pub/wfs'
OA_LAYER = 'WHSE_FOREST_TENURE.BCTS_OPERATING_AREAS_SP'
OA_FIELDS = 'BCTS_OA_SYSID,OPERATING_AREA_NAME,TIMBER_SALES_OFFICE_NAME,FIELD_TEAM,BUSINESS_AREA_DIVISION_CODE,FEATURE_AREA_SQM,SHAPE'
DISPLAY_LAYER = 'https://maps.gov.bc.ca/arcgis/rest/services/whse/bcgw_pub_whse_forest_tenure/MapServer/24'
# The business area boundaries PGMaps draws (WHSE_ADMIN_BOUNDARIES.FADM_BCTS_AREA_SP, Open Government
# Licence), joined to the operating areas by their division code. Read for its codes only.
BUSINESS_AREA_LAYER = 'https://maps.gov.bc.ca/arcgis/rest/services/whse/bcgw_pub_whse_admin_boundaries/MapServer/15'
LIDAR = 'https://services6.arcgis.com/ubm4tcTYICKBpist/arcgis/rest/services/LiDAR_BC_S3_Public/FeatureServer'
# Layer ids and fields as `src/lib/lidar/bcLidarIndex.ts` names them.
LIDAR_LAYERS = {
    'pointcloud': (4, 'OBJECTID,maptile,year,density,oper_name'),
    'dem2500': (5, 'OBJECTID,maptile,year,spacing,oper_name'),
    'dem20000': (6, 'OBJECTID,maptile,year,spacing,oper_name'),
}
# Annual LiDAR project extents (acquisition year) and the point-cloud tile index.
ACQUISITION_LAYER = (0, 'OBJECTID,YEAR_')
FULL_FROM = 95  # an area at least this share covered counts as covered in the summary
BANDS = [('None', None), ('Under 25%', 25), ('25–50%', 50), ('50–75%', 75), ('75–95%', 95), ('95% or more', None)]
FLOWN_ONLY = 'Flown, no point cloud listed'
BAND_LABELS = ['None', FLOWN_ONLY, 'Under 25%', '25–50%', '50–75%', '75–95%', '95% or more']


def get(url):
    for attempt in range(5):
        try:
            with urllib.request.urlopen(url, timeout=180) as response:
                return json.load(response)
        except Exception as error:  # noqa: BLE001 - retried, then raised
            print(f'retry {attempt + 1}: {error}', file=sys.stderr)
            time.sleep(3 * (attempt + 1))
    raise SystemExit(f'Could not read {url}')


def cached(cache, name, read):
    path = cache and os.path.join(cache, f'{name}.json')
    if path and os.path.exists(path):
        return json.load(open(path))
    data = read()
    if path:
        os.makedirs(cache, exist_ok=True)
        json.dump(data, open(path, 'w'))
    return data


def read_operating_areas():
    query = urllib.parse.urlencode({
        'service': 'WFS', 'version': '2.0.0', 'request': 'GetFeature', 'typeNames': OA_LAYER,
        'outputFormat': 'application/json', 'srsName': 'EPSG:3005', 'propertyName': OA_FIELDS,
    })
    data = get(f'{WFS}?{query}')
    if data.get('numberMatched') not in (None, len(data['features'])):
        raise SystemExit('The WFS returned part of the operating areas')
    return data


def read_tiles(layer, fields):
    features, last = [], -1
    while True:
        query = urllib.parse.urlencode({
            'where': f'OBJECTID>{last}', 'outFields': fields, 'outSR': 3005, 'geometryPrecision': 1,
            'orderByFields': 'OBJECTID', 'resultRecordCount': 2000, 'f': 'geojson',
        })
        page = get(f'{LIDAR}/{layer}/query?{query}')['features']
        if not page:
            break
        features += page
        last = max(f['properties']['OBJECTID'] for f in page)
        print(f'layer {layer}: {len(features)}', file=sys.stderr)
    count = get(f'{LIDAR}/{layer}/query?where=1%3D1&returnCountOnly=true&f=json')['count']
    if count != len(features):
        raise SystemExit(f'LidarBC layer {layer} listed {count} tiles but {len(features)} were read')
    return {'type': 'FeatureCollection', 'features': features}


def read_display_copy():
    query = urllib.parse.urlencode({
        'where': '1=1', 'outFields': 'BCTS_OA_SYSID,OPERATING_AREA_NAME,FEATURE_AREA_SQM',
        'returnGeometry': 'false', 'f': 'json',
    })
    return get(f'{DISPLAY_LAYER}/query?{query}')


def read_business_area_layer():
    query = urllib.parse.urlencode({
        'where': '1=1', 'outFields': 'BCTS_NAME,BUSINESS_AREA_DIVISION_CODE,FEATURE_AREA_SQM',
        'returnGeometry': 'false', 'f': 'json',
    })
    return get(f'{BUSINESS_AREA_LAYER}/query?{query}')


def survey_key(p):
    return f"{int(p['year'])}|{(p.get('oper_name') or '').strip()}"


def era(year):
    """The eras the LidarBC availability project draws, with the recent years apart."""
    if year <= 2018:
        return '2015–2018'
    if year <= 2022:
        return '2019–2022'
    return str(year)


def band(pct):
    if pct == 0:
        return 'None'
    if pct >= 95:
        return '95% or more'
    for label, upper in BANDS[1:-1]:
        if pct < upper:
            return label
    return '95% or more'


def coverage_band(pc_pct, gap_pct):
    """An area with no listed point cloud but inside an acquisition footprint is flown, not available."""
    plain = band(round(pc_pct, 1))
    return FLOWN_ONLY if plain == 'None' and round(gap_pct, 1) > 0 else plain


NO_FLIGHT = 'No flight listed'
NO_POINT_CLOUD = 'No point cloud'
DENSITY_CLASSES = ['Under 8', '8', '9–16', '17 or more']


def flight_class(flown_pct, newest_share):
    """The newest flight over the largest part of the area."""
    if not newest_share or band(round(flown_pct, 1)) == 'None':
        return NO_FLIGHT
    return str(max(newest_share, key=newest_share.get))


def density_class(pc_pct, shares):
    """The listed density over the largest part of the area."""
    if not shares or band(round(pc_pct, 1)) == 'None':
        return NO_POINT_CLOUD
    d = max(shares, key=shares.get)
    return 'Under 8' if d < 8 else '8' if d == 8 else '9–16' if d < 17 else '17 or more'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--cache', help='folder that keeps the downloads between runs')
    args = parser.parse_args()
    read_at = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')

    oa = cached(args.cache, 'bcts_oa', read_operating_areas)['features']
    tiles = {name: cached(args.cache, name, lambda l=layer, f=fields: read_tiles(l, f))['features']
             for name, (layer, fields) in LIDAR_LAYERS.items()}
    acquisition = cached(args.cache, 'acquisition', lambda: read_tiles(*ACQUISITION_LAYER))['features']
    display = cached(args.cache, 'display_copy', read_display_copy)['features']
    business_area_layer = cached(args.cache, 'business_area_layer', read_business_area_layer)['features']

    wfs_records = {f['properties']['BCTS_OA_SYSID']: f['properties'] for f in oa}
    display_records = {f['attributes']['BCTS_OA_SYSID']: f['attributes'] for f in display}
    differing = sorted(
        k for k in set(wfs_records) | set(display_records)
        if k not in wfs_records or k not in display_records
        or wfs_records[k]['OPERATING_AREA_NAME'] != display_records[k]['OPERATING_AREA_NAME']
        or abs(wfs_records[k]['FEATURE_AREA_SQM'] - (display_records[k]['FEATURE_AREA_SQM'] or 0)) > 1
    )
    if differing:
        raise SystemExit(f'The display copy differs from the WFS for {len(differing)} areas, e.g. {differing[:5]}')

    def shapes(name):
        return [(f['properties'], shape(f['geometry'])) for f in tiles[name] if f['geometry']]

    pc = shapes('pointcloud')
    dem = shapes('dem2500') + shapes('dem20000')
    by_year = collections.defaultdict(list)
    by_density = collections.defaultdict(list)
    by_survey = collections.defaultdict(list)
    for p, g in pc:
        by_year[int(p['year'])].append(g)
        by_density[p['density']].append(g)
        by_survey[survey_key(p)].append(g)
    year_union = {y: union_all(v) for y, v in sorted(by_year.items())}
    density_union = {d: union_all(v) for d, v in by_density.items()}
    survey_union = {k: union_all(v) for k, v in by_survey.items()}
    pc_any = union_all(list(year_union.values()))

    # LidarBC's annual acquisition footprints, and the ground they cover that no listed tile covers.
    acq_by_year = collections.defaultdict(list)
    for f in acquisition:
        if f['geometry']:
            acq_by_year[int(f['properties']['YEAR_'])].append(make_valid(shape(f['geometry'])))
    acq_year_union = {y: union_all(v) for y, v in sorted(acq_by_year.items())}
    acq_any = union_all(list(acq_year_union.values()))
    flown_gap = acq_any.difference(pc_any)
    # Ground given to its newest flight, and listed ground flown again with nothing listed since.
    acq_newest, acq_seen, again_by_year = {}, None, {}
    for y in sorted(acq_year_union, reverse=True):
        acq_newest[y] = acq_year_union[y] if acq_seen is None else acq_year_union[y].difference(acq_seen)
        acq_seen = acq_year_union[y] if acq_seen is None else union_all([acq_seen, acq_year_union[y]])
        since = [u for z, u in year_union.items() if z >= y]
        listed = acq_year_union[y].intersection(pc_any)
        again_by_year[y] = listed.difference(union_all(since)) if since else listed
    flown_again = union_all(list(again_by_year.values()))

    # Ground given to its newest acquisition year, and ground flown in more than one year.
    newest, seen, overlaps = {}, None, []
    for y in sorted(year_union, reverse=True):
        newest[y] = year_union[y] if seen is None else year_union[y].difference(seen)
        if seen is not None:
            overlaps.append(year_union[y].intersection(seen))
        seen = year_union[y] if seen is None else union_all([seen, year_union[y]])
    flown_twice = union_all(overlaps)

    # DEMs by the coverage page's rule.
    dem_held, dem_unchecked, unchecked_surveys = [], [], set()
    for p, g in dem:
        key = survey_key(p)
        if key in survey_union:
            dem_held.append(g.intersection(survey_union[key]))
        else:
            dem_unchecked.append(g)
            unchecked_surveys.add(key)
    dem_held = union_all(dem_held)
    dem_unchecked = union_all(dem_unchecked)
    dem_footprints = union_all([g for _, g in dem])
    any_lidar = union_all([pc_any, dem_held, dem_unchecked])

    tree = STRtree([g for _, g in pc])
    records = []
    totals = collections.Counter()
    # The same sums for the operating areas of each business area, keyed by its division code.
    ba_totals = collections.defaultdict(collections.Counter)
    ba_again = collections.defaultdict(set)
    ba_tiles = collections.defaultdict(lambda: collections.defaultdict(set))
    for f in sorted(oa, key=lambda f: f['properties']['BCTS_OA_SYSID']):
        p = f['properties']
        g = make_valid(shape(f['geometry']))
        area = g.area

        def pct(other):
            return 100 * g.intersection(other).area / area

        pc_pct = pct(pc_any)
        years = {y: pct(u) for y, u in year_union.items() if g.intersects(u)}
        years = {y: v for y, v in years.items() if v >= 0.005}
        newest_share = {y: pct(u) for y, u in newest.items() if g.intersects(u)}
        newest_share = {y: v for y, v in newest_share.items() if v >= 0.005}
        density_all = {d: pct(u) for d, u in density_union.items() if g.intersects(u)}
        density = {d: v for d, v in density_all.items() if v >= 0.5}
        survey_tiles = collections.defaultdict(set)
        for i in tree.query(g, predicate='intersects'):
            if g.intersection(pc[i][1]).area > 0:
                survey_tiles[(int(pc[i][0]['year']), (pc[i][0]['oper_name'] or '').strip())].add(int(i))
        surveys = collections.Counter({k: len(v) for k, v in survey_tiles.items()})
        twice = pct(flown_twice)
        flown_pct = pct(acq_any)
        gap_pct = pct(flown_gap)
        acq_years = {y: pct(u) for y, u in acq_year_union.items() if g.intersects(u)}
        acq_years = {y: v for y, v in acq_years.items() if v >= 0.005}
        acq_newest_share = {y: pct(u) for y, u in acq_newest.items() if g.intersects(u)}
        acq_newest_share = {y: v for y, v in acq_newest_share.items() if v >= 0.005}
        again_pct = pct(flown_again)
        again_years = sorted(y for y, u in again_by_year.items() if g.intersects(u) and pct(u) >= 0.05)
        record = {
            'oa_id': p['BCTS_OA_SYSID'],
            'name': p['OPERATING_AREA_NAME'],
            'business_area': p['TIMBER_SALES_OFFICE_NAME'].replace(' BC Timber Sales Business Area', ''),
            'business_area_code': p['BUSINESS_AREA_DIVISION_CODE'],
            'field_team': p['FIELD_TEAM'],
            'area_ha': round(area / 1e4, 1),
            'pointcloud_pct': round(pc_pct, 1),
            'pointcloud_ha': round(area * pc_pct / 1e6, 1),
            'coverage_band': coverage_band(pc_pct, gap_pct),
            'flown_pct': round(flown_pct, 1),
            'flown_ha': round(area * flown_pct / 1e6, 1),
            'flown_unavailable_pct': round(gap_pct, 1),
            'flown_unavailable_ha': round(area * gap_pct / 1e6, 1),
            'flown_unavailable_band': band(round(gap_pct, 1)),
            'flown_years': sorted(acq_years),
            'flight_year_class': flight_class(flown_pct, acq_newest_share),
            'share_by_newest_flight': {str(y): round(v, 1) for y, v in acq_newest_share.items()},
            'flown_again_pct': round(again_pct, 1),
            'flown_again_ha': round(area * again_pct / 1e6, 1),
            'flown_again_years': again_years,
            'density_class': density_class(pc_pct, density_all),
            'years': sorted(years),
            'newest_year': max(years) if years else None,
            # The newest survey over the largest part of the area, so a corner flown later does not class it.
            'main_newest_year': max(newest_share, key=newest_share.get) if newest_share else None,
            'newest_era': (era(max(newest_share, key=newest_share.get))
                           if newest_share and band(round(pc_pct, 1)) != 'None' else 'No point cloud'),
            'share_by_year': {str(y): round(v, 1) for y, v in years.items()},
            'share_by_newest_year': {str(y): round(v, 1) for y, v in newest_share.items()},
            'flown_twice_pct': round(twice, 1),
            'density': [{'points_per_m2': d, 'pct': round(v, 1)} for d, v in sorted(density.items(), key=lambda x: -x[1])],
            'surveys': [{'year': y, 'project': name, 'tiles': n} for (y, name), n in sorted(surveys.items(), reverse=True)],
            'dem_pct': round(pct(union_all([dem_held, dem_unchecked])), 1),
        }
        years_text = ', '.join(str(y) for y in record['years']) or 'none'
        density_text = ', '.join(f"{d['points_per_m2']:g}" for d in record['density'])
        record['lidar_label'] = f"{record['pointcloud_pct']:.1f}%"
        record['lidar_details'] = (
            f"{record['business_area']} · {record['field_team']} · {record['area_ha']:,.0f} ha. "
            f"Under a point-cloud tile: {record['pointcloud_pct']:.1f}%. Years flown: {years_text}."
            + (f" Density: {density_text} points/m²." if density_text else '')
            + (f" Flown in two or more years: {twice:.1f}%." if twice >= 0.05 else '')
            + (f" In a LiDAR acquisition footprint with no point-cloud tile listed: {gap_pct:.1f}%."
               if gap_pct >= 0.05 else '')
        )
        records.append(record)
        totals['area'] += area
        totals['pc'] += g.intersection(pc_any).area
        totals['twice'] += g.intersection(flown_twice).area
        totals['acq'] += g.intersection(acq_any).area
        totals['acqgap'] += g.intersection(flown_gap).area
        totals['again'] += g.intersection(flown_again).area
        totals['dem_footprints'] += g.intersection(dem_footprints).area
        totals['any'] += g.intersection(any_lidar).area
        for y, v in newest_share.items():
            totals[f'newest{y}'] += area * v / 100
        for y, v in years.items():
            totals[f'flown{y}'] += area * v / 100
        for y, v in acq_years.items():
            totals[f'acq{y}'] += area * v / 100
        t = ba_totals[record['business_area_code']]
        t['area'] += area
        t['pc'] += g.intersection(pc_any).area
        t['twice'] += g.intersection(flown_twice).area
        t['acq'] += g.intersection(acq_any).area
        t['acqgap'] += g.intersection(flown_gap).area
        t['again'] += g.intersection(flown_again).area
        for y, v in acq_newest_share.items():
            t[f'flight{y}'] += area * v / 100
        for d, v in density_all.items():
            t[f'density{d}'] += area * v / 100
        for y in again_years:
            ba_again[record['business_area_code']].add(y)
        t['dem'] += area * record['dem_pct'] / 100
        for y, v in newest_share.items():
            t[f'newest{y}'] += area * v / 100
        for y, v in years.items():
            t[f'flown{y}'] += area * v / 100
        for y, v in acq_years.items():
            t[f'acq{y}'] += area * v / 100
        # A tile under two operating areas of one business area counts once.
        for key, ids in survey_tiles.items():
            ba_tiles[record['business_area_code']][key] |= ids
        print(f"{len(records)}/{len(oa)}", file=sys.stderr)

    def share(x):
        return round(100 * x / totals['area'], 1)

    codes = {f['attributes']['BUSINESS_AREA_DIVISION_CODE']: f['attributes'] for f in business_area_layer}
    grouped = collections.defaultdict(list)
    for r in records:
        grouped[r['business_area_code']].append(r)
    if set(codes) != set(grouped):
        raise SystemExit(f'Business area codes differ: boundaries {sorted(codes)}, operating areas {sorted(grouped)}')
    business_areas = []
    for code, rows in grouped.items():
        t = ba_totals[code]
        pc_pct = 100 * t['pc'] / t['area']
        gap_pct = 100 * t['acqgap'] / t['area']
        newest_share = {int(k[6:]): 100 * v / t['area'] for k, v in t.items() if k.startswith('newest')}
        flown = {int(k[5:]): 100 * v / t['area'] for k, v in t.items() if k.startswith('flown')}
        acq_share = {int(k[3:]): 100 * v / t['area'] for k, v in t.items()
                     if k.startswith('acq') and k[3:].isdigit()}
        flight_share = {int(k[6:]): v for k, v in t.items() if k.startswith('flight')}
        density_share = {int(k[7:]): v for k, v in t.items() if k.startswith('density')}
        main = max(newest_share, key=newest_share.get) if newest_share else None
        surveys = sorted(((y, name, len(ids)) for (y, name), ids in ba_tiles[code].items()), reverse=True)
        name = rows[0]['business_area']
        record = {
            'code': code,
            'name': name,
            'boundary_name': codes[code]['BCTS_NAME'],
            'boundary_ha': round(codes[code]['FEATURE_AREA_SQM'] / 1e4),
            'operating_areas': len(rows),
            'area_ha': round(t['area'] / 1e4, 1),
            'pointcloud_ha': round(t['pc'] / 1e4, 1),
            'pointcloud_pct': round(pc_pct, 1),
            'coverage_band': coverage_band(pc_pct, gap_pct),
            'flown_pct': round(100 * t['acq'] / t['area'], 1),
            'flown_ha': round(t['acq'] / 1e4, 1),
            'flown_unavailable_pct': round(gap_pct, 1),
            'flown_unavailable_ha': round(t['acqgap'] / 1e4, 1),
            'flown_unavailable_band': band(round(gap_pct, 1)),
            'flown_years': sorted(y for y, v in acq_share.items() if v >= 0.005),
            'flight_year_class': flight_class(100 * t['acq'] / t['area'], flight_share),
            'flown_again_pct': round(100 * t['again'] / t['area'], 1),
            'flown_again_ha': round(t['again'] / 1e4, 1),
            'flown_again_years': sorted(ba_again[code]),
            'density_class': density_class(pc_pct, density_share),
            'years': sorted(y for y, v in flown.items() if v >= 0.005),
            'newest_year': max((y for y, v in flown.items() if v >= 0.005), default=None),
            'main_newest_year': main,
            'newest_era': era(main) if main is not None and band(round(pc_pct, 1)) != 'None' else 'No point cloud',
            'share_by_year': {str(y): round(v, 1) for y, v in sorted(flown.items()) if v >= 0.005},
            'share_by_newest_year': {str(y): round(v, 1) for y, v in sorted(newest_share.items()) if v >= 0.005},
            'flown_twice_pct': round(100 * t['twice'] / t['area'], 1),
            'dem_pct': round(100 * t['dem'] / t['area'], 1),
            'areas_at_least_95_pct': sum(r['pointcloud_pct'] >= FULL_FROM for r in rows),
            'areas_without_pointcloud': sum(r['pointcloud_pct'] == 0 for r in rows),
            'areas_flown_no_tile': sum(r['coverage_band'] == FLOWN_ONLY for r in rows),
            'surveys': [{'year': y, 'project': p, 'tiles': n} for y, p, n in surveys],
        }
        record['lidar_label'] = f"{record['pointcloud_pct']:.1f}%"
        record['lidar_details'] = (
            f"{len(rows)} operating areas, {record['area_ha']:,.0f} ha. "
            f"Under a point-cloud tile: {record['pointcloud_pct']:.1f}%. "
            f"{record['areas_at_least_95_pct']} areas at least 95% covered, "
            f"{record['areas_without_pointcloud']} with none; "
            f"{record['flown_unavailable_pct']:.1f}% in a LiDAR acquisition footprint with no tile listed."
        )
        business_areas.append(record)
    business_areas.sort(key=lambda b: -b['pointcloud_pct'])
    years_present = sorted({y for r in records for y in r['years']})
    acq_years_present = sorted({y for r in records for y in r['flown_years']})
    summary = {
        'operating_areas': len(records),
        'area_ha': round(totals['area'] / 1e4),
        'pointcloud_ha': round(totals['pc'] / 1e4),
        'pointcloud_pct': share(totals['pc']),
        'flown_ha': round(totals['acq'] / 1e4),
        'flown_pct': share(totals['acq']),
        'flown_unavailable_ha': round(totals['acqgap'] / 1e4),
        'flown_unavailable_pct': share(totals['acqgap']),
        'flown_again_ha': round(totals['again'] / 1e4),
        'flown_again_pct': share(totals['again']),
        'any_lidar_pct': share(totals['any']),
        'dem_footprint_pct': share(totals['dem_footprints']),
        'flown_twice_pct': share(totals['twice']),
        'areas_at_least_95_pct': sum(r['pointcloud_pct'] >= FULL_FROM for r in records),
        'areas_without_pointcloud': sum(r['pointcloud_pct'] == 0 for r in records),
        'areas_flown_no_tile': sum(r['coverage_band'] == FLOWN_ONLY for r in records),
        'by_year': [{'year': y, 'flown_pct': share(totals[f'flown{y}']), 'newest_pct': share(totals[f'newest{y}'])}
                    for y in years_present],
        'by_acquisition_year': [{'year': y, 'pct': share(totals[f'acq{y}'])} for y in acq_years_present],
        'by_band': [{'band': label, 'operating_areas': sum(r['coverage_band'] == label for r in records)}
                    for label in BAND_LABELS],
        'by_flight_year': [{'year': label, 'operating_areas': n} for label, n in
                           sorted(collections.Counter(r['flight_year_class'] for r in records).items())],
        'by_density': [{'points_per_m2': label, 'operating_areas': sum(r['density_class'] == label for r in records)}
                       for label in [NO_POINT_CLOUD, *DENSITY_CLASSES]],
        'by_flown_band': [{'band': label, 'operating_areas': sum(r['flown_unavailable_band'] == label for r in records)}
                          for label, _ in BANDS],
        'unchecked_dem_surveys': sorted(unchecked_surveys),
    }
    output = {
        'schema': 'bcts-operating-area-lidar-v1',
        'readAt': read_at,
        'sources': {
            'operatingAreas': {'url': WFS, 'layer': OA_LAYER, 'count': len(oa), 'licence': 'Access Only'},
            'displayCopy': {'url': DISPLAY_LAYER, 'count': len(display), 'matchesWfs': True},
            'businessAreas': {'url': BUSINESS_AREA_LAYER, 'count': len(business_area_layer),
                              'licence': 'Open Government Licence - British Columbia'},
            'lidarIndex': {'url': LIDAR, 'tiles': {name: len(v) for name, v in tiles.items()},
                           'acquisitionFootprints': len(acquisition)},
        },
        'method': (
            'Shares measured in BC Albers (EPSG:3005) against the union of listed LidarBC tile footprints; '
            'an upper bound, since a listed tile can hold a sliver of points. Flown means inside a LidarBC '
            'acquisition footprint (the annual LiDAR project extents, layer 0 of the same index); flown with '
            'no point cloud listed is that footprint outside every listed point-cloud tile. Density is the '
            "index's stated figure, not a count of returns. DEMs count only "
            "under their survey's point clouds. No operating-area geometry is stored."
        ),
        'summary': summary,
        'records': records,
        # Figures for the operating areas inside each business area, not for the whole business area.
        'business_areas': business_areas,
    }
    os.makedirs(os.path.dirname(OUTPUT), exist_ok=True)
    with open(OUTPUT, 'w') as out:
        json.dump(output, out, ensure_ascii=False, separators=(',', ':'))
        out.write('\n')
    print(json.dumps(summary, ensure_ascii=False, indent=1)[:2500])


if __name__ == '__main__':
    main()
