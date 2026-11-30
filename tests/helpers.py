# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
from pixelartboard.image import Image

K = (0, 0, 0, 255)
NAVY = (0x16, 0x1d, 0x36, 255)
SKIN = (0xde, 0x99, 0x77, 255)
CLEAR = (0, 0, 0, 0)


def grid(rows, legend=None):
    """Build an Image from strings: '.' transparent, 'k' black, 'n' navy, 's' skin (or a custom legend)."""
    legend = legend or {".": CLEAR, "k": K, "n": NAVY, "s": SKIN}
    img = Image(len(rows[0]), len(rows))
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            img.set(x, y, legend[ch])
    return img


def show(img, legend=None):
    legend = legend or {CLEAR: ".", K: "k", NAVY: "n", SKIN: "s"}
    return ["".join(legend.get(img.get(x, y), "?") for x in range(img.width)) for y in range(img.height)]
