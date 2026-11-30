# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""Untrusted or malformed input (edit logs, project files, settings, PNGs) and failing writes."""
import json
import os
import struct
import tempfile
import unittest
import zlib
from unittest import mock

from pixelartboard import batch, editlog, ops, png, project
from pixelartboard.document import Document
from pixelartboard.image import Image

from .helpers import CLEAR, NAVY, K, grid, show


def write_png(d, name, img):
    path = os.path.join(d, name)
    with open(path, "wb") as fh:
        fh.write(png.encode(img.width, img.height, img.data))
    return path


class ImportDetection(unittest.TestCase):
    def test_a_pair_in_a_comment_does_not_turn_text_into_a_dict(self):
        recs, bad = editlog.parse("# notes: (3, 3): None was the old fix\n5, 5 to #ff0000\nnonsense line")
        self.assertEqual([(r["x"], r["y"], r["rgba"]) for r in recs], [(5, 5, (255, 0, 0, 255))])
        self.assertEqual(bad, [(3, "nonsense line")])

    def test_text_mixed_with_pairs_reports_the_pairs_instead_of_dropping_the_text(self):
        recs, bad = editlog.parse("(1, 1): None\n2, 2 to #000000")
        self.assertEqual([(r["x"], r["y"]) for r in recs], [(2, 2)])
        self.assertEqual([n for n, _ in bad], [1])

    def test_bare_pairs_still_read_as_a_dict(self):
        recs, bad = editlog.parse("(1, 1): '000000',\n(2, 2): None,\n")
        self.assertEqual(([r["rgba"] for r in recs], bad), ([K, CLEAR], []))

    def test_the_word_alone_is_not_a_dict(self):
        recs, bad = editlog.parse("# for the PIXEL_EDITS table\n1, 1 remove")
        self.assertEqual((len(recs), bad), (1, []))


class PixelEditsValues(unittest.TestCase):
    def test_a_bad_colour_is_a_bad_line_not_a_crash(self):
        recs, bad = editlog.parse("PIXEL_EDITS = {'s': {\n    (0, 0): '00ff00',\n    (2, 2): '1234567',\n}}")
        self.assertEqual([(r["x"], r["y"]) for r in recs], [(0, 0)])
        self.assertEqual([n for n, _ in bad], [3])
        self.assertTrue(all(r["rgba"] is not None for r in recs))

    def test_apply_is_all_or_nothing(self):
        doc = Document(Image(4, 4))
        with self.assertRaises(TypeError):
            doc.apply_records([{"op": "set", "x": 0, "y": 0, "rgba": K},
                               {"op": "set", "x": 1, "y": 1, "rgba": None}])
        self.assertEqual(doc.image, Image(4, 4))  # nothing half-applied, outside the undo history
        self.assertEqual((doc.undo_stack, doc.dirty), ([], False))


class PixelEditsFrames(unittest.TestCase):
    TEXT = "PIXEL_EDITS = {\n 's': {(1, 1): '000000'},\n 'n': {(1, 1): 'ffffff', (0, 0): None},\n}"

    def test_several_frames_are_not_merged(self):
        recs, bad = editlog.parse(self.TEXT, "n")
        self.assertEqual(([(r["x"], r["y"], r["rgba"]) for r in recs], bad),
                         ([(1, 1, (255, 255, 255, 255)), (0, 0, CLEAR)], []))
        recs, bad = editlog.parse(self.TEXT, "s")
        self.assertEqual([r["rgba"] for r in recs], [K])

    def test_no_matching_frame_takes_nothing_and_says_so(self):
        recs, bad = editlog.parse(self.TEXT, "e")
        self.assertEqual(recs, [])
        self.assertEqual(bad[0][0], 0)
        self.assertIn("2 frames", bad[0][1])

    def test_batch_gives_each_file_its_own_frame(self):
        frames = editlog.frames_for_batch(self.TEXT)
        self.assertEqual(sorted(frames), ["n", "s"])
        with tempfile.TemporaryDirectory() as d:
            s = write_png(d, "south_1.png", grid(["nn", "nn"]))
            n = write_png(d, "north_1.png", grid(["nn", "nn"]))
            e = write_png(d, "east_1.png", grid(["nn", "nn"]))
            res = batch.apply_log([s, n, e], [], write=True, frames=frames)
            self.assertEqual([r.changed for r in res], [1, 2, 0])
            self.assertIn("no frame 'e'", res[2].error)
            self.assertEqual(show(Image(2, 2, png.read(s).rgba)), ["nn", "nk"])
            self.assertEqual(show(Image(2, 2, png.read(n).rgba), {**{CLEAR: ".", NAVY: "n"},
                                                                    (255, 255, 255, 255): "w"}), [".n", "nw"])
        self.assertIsNone(editlog.frames_for_batch("PIXEL_EDITS = {'s': {(1, 1): '000000'}}"))

    def test_a_malformed_record_fails_its_file_not_the_batch(self):
        with tempfile.TemporaryDirectory() as d:
            a = write_png(d, "a.png", grid(["nn"]))
            res = batch.apply_log([a, a], [{"op": "set", "x": 0, "y": 0, "rgba": None}])
            self.assertEqual(len(res), 2)
            self.assertTrue(all(r.error and r.error.startswith("edit failed") for r in res))


class JsonPatch(unittest.TestCase):
    def test_bools_and_fractions_are_not_coordinates(self):
        recs, bad = editlog.parse('{"edits": [{"x": true, "y": 1, "rgba": "fff"}, {"x": 1, "y": 2.9, "rgba": null},'
                                  ' {"x": 1.0, "y": "2", "rgba": null}]}')
        self.assertEqual(([(r["x"], r["y"]) for r in recs], [n for n, _ in bad]), ([(1, 2)], [1, 2]))

    def test_odd_shapes_fall_through_to_reported_lines(self):
        for text in ('{"edits": 5}', "[" * 100000 + "]" * 100000):
            recs, bad = editlog.parse(text)
            self.assertEqual(recs, [])
            self.assertTrue(bad, text[:20])

    def test_json_file(self):
        self.assertEqual(editlog.json_file('{"file": "other.png", "edits": []}'), "other.png")
        self.assertIsNone(editlog.json_file("1, 1 remove"))


class ProjectAndSettings(unittest.TestCase):
    def test_malformed_pins_are_dropped(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, project.PROJECT_FILE), "w") as fh:
                json.dump({"pinned": ["zzz", "#FF0000", 5, "ff0000", "1234567", "fff"]}, fh)
            self.assertEqual(project.load_pinned(os.path.join(d, "a.png")), ["ff0000", "ffffff"])

    def test_clean_settings_keeps_only_well_formed_values(self):
        good = {"geometry": "1280x860+10+-20", "grid": False, "bg": None, "bg_solid": [1, 2, 3],
                "last_dir": "/x", "export_format": "json", "new_size": [16, 24], "preview_scale": 4,
                "recent": [{"kind": "folder", "path": "/x", "current": None}]}
        self.assertEqual(project.clean_settings(good), good)
        bad = {"geometry": "big", "grid": "yes", "bg": "abc", "bg_solid": [1, 2, 300], "last_dir": 5,
               "export_format": "pdf", "new_size": [0, 5], "preview_scale": "6", "unknown": 1,
               "recent": [5, {"kind": "files", "paths": 5}, {"kind": "image", "path": ["x"]}, {"kind": "zip"}]}
        self.assertEqual(project.clean_settings(bad), {"recent": []})
        self.assertEqual(project.clean_settings({"recent": 5}), {})
        self.assertEqual(project.clean_settings([1]), {})

    def test_settings_round_trip_atomically_and_report_failure(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "conf", "settings.json")
            with mock.patch.object(project, "settings_path", lambda: path):
                self.assertIsNone(project.save_settings({"grid": False, "recent": []}))
                self.assertEqual(project.load_settings(), {"grid": False, "recent": []})
                self.assertEqual(os.listdir(os.path.dirname(path)), ["settings.json"])  # no temp file left
                with open(path, "w") as fh:
                    fh.write('{"geometry": "big"')  # cut off mid-write by an older version
                self.assertEqual(project.load_settings(), {})
            blocked = os.path.join(d, "file")
            open(blocked, "w").close()
            with mock.patch.object(project, "settings_path", lambda: os.path.join(blocked, "settings.json")):
                self.assertIsInstance(project.save_settings({}), str)  # why, instead of silence


class Saving(unittest.TestCase):
    def test_saving_through_a_symlink_writes_the_target_and_keeps_the_link(self):
        with tempfile.TemporaryDirectory() as d:
            real = write_png(d, "real.png", grid(["nn"]))
            link = os.path.join(d, "link.png")
            os.symlink(real, link)
            bak = project.save_png(link, png.encode(2, 1, bytes(K) * 2))
            self.assertTrue(os.path.islink(link))
            self.assertEqual(show(Image(2, 1, png.read(real).rgba)), ["kk"])
            self.assertEqual(bak, os.path.join(os.path.realpath(d), ".real.png.bak"))

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root can write anywhere")
    def test_batch_reports_files_it_could_not_save(self):
        with tempfile.TemporaryDirectory() as d:
            sub = os.path.join(d, "ro")
            os.mkdir(sub)
            a = write_png(sub, "a.png", grid(["nn"]))
            os.chmod(sub, 0o555)
            try:
                res = batch.replace_colour([a], NAVY, K, write=True)
            finally:
                os.chmod(sub, 0o755)
            self.assertTrue(res[0].error.startswith("not saved"))
            self.assertEqual(show(Image(2, 1, png.read(a).rgba)), ["nn"])


class Colours(unittest.TestCase):
    def test_count_colour_matches_what_replace_changes(self):
        img = Image(3, 1, bytes([255, 255, 255, 0, 9, 9, 9, 0, 255, 0, 0, 255]))  # transparent, not (0, 0, 0, 0)
        n = ops.count_colour(img, CLEAR)
        self.assertEqual(n, 2)
        self.assertEqual(n, len(ops.replace_colour(img.copy(), CLEAR, K)[0]))


class PngLimits(unittest.TestCase):
    def test_a_tiny_file_claiming_a_huge_image_is_refused_at_once(self):
        def chunk(t, b):
            return struct.pack(">I", len(b)) + t + b + struct.pack(">I", zlib.crc32(t + b))
        w = h = 8192
        raw = (b"\x00" + b"\0" * (w // 8)) * h
        data = (png.SIGNATURE + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 1, 3, 0, 0, 0))
                + chunk(b"PLTE", b"\0\0\0") + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
        with self.assertRaises(png.PngError) as cm:
            png.decode(data)
        self.assertIn("too large", str(cm.exception))


class Strokes(unittest.TestCase):
    def test_a_stroke_off_the_image_paints_nothing_there_and_no_edge(self):
        doc = Document(Image(8, 8))
        doc.begin_stroke(K)
        for p in [(3, 3), (5, 3), (9, 3), (12, 3), (12, 6)]:  # right, out past the edge, then down outside
            doc.stroke_to(p)
        doc.end_stroke()
        self.assertEqual(sorted(doc.net()), [(x, 3) for x in range(3, 8)])
        self.assertEqual(doc.last_paint, (7, 3))  # a Shift-click line continues from the last point on the image


if __name__ == "__main__":
    unittest.main()
