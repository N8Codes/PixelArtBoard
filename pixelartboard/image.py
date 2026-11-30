# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""RGBA pixel buffer and colour helpers. Colours are (r, g, b, a) tuples; any a == 0 counts as transparent."""
from __future__ import annotations

from collections import Counter

RGBA = tuple[int, int, int, int]
Point = tuple[int, int]
CLEAR: RGBA = (0, 0, 0, 0)
Buffer = bytes | bytearray  # pixel data arrives as either


def same(a: RGBA, b: RGBA) -> bool:
    """Equal colours; every fully transparent pixel is the same 'colour'."""
    return a == b or (a[3] == 0 and b[3] == 0)


def to_hex(c: RGBA) -> str:
    """'rrggbb' for opaque colours, 'rrggbbaa' otherwise (no '#')."""
    s = "{:02x}{:02x}{:02x}".format(*c[:3])
    return s if c[3] == 255 else s + f"{c[3]:02x}"


def parse_hex(text: str) -> RGBA | None:
    """Accept '#rgb', 'rgb', 'rrggbb' or 'rrggbbaa' (with or without '#'). None when it is not a colour."""
    t = text.strip().lstrip("#").lower()
    if len(t) == 3:
        t = "".join(ch * 2 for ch in t)
    if len(t) not in (6, 8) or any(ch not in "0123456789abcdef" for ch in t):
        return None
    vals = [int(t[i:i + 2], 16) for i in range(0, len(t), 2)]
    return (vals[0], vals[1], vals[2], vals[3] if len(vals) == 4 else 255)


class Image:
    __slots__ = ("data", "height", "width")

    def __init__(self, width: int, height: int, data: Buffer | None = None):
        self.width, self.height = width, height
        self.data = bytearray(data) if data is not None else bytearray(width * height * 4)
        if len(self.data) != width * height * 4:
            raise ValueError("pixel buffer does not match width x height x 4")

    def inside(self, x: int, y: int) -> bool:
        return 0 <= x < self.width and 0 <= y < self.height

    def get(self, x: int, y: int) -> RGBA:
        i = (y * self.width + x) * 4
        d = self.data
        return (d[i], d[i + 1], d[i + 2], d[i + 3])

    def set(self, x: int, y: int, c: RGBA) -> None:
        i = (y * self.width + x) * 4
        self.data[i:i + 4] = bytes(CLEAR if c[3] == 0 else c)

    def copy(self) -> Image:
        return Image(self.width, self.height, self.data)

    def __eq__(self, other) -> bool:
        if not isinstance(other, Image):
            return NotImplemented
        return (self.width, self.height, self.data) == (other.width, other.height, other.data)

    def colour_counts(self) -> list[tuple[RGBA, int]]:
        """Visible colours, most used first (ties broken by colour so the order is stable)."""
        d = self.data
        cnt = Counter(bytes(d[i:i + 4]) for i in range(0, len(d), 4) if d[i + 3])
        items = [((k[0], k[1], k[2], k[3]), n) for k, n in cnt.items()]
        return sorted(items, key=lambda kv: (-kv[1], kv[0]))

    def diff_from(self, original: Image) -> dict[Point, RGBA]:
        """Net per-pixel change from `original`: {(x, y): new colour}. Transparent pixels compare equal."""
        out = {}
        a, b, w = original.data, self.data, self.width
        stride = w * 4
        for y in range(self.height):
            r0 = y * stride
            if a[r0:r0 + stride] == b[r0:r0 + stride]:  # most rows are untouched: compared at C speed
                continue
            for i in range(r0, r0 + stride, 4):
                if a[i:i + 4] != b[i:i + 4] and not (a[i + 3] == 0 and b[i + 3] == 0):
                    out[((i - r0) // 4, y)] = (b[i], b[i + 1], b[i + 2], b[i + 3])
        return out
