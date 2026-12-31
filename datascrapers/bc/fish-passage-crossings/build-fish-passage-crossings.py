"""Builds the fish passage crossings snapshot: every road, rail and trail stream crossing (and dam) that bcfishpass
knows, per watershed group, with what a forestry road designer needs at a crossing.

Sources (both GeoPackages are read as SQLite, standard library only):
  --model   freshwater_fish_habitat_accessibility_MODEL.gpkg, layer `crossings`: the Province's current bcfishpass
            run (crossing, location, barrier status, stream order and gradient). Open Government Licence - BC.
  --widths  bcfishpass_crossings.gpkg (bcfishpass's own crossings release), for `channel_width`: modelled channel
            width per Freshwater Atlas stream segment (linear_feature_id). Open Database License (ODbL) 1.0.

Output, deterministic (no timestamps but the sources' own):
  output/v1/groups/<WATERSHED_GROUP_CODE>.json
      {"fields": [...], "codes": {"<field>": [value, ...]}, "rows": [[...], ...]}
      Text fields listed in "codes" hold an index into that list (null stays null); the lists are the same in every
      file and in the manifest. Rows are sorted by blue_line_key, downstream_route_measure, id.
  output/v1/manifest.json

Usage: python3 -I build-fish-passage-crossings.py --model PATH --widths PATH [--out DIR]
       python3 -I build-fish-passage-crossings.py --download WORKDIR   (fetches and unzips both first)
"""
import argparse
import hashlib
import json
import math
import os
import sqlite3
import struct
import subprocess
import sys

MODEL_URL = 'https://nrs.objectstore.gov.bc.ca/bchamp/freshwater_fish_habitat_accessibility_MODEL.gpkg.zip'
MODEL_CATALOGUE = 'https://catalogue.data.gov.bc.ca/dataset/freshwater-fish-habitat-accessibility-model-pacific-salmon-and-steelhead'
WIDTHS_URL = 'https://nrs.objectstore.gov.bc.ca/bchamp/test/bcfishpass_crossings.gpkg.zip'
BCFISHPASS_REPO = 'https://github.com/smnorris/bcfishpass'
FORMAT = 1

# (output field, source column, description). Order is the row order.
FIELDS = [
    ('id', 'aggregated_crossings_id', 'bcfishpass aggregated_crossings_id (text): the PSCIS stream_crossing_id for '
     'PSCIS crossings, 1000000000 + modelled_crossing_id for modelled ones, 1200000000 + id for misc user crossings, '
     'the CABD dam id (a UUID) for dams'),
    ('lon', 'geom', 'longitude, degrees (NAD83, which is WGS84 within ~1 m), 6 decimals'),
    ('lat', 'geom', 'latitude, degrees, 6 decimals'),
    ('crossing_source', 'crossing_source', 'PSCIS (assessed), MODELLED CROSSINGS (road/rail line x FWA stream), '
     'CABD (dam), USER_CROSSINGS_MISC'),
    ('crossing_feature_type', 'crossing_feature_type', 'ROAD, RESOURCE/OTHER; ROAD, DEMOGRAPHIC; RAIL; TRAIL; DAM; WEIR'),
    ('crossing_type_code', 'crossing_type_code', 'OBS open-bottom structure (bridge, ford...), CBS closed-bottom '
     'structure (culvert), OTHER (dams, weirs)'),
    ('crossing_subtype_code', 'crossing_subtype_code', 'PSCIS / CABD structure: ROUND, OVAL, PIPEARCH, CRTBOX, WOODBOX, '
     'BRIDGE, FORD, CULVERT, DAM...; null for modelled crossings'),
    ('modelled_crossing_type_source', 'modelled_crossing_type_source', 'for modelled crossings typed OBS: why '
     '(FWA_EDGE_TYPE double-line river, FWA_STREAM_ORDER >= 6, TRANSPORT_LINE_STRUCTURE_CODE DRA bridge, '
     'MOT_ROAD_STRUCTURE_SP, GBA_RAILWAY_STRUCTURE_LINES_SP, MANUAL FIX; ";"-separated); null otherwise'),
    ('barrier_status', 'barrier_status', 'BARRIER, POTENTIAL (modelled culvert, unassessed), PASSABLE, UNKNOWN'),
    ('pscis_status', 'pscis_status', 'ASSESSED, HABITAT CONFIRMATION, DESIGN, REMEDIATED; null if not in PSCIS'),
    ('blue_line_key', 'blue_line_key', 'Freshwater Atlas blue line key of the stream crossed'),
    ('downstream_route_measure', 'downstream_route_measure', 'route measure along the blue line, metres, 1 decimal'),
    ('stream_order', 'stream_order', 'Freshwater Atlas stream order at the crossing'),
    ('gradient', 'gradient', 'stream gradient at the crossing (rise/run, as in the source: 4 decimals)'),
    ('channel_width', 'channel_width', 'bcfishpass modelled channel width, metres, 2 decimals, from the crossing\'s '
     'stream segment (linear_feature_id) in the bcfishpass crossings release; null where not modelled'),
]
CODED = ['crossing_source', 'crossing_feature_type', 'crossing_type_code', 'crossing_subtype_code',
         'modelled_crossing_type_source', 'barrier_status', 'pscis_status']

# EPSG:3005 NAD83 / BC Albers: Albers equal-area conic on GRS80.
A = 6378137.0
F = 1 / 298.257222101
E2 = F * (2 - F)
E = math.sqrt(E2)
LAT0, LON0, LAT1, LAT2 = map(math.radians, (45.0, -126.0, 50.0, 58.5))
FE, FN = 1000000.0, 0.0


def _q(phi):
    s = math.sin(phi)
    return (1 - E2) * (s / (1 - E2 * s * s) - 1 / (2 * E) * math.log((1 - E * s) / (1 + E * s)))


def _m(phi):
    s = math.sin(phi)
    return math.cos(phi) / math.sqrt(1 - E2 * s * s)


_N = (_m(LAT1) ** 2 - _m(LAT2) ** 2) / (_q(LAT2) - _q(LAT1))
_C = _m(LAT1) ** 2 + _N * _q(LAT1)
_RHO0 = A * math.sqrt(_C - _N * _q(LAT0)) / _N


def albers_to_lonlat(x, y):
    """Inverse of EPSG:3005 (Snyder, Map Projections - A Working Manual, eqs. 14-19, 14-21, 3-16)."""
    x -= FE
    y -= FN
    rho = math.hypot(x, _RHO0 - y)
    theta = math.atan2(x, _RHO0 - y)
    q = (_C - (rho * _N / A) ** 2) / _N
    phi = math.asin(max(-1.0, min(1.0, q / 2)))
    for _ in range(20):
        s = math.sin(phi)
        d = ((1 - E2 * s * s) ** 2 / (2 * math.cos(phi)) *
             (q / (1 - E2) - s / (1 - E2 * s * s) + 1 / (2 * E) * math.log((1 - E * s) / (1 + E * s))))
        phi += d
        if abs(d) < 1e-14:
            break
    return math.degrees(LON0 + theta / _N), math.degrees(phi)


def point_xy(blob):
    """x, y of a GeoPackage point geometry (header + WKB, any dimension)."""
    if blob is None or blob[:2] != b'GP':
        raise ValueError('not a GeoPackage geometry')
    flags = blob[3]
    env = (flags >> 1) & 7
    wkb = blob[8 + (0, 32, 48, 48, 64)[env]:]
    order = '<' if wkb[0] == 1 else '>'
    gtype = struct.unpack(order + 'I', wkb[1:5])[0]
    if (gtype & 0x0fffffff) % 1000 != 1:  # ISO 1, 1001, 2001, 3001 or EWKB-flagged point
        raise ValueError(f'not a point: WKB type {gtype}')
    x, y = struct.unpack(order + 'dd', wkb[5:21])
    return x, y


def r(v, nd):
    return None if v is None else round(v, nd)


def widths_by_segment(path):
    db = sqlite3.connect(f'file:{path}?mode=ro', uri=True)
    widths = {}
    for lfid, w in db.execute('select linear_feature_id, channel_width from crossings '
                              'where channel_width is not null and linear_feature_id is not null'):
        if widths.setdefault(lfid, w) != w:
            raise ValueError(f'segment {lfid} has two channel widths')
    date = db.execute("select last_change from gpkg_contents where table_name = 'crossings'").fetchone()[0]
    return widths, date


def read_rows(model_path, widths):
    db = sqlite3.connect(f'file:{model_path}?mode=ro', uri=True)
    date = db.execute("select last_change from gpkg_contents where table_name = 'crossings'").fetchone()[0]
    cols = ['watershed_group_code', 'linear_feature_id'] + [c for _, c, _ in FIELDS if c not in ('geom', 'channel_width')] + ['geom']
    groups = {}
    for rec in db.execute(f'select {", ".join(cols)} from crossings'):
        v = dict(zip(cols, rec))
        lon, lat = albers_to_lonlat(*point_xy(v['geom']))
        v['channel_width'] = widths.get(v['linear_feature_id'])
        row = {
            'id': v['aggregated_crossings_id'], 'lon': round(lon, 6), 'lat': round(lat, 6),
            'downstream_route_measure': r(v['downstream_route_measure'], 1), 'gradient': r(v['gradient'], 4),
            'channel_width': r(v['channel_width'], 2),
        }
        for name, col, _ in FIELDS:
            row.setdefault(name, v.get(col))
        groups.setdefault(v['watershed_group_code'], []).append(row)
    return groups, date


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--model', help='freshwater_fish_habitat_accessibility_MODEL.gpkg')
    ap.add_argument('--widths', help='bcfishpass_crossings.gpkg')
    ap.add_argument('--download', help='work folder to download and unzip both sources into (outside the repo)')
    ap.add_argument('--out', default=os.path.join(os.path.dirname(os.path.abspath(__file__)), 'output'))
    a = ap.parse_args()
    if a.download:
        os.makedirs(a.download, exist_ok=True)
        for url, name in ((MODEL_URL, 'freshwater_fish_habitat_accessibility_MODEL.gpkg'),
                          (WIDTHS_URL, 'bcfishpass_crossings.gpkg')):
            path = os.path.join(a.download, name)
            if not os.path.exists(path):
                z = path + '.zip'
                subprocess.run(['curl', '-fL', '--retry', '4', '-o', z, url], check=True)
                subprocess.run(['unzip', '-o', '-q', z, '-d', a.download], check=True)
        a.model = a.model or os.path.join(a.download, 'freshwater_fish_habitat_accessibility_MODEL.gpkg')
        a.widths = a.widths or os.path.join(a.download, 'bcfishpass_crossings.gpkg')
    if not (a.model and a.widths and os.path.exists(a.model) and os.path.exists(a.widths)):
        sys.exit('give --model PATH --widths PATH, or --download WORKDIR')

    widths, widths_date = widths_by_segment(a.widths)
    groups, model_date = read_rows(a.model, widths)
    names = [n for n, _, _ in FIELDS]
    codes = {f: sorted({row[f] for rows in groups.values() for row in rows if row[f] is not None}) for f in CODED}
    index = {f: {v: i for i, v in enumerate(vals)} for f, vals in codes.items()}

    out = os.path.join(a.out, f'v{FORMAT}')
    gdir = os.path.join(out, 'groups')
    os.makedirs(gdir, exist_ok=True)
    for old in os.listdir(gdir):
        if old.endswith('.json') and old[:-5] not in groups:
            os.remove(os.path.join(gdir, old))
    listed = []
    for g in sorted(groups):
        rows = sorted(groups[g], key=lambda x: (x['blue_line_key'], x['downstream_route_measure'], x['id']))
        packed = [[index[f][row[f]] if f in index and row[f] is not None else row[f] for f in names] for row in rows]
        doc = {'fields': names, 'codes': codes, 'rows': packed}
        data = json.dumps(doc, separators=(',', ':'), ensure_ascii=False).encode()
        with open(os.path.join(gdir, f'{g}.json'), 'wb') as f:
            f.write(data)
        listed.append({'group': g, 'file': f'groups/{g}.json', 'crossings': len(rows),
                       'withChannelWidth': sum(1 for x in rows if x['channel_width'] is not None),
                       'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()})

    manifest = {
        'title': 'Fish passage stream crossings (bcfishpass), by watershed group',
        'format': FORMAT,
        'licence': 'Open Database License (ODbL) 1.0',
        'licenceUrl': 'https://opendatacommons.org/licenses/odbl/1-0/',
        'attribution': 'Contains information from BCFISHPASS, which is made available here under the Open Database '
                       'License (ODbL). Contains information licensed under the Open Government Licence - British '
                       'Columbia.',
        'licenceNote': 'A derived database of bcfishpass crossings, published under ODbL 1.0 (share-alike): anything '
                       'built from it and conveyed must carry the same licence. The crossings come from the '
                       'Province\'s Freshwater Fish Habitat Accessibility Model (OGL-BC); channel_width comes from '
                       'the bcfishpass crossings release (ODbL 1.0).',
        'sources': [
            {'name': 'Freshwater Fish Habitat Accessibility MODEL - Pacific Salmon and Steelhead, layer crossings '
                     '(Province of B.C., built with bcfishpass)',
             'url': MODEL_URL, 'catalogUrl': MODEL_CATALOGUE, 'date': model_date,
             'licence': 'Open Government Licence - British Columbia', 'fields': 'all but channel_width'},
            {'name': 'bcfishpass crossings release (bcfishpass_crossings.gpkg), column channel_width',
             'url': WIDTHS_URL, 'repo': BCFISHPASS_REPO, 'date': widths_date,
             'licence': 'Open Database License (ODbL) 1.0', 'fields': 'channel_width, by linear_feature_id'},
        ],
        'crs': 'EPSG:4326 lon/lat (reprojected from EPSG:3005 BC Albers, NAD83)',
        'file': '{"fields": [...], "codes": {field: [values]}, "rows": [[...]]}; a field listed in codes holds an '
                'index into its list, null stays null; rows sorted by blue_line_key, downstream_route_measure, id',
        'fields': [{'name': n, 'source': c, 'description': d} for n, c, d in FIELDS],
        'codes': codes,
        'crossings': sum(x['crossings'] for x in listed),
        'bytes': sum(x['bytes'] for x in listed),
        'groups': listed,
    }
    with open(os.path.join(out, 'manifest.json'), 'w') as f:
        json.dump(manifest, f, indent=1, sort_keys=True, ensure_ascii=False)
        f.write('\n')
    print(f'{len(listed)} groups, {manifest["crossings"]} crossings, '
          f'{sum(x["withChannelWidth"] for x in listed)} with a channel width, {manifest["bytes"] / 1e6:.1f} MB')


if __name__ == '__main__':
    main()
