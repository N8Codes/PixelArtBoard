# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""Replace a colour (image / folder / chosen files) and apply an edit log to several frames.

Multi-file writes always show a dry-run report first and ask before writing. The open image is edited in memory
(one undo step, saved when you save); every other file is written to disk with its first-version backup.
"""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import filedialog, messagebox

from .. import batch, ops
from ..image import parse_hex, to_hex
from . import theme


def still_open(app, doc, window) -> bool:
    """A tool window works on the image it was opened for. The main window stays usable meanwhile, so if another
    image has been opened since, nothing is applied: say so and close the window."""
    if app.doc is doc:
        return True
    app.flash("Another image was opened, so that window closed without changing anything: open it again", warn=True)
    window.destroy()
    return False


def _others(app, paths):
    return batch.split_open(list(paths), app.doc.path if app.doc else None)


def _confirm_and_write(app, parent, title, plan, run_write, apply_open, open_count):
    """plan: dry-run results for the other files. Ask, then write them and apply to the open image."""
    head = batch.report(plan, "Will change")
    if open_count:
        head = f"Open image: {open_count} px (in memory, undoable, saved when you save)\n" + head
    if not any(r.changed for r in plan) and not open_count:
        messagebox.showinfo(title, "Nothing to change.\n\n" + head, parent=parent)
        return False
    if not messagebox.askokcancel(title, head + "\n\nOther files are written now (each keeps a hidden .bak of its "
                                  "first version). Continue?", parent=parent):
        return False
    done = run_write()
    errors = [r for r in done if r.error]
    if apply_open:
        apply_open()
    app.flash(f"{title}: {sum(r.changed for r in done) + open_count} px in "
              f"{sum(1 for r in done if r.changed) + (1 if open_count else 0)} files"
              + (f", {len(errors)} failed" if errors else ""), warn=bool(errors))
    if errors:
        messagebox.showwarning(title, batch.report(done, "Changed"), parent=parent)
    return True


def replace_colour(app):
    doc = app.doc
    if doc is None:
        return
    w = tk.Toplevel(app.root, bg=theme.BG, padx=16, pady=14)
    w.title("Replace colour")
    w.transient(app.root)
    w.bind("<Escape>", lambda e: w.destroy())
    fields = {}
    rows = (("from", "Replace", app.default_replace_from()), ("to", "with", app.colour))
    for row, (key, label, c) in enumerate(rows):
        tk.Label(w, text=label, bg=theme.BG, fg=theme.FG).grid(row=row, column=0, sticky="w", pady=4)
        var = tk.StringVar(value="#" + to_hex(c))
        e = tk.Entry(w, textvariable=var, width=11, font=app.fonts["mono"], bg=theme.BTN, fg=theme.FG,
                     insertbackground=theme.FG, relief="flat", highlightthickness=1, highlightbackground=theme.LINE)
        e.grid(row=row, column=1, sticky="w", padx=8, ipady=4)
        chip = tk.Canvas(w, width=22, height=22, bg=theme.BG, highlightthickness=0)
        chip.grid(row=row, column=2)
        fields[key] = (var, chip)
    scope = tk.StringVar(value="image")
    in_set = len(app.work.paths) if app.work else 0
    for i, (val, text) in enumerate((("image", "This image (undoable)"), ("folder", f"All {in_set} images in the set"),
                                     ("files", "Chosen files…"))):
        tk.Radiobutton(w, text=text, variable=scope, value=val, bg=theme.BG, fg=theme.FG, selectcolor=theme.BTN,
                       activebackground=theme.BG, activeforeground=theme.FG, highlightthickness=0
                       ).grid(row=2 + i, column=0, columnspan=3, sticky="w")
    info = tk.Label(w, text="", bg=theme.BG, fg=theme.MUTED, justify="left", anchor="w")
    info.grid(row=5, column=0, columnspan=3, sticky="w", pady=(8, 8))

    def colours():
        a, b = parse_hex(fields["from"][0].get()), parse_hex(fields["to"][0].get())
        for key, c in (("from", a), ("to", b)):
            chip = fields[key][1]
            chip.delete("all")
            if c:
                chip.create_rectangle(1, 1, 21, 21, fill="#{:02x}{:02x}{:02x}".format(*c[:3]), outline=theme.LINE)
        return a, b

    def preview(*_):
        a, b = colours()
        if not a or not b:
            info.configure(text="Use #rrggbb for both colours", fg=theme.WARN)
            return
        n = ops.count_colour(doc.image, a)  # the same matching as the replace itself
        info.configure(text=f"{n} px of #{to_hex(a)} in this image", fg=theme.MUTED)

    def go():
        if not still_open(app, doc, w):
            return None
        a, b = colours()
        if not a or not b:
            return preview()
        if scope.get() == "image":
            if doc.replace_colour(a, b):
                app.edited(f"Replaced #{to_hex(a)} with #{to_hex(b)}")
            else:
                app.flash(f"No #{to_hex(a)} in this image")
            return w.destroy()
        if scope.get() == "folder":
            paths = list(app.work.paths) if app.work else []
        else:
            paths = list(filedialog.askopenfilenames(parent=w, filetypes=[("PNG images", "*.png *.PNG")],
                                                    initialdir=os.path.dirname(doc.path) if doc.path else None))
        if not paths:
            return
        others, has_open = _others(app, paths)
        open_n = ops.count_colour(doc.image, a) if has_open else 0
        ok = _confirm_and_write(
            app, w, "Replace colour", batch.replace_colour(others, a, b),
            lambda: batch.replace_colour(others, a, b, write=True),
            (lambda: doc.replace_colour(a, b) and app.edited()) if open_n else None, open_n)
        if ok:
            w.destroy()

    for key in fields:
        fields[key][0].trace_add("write", preview)
    bar = tk.Frame(w, bg=theme.BG)
    bar.grid(row=6, column=0, columnspan=3, sticky="e")
    theme.FlatButton(bar, "Cancel", command=w.destroy).pack(side="left", padx=4)
    theme.FlatButton(bar, "Replace", command=go).pack(side="left")
    preview()


def apply_to_frames(app, records, parent, frames=None):
    """Apply records to several chosen PNGs (with `frames`, a multi-frame PIXEL_EDITS dict, each file gets its own
    frame and `records` is the open image's). Returns True when something was written or applied."""
    doc = app.doc
    paths = filedialog.askopenfilenames(parent=parent, title="Apply the edit log to these frames",
                                        filetypes=[("PNG images", "*.png *.PNG")],
                                        initialdir=os.path.dirname(doc.path) if doc and doc.path else None)
    if not paths:
        return False
    others, has_open = _others(app, list(paths))
    open_n = 0
    if has_open:
        probe = doc.image.copy()
        inside = [r for r in records if 0 <= r["x"] < probe.width and 0 <= r["y"] < probe.height]
        open_n = len(ops.replay(probe, inside))
    return _confirm_and_write(
        app, parent, "Apply edit log", batch.apply_log(others, records, frames=frames),
        lambda: batch.apply_log(others, records, write=True, frames=frames),
        (lambda: app.apply_records(records, "import to frames")) if open_n else None, open_n)
