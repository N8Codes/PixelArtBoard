# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""Text inside a string is never a key; header and rule lines are skipped while real edits after a header word are
listed; the status bar's position label is sized for everything it can show. All run without a display."""
import ast
import itertools
import random
import unittest
import warnings

from pixelartboard import checks, editlog
from pixelartboard.image import CLEAR, Image


class TextInsideAStringIsNeverAKey(unittest.TestCase):
    def _frame(self, rng):
        pixels = [(rng.randrange(5), rng.randrange(5)) for _ in range(rng.randint(1, 5))]
        lines = []
        for xy in pixels:
            v = rng.choice(["'ff0000'", "None", "'00ff0080'"])
            if rng.random() < 0.4:  # a decoy: a key and a value written inside a string, for a pixel in the frame
                other = rng.choice(pixels)
                v = repr(f"{other}: {rng.choice(['0', 'None', 'ff0000'])}")
            lines.append(f"{xy}: {v},")
        return "PIXEL_EDITS = {'s': {\n" + "\n".join(lines) + "\n}}"

    def test_taken_edits_match_what_python_reads(self):
        rng = random.Random(20261129)
        for _ in range(3000):
            text = self._frame(rng)
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                truth = ast.literal_eval(text.split("=", 1)[1])["s"]
            valid = {p: CLEAR if c is None else editlog.parse_hex(c) for p, c in truth.items()
                     if c is None or editlog.parse_hex(c)}
            recs, bad = editlog.parse(text, "s")
            got = {(r["x"], r["y"]): r["rgba"] for r in recs}
            self.assertTrue(all(valid.get(p) == c for p, c in got.items()), text)  # never a value Python lacks
            listed = {n for n, _ in bad}
            lines = text.split("\n")
            for xy in set(valid) - set(got):  # an edit not taken is listed on its own (last) line, not elsewhere
                last = max(n for n, line in enumerate(lines, 1) if line.startswith(f"{xy}:"))
                self.assertIn(last, listed, (text, xy))

    def test_a_key_inside_a_string_value(self):
        frames, bad = editlog.parse_frames("PIXEL_EDITS = {'s': {\n(1, 1): 'ff0000',\n(0, 0): '(1, 1): 0',\n}}")
        self.assertEqual(([(r["x"], r["y"]) for r in frames["s"]], [n for n, _ in bad]), ([(1, 1)], [3]))


class HeadersAndRulesAreSkippedEditsAreListed(unittest.TestCase):
    def test_header_rule_and_bullet_lines_are_skipped(self):
        for line in ("EDITS", "PICK", "EDITS 2 pistol", "EDITS pistol/s 2", "PICK walk/south 12", "---", "* * *",
                     "-", "•", "___", "===", "- - -"):
            self.assertEqual(editlog.parse(line + "\n1, 2 remove"), (
                [{"op": "set", "x": 1, "y": 2, "rgba": CLEAR}], []), line)

    def test_an_edit_after_a_header_word_is_listed_not_skipped(self):
        for word, rest in itertools.product(("EDITS", "PICK", "EDITS:", "PICK -", "EDITS pistol"),
                                            (" 1, 2 remove", ": 1, 2 to #000000", " 3,4 remove", " 10 , 20")):
            recs, bad = editlog.parse(word + rest)
            self.assertEqual((recs, len(bad)), ([], 1), word + rest)


class PositionLabelFitsEverythingItShows(unittest.TestCase):
    def test_the_longest_text_covers_the_image_the_original_and_the_compared_frame(self):
        from pixelartboard.ui.app import longest_positions
        for (iw, ih), (ow, oh), show, side in itertools.product(((90, 90), (9, 120), (4096, 1)),
                                                                ((120, 120), (90, 90), (1, 1)),
                                                                (False, True), (None, Image(300, 7))):
            longest = max(len(t) for t in longest_positions(Image(iw, ih), Image(ow, oh), show, side))
            hits = "  " + " ".join(checks.CLASSES) if show else ""
            for w, h in ((iw, ih), (ow, oh)):  # the image, or the original while O is held
                self.assertLessEqual(len(f"{w - 1}, {h - 1}  #ffffff80{hits}"), longest, ((iw, ih), (ow, oh)))
            if side is not None:
                self.assertLessEqual(len(f"cmp {side.width - 1}, {side.height - 1}  #ffffff80"), longest)


if __name__ == "__main__":
    unittest.main()
