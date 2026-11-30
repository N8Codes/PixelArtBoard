# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""Mouse and wheel input on the pixel canvas: tools, selection gestures, drag-move, pan and zoom.
Mixed into PixelCanvas, which owns the drawing."""
from __future__ import annotations

import time

from .. import selection, transform
from .state import CanvasState


def touchpad_delta(packed: int):
    """Tk 9's <TouchpadScroll> packs the motion in one int: x in the high 16 bits, y in the low 16, both signed."""
    def s16(v):
        return v - 0x10000 if v & 0x8000 else v
    return s16((packed >> 16) & 0xFFFF), s16(packed & 0xFFFF)


class MouseTools(CanvasState):
    # -- helpers -----------------------------------------------------------------------------------------------
    def _mods(self, e):
        shift, primary, alt = self.app.masks
        return bool(e.state & shift), bool(e.state & primary), bool(e.state & alt)

    def _motion(self, e):
        p = self.pixel_at(e.x, e.y)
        if p != self.hover:
            self.hover = p
            self._update_rulers_hover()
            self.app.update_status()
        self._update_cursor(p)

    def _update_cursor(self, p):
        """A move cursor over the selection with the Select tool, so a drag there is clearly a move."""
        doc = self.app.doc
        if self._pan or self.app.space_down:
            return
        over = doc is not None and self.app.tool == "select" and p in doc.selection
        want = "fleur" if over else ("pencil" if self.app.tool == "pencil" else "crosshair")
        if self.cv.cget("cursor") != want:
            self.cv.configure(cursor=want)

    def _leave(self, _e):
        self.hover = None
        self._update_rulers_hover()
        self.app.update_status()

    # -- drag-move preview, read by redraw ---------------------------------------------------------------------
    def drag_offset(self):
        d = self._drag
        return (d["dx"], d["dy"]) if d and d["kind"] == "shift" else (0, 0)

    def drag_preview(self, img):
        """While dragging a selection, paint what the move would do (on a copy) so the pixels follow the mouse."""
        dx, dy = self.drag_offset()
        if (dx, dy) == (0, 0):
            return img
        out = img.copy()
        keep = bool(self._drag and self._drag["keep"])
        transform.shift(out, self.app.doc.selection.points, dx, dy, keep=keep)
        return out

    # -- buttons -----------------------------------------------------------------------------------------------
    def _press(self, e):
        self.cv.focus_set()
        if self.app.space_down:
            return self._pan_start(e)
        doc = self.app.doc
        if doc is None:
            return
        shift, primary, alt = self._mods(e)
        p = self.pixel_at(e.x, e.y)
        tool = self.app.tool
        img = doc.image
        if tool in ("pencil", "eraser"):
            if alt and tool == "pencil":
                return self.app.pick_colour(p)
            colour = self.app.colour if tool == "pencil" else (0, 0, 0, 0)
            line = shift and doc.last_paint is not None  # Shift-click: a straight line from the last stroke
            doc.begin_stroke(colour, from_last=line)
            changed = doc.stroke_to(p) if img.inside(*p) else []
            self._drag = {"kind": "stroke"}
            if changed:
                self.paint_pixels(changed)  # the first dab (or the Shift-click line) without a full redraw either
        elif tool == "fill":
            if doc.bucket(p, self.app.colour, everywhere=alt):
                self.app.edited("Filled" + (" that colour everywhere" if alt else ""))
        elif tool == "picker":
            self.app.pick_colour(p)
            self.app.restore_tool()
        elif tool == "magic":
            if not img.inside(*p):
                return
            pts = selection.colour_everywhere(img, p) if alt else selection.flood(img, p)
            self._combine(pts, shift, primary, anchor=p)
        elif tool == "lasso":
            self._drag = {"kind": "lasso", "pts": [self.pixel_float(e.x, e.y)], "shift": shift, "primary": primary}
        elif p in doc.selection and not (shift or primary):
            # Select tool inside the selection: drag moves the pixels (Alt duplicates); a plain click still selects
            self._drag = {"kind": "shift", "start": p, "dx": 0, "dy": 0, "keep": alt}
        else:
            self._drag = {"kind": "rect", "start": p, "cur": p, "moved": False, "shift": shift, "primary": primary}

    def _combine(self, pts, shift, primary, anchor=None):
        sel = self.app.doc.selection
        if shift:
            sel.add(pts)
        elif primary:
            sel.subtract(pts) if pts <= sel.points else sel.add(pts)
        else:
            sel.replace(pts, anchor)
        self.request()
        self.app.selection_changed()

    def _drag_motion(self, e):
        if self._pan:
            return self._pan_move(e)
        d = self._drag
        if not d:
            return
        self._motion(e)
        p = self.pixel_at(e.x, e.y)
        if d["kind"] == "stroke":
            changed = self.app.doc.stroke_to(p)  # off the image nothing is painted (no clamping onto the edge)
            if changed:
                self.paint_pixels(changed)  # just those pixels: a full redraw per mouse move is too slow
        elif d["kind"] == "shift":
            off = (p[0] - d["start"][0], p[1] - d["start"][1])
            if off != (d["dx"], d["dy"]):
                d["dx"], d["dy"] = off
                self.request()
        elif d["kind"] == "rect":
            if p != d["start"]:
                d["moved"] = True
            d["cur"] = p
            self._draw_rubber()
        elif d["kind"] == "lasso":
            d["pts"].append(self.pixel_float(e.x, e.y))
            self._draw_rubber()

    def _release(self, e):
        if self._pan and not self._drag:
            return self._pan_end(e)
        # a pan started (middle button) while dragging with the left one: this release still ends that drag, so a
        # stroke is always finished and undoable; the pan ends with its own button
        d, self._drag = self._drag, None
        if not d:
            return
        doc = self.app.doc
        img = doc.image
        if d["kind"] == "stroke":
            doc.end_stroke()
            self.app.edited()
        elif d["kind"] == "shift":
            if (d["dx"], d["dy"]) == (0, 0):  # no drag: an ordinary click selects that one pixel
                doc.selection.click(d["start"])
                self.request()
                self.app.selection_changed()
            else:
                doc.shift_selection(d["dx"], d["dy"], keep=d["keep"])
                verb = "Duplicated" if d["keep"] else "Moved"
                self.app.edited(f"{verb} {len(doc.selection)} px by {d['dx']:+d}, {d['dy']:+d}")
        elif d["kind"] == "rect":
            sel = doc.selection
            if not d["moved"]:
                p = d["start"]
                if not img.inside(*p):
                    if not (d["shift"] or d["primary"]):
                        sel.clear()
                elif d["shift"]:
                    sel.shift_click(p, img.width, img.height)
                elif d["primary"]:
                    sel.toggle(p)
                else:
                    sel.click(p)
                self.request()
                self.app.selection_changed()
            else:
                pts = selection.rect(d["start"], d["cur"], img.width, img.height)
                if d["primary"]:
                    sel.subtract(pts)
                    self.request()
                    self.app.selection_changed()
                else:
                    self._combine(pts, d["shift"], False, anchor=d["start"])
        elif d["kind"] == "lasso":
            pts = selection.lasso(d["pts"], img.width, img.height)
            if d["primary"]:
                doc.selection.subtract(pts)
                self.request()
                self.app.selection_changed()
            else:
                self._combine(pts, d["shift"], False)
        self._draw_rubber()

    def _right_click(self, e):
        self.app.pick_colour(self.pixel_at(e.x, e.y))

    # -- pan / wheel -------------------------------------------------------------------------------------------
    def _pan_start(self, e):
        self._pan = (e.x, e.y, self.ox, self.oy)
        self.cv.configure(cursor="fleur")

    def _pan_move(self, e):
        if self._pan:
            x, y, ox, oy = self._pan
            self.ox, self.oy = ox + e.x - x, oy + e.y - y
            self.request()

    def _pan_end(self, _e):
        self._pan = None
        self.cv.configure(cursor="crosshair")

    def _wheel_event(self, e):
        _shift, primary, _alt = self._mods(e)
        if primary:
            return self._wheel_pan(e, horizontal=False)
        # one zoom step per wheel notch; a trackpad sends a burst of small deltas, so allow one step per 70 ms
        if e.delta == 0:
            return
        now = time.monotonic()
        if now - self._wheel < 0.07:
            return
        self._wheel = now
        self.step_zoom(1 if e.delta > 0 else -1, e.x, e.y)

    def _touchpad(self, e):
        dx, dy = touchpad_delta(e.delta)
        if dx or dy:
            self.ox += dx
            self.oy += dy
            self.request()

    def _wheel_step(self, e, direction):
        shift, primary, _alt = self._mods(e)
        if shift or primary:
            d = 40 * direction
            if shift:
                self.ox += d
            else:
                self.oy += d
            return self.request()
        now = time.monotonic()  # same limit as MouseWheel, in case a Tk sends both events for one notch
        if now - self._wheel < 0.07:
            return
        self._wheel = now
        self.step_zoom(direction, e.x, e.y)

    def _wheel_pan(self, e, horizontal):
        d = e.delta if abs(e.delta) < 120 else e.delta / 3
        d = int(d * (4 if abs(d) < 10 else 1))
        if horizontal:
            self.ox += d
        else:
            self.oy += d
        self.request()
