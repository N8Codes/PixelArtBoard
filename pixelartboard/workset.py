# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""The working set: the images previous/next steps through. Opened as a folder, a hand-picked list, or one image
(which means its folder). Also the short list of recently opened sets shown on the start screen."""
from __future__ import annotations

import os

from .project import natural_key

RECENT_MAX = 8
WALK_LIMIT = 5000  # images collected from below a folder; past this the set stops and says so
SKIP_DIRS = {"build", "node_modules", "__pycache__", "intermediates", "outputs"}  # generated, never source art


def pngs_in(folder: str, limit: int = WALK_LIMIT) -> tuple[list[str], bool]:
    """(paths, cut short). PNGs directly in folder (dot files skipped), in natural order, all of them. If there are
    none, every PNG below it, so opening `sprites/hero/` gives all its animation frames: each folder's own images,
    then its subfolders, both in natural order (frame2 before frame10). That walk skips dot folders and build
    output, and stops at `limit` images, keeping the first ones in that order; cut short is True only when at least
    one image was left out."""
    folder = os.path.abspath(folder)

    def visible(n):
        return n.lower().endswith(".png") and not n.startswith(".")

    try:
        listing = os.listdir(folder)
    except OSError:  # unreadable (permissions) or gone: an empty set, which the UI reports
        return [], False
    names = [n for n in listing if visible(n) and os.path.isfile(os.path.join(folder, n))]
    if names:
        return [os.path.join(folder, n) for n in sorted(names, key=natural_key)], False
    found = []
    for d, dirs, files in os.walk(folder):  # in set order: each folder's own images, then its subfolders, natural
        dirs[:] = sorted((x for x in dirs if not x.startswith(".") and x not in SKIP_DIRS), key=natural_key)
        found += [os.path.join(d, n) for n in sorted(files, key=natural_key) if visible(n)]
        if len(found) > limit:  # one past the limit proves something was left out
            break
    return found[:limit], len(found) > limit


class WorkingSet:
    def __init__(self, paths: list[str], kind: str, root: str | None = None):
        self.paths = [os.path.abspath(p) for p in paths]
        self.kind = kind  # "folder", "files" or "image"
        self.root = os.path.abspath(root) if root else (os.path.dirname(self.paths[0]) if self.paths else None)

    truncated = False  # the folder walk stopped at WALK_LIMIT and left images out

    @classmethod
    def folder(cls, folder: str, limit: int = WALK_LIMIT) -> WorkingSet:
        paths, ws_cut = pngs_in(folder, limit)
        ws = cls(paths, "folder", folder)
        ws.truncated = ws_cut
        return ws

    @classmethod
    def files(cls, paths: list[str]) -> WorkingSet:
        seen, out = set(), []
        for p in paths:
            a = os.path.abspath(p)
            if a not in seen:
                seen.add(a)
                out.append(a)
        return cls(out, "files")

    @classmethod
    def of_image(cls, path: str) -> WorkingSet:
        ws = cls(pngs_in(os.path.dirname(os.path.abspath(path)))[0], "image", os.path.dirname(os.path.abspath(path)))
        if os.path.abspath(path) not in ws.paths:  # a hidden or oddly named file: still navigable on its own
            ws.paths.insert(0, os.path.abspath(path))
        return ws

    def __len__(self):
        return len(self.paths)

    def __contains__(self, path) -> bool:
        return os.path.abspath(path) in self.paths

    def position(self, path: str) -> tuple[int, int]:
        """(1-based index, count); index 0 when path is not in the set."""
        a = os.path.abspath(path)
        return (self.paths.index(a) + 1 if a in self.paths else 0, len(self.paths))

    def step(self, path: str, n: int) -> str | None:
        """The image n steps from path, wrapping round. None when there is nowhere else to go."""
        if len(self.paths) < 2 and os.path.abspath(path) in self.paths:
            return None
        if os.path.abspath(path) not in self.paths:
            return self.paths[0] if self.paths else None
        return self.paths[(self.paths.index(os.path.abspath(path)) + n) % len(self.paths)]

    def label(self, path: str | None = None) -> str:
        """For the title and the start screen: the file name, then where it sits in the set."""
        name = os.path.basename(path) if path else os.path.basename(self.root or "")
        if path and len(self.paths) > 1 and self.root and self.kind == "folder" and os.path.dirname(path) != self.root:
            name = os.path.relpath(path, self.root)
        i, n = self.position(path) if path else (0, len(self.paths))
        return f"{name}  {i}/{n}" if n > 1 and i else name

    # -- recent list (kept in the user settings) ---------------------------------------------------------------
    def to_recent(self, current: str | None = None) -> dict:
        if self.kind == "files":
            return {"kind": "files", "paths": self.paths, "current": current}
        return {"kind": "folder" if self.kind == "folder" else "image", "path": self.root if self.kind == "folder"
                else (current or (self.paths[0] if self.paths else "")), "current": current}


def recent_label(entry: dict) -> str:
    kind = entry.get("kind")
    if kind == "files":
        paths = entry.get("paths") or []
        return f"{len(paths)} images in {os.path.basename(os.path.dirname(paths[0])) if paths else '?'}"
    p = entry.get("path") or ""
    return (os.path.basename(p.rstrip("/")) + "/") if kind == "folder" else os.path.basename(p)


def recent_key(entry: dict):
    """What makes two entries the same set. One image's set is its folder, so stepping through it moves that one
    entry to the top instead of filling the list with every frame."""
    if entry.get("kind") == "image":
        return ("image", os.path.dirname(entry.get("path") or ""))
    return (entry.get("kind"), tuple(entry.get("paths") or ()) or entry.get("path"))


def add_recent(recent: list, entry: dict) -> list:
    """Newest first, no duplicates, at most RECENT_MAX."""
    key = recent_key(entry)
    rest = [e for e in recent if isinstance(e, dict) and recent_key(e) != key]
    return [entry, *rest[:RECENT_MAX - 1]]


def from_recent(entry: dict) -> tuple[WorkingSet | None, str | None]:
    """Rebuild a recent set and the image to open; (None, None) when it no longer exists on disk."""
    kind = entry.get("kind")
    if kind == "files":
        paths = [p for p in entry.get("paths") or [] if os.path.isfile(p)]
        if not paths:
            return None, None
        ws = WorkingSet.files(paths)
    elif kind == "folder" and os.path.isdir(entry.get("path") or ""):
        ws = WorkingSet.folder(entry["path"])
    elif kind == "image" and os.path.isfile(entry.get("path") or ""):
        ws = WorkingSet.of_image(entry["path"])
    else:
        return None, None
    if not ws.paths:
        return None, None
    cur = entry.get("current")
    return ws, cur if cur and cur in ws else ws.paths[0]


def from_args(args: list[str]) -> tuple[WorkingSet | None, str | None, list[str]]:
    """Command line: one folder, one image, or several images. Returns (set, first image, problems)."""
    problems = [a for a in args if not os.path.exists(a)]
    args = [a for a in args if os.path.exists(a)]
    if not args:
        return None, None, problems
    if len(args) == 1 and os.path.isdir(args[0]):
        ws = WorkingSet.folder(args[0])
        if not ws.paths:
            return None, None, [*problems, f"{args[0]}: no PNG files in it"]
        return ws, ws.paths[0], problems
    files = [a for a in args if os.path.isfile(a)]
    problems += [f"{a}: a folder can only be opened on its own" for a in args if os.path.isdir(a)]
    if not files:
        return None, None, problems
    ws = WorkingSet.of_image(files[0]) if len(files) == 1 else WorkingSet.files(files)
    return ws, os.path.abspath(files[0]), problems
