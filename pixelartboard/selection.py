# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""Selection: a set of (x, y) plus the anchor for Shift-click ranges. Shape builders return plain sets."""
from __future__ import annotations

import math
from collections.abc import Iterable

from .image import Image, Point, same


def rect(a: Point, b: Point, width: int, height: int) -> set[Point]:
    """Every pixel in the rectangle with corners a and b (inclusive), clipped to the image."""
    x0, x1 = sorted((a[0], b[0]))
    y0, y1 = sorted((a[1], b[1]))
    x0, y0 = max(x0, 0), max(y0, 0)
    x1, y1 = min(x1, width - 1), min(y1, height - 1)
    return {(x, y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1)}


def flood(img: Image, start: Point) -> set[Point]:
    """Connected pixels (4-neighbour) of exactly the start pixel's colour."""
    if not img.inside(*start):
        return set()
    target = img.get(*start)
    seen = {start}
    stack = [start]
    while stack:
        x, y = stack.pop()
        for q in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if q not in seen and img.inside(*q) and same(img.get(*q), target):
                seen.add(q)
                stack.append(q)
    return seen


def colour_everywhere(img: Image, start: Point) -> set[Point]:
    if not img.inside(*start):
        return set()
    target = img.get(*start)
    return {(x, y) for y in range(img.height) for x in range(img.width) if same(img.get(x, y), target)}


def of_colour(img: Image, colour) -> set[Point]:
    return {(x, y) for y in range(img.height) for x in range(img.width) if same(img.get(x, y), colour)}


def lasso(points: list[Point], width: int, height: int) -> set[Point]:
    """Pixels whose centre lies inside the polygon (even-odd rule). Points are in pixel units, may be fractional.
    A lasso with no area (a click, a straight stroke there and back) selects the pixels along its path instead,
    whatever the number of points."""
    if not points:
        return set()
    area2 = sum(points[i][0] * points[(i + 1) % len(points)][1] - points[(i + 1) % len(points)][0] * points[i][1]
                for i in range(len(points)))
    if len(points) < 3 or abs(area2) < 1e-9:
        cells = [(int(x), int(y)) for x, y in points]
        path = {q for a, b in zip(cells, [*cells[1:], cells[-1]], strict=True) for q in line(a, b)}
        return {(x, y) for x, y in path if 0 <= x < width and 0 <= y < height}
    out = set()
    n = len(points)
    ys = [p[1] for p in points]
    for y in range(max(0, int(min(ys))), min(height, int(max(ys)) + 1)):
        cy = y + 0.5
        xs = []
        for i in range(n):
            (ax, ay), (bx, by) = points[i], points[(i + 1) % n]
            if (ay <= cy < by) or (by <= cy < ay):
                xs.append(ax + (cy - ay) * (bx - ax) / (by - ay))
        xs.sort()
        for j in range(0, len(xs) - 1, 2):
            # centre x + 0.5 within [xs[j], xs[j + 1]]
            for x in range(max(0, math.ceil(xs[j] - 0.5)), min(width, math.floor(xs[j + 1] - 0.5) + 1)):
                out.add((x, y))
    return out


def line(a: Point, b: Point) -> list[Point]:
    """Bresenham line from a to b inclusive (pencil drags fill the gaps between mouse events)."""
    (x0, y0), (x1, y1) = a, b
    dx, dy = abs(x1 - x0), -abs(y1 - y0)
    sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
    err = dx + dy
    pts = []
    while True:
        pts.append((x0, y0))
        if (x0, y0) == (x1, y1):
            return pts
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x0 += sx
        if e2 <= dx:
            err += dx
            y0 += sy


class Selection:
    def __init__(self):
        self.points: set[Point] = set()
        self.anchor: Point | None = None

    def __len__(self):
        return len(self.points)

    def __contains__(self, p):
        return p in self.points

    def snapshot(self):
        return (frozenset(self.points), self.anchor)

    def restore(self, snap):
        self.points, self.anchor = set(snap[0]), snap[1]

    def click(self, p: Point) -> None:
        self.points, self.anchor = {p}, p

    def shift_click(self, p: Point, width: int, height: int) -> None:
        """Range: the rectangle from the anchor to p is added (no anchor yet: acts as a click)."""
        if self.anchor is None:
            return self.click(p)
        self.points |= rect(self.anchor, p, width, height)

    def toggle(self, p: Point) -> None:
        self.points ^= {p}
        self.anchor = p

    def replace(self, pts: Iterable[Point], anchor: Point | None = None) -> None:
        self.points = set(pts)
        self.anchor = anchor

    def add(self, pts: Iterable[Point]) -> None:
        self.points |= set(pts)

    def subtract(self, pts: Iterable[Point]) -> None:
        self.points -= set(pts)

    def clear(self) -> None:
        self.points, self.anchor = set(), None
