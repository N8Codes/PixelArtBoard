# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""Title bar, the right-hand panel (controls, previews, palette) and the status bar."""
from __future__ import annotations

import contextlib
import functools
import tkinter as tk
from tkinter import font as tkfont
from typing import Any

from .. import render
from ..image import parse_hex, to_hex
from . import theme
from .keys import L

SW = 22  # swatch size
STATUS_SEP = "   ·   "  # between the zoom, size and counts at the right of the status bar
PREVIEW_SCALE = 4  # the game-size preview starts at 4x: big enough to see the colours, small enough to fit
GAP = 4
TOOLS = [("select", "Select", "V"), ("magic", "Magic", "W"), ("lasso", "Lasso", "L"),
         ("pencil", "Pencil", "B"), ("eraser", "Eraser", "E"), ("fill", "Fill", "G"), ("picker", "Pick", "I")]
# How each tool works lives here, in its button's tooltip; the status bar keeps its space for messages.
TOOL_TIPS = {"select": "Click one, Shift-click a range, Mod+click toggles, drag a rectangle. "
                       "Drag inside the selection to move it (Alt copies)",
             "magic": "Connected pixels of one colour. Alt+click: that colour everywhere. Shift adds",
             "lasso": "Drag around pixels. Shift adds, Mod subtracts",
             "pencil": "Click or drag to paint. Shift+click: line from the last point. Alt+click picks",
             "eraser": "Click or drag to make pixels transparent. Shift+click draws a line",
             "fill": "Fill the connected colour. Alt+click: that colour everywhere",
             "picker": "Click a pixel to take its colour"}


def hexs(c):
    return "#{:02x}{:02x}{:02x}".format(*c[:3])


class TitleBar(tk.Frame):
    """The bar above the image: the file name centred over the window between the arrows that step through the
    set, and Help at the far right."""

    def __init__(self, master, app):
        super().__init__(master, bg=theme.PANEL, padx=8, pady=6)
        for col in (0, 2):  # equal side columns keep the name centred over the whole window
            self.grid_columnconfigure(col, weight=1, uniform="side")
        title = tk.Frame(self, bg=theme.PANEL)  # ◀ name ▶, centred as one
        title.grid(row=0, column=1)
        theme.FlatButton(title, "◀", command=app.act_prev_image, tip="Previous image in the set  ([)").pack(side="left")
        self.file_label = tk.Label(title, text="", bg=theme.PANEL, fg=theme.FG, font=app.fonts["bold"],
                                   cursor="hand2")
        self.file_label.bind("<ButtonRelease-1>", lambda e: app.show_set_menu(self.file_label))
        theme.Tooltip(self.file_label, "Click to jump to any image in the set")
        self.file_label.pack(side="left", padx=10)
        theme.FlatButton(title, "▶", command=app.act_next_image, tip="Next image in the set  (])").pack(side="left")
        self.help_btn = theme.FlatButton(self, "?", command=app.act_help, tip="Shortcuts  (F1)")
        self.help_btn.grid(row=0, column=2, sticky="e")
        self._title_font = tkfont.Font(root=self, font=app.fonts["bold"])
        self._name = ""
        self.bind("<Configure>", lambda e: self._fit_name())

    def set_name(self, text):
        """The title: the file name and where it sits in the set, shortened in the middle when the window is too
        narrow, so the arrows and Help stay on screen."""
        self._name = text
        self._fit_name()

    def _fit_name(self):
        arrows = sum(c.winfo_reqwidth() for c in self.file_label.master.winfo_children() if c is not self.file_label)
        side = self.help_btn.winfo_reqwidth() + 16  # each side keeps room for Help, so the title stays centred
        room = max(40, self.winfo_width() - 2 * side - arrows - 20 - 16)  # 20: the name's padding, 16: the bar's
        text = self._name
        if self.winfo_width() > 1 and self._title_font.measure(text) > room:
            keep = len(text)
            while keep > 1 and self._title_font.measure(text[:keep // 2] + "…" + text[len(text) - keep // 2:]) > room:
                keep -= 2
            text = text[:keep // 2] + "…" + text[len(text) - keep // 2:]
        if self.file_label.cget("text") != text:
            self.file_label.configure(text=text)


class Controls(tk.Frame):
    """The editing buttons live here, at the top of the right-hand panel, so the left of the window is only the
    image: the tools, the current colour, undo and redo. Stepping through the set sits beside the name above."""

    COLUMNS = 4

    def __init__(self, master, app):
        super().__init__(master, bg=theme.PANEL)
        self.app = app
        tools = tk.Frame(self, bg=theme.PANEL)
        tools.pack(fill="x")
        for col in range(self.COLUMNS):
            tools.grid_columnconfigure(col, weight=1, uniform="tool")
        self.tool_buttons = {}
        for i, (key, label, k) in enumerate(TOOLS):
            b = theme.FlatButton(tools, label, command=lambda t=key: app.set_tool(t), tip=L(f"{TOOL_TIPS[key]}  ({k})"))
            b.grid(row=i // self.COLUMNS, column=i % self.COLUMNS, sticky="ew", padx=(0, 3), pady=(0, 3))
            self.tool_buttons[key] = b
        row = tk.Frame(self, bg=theme.PANEL)
        row.pack(fill="x", pady=(6, 0))
        self.well = tk.Canvas(row, width=44, height=32, bg=theme.PANEL, highlightthickness=0, cursor="hand2")
        self.well.pack(side="left")
        self._open_picker = False  # a double-click on the current colour opens the picker on its release
        self.well.bind("<Double-Button-1>", self._well_double)
        self.well.bind("<ButtonRelease-1>", self._well_release)
        theme.Tooltip(self.well, L("Current colour (double-click: system picker).\n"
                                   "Small square: previous, click or X to swap"))
        self.hex_var = tk.StringVar()
        self.hex = tk.Entry(row, textvariable=self.hex_var, width=8, font=app.fonts["mono"], bg=theme.BTN, fg=theme.FG,
                            insertbackground=theme.FG, relief="flat", highlightthickness=1,
                            highlightbackground=theme.LINE, highlightcolor=theme.ACCENT)
        self.hex.pack(side="left", padx=(6, 0), ipady=5)
        self.hex.bind("<Return>", self._hex_enter)
        self.hex.bind("<KP_Enter>", self._hex_enter)
        self.hex.bind("<Escape>", lambda e: (self.show_colour(), app.canvas.cv.focus_set()))
        theme.Tooltip(self.hex, "Type a hex colour, Enter: make it current and fill the selection")
        theme.FlatButton(row, "↷", command=app.act_redo, tip=L("Redo  (Shift+Mod+Z)")).pack(side="right")
        theme.FlatButton(row, "↶", command=app.act_undo, tip=L("Undo  (Mod+Z)")).pack(side="right", padx=(6, 3))

    @staticmethod
    def _on_previous(e):
        return e.x > 30 and e.y > 18

    def _well_double(self, e):
        self._open_picker = not self._on_previous(e)

    def _well_release(self, e):
        """Every click on the small square swaps. The picker opens after a double-click has finished, not inside the
        mouse handler (opening the modal panel while the button was down is the suspected reason it did not appear
        on macOS)."""
        if self._on_previous(e):
            self.app.swap_colours()
        elif self._open_picker:
            self.after_idle(self.app.system_colour_picker)
        self._open_picker = False

    def _hex_enter(self, _e):
        c = parse_hex(self.hex_var.get())
        if c is None:
            self.app.flash("Not a colour: use #rrggbb", warn=True)
            return "break"
        self.app.choose_colour(c, apply=True)
        self.app.canvas.cv.focus_set()
        return "break"

    def show_tool(self, tool):
        for k, b in self.tool_buttons.items():
            b.set_selected(k == tool)

    def show_colour(self):
        a = self.app
        w = self.well
        w.delete("all")
        w.create_rectangle(30, 18, 43, 31, fill=hexs(a.prev_colour), outline=theme.FG)
        w.create_rectangle(1, 1, 31, 25, fill=hexs(a.colour), outline=theme.FG, width=1)
        if a.colour[3] < 255:
            w.create_line(1, 25, 31, 1, fill="#ff4040", width=2)
        if self.focus_get() is not self.hex:
            self.hex_var.set("#" + to_hex(a.colour))


class SidePanel(tk.Frame):
    """The right-hand panel: the controls, live previews (game size and 1x) and the palette (image colours, then
    the pinned row). It scrolls on its own when its contents are taller than the window."""

    def __init__(self, master, app):
        super().__init__(master, bg=theme.PANEL)
        self.app = app
        # The contents live in `body`, a frame inside a canvas, so the panel can scroll. While they fit, body is
        # exactly the panel's height (the image colours fill the space, PINNED sits at the bottom); when they do not,
        # body takes the height it needs and the scroll bar shows (see _fit_body).
        self._scroll = tk.Canvas(self, bg=theme.PANEL, highlightthickness=0, width=1, yscrollincrement=20)
        self._bar = tk.Scrollbar(self, orient="vertical", command=self._scroll.yview)
        self._scroll.configure(yscrollcommand=self._bar.set)
        self._scroll.pack(side="left", fill="both", expand=True)
        body = self.body = tk.Frame(self._scroll, bg=theme.PANEL, padx=12, pady=10)
        self._window = self._scroll.create_window(0, 0, window=body, anchor="nw")
        self._fit_job = None
        body.bind("<Configure>", lambda e: self._fit_body())
        self._scroll.bind("<Configure>", lambda e: self._fit_body())
        self.preview_scale = app.settings.get("preview_scale", PREVIEW_SCALE)
        self.controls = Controls(body, app)
        self.controls.pack(fill="x")
        tk.Frame(body, height=1, bg=theme.LINE).pack(fill="x", pady=10)
        head = tk.Frame(body, bg=theme.PANEL)
        head.pack(fill="x")
        tk.Label(head, text="PREVIEW", bg=theme.PANEL, fg=theme.MUTED, font=app.fonts["head"]).pack(side="left")
        self.scale_btn = tk.Label(head, text="", bg=theme.PANEL, fg=theme.ACCENT, font=app.fonts["small"],
                                  cursor="hand2")
        self.scale_btn.pack(side="right")
        self.scale_btn.bind("<ButtonRelease-1>", lambda e: self._cycle_scale())
        theme.Tooltip(self.scale_btn, "Game-size preview scale: click to change")
        # width=1: the palette and preview fill the panel, which the controls size (Tk's default is 10 cm)
        self.preview = tk.Canvas(body, bg=theme.CANVAS_BG, highlightthickness=0, width=1, height=100)
        self.preview.pack(fill="x", pady=(6, 12))
        self._photos = []
        self._preview_of = None  # (image, scale, background) the preview photos were drawn from
        self._pending: set = set()  # changed pixels the previews have not shown yet (see paint_pixels)
        self._paint_job = None
        tk.Label(body, text="IMAGE COLOURS", bg=theme.PANEL, fg=theme.MUTED, font=app.fonts["head"],
                 anchor="w").pack(fill="x")
        # PINNED sits under the image colours, at the bottom of the panel. Packed from the bottom before the image
        # colours take the space left; with more colours than fit, the panel scrolls and PINNED is at its end.
        self.pinned_cv = tk.Canvas(body, bg=theme.PANEL, highlightthickness=0, width=1, height=SW + 2 * GAP)
        self.pinned_cv.pack(side="bottom", fill="x", pady=(4, 0))
        tk.Label(body, text="PINNED", bg=theme.PANEL, fg=theme.MUTED, font=app.fonts["head"],
                 anchor="w").pack(side="bottom", fill="x", pady=(10, 0))
        self.image_cv = tk.Canvas(body, bg=theme.PANEL, highlightthickness=0, width=1, height=SW * 3)
        self.image_cv.pack(fill="both", expand=True, pady=(4, 0))
        self._layout: dict[str, list[tuple[int, int, Any]]] = {"pinned": [], "image": []}
        self._press = None
        right = app.right_button
        for name, cv in (("pinned", self.pinned_cv), ("image", self.image_cv)):
            cv.bind("<ButtonPress-1>", functools.partial(self._down, name))
            cv.bind("<B1-Motion>", self._move)
            cv.bind("<ButtonRelease-1>", self._up)
            cv.bind(f"<ButtonPress-{right}>", functools.partial(self._right, name))
            cv.bind("<Motion>", functools.partial(self._hover, name))
            cv.bind("<Configure>", lambda e: self.refresh_palette())
        self._counts = []
        self._wheel_everywhere(self)

    # -- scrolling the panel -----------------------------------------------------------------------------------
    def _refit(self):
        """Something in the panel asked for a new size. Tk sends no event for that (only for actual size changes),
        so fit the body again once things settle."""
        if self._fit_job is None:
            self._fit_job = self.after_idle(self._fit_body)

    def _fit_body(self):
        """Body as tall as the panel, or as its contents when they need more; the bar only when they do."""
        if self._fit_job is not None:
            self.after_cancel(self._fit_job)
            self._fit_job = None
        need, have = self.body.winfo_reqheight(), self._scroll.winfo_height()
        self._scroll.itemconfigure(self._window, width=self._scroll.winfo_width(), height=max(need, have))
        if int(str(self._scroll.cget("width"))) != self.body.winfo_reqwidth():
            self._scroll.configure(width=self.body.winfo_reqwidth())  # the panel is as wide as its contents
        self._scroll.configure(scrollregion=(0, 0, 0, max(need, have)))
        if need > have > 1:
            if not self._bar.winfo_ismapped():
                self._bar.pack(side="right", fill="y", before=self._scroll)
        elif self._bar.winfo_ismapped():
            self._bar.pack_forget()
            self._scroll.yview_moveto(0)

    def _wheel_everywhere(self, widget):
        """The wheel or a two-finger swipe over any part of the panel scrolls it (when it has a scroll bar)."""
        tags = widget.bindtags()
        if "PanelScroll" not in tags:
            widget.bindtags((tags[0], "PanelScroll", *tags[1:]))
        for child in widget.winfo_children():
            self._wheel_everywhere(child)
        if widget is self:
            self.bind_class("PanelScroll", "<MouseWheel>", self._on_wheel)
            self.bind_class("PanelScroll", "<Button-4>", lambda e: self._scroll_by(-1))
            self.bind_class("PanelScroll", "<Button-5>", lambda e: self._scroll_by(1))
            with contextlib.suppress(tk.TclError):  # Tk 9 on macOS: trackpad scrolling has its own event
                self.bind_class("PanelScroll", "<TouchpadScroll>", self._on_touchpad)

    def _scroll_by(self, units):
        if self._bar.winfo_ismapped():
            self._scroll.yview_scroll(units, "units")

    def _on_wheel(self, e):
        if e.delta:  # macOS sends small deltas per notch, Windows multiples of 120
            self._scroll_by(-1 if e.delta > 0 else 1)

    def _on_touchpad(self, e):
        from .mouse import touchpad_delta
        _dx, dy = touchpad_delta(e.delta)
        if dy:
            self._scroll_by(-1 if dy > 0 else 1)

    # -- previews ----------------------------------------------------------------------------------------------
    def _cycle_scale(self):
        order = [2, 3, 4, 6, 8]
        i = order.index(self.preview_scale) if self.preview_scale in order else -1
        self.preview_scale = order[(i + 1) % len(order)]
        self.app.settings["preview_scale"] = self.preview_scale
        self.refresh_preview()

    def refresh_preview(self):
        a = self.app
        cv = self.preview
        cv.delete("all")
        img = a.canvas._img()
        self._preview_of = None
        self._cancel_paint()  # this full refresh shows every pending pixel
        if img is None:
            self.scale_btn.configure(text=f"1x  ·  {self.preview_scale}x")
            return
        pad, label = 8, 14  # label: room under the 1x copy for its "1x"
        room = self.controls.winfo_reqwidth()  # the panel's width, set by its controls: the preview never widens it
        s = self.shown_scale(img.width, room - 2 * pad)
        self.scale_btn.configure(text=f"1x  ·  {s}x" + (f" (of {self.preview_scale}x: fits)" if s < self.preview_scale
                                                         else ""))
        bg = self._preview_bg()
        one = tk.PhotoImage(data=render.composite_ppm(img, (0, 0, img.width, img.height), bg))
        big = one.zoom(s) if s > 1 else one
        self._photos = [one, big]
        self._preview_of = (img, self.preview_scale, bg, s)
        big_w, big_h = img.width * s, img.height * s
        beside = pad + big_w + pad + img.width + pad <= room  # the 1x copy beside the big one when it fits
        if beside:
            x1, y1 = pad + big_w + pad, pad
            w, h = x1 + img.width + pad, pad + max(big_h, img.height + label) + pad
        else:
            x1, y1 = pad, pad + big_h + pad
            w, h = min(room, pad + max(big_w, img.width) + pad), y1 + img.height + label + pad  # wider is cropped
        # winfo_req*: ints on every Tk (Tk 9's cget returns screen units such as "10c")
        if (cv.winfo_reqwidth(), cv.winfo_reqheight()) != (w, h):
            cv.configure(width=w, height=h)
            self._refit()
        cv.create_image(pad, pad, image=big, anchor="nw")
        cv.create_image(x1, y1, image=one, anchor="nw")
        cv.create_text(x1, y1 + img.height + 2, text="1x", anchor="nw", fill=theme.MUTED, font=a.fonts["small"])

    def shown_scale(self, width, room):
        """The game-size preview's scale: the one chosen, or the largest that fits the panel (at least 1x; an image
        wider than the panel is cropped), so the preview never widens the panel and squeezes out the image."""
        return max(1, min(self.preview_scale, room // max(1, width)))

    def _preview_bg(self):
        return self.app.canvas.bg or (0x17, 0x18, 0x1a)

    def paint_pixels(self, points):
        """Bring both previews up to date for a few changed pixels, a moment after the canvas shows them. On macOS,
        changing the previews in the same pass as the canvas, its rulers and the status bar makes Tk repaint the
        whole canvas (35 ms a mouse move); a separate pass costs about 1 ms. Pixels pile up until it runs."""
        self._pending.update(points)
        if self._paint_job is None:
            self._paint_job = self.after(1, self._paint_pending)

    def _cancel_fit(self):
        if self._fit_job is not None:
            self.after_cancel(self._fit_job)
            self._fit_job = None

    def _cancel_paint(self):
        if self._paint_job is not None:
            self.after_cancel(self._paint_job)
            self._paint_job = None
        self._pending = set()

    def destroy(self):
        self._cancel_paint()
        self._cancel_fit()
        super().destroy()

    def _paint_pending(self):
        self._paint_job = None
        points, self._pending = self._pending, set()
        img = self.app.canvas._img()
        if img is None or self._preview_of is None or self._preview_of[:3] != (img, self.preview_scale,
                                                                                self._preview_bg()):
            return self.refresh_preview()  # composited exactly as refresh_preview would, or by it
        one, big = self._photos
        bg, s = self._preview_of[2], self._preview_of[3]
        for x, y in points:
            if img.inside(x, y):
                r, g, b = render.composite_ppm(img, (x, y, x + 1, y + 1), bg)[-3:]
                colour = f"#{r:02x}{g:02x}{b:02x}"
                one.put(colour, to=(x, y, x + 1, y + 1))
                if big is not one:
                    big.put(colour, to=(x * s, y * s, (x + 1) * s, (y + 1) * s))

    # -- palette -----------------------------------------------------------------------------------------------
    def refresh_palette(self):
        a = self.app
        self._counts = a.doc.colour_counts() if a.doc else []
        self._draw("pinned", self.pinned_cv, [parse_hex(h) for h in a.pinned], plus=True)
        self._draw("image", self.image_cv, [c for c, _ in self._counts])

    def _draw(self, name, cv, colours, plus=False):
        cv.delete("all")
        width = max(cv.winfo_width(), 200)
        per = max(1, (width - GAP) // (SW + GAP))
        layout = []
        n = len(colours) + (1 if plus else 0)
        for i in range(n):
            x, y = GAP + (i % per) * (SW + GAP), GAP + (i // per) * (SW + GAP)
            if plus and i == len(colours):
                cv.create_rectangle(x, y, x + SW, y + SW, outline=theme.MUTED, dash=(2, 2))
                cv.create_text(x + SW / 2, y + SW / 2, text="+", fill=theme.MUTED, font=self.app.fonts["bold"])
                layout.append((x, y, None))
                continue
            c = colours[i]
            on = c[:3] == self.app.colour[:3] and c[3] == self.app.colour[3]
            cv.create_rectangle(x, y, x + SW, y + SW, fill=hexs(c), outline=theme.ACCENT if on else theme.LINE,
                                width=2 if on else 1)
            layout.append((x, y, c))
        rows = max(1, -(-n // per))
        h = rows * (SW + GAP) + GAP
        if name == "image":
            h = max(h, SW * 3)  # at least three rows; it grows with the colours (the panel scrolls)
        if cv.winfo_reqheight() != h:  # every row is reachable: the panel scrolls when they do not all fit
            cv.configure(height=h)
            self._refit()
        self._layout[name] = layout

    def _hit(self, name, x, y):
        for i, (sx, sy, c) in enumerate(self._layout[name]):
            if sx <= x < sx + SW and sy <= y < sy + SW:
                return i, c
        return None, None

    def _hover(self, name, e):
        i, c = self._hit(name, e.x, e.y)
        if c is None:
            self.app.flash("Pin the current colour" if i is not None else "", hint=True)
            return
        count = next((n for cc, n in self._counts if cc == c), 0)
        self.app.flash(f"#{to_hex(c)}  ·  {count} px" + ("  ·  right-click: unpin" if name == "pinned" else
                                                          "  ·  right-click: select it everywhere"), hint=True)

    def _down(self, name, e):
        i, c = self._hit(name, e.x, e.y)
        self._press = {"name": name, "i": i, "c": c, "x": e.x_root, "y": e.y_root, "drag": False}

    def _move(self, e):
        p = self._press
        if p and p["c"] is not None and not p["drag"] and abs(e.x_root - p["x"]) + abs(e.y_root - p["y"]) > 5:
            p["drag"] = True
            self.app.root.configure(cursor="plus")
            self.app.flash(f"Drop #{to_hex(p['c'])} on a pixel or the selection, or on PINNED", hint=True)

    def _up(self, e):
        p, self._press = self._press, None
        self.app.root.configure(cursor="")
        if not p or p["i"] is None:
            return
        if not p["drag"]:
            if p["c"] is None:
                return self.app.pin_colour(self.app.colour)
            return self.app.choose_colour(p["c"], apply=True)
        target = self.winfo_containing(e.x_root, e.y_root)  # None when dropped outside the window: nothing happens
        cv: tk.Canvas = self.app.canvas.cv
        if target is self.app.canvas.cv:
            px = cv.canvasx(e.x_root - cv.winfo_rootx()), cv.canvasy(e.y_root - cv.winfo_rooty())
            self.app.drop_colour(p["c"], self.app.canvas.pixel_at(*px))
        elif target is self.pinned_cv:
            i, _ = self._hit("pinned", e.x_root - self.pinned_cv.winfo_rootx(), e.y_root - self.pinned_cv.winfo_rooty())
            self.app.pin_colour(p["c"], at=i, from_index=p["i"] if p["name"] == "pinned" else None)

    def _right(self, name, e):
        i, c = self._hit(name, e.x, e.y)
        if c is None:
            return
        if name == "pinned":
            self.app.unpin(i)
        else:
            self.app.select_colour(c)


class StatusBar(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=theme.BG, padx=10, pady=4)
        mono = app.fonts["mono"]
        # as wide as the longest position the open image can show (see fit_pos), so the message keeps the rest
        self.pos = tk.Label(self, text="", bg=theme.BG, fg=theme.FG, font=mono, width=1, anchor="w")
        self.pos.pack(side="left")
        self.chip = tk.Canvas(self, width=14, height=14, bg=theme.BG, highlightthickness=0)
        self.chip.pack(side="left", padx=(0, 10))
        # The counts change on every mouse move while drawing ("12 changed px"). A label that changes width with
        # them makes Tk lay out and repaint the whole window, canvas included (30-40 ms a move). So the label is as
        # wide as the longest text the open image can give (see fit_counts), right-aligned, and the bar has a fixed
        # height: a change while drawing repaints only the label.
        self._small = tkfont.Font(root=self, font=app.fonts["small"])
        self.right = tk.Label(self, text="", bg=theme.BG, fg=theme.MUTED, font=app.fonts["small"], anchor="e")
        self.right.pack(side="right")  # packed before the message, so the message gets what is left, not this
        self.msg = tk.Label(self, text="", bg=theme.BG, fg=theme.MUTED, anchor="w")
        self.msg.pack(side="left", fill="x", expand=True)
        pad = int(str(self.cget("pady")))  # the frame's own requested size is not computed until Tk is idle
        self.configure(height=max(c.winfo_reqheight() for c in self.winfo_children()) + 2 * pad)
        self.pack_propagate(False)

    def fit_pos(self, texts):
        """Size the position label for the longest of `texts` (monospaced, so characters are exact). It changes
        only with the image, the compared frame or the check overlay, never while the mouse moves."""
        chars = max(len(t) for t in texts) + 1
        if int(str(self.pos.cget("width"))) != chars:
            self.pos.configure(width=chars)

    def fit_counts(self, width, height):
        """Size the counts label for this image's longest text (every pixel changed, at the top zoom), so it keeps
        one width however the counts change. Called with each status update; it changes only with the image size."""
        from .canvas import ZOOMS  # here, not at the top: the canvas module imports this one's neighbours
        longest = STATUS_SEP.join([f"{ZOOMS[-1]}x", f"{width}×{height}", f"{width * height} changed px", "unsaved"])
        chars = -(-self._small.measure(longest) // max(1, self._small.measure("0"))) + 1  # a Label counts "0"s
        if int(str(self.right.cget("width"))) != chars:
            self.right.configure(width=chars)

    def set_pos(self, text, colour=None):
        self.pos.configure(text=text)
        self.chip.delete("all")
        if colour is not None:
            if colour[3]:
                self.chip.create_rectangle(1, 1, 13, 13, fill=hexs(colour), outline=theme.LINE)
            else:
                self.chip.create_rectangle(1, 1, 13, 13, outline=theme.MUTED, dash=(2, 2))
