# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""The first, straightforward check scan, kept as the oracle the optimised checks.run must agree with."""

from pixelartboard import checks
from pixelartboard.image import Image, Point


def run_reference(img: Image, cfg: dict | None = None, direction: str | None = None) -> dict[str, list[Point]]:
    """{class: [points]} for every class with hits. `cfg` comes from config(); `direction` is the frame's key
    ('w', 'sw', ...) that FOREIGN's foreign_dirs is matched against."""
    cfg = cfg or checks.config(None)
    w, h = img.width, img.height
    get = img.get
    foreign = cfg["foreign"] if (not cfg["foreign_dirs"] or (direction or "") in cfg["foreign_dirs"]) else set()
    hits: dict[str, list[Point]] = {}

    def add(k, p):
        hits.setdefault(k, []).append(p)

    for y in range(h):
        for x in range(w):
            p = get(x, y)
            nb = [get(x + a, y + b) for a, b in checks.N4 if 0 <= x + a < w and 0 <= y + b < h]
            inner = len(nb) == 4
            body = sum(1 for q in nb if q[3])
            if not p[3]:
                if inner and body == 4 and checks._in(cfg["hole_rows"], y):
                    add("HOLE", (x, y))
                continue
            if body == 0:
                add("STRAY", (x, y))
            elif checks.dark(p) and inner and checks._in(cfg["ink_rows"], y) and (
                    all(checks.navy(q) for q in nb) if cfg["ink_fill"] == "navy"
                    else checks._fill_around(nb, cfg["ink_spread"])):
                add("INK", (x, y))
            elif cfg["edge"] and not checks.dark(p) and (not inner or body < 4) and checks._in(cfg["edge_rows"], y):
                add("EDGE", (x, y))  # touches the outside (a transparent neighbour or the image border)
            if foreign and p[:3] in foreign and checks._in(cfg["foreign_rows"], y) and (
                    sum(1 for q in nb if checks.navy(q)) >= cfg["foreign_min_navy"]):
                add("FOREIGN", (x, y))
    return hits
