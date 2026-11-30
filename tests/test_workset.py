# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
import os
import tempfile
import unittest

from pixelartboard import workset
from pixelartboard.workset import WorkingSet


def touch(*parts):
    p = os.path.join(*parts)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "wb").close()
    return p


class WorkingSets(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        self.a = touch(self.d, "walk", "frame_1.png")
        self.b = touch(self.d, "walk", "frame_2.png")
        self.c = touch(self.d, "walk", "frame_10.png")
        touch(self.d, "walk", ".frame_1.png.bak")
        touch(self.d, "walk", "notes.txt")
        self.s = touch(self.d, "slash", "south.png")

    def tearDown(self):
        self.tmp.cleanup()

    def test_folder_with_pngs_lists_only_them_in_natural_order(self):
        ws = WorkingSet.folder(os.path.join(self.d, "walk"))
        self.assertEqual([os.path.basename(p) for p in ws.paths], ["frame_1.png", "frame_2.png", "frame_10.png"])

    def test_folder_without_pngs_walks_below(self):
        ws = WorkingSet.folder(self.d)
        self.assertEqual([os.path.relpath(p, self.d) for p in ws.paths],
                         ["slash/south.png", "walk/frame_1.png", "walk/frame_2.png", "walk/frame_10.png"])
        self.assertEqual(ws.label(self.a), "walk/frame_1.png  2/4")

    def test_files_keep_the_chosen_order_and_wrap(self):
        ws = WorkingSet.files([self.c, self.a, self.c])
        self.assertEqual(ws.paths, [self.c, self.a])
        self.assertEqual(ws.step(self.a, 1), self.c)
        self.assertEqual(ws.step(self.c, -1), self.a)
        self.assertEqual(ws.position(self.a), (2, 2))
        self.assertEqual(ws.label(self.a), "frame_1.png  2/2")

    def test_single_image_means_its_folder(self):
        ws = WorkingSet.of_image(self.b)
        self.assertEqual(ws.step(self.b, 1), self.c)
        self.assertIsNone(WorkingSet.of_image(self.s).step(self.s, 1))  # alone in its folder

    def test_recent_round_trip_dedupes_and_survives_deletion(self):
        recent = []
        for ws, cur in ((WorkingSet.folder(os.path.join(self.d, "walk")), self.b),
                        (WorkingSet.files([self.a, self.s]), self.s),
                        (WorkingSet.folder(os.path.join(self.d, "walk")), self.c)):
            recent = workset.add_recent(recent, ws.to_recent(cur))
        self.assertEqual(len(recent), 2)
        self.assertEqual(workset.recent_label(recent[0]), "walk/")
        ws, cur = workset.from_recent(recent[0])
        self.assertEqual((ws.kind, cur), ("folder", self.c))
        os.unlink(self.a)
        ws, cur = workset.from_recent(recent[1])
        self.assertEqual(ws.paths, [self.s])
        os.unlink(self.s)
        self.assertEqual(workset.from_recent(recent[1]), (None, None))

    def test_from_args(self):
        ws, first, bad = workset.from_args([os.path.join(self.d, "walk")])
        self.assertEqual((ws.kind, first, bad), ("folder", self.a, []))
        ws, first, bad = workset.from_args([self.b, self.s, "/nope.png"])
        self.assertEqual((ws.kind, first, bad), ("files", self.b, ["/nope.png"]))
        ws, first, bad = workset.from_args([self.d, self.a])
        self.assertEqual(ws.kind, "image")
        self.assertIn("can only be opened on its own", bad[0])
        empty = os.path.join(self.d, "empty")
        os.mkdir(empty)
        self.assertEqual(workset.from_args([empty])[:2], (None, None))


if __name__ == "__main__":
    unittest.main()


class BigFolders(unittest.TestCase):
    def test_walk_skips_build_output_and_stops_at_the_limit(self):
        with tempfile.TemporaryDirectory() as d:
            touch(d, "app", "src", "art", "a.png")
            touch(d, "app", "build", "intermediates", "res", "b.png")  # generated: skipped
            touch(d, "node_modules", "pkg", "c.png")
            touch(d, ".gradle", "d.png")
            ws = WorkingSet.folder(d)
            self.assertEqual([os.path.basename(p) for p in ws.paths], ["a.png"])
            self.assertFalse(ws.truncated)
            for i in range(12):
                touch(d, "more", f"f{i}.png")
            ws = WorkingSet.folder(d, limit=5)
            self.assertEqual(len(ws), 5)
            self.assertTrue(ws.truncated)

    def test_unreadable_folder_gives_an_empty_set(self):
        self.assertEqual(WorkingSet.folder("/nonexistent/pixelartboard-test").paths, [])
