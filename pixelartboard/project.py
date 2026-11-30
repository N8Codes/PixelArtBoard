# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""Files on disk: safe save with a one-time backup, pinned swatches, app settings. (Navigation: workset.py.)"""
from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

from .image import parse_hex, to_hex

PROJECT_FILE = ".pixelartboard.json"
MAX_PINS = 256  # far more than the pinned row shows; a shared project file can claim any number


def natural_key(name: str):
    """'frame_10' after 'frame_9'."""
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


def backup_path(path: str) -> str:
    """Hidden on purpose: with its default settings, Android's asset packager skips dot files, so the backup is not
    packaged into the APK."""
    d, n = os.path.split(os.path.realpath(path))  # beside the real file, as save_png follows links
    return os.path.join(d, "." + n + ".bak")


def _replace_atomically(path: str, write, prefix: str, mode: int | None = None) -> None:
    """Write through a temp file in the same folder, then rename it over `path`: a crash or a full disk mid-write
    leaves the old file whole. `write(fh)` fills the temp file; `mode` is used when `path` does not exist yet."""
    folder = os.path.dirname(path) or "."
    fd, tmp = tempfile.mkstemp(prefix=prefix, suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "wb") as fh:
            write(fh)
        if os.path.exists(path):
            shutil.copymode(path, tmp)
        elif mode is not None:
            os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def _copy_atomically(src: str, dst: str) -> None:
    """Copy src to dst through a temp file in dst's folder: dst only ever appears whole. A backup that is never
    replaced must not be left half-written by a full disk, or the first version is gone for good."""
    fd, tmp = tempfile.mkstemp(prefix=".pab-", suffix=".tmp", dir=os.path.dirname(dst) or ".")
    os.close(fd)
    try:
        shutil.copy2(src, tmp)
        os.replace(tmp, dst)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def save_png(path: str, data: bytes) -> str | None:
    """Write atomically (temp file + rename). Before the first overwrite, copy the existing file to its backup,
    also atomically. Returns the backup path when one was made now. A symlink is followed: its target is what gets
    saved (and backed up), and the link stays a link."""
    path = os.path.realpath(path)
    made = None
    if os.path.exists(path):
        bak = backup_path(path)
        if not os.path.exists(bak):
            _copy_atomically(path, bak)
            made = bak
    _replace_atomically(path, lambda fh: fh.write(data), ".pab-", 0o644)
    return made


def write_text(path: str, text: str) -> None:
    """A UTF-8 text file (an exported edit log), atomically: a failed write leaves any old file whole."""
    _replace_atomically(path, lambda fh: fh.write(text.encode("utf-8")), ".pab-", 0o644)


# -- pinned swatches: nearest .pixelartboard.json at or above the image folder -----------------------------------
def project_file(image_path: str) -> str:
    folder = Path(image_path).resolve().parent
    for d in [folder, *folder.parents]:
        if (d / PROJECT_FILE).is_file():
            return str(d / PROJECT_FILE)
        if d == Path.home():
            break
    return str(folder / PROJECT_FILE)


def _read_project(image_path: str) -> tuple[dict, str | None]:
    """(contents, why they could not be read). A missing file is no problem; an unreadable one is."""
    p = project_file(image_path)
    if not os.path.exists(p):
        return {}, None
    try:
        with open(p, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError, RecursionError) as exc:  # ValueError covers bad JSON and bad UTF-8
        return {}, f"{p} cannot be read ({type(exc).__name__}): pins and checks use the defaults"
    if not isinstance(data, dict):
        return {}, f"{p} does not hold a JSON object: pins and checks use the defaults"
    return data, None


def load_project(image_path: str) -> dict:
    return _read_project(image_path)[0]


def project_problem(image_path: str) -> str | None:
    """Why the project file that applies to this image is being ignored, or None."""
    return _read_project(image_path)[1]


def load_pinned(image_path: str) -> list[str]:
    """The pinned colours as 'rrggbb' / 'rrggbbaa'. Anything that is not a colour is dropped: the project file can
    come with someone else's asset folder, and must never break the editor."""
    pins = load_project(image_path).get("pinned", [])
    if not isinstance(pins, list):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for h in pins:
        c = parse_hex(h) if isinstance(h, str) else None
        if c is not None and to_hex(c) not in seen:
            seen.add(to_hex(c))
            out.append(to_hex(c))
            if len(out) == MAX_PINS:
                break
    return out


def load_checks(image_path: str) -> dict:
    """The project's "checks" block (row limits, foreign colours); {} when there is none."""
    c = load_project(image_path).get("checks", {})
    return c if isinstance(c, dict) else {}


MAX_PROJECT_DEPTH = 64  # a real project file nests 3 levels deep


def _deeper_than(value, limit: int) -> bool:
    """value nests lists and objects more than `limit` levels deep. Walked without recursion, stopping at the limit."""
    stack = [(value, 1)]
    while stack:
        v, depth = stack.pop()
        if isinstance(v, (list, dict)):
            if depth > limit:
                return True
            stack.extend((c, depth + 1) for c in (v.values() if isinstance(v, dict) else v))
    return False


def save_pinned(image_path: str, pinned: list[str]) -> str:
    p = project_file(image_path)
    data = {}
    if os.path.exists(p):
        try:
            with open(p, encoding="utf-8") as fh:
                data = json.load(fh)
        except (ValueError, RecursionError) as exc:  # RecursionError: nested deeper than json can read
            raise ValueError(f"{p} is not JSON this app can read ({type(exc).__name__}); fix it by hand, pins "
                             "were not saved") from exc
        if not isinstance(data, dict):
            raise ValueError(f"{p} does not hold a JSON object; pins were not saved")
        if _deeper_than(data, MAX_PROJECT_DEPTH):  # checked before writing: indented, a deep file grows with the
            raise ValueError(f"{p} is nested too deeply to write back; fix it by hand, pins were not saved")  # square
    data["pinned"] = pinned
    try:
        text = json.dumps(data, indent=1) + "\n"
    except (ValueError, RecursionError) as exc:  # readable but too deep to write back (Python 3.15 reads deeper)
        raise ValueError(f"{p} holds JSON nested too deeply to write back; fix it by hand, pins were not "
                         "saved") from exc
    _replace_atomically(p, lambda fh: fh.write(text.encode("utf-8")), ".pixelartboard-", 0o644)
    return p


# -- per-user settings ------------------------------------------------------------------------------------------
def settings_path() -> str:
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / "PixelArtBoard"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "pixelartboard"
    return str(base / "settings.json")


_GEOMETRY = re.compile(r"\d{1,5}x\d{1,5}([+-]-?\d{1,5}[+-]-?\d{1,5})?")  # fullmatch: "$" allows a final "\n"
RECENT_KINDS = ("files", "folder", "image")


def _int(v, lo: int, hi: int) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi


def _rgb(v) -> bool:
    return isinstance(v, list) and len(v) == 3 and all(_int(c, 0, 255) for c in v)


def _recent_ok(e) -> bool:
    if not isinstance(e, dict) or e.get("kind") not in RECENT_KINDS:
        return False
    if not (e.get("current") is None or isinstance(e.get("current"), str)):
        return False
    if e["kind"] == "files":
        paths = e.get("paths")
        return isinstance(paths, list) and bool(paths) and all(isinstance(p, str) for p in paths)
    return isinstance(e.get("path"), str)


_SETTING_OK = {
    "geometry": lambda v: isinstance(v, str) and _GEOMETRY.fullmatch(v) is not None,
    "grid": lambda v: isinstance(v, bool),
    "bg": lambda v: v is None or _rgb(v),
    "bg_solid": _rgb,
    "last_dir": lambda v: isinstance(v, str),
    "export_format": lambda v: v in ("text", "json", "py"),
    "new_size": lambda v: isinstance(v, list) and len(v) == 2 and all(_int(c, 1, 4096) for c in v),
    "preview_scale": lambda v: _int(v, 2, 8) and v in (2, 3, 4, 6, 8),
    "recent": lambda v: isinstance(v, list),
}


def clean_settings(data) -> dict:
    """Only the known settings, each of the right shape. A hand-edited or damaged settings file loses the bad
    values (they fall back to the defaults) instead of stopping the app from starting."""
    if not isinstance(data, dict):
        return {}
    out = {k: v for k, v in data.items() if k in _SETTING_OK and _SETTING_OK[k](v)}
    if "recent" in out:
        out["recent"] = [e for e in out["recent"] if _recent_ok(e)]
    return out


def load_settings() -> dict:
    try:
        with open(settings_path(), encoding="utf-8") as fh:
            return clean_settings(json.load(fh))
    except (OSError, ValueError, RecursionError):
        return {}


def save_settings(settings: dict) -> str | None:
    """Write atomically, so a crash mid-write cannot lose the recent list. Returns None, or why the settings were
    not saved: they are a convenience, so the caller reports it and carries on."""
    p = settings_path()
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        text = json.dumps(settings, indent=1)
        _replace_atomically(p, lambda fh: fh.write(text.encode("utf-8")), ".settings-")
    except OSError as exc:
        return str(exc)
    return None
