# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""Colour actions: current/previous colour, picking, dropping swatches, pinned swatches, background."""
from __future__ import annotations

from tkinter import colorchooser

from .. import project, selection
from ..image import to_hex
from .state import AppState


class ColourActions(AppState):
    """Mixed into App; uses its doc, controls, side, canvas, settings and flash/edited."""

    def choose_colour(self, c, apply=False):
        if c != self.colour:
            self.prev_colour, self.colour = self.colour, c
        self.controls.show_colour()
        self.side.refresh_palette()
        if apply and self.doc and self.doc.selection.points and self.doc.fill_selection(c):
            self.edited(f"{len(self.doc.selection)} px to #{to_hex(c)}")

    def pick_colour(self, p):
        if not self.doc or not self.doc.image.inside(*p):
            return
        c = self.doc.image.get(*p)
        self.choose_colour(c)
        self.flash(f"Picked {'empty (transparent)' if c[3] == 0 else '#' + to_hex(c)}"
                   + ("  ·  Enter fills the selection" if self.doc.selection.points else ""))

    def swap_colours(self):
        self.prev_colour, self.colour = self.colour, self.prev_colour
        self.controls.show_colour()
        self.side.refresh_palette()

    def system_colour_picker(self):
        rgb, _hex = colorchooser.askcolor(color="#" + to_hex(self.colour)[:6], parent=self.root)
        if rgb:
            self.choose_colour((*tuple(int(v) for v in rgb), 255), apply=True)

    def drop_colour(self, c, p):
        doc = self.doc
        if not doc or not doc.image.inside(*p):
            return
        self.choose_colour(c)
        if p in doc.selection:
            doc.fill_selection(c)
            self.edited(f"{len(doc.selection)} px to #{to_hex(c)}")
        else:
            doc.fill_points([p], c)
            self.edited(f"{p[0]}, {p[1]} to #{to_hex(c)}")

    def pin_colour(self, c, at=None, from_index=None):
        h = to_hex(c)
        pins = self.pinned
        if from_index is not None and from_index < len(pins):
            h = pins.pop(from_index)
        elif h in pins:
            pins.remove(h)
        pins.insert(len(pins) if at is None else min(at, len(pins)), h)
        self._save_pins()

    def unpin(self, i):
        if 0 <= i < len(self.pinned):
            self.pinned.pop(i)
            self._save_pins()

    def _save_pins(self):
        self.side.refresh_palette()
        if self.doc and self.doc.path:
            try:
                where = project.save_pinned(self.doc.path, self.pinned)
                self.flash("Pinned swatches saved to " + where, hint=True)
            except (OSError, ValueError) as exc:
                self.flash(f"Could not save pinned swatches: {exc}", warn=True)

    def select_colour(self, c):
        if self.doc:
            self.doc.selection.replace(selection.of_colour(self.doc.image, c))
            self.canvas.request()
            self.selection_changed()

    def choose_bg(self):
        rgb, _ = colorchooser.askcolor(color="#%02x%02x%02x" % (self.canvas.bg or (43, 45, 49)), parent=self.root)
        if rgb:
            self.canvas.bg = tuple(int(v) for v in rgb)
            self.settings["bg_solid"] = list(self.canvas.bg)
            self.canvas.request()
