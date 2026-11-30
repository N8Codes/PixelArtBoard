# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""Edit operations. Each returns a Diff {(x, y): (before, after)} that is already applied, plus log records.

Records are what the text edit log is written from, one per pixel:
    {"op": "set", "x": 35, "y": 49, "rgba": (0, 0, 0, 255)}        "35, 49 to #000000"  (alpha 0: "remove")
    {"op": "move", "x": 33, "y": 45, "dir": "east", "fill": None}   "33, 45 move east one"
fill is None (the square fills from the pixel behind it), "empty", or a colour.
"""
from __future__ import annotations

from collections.abc import Iterable

from .image import CLEAR, RGBA, Image, Point, same

Diff = dict[Point, tuple[RGBA, RGBA]]
Fill = str | RGBA | None
DIRS = {"north": (0, -1), "south": (0, 1), "east": (1, 0), "west": (-1, 0)}
DIR_OF = {v: k for k, v in DIRS.items()}


def apply(img: Image, diff: Diff, forward: bool = True) -> None:
    """Forward writes each pixel's new colour as the edit did. Backward (undo) puts back the exact bytes that were
    there, a hidden colour under a fully transparent pixel included: undo restores the file as it was."""
    if forward:
        for (x, y), (_before, after) in diff.items():
            img.set(x, y, after)
        return
    data, w = img.data, img.width
    for (x, y), (before, _after) in diff.items():
        i = (y * w + x) * 4
        data[i:i + 4] = bytes(before)


def merge(first: Diff, second: Diff) -> Diff:
    """first then second as one diff (keeps first's 'before', second's 'after', drops no-ops)."""
    out = dict(first)
    for p, (b, a) in second.items():
        out[p] = (out[p][0], a) if p in out else (b, a)
    return {p: ba for p, ba in out.items() if not same(*ba)}


def paint(img: Image, pts: Iterable[Point], colour: RGBA) -> tuple[Diff, list[dict]]:
    """Set every point to colour (CLEAR removes). Unchanged pixels are skipped."""
    diff, recs = {}, []
    for p in sorted(set(pts), key=lambda q: (q[1], q[0])):
        if not img.inside(*p):
            continue
        before = img.get(*p)
        if same(before, colour):
            continue
        diff[p] = (before, colour)
        img.set(p[0], p[1], colour)
        recs.append({"op": "set", "x": p[0], "y": p[1], "rgba": colour})
    return diff, recs


def move(img: Image, pts: Iterable[Point], direction: str, fill: Fill = None) -> tuple[Diff, list[dict], set[Point]]:
    """Move the pixels one square as a group. Vacated squares take the pixel behind (fill None), stay transparent
    ("empty") or take a given colour. Returns (diff, records, the moved selection)."""
    dx, dy = DIRS[direction]
    src = {p for p in pts if img.inside(*p)}
    old = img.copy()
    shifted = {(x + dx, y + dy) for x, y in src}
    after: dict[Point, RGBA] = {}
    for x, y in src:
        q = (x + dx, y + dy)
        if img.inside(*q):
            after[q] = old.get(x, y)
    for v in src - shifted:
        if fill is None:
            b = (v[0] - dx, v[1] - dy)
            after[v] = old.get(*b) if old.inside(*b) else CLEAR
        elif isinstance(fill, str):  # "empty"
            after[v] = CLEAR
        else:
            after[v] = fill
    diff = {}
    for p, c in after.items():
        before = old.get(*p)
        if not same(before, c):
            diff[p] = (before, c)
            img.set(p[0], p[1], c)
    # leading edge first, so replaying the lines one pixel at a time gives the same result as the group move
    recs = [{"op": "move", "x": x, "y": y, "dir": direction, "fill": fill}
            for x, y in sorted(src, key=lambda p: (-(p[0] * dx + p[1] * dy), p[1], p[0]))]
    return diff, recs, {q for q in shifted if img.inside(*q)}


def replay(img: Image, records: Iterable[dict]) -> Diff:
    """Apply records in order (the edit log's meaning) and return the net diff."""
    total: Diff = {}
    for r in records:
        if r["op"] == "set":
            d, _ = paint(img, [(r["x"], r["y"])], r["rgba"])
        else:
            d, _, _ = move(img, [(r["x"], r["y"])], r["dir"], r.get("fill"))
        total = merge(total, d)
    return total


def compact(records: list[dict]) -> list[dict]:
    """Drop a 'set' that a later 'set' on the same pixel overrides, when no move lies between them."""
    out: list[dict] = []
    segment: dict[Point, int] = {}
    for r in records:
        if r["op"] == "move":
            segment = {}
            out.append(r)
            continue
        p = (r["x"], r["y"])
        if p in segment:
            out[segment[p]] = None  # type: ignore[call-overload]
        segment[p] = len(out)
        out.append(r)
    return [r for r in out if r is not None]


def count_colour(img: Image, colour: RGBA) -> int:
    """Pixels of `colour`, every fully transparent pixel counting as transparent (as replace_colour sees them)."""
    return sum(1 for y in range(img.height) for x in range(img.width) if same(img.get(x, y), colour))


def replace_colour(img: Image, old: RGBA, new: RGBA) -> tuple[Diff, list[dict]]:
    pts = [(x, y) for y in range(img.height) for x in range(img.width) if same(img.get(x, y), old)]
    return paint(img, pts, new)


def pick(img: Image, p: Point) -> RGBA | None:
    return img.get(*p) if img.inside(*p) else None
