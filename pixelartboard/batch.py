# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""Edits across several PNGs on disk: replace one colour, or apply one edit log to many frames.

Every function plans first (dry run: what would change in which file) and writes only when asked, each file
through project.save_png (atomic, first-version backup). Files that fail to read, to edit or to save are reported,
never skipped silently, and one bad file never stops the others.
"""
from __future__ import annotations

import os
from collections.abc import Callable
from typing import NamedTuple

from . import editlog, ops, png, project
from .image import RGBA, Image


class FileResult(NamedTuple):
    path: str
    changed: int          # pixels that change
    error: str | None  # why the file was not read, edited or saved, if it was not
    skipped: int = 0      # log lines outside this image
    frame: str | None = None  # the frame of a multi-frame log this file got, so the dry run shows the match


class Skip(ValueError):
    """This file gets no edit (say, a multi-frame log has no frame for it)."""


def split_open(paths: list[str], open_path: str | None) -> tuple[list[str], bool]:
    """(the paths that are not the open image, whether the open image is among them). Compared by real path, so
    the open image reached through a symlinked folder is still recognised and is never written behind its back."""
    here = os.path.realpath(open_path) if open_path else None
    others = [p for p in paths if os.path.realpath(p) != here]
    return others, len(others) != len(paths)


def _each(paths: list[str], edit: Callable[[Image, str], tuple[int, int]], write: bool,
          frame_of: Callable[[str], str | None] = lambda _p: None) -> list[FileResult]:
    out = []
    for path in paths:
        try:
            d = png.read(path)
        except (OSError, png.PngError) as exc:
            out.append(FileResult(path, 0, str(exc)))
            continue
        img = Image(d.width, d.height, d.rgba)
        frame = frame_of(path)
        try:
            changed, skipped = edit(img, path)
        except Skip as exc:
            out.append(FileResult(path, 0, str(exc)))
            continue
        except (KeyError, TypeError, ValueError) as exc:  # a malformed record: report it, keep going
            out.append(FileResult(path, 0, f"edit failed: {exc!r}"))
            continue
        if write and changed:
            try:
                project.save_png(path, png.encode(img.width, img.height, img.data))
            except OSError as exc:
                out.append(FileResult(path, 0, f"not saved: {exc}", skipped, frame))
                continue
        out.append(FileResult(path, changed, None, skipped, frame))
    return out


def replace_colour(paths: list[str], old: RGBA, new: RGBA, write: bool = False) -> list[FileResult]:
    def edit(img, _path):
        diff, _ = ops.replace_colour(img, old, new)
        return len(diff), 0
    return _each(paths, edit, write)


def apply_log(paths: list[str], records: list[dict], write: bool = False,
              frames: dict[str, list[dict]] | None = None) -> list[FileResult]:
    """Apply `records` to every file, or with `frames` (a multi-frame PIXEL_EDITS dict) each file's own frame,
    matched by editlog.dir_key; a file with no frame of its own is reported and left alone."""
    def edit(img, path):
        recs = records
        if frames is not None:
            key = editlog.dir_key(path)
            if key not in frames:
                raise Skip(f"no frame {key!r} in the log (it has {', '.join(map(repr, frames))})")
            recs = frames[key]
        oob = editlog.out_of_bounds(recs, img.width, img.height)
        inside = [r for r in recs if 0 <= r["x"] < img.width and 0 <= r["y"] < img.height]
        return len(ops.replay(img, inside)), len(oob)
    return _each(paths, edit, write, (lambda p: editlog.dir_key(p)) if frames is not None else (lambda _p: None))


def report(results: list[FileResult], verb: str) -> str:
    lines = []
    for r in results:
        name = os.path.basename(r.path)
        if r.error:
            lines.append(f"{name}: {r.error}")
        else:
            lines.append(f"{name}: {r.changed} px" + (f" (frame {r.frame!r})" if r.frame is not None else "")
                         + (f", {r.skipped} lines outside the image" if r.skipped else ""))
    files = sum(1 for r in results if r.changed)
    px = sum(r.changed for r in results)
    return f"{verb} {px} px in {files} of {len(results)} files\n" + "\n".join(lines)
