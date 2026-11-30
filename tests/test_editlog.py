# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
import datetime
import os
import random
import tempfile
import unittest
from pathlib import Path

from pixelartboard import editlog, png, project
from pixelartboard.document import Document
from pixelartboard.workset import WorkingSet

from .helpers import CLEAR, NAVY, SKIN, K, grid, show


def random_session(doc, rnd, steps=60):
    w, h = doc.image.width, doc.image.height
    colours = [K, NAVY, SKIN, CLEAR, (0x25, 0x25, 0x22, 255), (1, 2, 3, 128)]
    for _ in range(steps):
        r = rnd.random()
        p = (rnd.randrange(w), rnd.randrange(h))
        if r < 0.3:
            doc.selection.click(p)
            doc.selection.shift_click((rnd.randrange(w), rnd.randrange(h)), w, h)
            doc.fill_selection(rnd.choice(colours))
        elif r < 0.6:
            doc.selection.click(p)
            if rnd.random() < 0.5:
                doc.selection.shift_click((min(w - 1, p[0] + 2), min(h - 1, p[1] + 1)), w, h)
            doc.move_selection(rnd.choice(["north", "south", "east", "west"]), leave_empty=rnd.random() < 0.3)
        elif r < 0.8:
            doc.begin_stroke(rnd.choice(colours))
            for _ in range(rnd.randrange(1, 5)):
                doc.stroke_to((rnd.randrange(w), rnd.randrange(h)))
            doc.end_stroke()
        elif r < 0.9 and doc.undo_stack:
            doc.undo()
        else:
            doc.redo()


class Formats(unittest.TestCase):
    def test_text_lines_match_the_board(self):
        recs = [{"op": "set", "x": 35, "y": 49, "rgba": K}, {"op": "set", "x": 59, "y": 58, "rgba": CLEAR},
                {"op": "move", "x": 33, "y": 45, "dir": "east", "fill": None},
                {"op": "move", "x": 33, "y": 46, "dir": "east", "fill": "empty"}]
        txt = editlog.to_text(recs, "south_3.png", datetime.datetime(2026, 11, 27, 14, 2))
        self.assertEqual(txt.splitlines(), ["# PixelArtBoard export south_3.png 2026-11-27 14:02", "35, 49 to #000000",
                                            "59, 58 remove", "33, 45 move east one",
                                            "33, 46 move east one, leave empty"])

    def test_json_and_pixel_edits(self):
        net = {(35, 49): K, (59, 58): CLEAR, (1, 0): (1, 2, 3, 128)}
        js = editlog.to_json(net, "south.png")
        self.assertIn('"rgba": "000000ff"', js)
        self.assertIn('"rgba": null', js)
        py = editlog.to_pixel_edits(net, "s")
        self.assertIn("(35, 49): '000000'", py)
        self.assertIn("(59, 58): None", py)
        self.assertIn("(1, 0): '01020380'", py)
        ns = {}
        exec(py, ns)  # the snippet is valid Python, in the shape a build script pastes in
        self.assertEqual(ns["PIXEL_EDITS"]["s"][(35, 49)], "000000")

    def test_dir_key(self):
        self.assertEqual(editlog.dir_key("walk/south-east_3.png"), "se")
        self.assertEqual(editlog.dir_key("k3_stance_current/north.png"), "n")
        self.assertEqual(editlog.dir_key("cand_s_r1_s42.png"), "s")
        self.assertEqual(editlog.dir_key("hero.png"), "hero")


class Parsing(unittest.TestCase):
    def test_chat_and_board_phrasings(self):
        text = """# hero walk board export 2026-11-27T10:00
PICK pistol/s 2
EDITS pistol/s 2
  35, 49 to #000000
  59,58 remove
  33, 45 move E one
  36,47 move down one, fill #de9977
  1, 2 move west one, fill from behind
  3, 4 move north one, leave empty
- 5, 6 to 161d36
35,49 to 35,51 move east one
what is this
"""
        recs, bad = editlog.parse_text(text)
        self.assertEqual(bad, [(12, "what is this")])
        self.assertEqual(recs[0], {"op": "set", "x": 35, "y": 49, "rgba": K})
        self.assertEqual(recs[1]["rgba"], CLEAR)
        self.assertEqual(recs[2]["dir"], "east")
        self.assertEqual((recs[3]["dir"], recs[3]["fill"]), ("south", SKIN))
        self.assertIsNone(recs[4]["fill"])
        self.assertEqual(recs[5]["fill"], "empty")
        self.assertEqual(recs[6]["rgba"], NAVY)
        self.assertEqual([(r["x"], r["y"]) for r in recs[7:]], [(35, 49), (35, 50), (35, 51)])

    def test_range_move_matches_group_move(self):
        base = grid(["nkn.", "nkn.", "nkn."])
        a = Document(base.copy())
        a.selection.replace({(1, 0), (1, 1), (1, 2)})
        a.move_selection("east")
        b = Document(base.copy())
        b.apply_records(editlog.parse_text("1,0 to 1,2 move east one")[0])
        self.assertEqual(show(a.image), show(b.image))

    def test_parse_detects_format(self):
        self.assertEqual(len(editlog.parse('{"file": "a.png", "edits": [{"x": 1, "y": 2, "rgba": null}]}')[0]), 1)
        recs, _ = editlog.parse("PIXEL_EDITS = {'s': {(35, 49): '000000', (59, 58): None}}")
        self.assertEqual([r["rgba"] for r in recs], [K, CLEAR])
        recs, bad = editlog.parse('{"edits": [{"x": 1}, {"x": 1, "y": 1, "rgba": "nope"}]}')
        self.assertEqual((recs, len(bad)), ([], 2))


class RoundTrip(unittest.TestCase):
    """Random editing sessions: each export, imported onto the original, reproduces the edited image."""

    def test_random_sessions(self):
        for seed in range(25):
            rnd = random.Random(seed)
            orig = grid(["..kkkk..", ".knnnnk.", "knsnnsnk", "knnnnnnk", ".kn..nk.", ".kk..kk."])
            doc = Document(orig.copy())
            random_session(doc, rnd)
            for fmt in ("text", "json", "py"):
                if fmt == "text":
                    out = editlog.to_text(doc.records(), "f.png")
                elif fmt == "json":
                    out = editlog.to_json(doc.net(), "f.png")
                else:
                    out = editlog.to_pixel_edits(doc.net(), "s")
                fresh = Document(orig.copy())
                recs, bad = editlog.parse(out)
                self.assertEqual(bad, [])
                fresh.apply_records(recs)
                self.assertEqual(fresh.image, doc.image, (seed, fmt, out))


class Saving(unittest.TestCase):
    def test_save_keeps_first_backup_and_round_trips(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "south_1.png")
            img = grid(["kn", "s."])
            with open(path, "wb") as fh:
                fh.write(png.encode(img.width, img.height, img.data))
            first = Path(path).read_bytes()
            doc = Document.open(path)
            doc.fill_points([(1, 1)], K)
            bak = project.save_png(path, doc.encode())
            self.assertEqual(bak, project.backup_path(path))
            self.assertEqual(Path(bak).read_bytes(), first)
            doc.fill_points([(0, 0)], SKIN)
            self.assertIsNone(project.save_png(path, doc.encode()))  # the backup stays the first version
            self.assertEqual(Path(bak).read_bytes(), first)
            self.assertEqual(Document.open(path).image, doc.image)
            self.assertEqual([n for n in os.listdir(d) if n.endswith(".tmp")], [])

    def test_neighbours_and_pins(self):
        with tempfile.TemporaryDirectory() as d:
            for n in ("frame_10.png", "frame_2.png", "frame_1.png", ".hidden.png", "notes.txt"):
                open(os.path.join(d, n), "wb").close()
            a = os.path.join(d, "frame_1.png")
            ws = WorkingSet.of_image(a)  # the image's folder, natural order, dot files and non-PNGs left out
            self.assertEqual(os.path.basename(ws.step(a, 1)), "frame_2.png")
            self.assertEqual(os.path.basename(ws.step(a, -1)), "frame_10.png")
            sub = os.path.join(d, "walk")
            os.mkdir(sub)
            project.save_pinned(a, ["161d36", "000000"])
            self.assertEqual(project.load_pinned(os.path.join(sub, "x.png")), ["161d36", "000000"])  # found above


if __name__ == "__main__":
    unittest.main()
