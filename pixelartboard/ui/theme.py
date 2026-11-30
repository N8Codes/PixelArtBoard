# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""Dark neutral theme and the two small widgets everything else is built from (flat button, tooltip).
tk.Label-based buttons because tk.Button ignores colours on macOS."""
from __future__ import annotations

import contextlib
import tkinter as tk
import tkinter.font as tkfont

BG = "#1f2023"
PANEL = "#26282c"
CANVAS_BG = "#17181a"
FG = "#dcdee2"
MUTED = "#8d929a"
LINE = "#34373c"
BTN = "#30333a"
BTN_HOVER = "#3b3f47"
ACCENT = "#4c8dff"
ACCENT_FG = "#ffffff"
GRID = "#55585e"
GRID_5 = "#c8aa50"  # the stronger line every 5 px
SELECT = "#ffe600"
MARK = "#ff3fd0"  # corner mark on every changed pixel
HOVER = "#ffffff"
WARN = "#ffb454"


def setup_fonts(root: tk.Tk) -> dict:
    base = tkfont.nametofont("TkDefaultFont")
    size = 13 if root.tk.call("tk", "windowingsystem") == "aqua" else 10
    base.configure(size=size)
    mono = tkfont.nametofont("TkFixedFont").copy()
    mono.configure(size=size)
    small = base.copy()
    small.configure(size=size - 2)
    bold = base.copy()
    bold.configure(weight="bold")
    head = base.copy()
    head.configure(size=size - 3, weight="bold")
    return {"base": base, "mono": mono, "small": small, "bold": bold, "head": head}


class Tooltip:
    def __init__(self, widget: tk.Widget, text: str):
        self.widget, self.text = widget, text
        self.tip: tk.Toplevel | None = None
        self.job: str | None = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")
        widget.bind("<Destroy>", self._hide, add="+")  # a pending tip must not fire after its widget is gone

    def _schedule(self, _e=None):
        self._cancel()
        self.job = self.widget.after(450, self._show)

    def _cancel(self):
        if self.job:
            with contextlib.suppress(tk.TclError):  # the widget may be on its way out
                self.widget.after_cancel(self.job)
            self.job = None

    def _show(self):
        if self.tip or not self.text:
            return
        x = self.widget.winfo_rootx() + 4
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
        self.tip = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        tk.Label(tw, text=self.text, bg="#000000", fg=FG, padx=7, pady=3, justify="left").pack()

    def _hide(self, _e=None):
        self._cancel()
        if self.tip:
            with contextlib.suppress(tk.TclError):  # destroyed along with its widget already
                self.tip.destroy()
            self.tip = None


class FlatButton(tk.Label):
    """A flat, padded, keyboard-free button. `selected` shows the accent (active tool)."""

    def __init__(self, master, text, command=None, tip=None, width=None, **kw):
        super().__init__(master, text=text, bg=BTN, fg=FG, padx=10, pady=6, cursor="hand2",
                         **({"width": width} if width else {}), **kw)
        self.command, self._selected, self._hover = command, False, False
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self.bind("<ButtonRelease-1>", self._click)
        if tip:
            Tooltip(self, tip)

    def _click(self, e):
        if self.command and 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height():
            self.command()

    def _set_hover(self, on):
        self._hover = on
        self._paint()

    def set_selected(self, on: bool):
        self._selected = on
        self._paint()

    def _paint(self):
        if self._selected:
            self.configure(bg=ACCENT, fg=ACCENT_FG)
        else:
            self.configure(bg=BTN_HOVER if self._hover else BTN, fg=FG)


def separator(master) -> tk.Frame:
    return tk.Frame(master, width=1, height=24, bg=LINE)
