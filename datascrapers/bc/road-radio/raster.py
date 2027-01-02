"""Recover only connected, labelled colour patches. Raster edges are approximate."""

from pathlib import Path

import numpy as np
import pymupdf
from PIL import Image
from rasterio.features import shapes
from scipy import ndimage
from shapely.affinity import scale
from shapely.geometry import shape

RASTER = {2, 9, 10, 11, 12, 13, 14, 15, 18, 20, 21, 22}


def render(i, maps, work):
    photo = work / f"map-{i}.png"
    if not photo.exists():
        with pymupdf.open(maps / f"{i-1:02}.pdf") as doc:
            page = doc[0]
            zoom = 1500 / max(page.rect)
            page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False).save(photo)
    return np.asarray(Image.open(photo).convert("RGB"))


def patches(i, src, areas, maps, work):
    image = render(i, maps, work)
    h, w, _ = image.shape
    sx, sy = src["size"][0] / w, src["size"][1] / h
    palette = {}
    if i in (14, 15):
        codes = [4, 9, 10, 11, 12, 13, 15, 16, 17, 22, 23, 25, 29, 33] + (
            [34] if i == 15 else []
        )
        keys = sorted(
            (r[1], f)
            for _, _, f, _, r, *_ in src["marks"]
            if f != "-" and abs(r[0] - 2602.6) < 1
        )
        for (_, key), code in zip(keys, codes, strict=True):
            palette[tuple(bytes.fromhex(key))] = f"RR-{code:02}"
    else:
        for _, p in areas:
            x, y = round(p.x / sx), round(p.y / sy)
            patch = image[max(y - 14, 0) : y + 15, max(x - 14, 0) : x + 15].reshape(
                -1, 3
            )
            colors, counts = np.unique(
                patch[np.ptp(patch, axis=1) > 18], axis=0, return_counts=True
            )
            if len(colors) and max(counts) > 40:
                palette[tuple(colors[counts.argmax()])] = None
    # A colour can occur repeatedly on a sheet. Flood disconnected parts separately.
    used = np.zeros((h, w), bool)
    from scipy.spatial import cKDTree

    if not palette:
        return
    distance, index = cKDTree(list(palette)).query(image, distance_upper_bound=17)
    for k, code in enumerate(palette.values()):
        mask = index == k
        if i in (14, 15):
            mask[:, int(2570 / sx) :] = False
        if i == 10:
            mask[: int(0.52 * h), int(0.78 * w) :] = False
        mask = ndimage.binary_closing(mask, iterations=7)
        gaps, _ = ndimage.label(~mask)
        mask |= np.bincount(gaps.ravel())[gaps] < 800
        mask = ndimage.binary_opening(mask, iterations=3) & ~used
        used |= ndimage.binary_dilation(mask, iterations=2)
        for geo, val in shapes(mask.astype("uint8"), mask=mask):
            poly = shape(geo)
            if poly.area < 540:
                continue
            yield scale(poly, sx, sy, origin=(0, 0)), code
