"""
Ideogram 4.6 dev (docs/IDEOGRAM.md): the `ideogram_json` writer's captions (each shape's keys in
the order Ideogram's caption schema wants, every reference named by its number), the writer
reached through a target's prompt profile, and the target's graph (references, and the
Snapback kept for a free edit and a relight only).
"""
from __future__ import annotations

import json
import os
import random
import sys
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

from seriesmith import jobs as J  # noqa: E402
from seriesmith import refs as R  # noqa: E402
from seriesmith import targets as TG  # noqa: E402
from seriesmith.core import ir  # noqa: E402
from seriesmith.targets import prompt_template as TP  # noqa: E402
from seriesmith.targets.image import common as IC  # noqa: E402
from seriesmith.targets.image import ideogram_caption as IG  # noqa: E402
from seriesmith.targets.image.krea2 import prompt as KP  # noqa: E402
from test_phase85 import OBJECT_INFO, Episode  # noqa: E402

TEXT_TO_IMAGE = ["high_level_description", "compositional_deconstruction"]
INSTRUCTION = ["high_level_instruction", "content_change_instructions", "content_that_stay_the_same",
               "style_change_instructions", "style_that_stay_the_same"]
CFG = {"subjects": {"ada": {"name": "Ada", "design": "a tall woman in a red coat"},
                    "kettle": {"name": "the kettle", "kind": "prop", "design": "a dented copper kettle"},
                    "ben": {"name": "Ben", "design": "a short man in a green jumper"}},
       "locations": {"kitchen": {"description": "a cramped kitchen, a stove, a sink and a window"}},
       "style": {"look": "flat vector illustration"}}


def text_to_image(test, text: str) -> dict:
    c = json.loads(text)
    test.assertEqual(list(c), TEXT_TO_IMAGE)
    cd = c["compositional_deconstruction"]
    test.assertEqual(list(cd), ["background", "elements"])
    test.assertTrue(cd["background"])
    for e in cd["elements"]:
        test.assertEqual(list(e), ["type", "desc"])
        test.assertEqual(e["type"], "obj")
    return c


def instruction(test, text: str) -> dict:
    c = json.loads(text)
    test.assertEqual(list(c), ["instruction_caption"])
    ic = c["instruction_caption"]
    test.assertEqual(list(ic), INSTRUCTION)
    for k in INSTRUCTION[1:]:
        for e in ic[k]:
            test.assertEqual(list(e), ["type", "desc"])
            test.assertTrue(e["desc"])
    return ic


class Captions(unittest.TestCase):
    def shot(self, **kw):
        base = dict(id="sh010", size="medium", action="Ada lifts the kettle. She pours.",
                    cast=["ada"], props=["kettle"], dialogue=[ir.Line(speaker="ada", line="Tea?")])
        return ir.Shot(**{**base, **kw})

    seq = types.SimpleNamespace(location="kitchen")

    def test_compact_and_not_escaped(self):
        text = IG.plate_prompt("a café's look", "a café")
        self.assertNotIn(": ", text)
        self.assertIn("café", text)                       # ensure_ascii=False, as Ideogram writes

    def test_series_refs_are_text_to_image(self):
        for text in (IG.plate_prompt("flat vector", "a cramped kitchen"),
                     IG.object_prompt("a dented copper kettle", "flat vector"),
                     IG.group_prompt("three nurses in blue", "flat vector", 3),
                     *(IG.view_prompt(v, "a tall woman in boots", "flat vector", 1024, 1024)
                       for v in KP.VIEW_TAGS)):
            text_to_image(self, text)
        plate = text_to_image(self, IG.plate_prompt("flat vector", "a cramped kitchen"))
        self.assertEqual(plate["compositional_deconstruction"]["elements"], [])
        # the close-up view is told the design without footwear, as the prose one is
        face = text_to_image(self, IG.view_prompt("04_face", "a tall woman in a coat and boots",
                                                  "flat vector", 1024, 1024))
        self.assertNotIn("boots", json.dumps(face))

    def test_edits_are_instruction_captions(self):
        ref = [{"role": "plate", "name": "kitchen"}]
        relit = instruction(self, IG.relight_prompt("dusk, the lamps on", ref))
        self.assertEqual([e["type"] for e in relit["style_change_instructions"]], ["style_transfer"])
        self.assertIn("image 1", relit["high_level_instruction"])
        crop = instruction(self, IG.crop_prompt("Show the left part of this place 2 times closer", ref))
        self.assertEqual([e["type"] for e in crop["content_change_instructions"]], ["perspective_shift"])
        angle = instruction(self, IG.angle_prompt("flat vector", "from the doorway", "kitchen",
                                                  "a cramped kitchen"))
        self.assertEqual([e["type"] for e in angle["content_change_instructions"]], ["perspective_shift"])
        view = instruction(self, IG.view_edit_prompt("03_back", "in a yellow raincoat", "flat vector",
                                                     1024, 1024, base_name="Ada"))
        self.assertIn("face is NOT visible", view["content_change_instructions"][0]["desc"])
        free = instruction(self, IG.edit_prompt("make it snow", [{"name": "a"}, {"name": "Ben"}]))
        self.assertEqual([e["type"] for e in free["content_change_instructions"]],
                         ["general_edits", "general_edits"])
        self.assertIn("Ben from image 2", free["content_change_instructions"][1]["desc"])
        with self.assertRaises(ValueError):
            IG.edit_prompt("  ", [{"name": "a"}])

    def test_keyframe_without_references(self):
        c = text_to_image(self, IG.keyframe_prompt(self.shot(extras="two waiters"), self.seq, CFG, "first"))
        descs = [e["desc"] for e in c["compositional_deconstruction"]["elements"]]
        self.assertEqual(descs, ["Ada: a tall woman in a red coat.", "The kettle: a dented copper kettle.",
                                 "Two waiters, unnamed background figures."])
        # a medium shot names its place by the first clause: the inventory is a wide's
        self.assertEqual(c["compositional_deconstruction"]["background"], "A cramped kitchen.")
        high = c["high_level_description"]
        self.assertIn("The first frame of a medium shot of a cramped kitchen", high)
        self.assertIn("Ada lifts the kettle", high)
        self.assertIn("Ada is about to speak", high)
        self.assertNotIn("image 1", json.dumps(c))
        wide = text_to_image(self, IG.keyframe_prompt(self.shot(size="wide"), self.seq, CFG, "last"))
        self.assertIn("a stove, a sink", wide["compositional_deconstruction"]["background"])

    def test_keyframe_with_references(self):
        refs = [{"role": "subject", "subject": "ada", "name": "Ada", "kind": "character"},
                {"role": "plate", "location": "kitchen", "name": "kitchen", "kind": "plate"}]
        ic = instruction(self, IG.keyframe_prompt(self.shot(cast=["ada", "ben"]), self.seq, CFG,
                                                  "first", refs))
        change = ic["content_change_instructions"]
        self.assertEqual([e["type"] for e in change],
                         ["character_reference:character_move", "perspective_shift",
                          "character_add", "object_add", "general_edits"])
        self.assertTrue(change[0]["desc"].startswith("Ada from image 1"))
        self.assertIn("from image 2", change[1]["desc"])
        self.assertEqual(change[2]["desc"], "Ben: a short man in a green jumper.")   # no picture of him
        self.assertIn("Ada from image 1", ic["high_level_instruction"])
        self.assertEqual([e["type"] for e in ic["style_that_stay_the_same"]], ["style_reference"])


class Profile(unittest.TestCase):
    def test_the_writer_is_reached_through_the_profile(self):
        ideogram = TG.load_target("ideogram_46", "image")
        self.assertEqual(TP.writer_of(ideogram), IG.WRITER)
        self.assertEqual(TP.request_template(ideogram, "image"), "{prompt}")
        self.assertIs(IC.prompt_fn(ideogram, "plate_prompt", KP.plate_prompt), IG.plate_prompt)
        self.assertIs(IC.prompt_fn(ideogram, "sheet_prompt", KP.sheet_prompt), KP.sheet_prompt)
        klein = TG.load_target("flux3_klein", "image")
        self.assertIs(IC.prompt_fn(klein, "plate_prompt", KP.plate_prompt), KP.plate_prompt)
        self.assertIs(IC.prompt_fn(None, "plate_prompt", KP.plate_prompt), KP.plate_prompt)

    def test_every_picture_writer_a_profile_names_is_known(self):
        prose = {"prose", "prose_silent"}
        for name, p in TP.profiles().items():
            w = p.get("writer")
            if w:
                self.assertIn(w, prose | set(IC.WRITERS), name)


class Graph(Episode):
    def job(self, ref="location:kitchen"):
        (job,) = R.plan_generate(self.s, R.GenRequest(ref, target="ideogram_46"), rng=random.Random(1))
        return job

    def graph(self, job, references):
        job.inputs = {"references": references}
        t = TG.load_target("ideogram_46", "image")
        g = R.image_graph(J.load_graph(t.binding.workflow), job, None)
        self.assertEqual(J.check_graph(g, OBJECT_INFO), [])
        return g

    def classes(self, g) -> list[str]:
        return sorted(v["class_type"] for v in g.values())

    def test_a_plate_is_a_caption_and_text_to_image(self):
        job = self.job()
        text_to_image(self, job.prompt)
        g = self.graph(job, [])
        for gone in ("LoadImage", "ReferenceMultiLatent", "Ideogram46Snapback"):
            self.assertNotIn(gone, self.classes(g))
        guider = next(v for v in g.values() if v["class_type"] == "BasicGuider")["inputs"]
        self.assertEqual(g[guider["conditioning"][0]]["class_type"], "CLIPTextEncode")
        # the size reaches the latent and the schedule, whose sigmas depend on it
        sched = next(v for v in g.values() if v["class_type"] == "Ideogram4Scheduler")["inputs"]
        latent = next(v for v in g.values() if v["class_type"] == "EmptyFlux2LatentImage")["inputs"]
        self.assertEqual((sched["width"], sched["height"]), (latent["width"], latent["height"]))
        self.assertEqual((sched["steps"], sched["mu"], sched["std"], sched["alpha"]), (12, 1.25, 2.25, 0.25))
        save = next(v for v in g.values() if v["class_type"] == "H3SaveRefTake")["inputs"]
        self.assertEqual(g[save["images"][0]]["class_type"], "VAEDecode")

    def test_references_without_snapback(self):
        g = self.graph(self.job(), ["h3pipe/a.png", "h3pipe/b.png"])
        (refs,) = [v["inputs"] for v in g.values() if v["class_type"] == "ReferenceMultiLatent"]
        self.assertEqual([g[refs[k][0]]["inputs"]["image"] for k in ("images.image0", "images.image1")],
                         ["h3pipe/a.png", "h3pipe/b.png"])
        self.assertNotIn("Ideogram46Snapback", self.classes(g))

    def test_the_built_prompt_is_the_targets(self):
        # the Refs tab diffs, reverts and checks an override against the prompt the render
        # builds: Ideogram's caption, not the prose a target-less build words
        ov = {"refs": {"location:kitchen": {"target": "ideogram_46"}}}
        ref = R.find_ref(self.s, "location:kitchen")
        base = R.target_built_prompt(self.s, ref, None, ov)
        text_to_image(self, base)
        self.assertEqual(base, self.job().base_prompt)
        self.assertNotEqual(base, R.built_prompt(self.s, ref))
        R.set_ref_override(ov, ref, None, {"prompt": base + " "}, R.prompt_hash(base))
        self.assertFalse(R.override_view(self.s, ref, None, ov)["stale"])
        self.assertEqual(R.ref_json(self.s, ref, ov_data=ov, picks={})["built_prompt"], base)

    def test_snapback_on_a_free_edit_and_a_relight(self):
        job = self.job()
        job.edit = {"take": None}
        g = self.graph(job, ["h3pipe/a.png"])
        (snap,) = [v["inputs"] for v in g.values() if v["class_type"] == "Ideogram46Snapback"]
        self.assertEqual(g[snap["reference"][0]]["inputs"]["image"], "h3pipe/a.png")
        save = next(v for v in g.values() if v["class_type"] == "H3SaveRefTake")["inputs"]
        self.assertEqual(g[save["images"][0]]["class_type"], "Ideogram46Snapback")
        job = self.job()
        job.ref = types.SimpleNamespace(kind="location", entry={"relight": "dusk"})
        self.assertIn("Ideogram46Snapback", self.classes(self.graph(job, ["h3pipe/a.png"])))
