"""Original traffic sources. All downloads are cached outside the deployed directory."""

import json
import re
import subprocess
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "cache"
STATION = "P-42-1NS"
BASE = "https://tradas.th.gov.bc.ca/"
TRADAS = BASE + "tradas.asp?loc=" + STATION
DOWNLOAD = "https://prdoas6.pub-apps.th.gov.bc.ca/tsg/jsp/main/DownloadData?submitbottom=Download&tsgCheckBox.1="
CITY = "https://www.princegeorge.ca/sites/default/files/"
STUDY = (
    CITY
    + "2023-02/Prince%20George%20Golf%20and%20Curling%20Club%20Land%20Traffic%20Study.pdf"
)
DOWNTOWN = CITY + "2023-01/dtn_trans_report.pdf"
LAYERS = {
    "roads": "tig:TIG_UTV_SEGMENT_EXT",
    "stations": "tig:TIG_TMS_GEOMETRY_EXT_V",
    "surveys": "tsg:TSG_ARCIMS_SURVEY_V_SQLVIEW",
    "history": "tig:TIG_TMP_GEOM_EXT_V",
}
WFS = "https://maps.th.gov.bc.ca/geoV05/ows?service=WFS&version=1.0.0&request=GetFeature&typeName={}&outputFormat=application/json&srsName=EPSG:4326"


def local(feature):
    x, y = feature["geometry"]["coordinates"][:2]
    return -123.03 <= x <= -122.47 and 53.75 <= y <= 54.08


def get(url, data=None):
    time.sleep(0.25)
    return subprocess.check_output(
        ["curl", "-fsSL", "--max-time", "70", "--retry", "2", url]
        + (["--data", data] if data else [])
    )


def download(key):
    path = CACHE / key
    if path.exists():
        return
    if key.endswith(".zip"):
        url = DOWNLOAD + path.stem
    elif key.endswith(".json"):
        url = WFS.format(LAYERS[path.stem])
    elif key.endswith(".pdf"):
        if path.stem.isdigit():
            url = station_url(path.stem)
        else:
            url = {"golf.pdf": STUDY, "downtown.pdf": DOWNTOWN}[key]
    else:
        kind, year, month = path.stem.split("-")
        page = get(
            TRADAS, f"loc={STATION}&stype={kind}&syear={year}&smon={month}&sday=0"
        )
        matches = re.findall(r'href="(reports/[^"]+\.csv)"', page.decode("latin1"))
        if len(matches) != 1:
            raise ValueError(f"{key}: expected one report, found {matches}")
        url = BASE + matches[0].replace(" ", "%20")
    tmp = path.with_suffix(".part")
    data = get(url)
    tmp.write_bytes(data)
    if key.endswith(".zip") and not zipfile.is_zipfile(tmp):
        raise ValueError(f"Expected ZIP: {url}")
    if key.endswith(".csv"):
        if STATION.encode() not in data:
            raise ValueError(f"Wrong station: {url}")
        path.with_suffix(".url").write_text(url)
    if key.endswith(".json") and not json.loads(data)["features"]:
        raise ValueError(url)
    tmp.replace(path)
    print(key, len(data), flush=True)


def survey_points(*, province=False):
    return [
        p
        for p in json.loads((CACHE / "surveys.json").read_text())["features"]
        if province or local(p)
    ]


def station_url(pid):
    return (
        "https://prdoas6.pub-apps.th.gov.bc.ca/tig-public/Report.do?pdbSiteId="
        + str(pid)
    )


def stations():
    return {
        f["properties"]["PDB_SITE_ID"]: f["properties"]["SITE_CODE"]
        for f in json.loads((CACHE / "stations.json").read_text())["features"]
        if local(f) and f["properties"]["PDB_SITE_ID"]
    }


def reports():
    for year in range(2019, 2026):
        for kind in ("AV04", "AS01", "AL01"):
            yield f"{kind}-{year}-0.csv"
    for year, months in ((2025, range(1, 13)), (2026, (1, 2, 3, 4, 5, 6, 8, 9))):
        for month in months:
            yield f"MV03-{year}-{month}.csv"


if __name__ == "__main__":
    CACHE.mkdir(exist_ok=True)
    for layer in LAYERS:
        download(layer + ".json")
    files = [
        str(p["properties"]["SURVEY_ID"]) + ".zip" for p in survey_points(province=True)
    ]
    files += [
        "golf.pdf",
        "downtown.pdf",
        *reports(),
        *[str(i) + ".pdf" for i in stations()],
    ]
    from history import batches, download_batch

    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs = [pool.submit(download, key) for key in files]
        jobs += [pool.submit(download_batch, ids) for ids in batches()]
        errors = [str(job.exception()) for job in jobs if job.exception()]
        if errors:
            raise SystemExit("\n".join(errors))
