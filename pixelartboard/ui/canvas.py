# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""The zoomed pixel canvas with rulers: draws the visible window as one PhotoImage, grid, selection, marks; turns
mouse input into tool actions on the App."""
from __future__ import annotations

import contextlib
import math
import tkinter as tk

from .. import render
from ..image import same
from . import rulers, theme
from .mouse import MouseTools, touchpad_delta  # noqa: F401  (re-exported for tests)
from .rulers import RULER

SCROLL_MARGIN = 24  # px of empty canvas around the image that the scroll bars also reach
ZOOMS = [1, 2, 3, 4, 5, 6, 8, 10, 12, 14, 16, 20, 24, 28, 32, 36, 40]


class PixelCanvas(MouseTools, tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=theme.BG)
        self.app = app
        self.zoom, self.ox, self.oy = 20, 40, 40
        self.show_grid = True
        self.show_marks = True
        self.show_original = False
        self.bg = None  # None: checkerboard, else (r, g, b)
        self.hover = None
        self._photo = None
        self._shown = None  # what the photo on screen was drawn from (see paint_pixels)
        self._drag = None
        self._pan = None
        self._wheel = 0.0
        self._job = None
        f = app.fonts["small"]
        self.font = f
        self.corner = tk.Canvas(self, width=RULER, height=RULER, bg=theme.PANEL, highlightthickness=0)
        self.top = tk.Canvas(self, height=RULER, bg=theme.PANEL, highlightthickness=0)
        self.left = tk.Canvas(self, width=RULER + 6, bg=theme.PANEL, highlightthickness=0)
        self.cv = tk.Canvas(self, bg=theme.CANVAS_BG, highlightthickness=0, cursor="crosshair")
        self.corner.grid(row=0, column=0, sticky="nsew")
        self.top.grid(row=0, column=1, sticky="ew")
        self.left.grid(row=1, column=0, sticky="ns")
        self.cv.grid(row=1, column=1, sticky="nsew")
        # scroll bars, shown only while the zoomed image is bigger than the space for it (see _sync_scrollbars)
        self.vbar = tk.Scrollbar(self, orient="vertical", command=lambda *a: self._scroll_to("y", *a))
        self.hbar = tk.Scrollbar(self, orient="horizontal", command=lambda *a: self._scroll_to("x", *a))
        self.vbar.grid(row=1, column=2, sticky="ns")
        self.hbar.grid(row=2, column=1, sticky="ew")
        self.vbar.grid_remove()
        self.hbar.grid_remove()
        self.rowconfigure(1, weight=1)
        self.columnconfigure(1, weight=1)
        right, middle = app.right_button, app.middle_button
        cv = self.cv
        cv.bind("<Configure>", lambda e: self.request())
        cv.bind("<Motion>", self._motion)
        cv.bind("<Leave>", self._leave)
        cv.bind("<ButtonPress-1>", self._press)
        cv.bind("<B1-Motion>", self._drag_motion)
        cv.bind("<ButtonRelease-1>", self._release)
        cv.bind(f"<ButtonPress-{middle}>", self._pan_start)
        cv.bind(f"<B{middle}-Motion>", self._pan_move)
        cv.bind(f"<ButtonRelease-{middle}>", self._pan_end)
        cv.bind(f"<ButtonPress-{right}>", self._right_click)
        cv.bind("<MouseWheel>", self._wheel_event)
        cv.bind("<Shift-MouseWheel>", lambda e: self._wheel_pan(e, horizontal=True))
        # Tk 9 on macOS: two-finger trackpad scrolling arrives as its own event, which pans. Older Tk has no such
        # event (it sends trackpad scrolling as MouseWheel), so binding it there fails harmlessly.
        with contextlib.suppress(tk.TclError):
            cv.bind("<TouchpadScroll>", self._touchpad)
        cv.bind("<Button-4>", lambda e: self._wheel_step(e, 1))
        cv.bind("<Button-5>", lambda e: self._wheel_step(e, -1))

    # -- coordinates -------------------------------------------------------------------------------------------
    def pixel_at(self, sx, sy):
        return (math.floor((sx - self.ox) / self.zoom), math.floor((sy - self.oy) / self.zoom))

    def pixel_float(self, sx, sy):
        return ((sx - self.ox) / self.zoom, (sy - self.oy) / self.zoom)

    def _img(self):
        d = self.app.doc
        return None if d is None else (d.original if self.show_original else d.image)

    # -- view changes ------------------------------------------------------------------------------------------
    def set_zoom(self, z, sx=None, sy=None):
        z = max(ZOOMS[0], min(ZOOMS[-1], z))
        if sx is None:
            sx, sy = self.cv.winfo_width() / 2, self.cv.winfo_height() / 2
        px, py = (sx - self.ox) / self.zoom, (sy - self.oy) / self.zoom
        self.zoom = z
        self.ox, self.oy = round(sx - px * z), round(sy - py * z)
        self.request()
        self.app.update_status()

    def step_zoom(self, step, sx=None, sy=None):
        i = min(range(len(ZOOMS)), key=lambda k: abs(ZOOMS[k] - self.zoom))
        self.set_zoom(ZOOMS[max(0, min(len(ZOOMS) - 1, i + step))], sx, sy)

    def fit(self):
        img = self._img()
        if img is None:
            return
        cw, ch = max(50, self.cv.winfo_width()), max(50, self.cv.winfo_height())
        z = max([q for q in ZOOMS if img.width * q <= cw - 24 and img.height * q <= ch - 24] or [1])
        self.zoom = z
        self.ox, self.oy = (cw - img.width * z) // 2, (ch - img.height * z) // 2
        self.request()
        self.app.update_status()

    def destroy(self):
        if self._job is not None:
            self.after_cancel(self._job)
            self._job = None
        super().destroy()

    # -- scroll bars -------------------------------------------------------------------------------------------
    def _extent(self, axis):
        """(scrollable length, offset, visible length) along one axis, in screen pixels: the zoomed image (and a
        compared frame beside it) with a margin on both sides, the view's offset into it, and the canvas's size."""
        img = self._img()
        w, h = self.app.view_size(img) if img else (0, 0)  # the compared frame too, when it sits beside
        size = (w if axis == "x" else h) * self.zoom
        view = self.cv.winfo_width() if axis == "x" else self.cv.winfo_height()
        return size + 2 * SCROLL_MARGIN, SCROLL_MARGIN - (self.ox if axis == "x" else self.oy), view

    def _sync_scrollbars(self):
        """Show a bar only when the image does not fit that way, and set it to the part in view. Whether it fits is
        judged against the space with the other bar taken away, so showing one bar cannot keep flipping the other."""
        img = self._img()
        bars = {"x": self.hbar, "y": self.vbar}
        if img is None:
            for b in bars.values():
                b.grid_remove()
            return
        thick = self.vbar.winfo_reqwidth()
        shown = {k: bool(b.winfo_ismapped()) for k, b in bars.items()}
        full = {"x": self.cv.winfo_width() + (thick if shown["y"] else 0),
                "y": self.cv.winfo_height() + (thick if shown["x"] else 0)}
        total = {k: self._extent(k)[0] for k in bars}
        need = {k: total[k] > full[k] for k in bars}
        if need["y"] and not need["x"]:
            need["x"] = total["x"] > full["x"] - thick
        if need["x"] and not need["y"]:
            need["y"] = total["y"] > full["y"] - thick
        for k, b in bars.items():
            if need[k] != shown[k]:
                b.grid() if need[k] else b.grid_remove()
            if need[k]:
                length, at, view = self._extent(k)
                first = min(max(at / length, 0.0), 1.0)
                b.set(first, min(first + view / length, 1.0))

    def _scroll_to(self, axis, how, amount, unit=None):
        """A scroll bar was dragged or clicked: move the view (the same offset panning changes)."""
        length, at, view = self._extent(axis)
        if how == "moveto":
            at = float(amount) * length
        else:
            at += int(amount) * (view * 0.9 if unit == "pages" else max(self.zoom, 16))
        at = min(max(at, 0), max(0, length - view))  # a bar only scrolls across the image and its margin
        if axis == "x":
            self.ox = SCROLL_MARGIN - round(at)
        else:
            self.oy = SCROLL_MARGIN - round(at)
        self.request()

    def request(self):
        """Coalesce redraws: many events in one tick cost one draw."""
        if self._job is None:
            self._job = self.after_idle(self.redraw)

    # -- drawing -----------------------------------------------------------------------------------------------
    def redraw(self):
        if self._job is not None:  # called directly while a coalesced redraw is queued: that one is now redundant
            self.after_cancel(self._job)
        self._job = None
        cv = self.cv
        cv.delete("all")
        self.top.delete("all")
        self.left.delete("all")
        img = self._img()
        if img is None:
            self._sync_scrollbars()  # hides them
            return  # the start screen sits on top
        z, ox, oy = self.zoom, self.ox, self.oy
        cw, ch = cv.winfo_width(), cv.winfo_height()
        x0, y0 = max(0, (-ox) // z), max(0, (-oy) // z)
        x1, y1 = min(img.width, -(-(cw - ox) // z)), min(img.height, -(-(ch - oy) // z))
        self._shown = None
        if x1 > x0 and y1 > y0:
            shown = self.app.display_image(self.drag_preview(img))
            photo = tk.PhotoImage(data=render.composite_ppm(shown, (x0, y0, x1, y1), self.bg))
            if z > 1:
                photo = photo.zoom(z)
            self._photo = photo
            cv.create_image(ox + x0 * z, oy + y0 * z, image=photo, anchor="nw")
            if shown is img:  # the photo is the image itself, so paint_pixels may update it pixel by pixel
                self._shown = (img, (x0, y0, x1, y1), z, ox, oy, self.bg, self.show_marks and z >= 6)
        if self.show_grid and z >= 4:
            for x in range(x0, x1 + 1):
                if x % 5:
                    cv.create_line(ox + x * z, oy + y0 * z, ox + x * z, oy + y1 * z, fill=theme.GRID)
            for y in range(y0, y1 + 1):
                if y % 5:
                    cv.create_line(ox + x0 * z, oy + y * z, ox + x1 * z, oy + y * z, fill=theme.GRID)
            for x in range(x0 + (-x0) % 5, x1 + 1, 5):
                cv.create_line(ox + x * z, oy + y0 * z, ox + x * z, oy + y1 * z, fill=theme.GRID_5)
            for y in range(y0 + (-y0) % 5, y1 + 1, 5):
                cv.create_line(ox + x0 * z, oy + y * z, ox + x1 * z, oy + y * z, fill=theme.GRID_5)
        else:
            cv.create_rectangle(ox - 1, oy - 1, ox + img.width * z, oy + img.height * z, outline=theme.LINE)
        doc = self.app.doc
        cv.create_line(0, 0, 0, 0, state="hidden", tags="mark_layer")  # where paint_pixels slots new marks in
        if self.show_marks and not self.show_original and z >= 6:
            for (x, y) in doc.net():
                if x0 <= x < x1 and y0 <= y < y1:
                    self._mark(x, y)
        self.app.draw_overlays(self, (x0, y0, x1, y1))
        if doc.selection.points:
            mx, my = self.drag_offset()  # a drag-move in progress: the outline follows the pixels
            pts = {(x + mx, y + my) for x, y in doc.selection.points} if (mx or my) else doc.selection.points
            for a, b, c, d in render.outline(pts):
                cv.create_line(ox + a * z, oy + b * z, ox + c * z, oy + d * z, fill="#000000", width=3)
                cv.create_line(ox + a * z, oy + b * z, ox + c * z, oy + d * z, fill=theme.SELECT, width=1)
        rulers.draw(self, x0, y0, x1, y1)
        self._sync_scrollbars()
        self._draw_hover()
        self._draw_rubber()
        self.app.refresh_preview()

    def _mark(self, x, y):
        """The corner triangle on a changed pixel, tagged so one pixel's mark can be replaced on its own."""
        z, t = self.zoom, max(3, self.zoom // 4)
        sx, sy = self.ox + x * z + 1, self.oy + y * z + 1
        return self.cv.create_polygon(sx, sy, sx + t, sy, sx, sy + t, fill=theme.MARK, outline="",
                                      tags=("mark", f"m{x},{y}"))

    def paint_pixels(self, points):
        """Show a few changed pixels (a pencil or eraser stroke) without rebuilding the canvas: each one is
        composited exactly as redraw would and put into the photo already on screen, with its edit mark and the
        previews brought up to date. Whenever the photo might not be what redraw would draw now (another redraw is
        due, the view moved, a ghost or the original is showing), it falls back to a full redraw."""
        img = self._img()
        s = self._shown
        view = (self.zoom, self.ox, self.oy, self.bg, self.show_marks and self.zoom >= 6)
        if (self._job is not None or s is None or img is None or self.show_original or self.app.ghosting()
                or s[0] is not img or s[2:] != view):
            return self.request()
        _img, (x0, y0, x1, y1), z, _ox, _oy, bg, marks = s
        doc, photo = self.app.doc, self._photo
        if doc is None or photo is None:
            return self.request()
        base = doc.baseline
        for x, y in points:
            if not (x0 <= x < x1 and y0 <= y < y1):
                continue  # off screen: the next full redraw paints it
            r, g, b = render.composite_ppm(img, (x, y, x + 1, y + 1), bg)[-3:]
            px, py = (x - x0) * z, (y - y0) * z
            photo.put(f"#{r:02x}{g:02x}{b:02x}", to=(px, py, px + z, py + z))
            if marks:
                self.cv.delete(f"m{x},{y}")
                if not same(img.get(x, y), base.get(x, y)):  # what doc.net() would list
                    self.cv.tag_raise(self._mark(x, y), "mark_layer")
        self.app.side.paint_pixels(points)

    def _draw_hover(self):
        self.cv.delete("hover")
        img = self._img()
        if not self.hover or img is None or not img.inside(*self.hover) or self._pan:
            return
        z, (x, y) = self.zoom, self.hover
        sx, sy = self.ox + x * z, self.oy + y * z
        self.cv.create_rectangle(sx, sy, sx + z, sy + z, outline=theme.HOVER, width=1, tags="hover")

    def _draw_rubber(self):
        self.cv.delete("rubber")
        d = self._drag
        if not d:
            return
        z, ox, oy = self.zoom, self.ox, self.oy
        if d["kind"] == "rect" and d.get("moved"):
            (ax, ay), (bx, by) = d["start"], d["cur"]
            x0, x1 = sorted((ax, bx))
            y0, y1 = sorted((ay, by))
            self.cv.create_rectangle(ox + x0 * z, oy + y0 * z, ox + (x1 + 1) * z, oy + (y1 + 1) * z,
                                     outline=theme.SELECT, dash=(4, 3), width=2, tags="rubber")
        elif d["kind"] == "lasso" and len(d["pts"]) > 1:
            flat = [c for (px, py) in d["pts"] for c in (ox + px * z, oy + py * z)]
            self.cv.create_line(*flat, fill=theme.SELECT, width=2, tags="rubber")

    def _update_rulers_hover(self):
        img = self._img()
        if img is None:
            return
        z, ox, oy = self.zoom, self.ox, self.oy
        cw, ch = self.cv.winfo_width(), self.cv.winfo_height()
        x0, y0 = max(0, (-ox) // z), max(0, (-oy) // z)
        x1, y1 = min(img.width, -(-(cw - ox) // z)), min(img.height, -(-(ch - oy) // z))
        rulers.draw_hover(self, x0, y0, x1, y1)
        self._draw_hover()
