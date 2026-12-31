"""Isolate unverified digit strings on selected scanned table pages."""

import io
import os
import re
import subprocess
from zipfile import ZipFile

from PIL import Image, ImageChops, ImageFilter, ImageOps

from sources import CACHE

# Skip drawings, chart pages and correspondence. The first scan is inverted.
PAGES = {
    1510: [i for i in range(1, 21) if i not in (5, 13)],
    492: [1],
    493: [1, 2, 3, 4],
    759: [2, 3],
    782: list(range(1, 7)),
    973: [1, 5, 6],
}


def tokens(data, page, rotate):
    pgm = subprocess.check_output(
        ["pdftoppm", "-f", str(page), "-singlefile", "-scale-to", "2400", "-gray", "-"],
        input=data,
        timeout=45,
    )
    image = Image.open(io.BytesIO(pgm))
    if rotate:
        image = image.transpose(Image.Transpose.ROTATE_180)
    # Suppress long straight grid lines before recognizing text.
    ink = ImageOps.invert(image).point(lambda p: 255 if p > 94 else 0)
    rules = Image.new("L", image.size)
    for stride in ((32, 0), (0, 32)):
        lines = ImageChops.darker(ink, ImageChops.offset(ink, *stride))
        for fraction in (2, 4, 8, 16, 32):
            step = tuple(i // fraction for i in stride)
            lines = ImageChops.darker(lines, ImageChops.offset(lines, *step))
        rules = ImageChops.lighter(
            rules, ImageChops.offset(lines, *[-v for v in stride])
        )
    clean = ImageChops.lighter(image, rules.filter(ImageFilter.MaxFilter(3)))
    buf = io.BytesIO()
    clean.save(buf, format="PNG")
    result = subprocess.check_output(
        ["tesseract", "stdin", "stdout", "-l", "eng", "--psm", "6", "tsv"],
        input=buf.getvalue(),
        env={**os.environ, "OMP_THREAD_LIMIT": "1"},
        timeout=90,
    )
    for row in result.decode().splitlines():
        fields = row.split("\t")
        if len(fields) != 12 or fields[0] != "5":
            continue
        value = fields[11].strip("|[]")
        if float(fields[10]) < 55 or not re.fullmatch(
            r"\d{1,6}(?:[.:,]\d{1,3})?%?", value
        ):
            continue
        yield (*image.size, *map(int, fields[6:10]), round(float(fields[10]), 1), value)


def read_scan(db, sid):
    n = 0
    with ZipFile(CACHE / f"{sid}.zip") as archive:
        for name in archive.namelist():
            data = archive.read(name)
            if not data.startswith(b"%PDF"):
                continue
            for page in PAGES[sid]:
                rotate = sid == 1510
                for entry in tokens(data, page, rotate):
                    db.execute(
                        "INSERT INTO scan_tokens VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                        (str(sid), name, page, 180 if rotate else 0, *entry),
                    )
                    n += 1
    return n
