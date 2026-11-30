# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""One open image: pixels, the original, selection, unlimited undo/redo and the edit log. No tkinter here.

Every change is an Entry on the undo stack: a pixel diff, or for a canvas resize the images before and after. The
edit log covers what happened since the last resize (a log cannot describe a size change), measured against the
baseline: the image as opened, or as it was right after that resize.
"""
from __future__ import annotations

import functools
import itertools
from collections import Counter

from . import ops, png, transform
from .image import CLEAR, RGBA, Image, Point
from .selection import Selection, line

_ids = itertools.count(1)


def _ends_stroke(method):
    """For every edit: a pencil or eraser stroke still open is finished (pushed to the undo stack) first. Otherwise
    the edit goes on the stack before the stroke that came before it, and undoing both restores the wrong pixels."""
    @functools.wraps(method)
    def edit(self, *args, **kwargs):
        self.end_stroke()
        return method(self, *args, **kwargs)
    return edit


class Entry:
    __slots__ = ("diff", "id", "label", "records", "resize", "sel_after", "sel_before")

    def __init__(self, label, diff, records, sel_before, sel_after, resize=None):
        self.id = next(_ids)
        self.label, self.diff, self.records = label, diff, records
        self.sel_before, self.sel_after = sel_before, sel_after
        self.resize: tuple[Image, Image] | None = resize  # (before, after) for a canvas size change


class Document:
    def __init__(self, image: Image, path: str | None = None, source_format: str = "8-bit RGBA"):
        self.image = image
        self.original = image.copy()
        self.path = path
        self.source_format = source_format
        self.selection = Selection()
        self.undo_stack: list[Entry] = []
        self.redo_stack: list[Entry] = []
        self._saved_id = 0
        self._stroke: dict | None = None
        self.last_paint: Point | None = None  # where the last pencil/eraser stroke ended (Shift-click draws a line)
        self._counts: Counter = Counter()
        self.version = 0  # goes up on every pixel change (all of them pass through _count or _recount)
        self._net: tuple[tuple, dict[Point, RGBA]] | None = None
        self._recount()

    @classmethod
    def open(cls, path: str) -> Document:
        d = png.read(path)
        return cls(Image(d.width, d.height, d.rgba), path, d.source_format)

    @classmethod
    def new(cls, width: int, height: int, fill: RGBA = CLEAR) -> Document:
        """A canvas filled with `fill` (transparent by default) and no file yet (Save asks where)."""
        if not (1 <= width <= 4096 and 1 <= height <= 4096):
            raise ValueError("size must be 1 to 4096 pixels on each side")
        return cls(Image(width, height, bytes(CLEAR if fill[3] == 0 else fill) * (width * height)))

    # -- state -------------------------------------------------------------------------------------------------
    @property
    def dirty(self) -> bool:
        return (self.undo_stack[-1].id if self.undo_stack else 0) != self._saved_id

    def mark_saved(self) -> None:
        self._saved_id = self.undo_stack[-1].id if self.undo_stack else 0

    def _since_resize(self) -> list[Entry]:
        for i in range(len(self.undo_stack) - 1, -1, -1):
            if self.undo_stack[i].resize:
                return self.undo_stack[i + 1:]
        return self.undo_stack

    @property
    def baseline(self) -> Image:
        for e in reversed(self.undo_stack):
            if e.resize:
                return e.resize[1]
        return self.original

    @property
    def resized(self) -> bool:
        return any(e.resize for e in self.undo_stack)

    def records(self) -> list[dict]:
        """The edit log: every op since the last resize, in order, superseded colour changes dropped."""
        return ops.compact([r for e in self._since_resize() for r in e.records])

    def net(self) -> dict[Point, RGBA]:
        """Every pixel that differs from the baseline: {(x, y): colour}. Cached until the next change, because the
        status bar asks on every mouse move, and a whole-image diff each time would slow drawing down."""
        key = (self.version, id(self.image), id(self.baseline))
        if self._net is None or self._net[0] != key:
            self._net = (key, self.image.diff_from(self.baseline))
        return dict(self._net[1])  # a copy: callers may change what they get

    # -- palette counts, kept current by every change instead of rescanning the image ----------------------------
    def _recount(self) -> None:
        self.version += 1
        self._counts = Counter(dict(self.image.colour_counts()))

    def _count(self, diff, forward=True) -> None:
        self.version += 1
        cnt = self._counts
        for before, after in diff.values():
            old, new = (before, after) if forward else (after, before)
            if old[3]:
                cnt[old] -= 1
                if cnt[old] <= 0:
                    del cnt[old]
            if new[3]:
                cnt[new] += 1

    def colour_counts(self) -> list[tuple[RGBA, int]]:
        """Visible colours, most used first (ties by colour)."""
        return sorted(self._counts.items(), key=lambda kv: (-kv[1], kv[0]))

    # -- history -----------------------------------------------------------------------------------------------
    def _push(self, label, diff, records, sel_before, counted=False) -> bool:
        if not diff:
            return False
        if not counted:
            self._count(diff)
        self.undo_stack.append(Entry(label, diff, records, sel_before, self.selection.snapshot()))
        self.redo_stack.clear()
        return True

    @_ends_stroke
    def undo(self) -> Entry | None:
        if not self.undo_stack:
            return None
        e = self.undo_stack.pop()
        if e.resize:
            self.image = e.resize[0].copy()
            self._recount()
        else:
            ops.apply(self.image, e.diff, forward=False)
            self._count(e.diff, forward=False)
        self.selection.restore(e.sel_before)
        self.redo_stack.append(e)
        return e

    @_ends_stroke
    def redo(self) -> Entry | None:
        if not self.redo_stack:
            return None
        e = self.redo_stack.pop()
        if e.resize:
            self.image = e.resize[1].copy()
            self._recount()
        else:
            ops.apply(self.image, e.diff, forward=True)
            self._count(e.diff)
        self.selection.restore(e.sel_after)
        self.undo_stack.append(e)
        return e

    # -- edits on the selection --------------------------------------------------------------------------------
    @_ends_stroke
    def fill_selection(self, colour: RGBA) -> bool:
        snap = self.selection.snapshot()
        diff, recs = ops.paint(self.image, self.selection.points, colour)
        return self._push("remove" if colour[3] == 0 else "colour", diff, recs, snap)

    @_ends_stroke
    def remove_selection(self) -> bool:
        return self.fill_selection(CLEAR)

    @_ends_stroke
    def fill_points(self, pts, colour: RGBA, label="colour") -> bool:
        snap = self.selection.snapshot()
        diff, recs = ops.paint(self.image, pts, colour)
        return self._push(label, diff, recs, snap)

    @_ends_stroke
    def move_selection(self, direction: str, leave_empty: bool = False) -> bool:
        if not self.selection.points:
            return False
        snap = self.selection.snapshot()
        diff, recs, moved = ops.move(self.image, self.selection.points, direction, "empty" if leave_empty else None)
        anchor = self.selection.anchor
        if anchor is not None:
            dx, dy = ops.DIRS[direction]
            anchor = (anchor[0] + dx, anchor[1] + dy)
        self.selection.replace(moved, anchor)
        # nothing changed on screen (moving a flat colour into itself): the selection still moves
        return self._push("move " + direction, diff, recs, snap)

    @_ends_stroke
    def replace_colour(self, old: RGBA, new: RGBA) -> bool:
        snap = self.selection.snapshot()
        diff, recs = ops.replace_colour(self.image, old, new)
        return self._push("replace colour", diff, recs, snap)

    @_ends_stroke
    def apply_records(self, records: list[dict], label: str = "import") -> bool:
        """All or nothing: the records are replayed on a copy, so one that fails leaves the image untouched."""
        snap = self.selection.snapshot()
        diff = ops.replay(self.image.copy(), records)
        ops.apply(self.image, diff)
        return self._push(label, diff, list(records), snap)

    def _transform(self, label, result) -> bool:
        snap = self.selection.snapshot()
        diff, recs, new_sel = result
        self.selection.replace(new_sel)
        return self._push(label, diff, recs, snap)

    def copy_selection(self) -> transform.Clip | None:
        return transform.copy(self.image, self.selection.points)

    @_ends_stroke
    def cut_selection(self) -> transform.Clip | None:
        clip = self.copy_selection()
        if clip:
            self.remove_selection()
        return clip

    @_ends_stroke
    def paste(self, clip: transform.Clip, at: Point | None = None) -> bool:
        """Paste and select what was pasted (even if it changed nothing, so it can be moved straight away)."""
        return self._transform("paste", transform.paste(self.image, clip, at))

    @_ends_stroke
    def shift_selection(self, dx: int, dy: int, keep: bool = False) -> bool:
        if not self.selection.points or (dx, dy) == (0, 0):
            return False
        return self._transform("duplicate" if keep else "move", transform.shift(
            self.image, self.selection.points, dx, dy, keep))

    @_ends_stroke
    def flip(self, horizontal: bool) -> bool:
        return self._transform("flip " + ("horizontal" if horizontal else "vertical"),
                               transform.flip(self.image, self.selection.points, horizontal))

    @_ends_stroke
    def bucket(self, p: Point, colour: RGBA, everywhere: bool = False) -> bool:
        snap = self.selection.snapshot()
        diff, recs = transform.bucket(self.image, p, colour, everywhere)
        return self._push("fill", diff, recs, snap)

    @_ends_stroke
    def resize_canvas(self, width: int, height: int, anchor: str = "c") -> bool:
        if (width, height) == (self.image.width, self.image.height):
            return False
        before = self.image.copy()
        after = transform.resized(before, width, height, anchor)
        snap = self.selection.snapshot()
        self.image = after.copy()
        self.selection.clear()
        self._recount()
        self.undo_stack.append(Entry(f"canvas {width}x{height}", {}, [], snap, self.selection.snapshot(),
                                     resize=(before, after)))
        self.redo_stack.clear()
        return True

    # -- pencil / eraser strokes: one undo step per drag ---------------------------------------------------------
    def begin_stroke(self, colour: RGBA, from_last: bool = False) -> None:
        """Start a stroke. from_last: continue from where the previous stroke ended (Shift-click draws a line)."""
        self.end_stroke()
        start = self.last_paint if from_last else None
        self._stroke = {"colour": colour, "diff": {}, "records": [], "snap": self.selection.snapshot(), "last": start}

    def stroke_to(self, p: Point) -> list[Point]:
        """Paint from the last stroke point to p. Points off the image are not painted, so a drag that leaves the
        image paints only the part of its path that lies on it. Returns the pixels that changed."""
        s = self._stroke
        if s is None:
            return []
        pts = line(s["last"], p) if s["last"] else [p]
        s["last"] = p
        on_image = [q for q in pts if self.image.inside(*q)]
        if on_image:  # a Shift-click line starts from the last point on the image, never from outside it
            self.last_paint = on_image[-1]
        diff, recs = ops.paint(self.image, pts, s["colour"])
        self._count(diff)
        s["diff"] = ops.merge(s["diff"], diff)
        s["records"] += recs
        return list(diff)

    def end_stroke(self) -> bool:
        s, self._stroke = self._stroke, None
        if not s:
            return False
        label = "erase" if s["colour"][3] == 0 else "pencil"
        return self._push(label, s["diff"], ops.compact(s["records"]), s["snap"], counted=True)

    # -- saving ------------------------------------------------------------------------------------------------
    def encode(self) -> bytes:
        return png.encode(self.image.width, self.image.height, self.image.data)
