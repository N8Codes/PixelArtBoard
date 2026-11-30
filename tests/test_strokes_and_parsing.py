# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""An edit never lands under a stroke still open; undo restores the exact bytes; a sign or a header word never
changes what a line means; a PIXEL_EDITS dict is read as Python reads it (top-level frames only, the last value of
a pixel, joined strings). Each class is tested with generated input, not only one example."""
import ast
import inspect
import itertools
import json
import random
import unittest
import warnings

from pixelartboard import editlog, transform
from pixelartboard.document import Document
from pixelartboard.image import Image

from .helpers import CLEAR, SKIN, K

RED = (255, 0, 0, 255)
# Document's public methods, sorted into the ones that change pixels (each must end an open stroke first) and the
# ones that do not. A new method must be added to one of the two, or the test below fails.
NOT_EDITS = {"open", "new", "dirty", "mark_saved", "baseline", "resized", "records", "net", "colour_counts",
             "copy_selection", "begin_stroke", "stroke_to", "end_stroke", "encode"}
EDITS = {
    "fill_selection": lambda d: d.fill_selection(SKIN),
    "remove_selection": lambda d: d.remove_selection(),
    "fill_points": lambda d: d.fill_points([(1, 1)], SKIN),
    "move_selection": lambda d: d.move_selection("east"),
    "replace_colour": lambda d: d.replace_colour(RED, SKIN),
    "apply_records": lambda d: d.apply_records([{"op": "set", "x": 1, "y": 1, "rgba": SKIN}]),
    "paste": lambda d: d.paste(transform.copy(d.image, {(1, 1), (2, 1)}), (1, 1)),
    "shift_selection": lambda d: d.shift_selection(1, 0),
    "flip": lambda d: d.flip(True),
    "bucket": lambda d: d.bucket((1, 1), SKIN),
    "cut_selection": lambda d: d.cut_selection(),
    "resize_canvas": lambda d: d.resize_canvas(5, 4, "nw"),
    "undo": lambda d: d.undo(),
    "redo": lambda d: d.redo(),
}


def start():
    img = Image(4, 3)
    for x in range(4):
        img.set(x, 0, K)
    doc = Document(img)
    doc.fill_points([(3, 2)], SKIN)  # one undo step, so undo and redo have something to work on
    doc.undo()
    doc.selection.replace({(1, 1), (2, 1)})
    return doc


class EveryEditEndsAnOpenStroke(unittest.TestCase):
    def test_every_public_method_is_sorted(self):
        public = {n for n, _ in inspect.getmembers(Document) if not n.startswith("_")}
        self.assertEqual(public - NOT_EDITS, set(EDITS))

    def test_an_edit_during_a_stroke_undoes_back_to_the_original(self):
        for name, edit in EDITS.items():
            with self.subTest(edit=name):
                doc = start()
                original = doc.image.copy()
                doc.begin_stroke(RED)
                doc.stroke_to((1, 1))  # the pencil is still down
                edit(doc)
                doc.end_stroke()  # the button comes up
                self.assertEqual(doc.colour_counts(), doc.image.colour_counts())
                while doc.undo():
                    self.assertEqual(doc.colour_counts(), doc.image.colour_counts())
                self.assertEqual(doc.image, original)
                self.assertEqual(doc.net(), {})


class SignsAndHeadersKeepTheirMeaning(unittest.TestCase):
    def test_a_negative_number_is_never_read_as_a_positive_one(self):
        for sign, at in itertools.product(("-", "--", "*-", "- -", "•-", "-*"), range(4)):
            nums = ["3", "4", "5", "6"]
            nums[at] = sign + nums[at]
            for text in (f"{nums[0]}, {nums[1]} remove", f"{nums[0]}, {nums[1]} to {nums[2]}, {nums[3]} remove",
                         f"{nums[0]}, {nums[1]} to #ff0000"):
                recs, bad = editlog.parse(text)
                if "-" in text.split(" remove")[0].split(" to #")[0]:
                    self.assertEqual((recs, len(bad)), ([], 1), text)

    def test_a_list_bullet_still_works(self):
        for bullet in ("- ", "* ", "• ", "-  ", "-\t"):
            recs, bad = editlog.parse(bullet + "3, 4 remove")
            self.assertEqual(([(r["x"], r["y"]) for r in recs], bad), ([(3, 4)], []), bullet)

    def test_a_line_starting_with_a_header_word_is_listed_unless_it_is_a_header(self):
        for word, rest in itertools.product(("EDITS", "PICK", "EDITS:", "PICK -"),
                                            (" 1, 2 remove", ": 1, 2 to #000000", " 3,4 remove", " 1, 2")):
            recs, bad = editlog.parse(word + rest)
            self.assertEqual((recs, len(bad)), ([], 1), word + rest)
        for header in ("EDITS pistol/s 2", "PICK pistol/s 2", "EDITS south_1.png"):
            self.assertEqual(editlog.parse(header + "\n1, 2 remove")[1], [], header)


class JsonEditsNeedEveryField(unittest.TestCase):
    def test_an_edit_missing_a_field_is_a_bad_line(self):
        full = {"x": 1, "y": 2, "rgba": None}
        for drop in full:
            e = {k: v for k, v in full.items() if k != drop}
            recs, bad = editlog.parse(json.dumps({"edits": [e]}))
            self.assertEqual((recs, len(bad)), ([], 1), drop)


class PixelEditsReadAsPythonReadsThem(unittest.TestCase):
    """The oracle again, on the structures the first generator never made: dicts nested in frames, frames with
    the same pixel twice, and colours split into adjacent strings (which Python joins)."""

    def _text(self, rng):
        def value():
            v = rng.choice([None, "000000", "ff00ff80", "#abcdef", "zz", 0])
            if isinstance(v, str) and len(v) > 2 and rng.random() < 0.2:
                cut = rng.randrange(1, len(v))
                return f"{v[:cut]!r}{rng.choice([' ', chr(10) + '  '])}{v[cut:]!r}"  # '0000' '00'
            return repr(v)

        def body(depth):
            parts = []
            for _ in range(rng.randint(0, 4)):
                xy = (rng.randrange(4), rng.randrange(4))  # few pixels, so they repeat
                parts.append(f"{xy}: {value()}")
            if depth < 2 and rng.random() < 0.3:
                parts.append(f"{rng.choice(['s', 'n', 'meta'])!r}: {{{body(depth + 1)}}}")  # a dict inside
            return (",\n    " if rng.random() < 0.5 else ", ").join(parts)
        frames = [f"{rng.choice(['s', 'n', 'e', 'w'])!r}: {{{body(1)}}}" for _ in range(rng.randint(1, 3))]
        return "PIXEL_EDITS = {\n    " + ",\n    ".join(frames) + ",\n}"

    def test_taken_edits_match_what_python_reads(self):
        rng = random.Random(1129)
        compared = 0
        for _ in range(4000):
            text = self._text(rng)
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    truth = ast.literal_eval(text.split("=", 1)[1])
            except (SyntaxError, ValueError):
                continue
            for key in {"s", "n", "e", "w", "meta"}:
                recs, bad = editlog.parse(text, key)
                frame = truth.get(key) if isinstance(truth, dict) else None
                got = {(r["x"], r["y"]): r["rgba"] for r in recs}
                if not isinstance(frame, dict):
                    if key not in truth and len(truth) > 1:
                        self.assertEqual(got, {}, (text, key))  # no such top-level frame: nothing taken
                    continue
                valid = {p: CLEAR if c is None else editlog.parse_hex(c) for p, c in frame.items()
                         if isinstance(p, tuple) and (c is None or (isinstance(c, str) and editlog.parse_hex(c)))}
                self.assertTrue(all(valid.get(p) == c for p, c in got.items()), (text, key, got, valid))
                if set(valid) - set(got):
                    self.assertTrue(bad, (text, key))
                compared += 1
        self.assertGreater(compared, 1500)

    def test_known_tricky_cases(self):
        cases = [  # (text, key, taken, reported)
            ("PIXEL_EDITS = {\n 's': {(1, 1): None},\n 'meta': {\n  'n': {(2, 2): None},\n },\n}", "n", [], True),
            ("PIXEL_EDITS = {'s': {(1, 1): None}},\n'n': {(2, 2): None}", "n", [], True),
            ("PIXEL_EDITS = {'s': {(1, 1): '000000'\n '00', (2, 2): None}}", "s", [], True),
            ("PIXEL_EDITS = {'s': {(1, 1): '000000',\n (1, 1): 0}}", "s", [], True),
            ("PIXEL_EDITS = {'s': {(1, 1): '000000', (1, 1): 'ffffff'}}", "s", [((1, 1), (255, 255, 255, 255))], False),
        ]
        for text, key, taken, reported in cases:
            recs, bad = editlog.parse(text, key)
            self.assertEqual(([((r["x"], r["y"]), r["rgba"]) for r in recs], bool(bad)), (taken, reported), text)


class UndoRestoresTheExactBytes(unittest.TestCase):
    """A fully transparent pixel can still hold a colour nobody sees, (10, 20, 30, 0). Undo puts it back exactly,
    so undoing every edit leaves the file byte for byte as it was."""

    def test_undo_all_gives_back_every_byte(self):
        from .test_editlog import random_session
        for seed in range(25):
            rng = random.Random(seed)
            img = Image(7, 5)
            for i in range(35):
                c = rng.choice([K, SKIN, (rng.randrange(256), rng.randrange(256), rng.randrange(256), 0), CLEAR])
                img.data[i * 4:i * 4 + 4] = bytes(c)  # hidden colours, written as a file can hold them
            original = bytes(img.data)
            doc = Document(img)
            random_session(doc, rng, steps=30)
            doc.begin_stroke(CLEAR)
            doc.stroke_to((rng.randrange(7), rng.randrange(5)))
            doc.end_stroke()
            n = len(doc.undo_stack)
            while doc.undo():
                pass
            self.assertEqual(bytes(doc.image.data), original, seed)
            for _ in range(n):
                doc.redo()
            while doc.undo():
                pass
            self.assertEqual(bytes(doc.image.data), original, seed)
            self.assertFalse(doc.dirty)


if __name__ == "__main__":
    unittest.main()
