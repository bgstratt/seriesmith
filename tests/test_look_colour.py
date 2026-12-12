"""A prop's picture takes the look without its palette (prose.look_without_colour):
the colours are the prop's own, from its design (docs/AUTHORING.md, Writing the look line)."""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from seriesmith.targets.image import ideogram_caption as IG  # noqa: E402
from seriesmith.targets.image.krea2 import prompt as KP  # noqa: E402
from seriesmith.targets.prose import look_without_colour  # noqa: E402

JEWEL = ("a bright live-action fantasy adventure film shot on large-format digital cinema "
         "cameras with crisp spherical lenses: high-definition clarity and fine detail, rich "
         "saturated jewel-toned color with deep greens, sky blues, heraldic reds and burnished "
         "golds, natural motivated light with soft contrast and luminous highlights, gentle "
         "depth of field and a clean image with very fine grain.")


class LookWithoutColour(unittest.TestCase):
    def test_the_palette_goes_the_rest_stays(self):
        self.assertEqual(
            look_without_colour(JEWEL),
            "a bright live-action fantasy adventure film shot on large-format digital cinema "
            "cameras with crisp spherical lenses: high-definition clarity and fine detail, "
            "natural motivated light with soft contrast and luminous highlights, gentle depth "
            "of field and a clean image with very fine grain")

    def test_a_grade_and_named_hues_go(self):
        self.assertEqual(
            look_without_colour("a live-action war film shot handheld on 16mm: a bleach-bypass "
                                "grade, desaturated and silvery with high contrast, heavy grain"),
            "a live-action war film shot handheld on 16mm: silvery with high contrast, heavy grain")
        self.assertEqual(
            look_without_colour("a neo-noir shot on 35mm: wet streets of magenta and cyan neon, "
                                "deep black shadows, fine film grain"),
            "a neo-noir shot on 35mm: deep black shadows, fine film grain")

    def test_a_lone_word_goes_with_its_dropped_clause(self):
        self.assertEqual(look_without_colour("crisp focus, crisp highlights and controlled, teal tones"),
                         "crisp focus, crisp highlights")

    def test_the_medium_and_how_a_drawn_look_is_drawn_stay(self):
        for look in ("a black-and-white film noir shot on 35mm: hard low-key light, fine silver grain",
                     "a 2D cartoon with clean black line art, flat solid colors, and cel-shaded artwork",
                     "a watercolor illustration: soft washes of color on textured paper, loose ink outlines",
                     "a sepia-toned silent film, flickering light"):
            self.assertEqual(look_without_colour(look), look)

    def test_a_look_that_is_all_palette_is_kept_whole(self):
        self.assertEqual(look_without_colour("saturated jewel tones."), "saturated jewel tones")

    def test_every_subject_picture_leaves_the_palette_out(self):
        for p in (KP.object_prompt("a white shield", JEWEL), IG.object_prompt("a white shield", JEWEL),
                  KP.view_prompt("01_threequarter", "a tall woman", JEWEL, 1024, 1024),
                  IG.view_prompt("01_threequarter", "a tall woman", JEWEL, 1024, 1024),
                  KP.sheet_prompt("a tall woman", JEWEL),
                  KP.group_prompt("four farmers", JEWEL, 4), IG.group_prompt("four farmers", JEWEL, 4)):
            self.assertNotIn("jewel", p)
            self.assertNotIn("heraldic reds", p)
            self.assertIn("spherical lenses", p)
        # a place keeps the whole look: it is the show's colour
        self.assertIn("heraldic reds", KP.plate_prompt(JEWEL, "a hall"))


if __name__ == "__main__":
    unittest.main()
