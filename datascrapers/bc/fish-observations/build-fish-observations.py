"""Builds a compact copy of bcfishobs' fish observations (Known BC Fish Observations referenced to the Freshwater
Atlas stream network), per watershed group. NOT PUBLISHED: see README.md, Licence.

Source: https://nrs.objectstore.gov.bc.ca/bchamp/bcfishobs/observations.parquet (bcfishobs, rebuilt weekly).

Output, deterministic (no timestamps):
  output/v1/groups/<WATERSHED_GROUP_CODE>.json  {"fields": [...], "rows": [[...], ...]}
      fields: observation_key, lon, lat, species_code, observation_date (YYYY-MM-DD), blue_line_key,
              downstream_route_measure (whole metres, as in the source)
      rows sorted by blue_line_key, downstream_route_measure, observation_key
  output/v1/manifest.json
No observer, agency, project or source names, references or free text.

Usage: python -I build-fish-observations.py --parquet PATH [--out DIR]     (needs pyarrow, pyproj)
       python -I build-fish-observations.py --download WORKDIR
"""
import argparse
import hashlib
import json
import os
import struct
import subprocess
import sys

import pyarrow.parquet as pq
from pyproj import Transformer

SOURCE_URL = 'https://nrs.objectstore.gov.bc.ca/bchamp/bcfishobs/observations.parquet'
CATALOGUE_URL = 'https://catalogue.data.gov.bc.ca/dataset/known-bc-fish-observations-and-bc-fish-distributions'
REPO_URL = 'https://github.com/smnorris/bcfishobs'
FORMAT = 1
FIELDS = ['observation_key', 'lon', 'lat', 'species_code', 'observation_date', 'blue_line_key',
          'downstream_route_measure']


def column(table, name):
    """The last column with this name: GDAL's parquet has the FID as an int64 `observation_key` before the real one."""
    idx = [i for i, n in enumerate(table.column_names) if n == name]
    return table.column(idx[-1]).to_pylist()


def point_xy(wkb):
    order = '<' if wkb[0] == 1 else '>'
    gtype = struct.unpack(order + 'I', wkb[1:5])[0]
    if (gtype & 0x0fffffff) % 1000 != 1:
        raise ValueError(f'not a point: WKB type {gtype}')
    return struct.unpack(order + 'dd', wkb[5:21])


def read(path):
    pf = pq.ParquetFile(path)
    t = pf.read()
    cols = {n: column(t, n) for n in ['observation_key', 'species_code', 'observation_date', 'blue_line_key',
                                      'downstream_route_measure', 'watershed_group_code', 'geom']}
    tr = Transformer.from_crs('EPSG:3005', 'EPSG:4326', always_xy=True)
    xy = [point_xy(g) for g in cols['geom']]
    lon, lat = tr.transform([p[0] for p in xy], [p[1] for p in xy])
    rows = []
    for i in range(t.num_rows):
        drm = cols['downstream_route_measure'][i]
        d = cols['observation_date'][i]
        rows.append((cols['watershed_group_code'][i], [
            cols['observation_key'][i], round(lon[i], 6), round(lat[i], 6), cols['species_code'][i],
            d.isoformat() if d else None, cols['blue_line_key'][i],
            None if drm is None else (int(drm) if drm == int(drm) else round(drm, 1))]))
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--parquet')
    ap.add_argument('--download', help='work folder to download the parquet into (outside the repo)')
    ap.add_argument('--out', default=os.path.join(os.path.dirname(os.path.abspath(__file__)), 'output'))
    a = ap.parse_args()
    if a.download:
        os.makedirs(a.download, exist_ok=True)
        a.parquet = os.path.join(a.download, 'observations.parquet')
        if not os.path.exists(a.parquet):
            subprocess.run(['curl', '-fL', '--retry', '4', '-o', a.parquet, SOURCE_URL], check=True)
    if not a.parquet or not os.path.exists(a.parquet):
        sys.exit('give --parquet PATH or --download WORKDIR')

    groups = {}
    for g, row in read(a.parquet):
        groups.setdefault(g, []).append(row)
    out = os.path.join(a.out, f'v{FORMAT}')
    gdir = os.path.join(out, 'groups')
    os.makedirs(gdir, exist_ok=True)
    listed = []
    for g in sorted(groups):
        rows = sorted(groups[g], key=lambda r: (r[5], r[6], r[0]))
        data = json.dumps({'fields': FIELDS, 'rows': rows}, separators=(',', ':'), ensure_ascii=False).encode()
        with open(os.path.join(gdir, f'{g}.json'), 'wb') as f:
            f.write(data)
        listed.append({'group': g, 'file': f'groups/{g}.json', 'observations': len(rows), 'bytes': len(data),
                       'sha256': hashlib.sha256(data).hexdigest()})
    manifest = {
        'title': 'Fish observations on the Freshwater Atlas stream network (bcfishobs), by watershed group',
        'format': FORMAT,
        'published': False,
        'source': 'bcfishobs observations.parquet: Known BC Fish Observations (WHSE_FISH.FISS_FISH_OBSRVTN_PNT_SP) '
                  'matched to Freshwater Atlas streams',
        'sourceUrl': SOURCE_URL,
        'sourceLastModified': 'see the HTTP Last-Modified header; the parquet carries no date',
        'repo': REPO_URL,
        'inputCatalogUrl': CATALOGUE_URL,
        'licence': 'not established for the bcfishobs output; the input is Open Government Licence - British Columbia',
        'crs': 'EPSG:4326 lon/lat (from EPSG:3005), 6 decimals; the point is snapped to the matched stream',
        'fields': {
            'observation_key': 'bcfishobs persistent key (hash of source, species, date, UTM location, life stage, '
                               'activity)',
            'lon': 'longitude of the observation snapped to its stream', 'lat': 'latitude',
            'species_code': 'species code (FISS)', 'observation_date': 'YYYY-MM-DD as in the source (some are '
                                                                     'placeholders, e.g. 9999)',
            'blue_line_key': 'Freshwater Atlas blue line', 'downstream_route_measure': 'metres along the blue line',
        },
        'observations': sum(x['observations'] for x in listed),
        'bytes': sum(x['bytes'] for x in listed),
        'groups': listed,
    }
    with open(os.path.join(out, 'manifest.json'), 'w') as f:
        json.dump(manifest, f, indent=1, sort_keys=True, ensure_ascii=False)
        f.write('\n')
    print(f'{len(listed)} groups, {manifest["observations"]} observations, {manifest["bytes"] / 1e6:.1f} MB')


if __name__ == '__main__':
    main()
