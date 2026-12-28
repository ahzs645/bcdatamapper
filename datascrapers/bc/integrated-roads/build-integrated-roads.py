"""Builds an integrated roads layer for a box round Prince George by the CE integrated roads method
(bcgov/CE_integratedroads, formerly smnorris/roadintegrator; this is our own code following its README and SQL).

Sources, in priority order (rank 1 wins):
  1 DRA       WHSE_BASEMAPPING.DRA_DGTL_ROAD_ATLAS_MPAR_SP          Access Only    -> left out of the published build
  2 FTEN      WHSE_FOREST_TENURE.FTEN_ROAD_SECTION_LINES_SVW        Access Only    -> left out
  3 RESULTS   WHSE_FOREST_VEGETATION.RSLT_FOREST_COVER_INV_SVW      OGL-BC  road polygons -> centrelines
  4 ABR       As Built Roads                                         not on the DataBC WFS -> left out
  5 OGC_PRE06 WHSE_MINERAL_TENURE.OG_PETRLM_DEV_RDS_PRE06_PUB_SP    Access Only    -> left out
  6 OGC_SEG   WHSE_MINERAL_TENURE.OG_ROAD_SEGMENT_PERMIT_SP         OGL-BC
  7 OGC_ROW   WHSE_MINERAL_TENURE.OG_ROAD_AREA_PERMIT_SP            OGL-BC  right-of-way polygons -> centrelines

Rules (CE_integratedroads sql/load_difference.sql, preprocess_ften.sql):
  - Sources are loaded in rank order. A lower-ranked line that touches the 7 m buffer of the roads already loaded is
    cut by it; pieces of 7 m or less are dropped; a remaining piece's start or end within 7.01 m of a loaded road
    gets a new vertex at the nearest point on that road (snapped), and pieces of 5 m or less are dropped.
  - FTEN endpoints within 7 m of another FTEN road are snapped to it first (only when FTEN is included).
  - Polygon sources become centrelines (an approximate medial axis: Voronoi edges of the densified outline inside
    the polygon, short dangling spurs pruned); lines of 7 m or less are dropped.

Kept attributes: source, rank, the source's own id, and road class / surface / status where the source has them.
Never client, tenure holder, proponent or company names, nor any road name.

Usage:
  build-integrated-roads.py --cache DIR [--out DIR]                     published build (OGL-BC sources only)
  build-integrated-roads.py --cache DIR --all-sources --out SCRATCH     local test with every source; refuses to
                                                                        write inside the repository
Needs shapely, pyproj and bcdata (e.g. uv run --with shapely --with pyproj --with bcdata python -I ...).
"""
import argparse
import hashlib
import json
import os
import sys

import shapely
from pyproj import Transformer
from shapely import STRtree
from shapely.geometry import LineString, MultiLineString, Point, Polygon, box, mapping, shape
from shapely.ops import linemerge, nearest_points, unary_union

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
FORMAT = 1
NAME = 'prince-george'
BOX = (-123.3, 53.6, -122.2, 54.3)  # lon/lat
SNAP = 7.0

# rank, key, layer, query, id column, attribute columns {output: source}, geometry kind, licence, published
SOURCES = [
    (1, 'DRA', 'WHSE_BASEMAPPING.DRA_DGTL_ROAD_ATLAS_MPAR_SP', None, 'DIGITAL_ROAD_ATLAS_LINE_ID',
     {'road_class': 'ROAD_CLASS', 'surface': 'ROAD_SURFACE'}, 'line', 'Access Only', False),
    (2, 'FTEN', 'WHSE_FOREST_TENURE.FTEN_ROAD_SECTION_LINES_SVW', "LIFE_CYCLE_STATUS_CODE IN ('ACTIVE','RETIRED')",
     'OBJECTID', {'status': 'LIFE_CYCLE_STATUS_CODE', 'road_class': 'FILE_TYPE_DESCRIPTION'}, 'line', 'Access Only',
     False),
    (3, 'RESULTS', 'WHSE_FOREST_VEGETATION.RSLT_FOREST_COVER_INV_SVW',
     "STOCKING_STATUS_CODE IN ('NP','U') AND STOCKING_TYPE_CODE IN ('RD','UNN') AND "
     "SILV_POLYGON_NUMBER NOT IN ('landing','lnd') AND GEOMETRY_EXIST_IND = 'Y'",
     'FOREST_COVER_ID', {}, 'polygon', 'Open Government Licence - British Columbia', True),
    (5, 'OGC_PRE06', 'WHSE_MINERAL_TENURE.OG_PETRLM_DEV_RDS_PRE06_PUB_SP', None, 'OG_PETRLM_DEV_RD_PRE06_PUB_ID',
     {'road_class': 'PETRLM_DEVELOPMENT_ROAD_TYPE', 'status': 'PETRLM_DEVELOPMENT_ROAD_STATUS'}, 'line',
     'Access Only', False),
    (6, 'OGC_SEG', 'WHSE_MINERAL_TENURE.OG_ROAD_SEGMENT_PERMIT_SP', None, 'OG_ROAD_SEGMENT_PERMIT_ID',
     {'road_class': 'ROAD_TYPE_DESC', 'status': 'STATUS'}, 'line', 'Open Government Licence - British Columbia',
     True),
    (7, 'OGC_ROW', 'WHSE_MINERAL_TENURE.OG_ROAD_AREA_PERMIT_SP', None, 'OG_ROAD_AREA_PERMIT_ID',
     {'status': 'LAND_STAGE_DESC', 'surface': 'CONSTRUCTION_DESC'}, 'polygon',
     'Open Government Licence - British Columbia', True),
]
LEFT_OUT = {
    'DRA': 'Digital Road Atlas: Access Only on the BC Data Catalogue',
    'FTEN': 'Forest Tenure Road Section Lines: Access Only on the BC Data Catalogue',
    'ABR': 'As Built Roads (ABR_ROAD_SECTION_LINE): not offered on the DataBC WFS or the catalogue',
    'OGC_PRE06': 'Petroleum Development Roads Pre-2006 (Public Version): Access Only on the BC Data Catalogue',
}

TO_ALBERS = Transformer.from_crs('EPSG:4326', 'EPSG:3005', always_xy=True)
TO_LONLAT = Transformer.from_crs('EPSG:3005', 'EPSG:4326', always_xy=True)


def _xy(tr, coords):
    import numpy as np
    x, y = tr.transform(coords[:, 0], coords[:, 1])
    return np.c_[x, y]


def fetch(cache, layer, query, columns):
    """The layer's features in the box (EPSG:3005 GeoJSON), from the cache or DataBC WFS via bcdata."""
    os.makedirs(cache, exist_ok=True)
    path = os.path.join(cache, f'{layer}.json')
    if not os.path.exists(path):
        import bcdata
        data = bcdata.get_data(layer, query=query, bounds=list(BOX), bounds_crs='EPSG:4326', columns=columns)
        with open(path, 'w') as f:
            json.dump(data, f)
    with open(path) as f:
        return json.load(f)


def lines_of(g):
    if g.is_empty:
        return []
    if isinstance(g, LineString):
        return [g]
    if isinstance(g, MultiLineString):
        return list(g.geoms)
    if hasattr(g, 'geoms'):
        return [x for part in g.geoms for x in lines_of(part)]
    return []


def centrelines(poly):
    """Approximate medial axis of a road polygon."""
    poly = shapely.make_valid(poly).simplify(0.5, preserve_topology=True)
    out = []
    for part in getattr(poly, 'geoms', [poly]):
        if not isinstance(part, Polygon) or part.area < 1:
            continue
        width = 2 * part.area / part.length  # a strip of width W has area / perimeter ~ W / 2
        step = max(0.5, min(2.0, width / 4))
        pts = shapely.get_coordinates(shapely.segmentize(part.boundary, step))
        edges = shapely.get_parts(shapely.voronoi_polygons(shapely.multipoints(pts), only_edges=True,
                                                            extend_to=part))
        shapely.prepare(part)
        edges = edges[shapely.contains(part, edges)]
        if len(edges) == 0:
            continue
        lines = lines_of(linemerge(list(edges)))
        spur = max(SNAP, 1.5 * width)
        for _ in range(10):
            ends = {}
            for ln in lines:
                for p in (ln.coords[0], ln.coords[-1]):
                    ends[p] = ends.get(p, 0) + 1
            keep = [ln for ln in lines if not (ln.length < spur and (ends[ln.coords[0]] == 1 or ends[ln.coords[-1]] == 1))
                    or len(lines) == 1]
            if len(keep) == len(lines):
                break
            lines = lines_of(linemerge(keep)) if keep else []
        out += [ln.simplify(1.0) for ln in lines]
    return [ln for ln in out if ln.length > SNAP]


def snap_end(line, at_start, tree, geoms, limit):
    p = Point(line.coords[0] if at_start else line.coords[-1])
    i = tree.nearest(p)
    if i is None:
        return line
    d = geoms[i].distance(p)
    if d == 0 or d > limit:
        return line
    q = nearest_points(geoms[i], p)[0]
    coords = list(line.coords)
    return LineString([q.coords[0]] + coords if at_start else coords + [q.coords[0]])


def integrate(loaded, lines):
    """Adds lines (one source) to the loaded roads by the CE rules; returns the kept lines with their attributes."""
    if not loaded:
        return lines
    geoms = [g for g, _ in loaded]
    tree = STRtree(geoms)
    kept = []
    for g, attrs in lines:
        near = tree.query(g, predicate='dwithin', distance=SNAP + 1)
        if len(near) == 0:
            kept.append((g, attrs))
            continue
        higher = [geoms[i] for i in near]
        buff = unary_union([h.buffer(SNAP) for h in higher])
        if not g.intersects(buff):
            kept.append((g, attrs))
            continue
        local = STRtree(higher)
        for piece in lines_of(g.difference(buff)):
            if piece.length <= SNAP:
                continue
            piece = snap_end(piece, True, local, higher, SNAP + 0.01)
            piece = snap_end(piece, False, local, higher, SNAP + 0.01)
            if piece.length > 5:
                kept.append((piece, attrs))
    return kept


def snap_same_source(lines):
    """FTEN cleaning: an endpoint within 7 m of another line of the same source is extended to it."""
    geoms = [g for g, _ in lines]
    tree = STRtree(geoms)
    out = []
    for k, (g, attrs) in enumerate(lines):
        for at_start in (True, False):
            p = Point(g.coords[0] if at_start else g.coords[-1])
            best = None
            for i in tree.query(p, predicate='dwithin', distance=SNAP):
                if i == k:
                    continue
                d = geoms[i].distance(p)
                if 0 < d <= SNAP and (best is None or d < best[0]):
                    best = (d, i)
            if best:
                q = nearest_points(geoms[best[1]], p)[0].coords[0]
                g = LineString([q] + list(g.coords) if at_start else list(g.coords) + [q])
        out.append((g, attrs))
    return out


def source_lines(cache, src, clip):
    rank, key, layer, query, idcol, attrs, kind, _licence, _pub = src
    data = fetch(cache, layer, query, [idcol] + sorted(set(attrs.values())))
    feats = sorted(data['features'], key=lambda f: (str(f['properties'].get(idcol)), json.dumps(f['geometry'])))
    out, total_in = [], 0.0
    for f in feats:
        if not f.get('geometry'):
            continue
        g = shape(f['geometry'])
        if g.has_z:
            g = shapely.force_2d(g)
        g = shapely.make_valid(g).intersection(clip)
        props = f['properties']
        a = {'source': key, 'rank': rank, 'source_id': props.get(idcol)}
        a.update({k: props.get(v) for k, v in sorted(attrs.items())})
        if kind == 'polygon':
            parts = [x for x in centrelines(g)]
            total_in += g.area
        else:
            parts = [x for x in lines_of(g) if x.length > 0]
            total_in += sum(x.length for x in parts)
        out += [(x, a) for x in parts]
    if key == 'FTEN':
        out = snap_same_source(out)
    return out, len(feats), total_in


def round_line(g):
    lon, lat = TO_LONLAT.transform(*zip(*g.coords))
    coords = []
    for x, y in zip(lon, lat):
        c = [round(x, 6), round(y, 6)]
        if not coords or coords[-1] != c:
            coords.append(c)
    return coords


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cache', required=True, help='folder for the WFS downloads (outside the repo)')
    ap.add_argument('--out', default=os.path.join(HERE, 'output'))
    ap.add_argument('--all-sources', action='store_true', help='include the Access Only sources (local test only)')
    a = ap.parse_args()
    out_dir = os.path.abspath(a.out)
    if a.all_sources and (out_dir + os.sep).startswith(REPO + os.sep):
        sys.exit('--all-sources output holds Access Only data: write it outside the repository')

    clip = shapely.Polygon(_xy(TO_ALBERS, shapely.get_coordinates(shapely.segmentize(box(*BOX), 0.01))))
    loaded, stats = [], []
    for src in SOURCES:
        rank, key, layer, *_rest = src
        published = src[-1]
        if not (published or a.all_sources):
            continue
        lines, n, total_in = source_lines(a.cache, src, clip)
        before = sum(g.length for g, _ in lines)
        kept = integrate(loaded, lines)
        after = sum(g.length for g, _ in kept)
        loaded += kept
        stats.append({'rank': rank, 'source': key, 'layer': layer, 'licence': src[7], 'features': n,
                      'inputLines': len(lines), 'inputKm': round(before / 1000, 3),
                      'inputPolygonHa' if src[6] == 'polygon' else 'inputLineKm': round(total_in / (1e4 if src[6] == 'polygon' else 1e3), 3),
                      'keptLines': len(kept), 'keptKm': round(after / 1000, 3)})
        print(f'{rank} {key}: {n} features -> {len(lines)} lines {before / 1000:.1f} km -> kept {len(kept)} '
              f'lines {after / 1000:.1f} km', flush=True)

    features = []
    for g, attrs in loaded:
        coords = round_line(g)
        if len(coords) < 2:
            continue
        features.append({'type': 'Feature', 'properties': attrs, 'geometry': {'type': 'LineString', 'coordinates': coords}})
    features.sort(key=lambda f: (f['properties']['rank'], str(f['properties']['source_id']),
                                 f['geometry']['coordinates']))
    fc = {'type': 'FeatureCollection', 'features': features}
    data = json.dumps(fc, separators=(',', ':'), ensure_ascii=False).encode()
    vdir = os.path.join(out_dir, f'v{FORMAT}')
    os.makedirs(vdir, exist_ok=True)
    with open(os.path.join(vdir, f'{NAME}.geojson'), 'wb') as f:
        f.write(data)
    manifest = {
        'title': 'Integrated roads (CE integrated roads method), Prince George area',
        'format': FORMAT,
        'box': {'west': BOX[0], 'south': BOX[1], 'east': BOX[2], 'north': BOX[3]},
        'method': 'bcgov/CE_integratedroads rules (Apache-2.0), reimplemented: sources in priority order, '
                  'lower-priority parts within 7 m of a loaded road removed, remaining ends within 7.01 m snapped, '
                  'polygons to approximate centrelines',
        'methodUrl': 'https://github.com/bcgov/CE_integratedroads',
        'licence': 'Open Government Licence - British Columbia',
        'attribution': 'Contains information licensed under the Open Government Licence - British Columbia.',
        'crs': 'EPSG:4326 lon/lat, 6 decimals (processed in EPSG:3005)',
        'sources': stats,
        'leftOut': {} if a.all_sources else LEFT_OUT,
        'properties': {'source': 'source key (see sources)', 'rank': 'priority rank 1-7',
                       'source_id': "the source's own id", 'road_class': 'source road type, where it has one',
                       'surface': 'source surface / construction, where it has one',
                       'status': 'source status, where it has one'},
        'files': [{'file': f'{NAME}.geojson', 'features': len(features), 'bytes': len(data),
                   'sha256': hashlib.sha256(data).hexdigest()}],
    }
    if a.all_sources:
        manifest['licence'] = 'NOT PUBLISHABLE: includes Access Only sources'
    with open(os.path.join(vdir, 'manifest.json'), 'w') as f:
        json.dump(manifest, f, indent=1, sort_keys=True, ensure_ascii=False)
        f.write('\n')
    print(f'{len(features)} features, {len(data) / 1e6:.2f} MB')


if __name__ == '__main__':
    main()
