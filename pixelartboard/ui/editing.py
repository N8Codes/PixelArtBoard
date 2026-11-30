# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""Copy/cut/paste, flip, new image and canvas size. Mixed into App.

The clipboard is the app's own and lives as long as the window, so a part copied in one frame pastes into the
next frame at the same place."""
from __future__ import annotations

import tkinter as tk
from tkinter import colorchooser

from .. import transform
from ..document import Document
from ..image import CLEAR, to_hex
from . import theme
from .state import AppState


class EditActions(AppState):

    def act_copy(self, _e=None):
        clip = self.doc.copy_selection() if self.doc and self.doc.selection.points else None
        if clip:
            self.clip = clip
            self.flash(f"Copied {len(clip)} px  ·  Mod+V pastes at the same place, in any frame"
                       .replace("Mod+", "⌘" if self.is_mac else "Ctrl+"))

    def act_cut(self, _e=None):
        clip = self.doc.cut_selection() if self.doc and self.doc.selection.points else None
        if clip:
            self.clip = clip
            self.edited(f"Cut {len(clip)} px")

    def act_paste(self, _e=None):
        if not self.doc or not self.clip:
            return
        self.doc.paste(self.clip)
        self.edited(f"Pasted {len(self.doc.selection)} px  ·  drag it or use the arrows to place it")

    def act_flip_h(self, _e=None):
        self._flip(True)

    def act_flip_v(self, _e=None):
        self._flip(False)

    def _flip(self, horizontal):
        if not self.doc:
            return
        whole = not self.doc.selection.points
        if self.doc.flip(horizontal):
            self.edited(f"Flipped {'the image' if whole else 'the selection'} "
                        + ("horizontally" if horizontal else "vertically"))

    def act_new_image(self, _e=None):
        if not self.confirm_discard():
            return
        last = self.settings.get("new_size", [32, 32])
        size = ask_size(self, "New image", last, anchor=False, fill=True)
        if size:
            w, h, _, fill = size
            self.settings["new_size"] = [w, h]
            self.doc, self.work = Document.new(w, h, fill), None
            self.pinned = []  # pins belong to a project, and a new image has none until it is saved into one
            self.start.hide()
            self.show_file_label()
            self.titlebar.set_name(f"untitled  {w}×{h}")
            self.root.update_idletasks()
            self.canvas.fit()
            self.edited(f"New {w}×{h} image  ·  Mod+S asks where to save it".replace(
                "Mod+", "⌘" if self.is_mac else "Ctrl+"))

    def act_canvas_size(self, _e=None):
        if not self.doc:
            return
        img = self.doc.image
        size = ask_size(self, "Canvas size", [img.width, img.height], anchor=True)
        if size and self.doc.resize_canvas(*size[:3]):
            self.canvas.fit()
            self.edited(f"Canvas {size[0]}×{size[1]} (anchor {size[2]})  ·  the edit log restarts here")


def ask_size(app, title, initial, anchor, fill=False):
    """A small modal dialog: width, height, and where the old image sits (canvas size) or what the canvas starts
    filled with (new image). Returns (w, h, anchor, fill colour) or None."""
    w = tk.Toplevel(app.root, bg=theme.BG, padx=18, pady=14)
    w.title(title)
    w.transient(app.root)
    w.resizable(False, False)
    result = {}
    vars_ = []
    for row, (label, val) in enumerate((("Width", initial[0]), ("Height", initial[1]))):
        tk.Label(w, text=label, bg=theme.BG, fg=theme.FG).grid(row=row, column=0, sticky="w", pady=4)
        v = tk.StringVar(value=str(val))
        e = tk.Entry(w, textvariable=v, width=6, font=app.fonts["mono"], bg=theme.BTN, fg=theme.FG,
                     insertbackground=theme.FG, relief="flat", highlightthickness=1, highlightbackground=theme.LINE)
        e.grid(row=row, column=1, sticky="w", padx=8, ipady=4)
        vars_.append(v)
        if row == 0:
            e.focus_set()
            e.select_range(0, "end")
    where = tk.StringVar(value="c")
    if anchor:
        tk.Label(w, text="Keep the image at", bg=theme.BG, fg=theme.FG).grid(row=2, column=0, sticky="nw", pady=(10, 0))
        grid = tk.Frame(w, bg=theme.BG)
        grid.grid(row=2, column=1, sticky="w", padx=8, pady=(10, 0))
        for key, (cx, cy) in transform.ANCHORS.items():
            tk.Radiobutton(grid, variable=where, value=key, bg=theme.BG, activebackground=theme.BG,
                           selectcolor=theme.ACCENT, highlightthickness=0).grid(row=cy, column=cx)
    colour = {"v": CLEAR}
    if fill:
        tk.Label(w, text="Fill", bg=theme.BG, fg=theme.FG).grid(row=2, column=0, sticky="w", pady=(10, 0))
        choices = tk.Frame(w, bg=theme.BG)
        choices.grid(row=2, column=1, sticky="w", padx=8, pady=(10, 0))

        def show():
            c = colour["v"]
            clear_btn.set_selected(c[3] == 0)
            pick_btn.set_selected(c[3] != 0)
            pick_btn.configure(text="Colour…" if c[3] == 0 else "#" + to_hex(c))

        def pick():
            start = colour["v"] if colour["v"][3] else (255, 255, 255, 255)  # macOS shows black as an all-black wheel
            rgb, _hex = colorchooser.askcolor(color="#" + to_hex(start)[:6], parent=w)
            if rgb:
                r, g, b = (int(v) for v in rgb)
                colour["v"] = (r, g, b, 255)
                show()

        def clear():
            colour["v"] = CLEAR
            show()

        clear_btn = theme.FlatButton(choices, "Transparent", command=clear)
        clear_btn.pack(side="left", padx=(0, 4))
        pick_btn = theme.FlatButton(choices, "Colour…", command=pick, width=8)
        pick_btn.pack(side="left")
        show()
    info = tk.Label(w, text="1 to 4096 pixels", bg=theme.BG, fg=theme.MUTED)
    info.grid(row=3, column=0, columnspan=2, sticky="w", pady=(8, 8))

    def ok(_e=None):
        try:
            ww, hh = int(vars_[0].get()), int(vars_[1].get())
        except ValueError:
            info.configure(text="Whole numbers, please", fg=theme.WARN)
            return
        if not (1 <= ww <= 4096 and 1 <= hh <= 4096):
            info.configure(text="Each side must be 1 to 4096 pixels", fg=theme.WARN)
            return
        result["v"] = (ww, hh, where.get(), colour["v"])
        w.destroy()

    bar = tk.Frame(w, bg=theme.BG)
    bar.grid(row=4, column=0, columnspan=2, sticky="e")
    theme.FlatButton(bar, "Cancel", command=w.destroy).pack(side="left", padx=4)
    theme.FlatButton(bar, "OK", command=ok).pack(side="left")
    w.bind("<Return>", ok)
    w.bind("<KP_Enter>", ok)
    w.bind("<Escape>", lambda e: w.destroy())
    w.grab_set()
    app.root.wait_window(w)
    return result.get("v")
