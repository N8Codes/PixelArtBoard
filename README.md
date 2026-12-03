# PixelArtBoard

A light desktop pixel editor for game sprites: open a PNG, click squares, change, move or remove them, save.
Built for sprite-sized images (up to a few hundred pixels a side); larger images work but each step gets slower.
Python standard library only (tkinter plus its own PNG codec). Tested on macOS; written for Linux too, not yet tested there.

## Install

Nothing to install from pip. You need Python 3.10+ with Tk 8.6 or newer.

| System | What to install |
|---|---|
| macOS | Python 3.12+ from [python.org](https://www.python.org/downloads/macos/) (bundles its own Tk 8.6 or newer). **Not** Apple's `/usr/bin/python3`: its Tk 8.5 draws blank windows on recent macOS. `./pab` finds the python.org one by itself. |
| macOS (Homebrew) | `brew install python@3.13 python-tk@3.13` |
| Debian / Ubuntu | `sudo apt install python3 python3-tk` |
| Fedora | `sudo dnf install python3 python3-tkinter` |
| Arch | `sudo pacman -S python tk` |

If Tk is missing, the app says so at startup and prints what to install on common systems.

## Run

```sh
./pab                                  # start screen: Open Folder, Open Images, or a recent set
./pab path/to/walk/                    # a folder: every PNG in it (or below it, if it has none of its own)
./pab south_1.png south_4.png          # just these images, in this order
./pab path/to/sprite.png               # one image; [ and ] step through its folder
python3 -m pixelartboard ...           # same, from this folder
PYTHON=python3.13 ./pab                # force an interpreter (pab otherwise picks one with Tk 8.6+)
```

Put it on your PATH: `ln -s "$PWD/pab" ~/.local/bin/pab` (Linux) or `/usr/local/bin/pab` (macOS).

## In the browser

A lean port runs in the browser at <https://n8codes.github.io/pixelartboard.html>: nothing to install, and your
images never leave the browser ([its privacy policy](https://n8codes.github.io/privacy-pixelartboard.html)). It reads
and writes pixels exactly as this app does (its tests compare it against this code), with the same editing tools,
shortcuts, swatches and edit-log formats, except that New image is Shift+N there (browsers keep Mod+N). Left out:
folders and recent sets, save in place and `.bak` files (it downloads instead), compare, the check overlay, replace
colour, batch changes to frames, the lasso, canvas size and rulers. Pins are kept in the browser instead of
`.pixelartboard.json`. Its code lives in the site's repository, under the same licence.

## How it works

- **Select, then act.** Pick squares (click, Shift-click, drag, magic, lasso), then click a swatch, type a hex, press
  Delete, or use the arrows. Pencil (B) and eraser (E) paint directly. Switching to the pencil, eraser or fill
  drops the selection you had, so the swatch you click to choose a paint colour does not fill it.
- **Move one** (arrows): the old square takes the pixel behind it, so moving an outline does not leave a hole. Hold Alt/Option to leave it transparent.
- **Move a part:** drag inside the selection with the Select tool (Alt/Option-drag copies). Copy (Mod+C) and paste
  (Mod+V) land at the same place, in any frame of the set, so a fix carries from frame to frame.
- **Draw:** pencil (B), Shift-click for a straight line from the last point; fill (G); flip the selection or the
  image (Shift+H / Shift+V); New Image (Mod+N; transparent or filled with a colour you
  pick) and Image → Canvas Size.
- **Scrolling:** when the zoomed image is bigger than its area, scroll bars appear on its right and bottom edges
  (panning and zooming move them too). The right-hand panel scrolls on its own, with the wheel or two fingers, when
  a big preview or a long colour list makes it taller than the window; every colour stays reachable.
- **Palette:** the image's colours, most used first, plus PINNED swatches. Pins live in `.pixelartboard.json`, the nearest
  one at or above the image's folder (put one at `sprites/hero/` to share pins across every animation folder). A
  new image starts with none; saving it into a project shows that project's pins, plus any pinned in the meantime.
- **Saving** writes 8-bit RGBA in place via a temp file. Before the first overwrite, the original is copied to
  `.<name>.png.bak` beside it and never replaced afterwards. The backup is a dot file because the Android Gradle plugin's
  default asset ignore patterns skip dot files (`.*`), so with default settings it is not packaged into an APK. To keep backups out of git, add `.*.png.bak` to `.gitignore`.
- **The working set** is what `[` `]` step through, keeping zoom and scroll: the folder you opened, the images you
  picked, or one image's folder. Click the file name in the title bar to jump to any image in it. A frame that cannot
  be read is skipped (the status bar names it) instead of stopping you there. Replace Colour's "all images" scope uses
  the same set.

## Edit log (Mod+E export, Mod+I import)

| Format | Looks like | Holds |
|---|---|---|
| Text | `35, 49 to #000000` · `59, 58 remove` · `33, 45 move east one` | Every step in order; moves stay moves |
| JSON | `{"file": "south.png", "edits": [{"x": 35, "y": 49, "rgba": "000000ff"}]}` | Net result per pixel |
| PIXEL_EDITS | `PIXEL_EDITS = {'s': {(35, 49): '000000', (59, 58): None}}` | Net result, as a dict a Python build script can paste in |

Import reads all three, plus `EDITS` / `PICK` header lines (skipped) and chat-style lines:
`35,49 to 35,53 move east one`, `36,47 move down one, fill #de9977`, `move E one`, `, leave empty`.
Every line is either used or listed: a malformed colour, a text line pasted under a `PIXEL_EDITS` dict, a value
that is not a quoted colour, a JSON object with no `"edits"` list, an edit outside the image. If anything is listed,
Apply asks before going ahead without it. `#` comments in a `PIXEL_EDITS` dict are comments: a commented-out pair is
not applied. What is applied is one undo step, and it applies completely or not at all.

A PIXEL_EDITS dict with several frames (`'s'`, `'n'`, ...) applies only the frame for the open image. The frame is
read from whole direction words in the file name or its folder: `south_3.png`, `south-west_1.png`, `southwest_1.png`,
`walk/south/2.png` and `hero_sw.png` all work, while `beast_n.png` is north (the `east` inside `beast` does not
count). Apply to frames gives each file its own frame, and its dry run names the frame each file gets. A JSON patch
made for another file says so before you apply it.

## Compare, checks, replace, batch

- **Compare** (Mod+K picks the image, C cycles): *ghost under* shows the other frame faintly where this one is
  empty (a standing pose under an attack pose, say), *ghost over* blends it on top, *side by side* draws it to the right at the
  same zoom. It stays while you step through frames with `[` `]`.
- **Check overlay** (H) outlines likely defects on the canvas: HOLE cyan (an empty square inside the body), INK
  orange (a dark pixel inside a fill), STRAY red (a lone pixel), FOREIGN green (a colour that should not be in this
  frame), and EDGE purple when you turn it on. Hover a flagged pixel to see its class named in the status bar. Shift+Mod+H selects every hit, so one swatch
  click fixes them all. Tune it per project in `.pixelartboard.json`, for example for 84x84 characters:

  ```json
  {"checks": {"hole_rows": [40, 62], "ink_rows": [49, 83], "ink_fill": "navy",
              "foreign": ["ac877e", "94807d"], "foreign_rows": [36, 47],
              "foreign_dirs": ["w", "sw", "nw"], "foreign_min_navy": 2}}
  ```
  | Key | Meaning |
  |---|---|
  | `hole_rows`, `ink_rows`, `edge_rows`, `foreign_rows` | `[first, last]` rows to check; default every row |
  | `ink_fill` | `"similar"` (default): dark inside any similar fill · `"navy"`: only inside navy-blue |
  | `foreign`, `foreign_dirs` | colours to flag, and the frame directions (`s`, `nw`, ...) they are wrong in, read from the file name |
  | `foreign_min_navy` | flag a foreign colour only when this many neighbours are navy |
  | `edge` | `true` adds EDGE: light pixels on the outline (noisy) |
- **Replace colour** (Mod+R): from the selected pixel's colour (or the previous colour) to the current one, in this
  image (undoable), every image in the set, or chosen files.
- **Apply an edit log to frames** (Shift+Mod+I, or "Apply to frames…" in Import): one log onto several PNGs.

Multi-file changes show a dry run (pixels per file) and ask first. The open image changes in memory as one undo step;
every other file is written at once, each keeping its hidden first-version `.bak`.

## Shortcuts

Mod is Cmd on macOS, Ctrl on Linux. Alt is Option on macOS. The same list is in the app under F1. On Linux, Ctrl+Y
also redoes.

**Tools**

| Keys | Action |
|---|---|
| V | Select tool: click, drag a rectangle; drag inside the selection moves it (Alt copies) |
| W | Magic select: connected pixels of one colour |
| L | Lasso select |
| B | Pencil; Shift-click draws a straight line from the last point |
| E | Eraser |
| G | Fill (bucket): connected colour; Alt-click fills that colour everywhere |
| I | Eyedropper (returns to the last tool) |

**Selection**

| Keys | Action |
|---|---|
| Mod+A | Select all |
| Mod+D / Esc | Select none |

**Edit**

| Keys | Action |
|---|---|
| Enter / F | Fill the selection with the current colour |
| Delete / Backspace | Remove the selection (transparent) |
| Arrows | Move the selection 1 px; old squares fill from behind |
| Alt+Arrows | Move 1 px, leave the old squares transparent |
| Mod+R | Replace a colour: this image, every image in the set, or chosen files |
| Mod+C | Copy the selection |
| Mod+X | Cut the selection (leaves it transparent) |
| Mod+V | Paste where it was copied from (works across frames), selected so you can drag it |
| Shift+H | Flip the selection (or the whole image) horizontally |
| Shift+V | Flip the selection (or the whole image) vertically |
| X | Swap current and previous colour |
| # | Type a hex colour |
| Mod+Z | Undo (no limit) |
| Shift+Mod+Z | Redo (Ctrl+Y too, on Linux) |

**View**

| Keys | Action |
|---|---|
| hold O | Show the original while held |
| Mod+= / = | Zoom in |
| Mod+− / − | Zoom out |
| Mod+0 / 0 | Fit to window |
| Mod+' | Grid on/off |
| M | Edit marks on/off (pink corner on every changed pixel, at 6x and above) |
| K | Background: checkerboard / solid colour |
| Space+drag, middle-drag | Pan |
| Wheel | Zoom about the cursor (Shift+wheel or Mod+wheel pans) |
| Two-finger trackpad scroll | Pan (Tk 9 on macOS; older Tk zooms instead) |

**Compare & check**

| Keys | Action |
|---|---|
| C | Compare: ghost under → ghost over → side by side → off |
| Mod+K | Choose the image to compare with (stays while you step through frames) |
| H | Check overlay: HOLE cyan, INK orange, STRAY red, FOREIGN green |
| Shift+Mod+H | Select every check hit (then fix them in one go) |

**File**

| Keys | Action |
|---|---|
| Mod+N | New image (choose the size and fill) |
| Mod+O | Open images: one (steps through its folder) or several |
| Shift+Mod+O | Open a folder: every PNG in it, or below it when it has none of its own |
| Mod+S | Save in place (keeps a hidden .bak of the first version) |
| Shift+Mod+S | Save as |
| [ / Page Up | Previous image in the set (keeps zoom and scroll) |
| ] / Page Down | Next image in the set; click the file name to jump to any |
| Mod+E | Export the edit log (text, JSON, PIXEL_EDITS) |
| Mod+I | Import an edit log and apply it |
| Shift+Mod+I | Apply an edit log to several frames |
| F1 / ? | This help |
| Mod+Q | Quit (asks to save unsaved changes) |

**Mouse**

| Keys | Action |
|---|---|
| Click | Select one pixel (Select tool) |
| Shift+click | Select the range from the last click |
| Mod+click | Toggle one pixel |
| Drag | Rectangle; Shift adds, Mod subtracts |
| Magic: click | Connected pixels of that colour |
| Magic: Alt+click | That colour everywhere |
| Right-click canvas | Pick the colour under the cursor |
| Pencil: Alt+click | Pick the colour under the cursor |
| Click swatch | Make it current and fill the selection |
| Drag swatch | Drop on a pixel or the selection to paint; on PINNED to pin or reorder |
| Right-click swatch | Image colour: select it everywhere. Pinned: unpin |
| Double-click current colour | System colour picker |

## Linux notes

- Install Tk with your distribution (`python3-tk`, `python3-tkinter` or `tk`); the app explains this if it is missing.
- Many window managers use Alt+drag to move windows, which swallows Alt-click and Alt-drag. If that happens, use the
  alternatives: right-click a swatch to select a colour everywhere, Edit → Copy and Paste instead of Alt-drag, and
  Alt+arrows (keyboard, not affected) to move without filling.

## Development

```sh
python3.13 -m venv .venv && .venv/bin/pip install -e ".[dev]"   # pytest, ruff, mypy (the app needs none of them)
.venv/bin/ruff check . && .venv/bin/mypy && .venv/bin/pytest -q
python3 -m unittest discover -s tests -t .                       # the same tests with the standard library only
PAB_SPRITES=/path/to/sprites python3 -m unittest tests.test_png
./pab --version                                # version and license notice
```

- `tests/test_png.py` checks every filter and colour type on generated images. With `PAB_SPRITES` set it also
  decodes, re-encodes and re-decodes every PNG under that folder and requires identical RGBA. If Pillow happens to be
  installed it is used as an independent reference decoder (tests only; the app never imports it).
- Everything outside `pixelartboard/ui/` is pure Python with no tkinter, so it is tested without a display.
- `tests/test_ui_smoke.py` drives the real window. It first checks, in a separate process, that Tk can open a
  window, and skips if not (where there is no usable window server Tk 9 can abort the process instead of failing
  politely, so it is never asked to in the test process itself).
- `tests/test_robustness.py`, `tests/test_input_accounting.py`, `tests/test_input_and_files.py`,
  `tests/test_strokes_and_parsing.py` and `tests/test_headers_and_labels.py` cover malformed input (edit logs in
  every format and mixed ones, `.pixelartboard.json`, settings, PNGs claiming huge sizes), writes that fail, and
  edits made while a stroke is still open. Where they can, they test a whole class with generated input: random
  junk mixed into a dict must always be reported, and what is taken from a `PIXEL_EDITS` dict must match what
  Python itself reads there.
- `tests/test_docs_match_code.py` keeps the shortcut tables below identical to the in-app Help, and checks that
  the package imports no networking module.
- `tests/test_launcher.py` runs the real `./pab` from a scratch checkout: through a chain of symlinks, and from a
  folder holding its own `tkinter.py`, which must never be imported.
- Optimised paths are tested against plain reference versions (`tests/checks_reference.py`, the reference compositor in `tests/test_v11.py`).
- `.github/workflows/test.yml` runs lint, types and tests on Ubuntu (under Xvfb) and macOS, Python 3.10, 3.13 and 3.15,
  then builds the sdist and runs the tests inside it, so a file missing from the published source fails CI.
- [TESTING.md](TESTING.md) is the by-hand checklist for a release.

## License

PixelArtBoard is free software: you can redistribute it and/or modify it under the terms of the
[GNU General Public License](LICENSE), version 3 or (at your option) any later version. It comes with ABSOLUTELY NO
WARRANTY. Copyright (C) 2026 N. W. Heard. `SPDX-License-Identifier: GPL-3.0-or-later`

## Privacy

PixelArtBoard makes no network connections and collects nothing. It writes only:

- the images you save, and the other files a batch change (Replace Colour, Apply to frames) rewrites after you
  confirm it: each through a short-lived hidden `.pab-*.tmp` in the same folder, renamed into place, with one hidden
  `.<name>.png.bak` beside it the first time it is overwritten (for a symlinked image: beside the file it points to);
- edit logs, only where you choose in Export → Save… (through a short-lived `.pab-*.tmp` beside it);
- `.pixelartboard.json` when you pin, unpin or reorder a swatch, or save a new image that has pins (they join that
  project's): the nearest one at or above the image's folder,
  else a new one in the image's folder (through a short-lived `.pixelartboard-*.tmp` beside it);
- its settings in `~/Library/Application Support/PixelArtBoard/settings.json` on macOS or
  `~/.config/pixelartboard/settings.json` (or under `$XDG_CONFIG_HOME`) on Linux: window size and position, view options (grid,
  background, preview scale, last new-image size, export format), the last folder opened, and the recent sets with
  the full paths of their folders and images (written through a short-lived `.settings-*.tmp` in the same folder).

Python itself may write `__pycache__` folders inside this checkout when it runs the code, and the system may keep
its own window state for the app; neither holds your images or paths.

## Limits

- PNG input: 8-bit (and 1/2/4-bit palette or grey), non-interlaced. 16-bit and interlaced files are refused with a message.
- Images up to 16 megapixels (4096×4096, at most 16384 on a side) open; larger ones are refused, because the
  pure-Python decoder would take minutes. Sprites are far below this.
- Saving always writes 8-bit RGBA and drops ancillary chunks (gamma, text).
- No drag-and-drop of files onto the window: plain Tk can't do it without a third-party extension.
- A malformed `.pixelartboard.json` value (pins, checks, any JSON number including `Infinity`, a value of the wrong
  type such as `true` for a row) or settings value is ignored and the default used, never an error. At most 256 pins
  are read. A project file that cannot be read at all is ignored and the status bar names it when an image opens;
  one too broken to update (invalid JSON, or nested too deeply to read or write back) is left alone, and the status bar says the pins were
  not saved.
- Opening a folder skips dot files, dot folders and build output (`build`, `node_modules`, `__pycache__`,
  `intermediates`, `outputs`). A folder's own PNGs are all opened; a walk below a folder stops at 5000 images and
  the status bar says so.
- A `PIXEL_EDITS` dict is read as Python reads it: frame names are quoted strings at its top level (`'s'`,
  `"hero's"`), and a pixel named twice keeps its last value. A colour split into strings side by side is listed,
  not guessed at. A dict with any other key, a frame inside another, or a frame named twice is reported and
  nothing is taken from it (or from that frame). In the text format a list bullet needs a space after it
  (`- 3, 4 remove`); `-3` is a bad line, never coordinate 3. Header lines (`EDITS pistol/s 2`) and rules (`---`)
  are skipped.
- Run `./pab` rather than `python3 -m pixelartboard` from a folder you don't trust: `-m` imports any `.py` file in
  the current folder that shares a name with a module the app uses, and `./pab` does not.
