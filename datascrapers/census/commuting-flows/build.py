"""Commuting flows between BC census subdivisions, 2021 Census of Population.

Statistics Canada table 98-10-0459-01, "Commuting flow from geography of residence to geography
of place of work by gender": employed labour force aged 15+ in private households with a usual
place of work, by census subdivision of residence and of work. The full table (all of Canada,
2.2 GB as CSV) is downloaded into tmp/ once; only rows of BC residents with a flow are kept.

Writes output/bc-csd-commuting-flows-2021.json:
  csds:  {csduid: [name, type]}               every CSD named as a residence or a workplace
  flows: [[residence csduid, work csduid, workers], ...]   workers > 0 (counts are rounded to 5)
  daCsd: {dauid: csduid}                      each 2021 DA's CSD, to look flows up from a DA

  python3 -I build.py [path to 98100459-eng.zip]
"""

import csv
import io
import json
import re
import sys
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TABLE = '98100459'
URL = f'https://www150.statcan.gc.ca/n1/tbl/csv/{TABLE}-eng.zip'
CROSSWALK = HERE.parent / 'output/bc_db_population_chsa_crosswalk.json'
OUT = HERE / 'output/bc-csd-commuting-flows-2021.json'
PLACE = re.compile(r'^(?P<name>.*) \((?P<type>[^()]+)\), (?P<province>[A-Za-z. ]+)$')


def table_zip():
    if len(sys.argv) > 1:
        return Path(sys.argv[1])
    path = HERE / 'tmp' / f'{TABLE}-eng.zip'
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        print(f'downloading {URL} (about 290 MB)')
        with urllib.request.urlopen(URL, timeout=600) as response, open(path.with_suffix('.part'), 'wb') as out:
            while chunk := response.read(1 << 20):
                out.write(chunk)
        path.with_suffix('.part').rename(path)
    return path


def members(archive):
    """Member id -> CSD UID, read from the metadata's residence dimension (dimension 1)."""
    text = archive.read(f'{TABLE}_MetaData.csv').decode('utf-8-sig')
    uid = {}
    for row in csv.reader(io.StringIO(text)):
        if len(row) > 3 and row[0] == '1' and row[2].startswith('['):
            uid[row[3]] = row[2].strip('[]')
    return uid


def main():
    with zipfile.ZipFile(table_zip()) as archive:
        uid = members(archive)
        csds, flows = {}, []
        with archive.open(f'{TABLE}.csv') as raw:
            reader = csv.reader(io.TextIOWrapper(raw, encoding='utf-8-sig'))
            header = next(reader)
            total = header.index('Gender (3):Total - Gender[1]')
            for row in reader:
                if len(row) <= total:
                    continue
                dguid = row[2]
                if not dguid.startswith('2021A000559') or row[total] in ('', '0'):
                    continue
                home = dguid[-7:]
                work = uid.get(row[4].split('.')[1])
                place = PLACE.match(row[3])
                if work is None or place is None:
                    sys.exit(f'cannot read place of work {row[3]!r} ({row[4]})')
                csds.setdefault(work, [place['name'], place['type']])
                flows.append([home, work, int(row[total])])
    # Residences are named without their type: a CSD seen only as a residence keeps its name alone.
    crosswalk = json.loads(CROSSWALK.read_text())
    crosswalk = crosswalk['records'] if isinstance(crosswalk, dict) else crosswalk
    da_csd, names = {}, {}
    for block in crosswalk:
        if block.get('daId') and block.get('csdId'):
            da_csd.setdefault(block['daId'], block['csdId'])
            names.setdefault(block['csdId'], [block.get('csdName'), block.get('csdType')])
    for home, _, _ in flows:
        csds.setdefault(home, names.get(home, [home, None]))
    flows.sort(key=lambda flow: (flow[0], -flow[2], flow[1]))
    out = {
        'source': {
            'name': 'Statistics Canada, 2021 Census of Population, table 98-10-0459-01: commuting flow from geography of residence to geography of place of work',
            'url': 'https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=9810045901',
            'licence': 'Statistics Canada Open Licence',
            'universe': 'Employed labour force aged 15+ in private households with a usual place of work; counts randomly rounded to multiples of 5',
            'note': 'BC residents only; a flow to a workplace outside BC keeps that workplace\'s CSD.',
        },
        'csds': {code: csds[code] for code in sorted(csds)},
        'flows': flows,
        'daCsd': {da: da_csd[da] for da in sorted(da_csd)},
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, separators=(',', ':')) + '\n')
    workers = sum(flow[2] for flow in flows)
    print(f'{len(flows)} flows from {len({f[0] for f in flows})} BC CSDs, {workers} workers, {len(csds)} CSDs, {len(da_csd)} DAs')
    print(f'wrote {OUT.relative_to(HERE)} ({OUT.stat().st_size // 1024} KB)')


if __name__ == '__main__':
    main()
