# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""The main window: layout, menus, key bindings and the actions they call."""
from __future__ import annotations

import functools
import os
import sys
import tkinter as tk
from tkinter import messagebox

from .. import checks, project, selection, workset
from ..image import to_hex
from . import batchui, dialogs, keys, menus, theme
from .canvas import PixelCanvas
from .colours import ColourActions
from .editing import EditActions
from .extras import ExtraActions
from .files import FileActions
from .panels import STATUS_SEP, TOOLS, SidePanel, StatusBar, TitleBar
from .start import StartScreen


def longest_positions(image, original, show_checks, side=None):
    """The longest texts the status bar's position label can show for this document: the widest coordinates of the
    image, or of the original while O is held (it can be the larger after a canvas shrink), with an alpha hex and
    every check name, and the compared frame's when it sits beside."""
    w, h = max(image.width, original.width), max(image.height, original.height)
    out = [f"{w - 1}, {h - 1}  #ffffffff" + ("  " + " ".join(checks.CLASSES) if show_checks else "")]
    if side is not None:
        out.append(f"cmp {side.width - 1}, {side.height - 1}  #ffffffff")
    return out


class App(FileActions, EditActions, ColourActions, ExtraActions):
    def __init__(self, root: tk.Tk, args=None):
        """args: command-line paths (a folder, an image, or several images); None or [] shows the start screen."""
        self.root = root
        ws = root.tk.call("tk", "windowingsystem")
        self.is_mac = ws == "aqua"
        self.masks = keys.masks(ws)
        self.right_button, self.middle_button = keys.mouse_buttons(ws, tk.TkVersion)
        self.fonts = theme.setup_fonts(root)
        self.settings = project.load_settings()
        self.doc = None
        self.tool, self.prev_tool = "select", "select"
        self.colour, self.prev_colour = (0, 0, 0, 255), (255, 255, 255, 255)
        self.pinned: list[str] = []
        self.work = None
        self.clip = None
        self.compare, self.compare_path, self.compare_mode, self.show_checks = None, None, "off", False
        self.space_down = False
        self._jobs: dict[str, str] = {}

        root.title("PixelArtBoard")
        root.configure(bg=theme.BG)
        try:
            root.geometry(self.settings.get("geometry", "1280x860"))
        except tk.TclError:  # whatever the settings file says, the window still opens
            root.geometry("1280x860")
        root.minsize(760, 520)
        self.titlebar = TitleBar(root, self)
        self.titlebar.pack(fill="x")
        tk.Frame(root, height=1, bg=theme.LINE).pack(fill="x")
        self.status = StatusBar(root, self)
        self.status.pack(fill="x", side="bottom")
        tk.Frame(root, height=1, bg=theme.LINE).pack(fill="x", side="bottom")
        body = tk.Frame(root, bg=theme.BG)
        body.pack(fill="both", expand=True)
        self.side = SidePanel(body, self)
        self.side.pack(side="right", fill="y")
        self.controls = self.side.controls
        tk.Frame(body, width=1, bg=theme.LINE).pack(side="right", fill="y")
        self.canvas = PixelCanvas(body, self)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.canvas.show_grid = self.settings.get("grid", True)
        self.canvas.bg = tuple(self.settings["bg"]) if self.settings.get("bg") else None
        self.start = StartScreen(self.canvas, self)

        menus.build(self)
        self._bind_keys()
        root.protocol("WM_DELETE_WINDOW", self.quit)
        if self.is_mac:
            root.createcommand("tk::mac::Quit", self.quit)
            root.createcommand("tk::mac::ShowHelp", self.act_help)
        self.set_tool("select")
        self.controls.show_colour()
        if isinstance(args, str):
            args = [args]
        ws, first, problems = workset.from_args(list(args or []))
        if ws:
            root.after(50, lambda: self.open_path(first, work=ws))
        else:
            self.start.show()
        if problems:
            root.after(80, lambda: messagebox.showwarning("Not opened", "\n".join(problems), parent=root))
        self.update_status()

    # -- setup -------------------------------------------------------------------------------------------------
    def _bind_keys(self):
        typing_ok = {"undo", "redo", "save", "save_as", "open", "open_folder", "help", "quit"}
        for action, seqs, *_ in keys.KEYMAP:
            if action == "noop":
                continue
            fn = getattr(self, "act_" + action)
            handler = functools.partial(self._key, fn=fn, ok_while_typing=action in typing_ok)
            for seq in seqs:
                self.root.bind(seq, handler)
        for k in ("o", "O"):
            self.root.bind(f"<KeyRelease-{k}>", self._orig_up)
        self.root.bind("<KeyPress-space>", self._space_down)
        self.root.bind("<KeyRelease-space>", self._space_up)

    def _key(self, e, fn, ok_while_typing):
        if isinstance(e.widget, (tk.Entry, tk.Text)) and not ok_while_typing:
            return None
        fn(e)
        return "break"

    def act_export_log(self, _e=None):
        dialogs.export_log(self)

    def act_import_log(self, _e=None):
        dialogs.import_log(self)

    def act_batch_apply(self, _e=None):
        dialogs.import_log(self, frames=True)

    def act_replace_colour(self, _e=None):
        batchui.replace_colour(self)

    def act_help(self, _e=None):
        dialogs.show_help(self)

    def act_quit(self, _e=None):
        self.quit()

    def quit(self):
        if not self.confirm_discard():
            return
        self.settings["geometry"] = self.root.geometry()
        self.settings["grid"] = self.canvas.show_grid
        self.settings["bg"] = list(self.canvas.bg) if self.canvas.bg else None
        err = project.save_settings(self.settings)
        if err:  # the window is closing, so the terminal is the only place left to say it
            print(f"pixelartboard: settings not saved ({err})", file=sys.stderr)
        self.root.destroy()

    # -- tools and colours -------------------------------------------------------------------------------------
    PAINT_TOOLS = ("pencil", "eraser", "fill")

    def set_tool(self, tool):
        """Switching to a paint tool drops the selection: otherwise the swatch clicked to choose the paint colour
        would fill the squares still selected. The select tools and the eyedropper keep it (pick, then Enter)."""
        if tool == "picker" and self.tool != "picker":
            self.prev_tool = self.tool
        if tool in self.PAINT_TOOLS and self.doc and self.doc.selection.points:
            self.act_select_none()
        self.tool = tool
        self.controls.show_tool(tool)
        self.canvas.cv.configure(cursor="pencil" if tool == "pencil" else "crosshair")
        label, key = next((lab, k) for t, lab, k in TOOLS if t == tool)
        self.flash(f"{label}  ({key})", hint=True)  # how it works: its button's tooltip

    def restore_tool(self):
        self.set_tool(self.prev_tool if self.prev_tool != "picker" else "select")

    # -- actions bound to keys ---------------------------------------------------------------------------------
    def act_tool_select(self, _e=None): self.set_tool("select")
    def act_tool_magic(self, _e=None): self.set_tool("magic")
    def act_tool_lasso(self, _e=None): self.set_tool("lasso")
    def act_tool_pencil(self, _e=None): self.set_tool("pencil")
    def act_tool_eraser(self, _e=None): self.set_tool("eraser")
    def act_tool_fill(self, _e=None): self.set_tool("fill")
    def act_tool_picker(self, _e=None): self.set_tool("picker")

    def act_select_all(self, _e=None):
        if self.doc:
            img = self.doc.image
            self.doc.selection.replace(selection.rect((0, 0), (img.width - 1, img.height - 1), img.width, img.height))
            self.canvas.request()
            self.selection_changed()

    def act_select_none(self, _e=None):
        if self.doc:
            self.doc.selection.clear()
            self.canvas.request()
            self.selection_changed()

    def act_fill(self, _e=None):
        if self.doc and self.doc.selection.points and self.doc.fill_selection(self.colour):
            self.edited(f"{len(self.doc.selection)} px to #{to_hex(self.colour)}")

    def act_remove(self, _e=None):
        if self.doc and self.doc.selection.points and self.doc.remove_selection():
            self.edited(f"Removed {len(self.doc.selection)} px")

    def _move(self, e, direction):
        if not self.doc or not self.doc.selection.points:
            return
        empty = bool(e is not None and e.state & self.masks[2])
        self.doc.move_selection(direction, leave_empty=empty)
        self.edited(f"Moved {direction} one" + (", left empty" if empty else ", filled from behind"))

    def act_move_north(self, e=None): self._move(e, "north")
    def act_move_south(self, e=None): self._move(e, "south")
    def act_move_west(self, e=None): self._move(e, "west")
    def act_move_east(self, e=None): self._move(e, "east")

    def act_swap_colours(self, _e=None):
        self.swap_colours()

    def act_focus_hex(self, _e=None):
        self.controls.hex.focus_set()
        self.controls.hex.select_range(0, "end")

    def act_undo(self, _e=None):
        if self.doc and self.doc.undo():
            self.edited("Undo")

    def act_redo(self, _e=None):
        if self.doc and self.doc.redo():
            self.edited("Redo")

    def act_orig_down(self, _e=None):
        self._cancel("orig")
        if not self.canvas.show_original and self.doc:
            self.canvas.show_original = True
            self.canvas.request()
            self.flash("Showing the original (release O)", hint=True)

    def _orig_up(self, _e=None):
        # X11 auto-repeat sends release+press pairs while held: wait a moment before treating it as released
        self._later("orig", 90, self._orig_off)

    def _orig_off(self):
        self.canvas.show_original = False
        self.canvas.request()
        self.flash("", hint=True)

    def _space_down(self, e):
        if isinstance(e.widget, (tk.Entry, tk.Text)):
            return None
        self._cancel("space")
        self.space_down = True
        self.canvas.cv.configure(cursor="fleur")
        return "break"

    def _space_up(self, _e):
        self._later("space", 90, self._space_off)

    def _space_off(self):
        self.space_down = False
        self.canvas.cv.configure(cursor="crosshair")

    def act_zoom_in(self, _e=None): self.canvas.step_zoom(1)
    def act_zoom_out(self, _e=None): self.canvas.step_zoom(-1)
    def act_zoom_fit(self, _e=None): self.canvas.fit()

    def act_toggle_grid(self, _e=None):
        self.canvas.show_grid = not self.canvas.show_grid
        self.canvas.request()

    def act_toggle_marks(self, _e=None):
        self.canvas.show_marks = not self.canvas.show_marks
        self.canvas.request()

    def act_toggle_bg(self, _e=None):
        self.canvas.bg = None if self.canvas.bg else tuple(self.settings.get("bg_solid", (43, 45, 49)))
        self.canvas.request()

    def apply_records(self, records, label):
        if self.doc and self.doc.apply_records(records, label):
            self.edited(f"Applied {len(records)} edits (one undo step)")
        else:
            self.flash("Those edits change nothing on this image")

    # -- refresh -----------------------------------------------------------------------------------------------
    def _later(self, key, ms, fn):
        self._cancel(key)
        self._jobs[key] = self.root.after(ms, fn)

    def _cancel(self, key):
        job = self._jobs.pop(key, None)
        if job:
            self.root.after_cancel(job)

    def edited(self, msg=None):
        self.invalidate_checks()
        self.canvas.request()
        self.side.refresh_palette()
        if msg:
            self.flash(msg)
        self.update_status()

    def selection_changed(self):
        doc = self.doc
        if doc is None:
            return
        n = len(doc.selection)
        if n == 1:
            (p,) = doc.selection.points
            c = doc.image.get(*p)
            self.flash(f"Selected {p[0]}, {p[1]}  {'empty' if c[3] == 0 else '#' + to_hex(c)}", hint=True)
        else:
            self.flash(f"{n} px selected" if n else "", hint=True)

    def flash(self, msg, hint=False, warn=False):
        self.status.msg.configure(text=msg, fg=theme.WARN if warn else theme.MUTED if hint else theme.FG)
        if not hint:
            self._later("flash", 5000, lambda: self.status.msg.configure(fg=theme.MUTED))

    def refresh_preview(self):
        self.side.refresh_preview()

    def update_status(self):
        doc = self.doc
        cv = self.canvas
        img = (doc.original if cv.show_original else doc.image) if doc else None
        if doc:
            side = self.compare if self.compare_mode == "side" else None
            self.status.fit_pos(longest_positions(doc.image, doc.original, self.show_checks, side))
        if doc and img and cv.hover and img.inside(*cv.hover):  # the image shown: the original can be smaller
            c = img.get(*cv.hover)
            hit = self.hit_class(cv.hover)
            self.status.set_pos(f"{cv.hover[0]}, {cv.hover[1]}  {'empty' if c[3] == 0 else '#' + to_hex(c)}"
                                + (f"  {hit}" if hit else ""), c)
        elif doc and cv.hover and self.compare_status(cv.hover):
            self.status.set_pos(*self.compare_status(cv.hover))
        else:
            self.status.set_pos("")
        if not doc:
            self.status.right.configure(text="")
            return
        n = len(doc.net())
        bits = [f"{cv.zoom}x", f"{doc.image.width}×{doc.image.height}", f"{n} changed px" if n else "no changes"]
        if doc.dirty:
            bits.append("unsaved")
        self.status.fit_counts(doc.image.width, doc.image.height)
        self.status.right.configure(text=STATUS_SEP.join(bits), fg=theme.WARN if doc.dirty else theme.MUTED)
        name = os.path.basename(doc.path or "untitled.png")
        self.root.title(f"{name}{' •' if doc.dirty else ''} — PixelArtBoard")
