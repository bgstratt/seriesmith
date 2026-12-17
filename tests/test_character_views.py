"""
A character's `views` (docs/CHARACTER_VIEWS.md): separate pictures, full length, waist up,
close-up and from behind, the shot's framing choosing between them.
"""
from __future__ import annotations

import copy
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "comfy_nodes"))

import shotplan  # noqa: E402

from seriesmith import targets as TG  # noqa: E402
from seriesmith.core.series_config import series_config_from, variant_of  # noqa: E402
from seriesmith.core.story import ScriptError, parse_story  # noqa: E402
from seriesmith.targets.video.minimax_h3_ref2va import compile as H3  # noqa: E402

ADA = {v: f"refs/ada/ada_{v}.png" for v in ("full", "medium", "close", "back")}
SERIES = {
    "series": {"id": "s", "title": "S"},
    "style": {"look": "a live-action film"},
    "locations": {"gate": {"description": "a castle gate", "plate": "refs/gate.png"}},
    "subjects": {
        "ada": {"name": "Ada", "design": "a girl", "sheet": "refs/ada/ada_sheet_4panel.png",
                "views": ADA},
        "ada_wet": {"of": "ada", "name": "Ada", "design": "a wet girl"},
        "bo": {"name": "Bo", "design": "a boy", "sheet": "refs/bo/bo_sheet_4panel.png"},
        "cy": {"name": "Cy", "design": "a man", "sheet": "refs/cy/cy_sheet_4panel.png",
               "views": {"close": "refs/cy/cy_close.png"}},
        "di": {"name": "Di", "design": "a woman", "views": {"full": "refs/di/di_full.png"}},
    },
}


def config(**subjects):
    cfg = copy.deepcopy(SERIES)
    cfg["subjects"].update(subjects)
    return series_config_from(cfg)


def story(shots, cfg=None):
    cfg = cfg or config()
    ids = set(cfg["subjects"])
    return parse_story("= ep01  T\n\n# sq01  gate\n\n" + shots, ids, ids, variants=variant_of(cfg))


def build(shots, cfg=None):
    cfg = cfg or config()
    return H3.compile_episode(TG.load_target(TG.DEFAULT_VIDEO_TARGET), story(shots, cfg), cfg, "final")


def shot(who, size, extra="", sid="sh010"):
    return f"## {sid}\nwho: {who}\nsize: {size}\ndur: 3.04\n{extra}They turn around.\n\n"


def sent(shots, cfg=None):
    return {s: p["view"] for s, p in (build(shots, cfg)[0]["shots"][0].get("pictures") or {}).items()}


class ChoiceTest(unittest.TestCase):
    def test_the_framing_decides_however_many_are_in_it(self):
        for size, view in (("ws", "full"), ("fs", "full"), ("low", "full"), ("ms", "medium"),
                           ("mws", "medium"), ("ots", "medium"), ("mcu", "close"), ("ecu", "close")):
            self.assertEqual(sent(shot("ada", size)), {"ada": view}, size)
            self.assertEqual(sent(shot("ada, bo", size)), {"ada": view}, size)

    def test_the_script_names_one(self):
        self.assertEqual(sent(shot("ada", "ms", "view: back\n")), {"ada": "back"})
        self.assertEqual(sent(shot("ada, di", "ms", "view: ada close\n")), {"ada": "close", "di": "full"})

    def test_what_the_script_may_call_them(self):
        for said, view in (("front", "full"), ("3/4", "full"), ("three-quarter", "full"), ("waist", "medium"),
                           ("face", "close"), ("medium", "medium")):
            self.assertEqual(sent(shot("ada", "ws", f"view: {said}\n")), {"ada": view}, said)

    def test_a_side_view_is_only_sent_when_asked_for(self):
        cfg = config(ada={**SERIES["subjects"]["ada"], "views": {**ADA, "side": "refs/ada/ada_side.png"}})
        self.assertEqual(sent(shot("ada", "ms"), cfg), {"ada": "medium"})
        self.assertEqual(sent(shot("ada", "ms", "view: side\n"), cfg), {"ada": "side"})
        _, report = build(shot("di", "ms", "view: side\n"))
        self.assertTrue(any("no side view" in w for w in report["warnings"]))

    def test_a_view_that_is_missing(self):
        self.assertEqual(sent(shot("cy", "ms")), {"cy": "close"})
        self.assertEqual(sent(shot("cy", "ws")), {})              # the strip has a full length
        self.assertEqual(sent(shot("di", "cu")), {"di": "full"})
        _, report = build(shot("di", "ms", "view: back\n"))
        self.assertTrue(any("no back view" in w for w in report["warnings"]))

    def test_a_strip_alone_is_as_it_was(self):
        e = build(shot("bo", "cu"))[0]["shots"][0]
        self.assertNotIn("pictures", e)
        self.assertEqual((e["panels"], e["panel_view"]), (1, "face"))

    def test_the_prompt_says_what_is_sent(self):
        for size, words in (("ms", "from the waist up"), ("cu", "head-and-shoulders"),
                            ("ws", "three-quarter view of the whole body")):
            self.assertIn(words, str(build(shot("ada", size))[0]["shots"][0]["prompt"]))

    def test_a_multishot_group_sends_the_widest_asked_for(self):
        self.assertEqual(sent(shot("ada", "cu") + shot("ada", "ms", "continuous: multishot\n", "sh020")),
                         {"ada": "medium"})

    def test_panel_mode(self):
        cfg = config()
        st = story(shot("ada", "ms"), cfg)
        t = TG.load_target(TG.DEFAULT_VIDEO_TARGET)
        entry = H3.compile_episode(t, st, cfg, "final")[0]["shots"][0]
        got = {m: (H3.compile_panels(t, st, cfg, "final", entry, m).get("pictures") or {}).get("ada", {}).get("view")
               for m in ("face", "body", "pair", "full")}
        self.assertEqual(got, {"face": "close", "body": "full", "pair": None, "full": None})


class ReadTest(unittest.TestCase):
    def test_the_slots_and_the_loader_read_the_view_whole(self):
        doc, _ = build(shot("ada, bo", "ms"))
        t = TG.load_target(TG.DEFAULT_VIDEO_TARGET)
        paths = [r["path"] for r in H3.ref_slots(t, doc, doc["shots"][0])]
        self.assertEqual(paths, [ADA["medium"], "refs/bo/bo_sheet_4panel.png", "refs/gate.png"])
        cfg = config()
        need = H3.required_refs(t, next(iter(story(shot("ada, bo", "ms"), cfg).shots())), cfg)
        self.assertEqual([r.path for r in need][:2], paths[:2])
        with tempfile.TemporaryDirectory() as d:
            for p in paths:
                os.makedirs(os.path.dirname(os.path.join(d, p)), exist_ok=True)
                with open(os.path.join(d, p), "wb"):
                    pass
            plan = shotplan.plan_shot(doc, 0, "auto", 24.0, "", lambda p: os.path.join(d, p) if p else "")
        ada, bo = plan["refs"][:2]
        self.assertTrue(ada["path"].endswith("ada_medium.png"))
        self.assertEqual((ada["panels"], ada["keep"]), (1, []))
        self.assertEqual((bo["panels"], bo["keep"]), (4, [0]))


class ConfigTest(unittest.TestCase):
    def test_a_variant_never_wears_its_base(self):
        e = config()["subjects"]["ada_wet"]
        self.assertNotIn("views", e)
        self.assertEqual(e["sheet"], "refs/ada/ada_wet_sheet_4panel.png")

    def test_views_stand_in_for_a_sheet(self):
        e = config(di_wet={"of": "di", "name": "Di", "design": "wet", "sheet": "refs/di/strip.png"})["subjects"]
        self.assertEqual((e["di"]["sheet"], e["di"]["sheet_panels"]), ("refs/di/di_full.png", 1))
        self.assertNotIn("sheet_panels", e["di_wet"])              # a strip of its own

    def test_what_is_refused(self):
        for views in ({}, {"sideways": "a.png"}, {"full": ""}, "a.png"):
            with self.assertRaises(ValueError):
                config(x={"name": "X", "design": "x", "views": views})
        with self.assertRaises(ValueError):
            config(x={"kind": "prop", "name": "X", "design": "x", "views": {"full": "a.png"}})
        for line in ("view: sideways\n", "view: nobody back\n"):
            with self.assertRaises(ScriptError):
                story(shot("ada", "ms", line))


if __name__ == "__main__":
    unittest.main()
