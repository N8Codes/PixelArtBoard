# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
import os
import tempfile
import unittest

from pixelartboard import batch, checks, editlog, png, project, render
from pixelartboard.image import Image

from .helpers import CLEAR, NAVY, SKIN, K, grid, show

PATCH = (0xac, 0x87, 0x7e, 255)
LEG = {".": CLEAR, "k": K, "n": NAVY, "s": SKIN, "p": PATCH, "m": (0x27, 0x30, 0x56, 255), "g": (0x28, 0x28, 0x2b, 255)}


def write(d, name, img):
    path = os.path.join(d, name)
    with open(path, "wb") as fh:
        fh.write(png.encode(img.width, img.height, img.data))
    return path


class Checks(unittest.TestCase):
    def test_hole_ink_stray(self):
        img = grid([".......",
                    ".nnnnn.",
                    ".n.nkn.",
                    ".nnnnn.",
                    "......k"])
        hits = checks.run(img)
        self.assertEqual(hits["HOLE"], [(2, 2)])
        self.assertEqual(hits["INK"], [(4, 2)])
        self.assertEqual(hits["STRAY"], [(6, 4)])
        self.assertNotIn("EDGE", hits)

    def test_row_limits_and_navy_mode(self):
        img = grid([".....", ".nnn.", ".nkg.", ".ngn.", "....."], LEG)
        self.assertEqual(checks.run(img, checks.config({}))["INK"], [(2, 2)])  # navy + dark grey: similar enough
        # navy mode: all four neighbours must be navy
        self.assertNotIn("INK", checks.run(img, checks.config({"ink_fill": "navy"})))
        img = grid([".....", ".nnn.", ".nkn.", ".nnn.", "....."])
        self.assertNotIn("INK", checks.run(img, checks.config({"ink_rows": [3, 10]})))

    def test_edge_only_when_asked(self):
        img = grid(["...", ".ss", "..."])  # a lone pixel is STRAY, not EDGE
        self.assertNotIn("EDGE", checks.run(img))
        self.assertEqual(checks.run(img, checks.config({"edge": True}))["EDGE"], [(1, 1), (2, 1)])

    def test_foreign_by_direction(self):
        img = grid(["nnn", "npn", "nnn"], LEG)
        cfg = checks.config({"foreign": ["ac877e"], "foreign_dirs": ["w", "sw", "nw"], "foreign_min_navy": 2})
        self.assertEqual(checks.run(img, cfg, "w")["FOREIGN"], [(1, 1)])
        self.assertNotIn("FOREIGN", checks.run(img, cfg, "e"))

    def test_config_ignores_junk(self):
        cfg = checks.config({"hole_rows": "x", "foreign": ["nothex", "000000"], "unknown": 1})
        self.assertIsNone(cfg["hole_rows"])
        self.assertEqual(cfg["foreign"], {(0, 0, 0)})


class Ghost(unittest.TestCase):
    def test_under_and_over(self):
        img = grid(["k."])
        ghost = grid(["ss"])
        under = render.ghost_image(img, ghost, "under", 0.4)
        self.assertEqual(under.get(0, 0), K)
        self.assertEqual(under.get(1, 0), (*SKIN[:3], 102))
        over = render.ghost_image(img, ghost, "over", 0.4)
        self.assertEqual(over.get(0, 0), (*tuple(c * 102 // 255 for c in SKIN[:3]), 255))
        self.assertEqual(img.get(1, 0), CLEAR)  # the image itself is untouched


class Batch(unittest.TestCase):
    def test_replace_colour_dry_run_then_write(self):
        with tempfile.TemporaryDirectory() as d:
            a = write(d, "a.png", grid(["kn", "nn"]))
            b = write(d, "b.png", grid(["ss", "ss"]))
            bad = os.path.join(d, "c.png")
            with open(bad, "wb") as fh:
                fh.write(b"not a png")
            res = batch.replace_colour([a, b, bad], NAVY, SKIN)
            self.assertEqual([(r.changed, bool(r.error)) for r in res], [(3, False), (0, False), (0, True)])
            self.assertEqual(show(Image(2, 2, png.read(a).rgba)), ["kn", "nn"])  # dry run wrote nothing
            batch.replace_colour([a, b], NAVY, SKIN, write=True)
            self.assertEqual(show(Image(2, 2, png.read(a).rgba)), ["ks", "ss"])
            self.assertTrue(os.path.exists(project.backup_path(a)))
            self.assertFalse(os.path.exists(project.backup_path(b)))  # unchanged files are not rewritten
            report = batch.report(batch.replace_colour([a, b], SKIN, NAVY), "Would change")
            self.assertIn("7 px in 2 of 2 files", report)

    def test_apply_log_to_frames_reports_out_of_bounds(self):
        with tempfile.TemporaryDirectory() as d:
            small = write(d, "small.png", grid(["nn"]))
            big = write(d, "big.png", grid(["nnnn", "nnnn"]))
            recs, _ = editlog.parse_text("0, 0 to #000000\n3, 1 remove\n0, 0 move east one")
            res = batch.apply_log([small, big], recs, write=True)
            self.assertEqual(res[0].skipped, 1)
            # nothing sits behind x=0, so the moved pixel's old square goes transparent
            self.assertEqual(show(Image(2, 1, png.read(small).rgba)), [".k"])
            self.assertEqual(show(Image(4, 2, png.read(big).rgba)), [".knn", "nnn."])

    def test_project_checks_block(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, project.PROJECT_FILE), "w") as fh:
                fh.write('{"pinned": ["000000"], "checks": {"hole_rows": [40, 62]}}')
            img = os.path.join(d, "x.png")
            self.assertEqual(project.load_checks(img), {"hole_rows": [40, 62]})
            self.assertEqual(project.load_pinned(img), ["000000"])


if __name__ == "__main__":
    unittest.main()


class EdgeCases(unittest.TestCase):
    """Inputs and states at the edges: empty, outside the image, malformed, repeated."""

    def test_malformed_checks_config_falls_back(self):
        img = grid([".....", ".nnn.", ".nkn.", ".nnn.", "....."])
        for raw in ({"ink_spread": "wide"}, {"hole_rows": ["a", "b"]},
                    {"foreign": ["161d36"], "foreign_min_navy": "two"}, {"foreign": "000000", "edge": "yes"}):
            self.assertIn("INK", checks.run(img, checks.config(raw)), raw)

    def test_huge_range_line_is_rejected_not_expanded(self):
        recs, bad = editlog.parse_text("0,0 to 9999,9999 remove\n1,1 to 2,2 remove")
        self.assertEqual([n for n, _ in bad], [1])
        self.assertEqual(len(recs), 4)

    def test_pin_save_never_overwrites_unparseable_project_file(self):
        with tempfile.TemporaryDirectory() as d:
            pf = os.path.join(d, project.PROJECT_FILE)
            typo = '{"checks": {"hole_rows": [40, 62]},}'
            with open(pf, "w") as fh:
                fh.write(typo)
            with self.assertRaises(ValueError):
                project.save_pinned(os.path.join(d, "a.png"), ["000000"])
            with open(pf) as fh:
                self.assertEqual(fh.read(), typo)

    def test_dir_key_ignores_parent_folders(self):
        self.assertEqual(editlog.dir_key("/Users/x/western_town/idle/frame_000.png"), "frame_000")
        self.assertEqual(editlog.dir_key("/Users/x/beasts/walk/south/3.png"), "s")
