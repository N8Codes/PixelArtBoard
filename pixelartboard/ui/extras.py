# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""v2 on the canvas: compare (ghost under / over / side by side) and the check overlay. Mixed into App."""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import filedialog, messagebox

from .. import checks, editlog, png, project, render
from ..image import Image, to_hex
from . import theme
from .keys import L
from .state import AppState

MODES = ("off", "under", "over", "side")
MODE_TEXT = {"off": "Compare off", "under": "Ghost under (shows where this frame is empty)",
             "over": "Ghost over (blended on top)", "side": "Side by side"}
CHECK_COLOURS = {"HOLE": "#00e5ff", "INK": "#ff8c00", "STRAY": "#ff3b3b", "EDGE": "#9d7bff", "FOREIGN": "#7dff6b"}
SIDE_GAP = 2  # pixels between the frame and the compared frame


class ExtraActions(AppState):
    _hits: dict[str, list] | None = None

    # -- compare -----------------------------------------------------------------------------------------------
    def act_compare_open(self, _e=None):
        start = os.path.dirname(self.doc.path) if self.doc and self.doc.path else self.settings.get("last_dir")
        p = filedialog.askopenfilename(parent=self.root, title="Compare with", initialdir=start,
                                       filetypes=[("PNG images", "*.png *.PNG")])
        if not p:
            return
        try:
            d = png.read(p)
        except (OSError, png.PngError) as exc:
            messagebox.showerror("Cannot open", f"{os.path.basename(p)}\n\n{exc}", parent=self.root)
            return
        self.compare, self.compare_path = Image(d.width, d.height, d.rgba), p
        if self.compare_mode == "off":
            self.compare_mode = "under"
        self._compare_changed()

    def act_compare_cycle(self, _e=None):
        if self.compare is None:
            return self.act_compare_open()
        self.compare_mode = MODES[(MODES.index(self.compare_mode) + 1) % len(MODES)]
        self._compare_changed()

    def _compare_changed(self):
        name = os.path.basename(self.compare_path or "")
        self.flash(f"{MODE_TEXT[self.compare_mode]}" + (f": {name}  (C cycles)" if self.compare_mode != "off" else ""),
                   hint=True)
        self.canvas.request()
        self.update_status()

    def ghosting(self):
        """A ghost (onion skin) is composited into what the canvas paints."""
        return self.compare is not None and self.compare_mode in ("under", "over") and not self.canvas.show_original

    def display_image(self, img):
        """What the canvas paints: the frame, with the ghost composited in when a ghost mode is on."""
        if self.compare is not None and self.ghosting():
            return render.ghost_image(img, self.compare, self.compare_mode)
        return img

    def view_size(self, img):
        """The width and height, in image pixels, of what the canvas shows: the frame, and in side-by-side mode the
        compared frame beside it (the scroll bars reach both)."""
        if self.compare is not None and self.compare_mode == "side" and not self.canvas.show_original:
            return img.width + SIDE_GAP + self.compare.width, max(img.height, self.compare.height)
        return img.width, img.height

    def compare_at(self, p):
        """(x, y, colour) of the compared frame under a canvas pixel in side-by-side mode, else None."""
        if self.compare is None or self.compare_mode != "side" or not self.doc:
            return None
        x = p[0] - self.doc.image.width - SIDE_GAP
        if self.compare.inside(x, p[1]):
            return x, p[1], self.compare.get(x, p[1])
        return None

    # -- checks ------------------------------------------------------------------------------------------------
    def check_hits(self):
        if self._hits is None and self.doc:
            cfg = checks.config(project.load_checks(self.doc.path) if self.doc.path else {})
            self._hits = checks.run(self.doc.image, cfg, editlog.dir_key(self.doc.path or ""))
        return self._hits or {}

    def invalidate_checks(self):
        self._hits = None

    def act_toggle_checks(self, _e=None):
        self.show_checks = not self.show_checks
        self.canvas.request()
        self.flash(("Checks: " + checks.summary(self.check_hits()) + L("   ·   Shift+Mod+H selects them"))
                   if self.show_checks else "Checks off", hint=True)
        self.update_status()  # the position label makes room for the check names, or gives it back

    def hit_class(self, p):
        """The check classes flagging pixel p, for the status bar (the outline colour alone is not enough)."""
        if not self.show_checks:
            return ""
        return " ".join(k for k, pts in self.check_hits().items() if p in pts)

    def act_select_hits(self, _e=None):
        if not self.doc:
            return
        pts = checks.all_points(self.check_hits())
        self.doc.selection.replace(pts)
        self.canvas.request()
        self.flash(f"Selected {len(pts)} check hits: " + checks.summary(self.check_hits()), hint=True)

    # -- drawing hooks the canvas calls ------------------------------------------------------------------------
    def draw_overlays(self, pc, box):
        x0, y0, x1, y1 = box
        cv, z, ox, oy = pc.cv, pc.zoom, pc.ox, pc.oy
        if self.compare is not None and self.compare_mode == "side" and not pc.show_original:
            self._draw_side(pc)
        if self.show_checks and not pc.show_original:
            inset = 2 if z >= 8 else 0
            for k, pts in self.check_hits().items():
                for x, y in pts:
                    if x0 <= x < x1 and y0 <= y < y1:
                        sx, sy = ox + x * z, oy + y * z
                        cv.create_rectangle(sx + inset, sy + inset, sx + z - inset, sy + z - inset,
                                            outline=CHECK_COLOURS[k], width=2 if z >= 6 else 1)

    def _draw_side(self, pc):
        if self.doc is None or self.compare is None:
            return
        img, cmp_ = self.doc.image, self.compare
        z, oy = pc.zoom, pc.oy
        sx0 = pc.ox + (img.width + SIDE_GAP) * z
        cw, ch = pc.cv.winfo_width(), pc.cv.winfo_height()
        x0, y0 = max(0, (-sx0) // z), max(0, (-oy) // z)
        x1, y1 = min(cmp_.width, -(-(cw - sx0) // z)), min(cmp_.height, -(-(ch - oy) // z))
        if x1 <= x0 or y1 <= y0:
            return
        photo = tk.PhotoImage(data=render.composite_ppm(cmp_, (x0, y0, x1, y1), pc.bg))
        if z > 1:
            photo = photo.zoom(z)
        pc._side_photo = photo
        pc.cv.create_image(sx0 + x0 * z, oy + y0 * z, image=photo, anchor="nw")
        pc.cv.create_rectangle(sx0 - 1, oy - 1, sx0 + cmp_.width * z, oy + cmp_.height * z, outline=theme.LINE)
        if pc.show_grid and z >= 4:
            for x in range(x0, x1 + 1):
                pc.cv.create_line(sx0 + x * z, oy + y0 * z, sx0 + x * z, oy + y1 * z,
                                  fill=theme.GRID_5 if x % 5 == 0 else theme.GRID)
            for y in range(y0, y1 + 1):
                pc.cv.create_line(sx0 + x0 * z, oy + y * z, sx0 + x1 * z, oy + y * z,
                                  fill=theme.GRID_5 if y % 5 == 0 else theme.GRID)
        pc.cv.create_text(sx0, pc.oy - 6, anchor="sw", text=os.path.basename(self.compare_path or ""),
                          fill=theme.MUTED, font=self.fonts["small"])

    def compare_status(self, p):
        hit = self.compare_at(p)
        if hit is None:
            return None
        x, y, c = hit
        return f"cmp {x}, {y}  {'empty' if c[3] == 0 else '#' + to_hex(c)}", c

    # -- replace colour ----------------------------------------------------------------------------------------
    def default_replace_from(self):
        if self.doc and len(self.doc.selection) == 1:
            return self.doc.image.get(*next(iter(self.doc.selection.points)))
        return self.prev_colour

