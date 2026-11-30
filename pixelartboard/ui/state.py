# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""The contracts between the window classes and the mixins they are built from.

App is assembled from mixins (files, editing, colours, extras) and PixelCanvas from MouseTools. Each mixin uses
state and methods that the class it is mixed into provides. Declaring them here, once, lets the type checker hold
every mixin to the real attributes, and gives a reader one place that lists what a mixin may rely on.
Nothing here runs: annotations only, and method stubs that exist for the type checker alone.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import tkinter as tk
    import tkinter.font as tkfont

    from ..document import Document
    from ..image import RGBA, Image, Point
    from ..transform import Clip
    from ..workset import WorkingSet
    from .canvas import PixelCanvas
    from .panels import Controls, SidePanel, StatusBar, TitleBar
    from .start import StartScreen


class AppState:
    """What App provides to FileActions, EditActions, ColourActions and ExtraActions."""

    root: tk.Tk
    doc: Document | None
    work: WorkingSet | None
    settings: dict[str, Any]
    canvas: PixelCanvas
    side: SidePanel
    titlebar: TitleBar
    controls: Controls
    status: StatusBar
    start: StartScreen
    fonts: dict[str, tkfont.Font]
    is_mac: bool
    masks: tuple[int, int, int]
    right_button: int
    middle_button: int
    tool: str
    prev_tool: str
    colour: RGBA
    prev_colour: RGBA
    pinned: list[str]
    clip: Clip | None
    compare: Image | None
    compare_path: str | None
    compare_mode: str
    show_checks: bool

    if TYPE_CHECKING:  # provided by App or by a sibling mixin
        def flash(self, msg: str, hint: bool = False, warn: bool = False) -> None: ...
        def edited(self, msg: str | None = None) -> None: ...
        def update_status(self) -> None: ...
        def selection_changed(self) -> None: ...
        def set_tool(self, tool: str) -> None: ...
        def restore_tool(self) -> None: ...
        def apply_records(self, records: list[dict], label: str) -> None: ...
        def confirm_discard(self) -> bool: ...
        def open_path(self, path: str, keep_view: bool = False, work: WorkingSet | None = None,
                      report: bool = True) -> bool: ...
        def show_file_label(self) -> None: ...
        def act_save(self, _e: Any = None) -> bool: ...
        def choose_colour(self, c: RGBA, apply: bool = False) -> None: ...
        def pick_colour(self, p: Point) -> None: ...
        def invalidate_checks(self) -> None: ...
        def check_hits(self) -> dict[str, list[Point]]: ...
        def display_image(self, img: Image) -> Image: ...
        def ghosting(self) -> bool: ...
        def view_size(self, img: Image) -> tuple[int, int]: ...
        def draw_overlays(self, pc: PixelCanvas, box: tuple[int, int, int, int]) -> None: ...
        def refresh_preview(self) -> None: ...


class CanvasState:
    """What PixelCanvas provides to MouseTools."""

    app: Any  # the App; typed loosely so the canvas does not import the whole window
    cv: tk.Canvas
    zoom: int
    ox: int
    oy: int
    hover: Point | None
    _drag: dict[str, Any] | None
    _pan: tuple[int, int, int, int] | None
    _wheel: float

    if TYPE_CHECKING:
        def pixel_at(self, sx: float, sy: float) -> Point: ...
        def pixel_float(self, sx: float, sy: float) -> tuple[float, float]: ...
        def request(self) -> None: ...
        def paint_pixels(self, points: list[Point]) -> None: ...
        def step_zoom(self, step: int, sx: float | None = None, sy: float | None = None) -> None: ...
        def _update_rulers_hover(self) -> None: ...
        def _draw_rubber(self) -> None: ...
