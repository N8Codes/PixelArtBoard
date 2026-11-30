# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""The keymap: one table drives both the bindings and the Help window, so they cannot drift apart.

"Mod" is Command on macOS and Control on Linux. Each row: (action, sequences, keys as shown, what it does, group).
App binds every sequence to App.act_<action>.
"""
from __future__ import annotations

import sys

MAC = sys.platform == "darwin"
MOD = "Command" if MAC else "Control"
MOD_LABEL = "⌘" if MAC else "Ctrl+"
ALT_LABEL = "⌥" if MAC else "Alt+"
SHIFT_LABEL = "⇧" if MAC else "Shift+"


def masks(windowing: str):
    """event.state bits: (shift, primary modifier, alt/option). Tk numbers them differently on Aqua and X11."""
    if windowing == "aqua":
        return 0x1, 0x8, 0x10
    return 0x1, 0x4, 0x8


def mouse_buttons(windowing: str, tk_version: float = 8.6):
    """(right, middle) button numbers. Aqua before Tk 8.7 swaps 2 and 3; from 8.7 (Tk 9 included) macOS uses the
    X11 numbering, as Tk's own <<ContextMenu>> = <Button-3> binding shows."""
    return (2, 3) if windowing == "aqua" and tk_version < 8.7 else (3, 2)


def _k(*letters):
    out = []
    for ch in letters:
        out += [f"<Key-{ch}>", f"<Key-{ch.upper()}>"] if ch.isalpha() else [f"<Key-{ch}>"]
    return out


def L(text: str) -> str:
    return text.replace("Mod+", MOD_LABEL).replace("Shift+", SHIFT_LABEL).replace("Alt+", ALT_LABEL)


KEYMAP = [
    # Tools
    ("tool_select", ["<Key-v>", "<Key-V>"], "V",
     "Select tool: click, drag a rectangle; drag inside the selection moves it (Alt copies)", "Tools"),
    ("tool_magic", _k("w"), "W", "Magic select: connected pixels of one colour", "Tools"),
    ("tool_lasso", _k("l"), "L", "Lasso select", "Tools"),
    ("tool_pencil", _k("b"), "B", "Pencil; Shift-click draws a straight line from the last point", "Tools"),
    ("tool_eraser", _k("e"), "E", "Eraser", "Tools"),
    ("tool_fill", _k("g"), "G", "Fill (bucket): connected colour; Alt-click fills that colour everywhere", "Tools"),
    ("tool_picker", _k("i"), "I", "Eyedropper (returns to the last tool)", "Tools"),
    # Selection
    ("select_all", [f"<{MOD}-a>", f"<{MOD}-A>"], "Mod+A", "Select all", "Selection"),
    ("select_none", [f"<{MOD}-d>", f"<{MOD}-D>", "<Escape>"], "Mod+D  /  Esc", "Select none", "Selection"),
    # Edits
    ("fill", ["<Return>", "<KP_Enter>", *_k("f")], "Enter  /  F", "Fill the selection with the current colour", "Edit"),
    ("remove", ["<Delete>", "<BackSpace>"], "Delete  /  Backspace", "Remove the selection (transparent)", "Edit"),
    ("move_north", ["<Up>"], "Arrows", "Move the selection 1 px; old squares fill from behind", "Edit"),
    ("move_south", ["<Down>"], "", "", "Edit"),
    ("move_west", ["<Left>"], "", "", "Edit"),
    ("move_east", ["<Right>"], "", "", "Edit"),
    ("noop", [], "Alt+Arrows", "Move 1 px, leave the old squares transparent", "Edit"),
    ("replace_colour", [f"<{MOD}-r>", f"<{MOD}-R>"], "Mod+R",
     "Replace a colour: this image, every image in the set, or chosen files",
     "Edit"),
    ("copy", [f"<{MOD}-c>"], "Mod+C", "Copy the selection", "Edit"),
    ("cut", [f"<{MOD}-x>"], "Mod+X", "Cut the selection (leaves it transparent)", "Edit"),
    ("paste", [f"<{MOD}-v>"], "Mod+V",
     "Paste where it was copied from (works across frames), selected so you can drag it", "Edit"),
    ("flip_h", ["<Shift-Key-H>"], "Shift+H", "Flip the selection (or the whole image) horizontally", "Edit"),
    ("flip_v", ["<Shift-Key-V>"], "Shift+V", "Flip the selection (or the whole image) vertically", "Edit"),
    ("swap_colours", _k("x"), "X", "Swap current and previous colour", "Edit"),
    ("focus_hex", ["<numbersign>"], "#", "Type a hex colour", "Edit"),
    ("undo", [f"<{MOD}-z>"], "Mod+Z", "Undo (no limit)", "Edit"),
    ("redo", [f"<{MOD}-Z>", f"<{MOD}-Shift-z>", f"<{MOD}-Shift-Z>"] + ([] if MAC else ["<Control-y>"]),
     "Shift+Mod+Z", "Redo (Ctrl+Y too, on Linux)", "Edit"),  # one label on every platform: README shows it
    ("orig_down", ["<KeyPress-o>", "<KeyPress-O>"], "hold O", "Show the original while held", "View"),
    # View
    ("zoom_in", [f"<{MOD}-equal>", f"<{MOD}-plus>", "<Key-equal>", "<Key-plus>"], "Mod+=  /  =", "Zoom in", "View"),
    ("zoom_out", [f"<{MOD}-minus>", "<Key-minus>"], "Mod+−  /  −", "Zoom out", "View"),
    ("zoom_fit", [f"<{MOD}-Key-0>", "<Key-0>"], "Mod+0  /  0", "Fit to window", "View"),
    ("toggle_grid", [f"<{MOD}-apostrophe>", f"<{MOD}-quotedbl>"], "Mod+'", "Grid on/off", "View"),
    ("toggle_marks", _k("m"), "M", "Edit marks on/off (pink corner on every changed pixel, at 6x and above)", "View"),
    ("toggle_bg", _k("k"), "K", "Background: checkerboard / solid colour", "View"),
    ("noop", [], "Space+drag, middle-drag", "Pan", "View"),
    ("noop", [], "Wheel", "Zoom about the cursor (Shift+wheel or Mod+wheel pans)", "View"),
    ("noop", [], "Two-finger trackpad scroll", "Pan (Tk 9 on macOS; older Tk zooms instead)", "View"),
    # Compare & check
    ("compare_cycle", _k("c"), "C", "Compare: ghost under → ghost over → side by side → off", "Compare & check"),
    ("compare_open", [f"<{MOD}-k>", f"<{MOD}-K>"], "Mod+K",
     "Choose the image to compare with (stays while you step through frames)", "Compare & check"),
    ("toggle_checks", ["<Key-h>", "<Key-H>"], "H",
     "Check overlay: HOLE cyan, INK orange, STRAY red, FOREIGN green", "Compare & check"),
    ("select_hits", [f"<{MOD}-H>", f"<{MOD}-Shift-h>", f"<{MOD}-Shift-H>"], "Shift+Mod+H",
     "Select every check hit (then fix them in one go)", "Compare & check"),
    # File
    ("new_image", [f"<{MOD}-n>"], "Mod+N", "New image (choose the size and fill)", "File"),
    ("canvas_size", [], "", "", "File"),
    ("open", [f"<{MOD}-o>"], "Mod+O", "Open images: one (steps through its folder) or several", "File"),
    ("open_folder", [f"<{MOD}-O>", f"<{MOD}-Shift-o>", f"<{MOD}-Shift-O>"], "Shift+Mod+O",
     "Open a folder: every PNG in it, or below it when it has none of its own", "File"),
    ("save", [f"<{MOD}-s>"], "Mod+S", "Save in place (keeps a hidden .bak of the first version)", "File"),
    ("save_as", [f"<{MOD}-S>", f"<{MOD}-Shift-s>", f"<{MOD}-Shift-S>"], "Shift+Mod+S", "Save as", "File"),
    ("prev_image", ["<bracketleft>", "<Prior>"], "[  /  Page Up",
     "Previous image in the set (keeps zoom and scroll)", "File"),
    ("next_image", ["<bracketright>", "<Next>"], "]  /  Page Down",
     "Next image in the set; click the file name to jump to any", "File"),
    ("export_log", [f"<{MOD}-e>"], "Mod+E", "Export the edit log (text, JSON, PIXEL_EDITS)", "File"),
    ("import_log", [f"<{MOD}-i>"], "Mod+I", "Import an edit log and apply it", "File"),
    ("batch_apply", [f"<{MOD}-I>", f"<{MOD}-Shift-i>", f"<{MOD}-Shift-I>"], "Shift+Mod+I",
     "Apply an edit log to several frames", "File"),
    ("help", ["<F1>", "<question>"], "F1  /  ?", "This help", "File"),
    # macOS: Cmd+Q comes from the application menu (tk::mac::Quit), so it needs no binding of its own
    ("quit", [] if MAC else ["<Control-q>", "<Control-Q>"], "Mod+Q", "Quit (asks to save unsaved changes)", "File"),
]

MOUSE_HELP = [
    ("Click", "Select one pixel (Select tool)"),
    ("Shift+click", "Select the range from the last click"),
    ("Mod+click", "Toggle one pixel"),
    ("Drag", "Rectangle; Shift adds, Mod subtracts"),
    ("Magic: click", "Connected pixels of that colour"),
    ("Magic: Alt+click", "That colour everywhere"),
    ("Right-click canvas", "Pick the colour under the cursor"),
    ("Pencil: Alt+click", "Pick the colour under the cursor"),
    ("Click swatch", "Make it current and fill the selection"),
    ("Drag swatch", "Drop on a pixel or the selection to paint; on PINNED to pin or reorder"),
    ("Right-click swatch", "Image colour: select it everywhere. Pinned: unpin"),
    ("Double-click current colour", "System colour picker"),
]


def help_rows():
    """[(group, keys, text)] for the Help window, the rows with blank text folded into the one above."""
    rows = []
    for _action, _seqs, keys, text, group in KEYMAP:
        if keys:
            rows.append((group, L(keys), text))
    rows += [("Mouse", L(k), t) for k, t in MOUSE_HELP]
    return rows
