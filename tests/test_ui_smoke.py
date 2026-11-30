# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""Drive the real window once: every action runs without error. Skipped where there is no Tk or no display."""
import functools
import itertools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from pixelartboard import png, project
from pixelartboard.image import Image

try:
    import tkinter as tk
    import tkinter.messagebox as mb
except ImportError:  # pragma: no cover
    tk = None


class Event:
    def __init__(self, state=0, widget=None):
        self.state, self.widget = state, widget


@functools.lru_cache(maxsize=1)
def tk_window_problem():
    """Why Tk cannot open a window here, or None. Asked in a child process: where there is no usable window server
    (a sandbox on macOS, say) Tk 9 can abort the whole process instead of raising TclError."""
    try:
        r = subprocess.run([sys.executable, "-c", "import tkinter; tkinter.Tk().destroy()"],
                           capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"cannot check for a display: {exc}"
    return None if r.returncode == 0 else f"Tk cannot open a window here (exit {r.returncode})"


@unittest.skipIf(tk is None, "no tkinter")
class Smoke(unittest.TestCase):
    def setUp(self):
        if tk_window_problem():
            self.skipTest(tk_window_problem())
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"no display: {exc}")
        self.root.withdraw()
        self.dir = tempfile.mkdtemp()
        img = Image(12, 10)
        for x in range(3, 9):
            for y in range(2, 8):
                img.set(x, y, (0x16, 0x1d, 0x36, 255))
        for n in ("south_1.png", "south_2.png"):
            with open(os.path.join(self.dir, n), "wb") as fh:
                fh.write(png.encode(img.width, img.height, img.data))
        self._settings = project.settings_path
        project.settings_path = lambda: os.path.join(self.dir, "settings.json")  # never the user's real settings
        self._ask = mb.askyesnocancel
        mb.askyesnocancel = lambda *a, **k: False  # "discard" instead of blocking on the dialog
        from pixelartboard.ui.app import App
        self.app = App(self.root, None)
        self.assertTrue(self.app.open_path(os.path.join(self.dir, "south_1.png")))
        self.root.update_idletasks()

    def tearDown(self):
        mb.askyesnocancel = self._ask
        project.settings_path = self._settings
        self.root.destroy()
        shutil.rmtree(self.dir)

    def test_actions(self):
        a, doc = self.app, self.app.doc
        doc.selection.click((4, 4))
        a.choose_colour((0, 0, 0, 255), apply=True)
        self.assertEqual(doc.image.get(4, 4), (0, 0, 0, 255))
        a.act_move_east(Event())
        self.assertEqual(doc.image.get(5, 4), (0, 0, 0, 255))
        self.assertEqual(doc.image.get(4, 4), (0x16, 0x1d, 0x36, 255))  # filled from behind
        a.act_move_south(Event(state=a.masks[2]))
        self.assertEqual(doc.image.get(5, 4)[3], 0)  # Alt: left empty
        a.act_undo(); a.act_redo(); a.act_remove(); a.act_select_all(); a.act_fill(); a.act_select_none()
        for t in ("magic", "lasso", "pencil", "eraser", "picker", "select"):
            a.set_tool(t)
        a.drop_colour((0xde, 0x99, 0x77, 255), (0, 0))
        self.assertEqual(doc.image.get(0, 0), (0xde, 0x99, 0x77, 255))
        a.pin_colour((1, 2, 3, 255)); a.pin_colour((4, 5, 6, 255), at=0); a.unpin(0)
        self.assertEqual(a.pinned, ["010203"])
        for act in ("zoom_in", "zoom_out", "zoom_fit", "toggle_grid", "toggle_marks", "toggle_bg", "orig_down"):
            getattr(a, "act_" + act)(Event())
        a._orig_off()
        a.canvas.redraw()
        a.act_help(); a.act_export_log(); a.act_import_log()
        self.assertTrue(a.act_save())
        self.assertFalse(doc.dirty)
        self.assertTrue(os.path.exists(os.path.join(self.dir, ".south_1.png.bak")))
        a.act_next_image()
        self.assertTrue(a.doc.path.endswith("south_2.png"))

    def test_compare_and_checks(self):
        a = self.app
        a.doc.fill_points([(0, 0)], (0, 0, 0, 255))  # a stray pixel
        a.edited()
        a.compare = a.doc.image.copy()
        a.compare_path = "other.png"
        for _ in range(4):  # under, over, side, off
            a.act_compare_cycle()
            a.canvas.redraw()
        self.assertEqual(a.compare_mode, "off")  # four steps come back round
        a.act_toggle_checks()
        a.canvas.redraw()
        self.assertIn("STRAY", a.check_hits())
        a.act_select_hits()
        self.assertIn((0, 0), a.doc.selection)
        a.compare_mode = "side"
        self.assertEqual(a.compare_at((a.doc.image.width + 2, 3))[:2], (0, 3))

    def test_start_screen_and_working_sets(self):
        from pixelartboard.ui.app import App
        from pixelartboard.workset import WorkingSet
        a = self.app
        a.show_start()
        self.assertIsNone(a.doc)
        self.assertTrue(a.start.winfo_manager())  # placed over the canvas
        a.canvas.redraw(); a.side.refresh_preview()  # nothing open: must not fail
        files = [os.path.join(self.dir, n) for n in ("south_2.png", "south_1.png")]
        self.assertTrue(a.open_set(WorkingSet.files(files)))
        self.assertFalse(a.start.winfo_manager())
        self.assertIn("1/2", a.titlebar.file_label.cget("text"))
        a.act_next_image()
        self.assertTrue(a.doc.path.endswith("south_1.png"))
        self.assertTrue(a.open_recent(a.settings["recent"][0]))
        posted = []
        orig, tk.Menu.tk_popup = tk.Menu.tk_popup, lambda m, x, y: posted.append(
            [m.entrycget(i, "label") for i in range(m.index("end") + 1) if m.type(i) == "command"])
        try:
            a.show_set_menu(a.titlebar.file_label)
        finally:
            tk.Menu.tk_popup = orig
        self.assertEqual([lbl.strip(" ●") for lbl in posted[0][:2]], ["south_2.png", "south_1.png"])
        a.quit()  # saves settings, so a new window sees the recent list
        self.root = tk.Tk()  # tearDown destroys this one instead
        self.root.withdraw()
        fresh = App(self.root, [])  # no arguments: the start screen, with the recent list
        self.assertTrue(fresh.start.winfo_manager())
        self.assertTrue(fresh.start.recent_box.winfo_children())

    def _mouse(self, kind, px, py, state=0):
        """Drive the canvas handlers as a real click would: screen coordinates at the centre of pixel (px, py)."""
        c = self.app.canvas
        ev = Event(state=state)
        ev.x, ev.y = c.ox + px * c.zoom + c.zoom // 2, c.oy + py * c.zoom + c.zoom // 2
        {"press": c._press, "drag": c._drag_motion, "release": c._release}[kind](ev)

    def test_v11_tools_through_the_canvas(self):
        a, doc = self.app, self.app.doc
        navy, black = (0x16, 0x1d, 0x36, 255), (0, 0, 0, 255)
        # drag inside the selection moves its pixels; the preview follows during the drag
        doc.selection.replace({(4, 4), (5, 4)})
        a.set_tool("select")
        self._mouse("press", 4, 4); self._mouse("drag", 6, 6)
        self.assertEqual(a.canvas.drag_offset(), (2, 2))
        a.canvas.redraw()
        self._mouse("release", 6, 6)
        self.assertEqual(doc.selection.points, {(6, 6), (7, 6)})
        self.assertEqual(doc.image.get(4, 4)[3], 0)
        # bucket fill
        a.set_tool("fill"); a.choose_colour(black)
        self._mouse("press", 0, 0)
        self.assertEqual(doc.image.get(1, 1), black)  # the transparent border region is connected
        a.act_undo()
        # pencil, then Shift-click draws a line from there
        a.set_tool("pencil")
        self._mouse("press", 0, 0); self._mouse("release", 0, 0)
        self._mouse("press", 0, 3, state=a.masks[0]); self._mouse("release", 0, 3, state=a.masks[0])
        self.assertTrue(all(doc.image.get(0, y) == black for y in range(4)))
        # copy, next frame, paste at the same place
        doc.selection.replace({(5, 5)})
        a.act_copy()
        a.act_flip_h(); a.act_flip_v()
        a.act_save(); a.act_next_image()
        a.act_paste()
        self.assertEqual(a.doc.image.get(5, 5), navy)
        self.assertEqual(a.doc.selection.points, {(5, 5)})
        a.canvas.redraw(); a.side.refresh_palette()

    def test_pencil_dragged_off_the_image_does_not_paint_the_edge(self):
        a, doc = self.app, self.app.doc
        a.set_tool("pencil")
        self._mouse("press", 3, 3)
        for x in range(4, 30):
            self._mouse("drag", x, 3)
        for y in range(4, 9):
            self._mouse("drag", 29, y)
        self._mouse("release", 29, 8)
        self.assertEqual(sorted(doc.net()), [(x, 3) for x in range(3, 12)])

    def test_hints_name_the_real_shortcut(self):
        self.app.act_toggle_checks()
        self.assertIn(("⇧⌘H" if self.app.is_mac else "Shift+Ctrl+H"), self.app.status.msg.cget("text"))
        self.assertTrue(self.app.root.bind("<Control-q>") or self.app.is_mac)  # Quit comes from the keymap

    def _button(self, window, text):
        for c in window.winfo_children():
            if getattr(c, "command", None) and c.cget("text") == text:
                return c
            found = self._button(c, text)
            if found:
                return found
        return None

    def test_export_and_import_file_errors_are_shown(self):
        from tkinter import filedialog
        from unittest import mock
        a = self.app
        shown = []
        with mock.patch.object(filedialog, "asksaveasfilename", lambda **k: os.path.join(self.dir, "no", "x.txt")), \
                mock.patch.object(mb, "showerror", lambda *args, **k: shown.append(args)):
            a.act_export_log()
            self._button(self.root.winfo_children()[-1], "Save…").command()
        self.assertEqual(shown[0][0], "Save failed")
        junk = os.path.join(self.dir, "junk.txt")
        with open(junk, "wb") as fh:
            fh.write(b"\xff\xfe\x00bad")
        with mock.patch.object(filedialog, "askopenfilename", lambda **k: junk):
            a.act_import_log()
            w = self.root.winfo_children()[-1]
            self._button(w, "Load file…").command()
        labels = [c.cget("text") for c in w.winfo_children() if isinstance(c, tk.Label)]
        self.assertTrue(any("not a UTF-8 text file" in t for t in labels), labels)

    def test_bad_pins_and_bad_settings_do_not_break_the_window(self):
        from pixelartboard.ui.app import App
        with open(os.path.join(self.dir, project.PROJECT_FILE), "w") as fh:
            fh.write('{"pinned": ["zzz", "ff0000"]}')
        self.assertTrue(self.app.open_path(os.path.join(self.dir, "south_2.png")))
        self.assertEqual(self.app.pinned, ["ff0000"])
        self.app.edited()
        with open(project.settings_path(), "w") as fh:
            fh.write('{"geometry": "big", "recent": 5, "bg": "abc", "preview_scale": "6"}')
        self.root.destroy()
        self.root = tk.Tk()
        self.root.withdraw()
        fresh = App(self.root, None)  # the start screen reads the (dropped) recent list
        self.root.update()
        self.assertTrue(fresh.open_path(os.path.join(self.dir, "south_1.png")))
        fresh.canvas.redraw()

    def test_unsaved_changes_prompt_and_failed_save(self):
        from unittest import mock
        a = self.app
        a.doc.fill_points([(0, 0)], (0, 0, 0, 255))
        with mock.patch.object(mb, "askyesnocancel", lambda *args, **k: None):  # Cancel: stay
            a.act_next_image()
        self.assertTrue(a.doc.path.endswith("south_1.png"))
        errors = []
        with mock.patch.object(project, "save_png", mock.Mock(side_effect=PermissionError("read-only"))), \
                mock.patch.object(mb, "showerror", lambda *args, **k: errors.append(args)):
            self.assertFalse(a.act_save())
        self.assertEqual(errors[0][0], "Save failed")
        self.assertTrue(a.doc.dirty)
        with mock.patch.object(mb, "askyesnocancel", lambda *args, **k: True):  # Yes: save, then go
            a.act_next_image()
        self.assertTrue(a.doc.path.endswith("south_2.png"))
        self.assertEqual(png.read(os.path.join(self.dir, "south_1.png")).rgba[:4], bytearray([0, 0, 0, 255]))

    # -- failures the window must survive and report -----------------------------------------------------------
    def test_stepping_skips_an_unreadable_frame_and_says_so(self):
        from unittest import mock
        with open(os.path.join(self.dir, "south_1b.png"), "wb") as fh:  # sorts between south_1 and south_2
            fh.write(png.SIGNATURE + b"junk")
        from pixelartboard.workset import WorkingSet
        self.app.work = WorkingSet.folder(self.dir)
        shown = []
        with mock.patch.object(mb, "showerror", lambda *a, **k: shown.append(a)):
            self.app.act_next_image()
        self.assertTrue(self.app.doc.path.endswith("south_2.png"))
        self.assertIn("south_1b.png", self.app.status.msg.cget("text"))
        self.assertEqual(shown, [])  # one flash, not a dialog per bad file

    def test_when_nothing_else_reads_the_open_image_stays(self):
        from unittest import mock
        with open(os.path.join(self.dir, "south_2.png"), "wb") as fh:
            fh.write(b"not a png")
        shown = []
        with mock.patch.object(mb, "showerror", lambda *a, **k: shown.append(a)):
            self.app.act_next_image()
            self.app.act_next_image()
        self.assertTrue(self.app.doc.path.endswith("south_1.png"))
        self.assertEqual(len(shown), 2)
        self.assertIn("south_2.png", shown[0][1])

    # -- sets, project files, tool windows -------------------------------------------------------------------
    def test_every_way_of_opening_a_cut_short_set_says_so(self):
        import time
        from unittest import mock

        from pixelartboard import workset
        from pixelartboard.ui.app import App
        big = os.path.join(self.dir, "big")
        os.makedirs(os.path.join(big, "walk"))
        shutil.copy(os.path.join(self.dir, "south_1.png"), os.path.join(big, "walk", "0.png"))
        for i in range(1, workset.WALK_LIMIT + 1):  # one past the limit; only the first is opened
            open(os.path.join(big, "walk", f"{i}.png"), "wb").close()
        said = f"Stopped at {workset.WALK_LIMIT} images"
        for how in ("recent", "open folder"):
            self.app.status.msg.configure(text="")
            if how == "recent":
                self.app.open_recent({"kind": "folder", "path": big})
            else:
                with mock.patch("tkinter.filedialog.askdirectory", lambda **k: big):
                    self.app.act_open_folder()
            self.assertIn(said, self.app.status.msg.cget("text"), how)
        self.root.destroy()
        self.root = tk.Tk()
        self.root.withdraw()
        fresh = App(self.root, [big])  # from the command line
        for _ in range(50):
            self.root.update()
            if said in fresh.status.msg.cget("text"):
                break
            time.sleep(0.02)
        self.assertIn(said, fresh.status.msg.cget("text"), "command line")

    def test_an_unreadable_project_file_is_named_when_an_image_opens(self):
        for text in ('{"pinned": [', "[1, 2]", "\xff\xfe"):
            with open(os.path.join(self.dir, project.PROJECT_FILE), "w", encoding="latin-1") as fh:
                fh.write(text)
            self.assertTrue(self.app.open_path(os.path.join(self.dir, "south_2.png")))
            msg = self.app.status.msg.cget("text")
            self.assertIn(project.PROJECT_FILE, msg, text)
            self.assertIn("defaults", msg, text)

    def test_switching_to_a_paint_tool_drops_the_selection(self):
        a = self.app
        before = a.doc.image.get(4, 4)
        for tool in a.PAINT_TOOLS:
            a.set_tool("select")
            a.doc.selection.click((4, 4))
            a.set_tool(tool)
            self.assertEqual(a.doc.selection.points, set(), tool)
            a.choose_colour((255, 0, 0, 255), apply=True)  # the swatch clicked to choose the paint colour
            self.assertEqual(a.doc.image.get(4, 4), before, tool)
        for tool in ("magic", "lasso", "picker", "select"):  # these keep it: pick a colour, then Enter fills
            a.doc.selection.click((4, 4))
            a.set_tool(tool)
            self.assertEqual(a.doc.selection.points, {(4, 4)}, tool)

    # -- drawing: the fast paths must show exactly what a full redraw shows ---------------------------------
    def _shown(self):
        """What the canvas, its edit marks and the 1x preview show now, read back from Tk."""
        c, a = self.app.canvas, self.app
        x0, y0, x1, y1 = c._shown[1] if c._shown else (0, 0, 0, 0)

        def rgb(photo, x, y):
            v = photo.get(x, y)
            return tuple(int(n) for n in (v.split() if isinstance(v, str) else v))[:3]
        pixels = {(x, y): rgb(c._photo, (x - x0) * c.zoom, (y - y0) * c.zoom)
                  for y in range(y0, y1) for x in range(x0, x1)}
        marks = sorted(tuple(round(v) for v in c.cv.coords(i)) for i in c.cv.find_withtag("mark"))
        one = a.side._photos[0]
        preview = {(x, y): rgb(one, x, y) for y in range(a.doc.image.height) for x in range(a.doc.image.width)}
        return pixels, marks, preview

    def _settle(self):
        import time
        for _ in range(100):  # the previews follow a moment after the canvas
            self.root.update()
            if self.app.side._paint_job is None:
                return
            time.sleep(0.005)

    def test_drawing_shows_exactly_what_a_full_redraw_shows(self):
        a, c = self.app, self.app.canvas
        self.root.deiconify()  # the canvas needs its real size for the visible box
        self.root.update()
        path = [(1, 1), (2, 1), (3, 2), (6, 4), (9, 7), (11, 9), (0, 9), (4, 4), (4, 5)]  # lines, edges, revisits
        redraws = []
        real_redraw = c.redraw
        for bg, zoom, (tool, colour), off in itertools.product(
                (None, (40, 50, 60)), (1, 4, 6, 12), (("pencil", (255, 0, 0, 255)), ("pencil", (200, 10, 10, 128)),
                                                      ("pencil", (0x16, 0x1d, 0x36, 255)), ("eraser", None)),
                (0, 4)):
            with self.subTest(bg=bg, zoom=zoom, tool=tool, colour=colour, off=off):
                self.assertTrue(a.open_path(os.path.join(self.dir, "south_1.png")))
                c.bg, c.zoom = bg, zoom
                c.ox, c.oy = (40, 30) if not off else (-off * zoom, 30)  # off: the first `off` columns are off
                c.redraw()
                self.assertEqual(c._shown[1][0], off)  # really off screen
                c.redraw()
                self._settle()
                if colour:
                    a.colour = colour
                a.set_tool(tool)
                redraws.clear()
                c.redraw = lambda: (redraws.append(1), real_redraw())[1]
                try:
                    self._mouse("press", *path[0])
                    for p in path[1:]:
                        self._mouse("drag", *p)
                    self._settle()
                    self.assertEqual(redraws, [], "a stroke must not rebuild the canvas")
                    during = self._shown()
                finally:
                    c.redraw = real_redraw
                c.redraw()
                self._settle()
                self.assertEqual(during, self._shown())  # pixel for pixel, mark for mark, the 1x preview too
                self._mouse("release", *path[-1])

    def test_drawing_falls_back_to_a_full_redraw_when_the_photo_is_not_the_image(self):
        a, c = self.app, self.app.canvas
        self.root.deiconify()
        self.root.update()
        a.compare, a.compare_mode = a.doc.image.copy(), "under"  # a ghost is composited into the photo
        for row, setup in ((1, lambda: None), (8, lambda: setattr(c, "show_original", True))):
            c.redraw()
            self._settle()
            setup()
            a.set_tool("pencil")
            a.colour = (255, 0, 0, 255)
            self._mouse("press", 1, row)  # untouched pixels, so the stroke changes something
            self._mouse("drag", 2, row)
            self.assertIsNotNone(c._job)  # a full redraw is queued instead
            self._mouse("release", 2, row)
            c.show_original = False
        a.compare_mode = "off"

    def test_ruler_highlight_matches_a_full_redraw(self):
        c = self.app.canvas
        self.root.deiconify()
        self.root.update()

        def rulers():
            return [sorted((cv.type(i), tuple(round(v) for v in cv.coords(i)), cv.itemcget(i, "text")
                            if cv.type(i) == "text" else "", cv.itemcget(i, "fill"))
                           for i in cv.find_all() if cv.itemcget(i, "state") != "hidden") for cv in (c.top, c.left)]
        for zoom in (1, 4, 12):
            c.zoom = zoom
            c.redraw()
            for p in ((0, 0), (3, 2), (5, 5), (11, 9), (4, 3), (40, 40)):
                ev = Event()
                ev.x, ev.y = c.ox + p[0] * zoom + zoom // 2, c.oy + p[1] * zoom + zoom // 2
                c._motion(ev)
                moved = rulers()
                c.redraw()
                self.assertEqual(moved, rulers(), (zoom, p))

    def test_status_counts_keep_one_width_while_drawing(self):
        a = self.app
        self.root.deiconify()
        self.root.update()
        a.set_tool("pencil")
        a.colour = (255, 0, 0, 255)
        widths = set()
        self._mouse("press", 0, 0)
        for x in range(12):
            for y in range(10):
                self._mouse("drag", x, y)
                widths.add(a.status.right.winfo_reqwidth())
        self._mouse("release", 11, 9)
        self.assertEqual(len(widths), 1)  # a new width would make Tk repaint the whole window
        self.assertGreater(a.status.winfo_height(), max(w.winfo_reqheight() for w in a.status.winfo_children()))

    # -- scrolling -------------------------------------------------------------------------------------------
    def test_image_scroll_bars_show_only_when_it_does_not_fit_and_follow_the_view(self):
        from pixelartboard.ui.canvas import SCROLL_MARGIN
        a, c = self.app, self.app.canvas
        self.root.deiconify()
        self.root.update()
        c.fit()
        self.root.update()
        self.root.update()
        self.assertEqual((c.vbar.winfo_ismapped(), c.hbar.winfo_ismapped()), (0, 0))  # it fits: no bars
        self.root.geometry("760x520")  # the smallest window: 480x400 px of image cannot fit its canvas
        c.set_zoom(40)
        for _ in range(3):
            self.root.update()
        self.assertGreater(c._extent("x")[0], c.cv.winfo_width() + c.vbar.winfo_width())
        self.assertGreater(c._extent("y")[0], c.cv.winfo_height() + c.hbar.winfo_height())
        self.assertEqual((c.vbar.winfo_ismapped(), c.hbar.winfo_ismapped()), (1, 1))  # so both bars
        for axis, bar in (("x", c.hbar), ("y", c.vbar)):
            length, at, view = c._extent(axis)
            first, last = bar.get()
            want = min(max(at / length, 0.0), 1.0)  # the thumb is the part in view (held at the ends when panned past)
            self.assertAlmostEqual(first, want, places=3)
            self.assertAlmostEqual(last, min(want + view / length, 1.0), places=3)
            for how in (("moveto", "0"), ("moveto", "0.3"), ("moveto", "1"), ("scroll", "2", "pages"),
                        ("scroll", "-50", "units")):
                c._scroll_to(axis, *how)
                self.root.update()
                length, at, view = c._extent(axis)
                self.assertTrue(0 <= at <= max(0, length - view), (axis, how, at))  # never past the image
            c._scroll_to(axis, "moveto", "0")
            self.assertEqual(c.ox if axis == "x" else c.oy, SCROLL_MARGIN)  # the start: margin, then the image
        c.zoom, c.ox, c.oy = 40, -100, -100  # panning moves the bars too
        c.redraw()
        self.assertAlmostEqual(c.hbar.get()[0], (SCROLL_MARGIN + 100) / c._extent("x")[0], places=3)
        a.show_start()
        self.root.update()
        self.assertEqual((c.vbar.winfo_ismapped(), c.hbar.winfo_ismapped()), (0, 0))  # the start screen: none

    def test_the_right_panel_scrolls_only_when_its_contents_are_taller(self):
        a, s = self.app, self.app.side
        self.root.deiconify()
        self.root.geometry("1100x620")
        self.root.update()
        self.root.update()
        self.assertFalse(s._bar.winfo_ismapped())  # a few colours fit: no bar, PINNED at the bottom
        self.assertEqual(s.body.winfo_height(), s._scroll.winfo_height())
        big = Image(30, 30)
        for i in range(900):
            big.set(i % 30, i // 30, (i % 256, i // 256 * 60, 99, 255))  # 900 colours: far more rows than fit
        with open(os.path.join(self.dir, "many.png"), "wb") as fh:
            fh.write(png.encode(30, 30, big.data))
        self.assertTrue(a.open_path(os.path.join(self.dir, "many.png")))
        for _ in range(3):
            self.root.update()
        self.assertTrue(s._bar.winfo_ismapped())
        per = max(1, (s.image_cv.winfo_width() - 4) // 26)
        self.assertGreaterEqual(s.image_cv.winfo_height(), -(-len(s._counts) // per) * 26)  # every row is there
        s._scroll.yview_moveto(0)
        self.root.update()
        s.image_cv.event_generate("<MouseWheel>", delta=-1)  # the wheel over the colours scrolls the panel
        self.root.update()
        self.assertGreater(s._scroll.yview()[0], 0)
        s._scroll.yview_moveto(1)
        self.root.update()
        bottom = s._scroll.winfo_rooty() + s._scroll.winfo_height()
        self.assertLessEqual(s.pinned_cv.winfo_rooty() + s.pinned_cv.winfo_height(), bottom + 1)  # PINNED reachable
        self.assertTrue(a.open_path(os.path.join(self.dir, "south_1.png")))
        for _ in range(3):
            self.root.update()
        self.assertFalse(s._bar.winfo_ismapped())  # back to a few colours: the bar goes, the view is at the top
        self.assertEqual(s._scroll.yview()[0], 0)

    # -- layout and strokes ----------------------------------------------------------------------------------
    def test_the_preview_never_widens_the_panel(self):
        a, s = self.app, self.app.side
        self.root.deiconify()
        for geo in ("1280x860", "760x520"):
            self.root.geometry(geo)
            for w, scale in itertools.product((8, 40, 81, 128, 200, 333, 512), (2, 4, 8)):
                with self.subTest(geo=geo, w=w, scale=scale):
                    img = Image(w, 6)
                    img.set(w - 1, 5, (255, 0, 0, 255))
                    p = os.path.join(self.dir, f"w{w}.png")
                    with open(p, "wb") as fh:
                        fh.write(png.encode(w, 6, img.data))
                    s.preview_scale = scale
                    self.assertTrue(a.open_path(p))
                    for _ in range(3):
                        self.root.update()
                    room = s.controls.winfo_reqwidth()
                    self.assertLessEqual(s.preview.winfo_reqwidth(), room)
                    self.assertEqual(s.body.winfo_reqwidth(), room + 24)  # the controls set the width: 12 px a side
                    self.assertTrue(a.canvas.winfo_ismapped())
                    self.assertGreater(a.canvas.cv.winfo_width(), 300)  # the image keeps its room
                    shown = s._preview_of[3]
                    self.assertEqual(shown, max(1, min(scale, (room - 16) // w)))
                    self.assertIn(f"{shown}x", s.scale_btn.cget("text"))
                    a.set_tool("pencil")  # the fast preview path paints at the scale shown
                    a.colour = (0, 255, 0, 255)
                    self._mouse("press", 0, 0)
                    self._settle()
                    self._mouse("release", 0, 0)
                    _one, big = s._photos
                    self.assertEqual(tuple(int(v) for v in str(big.get(0, 0)).replace("(", "").replace(")", "")
                                           .replace(",", " ").split()[:3]), (0, 255, 0))
        s.preview_scale = 4

    def test_a_pan_during_a_stroke_still_finishes_it(self):
        a, c = self.app, self.app.canvas
        a.set_tool("pencil")
        a.colour = (255, 0, 0, 255)
        self._mouse("press", 1, 1)
        self._mouse("drag", 2, 1)
        ev = Event()
        ev.x, ev.y = 50, 50
        c._pan_start(ev)  # the middle button goes down while the left is still held
        self._mouse("release", 2, 1)
        self.assertIsNone(a.doc._stroke)
        self.assertEqual(len(a.doc.undo_stack), 1)  # one undoable stroke
        self.assertTrue(a.doc.dirty)
        c._pan_end(ev)
        a.act_undo()
        self.assertEqual(a.doc.image.get(1, 1), (0, 0, 0, 0))

    def test_an_edit_key_during_a_stroke_undoes_cleanly(self):
        a = self.app
        original = a.doc.image.copy()
        for act in ("act_paste", "act_remove", "act_move_east", "act_flip_h", "act_fill", "act_select_all"):
            with self.subTest(act=act):
                a.clip = None
                a.doc.selection.replace({(4, 4), (5, 4)})
                a.act_copy()
                a.set_tool("pencil")
                a.colour = (0, 0, 255, 255)
                self._mouse("press", 4, 4)  # the pencil is down...
                getattr(a, act)(Event())    # ...and a shortcut fires
                self._mouse("drag", 5, 5)
                self._mouse("release", 5, 5)
                while a.doc.undo():
                    pass
                self.assertEqual(a.doc.image, original)
                self.assertEqual(a.doc.colour_counts(), a.doc.image.colour_counts())

    def test_a_long_file_name_keeps_help_on_screen(self):
        a = self.app
        self.root.deiconify()
        # too long to fit the title in any font at these sizes (fonts differ: Linux's is narrower than macOS's),
        # and under the 255-byte limit for a file name
        long = os.path.join(self.dir, "x" * 200 + "_south_east_0001.png")
        shutil.copy(os.path.join(self.dir, "south_1.png"), long)
        for geo in ("760x520", "1280x860"):
            self.root.geometry(geo)
            self.assertTrue(a.open_path(long))
            for _ in range(3):
                self.root.update()
            tb = a.titlebar
            title = tb.file_label.master
            self.assertTrue(tb.help_btn.winfo_ismapped(), geo)
            self.assertLess(title.winfo_rootx() + title.winfo_width(), tb.help_btn.winfo_rootx(), geo)
            self.assertIn("…", tb.file_label.cget("text"), geo)
            self.assertTrue(tb.file_label.cget("text").endswith("3/3"), geo)  # the position in the set stays
        self.assertTrue(a.open_path(os.path.join(self.dir, "south_1.png")))
        self.root.update()
        self.assertNotIn("…", a.titlebar.file_label.cget("text"))  # a short name is never shortened

    def test_a_pending_tooltip_never_outlives_its_window(self):
        """A tooltip waiting to appear when its widget (or the whole window) goes away must not fire: Tcl would
        report 'invalid command name ..._show'. Tcl's own bgerror hook records any such error here."""
        import time

        from pixelartboard.ui import theme
        for widget_only in (False, True):
            other = tk.Tk()
            other.tk.eval("proc bgerror {msg} {lappend ::tip_errors $msg}; set ::tip_errors {}")
            b = tk.Label(other, text="x")
            b.pack()
            theme.Tooltip(b, "tip")
            other.update()
            b.event_generate("<Enter>")  # the tip is due in 450 ms...
            (b if widget_only else other).destroy()  # ...but its widget, or its window, is gone first
            t = time.time()
            while time.time() - t < 0.6:
                (other if widget_only else self.root).update()
                time.sleep(0.02)
            self.assertEqual(other.tk.eval("set ::tip_errors"), "", "widget" if widget_only else "window")
            if widget_only:
                other.destroy()

    def test_import_starts_empty_whatever_is_on_the_clipboard(self):
        a = self.app
        for clip in ("1, 1 to #ff0000", "PIXEL_EDITS = {'s': {(1, 1): None}, 'n': {(2, 2): None}}",
                     '{"edits": [{"x": 1, "y": 1, "rgba": null}]}', "a password, say"):
            a.root.clipboard_clear()
            a.root.clipboard_append(clip)
            a.act_import_log()
            w = self.root.winfo_children()[-1]
            text = next(c for c in w.winfo_children() if isinstance(c, tk.Text))
            self.assertEqual(text.get("1.0", "end-1c"), "", clip)
            self._button(w, "Paste").command()  # only Paste puts it in
            self.assertEqual(text.get("1.0", "end-1c"), clip)
            w.destroy()

    def test_scroll_bars_reach_the_compared_frame_beside(self):
        from pixelartboard.ui.canvas import SCROLL_MARGIN
        from pixelartboard.ui.extras import SIDE_GAP
        a, c = self.app, self.app.canvas
        self.root.deiconify()
        self.root.geometry("760x520")
        a.compare, a.compare_path, a.compare_mode = Image(20, 14), "other.png", "side"
        c.zoom = 20
        c.redraw()
        for _ in range(3):
            self.root.update()
        self.assertTrue(c.hbar.winfo_ismapped())
        c._scroll_to("x", "moveto", "1")
        c._scroll_to("y", "moveto", "1")
        c.redraw()
        self.root.update()
        right = c.ox + (a.doc.image.width + SIDE_GAP + a.compare.width) * c.zoom  # the compared frame's far edge
        bottom = c.oy + max(a.doc.image.height, a.compare.height) * c.zoom
        self.assertEqual(right + SCROLL_MARGIN, c.cv.winfo_width())  # scrolled to the end: all of it, then margin
        self.assertFalse(c.vbar.winfo_ismapped())  # it all fits upright: no bar, and all of it in view
        self.assertLessEqual(bottom + SCROLL_MARGIN, c.cv.winfo_height())
        a.compare_mode = "off"
        c.redraw()
        self.root.update()
        self.assertEqual(c._extent("x")[0], a.doc.image.width * c.zoom + 2 * SCROLL_MARGIN)  # off: the frame only

    def test_the_position_label_fits_its_longest_text_and_never_changes_width_on_a_move(self):
        import tkinter.font as tkfont

        from pixelartboard import checks
        a, c, st = self.app, self.app.canvas, self.app.status
        self.root.deiconify()
        mono = tkfont.Font(root=self.root, font=st.pos.cget("font"))
        for show_checks, side in ((False, False), (True, False), (True, True)):
            a.show_checks = show_checks
            a.compare, a.compare_mode = (Image(30, 20), "side") if side else (None, "off")
            a.update_status()
            self.root.update()
            widths = set()
            for x in range(-2, 50):
                for y in (0, 9):
                    c.hover = (x, y)
                    a.update_status()
                    widths.add(st.pos.winfo_reqwidth())
            self.assertEqual(len(widths), 1, (show_checks, side))  # one width while the mouse moves
            longest = "11, 9  #ffffffff" + ("  " + " ".join(checks.CLASSES) if show_checks else "")
            self.assertGreaterEqual(st.pos.winfo_reqwidth(), mono.measure(longest), (show_checks, side))
            if side:
                self.assertGreaterEqual(st.pos.winfo_reqwidth(), mono.measure("cmp 29, 19  #ffffffff"))
        a.show_checks, a.compare, a.compare_mode = False, None, "off"

    def test_tool_help_lives_in_the_tooltips_and_the_status_bar_keeps_its_room(self):
        from pixelartboard.ui.panels import TOOL_TIPS, TOOLS
        a = self.app
        self.root.deiconify()
        self.root.geometry("1280x860")
        for tool, label, key in TOOLS:
            a.set_tool(tool)
            self.assertEqual(a.status.msg.cget("text"), f"{label}  ({key})")
        self.assertIn("move it", TOOL_TIPS["select"])  # what the old status hints said, now in the tooltips
        self.assertIn("Shift adds", TOOL_TIPS["magic"])
        self.root.update()
        import tkinter.font as tkfont
        typical = "Copied 12 px  ·  " + ("⌘" if a.is_mac else "Ctrl+") + "V pastes at the same place, in any frame"
        font = tkfont.Font(root=self.root, font=a.status.msg.cget("font"))
        self.assertGreaterEqual(a.status.msg.winfo_width(), font.measure(typical))  # room for a whole message

    def test_the_preview_starts_at_4x(self):
        self.app.refresh_preview()
        self.assertEqual(self.app.side.scale_btn.cget("text"), "1x  ·  4x")

    def test_status_bar_reads_the_image_shown_while_o_is_held(self):
        a = self.app
        self.assertTrue(a.doc.resize_canvas(20, 20, "nw"))  # the original stays 12x10
        a.canvas.show_original = True
        for hover in ((15, 15), (13, 2), (2, 12)):  # inside the canvas, outside the original
            a.canvas.hover = hover
            a.update_status()  # no IndexError, no wrapped pixel
            self.assertNotIn(f"{hover[0]}, {hover[1]}", a.status.pos.cget("text"), hover)
        a.canvas.hover = (4, 4)
        a.update_status()
        self.assertIn("#161d36", a.status.pos.cget("text"))
        a.canvas.show_original = False

    def test_unsaved_changes_are_asked_about_once_per_open(self):
        from unittest import mock
        a = self.app
        a.doc.fill_points([(0, 0)], (0, 0, 0, 255))
        asked = []
        with mock.patch.object(mb, "askyesnocancel", lambda *args, **k: asked.append(1) or False), \
                mock.patch("tkinter.filedialog.askdirectory", lambda **k: self.dir):
            a.act_open_folder()
        self.assertEqual(len(asked), 1)

    def test_a_stroke_still_being_drawn_is_an_unsaved_change(self):
        from unittest import mock
        for leave in ("act_next_image", "act_open_folder", "show_start"):
            a = self.app
            self.assertTrue(a.open_path(os.path.join(self.dir, "south_1.png")))
            a.doc.begin_stroke((255, 0, 0, 255))
            a.doc.stroke_to((1, 1))  # the button is still down
            asked = []
            with mock.patch.object(mb, "askyesnocancel", lambda *args, asked=asked, **k: asked.append(1)), \
                    mock.patch("tkinter.filedialog.askdirectory", lambda **k: self.dir):
                getattr(a, leave)()  # None: Cancel, stay
            self.assertEqual(len(asked), 1, leave)
            self.assertEqual(a.doc.image.get(1, 1), (255, 0, 0, 255), leave)
            a.doc.undo()

    def test_a_tool_window_never_changes_an_image_it_was_not_opened_for(self):
        from pixelartboard.ui import batchui
        a = self.app
        first = a.doc
        a.act_replace_colour()
        replace = self.root.winfo_children()[-1]
        a.act_next_image()  # the main window stays usable meanwhile
        self.assertIsNot(a.doc, first)
        self._button(replace, "Replace").command()
        self.assertEqual((first.undo_stack, a.doc.undo_stack), ([], []))
        self.assertIn("Another image was opened", a.status.msg.cget("text"))
        a.root.clipboard_clear()
        a.root.clipboard_append("1, 1 to #ff0000")
        for label in ("Apply", "Apply to frames…"):
            a.act_prev_image()
            a.act_import_log()
            imp = self.root.winfo_children()[-1]
            self._button(imp, "Paste").command()
            a.act_next_image()
            calls = []
            orig = batchui.apply_to_frames
            batchui.apply_to_frames = lambda *args, calls=calls, **k: calls.append(args)
            try:
                self._button(imp, label).command()
            finally:
                batchui.apply_to_frames = orig
            self.assertEqual((a.doc.undo_stack, calls), ([], []), label)
            self.assertFalse(imp.winfo_exists(), label)

    def test_pins_follow_the_project_the_image_is_saved_into(self):
        from unittest import mock
        a = self.app
        here, there = os.path.join(self.dir, project.PROJECT_FILE), os.path.join(self.dir, "b", project.PROJECT_FILE)
        os.makedirs(os.path.dirname(there))
        with open(here, "w") as fh:
            json.dump({"pinned": ["ff0000"]}, fh)
        with open(there, "w") as fh:
            json.dump({"pinned": ["00ff00"], "checks": {"edge": True}}, fh)
        self.assertTrue(a.open_path(os.path.join(self.dir, "south_1.png")))
        self.assertEqual(a.pinned, ["ff0000"])
        with mock.patch("pixelartboard.ui.editing.ask_size", lambda *args, **k: (4, 4, "c", (0, 0, 0, 0))):
            a.act_new_image()
        self.assertEqual(a.pinned, [])  # a new image has no project yet
        a.pin_colour((1, 2, 3, 255))
        with mock.patch("tkinter.filedialog.asksaveasfilename", lambda **k: os.path.join(self.dir, "b", "n.png")):
            self.assertTrue(a.act_save_as())
        self.assertEqual(a.pinned, ["00ff00", "010203"])  # that project's, plus the one pinned while untitled
        with open(there) as fh:
            self.assertEqual(json.load(fh), {"pinned": ["00ff00", "010203"], "checks": {"edge": True}})
        self.assertTrue(a.open_path(os.path.join(self.dir, "south_2.png")))
        with mock.patch("tkinter.filedialog.asksaveasfilename", lambda **k: os.path.join(self.dir, "b", "m.png")):
            self.assertTrue(a.act_save_as())  # Save As into another project: its pins, not these
        self.assertEqual(a.pinned, ["00ff00", "010203"])
        with open(here) as fh:
            self.assertEqual(json.load(fh), {"pinned": ["ff0000"]})

    def test_infinity_in_the_checks_block_does_not_break_drawing(self):
        with open(os.path.join(self.dir, project.PROJECT_FILE), "w") as fh:
            fh.write('{"checks": {"ink_spread": Infinity, "hole_rows": [0, 1e400]}}')
        self.app.invalidate_checks()
        self.app.act_toggle_checks()
        self.app.canvas.redraw()
        self.assertTrue(self.app.show_checks)

    def test_a_pin_that_cannot_be_saved_says_why(self):
        with open(os.path.join(self.dir, project.PROJECT_FILE), "w") as fh:
            fh.write('{"pinned": ["ff0000", ')  # cut short: no Python version reads it
        self.app.pin_colour((1, 2, 3, 255))
        self.assertIn("Could not save pinned swatches", self.app.status.msg.cget("text"))

    def test_import_with_unreadable_lines_asks_before_applying(self):
        from unittest import mock
        a = self.app
        a.root.clipboard_clear()
        a.root.clipboard_append("1, 1 to #000000\nthis is not an edit")
        for answer, applied in ((False, False), (True, True)):
            asked = []
            a.act_import_log()
            w = self.root.winfo_children()[-1]
            self._button(w, "Paste").command()
            def ask(*args, asked=asked, answer=answer, **k):
                asked.append(args)
                return answer
            with mock.patch.object(mb, "askokcancel", ask):
                self._button(w, "Apply").command()
            self.assertEqual(len(asked), 1)
            self.assertEqual(a.doc.image.get(1, 1) == (0, 0, 0, 255), applied)
            if not applied:
                w.destroy()
        self.assertIn("left out", a.status.msg.cget("text"))

    def test_keys_ignored_while_typing_hex(self):
        a = self.app
        a.doc.selection.click((4, 4))
        r = a._key(Event(widget=a.controls.hex), a.act_move_east, False)
        self.assertIsNone(r)
        self.assertEqual(a.doc.undo_stack, [])

    def test_colour_well_clicks(self):
        """A double-click on the current colour opens the picker once the click is over, never inside the mouse
        handler; on the previous-colour square every click is one swap and the picker stays shut."""
        from unittest import mock
        a, well = self.app, self.app.controls.well
        self.root.deiconify()  # Tk delivers no mouse events to a hidden window
        self.root.update()
        opened = []
        with mock.patch.object(a, "system_colour_picker", lambda: opened.append(a.colour)):
            for (x, y), want_open, want_colour in (((10, 10), [(1, 1, 1, 255)], (1, 1, 1, 255)),
                                                   ((36, 24), [], (1, 1, 1, 255))):  # two swaps
                opened.clear()
                a.colour, a.prev_colour = (1, 1, 1, 255), (2, 2, 2, 255)
                for ev in ("<ButtonPress-1>", "<ButtonRelease-1>", "<ButtonPress-1>"):
                    well.event_generate(ev, x=x, y=y)
                self.root.update()
                self.assertEqual(opened, [], (x, y))  # the button is still down
                well.event_generate("<ButtonRelease-1>", x=x, y=y)
                self.root.update()
                self.assertEqual((opened, a.colour), (want_open, want_colour), (x, y))


if __name__ == "__main__":
    unittest.main()
