# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""Edit log export and import: plain text a person or an AI assistant can read and write, a JSON patch,
and a Python dict for build scripts.

Text     35, 49 to #000000 / 59, 58 remove / 33, 45 move east one[, leave empty | , fill #hex | , fill from behind]
         A range "35,49 to 35,53 move east one" covers the rectangle between the two points.
JSON     {"file": "south_3.png", "edits": [{"x": 35, "y": 49, "rgba": "000000ff"}, {"x": 59, "y": 58, "rgba": null}]}
Python   PIXEL_EDITS = {'s': {(35, 49): '000000', (59, 58): None}}
         (one frame per key; with several, the open image takes the frame its file name maps to via dir_key)
"""
from __future__ import annotations

import ast
import bisect
import datetime as _dt
import itertools
import json
import os
import re
import warnings

from . import ops
from .image import CLEAR, RGBA, Point, parse_hex, to_hex

_DIR_WORDS = {"north": "north", "n": "north", "up": "north", "south": "south", "s": "south", "down": "south",
              "east": "east", "e": "east", "right": "east", "west": "west", "w": "west", "left": "west"}
_HEX = r"#?([0-9a-fA-F]{8}|[0-9a-fA-F]{6})"
_NUM = r"(\d{1,9})"  # no sprite is wider; a longer number is a bad line, never an int() too big to convert
_LINE = re.compile(
    r"^\s*" + _NUM + r"\s*,\s*" + _NUM + r"(?:\s+to\s+" + _NUM + r"\s*,\s*" + _NUM + r")?\s+"
    r"(?:(?:to|=)\s+" + _HEX + r"|(remove|clear|delete)"
    r"|move\s+([a-zA-Z]+)(?:\s+one)?"
    r"(?:\s*,\s*(?:fill\s+" + _HEX + r"|(leave empty|empty)|(fill from behind)))?)\s*\.?\s*$",
    re.IGNORECASE)
# any quoted value is captured, so a malformed colour is reported as a bad line instead of slipping through
_PY_PAIR = re.compile(r"\(\s*" + _NUM + r"\s*,\s*" + _NUM + r"\s*\)\s*:\s*(?:'([^'\n]*)'|\"([^\"\n]*)\"|(None))")
# a frame name is a one-line quoted string, read as Python reads it ('s', "hero's", 'a\'b"c'); any other key is
# reported, never guessed at
_KEY = r"""('(?:[^'\\\n]|\\.)+'|"(?:[^"\\\n]|\\.)+")\s*:\s*"""
_PY_FRAME_HEAD = re.compile(_KEY + r"\{")  # 's': {  (whether or not its body reads)
_STR = r"'(?:[^'\\\n]|\\.)*'" + "|" + r'"(?:[^"\\\n]|\\.)*"'  # a one-line quoted string, \' and \" included
_PY_BODY = re.compile(r"(?:[^{}'\"]|" + _STR + r")*\}")  # up to the frame's closing brace; one in a string is text
# what a PIXEL_EDITS dict may hold besides pairs: the assignment and the frame names
_PY_HEAD = re.compile(r"PIXEL_EDITS\s*(?::[^=\n]*)?=|" + _KEY + r"(?=\{)")
MAX_RANGE = 256 * 256  # pixels one range line may cover
_BULLET = re.compile(r"^[-*•]+\s+")  # a bullet is followed by a space; "-1" or "--3" is a number, a bad line
# "EDITS pistol/s 2", "PICK": a header word and no coordinate pair; "---", "* * *", "-": a rule or an empty bullet
_HEADER = re.compile(r"^(?:(?:EDITS|PICK)\b(?!.*\d\s*,\s*\d).*|[-*•_=\s]+)$")
_LONG = {"south": "s", "north": "n", "east": "e", "west": "w"}
_JOINED = {"southeast": "se", "southwest": "sw", "northeast": "ne", "northwest": "nw"}
_SHORT = ("se", "sw", "ne", "nw", "s", "n", "e", "w")


def _rgba_text(c: RGBA) -> str:
    return "remove" if c[3] == 0 else "to #" + to_hex(c)


def record_line(r: dict) -> str:
    if r["op"] == "set":
        return f"{r['x']}, {r['y']} {_rgba_text(r['rgba'])}"
    fill = r.get("fill")
    tail = "" if fill is None else ", leave empty" if fill == "empty" else ", fill #" + to_hex(fill)
    return f"{r['x']}, {r['y']} move {r['dir']} one{tail}"


def to_text(records: list[dict], filename: str = "", when: _dt.datetime | None = None) -> str:
    when = when or _dt.datetime.now()
    head = f"# PixelArtBoard export {filename} {when:%Y-%m-%d %H:%M}".replace("  ", " ")
    return "\n".join([head] + [record_line(r) for r in records]) + "\n"


def to_json(net: dict[Point, RGBA], filename: str = "") -> str:
    edits = [{"x": x, "y": y, "rgba": None if c[3] == 0 else "{:02x}{:02x}{:02x}{:02x}".format(*c)}
             for (x, y), c in sorted(net.items(), key=lambda kv: (kv[0][1], kv[0][0]))]
    return json.dumps({"file": filename, "edits": edits}, indent=1) + "\n"


def dir_key(filename: str) -> str:
    """'s', 'ne', ... from a frame name like 'south-east_3.png', 'southwest_1.png', 'walk/north/2.png' or
    'hero_s.png'; else the file stem.

    Only whole words count, so 'beast_n.png' is 'n' (not east) and 'news.png' is no direction at all. Only the
    frame's own folder and name are read: a parent like 'western_town' must not read as west."""
    parts = filename.replace("\\", "/").split("/")[-2:]
    parts[-1] = os.path.splitext(parts[-1])[0]
    words = re.findall(r"[a-z]+|\d+", "/".join(parts).lower())
    for w in words:
        if w in _JOINED:
            return _JOINED[w]
    for a, b in itertools.pairwise(words):  # 'south-east', 'south_east', 'south/east'
        if a in ("south", "north") and b in ("east", "west"):
            return _LONG[a] + _LONG[b]
    for w in words:
        if w in _LONG:
            return _LONG[w]
    for short in _SHORT:
        if short in words:
            return short
    return os.path.splitext(os.path.basename(filename))[0] or "frame"


def to_pixel_edits(net: dict[Point, RGBA], key: str) -> str:
    items = sorted(net.items(), key=lambda kv: (kv[0][1], kv[0][0]))
    pairs = [f"({x}, {y}): " + ("None" if c[3] == 0 else repr(to_hex(c))) for (x, y), c in items]
    lines, cur = [], ""
    for p in pairs:
        if cur and len(cur) + len(p) + 2 > 110:
            lines.append(cur + ",")
            cur = ""
        cur = (cur + ", " if cur else "") + p
    if cur:
        lines.append(cur)
    body = "\n".join("          " + ln for ln in lines)
    if not lines:
        return f"PIXEL_EDITS = {{\n    {key!r}: {{}},\n}}\n"
    return f"PIXEL_EDITS = {{\n    {key!r}: {{\n{body}}},\n}}\n"


# -- import ------------------------------------------------------------------------------------------------------
def _rect_points(x0, y0, x1, y1) -> list[Point]:
    xa, xb = sorted((x0, x1))
    ya, yb = sorted((y0, y1))
    return [(x, y) for y in range(ya, yb + 1) for x in range(xa, xb + 1)]


def parse_text(text: str) -> tuple[list[dict], list[tuple[int, str]]]:
    """Records in order, plus (line number, line) for every line that is not a comment/header and did not parse."""
    records: list[dict] = []
    bad: list[tuple[int, str]] = []
    for n, raw in enumerate(text.splitlines(), 1):
        line = _BULLET.sub("", raw.strip())  # "- 1, 2 remove": a list bullet, never the minus of "-1, 2"
        if not line or line.startswith("#") or _HEADER.match(line):
            continue
        m = _LINE.match(line)
        if not m:
            bad.append((n, raw))
            continue
        x0, y0 = int(m.group(1)), int(m.group(2))
        if m.group(3):
            x1, y1 = int(m.group(3)), int(m.group(4))
            if (abs(x1 - x0) + 1) * (abs(y1 - y0) + 1) > MAX_RANGE:
                bad.append((n, raw))  # far larger than any sprite: a typo, and expanding it would hang
                continue
            pts = _rect_points(x0, y0, x1, y1)
        else:
            pts = [(x0, y0)]
        hex_set, removed, word, hex_fill, empty, _behind = m.group(5, 6, 7, 8, 9, 10)
        if hex_set:
            c = parse_hex(hex_set)
            records += [{"op": "set", "x": x, "y": y, "rgba": c} for x, y in pts]
        elif removed:
            records += [{"op": "set", "x": x, "y": y, "rgba": CLEAR} for x, y in pts]
        else:
            d = _DIR_WORDS.get(word.lower())
            if not d:
                bad.append((n, raw))
                continue
            fill = parse_hex(hex_fill) if hex_fill else "empty" if empty else None
            dx, dy = ops.DIRS[d]
            for x, y in sorted(pts, key=lambda p: (-(p[0] * dx + p[1] * dy), p[1], p[0])):
                records.append({"op": "move", "x": x, "y": y, "dir": d, "fill": fill})
    return records, bad


def _coord(v) -> int:
    """A JSON coordinate: an integer (or a whole-number float or numeric string), never a bool or 2.9."""
    if isinstance(v, bool) or (isinstance(v, float) and not v.is_integer()):
        raise ValueError(v)
    return int(v)


def parse_json(text: str) -> tuple[list[dict], list[tuple[int, str]]]:
    """Raises ValueError when the text is not a JSON patch (so parse can try the other formats)."""
    data = json.loads(text)
    if isinstance(data, dict) and "edits" not in data:  # valid JSON, but nothing in it says what to change
        return [], [(0, 'a JSON object with no "edits" list, so nothing was taken')]
    edits = data.get("edits") if isinstance(data, dict) else data
    if not isinstance(edits, list):
        raise ValueError("no list of edits")
    records, bad = [], []
    for i, e in enumerate(edits, 1):
        try:
            x, y, v = _coord(e["x"]), _coord(e["y"]), e["rgba"]  # no "rgba" is a bad line, never a removal
            c = CLEAR if v is None else parse_hex(v) if isinstance(v, str) else None  # 255 is not '#225555'
            if c is None:
                raise ValueError(v)
        except (KeyError, TypeError, ValueError, AttributeError):
            bad.append((i, json.dumps(e)))
            continue
        records.append({"op": "set", "x": x, "y": y, "rgba": c})
    return records, bad


def json_file(text: str) -> str | None:
    """The "file" a JSON patch says it was made for, if the text is one and names it."""
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        return None
    f = data.get("file") if isinstance(data, dict) else None
    return f if isinstance(f, str) and f else None


def _strip_comments(text: str) -> str:
    """text with every Python comment ('#' to the end of the line, outside quotes) blanked to spaces, so a
    commented-out pair is not applied and every offset and line number stays where it was."""
    out = []
    for line in text.split("\n"):
        quote, escaped = None, False
        for i, ch in enumerate(line):
            if quote:
                quote = None if ch == quote and not escaped else quote
                escaped = ch == "\\" and not escaped
            elif ch in "'\"":
                quote = ch
            elif ch == "#":
                line = line[:i] + " " * (len(line) - i)
                break
        out.append(line)
    return "\n".join(out)


def _blank(m: re.Match) -> str:
    return re.sub(r"[^\n]", " ", m.group())


def _line_finder(text: str):
    """pos -> 1-based line number, by binary search (counting newlines per lookup is quadratic on a big paste)."""
    starts = [0] + [i + 1 for i, ch in enumerate(text) if ch == "\n"]
    return lambda pos: bisect.bisect_right(starts, pos)


_NEXT_STRING = re.compile(r"""\s*['"]""")
_PY_KEY = re.compile(r"\(\s*" + _NUM + r"\s*,\s*" + _NUM + r"\s*\)\s*:")  # a pixel key, whatever its value


def _pairs(clean: str, keys_only: str, start: int, end: int, lines: list[str], line_of) -> tuple[list[tuple], list]:
    """Every (x, y): value pair in clean[start:end] as (line, (x, y), record or None). A value that is not a
    colour, or one Python would join with the string after it ('000000' '00' is one colour to Python), is a bad
    line and gives no record."""
    found: list[tuple] = []
    bad: list[tuple[int, str]] = []
    # keys_only is clean with its strings blanked (once per parse, not per frame): "(1, 1):" in a string is no key
    for k in _PY_KEY.finditer(keys_only, start, end):  # every key, so a pixel whose last value is unreadable counts
        m = _PY_PAIR.match(clean, k.start(), end)
        n = line_of(k.start())
        if m is None:  # (1, 1): 0 or (1, 1): (255, 0, 0): not a colour; the line is reported below as well
            bad.append((n, lines[n - 1]))
            found.append((n, (int(k.group(1)), int(k.group(2))), None))
            continue
        v = m.group(3) if m.group(3) is not None else m.group(4)
        joined = v is not None and _NEXT_STRING.match(clean, m.end()) is not None
        c = None if joined else CLEAR if v is None else parse_hex(v)
        xy = (int(m.group(1)), int(m.group(2)))
        if c is None:
            bad.append((n, lines[n - 1]))
            found.append((n, xy, None))
            continue
        found.append((n, xy, {"op": "set", "x": xy[0], "y": xy[1], "rgba": c}))
    return found, bad


def _last_wins(found: list[tuple], bad: dict[int, str]) -> list[dict]:
    """A frame's records as Python reads the dict: a pixel named twice keeps its last value only, and nothing is
    taken for it when that last one is on a reported line (a line is used or listed, never both)."""
    last: dict[Point, tuple[int, dict | None]] = {}
    for n, xy, rec in found:
        last.pop(xy, None)  # re-inserted, so the records keep the order of each pixel's last mention
        last[xy] = (n, rec)
    return [rec for n, rec in last.values() if rec is not None and n not in bad]


def _blank_strings(clean: str) -> str:
    """clean with every quoted string blanked to spaces: braces and keys inside strings are text, and every offset
    stays where it was."""
    return re.sub(_STR, lambda m: " " * len(m.group()), clean)


def _depths(blank: str, positions: list[int]) -> list[int]:
    """The brace depth at each of the sorted positions, in text whose strings are blanked."""
    out, depth, at = [], 0, 0
    for pos in positions:
        chunk = blank[at:pos]
        depth += chunk.count("{") - chunk.count("}")
        out.append(depth)
        at = pos
    return out


def _braces_match(clean: str) -> bool:
    """Every '{' outside a string is closed, in order. A paste cut short leaves one open."""
    depth = 0
    for ch in re.sub(_STR, "", clean):
        depth += (ch == "{") - (ch == "}")
        if depth < 0:
            return False
    return depth == 0


def _frame_name(quoted: str) -> str | None:
    """The frame name a quoted key spells, escapes included, or None when Python could not read it ('\\N{x}')."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # an unknown escape like '\\q' is a warning in Python, kept as written
            name = ast.literal_eval(quoted)  # a string literal only: literal_eval runs no code
    except (SyntaxError, ValueError):
        return None
    return name if isinstance(name, str) else None


def _opens_a_frame(clean: str, pos: int) -> bool:
    """A frame name sits right after the dict's '{' or a ','; anywhere else (inside 'hero\\'s', say) it is not one."""
    i = pos - 1
    while i >= 0 and clean[i] in " \t\r\n":
        i -= 1
    return i >= 0 and clean[i] in "{,"


def parse_frames(text: str) -> tuple[dict[str, list[dict]], list[tuple[int, str]]]:
    """A PIXEL_EDITS dict, frame by frame: {key: records}. Pairs not inside a named frame go under "" when there
    are no named frames at all.

    Every character is accounted for: a line holding anything besides pairs, frame names, `PIXEL_EDITS =` and
    dict punctuation is a bad line (a text-format edit pasted below the dict, a tuple value, another variable),
    and so is a pair outside every frame when the dict has frames. A line is used or listed, never both: nothing
    is taken from a reported line. A pixel named twice in a frame keeps its last value, as in Python. Taken as
    nothing, and said so, because guessing would put edits in the wrong frame: a dict with a key that is not a
    quoted name (1, s, an f-string), a frame inside another, a frame that is never closed, and a name used twice.
    Braces that do not match (a paste cut short) are reported. Nothing is dropped unlisted."""
    lines = text.split("\n")
    clean = _strip_comments(text)
    line_of = _line_finder(clean)
    found: dict[str, list[tuple]] = {}  # frame -> every pair in it, as (line, (x, y), record or None)
    bad: dict[int, str] = {}
    heads = list(_PY_FRAME_HEAD.finditer(clean))
    readable = all(_opens_a_frame(clean, h.start()) and _frame_name(h.group(1)) is not None for h in heads)
    keys_only = _blank_strings(clean)
    depths = set(_depths(keys_only, [h.start() for h in heads]))
    readable = readable and len(depths) <= 1 and depths <= {0, 1}  # every frame at the top: none nested in another
    if not readable or re.sub(_STR, "", clean).count("{") - len(heads) > 1:  # a '{' no frame name opens
        bad[0] = "the frame names cannot be read (each must be a quoted name, like 's'), so nothing was taken"
        for n, left in enumerate(_PY_PAIR.sub(_blank, clean).split("\n"), 1):
            if left.strip(" \t\r,{}"):
                bad[n] = lines[n - 1]
        return {}, sorted(bad.items())
    spans: list[tuple[int, int]] = []
    named: set[str] = set()
    twice: set[str] = set()
    for h in heads:
        name = _frame_name(h.group(1)) or ""
        n = line_of(h.start())
        if name in named:
            twice.add(name)
            bad[n] = lines[n - 1] + f"   (frame {name!r} is named twice, so neither was taken)"
        named.add(name)
        body = _PY_BODY.match(clean, h.end())
        if body is None:  # a nested brace: its pairs are not taken, but it is still a frame the dict names
            found.setdefault(name, [])
            bad[n] = lines[n - 1] + "   (this frame cannot be read, so none of it was taken)"
            continue
        recs, b = _pairs(clean, keys_only, h.end(), body.end(), lines, line_of)
        found.setdefault(name, []).extend(recs)
        bad.update(b)
        spans.append((h.end(), body.end()))
    for name in twice:
        found[name] = []
    if not heads:
        recs, b = _pairs(clean, keys_only, 0, len(clean), lines, line_of)
        bad.update(b)
        if recs or b:
            found[""] = recs
    else:
        span_starts = [a for a, _ in spans]
        for p in _PY_PAIR.finditer(clean):
            i = bisect.bisect_right(span_starts, p.start()) - 1
            if i < 0 or p.start() >= spans[i][1]:
                n = line_of(p.start())
                bad[n] = lines[n - 1]
    if found or heads:
        rest = _PY_HEAD.sub(_blank, _PY_PAIR.sub(_blank, clean))
        for n, left in enumerate(rest.split("\n"), 1):
            if left.strip(" \t\r,{}"):
                bad.setdefault(n, lines[n - 1])
        if not _braces_match(clean):
            bad[0] = "the braces do not match: was the paste cut short?"
    frames = {k: _last_wins(v, bad) for k, v in found.items()}
    return frames, sorted(bad.items())


def parse_pixel_edits(text: str, key: str | None = None) -> tuple[list[dict], list[tuple[int, str]]]:
    """The records of one frame: the only one, or the one named `key` (the open image's dir_key). When the dict
    holds several frames and none is `key`, nothing is returned and that is reported as a bad line 0."""
    frames, bad = parse_frames(text)
    if len(frames) == 1:
        return next(iter(frames.values())), bad
    if key is not None and key in frames:
        return frames[key], bad
    if frames:
        names = ", ".join(repr(k) for k in frames)
        bad.append((0, f"{len(frames)} frames ({names}); none is {key!r}, so nothing was taken"))
    return [], bad


def _pairs_only(s: str) -> bool:
    """Every line that is not blank or a comment holds nothing but (x, y): value pairs and dict punctuation."""
    found = False
    for raw in s.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        rest, n = _PY_PAIR.subn("", line)
        if rest.strip(" \t,{}"):
            return False
        found = found or n > 0
    return found


def is_pixel_edits(text: str) -> bool:
    s = text.strip()
    return "PIXEL_EDITS" in s or (s.startswith("{") and _PY_PAIR.search(s) is not None) or _pairs_only(s)


def parse(text: str, key: str | None = None) -> tuple[list[dict], list[tuple[int, str]]]:
    """Any of the three export formats, detected from the content. `key` picks the frame of a PIXEL_EDITS dict
    that holds several (see parse_pixel_edits). Text is the fallback, and lists every line it cannot read."""
    s = text.strip()
    if s.startswith("{") or s.startswith("["):
        try:
            return parse_json(s)
        except (ValueError, RecursionError):
            pass
    if is_pixel_edits(s) and any(parse_frames(text)):  # the word alone (in a comment, say) is not a dict
        return parse_pixel_edits(text, key)
    return parse_text(text)


def frames_for_batch(text: str) -> dict[str, list[dict]] | None:
    """For a PIXEL_EDITS dict with several frames: {key: records}, so each file gets its own frame. Else None."""
    if not is_pixel_edits(text):
        return None
    frames, _ = parse_frames(text)
    return frames if len(frames) > 1 else None


def out_of_bounds(records: list[dict], width: int, height: int) -> list[dict]:
    return [r for r in records if not (0 <= r["x"] < width and 0 <= r["y"] < height)]
