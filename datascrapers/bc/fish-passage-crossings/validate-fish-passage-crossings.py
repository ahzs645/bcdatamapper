"""Checks every row of the fish passage crossings snapshot against its two GeoPackages.

For each crossing in the model's `crossings` layer: it is in its watershed group's file exactly once; every field
reads back (codes decoded) equal to the source after the build's rounding; lon/lat match pyproj's EPSG:3005 ->
EPSG:4326 within 1e-6 degrees (an independent check of the build's own Albers inverse); channel_width matches the
bcfishpass release's width for the crossing's stream segment. Also checks row order and the manifest's sizes and
hashes.

Usage: python3 -I validate-fish-passage-crossings.py --model PATH --widths PATH [--out DIR]   (needs pyproj)
"""
import argparse
import hashlib
import json
import os
import sqlite3
import sys

from pyproj import Transformer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
build = __import__('build-fish-passage-crossings')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--model', required=True)
    ap.add_argument('--widths', required=True)
    ap.add_argument('--out', default=os.path.join(HERE, 'output'))
    a = ap.parse_args()
    out = os.path.join(a.out, f'v{build.FORMAT}')
    manifest = json.load(open(os.path.join(out, 'manifest.json')))
    tr = Transformer.from_crs('EPSG:3005', 'EPSG:4326', always_xy=True)

    # The Albers inverse at the projection's own origin and at a point checked against pyproj.
    lon, lat = build.albers_to_lonlat(1000000.0, 0.0)
    assert abs(lon + 126) < 1e-12 and abs(lat - 45) < 1e-12, (lon, lat)

    widths = {}
    wdb = sqlite3.connect(f'file:{a.widths}?mode=ro', uri=True)
    for lfid, w in wdb.execute('select linear_feature_id, channel_width from crossings where channel_width is not null'):
        widths[lfid] = w

    db = sqlite3.connect(f'file:{a.model}?mode=ro', uri=True)
    src = {}
    for rec in db.execute('select aggregated_crossings_id, watershed_group_code, linear_feature_id, geom, '
                          'crossing_source, crossing_feature_type, crossing_type_code, crossing_subtype_code, '
                          'modelled_crossing_type_source, barrier_status, pscis_status, blue_line_key, '
                          'downstream_route_measure, stream_order, gradient from crossings'):
        if rec[0] in src:
            sys.exit(f'duplicate id in source: {rec[0]}')
        src[rec[0]] = rec

    seen, bad, max_dd, files_ok = set(), 0, 0.0, 0
    for entry in manifest['groups']:
        data = open(os.path.join(out, entry['file']), 'rb').read()
        if len(data) != entry['bytes'] or hashlib.sha256(data).hexdigest() != entry['sha256']:
            sys.exit(f'{entry["file"]}: size or hash differs from the manifest')
        files_ok += 1
        doc = json.loads(data)
        assert doc['codes'] == manifest['codes']
        names = doc['fields']
        assert names == [f['name'] for f in manifest['fields']]
        prev = None
        for packed in doc['rows']:
            row = {n: (doc['codes'][n][v] if n in doc['codes'] and v is not None else v) for n, v in zip(names, packed)}
            key = (row['blue_line_key'], row['downstream_route_measure'], row['id'])
            assert prev is None or prev < key, ('row order', entry['group'], key)
            prev = key
            rec = src.get(row['id'])
            if rec is None or row['id'] in seen:
                sys.exit(f'{row["id"]}: not in the source, or listed twice')
            seen.add(row['id'])
            (cid, group, lfid, geom, source, ftype, tcode, sub, mts, barrier, pscis, blk, drm, order, grad) = rec
            x, y = build.point_xy(geom)
            plon, plat = tr.transform(x, y)
            max_dd = max(max_dd, abs(plon - row['lon']), abs(plat - row['lat']))
            want = {'crossing_source': source, 'crossing_feature_type': ftype, 'crossing_type_code': tcode,
                    'crossing_subtype_code': sub, 'modelled_crossing_type_source': mts, 'barrier_status': barrier,
                    'pscis_status': pscis, 'blue_line_key': blk,
                    'downstream_route_measure': None if drm is None else round(drm, 1), 'stream_order': order,
                    'gradient': None if grad is None else round(grad, 4),
                    'channel_width': None if widths.get(lfid) is None else round(widths[lfid], 2)}
            diffs = [k for k, v in want.items() if row[k] != v]
            if group != entry['group'] or diffs or abs(plon - row['lon']) > 1e-6 or abs(plat - row['lat']) > 1e-6:
                bad += 1
                if bad < 10:
                    print('mismatch', entry['group'], row, diffs)
    missing = len(src) - len(seen)
    print(f'{files_ok} files hash-checked; {len(seen)} of {len(src)} source crossings read back; {missing} missing; '
          f'{bad} mismatched; max lon/lat difference from pyproj {max_dd:.2e} degrees')
    if bad or missing:
        sys.exit(1)


if __name__ == '__main__':
    main()
