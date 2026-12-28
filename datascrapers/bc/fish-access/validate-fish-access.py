"""Checks the compact fish-access files against the GeoPackage they were built from: every piece of the model, read
at its middle, must give the piece's own code. Pieces under 2 m are skipped (measures are rounded to whole metres).

Usage: python3 validate-fish-access.py --gpkg PATH [--out DIR]
"""
import argparse
import bisect
import importlib.util
import json
import os
import sqlite3

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('build', os.path.join(HERE, 'build-fish-access.py'))
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)


def lookup(runs, measure):
    """The code at a measure, or None below the line's first modelled measure."""
    i = bisect.bisect_right(runs[0::2], measure) - 1
    return None if i < 0 else runs[2 * i + 1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--gpkg', required=True)
    ap.add_argument('--out', default=os.path.join(HERE, 'output'))
    a = ap.parse_args()
    root = os.path.join(a.out, f'v{build.FORMAT}')
    manifest = json.load(open(os.path.join(root, 'manifest.json')))
    files = {g['group']: g['file'] for g in manifest['groups']}
    db = sqlite3.connect(f'file:{a.gpkg}?mode=ro', uri=True)
    rows = db.execute(
        'select watershed_group_code, blue_line_key, downstream_route_measure, upstream_route_measure, '
        'model_access_salmon, model_access_steelhead, barriers_anthropogenic_dnstr, dam_dnstr_ind, '
        'dam_hydro_dnstr_ind, remediated_dnstr_ind from model_access order by watershed_group_code')
    group, lines = None, {}
    checked = skipped = wrong = 0
    for g, blk, drm, urm, *values in rows:
        if g != group:
            group = g
            lines = json.load(open(os.path.join(root, files[g]))) if g in files else {}
        if urm - drm < 2:
            skipped += 1
            continue
        want = build.code_of(*values)
        runs = lines.get(str(blk))
        got = lookup(runs, (drm + urm) / 2) if runs else 0
        if got is None:
            got = 0
        checked += 1
        if got != want:
            wrong += 1
            if wrong <= 10:
                print(f'{g} {blk} at {(drm + urm) / 2:.1f}: file {got}, model {want}')
    print(f'{checked} pieces checked, {skipped} under 2 m skipped, {wrong} wrong')
    raise SystemExit(1 if wrong else 0)


if __name__ == '__main__':
    main()
