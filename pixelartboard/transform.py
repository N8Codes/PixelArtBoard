# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""Whole-selection edits: copy/paste, drag-move, flip, bucket fill, canvas size.

Like ops, each edit applies itself and returns (diff, records, new selection). Its log records are plain per-pixel
"set" lines, so every export format replays it exactly.
"""
from __future__ import annotations

from collections.abc import Iterable

from . import selection
from .image import CLEAR, RGBA, Image, Point, same
from .ops import Diff


class Clip:
    """Copied pixels, remembered with the position they came from, so a paste in another frame lands in the same
    place (the usual way to carry a fix from one frame to the next)."""

    __slots__ = ("origin", "pixels")

    def __init__(self, pixels: dict[Point, RGBA], origin: Point):
        self.pixels, self.origin = pixels, origin  # pixels keyed by offset from origin

    def __len__(self):
        return len(self.pixels)


def _write(img: Image, after: dict[Point, RGBA]) -> Diff:
    diff: Diff = {}
    for p, c in after.items():
        if img.inside(*p):
            before = img.get(*p)
            if not same(before, c):
                diff[p] = (before, c)
                img.set(p[0], p[1], c)
    return diff


def set_records(diff: Diff) -> list[dict]:
    return [{"op": "set", "x": x, "y": y, "rgba": a}
            for (x, y), (_b, a) in sorted(diff.items(), key=lambda kv: (kv[0][1], kv[0][0]))]


def bbox(pts: Iterable[Point]) -> tuple[int, int, int, int] | None:
    pts = list(pts)
    if not pts:
        return None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def copy(img: Image, pts: Iterable[Point]) -> Clip | None:
    """The selected pixels, transparent ones included (a paste reproduces the holes too)."""
    pts = [p for p in pts if img.inside(*p)]
    box = bbox(pts)
    if box is None:
        return None
    ox, oy = box[0], box[1]
    return Clip({(x - ox, y - oy): img.get(x, y) for x, y in pts}, (ox, oy))


def paste(img: Image, clip: Clip, at: Point | None = None) -> tuple[Diff, list[dict], set[Point]]:
    """Write the clip with its top-left at `at` (default: where it was copied from). Clipped to the image."""
    ox, oy = at if at is not None else clip.origin
    placed = {(ox + dx, oy + dy): c for (dx, dy), c in clip.pixels.items()}
    diff = _write(img, placed)
    return diff, set_records(diff), {p for p in placed if img.inside(*p)}


def shift(img: Image, pts: Iterable[Point], dx: int, dy: int,
          keep: bool = False) -> tuple[Diff, list[dict], set[Point]]:
    """Drag-move the selected pixels by (dx, dy). The squares left behind become transparent, or stay as they were
    with keep=True (a duplicate). Pixels moved off the image are dropped."""
    src = {p: img.get(*p) for p in pts if img.inside(*p)}
    after: dict[Point, RGBA] = {} if keep else {p: CLEAR for p in src}
    for (x, y), c in src.items():
        after[(x + dx, y + dy)] = c
    diff = _write(img, after)
    return diff, set_records(diff), {(x + dx, y + dy) for x, y in src if img.inside(x + dx, y + dy)}


def flip(img: Image, pts: Iterable[Point], horizontal: bool) -> tuple[Diff, list[dict], set[Point]]:
    """Mirror the selected pixels inside their bounding box (an empty selection means the whole image)."""
    pts = {p for p in pts if img.inside(*p)} or {(x, y) for y in range(img.height) for x in range(img.width)}
    box = bbox(pts)
    assert box is not None  # pts is never empty: an empty selection became the whole image
    x0, y0, x1, y1 = box
    mirror = (lambda p: (x0 + x1 - p[0], p[1])) if horizontal else (lambda p: (p[0], y0 + y1 - p[1]))
    src = {p: img.get(*p) for p in pts}
    after = {p: CLEAR for p in pts}
    for p, c in src.items():
        after[mirror(p)] = c
    diff = _write(img, after)
    return diff, set_records(diff), {mirror(p) for p in pts}


def bucket(img: Image, p: Point, colour: RGBA, everywhere: bool = False) -> tuple[Diff, list[dict]]:
    """Fill the connected same-colour region at p (or that colour everywhere)."""
    if not img.inside(*p):
        return {}, []
    region = selection.colour_everywhere(img, p) if everywhere else selection.flood(img, p)
    diff = _write(img, {q: colour for q in region})
    return diff, set_records(diff)


ANCHORS = {"nw": (0, 0), "n": (1, 0), "ne": (2, 0), "w": (0, 1), "c": (1, 1), "e": (2, 1),
           "sw": (0, 2), "s": (1, 2), "se": (2, 2)}


def _half_toward_zero(n: int) -> int:
    return n // 2 if n >= 0 else -(-n // 2)


def resized(img: Image, width: int, height: int, anchor: str = "c") -> Image:
    """A new canvas of width x height holding img placed by anchor ('nw', 'c', 'se', ...): growing adds transparent
    space, shrinking crops. With 'c' an odd difference is taken on the right/bottom both ways (the extra column is
    added there when growing and cropped there when shrinking), so growing and then shrinking back gives img."""
    if width < 1 or height < 1:
        raise ValueError("canvas size must be at least 1 x 1")
    ax, ay = ANCHORS[anchor]
    ox = _half_toward_zero((width - img.width) * ax)
    oy = _half_toward_zero((height - img.height) * ay)
    out = Image(width, height)
    for y in range(img.height):
        ty = y + oy
        if 0 <= ty < height:
            sx0, sx1 = max(0, -ox), min(img.width, width - ox)
            if sx1 > sx0:
                src = img.data[(y * img.width + sx0) * 4:(y * img.width + sx1) * 4]
                dst = (ty * width + sx0 + ox) * 4
                out.data[dst:dst + len(src)] = src
    return out
