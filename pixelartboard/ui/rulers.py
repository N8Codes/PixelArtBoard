# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""The coordinate rulers on the canvas edges."""
from . import theme

RULER = 26  # ruler thickness in px


def label_step(z):
    """Which coordinates get a number: every one when zoomed in, fewer as the squares shrink."""
    return 1 if z >= 16 else 2 if z >= 10 else 5 if z >= 4 else 10


def draw(pc, x0, y0, x1, y1):
    """x numbers along the top, y down the left, then the highlight of the column and row under the cursor."""
    z, ox, oy, step = pc.zoom, pc.ox, pc.oy, label_step(pc.zoom)
    lx = RULER + 6
    pc.top.delete("all")
    pc.left.delete("all")
    for x in range(x0 + (-x0) % step, x1, step):
        pc.top.create_text(ox + x * z + z / 2, RULER / 2, text=str(x), font=pc.font,
                           fill=theme.FG if x % 5 == 0 else theme.MUTED, tags=f"n{x}")
    for y in range(y0 + (-y0) % step, y1, step):
        pc.left.create_text(lx - 4, oy + y * z + z / 2, text=str(y), anchor="e", font=pc.font,
                            fill=theme.FG if y % 5 == 0 else theme.MUTED, tags=f"n{y}")
    draw_hover(pc, x0, y0, x1, y1)


def draw_hover(pc, x0, y0, x1, y1):
    """Only the highlight, drawn over the numbers: a mouse move changes two small marks, not every number. (On
    macOS, rebuilding both rulers while the status bar and previews also change makes Tk repaint the whole window.)"""
    pc.top.delete("hover")
    pc.left.delete("hover")
    pc.top.itemconfigure("hidden", state="normal")  # the plain number under the last highlight comes back
    pc.left.itemconfigure("hidden", state="normal")
    pc.top.dtag("hidden", "hidden")
    pc.left.dtag("hidden", "hidden")
    if not pc.hover:
        return
    z, ox, oy, lx = pc.zoom, pc.ox, pc.oy, RULER + 6
    hx, hy = pc.hover
    if x0 <= hx < x1:
        pc.top.addtag_withtag("hidden", f"n{hx}")  # the highlight replaces it, as one number
        pc.top.itemconfigure("hidden", state="hidden")
        pc.top.create_rectangle(ox + hx * z, 0, ox + hx * z + z, RULER, fill=theme.ACCENT, outline="", tags="hover")
        pc.top.create_text(ox + hx * z + z / 2, RULER / 2, text=str(hx), font=pc.font, fill=theme.ACCENT_FG,
                           tags="hover")
    if y0 <= hy < y1:
        pc.left.addtag_withtag("hidden", f"n{hy}")
        pc.left.itemconfigure("hidden", state="hidden")
        pc.left.create_rectangle(0, oy + hy * z, lx, oy + hy * z + z, fill=theme.ACCENT, outline="", tags="hover")
        pc.left.create_text(lx - 4, oy + hy * z + z / 2, text=str(hy), anchor="e", font=pc.font,
                            fill=theme.ACCENT_FG, tags="hover")
