# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 N. W. Heard
"""PNG codec: round trip on every real sprite, every filter type, every colour type.

Pillow is used only as an independent reference when it happens to be installed; the app never imports it.
"""
import io
import os
import random
import struct
import unittest
import zlib
from pathlib import Path

from pixelartboard import png

SPRITES = Path(os.environ.get("PAB_SPRITES", "")).expanduser() if os.environ.get("PAB_SPRITES") else None

try:
    from PIL import Image as PILImage
except ImportError:  # dev cross-check only
    PILImage = None


def raw_png(width, height, colour_type, depth, rows, filters, palette=None, trns=None):
    """Hand-build a PNG with the given per-row filter types applied to already-packed rows."""
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[colour_type]
    bpp = max(1, channels * depth // 8)
    out, prev = [], bytes(len(rows[0]))
    for row, f in zip(rows, filters, strict=True):
        left = bytes(bpp) + row[:-bpp]
        ul = bytes(bpp) + prev[:-bpp]
        if f == 0:
            body = row
        elif f == 1:
            body = bytes((r - a) & 255 for r, a in zip(row, left, strict=True))
        elif f == 2:
            body = bytes((r - b) & 255 for r, b in zip(row, prev, strict=True))
        elif f == 3:
            body = bytes((r - ((a + b) >> 1)) & 255 for r, a, b in zip(row, left, prev, strict=True))
        else:
            body = bytes((r - png._paeth(a, b, c)) & 255 for r, a, b, c in zip(row, left, prev, ul, strict=True))
        out.append(bytes([f]) + body)
        prev = row
    data = png.SIGNATURE + png._chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, depth, colour_type, 0, 0, 0))
    if palette:
        data += png._chunk(b"PLTE", palette)
    if trns:
        data += png._chunk(b"tRNS", trns)
    return data + png._chunk(b"IDAT", zlib.compress(b"".join(out))) + png._chunk(b"IEND", b"")


class RealSprites(unittest.TestCase):
    def setUp(self):
        self.files = sorted(SPRITES.rglob("*.png")) if SPRITES and SPRITES.is_dir() else []
        if not self.files:
            self.skipTest("set PAB_SPRITES to a folder of PNGs to round-trip real sprites")

    def test_every_sprite_round_trips_identically(self):
        for f in self.files:
            a = png.read(f)
            b = png.decode(png.encode(a.width, a.height, a.rgba))
            self.assertEqual((a.width, a.height), (b.width, b.height), f)
            self.assertEqual(a.rgba, b.rgba, f)

    @unittest.skipIf(PILImage is None, "Pillow not installed (optional reference)")
    def test_decode_matches_pillow(self):
        for f in self.files:
            a = png.read(f)
            with PILImage.open(f) as im:
                ref = im.convert("RGBA").tobytes()
            self.assertEqual(bytes(a.rgba), ref, f)


class FilterTypes(unittest.TestCase):
    def test_each_filter_type_and_mixed(self):
        rnd = random.Random(7)
        w, h = 9, 6
        rows = [bytes(rnd.randrange(256) for _ in range(w * 4)) for _ in range(h)]
        expected = b"".join(rows)
        for filters in ([0] * h, [1] * h, [2] * h, [3] * h, [4] * h, [0, 1, 2, 3, 4, 2]):
            d = png.decode(raw_png(w, h, 6, 8, rows, filters))
            self.assertEqual(bytes(d.rgba), expected, filters)

    def test_encoder_output_decodes_for_random_images(self):
        rnd = random.Random(3)
        for w, h in ((1, 1), (3, 7), (84, 84)):
            buf = bytes(rnd.randrange(256) for _ in range(w * h * 4))
            self.assertEqual(bytes(png.decode(png.encode(w, h, buf)).rgba), buf)


class ColourTypes(unittest.TestCase):
    def test_rgb(self):
        d = png.decode(raw_png(2, 1, 2, 8, [bytes([1, 2, 3, 250, 251, 252])], [1]))
        self.assertEqual(bytes(d.rgba), bytes([1, 2, 3, 255, 250, 251, 252, 255]))
        self.assertEqual(d.source_format, "8-bit RGB")

    def test_rgb_trns_key(self):
        d = png.decode(raw_png(2, 1, 2, 8, [bytes([9, 9, 9, 1, 2, 3])], [0], trns=struct.pack(">HHH", 9, 9, 9)))
        self.assertEqual(bytes(d.rgba), bytes([9, 9, 9, 0, 1, 2, 3, 255]))

    def test_palette_with_alpha(self):
        pal = bytes([10, 20, 30, 40, 50, 60])
        d = png.decode(raw_png(3, 1, 3, 8, [bytes([0, 1, 0])], [0], palette=pal, trns=bytes([0])))
        self.assertEqual(bytes(d.rgba), bytes([10, 20, 30, 0, 40, 50, 60, 255, 10, 20, 30, 0]))

    def test_palette_4bit_and_1bit(self):
        pal = bytes(range(48))
        d = png.decode(raw_png(3, 1, 3, 4, [bytes([0x1F, 0x20])], [0], palette=pal))
        self.assertEqual(bytes(d.rgba), bytes([3, 4, 5, 255, 45, 46, 47, 255, 6, 7, 8, 255]))
        bw = bytes([0, 0, 0, 255, 255, 255])
        d = png.decode(raw_png(9, 1, 3, 1, [bytes([0b10100000, 0b10000000])], [0], palette=bw))
        self.assertEqual(list(d.rgba[0::4]), [255, 0, 255, 0, 0, 0, 0, 0, 255])

    def test_grey_and_grey_alpha(self):
        d = png.decode(raw_png(2, 1, 0, 8, [bytes([0, 200])], [0]))
        self.assertEqual(bytes(d.rgba), bytes([0, 0, 0, 255, 200, 200, 200, 255]))
        d = png.decode(raw_png(1, 1, 4, 8, [bytes([77, 128])], [0]))
        self.assertEqual(bytes(d.rgba), bytes([77, 77, 77, 128]))
        d = png.decode(raw_png(4, 1, 0, 2, [bytes([0b00011011])], [0]))
        self.assertEqual(list(d.rgba[0::4]), [0, 85, 170, 255])

    @unittest.skipIf(PILImage is None, "Pillow not installed (optional reference)")
    def test_pillow_written_modes(self):
        rnd = random.Random(5)
        base = PILImage.frombytes("RGBA", (13, 11), bytes(rnd.randrange(256) for _ in range(13 * 11 * 4)))
        for mode in ("RGBA", "RGB", "L", "LA", "P", "1"):
            im = base.convert(mode) if mode != "P" else base.convert("RGB").quantize(16)
            if mode == "P":
                im.info["transparency"] = 0
            buf = io.BytesIO()
            im.save(buf, "PNG", **({"transparency": 0} if mode == "P" else {}))
            ref = PILImage.open(io.BytesIO(buf.getvalue())).convert("RGBA").tobytes()
            self.assertEqual(bytes(png.decode(buf.getvalue()).rgba), ref, mode)


class Refusals(unittest.TestCase):
    def test_not_png(self):
        with self.assertRaises(png.PngError):
            png.decode(b"GIF89a....")

    def test_interlaced_and_16bit_refused(self):
        good = png.encode(1, 1, bytes(4))
        ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 1)
        bad = png.SIGNATURE + png._chunk(b"IHDR", ihdr) + good[33:]
        with self.assertRaisesRegex(png.PngError, "interlaced"):
            png.decode(bad)
        ihdr = struct.pack(">IIBBBBB", 1, 1, 16, 6, 0, 0, 0)
        with self.assertRaisesRegex(png.PngError, "16-bit"):
            png.decode(png.SIGNATURE + png._chunk(b"IHDR", ihdr) + good[33:])

    def test_bad_crc(self):
        data = bytearray(png.encode(2, 2, bytes(16)))
        data[30] ^= 0xFF
        with self.assertRaisesRegex(png.PngError, "CRC"):
            png.decode(bytes(data))

    def test_truncated(self):
        data = png.encode(4, 4, bytes(range(64)))
        with self.assertRaises(png.PngError):
            png.decode(data[:-20])


if __name__ == "__main__":
    unittest.main()
