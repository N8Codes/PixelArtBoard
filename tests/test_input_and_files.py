# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""Input of the wrong shape is reported, never converted into something else or put in the wrong frame; the
first-version backup only ever appears whole; a cut-short set says so. Each class is tested with generated input,
not only one example."""
import itertools
import json
import os
import shutil
import tempfile
import time
import unittest
from unittest import mock

from pixelartboard import checks, editlog, project
from pixelartboard.workset import WorkingSet

LONG_NUMBERS = ["1" * 10, "9" * 400, "1" * 5000]  # past 9 digits; 5000 is past int()'s 4300-digit limit


def taken_and_reported(text, key=None):
    recs, bad = editlog.parse(text, key)
    editlog.frames_for_batch(text)  # must not raise either
    return recs, bad


class NumbersTooLongForAnInt(unittest.TestCase):
    def test_every_format_reports_the_line(self):
        for n in LONG_NUMBERS:
            for text in (f"{n}, 1 remove", f"1, {n} to #000000", f"1, 1 to {n}, 2 remove",
                         f"1, 1 to 2, {n} move east one", f"PIXEL_EDITS = {{({n}, 1): None}}",
                         f"PIXEL_EDITS = {{'s': {{(1, {n}): '000000'}}}}", f"({n}, 2): None",
                         f"{{({n}, 2): None}}", '{"edits": [{"x": ' + n + ', "y": 1, "rgba": null}]}'):
                with self.subTest(text=text[:40], digits=len(n)):
                    recs, bad = taken_and_reported(text)
                    outside = editlog.out_of_bounds(recs, 4096, 4096)  # the import dialog lists these as skipped
                    self.assertEqual([r for r in recs if r not in outside], [])  # nothing lands on an image
                    self.assertTrue(bad or outside)  # and the line is listed, one way or the other

    def test_good_lines_around_a_long_one_are_still_taken(self):
        recs, bad = taken_and_reported(f"1, 1 remove\n{'7' * 5000}, 2 remove\n2, 2 to #000000")
        self.assertEqual(([(r["x"], r["y"]) for r in recs], [n for n, _ in bad]), ([(1, 1), (2, 2)], [2]))


class FrameNamesThatCannotBeRead(unittest.TestCase):
    """A dict whose frame names cannot be read is taken as nothing: merging or guessing frames writes one frame's
    edits into another image."""
    BAD_KEYS = ("1", "2.5", "s", "None", "dict(a=1)", "('s', 1)", "f's'", "b's'", "r's'", "S + 'w'", "{'s'}",
                "'\\N{nope}'")

    def test_no_edit_is_taken_from_any_frame(self):
        for bad_key, other_first in itertools.product(self.BAD_KEYS, (False, True)):
            frames = [f"{bad_key}: {{(1, 1): None}}", "'n': {(2, 2): '000000'}"]
            text = "PIXEL_EDITS = {" + ", ".join(frames[::-1] if other_first else frames) + "}"
            for key in (None, "s", "n", "hero's", "1"):
                with self.subTest(text=text, key=key):
                    recs, bad = taken_and_reported(text, key)
                    self.assertEqual(recs, [])
                    self.assertTrue(bad)
            self.assertIsNone(editlog.frames_for_batch(text), text)

    def test_a_name_is_read_as_python_reads_it(self):
        for name, quoted in (("hero's", '"hero\'s"'), ('say "hi"', "'say \"hi\"'"), ("a b", "'a b'"),
                             ("hero's", "'hero\\'s'"), ('a\'b"c', repr('a\'b"c')), ("x\\y", repr("x\\y"))):
            text = f"PIXEL_EDITS = {{{quoted}: {{(1, 1): None}}, 'n': {{(2, 2): '000000'}}}}"
            for key, want in ((name, [(1, 1)]), ("n", [(2, 2)])):
                recs, bad = editlog.parse(text, key)
                self.assertEqual(([(r["x"], r["y"]) for r in recs], bad), (want, []), (text, key))

    def test_a_name_used_twice_takes_neither_and_says_so(self):
        for dup in ("s", "hero's"):
            q = repr(dup)
            text = f"PIXEL_EDITS = {{\n {q}: {{(1, 1): None}},\n 'n': {{(2, 2): None}},\n {q}: {{(3, 3): None}},\n}}"
            recs, bad = editlog.parse(text, dup)
            self.assertEqual(recs, [])
            self.assertEqual([n for n, _ in bad], [4])
            self.assertEqual(editlog.parse(text, "n")[0], [{"op": "set", "x": 2, "y": 2, "rgba": (0, 0, 0, 0)}])

    def test_many_frames_parse_in_linear_time(self):
        text = "PIXEL_EDITS = {\n" + "".join(f"'f{i}': {{(1, 1): None}},\n" for i in range(20000)) + "}"
        t = time.perf_counter()
        recs, bad = editlog.parse(text, "f7")
        self.assertLess(time.perf_counter() - t, 5.0)  # was 32 s
        self.assertEqual((len(recs), bad), (1, []))


class PixelEditsAgreeWithPython(unittest.TestCase):
    """The oracle: whatever the parser takes from a frame is what Python itself reads there, for generated dicts
    and mutated ones. Python may read less (a line we report) but never something different."""

    def _dict_text(self, rng):
        alph = "snewab _'\"-1é"
        frames = {"".join(rng.choice(alph) for _ in range(rng.randint(1, 5))):
                  {(rng.randrange(20), rng.randrange(20)): rng.choice([None, "000000", "ff00ff80", "#abcdef"])
                   for _ in range(rng.randint(0, 4))} for _ in range(rng.randint(1, 4))}
        return "PIXEL_EDITS = {\n" + ",\n".join(f"    {k!r}: {v!r}" for k, v in frames.items()) + ",\n}"

    def _mutate(self, rng, t):
        for _ in range(rng.randint(1, 3)):
            i = rng.randrange(len(t) + 1)
            t = rng.choice([t[:i] + t[i + 1:], t[:i] + rng.choice("{}():,'\"#\\ \n0") + t[i:],
                            t[:i] + t[i:i + rng.randint(1, 12)] * 2 + t[i:]])
        return t

    def test_taken_edits_match_what_python_reads(self):
        import ast
        import random
        import warnings
        rng = random.Random(20261128)
        compared = 0
        for i in range(3000):
            text = self._dict_text(rng) if i % 3 == 0 else self._mutate(rng, self._dict_text(rng))
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")  # "invalid escape sequence" in mutated strings
                    truth = ast.literal_eval(text.split("=", 1)[1].strip())
            except (SyntaxError, ValueError, TypeError, MemoryError, RecursionError, IndexError):
                truth = None
            for key in (truth if isinstance(truth, dict) else {}):
                if not (isinstance(key, str) and isinstance(truth[key], dict)):
                    continue
                recs, bad = editlog.parse(text, key)
                valid = {p: (0, 0, 0, 0) if c is None else editlog.parse_hex(c) for p, c in truth[key].items()
                         if c is None or (isinstance(c, str) and editlog.parse_hex(c))}
                got = {(r["x"], r["y"]): r["rgba"] for r in recs}
                self.assertTrue(all(valid.get(p) == c for p, c in got.items()), (text, key, got, valid))
                if set(valid) - set(got):
                    self.assertTrue(bad, (text, key))  # anything not taken is reported
                compared += 1
        self.assertGreater(compared, 1000)

    def test_cases_the_oracle_found(self):
        cases = [  # (text, key, taken, reported)
            ("PIXEL_EDITS = {'w': {(7, 15): 'ff0}0ff80'}}", "w", [], True),  # a brace inside a string is text
            ("PIXEL_EDITS = {'w': {(1, 1): '#abcdef' '#abcdef'}}", "w", [], True),  # a reported line gives nothing
            ("PIXEL_EDITS = {'w': {(1, 1): None,\n (2, 2): 'zz'}}", "w", [(1, 1)], True),  # other lines still do
            ("PIXEL_EDITS = {(15, 13): '000000'", None, [(15, 13)], True),  # cut short: said so, then asked
            ("PIXEL_EDITS = {'s': {(1, 1): None}}}}", "s", [(1, 1)], True),
            ("PIXEL_EDITS = {'a\"\\'': {(1, 1): None}, 'n': {(2, 2): None}}", "n", [(2, 2)], False),  # \' read
            ("PIXEL_EDITS = {'s': {(1, 1): 'a\\'#b'},\n 'n': {(2, 2): None}}", "n", [(2, 2)], True),  # # in a string
        ]
        for text, key, taken, reported in cases:
            recs, bad = editlog.parse(text, key)
            self.assertEqual(([(r["x"], r["y"]) for r in recs], bool(bad)), (taken, reported), text)


class JsonColourMustBeText(unittest.TestCase):
    def test_a_colour_that_is_not_a_string_or_null_is_a_bad_line(self):
        for v in (255, 0, 123456, 1.5, True, False, [0, 0, 0], {"r": 0}):
            recs, bad = editlog.parse(json.dumps({"edits": [{"x": 1, "y": 1, "rgba": v}]}))
            self.assertEqual((recs, len(bad)), ([], 1), v)
        recs, bad = editlog.parse('{"edits": [{"x": 1, "y": 1, "rgba": "123456"}, {"x": 2, "y": 1, "rgba": null}]}')
        self.assertEqual(([r["rgba"] for r in recs], bad), ([(0x12, 0x34, 0x56, 255), (0, 0, 0, 0)], []))


class ChecksConfigTakesOnlyTheRightTypes(unittest.TestCase):
    def test_rows_must_be_two_whole_numbers(self):
        for v in ([True, False], ["5", "9"], [2.9, 4], [1, None], [1], [1, 2, 3], "1-5", {"a": 1}):
            self.assertIsNone(checks.config({"hole_rows": v})["hole_rows"], v)
        self.assertEqual(checks.config({"ink_rows": [62, 40]})["ink_rows"], (40, 62))  # backwards is still a range
        self.assertEqual(checks.config({"ink_rows": [3.0, 7]})["ink_rows"], (3, 7))

    def test_numbers_must_be_whole_numbers(self):
        for v in ("60", True, 2.5, None, [60]):
            self.assertEqual(checks.config({"ink_spread": v})["ink_spread"], checks.DEFAULTS["ink_spread"], v)
        self.assertEqual(checks.config({"ink_spread": 40.0})["ink_spread"], 40)

    def test_colours_and_directions_must_be_strings(self):
        cfg = checks.config({"foreign": [255, 123456, None, True, "00ff00"], "foreign_dirs": ["W", 1, None]})
        self.assertEqual((cfg["foreign"], cfg["foreign_dirs"]), ({(0, 255, 0)}, ["w"]))


class FirstVersionBackupOnlyAppearsWhole(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.path = os.path.join(self.dir, "hero.png")
        self.original = b"ORIGINAL" * 1000
        with open(self.path, "wb") as fh:
            fh.write(self.original)

    def _backup(self):
        with open(project.backup_path(self.path), "rb") as fh:
            return fh.read()

    def test_a_copy_that_fails_part_way_is_redone_by_the_next_save(self):
        for cut in (0, 1, 100, len(self.original) - 1):
            real = shutil.copy2

            def disk_full(src, dst, cut=cut):  # what ENOSPC part-way through the copy leaves behind
                with open(src, "rb") as a, open(dst, "wb") as b:
                    b.write(a.read(cut))
                raise OSError(28, "No space left on device")

            with mock.patch.object(project.shutil, "copy2", disk_full), self.assertRaises(OSError):
                project.save_png(self.path, b"EDIT 1")
            self.assertEqual(sorted(os.listdir(self.dir)), ["hero.png"], cut)  # no half backup, no temp file
            with mock.patch.object(project.shutil, "copy2", real):
                project.save_png(self.path, b"EDIT 2")
            self.assertEqual(self._backup(), self.original, cut)
            os.remove(project.backup_path(self.path))
            with open(self.path, "wb") as fh:
                fh.write(self.original)

    def test_a_rename_that_fails_leaves_the_image_whole_and_no_temp_file(self):
        bak = os.path.basename(project.backup_path(self.path))
        with mock.patch.object(project.os, "replace", side_effect=OSError("disk full")), self.assertRaises(OSError):
            project.save_png(self.path, b"EDIT")
        self.assertEqual(sorted(set(os.listdir(self.dir)) - {bak}), ["hero.png"])
        with open(self.path, "rb") as fh:
            self.assertEqual(fh.read(), self.original)
        if os.path.exists(project.backup_path(self.path)):  # a backup, if there is one, is whole
            self.assertEqual(self._backup(), self.original)


class ExportedLogIsWrittenAtomically(unittest.TestCase):
    def test_a_failed_write_keeps_the_old_file_and_leaves_no_temp_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "south_edits.txt")
            project.write_text(p, "old log\n")
            with mock.patch.object(project.os, "replace", side_effect=OSError("disk full")), \
                    self.assertRaises(OSError):
                project.write_text(p, "new log\n")
            with open(p, encoding="utf-8") as fh:
                self.assertEqual(fh.read(), "old log\n")
            self.assertEqual(os.listdir(d), ["south_edits.txt"])


class SettingsMustMatchWhole(unittest.TestCase):
    def test_geometry_with_anything_around_it_is_dropped(self):
        for v in ("10x10\n", "10x10\r\n", "10x10 ", " 10x10", "10x10\t", "10x10+0+0\n", "10x10\n+0+0"):
            self.assertNotIn("geometry", project.clean_settings({"geometry": v}), repr(v))
        for v in ("1280x860", "800x600+10+20", "800x600-10+-20"):
            self.assertEqual(project.clean_settings({"geometry": v}), {"geometry": v})


class SetsSayWhenCutShort(unittest.TestCase):
    def _touch(self, *parts):
        os.makedirs(os.path.join(*parts[:-1]), exist_ok=True)
        open(os.path.join(*parts), "wb").close()

    def test_cut_short_only_when_an_image_was_left_out(self):
        with tempfile.TemporaryDirectory() as d:
            for i in range(12):
                self._touch(d, "flat", f"{i}.png")
            ws = WorkingSet.folder(os.path.join(d, "flat"), limit=10)
            self.assertEqual((len(ws), ws.truncated), (12, False))  # a flat folder is read whole
            for n, cut in ((9, False), (10, False), (11, True)):
                top = os.path.join(d, f"nested{n}")
                for i in range(n):
                    self._touch(top, "walk", f"{i}.png")
                ws = WorkingSet.folder(top, limit=10)
                self.assertEqual((len(ws), ws.truncated), (min(n, 10), cut), n)


class CanvasResizeRoundTrips(unittest.TestCase):
    def test_growing_then_shrinking_back_gives_the_image(self):
        import random

        from pixelartboard import transform
        from pixelartboard.image import Image
        rng = random.Random(7)
        for w, h, dx, dy, anchor in itertools.product((1, 2, 3, 5), (1, 2, 4), (0, 1, 2, 3), (0, 1, 3),
                                                      transform.ANCHORS):
            img = Image(w, h, bytes(rng.randrange(1, 256) for _ in range(w * h * 4)))
            back = transform.resized(transform.resized(img, w + dx, h + dy, anchor), w, h, anchor)
            self.assertEqual(back, img, (w, h, dx, dy, anchor))


class RecentListKeepsOneEntryPerSet(unittest.TestCase):
    def test_stepping_through_one_images_folder_keeps_one_entry(self):
        from pixelartboard import workset
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as other:
            for i in range(workset.RECENT_MAX + 3):
                open(os.path.join(d, f"f{i}.png"), "wb").close()
            open(os.path.join(other, "o.png"), "wb").close()
            recent = workset.add_recent([], WorkingSet.folder(other).to_recent(os.path.join(other, "o.png")))
            for i in range(workset.RECENT_MAX + 3):
                p = os.path.join(d, f"f{i}.png")
                recent = workset.add_recent(recent, WorkingSet.of_image(p).to_recent(p))
            self.assertEqual(len(recent), 2)
            self.assertEqual(recent[0]["current"], os.path.join(d, f"f{workset.RECENT_MAX + 2}.png"))
            self.assertEqual(recent[1]["path"], other)


class CutShortSetKeepsTheFirstImagesInOrder(unittest.TestCase):
    def test_the_kept_images_are_the_start_of_the_whole_set(self):
        import random
        rng = random.Random(5)
        for _ in range(20):
            with tempfile.TemporaryDirectory() as d:
                for f in rng.sample(range(1, 30), rng.randint(2, 6)):
                    os.makedirs(os.path.join(d, f"frame{f}"))
                    for n in rng.sample(range(1, 15), rng.randint(1, 4)):
                        open(os.path.join(d, f"frame{f}", f"{n}.png"), "wb").close()
                whole = WorkingSet.folder(d).paths
                limit = rng.randint(1, len(whole))
                self.assertEqual(WorkingSet.folder(d, limit=limit).paths, whole[:limit])


class LassoWithNoArea(unittest.TestCase):
    def test_selects_the_pixels_along_its_path(self):
        from pixelartboard import selection
        for pts in ([(1.5, 1.5)], [(1.5, 1.5)] * 3, [(0.5, 0.5), (4.5, 0.5)], [(0.5, 0.5), (4.5, 0.5), (0.5, 0.5)],
                    [(0.5, 0.5), (2.5, 2.5), (4.5, 4.5)], [(0.5, 4.5), (0.5, 0.5)]):
            cells = [(int(x), int(y)) for x, y in pts]
            want = {q for a, b in zip(cells, [*cells[1:], cells[-1]], strict=True) for q in selection.line(a, b)}
            self.assertEqual(selection.lasso(pts, 9, 9), want, pts)
        self.assertEqual(len(selection.lasso([(0, 0), (4, 0), (4, 4), (0, 4)], 9, 9)), 16)  # real areas unchanged


if __name__ == "__main__":
    unittest.main()
