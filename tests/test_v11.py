# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""v1.1: copy/paste, drag-move, flip, bucket, line, new image, canvas size, and the speed work (each optimised path
is checked against a plain reference)."""
import random
import unittest

from pixelartboard import checks, editlog, render, transform
from pixelartboard.document import Document
from pixelartboard.image import Image

from .checks_reference import run_reference
from .helpers import CLEAR, NAVY, SKIN, K, grid, show
from .test_editlog import random_session


def reference_composite(img, box, bg=None, checker=render.CHECKER):
    """The plain per-pixel compositor the fast one must match."""
    x0, y0, x1, y1 = box
    out = bytearray()
    for y in range(y0, y1):
        for x in range(x0, x1):
            r, g, b, a = img.get(x, y)
            back = bg if bg is not None else checker[(x + y) & 1]
            out += bytes((c * a + k * (255 - a)) // 255 for c, k in zip((r, g, b), back, strict=True))
    return b"P6\n%d %d\n255\n" % (x1 - x0, y1 - y0) + bytes(out)


def random_image(rnd, w, h):
    img = Image(w, h)
    palette = [CLEAR, CLEAR, K, NAVY, SKIN, (0x27, 0x30, 0x56, 255), (10, 10, 10, 255), (200, 50, 50, 128)]
    for y in range(h):
        for x in range(w):
            img.set(x, y, rnd.choice(palette))
    return img


class Transforms(unittest.TestCase):
    def test_copy_paste_lands_where_it_was_copied_and_selects_it(self):
        src = grid(["....", ".kn.", ".s..", "...."])
        doc = Document(grid(["....", "....", "....", "...."]))
        clip = transform.copy(src, {(1, 1), (2, 1), (1, 2)})
        self.assertEqual(clip.origin, (1, 1))
        doc.paste(clip)
        self.assertEqual(show(doc.image), ["....", ".kn.", ".s..", "...."])
        self.assertEqual(doc.selection.points, {(1, 1), (2, 1), (1, 2)})
        doc.paste(clip, at=(3, 3))  # clipped at the edge
        self.assertEqual(show(doc.image)[3], "...k")

    def test_cut_leaves_transparent(self):
        doc = Document(grid(["kn"]))
        doc.selection.replace({(0, 0)})
        clip = doc.cut_selection()
        self.assertEqual((show(doc.image), len(clip)), ([".n"], 1))

    def test_drag_move_and_duplicate(self):
        doc = Document(grid(["kn..", "...."]))
        doc.selection.replace({(0, 0), (1, 0)})
        doc.shift_selection(2, 1)
        self.assertEqual(show(doc.image), ["....", "..kn"])
        self.assertEqual(doc.selection.points, {(2, 1), (3, 1)})
        doc.shift_selection(-2, -1, keep=True)
        self.assertEqual(show(doc.image), ["kn..", "..kn"])
        doc.undo(); doc.undo()
        self.assertEqual(show(doc.image), ["kn..", "...."])

    def test_flip_selection_and_whole_image(self):
        doc = Document(grid(["kn.s", "...."]))
        doc.selection.replace({(0, 0), (1, 0), (2, 0)})
        doc.flip(horizontal=True)
        self.assertEqual(show(doc.image)[0], ".nks")
        doc.selection.clear()
        doc.flip(horizontal=False)  # no selection: the whole image
        self.assertEqual(show(doc.image), ["....", ".nks"])

    def test_bucket_connected_and_everywhere(self):
        doc = Document(grid(["nn.n", "k..n"]))
        doc.bucket((0, 0), SKIN)
        self.assertEqual(show(doc.image), ["ss.n", "k..n"])
        doc.bucket((3, 0), SKIN, everywhere=True)
        self.assertEqual(show(doc.image), ["ss.s", "k..s"])

    def test_shift_click_line_continues_from_the_last_stroke(self):
        doc = Document(grid(["....", "....", "...."]))
        doc.begin_stroke(K); doc.stroke_to((0, 0)); doc.end_stroke()
        doc.begin_stroke(K, from_last=True); doc.stroke_to((3, 2)); doc.end_stroke()
        self.assertEqual(show(doc.image), ["k...", ".kk.", "...k"])

    def test_canvas_size_anchor_undo_and_log_restart(self):
        doc = Document(grid(["kn", "sn"]))
        doc.fill_points([(0, 0)], SKIN)
        self.assertTrue(doc.resize_canvas(4, 3, "c"))
        self.assertEqual(show(doc.image), [".sn.", ".sn.", "...."])  # centred; the odd extra row goes below
        self.assertEqual(doc.records(), [])  # the log restarts after a size change
        doc.fill_points([(0, 0)], K)
        self.assertEqual(editlog.parse(editlog.to_text(doc.records()))[0][0]["rgba"], K)
        self.assertEqual(doc.net(), {(0, 0): K})
        doc.undo(); doc.undo()
        self.assertEqual(show(doc.image), ["sn", "sn"])
        doc.redo()
        self.assertEqual((doc.image.width, doc.image.height), (4, 3))
        self.assertTrue(doc.resize_canvas(3, 2, "nw"))  # shrinking crops from the far side
        self.assertEqual(show(doc.image), [".sn", ".sn"])

    def test_new_image(self):
        doc = Document.new(16, 8)
        self.assertEqual((doc.image.width, doc.image.height, doc.path, doc.dirty), (16, 8, None, False))
        with self.assertRaises(ValueError):
            Document.new(0, 5)

    def test_new_image_with_a_fill_colour(self):
        doc = Document.new(4, 3, SKIN)
        self.assertEqual(show(doc.image), ["ssss"] * 3)
        self.assertEqual((doc.dirty, doc.net(), doc.records()), (False, {}, []))  # the fill is the baseline
        self.assertEqual(doc.colour_counts(), [(SKIN, 12)])
        doc.undo()  # nothing to undo: the fill is not an edit
        self.assertEqual(show(doc.image), ["ssss"] * 3)
        self.assertEqual(Document.new(2, 1, (9, 9, 9, 0)).image.data, bytes(8))  # any clear fill is CLEAR


class SpeedPathsMatchReferences(unittest.TestCase):
    def test_palette_counts_stay_exact_through_random_sessions(self):
        for seed in range(15):
            rnd = random.Random(seed)
            doc = Document(random_image(rnd, 9, 7))
            random_session(doc, rnd, steps=40)
            for _ in range(5):
                doc.selection.replace({(rnd.randrange(9), rnd.randrange(7)) for _ in range(4)})
                doc.flip(rnd.random() < 0.5)
                doc.shift_selection(rnd.randint(-2, 2), rnd.randint(-2, 2), keep=rnd.random() < 0.5)
                doc.bucket((rnd.randrange(9), rnd.randrange(7)), rnd.choice([K, SKIN, CLEAR]))
            if rnd.random() < 0.5:
                doc.resize_canvas(11, 6, rnd.choice(list(transform.ANCHORS)))
                doc.undo() if rnd.random() < 0.5 else None
            self.assertEqual(doc.colour_counts(), doc.image.colour_counts(), seed)

    def test_cached_net_always_equals_a_fresh_diff(self):
        """net() is cached until the next change; every kind of change must invalidate it."""
        for seed in range(15):
            rnd = random.Random(seed)
            doc = Document(random_image(rnd, 9, 7))

            def fresh(doc=doc):
                return doc.image.diff_from(doc.baseline)
            for _ in range(30):
                random_session(doc, rnd, steps=2)
                if rnd.random() < 0.3:
                    doc.begin_stroke(rnd.choice([K, SKIN, CLEAR]))
                    doc.stroke_to((rnd.randrange(9), rnd.randrange(7)))
                    self.assertEqual(doc.net(), fresh(), seed)  # mid-stroke too
                    doc.end_stroke()
                if rnd.random() < 0.2:
                    doc.resize_canvas(rnd.randint(5, 11), rnd.randint(4, 9), rnd.choice(list(transform.ANCHORS)))
                for step in (doc.undo, doc.redo):
                    if rnd.random() < 0.3:
                        step()
                got = doc.net()
                self.assertEqual(got, fresh(), seed)
                got[(0, 0)] = (1, 2, 3, 255)  # a caller changing its copy must not change the cache
                self.assertEqual(doc.net(), fresh(), seed)

    def test_fast_composite_matches_plain_one(self):
        rnd = random.Random(4)
        img = random_image(rnd, 13, 9)
        for box in ((0, 0, 13, 9), (3, 2, 10, 8), (1, 1, 2, 2)):
            for bg in (None, (40, 50, 60)):
                self.assertEqual(render.composite_ppm(img, box, bg), reference_composite(img, box, bg), (box, bg))

    def test_fast_checks_match_the_reference_scan(self):
        cfgs = [{}, {"ink_fill": "navy"}, {"edge": True}, {"hole_rows": [2, 5], "ink_rows": [1, 3]},
                {"foreign": ["161d36", "de9977"], "foreign_dirs": ["w"], "foreign_min_navy": 1}]
        for seed in range(12):
            img = random_image(random.Random(seed), 10, 8)
            for raw in cfgs:
                cfg = checks.config(raw)
                for direction in ("w", "e"):
                    self.assertEqual(checks.run(img, cfg, direction), run_reference(img, cfg, direction), (seed, raw))


if __name__ == "__main__":
    unittest.main()
