"""
An animal (`animal: true` on a character): cast, pictured and voiced as a character, never
counted among the people in frame nor kept as a face and clothes. Counted as a person, a
knight's warhorse had H3 add two men to a one-man shot (The First Oath ep02 sh3390).
"""
from __future__ import annotations

import copy
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from seriesmith.core.series_config import (is_animal, is_person, members_are,  # noqa: E402
                                           series_config_from)
from seriesmith.targets.image.common import reference_intro  # noqa: E402
from seriesmith.targets.video.minimax_h3_ref2va.prompt import build_prompt  # noqa: E402

SERIES = {
    "series": {"id": "s", "title": "S"},
    "style": {"look": "a live-action film"},
    "locations": {"gate": {"description": "a castle gate"}},
    "subjects": {
        "percival": {"name": "Percival", "design": "a boy in red armor"},
        "warhorse": {"name": "the warhorse", "design": "a chestnut warhorse", "animal": True,
                     "sheet": "refs/warhorse/warhorse_sheet_4panel.png"},
        "warhorse_mud": {"of": "warhorse", "name": "the warhorse", "design": "a muddy chestnut warhorse"},
        "foals": {"name": "the foals", "design": "three foals", "members": 3, "animal": True},
        "colts": {"name": "the colts", "design": "two colts", "members": 2, "animal": True,
                  "members_are": "colts"},
        "kettle": {"kind": "prop", "name": "the kettle", "design": "a kettle"},
    },
}


def book():
    return series_config_from(copy.deepcopy(SERIES))


def prompt(subjects, extras=""):
    shot = {"_subjects": list(subjects), "_policy": "generate", "_audio_ref": False,
            "_retention": "", "dialogue": [], "action": "In the saddle, Percival looks up.",
            "size": "medium", "camera": "", "sound": "", "music": "", "extras": extras,
            "text": "", "plate": "gate"}
    return build_prompt(shot, {"location_key": "gate"}, book(), panels=1)


class ConfigTest(unittest.TestCase):
    def test_an_animal_is_a_character_and_no_person(self):
        b = book()["subjects"]
        self.assertTrue(is_animal(b["warhorse"]))
        self.assertFalse(is_person(b["warhorse"]))
        self.assertTrue(is_person(b["percival"]))
        self.assertFalse(is_person(b["kettle"]))

    def test_a_variant_stays_an_animal(self):
        self.assertTrue(is_animal(book()["subjects"]["warhorse_mud"]))

    def test_a_group_of_animals_is_called_animals_unless_named(self):
        b = book()["subjects"]
        self.assertEqual(members_are(b["foals"]), "animals")
        self.assertEqual(members_are(b["colts"]), "colts")

    def test_only_a_character_and_only_a_bool(self):
        for bad, said in (({"kind": "prop", "animal": True}, "is a prop"), ({"animal": "yes"}, "true or false")):
            cfg = copy.deepcopy(SERIES)
            cfg["subjects"]["warhorse"].update(bad)
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, said):
                series_config_from(cfg)


class H3Test(unittest.TestCase):
    def test_the_rider_is_the_one_person_and_the_horse_one_animal(self):
        defs = prompt(["percival", "warhorse"])[0]
        self.assertIn("Exactly one character appears in this shot: <Subject 1>.", defs)
        self.assertIn("Exactly one animal appears in this shot: <Subject 2>.", defs)
        self.assertNotIn("face and clothes", defs)
        horse = next(ln for ln in defs.split("\n") if ln.startswith("<Subject 2>"))
        self.assertIn("ONE animal", horse)
        self.assertNotIn("character", horse)

    def test_retention_keeps_its_coat_not_a_face(self):
        ret = prompt(["percival", "warhorse"])[2]
        horse = next(ln for ln in ret.split("\n") if ln.startswith("<Subject 2>"))
        self.assertIn("coat, markings", horse)
        self.assertNotIn("facial identity", horse)
        self.assertNotIn("wardrobe", horse)

    def test_a_herd_is_counted_as_its_members_apart_from_the_people(self):
        defs = prompt(["percival", "foals"])[0]
        self.assertIn("Exactly one character appears in this shot: <Subject 1>.", defs)
        self.assertIn("Exactly three animals appear in this shot: the three animals of <Subject 2>.", defs)
        ret = prompt(["foals"])[2]
        self.assertIn("each of the three animals keeps the coat", ret)

    def test_animals_alone_make_no_count_of_people(self):
        defs = prompt(["warhorse", "colts"])[0]
        self.assertNotIn("character", defs.split("\n")[-1])
        self.assertIn("Exactly three animals appear in this shot: <Subject 1> and the two colts "
                      "of <Subject 2>. Each appears exactly once.", defs)

    def test_extras_with_a_rider(self):
        defs = prompt(["percival", "warhorse"], extras="grooms by the wall")[0]
        self.assertIn("<Subject 1> appears exactly once in this shot. The other people", defs)
        self.assertIn("Exactly one animal appears", defs)


class KeyframeTest(unittest.TestCase):
    def test_an_animal_keeps_markings(self):
        got = reference_intro([{"role": "subject", "name": "the warhorse", "kind": "character",
                                "animal": True}])
        self.assertIn("draw this animal", got)
        self.assertIn("markings, build and colours", got)
        self.assertNotIn("clothes", got)

    def test_a_herd_keeps_markings(self):
        got = reference_intro([{"role": "subject", "name": "the foals", "kind": "character",
                                "animal": True, "members": 3, "members_are": "foals"}])
        self.assertIn("a group of 3 different foals", got)
        self.assertNotIn("clothes", got)


class CountCheckTest(unittest.TestCase):
    def setUp(self):
        import json
        self.tmp = tempfile.mkdtemp(prefix="animals-")
        self.ep = os.path.join(self.tmp, "t01")
        os.makedirs(self.ep)
        with open(os.path.join(self.ep, "series.json"), "w", encoding="utf-8") as fh:
            json.dump(SERIES, fh)
        with open(os.path.join(self.ep, "t01.md"), "w", encoding="utf-8") as fh:
            fh.write("= t01  T\n\n# sq01  gate\n\n## sh010\nwho: percival, warhorse, foals\nsize: ws\n"
                     "dur: 3\nPercival rides in with the foals.\n")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_animals_are_no_people(self):
        from seriesmith import countcheck as CC
        self.assertEqual(CC.expected(self.ep, "sh010"), (1, ""))


if __name__ == "__main__":
    unittest.main()
