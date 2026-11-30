# Manual test checklist

Automated tests cover the logic (`python3 -m unittest discover -s tests -t .`). This list covers what only a person
at the screen can judge. Work on **copies** of real sprites, so a mistake costs nothing:

```sh
mkdir -p ~/pab-trial && cp path/to/some/frames/*.png ~/pab-trial/
./pab
```

## Start and files

- [ ] `./pab` with no arguments shows the start screen; Open Folder and Open Images both work.
- [ ] Open `~/pab-trial/`: the title bar shows `◀ name.png  1/N ▶`, centred; `[` `]` or the arrows step through,
      zoom and scroll stay.
- [ ] Zoom in until the image is bigger than its area: scroll bars appear on its right and bottom and move the
      view; zoom back out (or press 0) and they go. Open an image with many colours (or set the preview to 8x): the
      right panel scrolls with the wheel or two fingers, and PINNED is reachable at the bottom.
- [ ] Layout: the left is only the image; the editing buttons are in the right panel; `?` sits at the top right; the 1x
      preview sits beside the game-size one when it fits.
- [ ] Click the file name: the menu lists the set, the current one marked; picking one opens it.
- [ ] Quit and restart: the start screen lists the set under RECENT and reopens it at the same image.
- [ ] Open one image and step through its folder with `]`: RECENT gains one entry for that folder, not one per frame.
- [ ] `./pab a.png c.png` steps through just those two.

## View

- [ ] Opens fitted to the window; the mouse wheel zooms about the cursor, ⌘= / ⌘− (or `=` `−`) about the centre; ⌘0 fits again.
- [ ] Zoom to 40x: grid lines, gold line every 5, the x/y numbers line up with the squares.
- [ ] Space-drag, middle-drag and a two-finger trackpad scroll all pan.
- [ ] Hovering shows `x, y  #hex` in the status bar and highlights the column and row numbers.
- [ ] ⌘' hides the grid, K switches checkerboard and solid background, the previews update live.

## Edit

- [ ] Click a square, click a swatch: it changes. Shift-click makes a range, ⌘-click toggles one.
- [ ] Drag a rectangle; W (magic) picks a same-colour region; ⌥-click with W picks that colour everywhere.
- [ ] Arrow moves the selection one square and the old square takes the colour behind it; ⌥-arrow leaves it empty.
- [ ] Delete makes the selection transparent; B paints, E erases, I (or right-click) picks a colour.
- [ ] Type a hex in the right panel and press Enter; double-click the current colour (the big square) for the
      system picker; X, or a click on the small square, swaps colours.
- [ ] ⌘Z undoes everything one step at a time, ⇧⌘Z redoes; hold O to see the original.
- [ ] Drag a swatch onto a pixel; drag one onto PINNED; right-click a pinned swatch to unpin.
- [ ] Select a part and drag inside it: the pixels follow the mouse and land where you let go; ⌥-drag copies instead.
- [ ] ⌘C a part, `]` to the next frame, ⌘V: it lands at the same place, selected; arrows nudge it.
- [ ] Select a square, press B (or E, or G), then click a swatch: the square does not change; the selection is gone.
- [ ] Draw a long fast stroke with B at 6x and at 24x: the line keeps up with the mouse, with no gaps or lag.
- [ ] G fills a region; ⌥-click with G fills that colour everywhere.
- [ ] B, click one point, then Shift-click another: a straight line joins them.
- [ ] ⇧H and ⇧V flip the selection, or the whole image when nothing is selected.
- [ ] ⌘N makes a new image of the size you type, transparent or filled with the colour picked under Fill; Image → Canvas Size grows or crops around the anchor you pick.
- [ ] Canvas Size with the centre anchor: grow by 1, then shrink by 1, and the image is exactly as it was.
- [ ] Double-click the current colour (the big square): the system picker opens once the click is over.
- [ ] Open Replace Colour (or Import), press `]` in the main window, then Replace (or Apply): nothing changes and
      the status bar says the window closed because another image was opened.

## Save and logs

- [ ] ⌘S saves; a hidden `.name.png.bak` appears beside it (`ls -a`), and a second save leaves it unchanged.
- [ ] Switching image or quitting with unsaved changes asks "Save changes?" (Yes saves, No discards, Cancel stays).
- [ ] ⌘E shows Text, JSON and PIXEL_EDITS; Copy puts it on the clipboard.
- [ ] Undo everything, then ⌘I: the box starts empty; press Paste, and Apply reproduces the edits as one
      undo step.
- [ ] Hover a tool button: its tooltip says how it works; switching tools shows only its name in the status bar.
- [ ] A nonsense line in Import is listed as not understood; Apply then asks before applying the rest without it,
      and the status bar says how many lines were left out.
- [ ] Import a `PIXEL_EDITS` dict with an `'s'` and an `'n'` frame while a `south_*.png` is open: only the `'s'`
      edits are counted, and the info line names the frame.
- [ ] B, drag from inside the image out past its edge and along outside it: nothing is painted along the edge.

## Compare, checks, batch

- [ ] ⌘K picks a compare image; C cycles ghost under, ghost over, side by side, off.
- [ ] H shows the check overlay; hovering a flagged pixel names its class; ⇧⌘H selects all hits.
- [ ] ⌘R replaces a colour in this image (undoable), then across the set: the dry run lists pixels per file first.
- [ ] ⇧⌘I applies a log to several frames after the same dry run; with a multi-frame `PIXEL_EDITS` dict, each file
      in the dry run shows the frame it gets (`south-west_1.png: 3 px (frame 'sw')`).
- [ ] Put a damaged PNG (`printf junk > ~/pab-trial/x_2.png`) between two frames: `]` skips it and names it in the
      status bar.

## Report

For anything that looks or feels wrong, note the step, what you expected, what happened, and (for looks) a
screenshot. `./pab --version` prints the version to include.
