"""Checks the integrated roads output against its cached WFS downloads.

- the manifest's size and hash, the properties (no names), every line inside the box;
- every feature's source_id is in its source, and the line lies on that source feature (within 1.5 m of the source
  line, or inside the source polygon + 1.5 m), apart from snap connectors at its ends (one 7.01 m connector an end,
  two for FTEN, whose ends are first snapped to other FTEN roads);
- no lower-ranked line comes within 6.9 m of a higher-ranked one except at its ends (its first and last 7.1 m,
  where a snap connector can be);
- length per source: input (before integration) and kept, as in the manifest.

Usage: validate-integrated-roads.py --cache DIR [--out DIR]   (needs shapely, pyproj)
"""
import argparse
import hashlib
import importlib.util
import json
import os
import sys

import shapely
from shapely import STRtree
from shapely.geometry import LineString, shape
from shapely.ops import substring, unary_union

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('build', os.path.join(HERE, 'build-integrated-roads.py'))
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)
ALLOWED = {'source', 'rank', 'source_id', 'road_class', 'surface', 'status'}
END = 7.1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cache', required=True)
    ap.add_argument('--out', default=os.path.join(HERE, 'output'))
    a = ap.parse_args()
    vdir = os.path.join(a.out, f'v{build.FORMAT}')
    manifest = json.load(open(os.path.join(vdir, 'manifest.json')))
    entry = manifest['files'][0]
    data = open(os.path.join(vdir, entry['file']), 'rb').read()
    assert len(data) == entry['bytes'] and hashlib.sha256(data).hexdigest() == entry['sha256'], 'manifest hash'
    fc = json.loads(data)
    clip = shapely.Polygon(build._xy(build.TO_ALBERS, shapely.get_coordinates(
        shapely.segmentize(shapely.box(*build.BOX), 0.01)))).buffer(1)

    by_key = {s[1]: s for s in build.SOURCES}
    src_geoms = {}
    for st in manifest['sources']:
        rank, key, layer, query, idcol, attrs, kind, *_ = by_key[st['source']]
        feats = build.fetch(a.cache, layer, query, None)['features']
        geoms = {}
        for f in feats:
            if f.get('geometry'):
                g = shapely.force_2d(shapely.make_valid(shape(f['geometry'])))
                k = f['properties'].get(idcol)
                geoms[k] = unary_union([geoms[k], g]) if k in geoms else g
        src_geoms[key] = geoms

    lines = []
    problems = {'properties': 0, 'outside_box': 0, 'unknown_id': 0, 'off_source': 0, 'near_higher': 0}
    for f in fc['features']:
        p = f['properties']
        if set(p) - ALLOWED:
            problems['properties'] += 1
        g = LineString(build._xy(build.TO_ALBERS, shapely.get_coordinates(shape(f['geometry']))))
        if not clip.contains(g):
            problems['outside_box'] += 1
        sg = src_geoms[p['source']].get(p['source_id'])
        if sg is None:
            problems['unknown_id'] += 1
        else:
            end = 2 * END if p['source'] == 'FTEN' else END
            core = substring(g, end, g.length - end) if g.length > 2 * end else None
            if core is not None and not core.is_empty and core.difference(sg.buffer(1.5)).length > 0.05:
                problems['off_source'] += 1
        lines.append((p['rank'], p['source'], g))

    tree = STRtree([g for _, _, g in lines])
    checked = 0
    for i, (rank, key, g) in enumerate(lines):
        if g.length <= 2 * END:
            continue
        core = substring(g, END, g.length - END)
        higher = [lines[j][2] for j in tree.query(core, predicate='dwithin', distance=6.9) if lines[j][0] < rank]
        checked += 1
        if higher and core.distance(unary_union(higher)) < 6.9:
            problems['near_higher'] += 1

    kept = {}
    for rank, key, g in lines:
        kept[key] = kept.get(key, 0) + g.length
    print('source   input km   kept km (manifest)   kept km (read back)')
    for st in manifest['sources']:
        print(f"{st['source']:9} {st['inputKm']:9.1f} {st['keptKm']:9.1f} {kept.get(st['source'], 0) / 1000:20.1f}")
    print(f'{len(lines)} lines; {checked} line cores (ends excluded) checked against higher-ranked lines; problems: {problems}')
    if any(problems.values()):
        sys.exit(1)


if __name__ == '__main__':
    main()
