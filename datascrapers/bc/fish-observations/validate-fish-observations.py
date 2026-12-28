"""Checks every row of the fish observations output against the parquet: each observation is in its watershed
group's file exactly once with the same species, date, blue line and measure; lon/lat match an independent Albers
inverse (the crossings build's, standard library) within 1e-6 degrees; row order; the manifest's sizes and hashes.

Usage: python -I validate-fish-observations.py --parquet PATH [--out DIR]   (needs pyarrow)
"""
import argparse
import hashlib
import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--parquet', required=True)
    ap.add_argument('--out', default=os.path.join(HERE, 'output'))
    a = ap.parse_args()
    build = load(os.path.join(HERE, 'build-fish-observations.py'), 'build')
    albers = load(os.path.join(HERE, '..', 'fish-passage-crossings', 'build-fish-passage-crossings.py'), 'albers')
    import pyarrow.parquet as pq
    t = pq.ParquetFile(a.parquet).read()
    cols = {n: build.column(t, n) for n in ['observation_key', 'species_code', 'observation_date', 'blue_line_key',
                                            'downstream_route_measure', 'watershed_group_code', 'geom']}
    src = {}
    for i, k in enumerate(cols['observation_key']):
        if k in src:
            sys.exit(f'duplicate key in source: {k}')
        src[k] = i

    out = os.path.join(a.out, f'v{build.FORMAT}')
    manifest = json.load(open(os.path.join(out, 'manifest.json')))
    seen, bad, max_dd = set(), 0, 0.0
    for entry in manifest['groups']:
        data = open(os.path.join(out, entry['file']), 'rb').read()
        if len(data) != entry['bytes'] or hashlib.sha256(data).hexdigest() != entry['sha256']:
            sys.exit(f'{entry["file"]}: size or hash differs from the manifest')
        doc = json.loads(data)
        assert doc['fields'] == build.FIELDS
        prev = None
        for key, lon, lat, sp, date, blk, drm in doc['rows']:
            assert prev is None or prev < (blk, drm, key), ('order', entry['group'], key)
            prev = (blk, drm, key)
            i = src.get(key)
            if i is None or key in seen:
                sys.exit(f'{key}: not in the source, or listed twice')
            seen.add(key)
            x, y = build.point_xy(cols['geom'][i])
            plon, plat = albers.albers_to_lonlat(x, y)
            max_dd = max(max_dd, abs(plon - lon), abs(plat - lat))
            d = cols['observation_date'][i]
            ok = (cols['watershed_group_code'][i] == entry['group'] and cols['species_code'][i] == sp
                  and (d.isoformat() if d else None) == date and cols['blue_line_key'][i] == blk
                  and cols['downstream_route_measure'][i] == drm and abs(plon - lon) <= 1e-6 and abs(plat - lat) <= 1e-6)
            if not ok:
                bad += 1
                if bad < 10:
                    print('mismatch', entry['group'], key)
    missing = len(src) - len(seen)
    print(f'{len(manifest["groups"])} files hash-checked; {len(seen)} of {len(src)} observations read back; '
          f'{missing} missing; {bad} mismatched; max lon/lat difference {max_dd:.2e} degrees')
    if bad or missing:
        sys.exit(1)


if __name__ == '__main__':
    main()
