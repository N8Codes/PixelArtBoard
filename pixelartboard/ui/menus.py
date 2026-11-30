# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""Menus for the main window."""
import tkinter as tk


def build(app):
    """The menubar. Accelerators are labels only; the bindings come from keys.KEYMAP."""
    mod = "Command-" if app.is_mac else "Ctrl+"
    bar = tk.Menu(app.root)

    def menu(label, items):
        m = tk.Menu(bar, tearoff=False)
        for it in items:
            if it is None:
                m.add_separator()
            else:
                text, cmd, acc = it
                m.add_command(label=text, command=cmd, accelerator=acc.replace("Mod+", mod) if acc else "")
        bar.add_cascade(label=label, menu=m)
    menu("File", [("New Image…", app.act_new_image, "Mod+N"), ("Open Images…", app.act_open, "Mod+O"),
                  ("Open Folder…", app.act_open_folder, "Mod+Shift+O"), ("Save", app.act_save, "Mod+S"),
                  ("Save As…", app.act_save_as, "Mod+Shift+S"), None,
                  ("Previous Image", app.act_prev_image, "["), ("Next Image", app.act_next_image, "]"),
                      ("Start Screen", app.show_start, ""), None,
                  ("Export Edit Log…", app.act_export_log, "Mod+E"), ("Import Edit Log…", app.act_import_log, "Mod+I"),
                  ("Apply Edit Log to Frames…", app.act_batch_apply, "Mod+Shift+I")]
         + ([] if app.is_mac else [None, ("Quit", app.quit, "Ctrl+Q")]))
    menu("Edit", [("Undo", app.act_undo, "Mod+Z"), ("Redo", app.act_redo, "Mod+Shift+Z"), None,
                  ("Cut", app.act_cut, "Mod+X"), ("Copy", app.act_copy, "Mod+C"),
                  ("Paste", app.act_paste, "Mod+V"), None,
                  ("Fill Selection", app.act_fill, "Enter"), ("Remove Selection", app.act_remove, "Delete"),
                  ("Swap Colours", app.act_swap_colours, "X"), ("Replace Colour…", app.act_replace_colour, "Mod+R"),
                  ("System Colour Picker…", app.system_colour_picker, ""),
                  None, ("Select All", app.act_select_all, "Mod+A"), ("Select None", app.act_select_none, "Mod+D")])
    menu("View", [("Zoom In", app.act_zoom_in, "Mod+="), ("Zoom Out", app.act_zoom_out, "Mod+-"),
                  ("Fit", app.act_zoom_fit, "Mod+0"), None, ("Grid", app.act_toggle_grid, "Mod+'"),
                  ("Edit Marks", app.act_toggle_marks, "M"), ("Checkerboard / Solid", app.act_toggle_bg, "K"),
                  ("Background Colour…", app.choose_bg, "")])
    menu("Image", [("Canvas Size…", app.act_canvas_size, ""), None,
                   ("Flip Horizontal", app.act_flip_h, "Shift+H"), ("Flip Vertical", app.act_flip_v, "Shift+V")])
    menu("Compare", [("Compare With…", app.act_compare_open, "Mod+K"),
                     ("Cycle Ghost / Side by Side / Off", app.act_compare_cycle, "C"), None,
                     ("Check Overlay", app.act_toggle_checks, "H"),
                     ("Select Check Hits", app.act_select_hits, "Mod+Shift+H")])
    menu("Help", [("Shortcuts", app.act_help, "F1")])
    app.root.configure(menu=bar)
