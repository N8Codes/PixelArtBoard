# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""Untrusted input is either used or reported, never dropped; names match whole words; config numbers can be any
JSON number. Each class is tested with generated input, not only one example."""
import json
import os
import random
import struct
import tempfile
import time
import unittest
import zlib
from unittest import mock

from pixelartboard import batch, checks, editlog, png, project
from pixelartboard.image import Image

from .helpers import CLEAR, K


def xy(recs):
    return [(r["x"], r["y"]) for r in recs]


class PixelEditsAccountsForEveryLine(unittest.TestCase):
    def test_text_lines_below_a_dict_are_reported(self):
        recs, bad = editlog.parse("PIXEL_EDITS = {'s': {(1, 2): '000000'}}\n5, 5 remove\n6, 6 to #ff0000")
        self.assertEqual((xy(recs), [n for n, _ in bad]), ([(1, 2)], [2, 3]))

    def test_a_value_that_is_not_a_quoted_colour_is_reported(self):
        recs, bad = editlog.parse("PIXEL_EDITS = {'s': {\n (1, 2): '000000',\n (3, 4): (255, 0, 0),\n}}")
        self.assertEqual((xy(recs), [n for n, _ in bad]), ([(1, 2)], [3]))

    def test_pairs_and_names_outside_every_frame_are_reported(self):
        recs, bad = editlog.parse("PIXEL_EDITS = {'s': {(1, 2): '000000'}}\n(7, 7): '00ff00'\nEXTRA = 5")
        self.assertEqual((xy(recs), [n for n, _ in bad]), ([(1, 2)], [2, 3]))

    def test_a_commented_out_pair_is_not_applied(self):
        text = "PIXEL_EDITS = {'s': {\n    (1, 2): '000000',  # the hand fix\n    # (3, 4): 'ff0000',\n}}"
        recs, bad = editlog.parse(text)
        self.assertEqual((xy(recs), bad), ([(1, 2)], []))

    def test_a_hash_inside_quotes_is_a_colour_not_a_comment(self):
        recs, bad = editlog.parse("PIXEL_EDITS = {'s': {(1, 2): '#00ff00', (2, 2): \"#0000ff\"}}")
        self.assertEqual(([r["rgba"] for r in recs], bad), ([(0, 255, 0, 255), (0, 0, 255, 255)], []))

    def test_an_annotated_assignment_is_fine(self):
        recs, bad = editlog.parse("PIXEL_EDITS: dict = {\n    's': {(1, 2): None},\n}\n")
        self.assertEqual((xy(recs), bad), ([(1, 2)], []))

    def test_every_own_export_parses_clean(self):
        rng = random.Random(3)
        for _ in range(200):
            net = {(rng.randrange(90), rng.randrange(90)): rng.choice([K, CLEAR, (1, 2, 3, 128)])
                   for _ in range(rng.randrange(1, 40))}
            recs, bad = editlog.parse(editlog.to_pixel_edits(net, "sw"), "sw")
            self.assertEqual(bad, [])
            self.assertEqual(sorted(xy(recs)), sorted(net))

    def test_random_junk_mixed_into_a_dict_is_always_reported(self):
        """The class, not the instance: whatever is mixed in, every line is either a pair that was taken or a
        reported line."""
        junk = ["5, 5 remove", "1, 1 move east one", "(3, 3): (1, 2, 3)", "x = 1", "print('hi')",
                "(4, 4): [1]", "    (8, 8): 'zz',"]  # junk with braces makes the whole frame unreadable: tested above
        rng = random.Random(5)
        for _ in range(300):
            lines, want_bad, want_pts = ["PIXEL_EDITS = {", " 's': {"], set(), set()
            for _ in range(rng.randrange(1, 8)):
                if rng.random() < .4:
                    want_bad.add(len(lines) + 1)
                    lines.append(rng.choice(junk))
                else:
                    p = (rng.randrange(50), rng.randrange(50))
                    want_pts.add(p)
                    lines.append(f"    ({p[0]}, {p[1]}): '000000',")
                if rng.random() < .2:
                    lines.append("    # " + rng.choice(junk))  # comments are neither applied nor reported
            lines += [" },", "}"]
            recs, bad = editlog.parse("\n".join(lines), "s")
            self.assertEqual({n for n, _ in bad}, want_bad, "\n".join(lines))
            self.assertEqual(set(xy(recs)), want_pts, "\n".join(lines))


    def test_a_frame_that_cannot_be_read_takes_nothing_and_says_so(self):
        for tail in ("", "\n 'n': {(2, 2): None},"):
            text = "PIXEL_EDITS = {\n 's': {\n    (1, 1): '000000',\n    OTHER = {}\n }," + tail + "\n}"
            recs, bad = editlog.parse(text, "s")
            self.assertEqual(recs, [], text)
            self.assertIn(2, [n for n, _ in bad], text)  # the frame's own line names the problem


class JsonWithoutEdits(unittest.TestCase):
    def test_an_object_with_no_edits_list_says_so(self):
        for text in ('{"file": "a.png"}', '{"file": "a.png", "changes": [{"x": 1, "y": 1, "rgba": null}]}'):
            recs, bad = editlog.parse(text)
            self.assertEqual(recs, [])
            self.assertEqual(bad[0][0], 0)
            self.assertIn("edits", bad[0][1])


DIR_CASES = {
    "southwest_1.png": "sw", "NorthEast_2.png": "ne", "walk/south-west/1.png": "sw", "south_east_3.png": "se",
    "walk/south/east.png": "se", "south3.png": "s", "hero_s.png": "s", "SE_3.png": "se",
    "beast_n.png": "n", "breastplate_s.png": "s", "weston/idle_1.png": "idle_1", "news_ticker.png": "news_ticker",
    "/a/western_town/idle/frame_000.png": "frame_000", "/a/beasts/walk/south/3.png": "s",
    "k3_stance_current/north.png": "n", "cand_s_r1_s42.png": "s", "hero.png": "hero",
}


class DirKeyWholeWords(unittest.TestCase):

    def test_only_whole_direction_words_count(self):
        self.assertEqual({f: editlog.dir_key(f) for f in DIR_CASES}, DIR_CASES)

    def test_no_direction_hides_inside_an_ordinary_word(self):
        for word in ("beast", "breast", "weston", "news", "southpaw", "northern", "eastern", "western", "swan"):
            self.assertEqual(editlog.dir_key(word + ".png"), word, word)


class BatchFrames(unittest.TestCase):
    def test_each_file_gets_its_own_frame_and_the_dry_run_names_it(self):
        frames = editlog.frames_for_batch("PIXEL_EDITS = {'s': {(0, 0): 'ff0000'}, 'sw': {(1, 0): '00ff00'}}")
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "southwest_1.png")
            with open(p, "wb") as fh:
                fh.write(png.encode(2, 1, bytes(8)))
            plan = batch.apply_log([p], [], frames=frames)
            self.assertIn("(frame 'sw')", batch.report(plan, "Will change"))
            batch.apply_log([p], [], write=True, frames=frames)
            self.assertEqual(png.read(p).rgba, bytearray([0, 0, 0, 0, 0, 255, 0, 255]))

    def test_the_open_image_is_recognised_through_a_symlinked_folder(self):
        with tempfile.TemporaryDirectory() as d:
            d = os.path.realpath(d)
            os.mkdir(os.path.join(d, "real"))
            os.symlink(os.path.join(d, "real"), os.path.join(d, "link"))
            real, other = os.path.join(d, "real", "a.png"), os.path.join(d, "real", "b.png")
            self.assertEqual(batch.split_open([real, other], os.path.join(d, "link", "a.png")), ([other], True))
            self.assertEqual(batch.split_open([other], None), ([other], False))


class ChecksConfigAnyJsonNumber(unittest.TestCase):
    def test_non_finite_and_huge_numbers_fall_back(self):
        for raw in ('{"ink_spread": Infinity}', '{"ink_spread": -Infinity}', '{"ink_spread": NaN}',
                    '{"ink_spread": 1e400}', '{"hole_rows": [0, 1e400]}', '{"ink_rows": [NaN, 3]}',
                    '{"foreign_min_navy": Infinity, "edge_rows": [-Infinity, 1]}'):
            cfg = checks.config(json.loads(raw))
            self.assertIsInstance(cfg["ink_spread"], int, raw)
            checks.run(Image(3, 3), cfg)  # and the scan still runs on it


class ProjectFile(unittest.TestCase):
    def test_a_pin_save_on_deeply_nested_json_saves_cleanly_or_refuses_with_a_reason(self):
        """How deep json can read depends on the Python version (3.15 reads far deeper than 3.13). Either way a pin
        save never crashes: it writes valid JSON that keeps the other keys, or refuses and leaves the file alone."""
        for where in ("pinned", "checks"):
            with self.subTest(where=where), tempfile.TemporaryDirectory() as d:
                pf = os.path.join(d, project.PROJECT_FILE)
                deep = f'{{"{where}": ' + "[" * 100000 + "]" * 100000 + ', "other": 1}'
                with open(pf, "w") as fh:
                    fh.write(deep)
                try:
                    project.save_pinned(os.path.join(d, "a.png"), ["000000"])
                except ValueError:
                    with open(pf) as fh:
                        self.assertEqual(fh.read(), deep)  # refused: untouched
                else:
                    with open(pf) as fh:
                        saved = json.load(fh)
                    self.assertEqual((saved["pinned"], saved["other"]), (["000000"], 1))
                self.assertEqual(os.listdir(d), [project.PROJECT_FILE])  # no temp file either way

    def test_json_too_deep_to_write_back_is_refused_with_a_reason(self):
        """A file Python can read but not write back (what Python 3.15 makes possible) is refused, not a crash."""
        deep: list = []
        for _ in range(100000):
            deep = [deep]
        with tempfile.TemporaryDirectory() as d:
            pf = os.path.join(d, project.PROJECT_FILE)
            with open(pf, "w") as fh:
                fh.write('{"checks": []}')
            with mock.patch.object(project.json, "load", lambda fh: {"checks": deep}), \
                    self.assertRaises(ValueError) as cm:
                project.save_pinned(os.path.join(d, "a.png"), ["000000"])
            self.assertIn("pins were not saved", str(cm.exception))
            with open(pf) as fh:
                self.assertEqual(fh.read(), '{"checks": []}')  # untouched
            self.assertEqual(os.listdir(d), [project.PROJECT_FILE])

    def test_a_deep_file_is_refused_before_anything_is_written(self):
        """Python 3.15 reads JSON nested far deeper than 3.13 did. Written back with indentation, a file 100000 levels
        deep becomes gigabytes, so the depth is checked first and json.dumps is never tried on it."""
        deep: list = []
        for _ in range(100000):
            deep = [deep]
        for data in ({"checks": deep}, {"pinned": deep}, {"a": {"b": [[[[deep]]]]}}):
            with tempfile.TemporaryDirectory() as d:
                pf = os.path.join(d, project.PROJECT_FILE)
                with open(pf, "w") as fh:
                    fh.write("{}")
                t = time.perf_counter()
                with mock.patch.object(project.json, "load", lambda fh, data=data: data), \
                        mock.patch.object(project.json, "dumps", side_effect=AssertionError("tried to write it")), \
                        self.assertRaises(ValueError):
                    project.save_pinned(os.path.join(d, "a.png"), ["000000"])
                self.assertLess(time.perf_counter() - t, 2.0)
                with open(pf) as fh:
                    self.assertEqual(fh.read(), "{}")
        ok = {"pinned": ["ff0000"], "checks": {"hole_rows": [1, 2], "foreign": ["000000"]}}
        self.assertFalse(project._deeper_than(ok, project.MAX_PROJECT_DEPTH))  # a real file is far from the limit

    def test_a_pin_save_on_invalid_json_is_refused_with_a_reason(self):
        with tempfile.TemporaryDirectory() as d:
            pf = os.path.join(d, project.PROJECT_FILE)
            for broken in ('{"pinned": [', "{nope}", '{"a": 1,}'):
                with open(pf, "w") as fh:
                    fh.write(broken)
                with self.assertRaises(ValueError):
                    project.save_pinned(os.path.join(d, "a.png"), ["000000"])
                with open(pf) as fh:
                    self.assertEqual(fh.read(), broken)  # untouched

    def test_a_pin_save_that_fails_mid_write_keeps_the_old_file(self):
        with tempfile.TemporaryDirectory() as d:
            pf = os.path.join(d, project.PROJECT_FILE)
            with open(pf, "w") as fh:
                json.dump({"pinned": ["ff0000"], "checks": {"edge": True}}, fh)
            with mock.patch.object(project.os, "replace", side_effect=OSError("disk full")), \
                    self.assertRaises(OSError):
                project.save_pinned(os.path.join(d, "a.png"), ["000000"])
            with open(pf) as fh:
                self.assertEqual(json.load(fh)["checks"], {"edge": True})
            self.assertEqual(os.listdir(d), [project.PROJECT_FILE])  # no temp file left behind

    def test_a_huge_pin_list_loads_fast_and_is_capped(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, project.PROJECT_FILE), "w") as fh:
                json.dump({"pinned": [f"{i:06x}" for i in range(200000)]}, fh)
            t = time.perf_counter()
            pins = project.load_pinned(os.path.join(d, "a.png"))
            self.assertLess(time.perf_counter() - t, 2.0)
            self.assertEqual(len(pins), project.MAX_PINS)


class PngHeader(unittest.TestCase):
    def test_a_zero_size_image_is_named_as_such(self):
        ihdr = struct.pack(">IIBBBBB", 0, 0, 8, 6, 0, 0, 0)
        data = png.SIGNATURE + png._chunk(b"IHDR", ihdr) + png._chunk(b"IDAT", zlib.compress(b"")) \
            + png._chunk(b"IEND", b"")
        with self.assertRaises(png.PngError) as cm:
            png.decode(data)
        self.assertIn("no pixels", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
