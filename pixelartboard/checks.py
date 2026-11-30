# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""Sprite checks: the defect classes that otherwise get hand-fixed one frame at a time.

A hit is a hypothesis to look at, not an error. Classes:
  HOLE    an empty pixel with body on all 4 sides (a move left its old square empty)
  INK     a dark pixel inside a fill: its 4 neighbours are opaque, not dark and close in colour; with
          "ink_fill": "navy" all 4 must be navy-blue (black inside dark-blue clothing)
  STRAY   an opaque pixel with no opaque 4-neighbour
  EDGE    a light body pixel touching the outside (a missing border); noisy, off unless asked for
  FOREIGN a colour that should not appear in this frame (say, a badge that only shows from the front)

Row limits and FOREIGN colours come from the "checks" block of .pixelartboard.json (see README); without it every
row is checked and FOREIGN is off.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .image import Image, Point, parse_hex

CLASSES = ("HOLE", "INK", "STRAY", "EDGE", "FOREIGN")
N4 = ((1, 0), (-1, 0), (0, 1), (0, -1))
DEFAULTS: dict[str, Any] = {"hole_rows": None, "ink_rows": None, "edge_rows": None, "edge": False, "ink_spread": 60,
            "ink_fill": "similar",
            "foreign": [], "foreign_rows": None, "foreign_dirs": [],
            "foreign_min_navy": 0}


def dark(c) -> bool:
    return c[3] > 0 and c[0] + c[1] + c[2] < 30


def navy(c) -> bool:
    """The navy colour class: blue clearly above red."""
    return c[3] > 0 and c[2] > c[0] + 10 and c[2] > 40


def _in(rows, y) -> bool:
    return rows is None or rows[0] <= y <= rows[1]


def _whole(v) -> int | None:
    """A JSON whole number (60 or 60.0), else None: never a bool, a string, 2.9, Infinity or NaN."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    if isinstance(v, float) and not v.is_integer():  # also False for Infinity and NaN
        return None
    return int(v)


def config(raw: dict | None) -> dict:
    """Merge a project's "checks" block over the defaults. A value of the wrong type falls back to its default
    instead of being converted into something else (true is not row 1, the number 255 is not colour #225555)."""
    cfg = dict(DEFAULTS)
    if isinstance(raw, dict):
        for k in DEFAULTS:
            if k in raw:
                cfg[k] = raw[k]
    for k in ("hole_rows", "ink_rows", "edge_rows", "foreign_rows"):
        v = cfg[k]
        ends = [_whole(e) for e in v] if isinstance(v, (list, tuple)) and len(v) == 2 else None
        cfg[k] = tuple(sorted(ends)) if ends and None not in ends else None  # [62, 40] is rows 40 to 62
    for k in ("ink_spread", "foreign_min_navy"):
        n = _whole(cfg[k])
        cfg[k] = DEFAULTS[k] if n is None else n
    cfg["ink_fill"] = "navy" if cfg["ink_fill"] == "navy" else "similar"
    cfg["edge"] = cfg["edge"] is True
    lists = {k: cfg[k] if isinstance(cfg[k], list) else [] for k in ("foreign", "foreign_dirs")}
    cfg["foreign"] = {c[:3] for c in (parse_hex(h) for h in lists["foreign"] if isinstance(h, str)) if c}
    cfg["foreign_dirs"] = [d.lower() for d in lists["foreign_dirs"] if isinstance(d, str)]
    return cfg


def run(img: Image, cfg: dict | None = None, direction: str | None = None) -> dict[str, list[Point]]:
    """{class: [points]} for every class with hits. `cfg` comes from config(); `direction` is the frame's key
    ('w', 'sw', ...) that FOREIGN's foreign_dirs is matched against.

    Reads transparency straight from the alpha bytes and builds colour tuples only for the few pixels a rule needs,
    so a scan costs a few index operations per pixel."""
    cfg = cfg or config(None)
    w, h = img.width, img.height
    d = img.data
    A = bytes(d[3::4])
    get = img.get
    foreign = cfg["foreign"] if (not cfg["foreign_dirs"] or (direction or "") in cfg["foreign_dirs"]) else set()
    navy_mode, spread = cfg["ink_fill"] == "navy", cfg["ink_spread"]
    edge, min_navy = cfg["edge"], cfg["foreign_min_navy"]
    hits: dict[str, list[Point]] = {}

    def add(k, p):
        hits.setdefault(k, []).append(p)

    def neighbours(x, y):
        return [get(x + a, y + b) for a, b in N4 if 0 <= x + a < w and 0 <= y + b < h]

    for y in range(h):
        hole_row, ink_row = _in(cfg["hole_rows"], y), _in(cfg["ink_rows"], y)
        edge_row = edge and _in(cfg["edge_rows"], y)
        foreign_row = bool(foreign) and _in(cfg["foreign_rows"], y)
        r = y * w
        mid_y = 0 < y < h - 1
        for x in range(w):
            i = r + x
            inner = mid_y and 0 < x < w - 1
            body = ((x + 1 < w and A[i + 1] > 0) + (x > 0 and A[i - 1] > 0)
                    + (y + 1 < h and A[i + w] > 0) + (y > 0 and A[i - w] > 0))
            if not A[i]:
                if inner and body == 4 and hole_row:
                    add("HOLE", (x, y))
                continue
            j = i * 4
            is_dark = d[j] + d[j + 1] + d[j + 2] < 30
            if body == 0:
                add("STRAY", (x, y))
            elif is_dark and inner and ink_row:
                nb = neighbours(x, y)
                if all(navy(q) for q in nb) if navy_mode else _fill_around(nb, spread):
                    add("INK", (x, y))
            elif edge_row and not is_dark and (not inner or body < 4):
                add("EDGE", (x, y))  # touches the outside (a transparent neighbour or the image border)
            if foreign_row and (d[j], d[j + 1], d[j + 2]) in foreign and (
                    sum(1 for q in neighbours(x, y) if navy(q)) >= min_navy):
                add("FOREIGN", (x, y))
    return hits


def _fill_around(nb, spread) -> bool:
    if any(not q[3] or dark(q) for q in nb):
        return False
    for ch in range(3):
        vals = [q[ch] for q in nb]
        if max(vals) - min(vals) > spread:
            return False
    return True


def summary(hits: dict[str, list[Point]]) -> str:
    return "  ".join(f"{k} {len(hits[k])}" for k in CLASSES if hits.get(k)) or "no hits"


def all_points(hits: dict[str, Iterable[Point]]) -> set:
    return {p for pts in hits.values() for p in pts}


def counts(hits) -> list[tuple[str, int]]:
    return [(k, len(hits[k])) for k in CLASSES if hits.get(k)]
