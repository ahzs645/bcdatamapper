"""Builds the compact fish-access dataset from the province's Freshwater Fish Habitat Accessibility Model.

The model is a 3.1 GB zip (7 GB GeoPackage): 4.3 million stream pieces with line shapes. A road designer only needs
the answer at a crossing, and a crossing on a Freshwater Atlas stream is a blue line key and a route measure. So this
keeps, for every blue line, the measures where the answer changes and the answer from there upstream:

    groups/<WATERSHED_GROUP>.json  {"<blue_line_key>": [measure_m, code, measure_m, code, ...], ...}

The measure is the piece's downstream route measure in whole metres (the first is always 0 for a modelled line).
`code` packs:
    bits 0-1  salmon access     0 not modelled, 1 natural barrier downstream, 2 inferred accessible, 3 observed
    bits 2-3  steelhead access  same codes
    bit  4    a human-made barrier is downstream (a road crossing modelled or assessed as a barrier, or a dam)
    bit  5    a dam is downstream
    bit  6    a hydro dam is downstream
    bit  7    a remediated crossing is downstream

Blue lines with no modelled access and no barrier anywhere are left out; a reader treats a missing line as "not
modelled". The output is deterministic: keys and groups sorted, no timestamps but the source's own.

Usage: python3 build-fish-access.py --gpkg PATH [--out DIR] [--groups A,B]
       python3 build-fish-access.py --download WORKDIR   (fetches and unzips the model there first)
"""
import argparse
import hashlib
import json
import os
import sqlite3
import subprocess
import sys

SOURCE_URL = 'https://nrs.objectstore.gov.bc.ca/bchamp/freshwater_fish_habitat_accessibility_MODEL.gpkg.zip'
CATALOGUE_URL = 'https://catalogue.data.gov.bc.ca/dataset/freshwater-fish-habitat-accessibility-model-pacific-salmon-and-steelhead'
ACCESS = {None: 0, '': 0, 'NATURAL_BARRIER': 1, 'INFERRED': 2, 'OBSERVED': 3}
FORMAT = 1


def code_of(salmon, steelhead, anthropogenic, dam, hydro, remediated):
    unknown = [v for v in (salmon, steelhead) if v not in ACCESS]
    if unknown:
        raise ValueError(f'unknown access value {unknown[0]!r}: the model changed, update ACCESS')
    return (ACCESS[salmon] | ACCESS[steelhead] << 2 | bool(anthropogenic) << 4 | bool(dam) << 5
            | bool(hydro) << 6 | bool(remediated) << 7)


def add_piece(runs, drm, code):
    if runs and runs[-1] == code:
        return
    m = round(drm)
    if runs and runs[-2] == m:
        # Two changes within a metre: the upstream one holds from here.
        runs[-1] = code
        if len(runs) >= 4 and runs[-3] == code:
            del runs[-2:]
        return
    runs += [m, code]


def read_groups(db, wanted=None):
    """Yields (group, {blue_line_key: runs}, pieces) in group order, from one sorted pass."""
    rows = db.execute(
        'select watershed_group_code, blue_line_key, downstream_route_measure, model_access_salmon, '
        'model_access_steelhead, barriers_anthropogenic_dnstr, dam_dnstr_ind, dam_hydro_dnstr_ind, '
        'remediated_dnstr_ind from model_access order by watershed_group_code, blue_line_key, '
        'downstream_route_measure')
    group, lines, pieces = None, {}, 0
    for g, blk, drm, *values in rows:
        if g != group:
            if group and (wanted is None or group in wanted):
                yield group, lines, pieces
            group, lines, pieces = g, {}, 0
        if wanted is not None and g not in wanted:
            continue
        pieces += 1
        add_piece(lines.setdefault(blk, []), drm, code_of(*values))
    if group and (wanted is None or group in wanted):
        yield group, lines, pieces


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--gpkg')
    ap.add_argument('--download', help='work folder to download and unzip the model into (outside the repo)')
    ap.add_argument('--out', default=os.path.join(os.path.dirname(os.path.abspath(__file__)), 'output'))
    ap.add_argument('--groups', help='comma-separated watershed groups (default: all)')
    a = ap.parse_args()
    gpkg = a.gpkg
    if a.download:
        os.makedirs(a.download, exist_ok=True)
        gpkg = os.path.join(a.download, 'freshwater_fish_habitat_accessibility_MODEL.gpkg')
        if not os.path.exists(gpkg):
            z = os.path.join(a.download, 'model.zip')
            subprocess.run(['curl', '-fL', '--retry', '4', '-o', z, SOURCE_URL], check=True)
            subprocess.run(['unzip', '-o', '-q', z, '-d', a.download], check=True)
    if not gpkg or not os.path.exists(gpkg):
        sys.exit('give --gpkg PATH or --download WORKDIR')

    db = sqlite3.connect(f'file:{gpkg}?mode=ro', uri=True)
    source_date = db.execute("select max(last_change) from gpkg_contents where table_name = 'model_access'"
                             ).fetchone()[0]
    wanted = set(a.groups.split(',')) if a.groups else None

    out = os.path.join(a.out, f'v{FORMAT}')
    os.makedirs(os.path.join(out, 'groups'), exist_ok=True)
    listed = []
    for g, lines, pieces in read_groups(db, wanted):
        lines = {str(k): v for k, v in sorted(lines.items()) if any(v[1::2])}
        if not lines:
            continue
        text = json.dumps(lines, separators=(',', ':'), sort_keys=True)
        data = text.encode()
        with open(os.path.join(out, 'groups', f'{g}.json'), 'wb') as f:
            f.write(data)
        listed.append({'group': g, 'file': f'groups/{g}.json', 'blueLines': len(lines), 'pieces': pieces,
                       'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()})
        print(f'{g}: {pieces} pieces -> {len(lines)} lines, {len(data) / 1e3:.0f} kB', flush=True)

    manifest = {
        'title': 'Freshwater fish habitat accessibility, by blue line (compact)',
        'format': FORMAT,
        'source': 'Freshwater Fish Habitat Accessibility MODEL - Pacific Salmon and Steelhead (Province of B.C.), built with bcfishpass',
        'sourceUrl': SOURCE_URL,
        'catalogUrl': CATALOGUE_URL,
        'sourceDate': source_date,
        'licence': 'Open Government Licence - British Columbia',
        'attribution': 'Contains information licensed under the Open Government Licence - British Columbia.',
        'crs': 'none: keyed by Freshwater Atlas blue_line_key and downstream route measure (metres)',
        'measureRounding': 'whole metres',
        'encoding': {
            'file': '{"<blue_line_key>": [measure_m, code, ...]}: code holds from its measure up to the next',
            'bits': {'0-1': 'salmon access', '2-3': 'steelhead access', '4': 'human-made barrier downstream',
                     '5': 'dam downstream', '6': 'hydro dam downstream', '7': 'remediated crossing downstream'},
            'access': {'0': 'not modelled', '1': 'natural barrier downstream', '2': 'inferred accessible',
                       '3': 'observed'},
            'missingLine': 'not modelled',
        },
        'groups': listed,
    }
    if not a.groups:
        with open(os.path.join(out, 'manifest.json'), 'w') as f:
            json.dump(manifest, f, indent=1, sort_keys=True)
            f.write('\n')
    total = sum(x['bytes'] for x in listed)
    print(f'{len(listed)} groups, {total / 1e6:.1f} MB')


if __name__ == '__main__':
    main()
