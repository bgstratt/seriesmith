"""
The empty sides cut off a character's picture (helpers/figtrim.py, docs/CHARACTER_VIEWS.md).
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PIL import Image, ImageDraw  # noqa: E402

from seriesmith.helpers import figtrim  # noqa: E402

WALL = (196, 190, 178)


class FigTrimTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.src, self.out = (os.path.join(tmp.name, n) for n in ("in.png", "out.png"))

    def trim(self, im):
        im.save(self.src)
        res = figtrim.trim(self.src, self.out)
        with Image.open(self.out) as z:
            self.assertEqual(list(z.size), res["size"])
        return res

    def figure(self, *boxes, wall=WALL):
        im = Image.new("RGB", (1024, 1024), wall)
        for box, colour in boxes:
            ImageDraw.Draw(im).rectangle(box, fill=colour)
        return im

    def test_the_sides_go_and_nothing_else(self):
        res = self.trim(self.figure(((400, 60, 620, 980), (90, 40, 30))))
        self.assertTrue(res["trimmed"])
        self.assertEqual(res["size"][1], 1024)                     # never the top or the bottom
        self.assertTrue(340 < res["box"][0] < 400 and 620 < res["box"][1] < 680, res)

    def test_a_sword_is_part_of_the_figure(self):
        res = self.trim(self.figure(((400, 60, 620, 980), (90, 40, 30)),
                                    ((620, 500, 800, 516), (60, 60, 64))))
        self.assertGreaterEqual(res["box"][1], 800)

    def test_a_soft_shadow_is_not(self):
        im = self.figure()
        for i in range(200):                                       # fades away on the floor
            ImageDraw.Draw(im).line((620 + i, 960, 620 + i, 990),
                                    fill=tuple(c - 30 + round(30 * i / 200) for c in WALL))
        ImageDraw.Draw(im).rectangle((400, 60, 620, 980), fill=(90, 40, 30))
        self.assertLess(self.trim(im)["box"][1], 700)

    def test_left_whole(self):
        wide = self.figure(((30, 200, 1000, 980), (90, 40, 30)))
        split = self.figure()
        ImageDraw.Draw(split).rectangle((512, 0, 1023, 1023), fill=(40, 90, 160))
        for name, im in (("fills it", wide), ("empty", self.figure()), ("no plain wall", split)):
            with self.subTest(name):
                res = self.trim(im)
                self.assertEqual((res["trimmed"], res["size"]), (False, [1024, 1024]))


if __name__ == "__main__":
    unittest.main()
