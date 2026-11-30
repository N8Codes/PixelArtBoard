# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""Pure rendering helpers: composite RGBA over a background into PPM bytes Tk can load in one call, and turn a
selection into merged outline segments. No tkinter here."""
from __future__ import annotations

import re
from collections.abc import Iterable

from .image import Image, Point

RGB = tuple[int, int, int]
CHECKER: tuple[RGB, RGB] = ((0x3a, 0x3d, 0x42), (0x4a, 0x4e, 0x54))


_OPAQUE_RUNS = re.compile(rb"\xff+")
_PARTIAL = re.compile(rb"[\x01-\xfe]")
_BACK_ROWS: dict = {}


def _back_row(width: int, first: int, bg: RGB | None, checker: tuple[RGB, RGB]) -> bytes:
    """The background behind one row: solid bg, or the checker starting with colour `first` (0/1). Cached."""
    key = (width, first, bg, checker)
    row = _BACK_ROWS.get(key)
    if row is None:
        if bg is not None:
            row = bytes(bg) * width
        else:
            a, b = bytes(checker[first]), bytes(checker[1 - first])
            row = ((a + b) * (width // 2 + 1))[:width * 3]
        if len(_BACK_ROWS) > 64:
            _BACK_ROWS.clear()
        _BACK_ROWS[key] = row
    return row


def composite_ppm(img: Image, box: tuple[int, int, int, int], bg: RGB | None = None,
                  checker: tuple[RGB, RGB] = CHECKER, scale: int = 1) -> bytes:
    """PPM (P6) of img[x0:x1, y0:y1] at `scale` px per pixel. Transparent shows `bg`, or a checker of one square per
    sprite pixel when bg is None (so an empty square reads as one empty square at any zoom).
    Runs of opaque and empty pixels are copied as slices; only partially transparent pixels are blended in Python."""
    x0, y0, x1, y1 = box
    w = max(0, x1 - x0)
    h = max(0, y1 - y0)
    d, iw = img.data, img.width
    rows = []
    for y in range(y0, y1):
        px = d[(y * iw + x0) * 4:(y * iw + x1) * 4]
        alpha = px[3::4]
        rgb = bytearray(w * 3)
        rgb[0::3], rgb[1::3], rgb[2::3] = px[0::4], px[1::4], px[2::4]
        if alpha.count(255) != w:
            back = _back_row(w, (x0 + y) & 1, bg, checker)
            out = bytearray(back)
            for m in _OPAQUE_RUNS.finditer(alpha):
                s, e = m.start() * 3, m.end() * 3
                out[s:e] = rgb[s:e]
            for m in _PARTIAL.finditer(alpha):
                i = m.start()
                a = alpha[i]
                for k in range(3):
                    out[i * 3 + k] = (rgb[i * 3 + k] * a + back[i * 3 + k] * (255 - a)) // 255
            rgb = out
        if scale > 1:
            rgb = bytearray(b"".join(bytes(rgb[i:i + 3]) * scale for i in range(0, len(rgb), 3)))
            rows.append(bytes(rgb) * scale)
        else:
            rows.append(bytes(rgb))
    return b"P6\n%d %d\n255\n" % (w * scale, h * scale) + b"".join(rows)


def ghost_image(img: Image, ghost: Image, mode: str, strength: float = 0.4) -> Image:
    """Onion skin. 'under': the ghost shows faintly where img is transparent (a standing pose under an attack pose).
    'over': the ghost is blended over everything. Sizes may differ; the ghost is anchored top-left."""
    out = img.copy()
    k = int(strength * 255)
    for y in range(min(img.height, ghost.height)):
        for x in range(min(img.width, ghost.width)):
            g = ghost.get(x, y)
            if not g[3]:
                continue
            p = img.get(x, y)
            if mode == "under":
                if p[3] == 0:
                    out.set(x, y, (g[0], g[1], g[2], k))
            elif p[3]:
                r, gg, b = ((p[c] * (255 - k) + g[c] * k) // 255 for c in range(3))
                out.set(x, y, (r, gg, b, 255))
            else:
                out.set(x, y, (g[0], g[1], g[2], k))
    return out


def outline(points: Iterable[Point]) -> list[tuple[int, int, int, int]]:
    """Boundary of a pixel set as merged segments (x0, y0, x1, y1) in pixel-corner coordinates."""
    pts: set[Point] = set(points)
    horiz: dict[int, list[int]] = {}  # y -> xs where an edge runs along the top of (x, y)
    vert: dict[int, list[int]] = {}
    for x, y in pts:
        if (x, y - 1) not in pts:
            horiz.setdefault(y, []).append(x)
        if (x, y + 1) not in pts:
            horiz.setdefault(y + 1, []).append(x)
        if (x - 1, y) not in pts:
            vert.setdefault(x, []).append(y)
        if (x + 1, y) not in pts:
            vert.setdefault(x + 1, []).append(y)
    segs = []
    for y, xs in horiz.items():
        for a, b in _runs(xs):
            segs.append((a, y, b + 1, y))
    for x, ys in vert.items():
        for a, b in _runs(ys):
            segs.append((x, a, x, b + 1))
    return segs


def _runs(vals: list[int]):
    vals = sorted(set(vals))
    start = prev = vals[0]
    for v in vals[1:]:
        if v != prev + 1:
            yield start, prev
            start = v
        prev = v
    yield start, prev
