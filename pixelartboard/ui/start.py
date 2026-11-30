# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""Start screen, shown over the canvas until an image is open: open images, open a folder, or pick a recent set."""
from __future__ import annotations

import tkinter as tk

from .. import workset
from . import theme
from .keys import L


class StartScreen(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=theme.CANVAS_BG)
        self.app = app
        tk.Label(self, text="PixelArtBoard", bg=theme.CANVAS_BG, fg=theme.FG, font=app.fonts["bold"]).pack(pady=(0, 4))
        tk.Label(self, text="Open a folder of frames, or pick one or more images", bg=theme.CANVAS_BG,
                 fg=theme.MUTED).pack(pady=(0, 16))
        row = tk.Frame(self, bg=theme.CANVAS_BG)
        row.pack()
        theme.FlatButton(row, "Open Folder…", command=app.act_open_folder,
                         tip=L("Every PNG in a folder (or below it)  (Shift+Mod+O)")).pack(side="left", padx=6)
        theme.FlatButton(row, "Open Images…", command=app.act_open,
                         tip=L("One image (steps through its folder) or several  (Mod+O)")).pack(side="left", padx=6)
        theme.FlatButton(row, "New Image…", command=app.act_new_image,
                         tip=L("Transparent or filled with a colour, 1 to 4096 px a side  (Mod+N)")
                         ).pack(side="left", padx=6)
        self.recent_box = tk.Frame(self, bg=theme.CANVAS_BG)
        self.recent_box.pack(pady=(22, 0), fill="x")
        self.refresh()

    def refresh(self):
        for w in self.recent_box.winfo_children():
            w.destroy()
        recent = [e for e in self.app.settings.get("recent", []) if isinstance(e, dict)]
        if not recent:
            return
        tk.Label(self.recent_box, text="RECENT", bg=theme.CANVAS_BG, fg=theme.MUTED, font=self.app.fonts["head"],
                 anchor="w").pack(fill="x", pady=(0, 4))
        for e in recent:
            where = e.get("path") or ((e.get("paths") or [""])[0])
            b = theme.FlatButton(self.recent_box, workset.recent_label(e), command=lambda x=e: self.app.open_recent(x),
                                 tip=where, anchor="w")
            b.pack(fill="x", pady=1)

    def show(self):
        self.refresh()
        self.place(relx=0.5, rely=0.42, anchor="center")
        self.lift()

    def hide(self):
        self.place_forget()
