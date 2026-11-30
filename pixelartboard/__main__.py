# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""python3 -m pixelartboard [folder | image.png ...]"""
import os
import sys

TK_HELP = """PixelArtBoard needs Tk (tkinter), which this Python does not have.
  Debian/Ubuntu:  sudo apt install python3-tk
  Fedora:         sudo dnf install python3-tkinter
  Arch:           sudo pacman -S tk
  macOS:          install Python 3.12+ from python.org (it includes Tk 8.6)"""


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in ("-V", "--version"):
        from . import NOTICE
        print(NOTICE)
        return 0
    if argv and argv[0] in ("-h", "--help"):
        print("usage: python3 -m pixelartboard [folder | image.png ...]   (or ./pab ...)\n"
              "  no arguments: start screen   folder: every PNG in it   images: step through those")
        return 0
    if sys.version_info < (3, 10):  # noqa: UP036  (deliberate: explains itself on an older Python)
        print(f"pixelartboard needs Python 3.10 or newer; this is {sys.version.split()[0]} ({sys.executable}).\n"
              "  macOS: brew install python@3.13 python-tk@3.13   (or Python from python.org)\n"
              "  Linux: install python3 (3.10+) and python3-tk from your distribution", file=sys.stderr)
        return 1
    try:
        import tkinter as tk
    except ImportError:
        print(TK_HELP, file=sys.stderr)
        return 1
    paths = [os.path.abspath(os.path.expanduser(a)) for a in argv]
    missing = [a for a, p in zip(argv, paths, strict=True) if not os.path.exists(p)]
    if missing and len(missing) == len(paths):
        print("pixelartboard: not found: " + ", ".join(missing), file=sys.stderr)
        return 2
    try:
        root = tk.Tk(className="PixelArtBoard")
    except tk.TclError as exc:
        print(f"pixelartboard: cannot open a window ({exc}). Is a display available?", file=sys.stderr)
        return 1
    if sys.platform == "darwin" and tk.TkVersion < 8.6:
        print(f"pixelartboard: this Python ({sys.executable}) has Apple's Tk {tk.TkVersion}, which draws blank or\n"
              "black windows on recent macOS. Install Python 3.12+ from https://www.python.org/downloads/macos/\n"
              "(it includes Tk 8.6); ./pab picks it up automatically.", file=sys.stderr)
    from .ui.app import App
    App(root, paths)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
