# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""Help window and the edit log export / import windows."""
from __future__ import annotations

import contextlib
import os
import tkinter as tk
from tkinter import filedialog, messagebox
from typing import Any

from .. import NOTICE, editlog, project
from . import batchui, theme
from .keys import help_rows


def _window(app, title, geometry):
    w = tk.Toplevel(app.root, bg=theme.BG)
    w.title(title)
    w.geometry(geometry)
    w.transient(app.root)
    w.bind("<Escape>", lambda e: w.destroy())
    return w


def _text(master, app, height=18):
    t = tk.Text(master, bg=theme.CANVAS_BG, fg=theme.FG, insertbackground=theme.FG, relief="flat", wrap="none",
                font=app.fonts["mono"], padx=10, pady=8, height=height, highlightthickness=0,
                selectbackground=theme.ACCENT)
    return t


def show_help(app):
    if getattr(app, "_help", None) and app._help.winfo_exists():
        app._help.lift()
        return
    w = app._help = _window(app, "PixelArtBoard shortcuts", "640x720")
    t = tk.Text(w, bg=theme.BG, fg=theme.FG, relief="flat", wrap="word", padx=18, pady=14, highlightthickness=0,
                font=app.fonts["base"], spacing1=2, spacing3=2)
    t.tag_configure("group", foreground=theme.MUTED, font=app.fonts["head"], spacing1=12)
    t.tag_configure("key", foreground=theme.ACCENT, font=app.fonts["mono"])
    t.tag_configure("text", lmargin1=0)
    width = max(len(k) for _, k, _ in help_rows()) + 2
    group = None
    for g, keys, text in help_rows():
        if g != group:
            t.insert("end", ("\n" if group else "") + g.upper() + "\n", "group")
            group = g
        t.insert("end", keys.ljust(width), "key")
        t.insert("end", text + "\n", "text")
    t.insert("end", "\nABOUT\n", "group")
    t.insert("end", NOTICE + "\n", "text")
    t.configure(state="disabled")
    t.pack(fill="both", expand=True)


def export_log(app):
    doc = app.doc
    if doc is None:
        return
    name = os.path.basename(doc.path or "untitled.png")
    w = _window(app, "Export edit log", "760x520")
    bar = tk.Frame(w, bg=theme.PANEL, padx=10, pady=8)
    bar.pack(fill="x")
    t = _text(w, app)
    t.pack(fill="both", expand=True)
    state = {"fmt": app.settings.get("export_format", "text")}
    builders = {
        "text": ("Text", lambda: editlog.to_text(doc.records(), name), ".txt"),
        "json": ("JSON patch", lambda: editlog.to_json(doc.net(), name), ".json"),
        "py": ("PIXEL_EDITS", lambda: editlog.to_pixel_edits(doc.net(), editlog.dir_key(doc.path or name)), ".py"),
    }
    buttons: dict[str, theme.FlatButton] = {}

    def show(fmt):
        state["fmt"] = app.settings["export_format"] = fmt
        for k, b in buttons.items():
            b.set_selected(k == fmt)
        t.configure(state="normal")
        t.delete("1.0", "end")
        t.insert("1.0", builders[fmt][1]())
        t.configure(state="disabled")

    def copy():
        app.root.clipboard_clear()
        app.root.clipboard_append(t.get("1.0", "end-1c"))
        info.configure(text="Copied. Paste it into a chat, an issue or a build script.")

    def save():
        ext = builders[state["fmt"]][2]
        base = os.path.splitext(name)[0] + "_edits" + ext
        p = filedialog.asksaveasfilename(parent=w, initialfile=base, defaultextension=ext,
                                         initialdir=os.path.dirname(doc.path) if doc.path else None)
        if not p:
            return
        try:
            project.write_text(p, t.get("1.0", "end-1c"))
        except OSError as exc:
            messagebox.showerror("Save failed", f"The edit log was not saved.\n\n{exc}", parent=w)
            info.configure(text="Not saved: " + str(exc), fg=theme.WARN)
            return
        info.configure(text="Saved " + p, fg=theme.MUTED)

    for key, (label, _b, _e) in builders.items():
        buttons[key] = theme.FlatButton(bar, label, command=lambda k=key: show(k))
        buttons[key].pack(side="left", padx=(0, 4))
    theme.FlatButton(bar, "Save…", command=save).pack(side="right")
    theme.FlatButton(bar, "Copy", command=copy).pack(side="right", padx=4)
    n = len(doc.net())
    since = "since the canvas was resized" if doc.resized else "since open"
    info = tk.Label(w, text=f"{n} pixel{'s' if n != 1 else ''} changed {since}. Text keeps your moves as moves; "
                    "JSON and PIXEL_EDITS hold the net result.", bg=theme.BG, fg=theme.MUTED, anchor="w",
                    padx=10, pady=6)
    info.pack(fill="x")
    show(state["fmt"] if state["fmt"] in builders else "text")


def import_log(app, frames=False):
    doc = app.doc
    if doc is None:
        return
    w = _window(app, "Apply edit log to frames" if frames else "Import edit log", "760x560")
    tk.Label(w, text="Paste lines like  35, 49 to #000000  ·  59, 58 remove  ·  33, 45 move east one   "
             "(or a JSON patch / PIXEL_EDITS dict)", bg=theme.BG, fg=theme.MUTED, anchor="w", padx=10,
             pady=8).pack(fill="x")
    t = _text(w, app)
    t.pack(fill="both", expand=True)
    bar = tk.Frame(w, bg=theme.PANEL, padx=10, pady=8)
    bar.pack(fill="x", side="bottom")
    info = tk.Label(w, text="", bg=theme.BG, fg=theme.MUTED, anchor="w", justify="left", padx=10, pady=6)
    info.pack(fill="x", side="bottom")
    name = os.path.basename(doc.path or "untitled.png")
    key = editlog.dir_key(doc.path or name)  # picks this image's frame out of a multi-frame PIXEL_EDITS dict
    state: dict[str, Any] = {"records": [], "frames": None, "left_out": 0}

    def check(_e=None):
        text = t.get("1.0", "end-1c")
        recs, bad = editlog.parse(text, key)
        frames = state["frames"] = editlog.frames_for_batch(text)
        w_, h_ = doc.image.width, doc.image.height
        oob = editlog.out_of_bounds(recs, w_, h_)
        state["records"] = [r for r in recs if 0 <= r["x"] < w_ and 0 <= r["y"] < h_]
        msg = f"{len(state['records'])} edit{'s' if len(state['records']) != 1 else ''} ready."
        warn = bool(bad or oob)
        state["left_out"] = len(bad) + len(oob)
        if frames and recs:
            msg += f"  Frame {key!r} of {len(frames)}; Apply to frames gives each file its own frame."
        if bad:
            msg += f"  {len(bad)} line{'s' if len(bad) != 1 else ''} not understood: " + \
                   "; ".join((f"line {n}: " if n else "") + s.strip()[:60] for n, s in bad[:4]) + \
                   (" …" if len(bad) > 4 else "")
        if oob:
            msg += f"  {len(oob)} outside the {w_}x{h_} image, skipped."
        made_for = editlog.json_file(text)
        if made_for and os.path.basename(made_for) != name:
            msg += f"  This log was made for {made_for}, not {name}."
            warn = True
        info.configure(text=msg, fg=theme.WARN if warn else theme.MUTED)

    def load():
        p = filedialog.askopenfilename(parent=w, filetypes=[("Edit logs", "*.txt *.json *.py"), ("All files", "*")],
                                       initialdir=os.path.dirname(doc.path) if doc.path else None)
        if not p:
            return
        try:
            with open(p, encoding="utf-8") as fh:
                text = fh.read()
        except UnicodeDecodeError:
            info.configure(text=f"Cannot read {os.path.basename(p)}: not a UTF-8 text file", fg=theme.WARN)
            return
        except OSError as exc:
            info.configure(text=f"Cannot read {os.path.basename(p)}: {exc}", fg=theme.WARN)
            return
        t.delete("1.0", "end")
        t.insert("1.0", text)
        check()

    def paste():
        with contextlib.suppress(tk.TclError):
            t.insert("insert", app.root.clipboard_get())
        check()

    def go_ahead():
        """Lines that were not understood or fall outside the image are never left out without a yes."""
        n = state["left_out"]
        return not n or messagebox.askokcancel(
            "Some lines will not be applied",
            f"{n} line{'s' if n != 1 else ''} cannot be applied (listed in the window: not understood, or outside "
            f"the image). Apply the {len(state['records'])} readable edits without them?", parent=w)

    def apply():
        if not batchui.still_open(app, doc, w):
            return
        check()
        if state["records"] and go_ahead():
            app.apply_records(state["records"], f"import {len(state['records'])} edits")
            if state["left_out"]:
                app.flash(f"Applied {len(state['records'])} edits; {state['left_out']} lines left out", warn=True)
            w.destroy()

    def to_frames():
        if not batchui.still_open(app, doc, w):
            return
        check()
        if (state["records"] or state["frames"]) and go_ahead() and batchui.apply_to_frames(
                app, state["records"], w, state["frames"]):
            w.destroy()

    t.bind("<KeyRelease>", check)
    theme.FlatButton(bar, "Load file…", command=load).pack(side="left")
    theme.FlatButton(bar, "Paste", command=paste).pack(side="left", padx=4)
    if frames:
        theme.FlatButton(bar, "Choose frames and apply…", command=to_frames).pack(side="right")
    else:
        theme.FlatButton(bar, "Apply", command=apply).pack(side="right")
        theme.FlatButton(bar, "Apply to frames…", command=to_frames).pack(side="right", padx=4)
    theme.FlatButton(bar, "Cancel", command=w.destroy).pack(side="right", padx=4)
    check()  # the box starts empty: what is on the clipboard goes in only when you press Paste
    t.focus_set()
