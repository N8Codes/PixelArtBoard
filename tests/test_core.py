# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
import unittest

from pixelartboard import ops, render, selection
from pixelartboard.document import Document
from pixelartboard.image import Image, parse_hex, to_hex

from .helpers import CLEAR, NAVY, SKIN, K, grid, show


class Colours(unittest.TestCase):
    def test_hex(self):
        self.assertEqual(parse_hex("#161d36"), (0x16, 0x1d, 0x36, 255))
        self.assertEqual(parse_hex("FFF"), (255, 255, 255, 255))
        self.assertEqual(parse_hex("00000080"), (0, 0, 0, 128))
        self.assertIsNone(parse_hex("12345"))
        self.assertIsNone(parse_hex("zzzzzz"))
        self.assertEqual(to_hex((1, 2, 3, 255)), "010203")
        self.assertEqual(to_hex((1, 2, 3, 4)), "01020304")

    def test_colour_counts_most_used_first(self):
        img = grid(["kkn", "ns.", "kk."])
        self.assertEqual([c for c, _ in img.colour_counts()], [K, NAVY, SKIN])


class Selections(unittest.TestCase):
    def setUp(self):
        self.img = grid(["kkn.", "knn.", "...k"])

    def test_click_shift_toggle(self):
        s = selection.Selection()
        s.click((1, 1))
        self.assertEqual(s.points, {(1, 1)})
        s.shift_click((2, 2), 4, 3)
        self.assertEqual(s.points, {(1, 1), (2, 1), (1, 2), (2, 2)})
        s.toggle((1, 1))
        self.assertNotIn((1, 1), s)
        s.toggle((3, 0))
        self.assertIn((3, 0), s)

    def test_rect_clips(self):
        self.assertEqual(len(selection.rect((-5, -5), (1, 1), 4, 3)), 4)

    def test_magic_connected_vs_everywhere(self):
        self.assertEqual(selection.flood(self.img, (0, 0)), {(0, 0), (1, 0), (0, 1)})
        self.assertEqual(selection.colour_everywhere(self.img, (0, 0)), {(0, 0), (1, 0), (0, 1), (3, 2)})
        self.assertEqual(selection.flood(self.img, (3, 0)), {(3, 0), (3, 1)})  # (2, 2) touches only diagonally

    def test_lasso_square(self):
        pts = selection.lasso([(0, 0), (3, 0), (3, 2), (0, 2)], 4, 3)
        self.assertEqual(pts, {(x, y) for x in range(3) for y in range(2)})

    def test_line(self):
        self.assertEqual(selection.line((0, 0), (3, 1)), [(0, 0), (1, 0), (2, 1), (3, 1)])


class Ops(unittest.TestCase):
    def test_paint_and_remove(self):
        img = grid(["kn", ".."])
        d, recs = ops.paint(img, [(0, 0), (1, 0), (0, 1)], NAVY)
        self.assertEqual(show(img), ["nn", "n."])
        self.assertEqual(set(d), {(0, 0), (0, 1)})  # (1,0) was already navy
        self.assertEqual(len(recs), 2)
        ops.paint(img, [(0, 0)], CLEAR)
        self.assertEqual(show(img)[0], ".n")

    def test_move_fills_from_behind(self):
        img = grid(["nnkn."])
        ops.move(img, [(2, 0)], "east")
        self.assertEqual(show(img), ["nnnk."])  # the black moved east, its old square took the navy behind it

    def test_move_leave_empty(self):
        img = grid(["nnkn."])
        ops.move(img, [(2, 0)], "east", "empty")
        self.assertEqual(show(img), ["nn.k."])

    def test_move_group_and_selection_follows(self):
        img = grid(["nkkn", "nnnn"])
        _d, _recs, moved = ops.move(img, [(1, 0), (2, 0)], "south")
        self.assertEqual(show(img), ["n..n", "nkkn"])  # behind (above) is outside the image: transparent
        self.assertEqual(moved, {(1, 1), (2, 1)})

    def test_move_off_canvas_drops(self):
        img = grid(["nk"])
        _, _, moved = ops.move(img, [(1, 0)], "east")
        self.assertEqual(show(img), ["nn"])
        self.assertEqual(moved, set())

    def test_per_pixel_replay_equals_group_move(self):
        base = grid(["sknks.", "nnkkn.", "..snk."])
        pts = {(1, 0), (2, 0), (3, 0), (2, 1), (3, 1), (3, 2)}
        for direction in ops.DIRS:
            for fill in (None, "empty", SKIN):
                a = base.copy()
                _, recs, _ = ops.move(a, pts, direction, fill)
                b = base.copy()
                ops.replay(b, recs)
                self.assertEqual(show(a), show(b), (direction, fill))

    def test_compact(self):
        recs = [{"op": "set", "x": 0, "y": 0, "rgba": K}, {"op": "set", "x": 0, "y": 0, "rgba": NAVY},
                {"op": "move", "x": 0, "y": 0, "dir": "east", "fill": None}, {"op": "set", "x": 0, "y": 0, "rgba": K}]
        self.assertEqual(len(ops.compact(recs)), 3)

    def test_replace_colour(self):
        img = grid(["kn", "nk"])
        ops.replace_colour(img, K, SKIN)
        self.assertEqual(show(img), ["sn", "ns"])


class History(unittest.TestCase):
    def test_undo_redo_every_kind(self):
        doc = Document(grid(["nnkn", "nnnn", "...."]))
        states = [show(doc.image)]
        doc.selection.click((2, 0))
        doc.fill_selection(SKIN); states.append(show(doc.image))
        doc.move_selection("south"); states.append(show(doc.image))
        doc.move_selection("west", leave_empty=True); states.append(show(doc.image))
        doc.remove_selection(); states.append(show(doc.image))
        doc.begin_stroke(K)
        for p in [(0, 2), (3, 2)]:
            doc.stroke_to(p)
        doc.end_stroke(); states.append(show(doc.image))
        self.assertEqual(states[-1][2], "kkkk")  # the drag filled the gap
        self.assertEqual(len(doc.undo_stack), 5)  # the stroke is one step
        for want in reversed(states[:-1]):
            doc.undo()
            self.assertEqual(show(doc.image), want)
        self.assertIsNone(doc.undo())
        for want in states[1:]:
            doc.redo()
            self.assertEqual(show(doc.image), want)

    def test_undo_restores_selection_and_new_edit_clears_redo(self):
        doc = Document(grid(["nkn"]))
        doc.selection.click((1, 0))
        doc.move_selection("east")
        self.assertEqual(doc.selection.points, {(2, 0)})
        doc.undo()
        self.assertEqual(doc.selection.points, {(1, 0)})
        doc.fill_selection(SKIN)
        self.assertIsNone(doc.redo())

    def test_dirty_and_log_follow_undo(self):
        doc = Document(grid(["nk"]))
        self.assertFalse(doc.dirty)
        doc.fill_points([(0, 0)], K)
        self.assertTrue(doc.dirty)
        doc.mark_saved()
        self.assertFalse(doc.dirty)
        doc.undo()
        self.assertTrue(doc.dirty)
        self.assertEqual(doc.records(), [])
        self.assertEqual(doc.net(), {})

    def test_no_op_edit_is_not_an_undo_step(self):
        doc = Document(grid(["kk"]))
        doc.selection.click((0, 0))
        self.assertFalse(doc.fill_selection(K))
        self.assertEqual(doc.undo_stack, [])


class Render(unittest.TestCase):
    def test_ppm_checker_alpha_and_scale(self):
        img = Image(2, 1)
        img.set(0, 0, (255, 0, 0, 255))
        ppm = render.composite_ppm(img, (0, 0, 2, 1), bg=(10, 20, 30), scale=2)
        head, body = ppm.split(b"255\n", 1)
        self.assertEqual(head, b"P6\n4 2\n")
        self.assertEqual(body, (b"\xff\x00\x00" * 2 + b"\x0a\x14\x1e" * 2) * 2)
        img.set(1, 0, (0, 0, 0, 128))
        body = render.composite_ppm(img, (1, 0, 2, 1), bg=(200, 200, 200)).split(b"255\n", 1)[1]
        self.assertEqual(body, bytes([99, 99, 99]))

    def test_outline_of_square_is_four_segments(self):
        segs = render.outline({(0, 0), (1, 0), (0, 1), (1, 1)})
        self.assertEqual(sorted(segs), sorted([(0, 0, 2, 0), (0, 2, 2, 2), (0, 0, 0, 2), (2, 0, 2, 2)]))


if __name__ == "__main__":
    unittest.main()


try:
    import tkinter  # noqa: F401  (the ui modules import it)
    HAS_TK = True
except ImportError:
    HAS_TK = False


@unittest.skipUnless(HAS_TK, "no tkinter")
class Platform(unittest.TestCase):
    def test_mouse_buttons_follow_the_tk_version(self):
        from pixelartboard.ui import keys  # pure functions; importing keys does not need a display
        self.assertEqual(keys.mouse_buttons("aqua", 8.5), (2, 3))  # Apple's old Tk: right is 2
        self.assertEqual(keys.mouse_buttons("aqua", 9.1), (3, 2))  # Tk 9 on macOS: right is 3, as on Linux
        self.assertEqual(keys.mouse_buttons("x11", 8.6), (3, 2))
        self.assertEqual(keys.masks("aqua"), (0x1, 0x8, 0x10))   # measured on Tk 9.1: Shift, Command, Option

    def test_touchpad_delta_unpacks_signed_halves(self):
        from pixelartboard.ui.canvas import touchpad_delta
        self.assertEqual(touchpad_delta((3 << 16) | 5), (3, 5))
        self.assertEqual(touchpad_delta(((-2 & 0xFFFF) << 16) | (-7 & 0xFFFF)), (-2, -7))
        self.assertEqual(touchpad_delta(0), (0, 0))
