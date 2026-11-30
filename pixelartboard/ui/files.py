# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""Opening, stepping through and saving images. Mixed into App.

What previous/next steps through is the working set: a folder, the images you picked, or one image's folder.
"""
from __future__ import annotations

import functools
import os
import tkinter as tk
from tkinter import filedialog, messagebox

from .. import png, project, workset
from ..document import Document
from ..workset import WorkingSet
from .state import AppState

SET_MENU_MAX = 60  # entries in the file-name menu; a bigger set shows the ones around the current image


class FileActions(AppState):

    def open_path(self, path, keep_view=False, work=None, report=True):
        """Open one image. `work` replaces the working set; otherwise the current set is kept if it holds the
        image, else the image's folder becomes the set. report=False: a file that cannot be read returns False
        without a dialog (the caller says what it skipped)."""
        try:
            doc = Document.open(path)
        except (OSError, png.PngError) as exc:
            if report:
                messagebox.showerror("Cannot open", f"{os.path.basename(path)}\n\n{exc}", parent=self.root)
            return False
        if work is not None:
            self.work = work
        elif self.work is None or path not in self.work:
            self.work = WorkingSet.of_image(path)
        same_size = self.doc and (self.doc.image.width, self.doc.image.height) == (doc.image.width, doc.image.height)
        self.doc = doc
        self.start.hide()
        self.settings["last_dir"] = os.path.dirname(os.path.abspath(path))
        self.settings["recent"] = workset.add_recent(self.settings.get("recent", []), self.work.to_recent(doc.path))
        self.pinned = project.load_pinned(path)
        self.show_file_label()
        if keep_view and same_size:
            self.canvas.request()
        else:
            self.root.update_idletasks()
            self.canvas.fit()
        self.side.refresh_palette()
        self.invalidate_checks()
        self.edited()
        warnings = []
        if work is not None and work.truncated:  # every way of opening a new set comes through here
            warnings.append(f"Stopped at {len(work)} images: open a smaller folder to see the rest")
        problem = project.project_problem(path)
        if problem:
            warnings.append(problem)
        notes = warnings + ([f"Opened {doc.source_format}; saving writes 8-bit RGBA"]
                            if doc.source_format != "8-bit RGBA" else [])
        if notes:
            self.flash("  ·  ".join(notes), warn=bool(warnings))
        return True

    def open_set(self, ws, first=None):
        if not ws or not ws.paths:
            self.flash("No PNG images there, or the folder cannot be read", warn=True)
            return False
        if not self.confirm_discard():
            return False
        return self.open_path(first or ws.paths[0], keep_view=bool(self.doc), work=ws)

    def show_start(self):
        """Back to the start screen (asks first if there are unsaved changes)."""
        if not self.confirm_discard():
            return
        self.doc, self.work = None, None
        self.show_file_label()
        self.side.refresh_palette()
        self.canvas.request()
        self.update_status()
        self.root.title("PixelArtBoard")
        self.start.show()

    def show_file_label(self):
        text = self.work.label(self.doc.path) if self.work and self.doc else ""
        if self.work and self.doc and self.work.kind == "files":
            text += "  (picked)"
        self.titlebar.set_name(text)

    def confirm_discard(self):
        if self.doc:
            self.doc.end_stroke()  # a stroke still being dragged is an unsaved change too
        if not self.doc or not self.doc.dirty:
            return True
        name = os.path.basename(self.doc.path or "untitled.png")
        ans = messagebox.askyesnocancel("Unsaved changes", f"Save changes to {name}?", parent=self.root)
        if ans is None:
            return False
        return self.act_save() if ans else True

    def _start_dir(self):
        return os.path.dirname(self.doc.path) if self.doc and self.doc.path else self.settings.get("last_dir")

    def act_open(self, _e=None):
        """Pick one image (its folder becomes the set) or several (they become the set, in the order listed)."""
        if not self.confirm_discard():
            return
        picked = list(filedialog.askopenfilenames(parent=self.root, title="Open images", initialdir=self._start_dir(),
                                                  filetypes=[("PNG images", "*.png *.PNG")]) or [])
        if len(picked) == 1:
            self.open_path(picked[0], work=WorkingSet.of_image(picked[0]))
        elif picked:
            self.open_path(picked[0], work=WorkingSet.files(picked))

    def act_open_folder(self, _e=None):  # open_set asks about unsaved changes once a folder is chosen
        d = filedialog.askdirectory(parent=self.root, title="Open a folder of images", initialdir=self._start_dir(),
                                    mustexist=True)
        if d:
            self.open_set(WorkingSet.folder(d))

    def open_recent(self, entry):
        ws, cur = workset.from_recent(entry)
        if ws is None:
            self.settings["recent"] = [e for e in self.settings.get("recent", []) if e is not entry]
            self.start.refresh()
            self.flash(f"{workset.recent_label(entry)} is no longer there", warn=True)
            return False
        return self.open_set(ws, cur)

    def _step_image(self, step):
        if not self.doc or not self.doc.path or not self.work:
            return
        here = self.doc.path
        nxt = self.work.step(here, step)
        if not nxt or not self.confirm_discard():
            return
        # an unreadable frame is skipped, not a wall: stepping carries on past it and says what it skipped
        skipped: list[str] = []
        while nxt and nxt != here and nxt not in skipped:
            if self.open_path(nxt, keep_view=True, report=False):
                if skipped:
                    self.flash("Skipped " + ", ".join(os.path.basename(p) for p in skipped)
                               + ": cannot read " + ("it" if len(skipped) == 1 else "them"), warn=True)
                return
            skipped.append(nxt)
            nxt = self.work.step(nxt, step)
        names = "\n".join(os.path.basename(p) for p in skipped)
        messagebox.showerror("Cannot open", f"No other image in the set can be read:\n\n{names}", parent=self.root)

    def act_prev_image(self, _e=None):
        self._step_image(-1)

    def act_next_image(self, _e=None):
        self._step_image(1)

    def show_set_menu(self, widget):
        """Click on the file name: jump to any image in the set."""
        if not self.work or not self.doc or not self.doc.path:
            return
        m = tk.Menu(self.root, tearoff=False)
        paths = self.work.paths
        here = self.work.position(self.doc.path)[0] - 1
        lo = max(0, min(here - SET_MENU_MAX // 2, len(paths) - SET_MENU_MAX))
        shown = paths[lo:lo + SET_MENU_MAX]
        if lo:
            m.add_command(label=f"… {lo} earlier", state="disabled")
        for p in shown:
            name = os.path.relpath(p, self.work.root) if self.work.root and self.work.kind == "folder" else \
                os.path.basename(p)
            m.add_command(label=("● " if p == self.doc.path else "    ") + name,
                          command=functools.partial(self._jump_to, p))
        if lo + len(shown) < len(paths):
            m.add_command(label=f"… {len(paths) - lo - len(shown)} more", state="disabled")
        m.add_separator()
        m.add_command(label="Open Images…", command=self.act_open)
        m.add_command(label="Open Folder…", command=self.act_open_folder)
        m.tk_popup(widget.winfo_rootx(), widget.winfo_rooty() + widget.winfo_height())

    def _jump_to(self, path):
        if self.confirm_discard():
            self.open_path(path, keep_view=True)

    # -- saving ------------------------------------------------------------------------------------------------
    def _write(self, path):
        if self.doc is None:
            return False
        self.doc.end_stroke()  # save what is on screen, and count it as saved
        try:
            bak = project.save_png(path, self.doc.encode())
        except OSError as exc:
            messagebox.showerror("Save failed", str(exc), parent=self.root)
            return False
        old, self.doc.path = self.doc.path, path
        self.doc.mark_saved()
        pin_problem = None
        if old is None or project.project_file(old) != project.project_file(path):
            pin_problem = self._adopt_pins(path, keep=old is None)
        if self.work is None or path not in self.work:  # a new image, or Save As somewhere else
            self.work = WorkingSet.of_image(path)
        msg = f"Saved {os.path.basename(path)}"
        if bak:
            msg += f" · first version kept as {os.path.basename(bak)}"
        if self.doc.source_format != "8-bit RGBA":
            msg += f" · written as 8-bit RGBA (was {self.doc.source_format})"
        if pin_problem:
            msg += f" · pinned swatches not saved: {pin_problem}"
        self.show_file_label()
        self.flash(msg, warn=bool(pin_problem))
        self.update_status()
        return True

    def _adopt_pins(self, path, keep):
        """The image now belongs to the project at `path`: show that project's pins, never the last one's (pinning
        would write them over these). keep: also keep pins made while the image had no file, and save them there.
        Returns why they could not be saved, or None."""
        loaded = project.load_pinned(path)
        extra = [h for h in self.pinned if h not in loaded] if keep else []
        self.pinned = loaded + extra
        self.side.refresh_palette()
        if extra:
            try:
                project.save_pinned(path, self.pinned)
            except (OSError, ValueError) as exc:
                return str(exc)
        return None

    def act_save(self, _e=None):
        if not self.doc:
            return False
        return self._write(self.doc.path) if self.doc.path else self.act_save_as()

    def act_save_as(self, _e=None):
        if not self.doc:
            return False
        d = self.doc.path
        p = filedialog.asksaveasfilename(parent=self.root, defaultextension=".png", filetypes=[("PNG", "*.png")],
                                         initialdir=os.path.dirname(d) if d else self.settings.get("last_dir"),
                                         initialfile=os.path.basename(d) if d else "untitled.png")
        return self._write(p) if p else False
