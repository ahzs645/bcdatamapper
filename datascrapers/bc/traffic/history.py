"""B.C. legacy traffic measurement points. Ignore the report's sum across sites."""

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import json
import re
import subprocess
from urllib.parse import quote
import xml.etree.ElementTree as ET

from sources import CACHE, get, local

ENDPOINT = "https://prdoas6.pub-apps.th.gov.bc.ca/tig-public/servlet/TIGReportGenerator?TMPIDS="


def batches():
    points = json.loads((CACHE / "history.json").read_text())["features"]
    ids = [
        p["properties"]["TMP_ID"]
        for p in sorted(points, key=lambda p: (not local(p), p["properties"]["TMP_ID"]))
    ]
    for i in range(0, len(ids), 12):
        yield ids[i : i + 12]


def download_batch(ids):
    directory = CACHE / "history"
    directory.mkdir(exist_ok=True)
    pdf = directory / (ids[0] + ".pdf")
    listing = pdf.with_suffix(".ids")
    if pdf.exists() and listing.exists() and listing.read_text() == ",".join(ids):
        return pdf
    data = get(ENDPOINT + quote(",".join(ids), safe=","))
    if not data.startswith(b"%PDF"):
        raise ValueError(f"No report for {ids}")
    pdf.with_suffix(".part").write_bytes(data)
    pdf.with_suffix(".part").replace(pdf)
    listing.write_text(",".join(ids))
    return pdf


def parse(pdf):
    # The report right-aligns cells. Text extraction without coordinates
    # collapses gaps and can move a count into an adjacent missing year.
    raw = subprocess.check_output(["pdftotext", "-q", "-bbox", pdf, "-"])
    for page in ET.fromstring(raw).findall(".//{*}page"):
        words = [
            (w.text, float(w.get("xMax")), float(w.get("yMin")))
            for w in page.findall(".//{*}word")
        ]
        if not words or words[0][0] != "TMP:":
            continue
        site = words[1][0]
        labels = ["Year", "AADT", "SADT", "AAWDT", "AAWET", "SADT/AADT", "30th", "50th"]
        positions = {t: y for t, x, y in words if x < 110 and t in labels and y < 230}
        years = {
            int(t): x
            for t, x, y in words
            if abs(y - positions["Year"]) < 3 and re.fullmatch(r"\d{4}", t)
        }
        if len(years) != 10 or len(positions) != 8:
            raise ValueError((site, years, positions))
        values = defaultdict(dict)
        for t, x, y in words:
            if x < 110 or not positions["AADT"] - 3 <= y <= positions["50th"] + 3:
                continue
            kind = min(labels, key=lambda m: abs(positions[m] - y))
            year = min(years, key=lambda yr: abs(years[yr] - x))
            if (
                abs(positions[kind] - y) > 3
                or abs(years[year] - x) > 12
                or kind in values[year]
            ):
                raise ValueError((site, t, x, y, kind, year))
            values[year][kind] = float(t) if kind == "SADT/AADT" else int(t)
        yield site, [
            (site, yr, *(v.get(k) for k in labels[1:]))
            for yr, v in sorted(values.items())
        ]


def report_rows(ids):
    pdf = CACHE / "history" / (ids[0] + ".pdf")
    if pdf.with_suffix(".ids").read_text() != ",".join(ids):
        raise ValueError("Refresh historical PDFs")
    result = dict(parse(pdf))
    if set(result) != set(ids):
        raise ValueError((pdf, set(ids) ^ set(result)))
    return result


def historical(db):
    with ThreadPoolExecutor(3) as pool:
        for data in pool.map(report_rows, batches()):
            for site, rows in data.items():
                db.execute(
                    "INSERT INTO sources VALUES(?,?,?)",
                    (
                        "history-" + site,
                        ENDPOINT + quote(site),
                        "Historical traffic measurement point " + site,
                    ),
                )
                db.executemany(
                    "INSERT INTO historical_volumes VALUES(?,?,?,?,?,?,?,?,?)", rows
                )
    # An earlier last reading exists only in the geographic index. Never
    # infer the other six metrics from that single annual observation.
    db.execute("""INSERT INTO historical_volumes(feature_id,year,annual)
        SELECT feature_id,last_year,annual FROM historical_counts
        WHERE last_year<1994 AND annual IS NOT NULL""")
    if db.execute("""SELECT 1 FROM historical_counts h LEFT JOIN historical_volumes v
        ON v.feature_id=h.feature_id AND v.year=h.last_year
        WHERE v.annual IS NOT h.annual OR v.year IS NULL LIMIT 1""").fetchone():
        raise ValueError("Last reported AADT differs from map index")
