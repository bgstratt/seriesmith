"""
Phase 7: the targets package (targets/), render profiles, and the H3 target's
per-shot interface. The byte-for-byte proof is elsewhere (test_golden,
test_graph_snapshot); this covers what those can't see.
"""
from __future__ import annotations

import json
import os
import random
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
from seriesmith import build as BLD  # noqa: E402
from seriesmith import jobs as J  # noqa: E402
from seriesmith import api as A  # noqa: E402
from seriesmith import refs as R  # noqa: E402
from seriesmith import takes as T  # noqa: E402
from seriesmith import targets as TG  # noqa: E402
from seriesmith.core.series_config import (character_ids, load_series_config,  # noqa: E402
                                  series_info, subject_ids, variant_of)
from seriesmith.core.story import parse_story  # noqa: E402
from test_api import ApiTest  # noqa: E402
from test_render import FIXTURE, build_episode  # noqa: E402

H3 = "minimax_h3_ref2va"
# the Comfy Router video models tools/make_router_targets.py writes
sys.path.insert(0, os.path.join(ROOT, "tools"))
from make_router_targets import IMAGE_MODELS as _ROUTER_IMAGE, MODELS as _ROUTER  # noqa: E402
# Krea 2 (Router) was a built-in before the generator made it
ROUTER = {m[1] for m in _ROUTER} | ({m[1] for m in _ROUTER_IMAGE} - {"krea_2_router"})


def kitchen_sink():
    series_cfg = load_series_config(os.path.join(FIXTURE, "series.json"))
    with open(os.path.join(FIXTURE, "script.md"), encoding="utf-8") as fh:
        story = parse_story(fh.read(), subject_ids(series_cfg), character_ids(series_cfg),
                            series_info(series_cfg), variant_of(series_cfg))
    return series_cfg, story


class LoadingTest(unittest.TestCase):
    def test_list_and_load(self):
        ids = {(t.kind, t.id) for t in TG.list_targets()}
        self.assertEqual(ids - {(k, r) for r in ROUTER for k in ("video", "image")}, {("video", H3), ("video", "hold"), ("video", "h3_hybrid"), ("video", "h3_singularity"), ("video", "h3_singularity_fl2va"), ("video", "fasth3_fl2va"), ("video", "ltx2"), ("video", "ltx2_ingredients"), ("video", "ltx2_msr"),
                               ("video", "minimax_h3_fl2va"), ("video", "pika_h3_flex"), ("video", "pika_h3_flex_fl2va"), ("video", "wan22_i2v"),
                               ("video", "seedance_2_5"),
                               ("video", "wan22_ti2v"), ("video", "wan22_vace"), ("image", "krea2"),
                               ("music", "stable_audio3"), ("music", "ace_step15"), ("music", "yue2"), ("music", "ace_music_flash"), ("music", "minimax_music3"), ("music", "minimax_music3_cloud"), ("music", "suno_chirp_v6"), ("music", "elevenlabs_music"), ("music", "mrt2"), ("music", "pika_music"),
                               ("ambience", "mmaudio_ambience"), ("ambience", "sa3_sfx_ambience"),
                               ("foley", "h3_foley"), ("foley", "ltx23_foley"), ("foley", "hunyuan_xl_foley"),
                               ("image", "z_image_turbo"), ("image", "flux2_klein"),
                               ("image", "flux2_klein_edit"), ("image", "flux_kontext"),
                               ("image", "flux3_klein"), ("image", "flux3_klein_turbo"),
                               ("image", "minimax_h3_image"),
                               ("image", "minimax_h3_still"), ("image", "qwen_image_21"),
                               ("image", "qwen_rapid_aio"), ("image", "klein_erp_360"),
                               ("image", "moss_image_sft"), ("image", "moss_image_base"), ("image", "krea2_raw"),
                               ("image", "krea_2_router"),
                               ("video", "fasth3_omni"), ("image", "fasth3_omni_still"),
                               ("image", "fibo2_dev"), ("image", "fibo2_edit_turbo"),
                               ("image", "hidream_o1"), ("image", "hidream_o1_dev"),
                               ("image", "ideogram_46"),
                               ("audio", "ltx2_voice"), ("audio", "drama3"), ("audio", "qwen3_tts"),
                               ("audio", "moss_tts"),
                               ("audio", "fishaudio_drama3")})
        self.assertEqual([t.id for t in TG.list_targets("video") if t.id not in ROUTER],
                         ["fasth3_fl2va", "fasth3_omni", "h3_hybrid", "h3_singularity", "h3_singularity_fl2va", "hold", "ltx2", "ltx2_ingredients", "ltx2_msr", "minimax_h3_fl2va", H3, "pika_h3_flex", "pika_h3_flex_fl2va", "seedance_2_5",
                          "wan22_i2v", "wan22_ti2v", "wan22_vace"])
        self.assertIs(TG.load_target(H3), TG.load_target(H3))
        with self.assertRaises(TG.TargetError) as cm:
            TG.load_target("ltx_2_3", "video")
        self.assertIn(H3, str(cm.exception))
        with self.assertRaises(TG.TargetError):
            TG.load_target(H3, "image")
        self.assertEqual(T.DEFAULT_TARGET, TG.DEFAULT_VIDEO_TARGET)

    def test_describe(self):
        d = TG.load_target(H3).describe()
        self.assertEqual(d["kind"], "video")
        self.assertTrue(d["default"])
        self.assertEqual(set(d["presets"]), {"final", "proxy"})
        self.assertEqual(d["presets"]["final"]["steps"], 8)
        self.assertEqual(d["widgets"]["model"], {"class_type": "UNETLoader", "field": "unet_name"})
        self.assertEqual(d["widgets"]["loras"]["class_type"], "LoraLoaderModelOnly")
        self.assertEqual(d["widgets"]["seed"], {"via": "loader"})
        self.assertEqual(d["workflow"], "H3_Ref2VA_Shotlist_v1.json")
        self.assertEqual(d["template"]["frames"], {"step": 17, "base": 5, "max": 3592})
        k = TG.load_target("krea2").describe()
        self.assertEqual(k["widgets"]["steps"], {"class_type": "KSampler", "field": "steps"})
        self.assertEqual(k["presets"]["final"]["steps"], 12)
        json.dumps(d), json.dumps(k)

    def test_workflows_live_with_their_targets(self):
        h3 = TG.load_target(H3).binding
        self.assertTrue(os.path.isfile(h3.workflow))
        self.assertEqual(TG.repo_workflow("H3_Ref2VA_Shotlist_v1.json"), h3.workflow)
        self.assertEqual(TG.repo_workflow("krea2_refs_t2i.json"),
                         TG.load_target("krea2").binding.workflow)
        self.assertIsNone(TG.repo_workflow("nope.json"))
        g, where = J.target_workflow(TG.load_target(H3), None, None, prefer_repo=True)
        self.assertEqual(os.path.normcase(where), os.path.normcase(h3.workflow))
        J.node_of(g, h3.loader_class), J.node_of(g, h3.saver_class)
        self.assertEqual(os.path.normcase(J.find_workflow(None)), os.path.normcase(h3.workflow)
                         if not os.environ.get("SERIESMITH_MINIMAX_H3_REF2VA_WORKFLOW") else os.path.normcase(
                             os.environ["SERIESMITH_MINIMAX_H3_REF2VA_WORKFLOW"]))
        g, where = R.resolve_workflow(None)
        self.assertIsNotNone(g)


    def test_only_h3_hybrid_takes_the_hybrid_file(self):
        # its name says both FL2VA and Ref2VA: every other H3 target excludes it by name
        from seriesmith.targets.modelid import name_matches
        f = "minimax_h3_hybrid_fl2va_ref2va_b25-49-int8.safetensors"
        takes = sorted(t.id for t in TG.list_targets()
                       if (m := t.models.get("model"))
                       and name_matches(f, m.get("patterns") or [])
                       and not name_matches(f, m.get("exclude") or []))
        self.assertEqual(takes, ["h3_hybrid"])


class TemplateTest(unittest.TestCase):
    def setUp(self):
        self.t = TG.load_target(H3).template

    def test_grid(self):
        self.assertEqual([self.t.snap(n) for n in (1, 5, 6, 22, 23, 73, 74)],
                         [5, 5, 22, 22, 39, 73, 90])
        self.assertEqual(self.t.frames(3.04, 24), 73)
        self.assertEqual(BLD.snap_up(100), self.t.snap(100))
        with self.assertRaises(ValueError) as cm:
            self.t.snap(3593)
        self.assertEqual(str(cm.exception), "3593 frames is longer than H3's maximum of 3592 "
                                             "(149.67s). Split this shot into two.")

    def test_size(self):
        self.t.validate_size(1344, 768)
        with self.assertRaises(ValueError) as cm:
            self.t.validate_size(1280, 720)
        self.assertEqual(str(cm.exception), "height=720 is not a multiple of 32 — H3 rejects "
                                             "it. Nearest legal: 704 or 736.")

    def test_continuous_modes(self):
        """docs/CONTINUOUS.md: `first` where a target reads a first keyframe;
        H3 Ref2VA declares `latent`, reads a first frame when a shot asks, and
        still names FL2VA its partner for `first`; the H3 targets' `multishot`
        form (docs/MULTISHOT.md) adds `multishot`."""
        self.assertEqual(TG.continuous_modes(TG.load_target("minimax_h3_fl2va")),
                         {"first", "multishot"})
        r2v = TG.load_target(H3)
        self.assertEqual(TG.continuous_modes(r2v), {"first", "latent", "multishot"})
        self.assertEqual(r2v.spec["continuous"]["first"], "minimax_h3_fl2va")
        self.assertIn("first", TG.continuous_modes(TG.load_target("ltx2")))


class PresetTest(unittest.TestCase):
    def test_pass_blocks_over_presets(self):
        t = TG.load_target(H3)
        p = t.preset("final", {"series": {}})
        self.assertEqual((p.model, p.steps, p.width, p.height),
                         (BLD.FINAL_MODEL, 8, 1344, 768))
        p = t.preset("proxy", {"series": {"model": "m.safetensors"}})
        self.assertEqual((p.model, p.lora, p.steps, p.width, p.height),
                         ("m.safetensors", BLD.PROXY_LORA, 4, 896, 512))
        p = t.preset("proxy", {"series": {}, "proxy": {"model": "p", "steps": 6, "width": 448}})
        self.assertEqual((p.model, p.steps, p.width), ("p", 6, 448))
        with self.assertRaises(KeyError):
            t.preset("final", {})                        # as the build always said: 'series'
        with self.assertRaises(TG.TargetError):
            t.preset("draft", {"series": {}})

    def test_turbo_off_carries_to_another_target(self):
        """`lora: none` on the series is the show's choice to render without the turbo, not a
        file written for the series model: a shot on another model of the family (a one-off
        `target`, a `target:` line) keeps it; a LoRA file and the steps stay the series
        model's own (2026-12-22: Ref2VA wides on a Hybrid show rendered on the turbo)."""
        r2v = TG.load_target(H3)
        for off in ("none", "off", "-"):
            with self.subTest(off=off):
                p = r2v.preset("final", {"series": {"target": "h3_hybrid", "lora": off, "steps": 20}})
                self.assertEqual((p.lora, p.steps), (off, 8))       # turbo-off renders the base's 20
        p = r2v.preset("final", {"series": {"target": "h3_hybrid", "lora": "other.safetensors"}})
        self.assertEqual(p.lora, r2v.presets["final"].lora)
        p = r2v.preset("proxy", {"series": {"target": "h3_hybrid"}, "proxy": {"lora": "none"}})
        self.assertEqual(p.lora, "none")
        # where `none` means something else (LTX MSR: no reference sheet) it stays behind
        msr = TG.load_target("ltx2_msr")
        p = msr.preset("final", {"series": {"target": "h3_hybrid", "lora": "none"}})
        self.assertEqual(p.lora, msr.presets["final"].lora)
        self.assertNotEqual(p.lora, "none")

    def test_reference_size_is_the_shows_to_set(self):
        t = TG.load_target(H3)
        size = lambda pass_, cfg: t.preset(pass_, cfg).extra["ref_image_size"]
        self.assertEqual((size("final", {"series": {}}), size("proxy", {"series": {}})),
                         ("max", "match"))
        cfg = {"series": {"ref_image_size": "match"}, "proxy": {"ref_image_size": "max"}}
        self.assertEqual((size("final", cfg), size("proxy", cfg)), ("match", "max"))
        self.assertEqual(size("final", {"series": {}}), "max")          # the preset's own is unchanged
        # a shot on another model of the family reads the show's pictures too
        hybrid = TG.load_target("h3_hybrid")
        self.assertEqual(hybrid.preset("final", {"series": {"target": H3, "ref_image_size": "match"}})
                         .extra["ref_image_size"], "match")
        with self.assertRaisesRegex(ValueError, "match or max"):
            t.preset("final", {"series": {"ref_image_size": "small"}})

    def test_reference_size_in_pixels(self):
        t = TG.load_target(H3)
        e = t.preset("final", {"series": {"ref_image_size": 1024}}).extra
        self.assertEqual((e["ref_image_size"], e["ref_image_short"]), ("match", 1024))
        self.assertNotIn("ref_image_short", t.preset("final", {"series": {}}).extra)
        for bad in (64, 4096, True):
            with self.assertRaisesRegex(ValueError, "pixels"):
                t.preset("final", {"series": {"ref_image_size": bad}})


class ProfileTest(unittest.TestCase):
    def test_validation(self):
        good = TG.series_profiles({"profiles": {"_c": 1, "a": {"steps": 5, "loras": "x:0.5"}}})
        self.assertEqual(good, {"a": {"steps": 5, "loras": [{"name": "x", "strength": 0.5}]}})
        for bad in ({"a": {"stpes": 5}}, {"a": {"steps": 0}}, {"a": {"steps": "5"}},
                    {"a": {"loras": [3]}}, {"a": "x"}, ["a"]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                TG.series_profiles({"profiles": bad})
        self.assertEqual(TG.normalize_loras(["none"], "w"), [])
        self.assertEqual(TG.normalize_loras([{"name": "a", "strength": 1}], "w"),
                         [{"name": "a", "strength": 1.0}])

    def test_layers(self):
        cfg = {"profiles": {"p": {"model": "pm", "steps": 7, "loras": ["pl"]},
                            "q": {"steps": 5, "model": "qm"}}}
        seq, shot = {"id": "sq", "profile": "q", "model": "sm"}, {"id": "sh", "profile": "p"}
        layers = TG.render_layers(cfg, seq, shot)
        self.assertEqual(TG.layered(layers, "model"), "pm")        # shot profile > seq line
        self.assertEqual(TG.layered(layers, "steps", 4, present=True), 7)
        self.assertEqual(TG.layered_lora(layers), ("loras", [{"name": "pl", "strength": 1.0}]))
        layers = TG.render_layers(cfg, seq, {"id": "sh", "lora": "x", "steps": 9})
        self.assertEqual(TG.layered(layers, "model"), "sm")        # seq line > seq profile
        self.assertEqual(TG.layered(layers, "steps", 4, present=True), 9)
        self.assertEqual(TG.layered_lora(layers), ("lora", "x"))
        with self.assertRaises(ValueError):
            TG.render_layers(cfg, seq, {"id": "sh", "profile": "nope"})

    def test_episode_target(self):
        series_cfg, story = kitchen_sink()
        self.assertEqual(TG.episode_target(story, series_cfg).id, H3)
        series_cfg["series"]["target"] = "ltx_2_3"
        with self.assertRaises(TG.TargetError):
            TG.episode_target(story, series_cfg)
        series_cfg["series"].pop("target")
        series_cfg["profiles"]["dialogue_close"]["target"] = "ltx_2_3"
        with self.assertRaises(ValueError) as cm:
            TG.episode_target(story, series_cfg)
        self.assertIn("not a video target (known: ", str(cm.exception))
        known = str(cm.exception).split("(known: ")[1].split(")")[0].split(", ")
        self.assertEqual(sorted(set(known) - ROUTER),
                         ["fasth3_fl2va", "fasth3_omni", "h3_hybrid", "h3_singularity", "h3_singularity_fl2va", "hold", "ltx2", "ltx2_ingredients", "ltx2_msr", "minimax_h3_fl2va",
                          "minimax_h3_ref2va", "pika_h3_flex", "pika_h3_flex_fl2va", "seedance_2_5", "wan22_i2v",
                          "wan22_ti2v", "wan22_vace"])
        # sh320 names the series target itself, which beats its profile's; sh330
        # takes the profile's
        self.assertIn("shot sh330:", str(cm.exception))
        # a known target: the episode is split, the series target first
        series_cfg["profiles"]["dialogue_close"]["target"] = "ltx2"
        self.assertEqual(TG.episode_target(story, series_cfg).id, H3)
        by_shot = TG.shot_targets(story, series_cfg)
        self.assertEqual((by_shot["sh320"], by_shot["sh330"], by_shot["sh010"]), (H3, "ltx2", H3))
        groups = TG.episode_targets(story, series_cfg)
        self.assertEqual([(t.id, sorted(ids)) for t, ids in groups][1], ("ltx2", ["sh330"]))
        self.assertEqual(groups[0][0].id, H3)
        self.assertNotIn("sh330", groups[0][1])
        series_cfg["profiles"]["dialogue_close"].pop("target")
        self.assertEqual([(t.id, ids) for t, ids in TG.episode_targets(story, series_cfg)],
                         [(H3, None)])


class H3InterfaceTest(unittest.TestCase):
    """compile / required_refs / ref_slots agree with the episode build."""

    @classmethod
    def setUpClass(cls):
        cls.series_cfg, cls.story = kitchen_sink()
        cls.t = TG.load_target(H3)

    def test_compile_shot_matches_the_episode_build(self):
        for ps in ("final", "proxy"):
            doc, _ = self.t.compile_episode(self.story, self.series_cfg, ps)
            built = {s["id"]: s for s in doc["shots"]}
            for shot in self.story.shots():
                with self.subTest(pass_=ps, shot=shot.id):
                    got = self.t.compile(shot, self.series_cfg, ps, {"episode": self.story})
                    self.assertEqual(got, built[shot.id])

    def test_required_refs_are_the_loaders_slots(self):
        doc, _ = self.t.compile_episode(self.story, self.series_cfg, "final")
        built = {s["id"]: s for s in doc["shots"]}
        for shot in self.story.shots():
            if built[shot.id]["audio_policy"] in ("dub", "dub_keep_foley"):
                continue                                  # the recording isn't a series ref
            with self.subTest(shot=shot.id):
                reqs = self.t.required_refs(shot, self.series_cfg)
                slots = self.t.ref_slots(doc, built[shot.id])
                self.assertEqual([(r.slot, r.path) for r in reqs],
                                 [(s["slot"], s["path"]) for s in slots])
        reqs = self.t.required_refs(next(self.story.shots()), self.series_cfg)
        self.assertEqual([r.shape for r in reqs], ["sheet", "plate"])
        self.assertEqual(reqs[0].views, 4)
        self.assertEqual(reqs[0].size_hint, "4096x1024 or larger (horizontal 4-panel strip)")

    def test_ref_wording_is_the_image_targets(self):
        img = TG.image_target(self.series_cfg)
        shot = next(self.story.shots())
        sheet, plate = self.t.required_refs(shot, self.series_cfg)
        look = self.series_cfg["style"]["look"]
        self.assertEqual(img.ref_prompt(sheet, self.series_cfg),
                         R.sheet_prompt(sheet.entry["design"], look))
        self.assertEqual(img.ref_prompt(plate, self.series_cfg),
                         R.plate_prompt(look, plate.entry["description"]))

    def test_plate_prompt_keeps_one_full_stop(self):
        """A description ending in its own full stop doesn't give "moon.. No characters"."""
        self.assertIn("a moonlit garden. No characters", R.plate_prompt("a look", "a moonlit garden."))


class ProfileJobTest(unittest.TestCase):
    """A profile's LoRA list reaches the graph; target is recorded."""

    def test_profile_shot_graph(self):
        base = J.load_graph(TG.load_target(H3).binding.workflow)
        with tempfile.TemporaryDirectory() as root:
            build_episode(root)
            doc = J.load_shotlist(root, "final")
            i = next(i for i, s in enumerate(doc["shots"]) if s["id"] == "sh320")
            job = J.plan_job(root, "final", doc, i, J.RenderRequest("sh320"), {},
                             rng=random.Random(1))
            self.assertEqual((job.model, job.steps, job.target),
                             ("profile_model.safetensors", 7, H3))
            self.assertEqual([lo["name"] for lo in job.loras],
                             ["profile_turbo_8step.safetensors", "profile_style.safetensors"])
            take = J.start_job(job)
            g = J.graph_for(base, job, take)
            loras = sorted((v["inputs"]["lora_name"], v["inputs"]["strength_model"])
                           for v in g.values() if v["class_type"] == "LoraLoaderModelOnly")
            self.assertEqual(loras, [("profile_style.safetensors", 0.6),
                                     ("profile_turbo_8step.safetensors", 1.0)])
            self.assertEqual(g["1"]["inputs"]["unet_name"], "profile_model.safetensors")
            frozen = json.load(open(take.paths.shotlist, encoding="utf-8"))
            self.assertEqual(frozen["target"], H3)
            self.assertEqual(frozen["shots"][0]["loras"], job.loras)
            self.assertEqual(T.read_sidecar(take.paths.sidecar)["target"], H3)
            # an override replaces the profile's list, as a redo would
            job2 = J.plan_job(root, "final", doc, i,
                              J.RenderRequest("sh320", loras=[{"name": "x", "strength": 1.0}]),
                              {})
            self.assertEqual(job2.loras, [{"name": "x", "strength": 1.0}])

    def test_preset_hash_ignores_absent_extras(self):
        shot = {"id": "a", "model": "m", "steps": 4}
        doc = {"defaults": {"model": "d"}}
        h = J.preset_hash(doc, shot)
        self.assertEqual(h, J.preset_hash(doc, dict(shot)))
        self.assertNotEqual(h, J.preset_hash(doc, dict(shot, loras=[])))
        self.assertEqual(J.story_hash(shot), J.story_hash(dict(shot, loras=[], profile="p")))

    def test_apply_loras_by_spec(self):
        g = {"1": {"class_type": "Loader", "inputs": {}},
             "2": {"class_type": "MyLora", "inputs": {"m": ["1", 0], "n": "", "s": 1.0}},
             "3": {"class_type": "Sampler", "inputs": {"model": ["2", 0]}}}
        spec = {"class_type": "MyLora", "name": "n", "strength": "s", "input": "m",
                "chain": True}
        J.apply_loras(g, [{"name": "a", "strength": 1}, {"name": "b", "strength": 0.5}], spec)
        new = [k for k, v in g.items() if v["class_type"] == "MyLora" and k != "2"]
        self.assertEqual(len(new), 1)
        self.assertEqual(g[new[0]]["inputs"], {"m": ["2", 0], "n": "b", "s": 0.5})
        self.assertEqual(g["3"]["inputs"]["model"], [new[0], 0])
        with self.assertRaises(ValueError):
            J.apply_loras(g, [{"name": "a"}, {"name": "b"}], dict(spec, chain=False))

    def test_set_widget(self):
        g = {"7": {"class_type": "KSampler", "inputs": {"steps": 1}}}
        J._set_widget(g, {"class_type": "KSampler", "field": "steps"}, 9)
        J._set_widget(g, {"via": "loader"}, 3)
        J._set_widget(g, None, 3)
        self.assertEqual(g["7"]["inputs"], {"steps": 9})


class RenderAnywayTest(unittest.TestCase):
    """Render anyway, target-aware: H3 recompiles a shot without its missing
    refs; anything it can't do that for falls back to grey stand-ins."""

    def setUp(self):
        import shutil
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        build_episode(self.root)                          # every ref stubbed
        shutil.copy(os.path.join(FIXTURE, "series.json"), self.root)
        self.doc = J.load_shotlist(self.root, "final")
        os.remove(os.path.join(self.root, "refs", "ada", "ada_sheet_4panel.png"))
        os.remove(os.path.join(self.root, "refs", "_bg", "kitchen.png"))

    def tearDown(self):
        self._tmp.cleanup()

    def plan(self, sid, ov=None, **req):
        i = next(i for i, s in enumerate(self.doc["shots"]) if s["id"] == sid)
        return J.plan_job(self.root, "final", self.doc, i,
                          J.RenderRequest(sid, allow_missing_refs=True, **req), ov or {})

    def test_recompiled_without_the_missing_refs(self):
        job = self.plan("sh020")                          # ada, bo + kettle; kitchen plate
        self.assertEqual([m["slot"] for m in job.missing], ["Picture 1", "Picture 4"])
        self.assertEqual(job.missing_mode, "recompiled")
        shot = job.recompiled
        self.assertEqual(shot["subjects"], ["bo", "kettle"])
        self.assertEqual(shot["background"], "")
        self.assertEqual(shot["audio_policy"], "clone")          # the samples are there
        text = "\n\n".join(job.prompt)
        self.assertIn("<Picture 1>", text)                         # bo
        self.assertIn("<Picture 2>", text)                         # the kettle
        self.assertNotIn("<Picture 3>", text)
        self.assertNotIn("<Picture 4>", text)
        self.assertIn("Ada has no reference image and is drawn from this description: "
                      "a tall woman", text)
        self.assertIn("Ada, with a voice that is dry, quick and precise, (S1)", text)
        self.assertIn("A medium shot frames <Subject 1>, <Subject 2>, and Ada in a cramped "
                      "diner kitchen", text)                     # the location in words
        # everything the refs don't touch is the build's
        for k in ("id", "length", "seed", "steps", "model", "lora", "voices", "duration"):
            self.assertEqual(shot.get(k), job.shot.get(k), k)
        take = J.start_job(job)
        frozen = T.read_json(take.paths.shotlist)["shots"][0]
        self.assertEqual(frozen["subjects"], ["bo", "kettle"])
        self.assertEqual(frozen["prompt"], job.prompt)
        self.assertEqual(frozen["missing_refs"], "blank")      # the loader greys the plate
        sc = T.read_sidecar(take.paths.sidecar)
        self.assertEqual((sc["missing_mode"], sc["missing_refs"]),
                         ("recompiled", ["Picture 1", "Picture 4"]))
        self.assertNotIn("missing_note", sc)

    def test_missing_voice_makes_it_generate(self):
        os.remove(os.path.join(self.root, "audio", "voices", "ada_sample.wav"))
        job = self.plan("sh020")
        self.assertIn("Audio 1", [m["slot"] for m in job.missing])
        self.assertEqual((job.recompiled["audio_policy"], job.recompiled["voice_refs"]),
                         ("generate", []))
        self.assertNotIn("<Audio", "\n".join(job.prompt))

    def test_prompt_override_is_kept(self):
        ov = {"shots": {"sh020": {H3: {"final": {"prompt": "my text"}}}}}
        self.assertEqual(self.plan("sh020", ov).prompt, "my text")

    def test_nothing_missing_is_untouched(self):
        job = self.plan("sh130")                          # bo at the window: all there
        self.assertEqual((job.missing, job.recompiled, job.missing_mode), ([], None, ""))

    def test_out_of_date_build_falls_back_to_grey(self):
        p = os.path.join(self.root, "series.json")
        cfg = json.load(open(p, encoding="utf-8"))
        cfg["subjects"]["bo"]["design"] = "someone else entirely"
        # the name too: H3 names a character with a sheet by its picture, so a
        # new design alone leaves its build as it was
        cfg["subjects"]["bo"]["name"] = "Bob"
        json.dump(cfg, open(p, "w", encoding="utf-8"))
        job = self.plan("sh020")
        self.assertEqual((job.missing_mode, job.recompiled), ("blank", None))
        self.assertIn("out of date", job.missing_why)
        self.assertEqual(job.prompt, job.shot["prompt"])
        take = J.start_job(job)
        self.assertEqual(T.read_json(take.paths.shotlist)["shots"][0]["subjects"],
                         ["ada", "bo", "kettle"])
        self.assertEqual(T.read_sidecar(take.paths.sidecar)["missing_mode"], "blank")

    def test_panel_mode_writes_the_prompt_for_its_panels(self):
        # the loader's panel_mode alone sent four panels under a prompt that
        # called each picture "a single reference image" (Ballroom ep02 sh060)
        built = self.plan("sh130")
        self.assertEqual((built.shot["panels"], built.shot["panel_view"]), (1, "body"))
        self.assertIn("a single reference image of ONE character", "\n\n".join(built.prompt))
        full = self.plan("sh130", panel_mode="full")
        self.assertEqual((full.shot["panels"], full.shot["panel_mode"]), (4, "full"))
        text = "\n\n".join(full.prompt)
        self.assertIn("a character model sheet showing the SAME single character in four "
                      "views", text)
        self.assertNotIn("a single reference image of ONE character", text)
        self.assertEqual(full.shot_hash, built.shot_hash)    # the story is the build's
        pair = self.plan("sh130", panel_mode="pair")
        self.assertEqual(pair.shot["panels"], 2)
        self.assertIn("in two views", "\n\n".join(pair.prompt))
        face = self.plan("sh130", panel_mode="face")
        self.assertEqual((face.shot["panels"], face.shot["panel_view"]), (1, "face"))
        self.assertIn("a head-and-shoulders facial close-up", "\n\n".join(face.prompt))
        self.assertEqual(self.plan("sh130", panel_mode="auto").shot, built.shot)
        take = J.start_job(full)
        frozen = T.read_json(take.paths.shotlist)["shots"][0]
        self.assertEqual((frozen["panels"], frozen["panel_mode"]), (4, "full"))

    def test_panel_mode_kept_rendering_anyway(self):
        job = self.plan("sh020", panel_mode="full")
        self.assertEqual(job.missing_mode, "recompiled")
        self.assertEqual((job.recompiled["panels"], job.recompiled["subjects"]), (4, ["bo", "kettle"]))
        self.assertIn("in four views", "\n\n".join(job.prompt))

    def test_panel_mode_on_an_out_of_date_build_keeps_the_prompt(self):
        p = os.path.join(self.root, "series.json")
        cfg = json.load(open(p, encoding="utf-8"))
        cfg["subjects"]["bo"]["name"] = "Bob"
        json.dump(cfg, open(p, "w", encoding="utf-8"))
        job = self.plan("sh130", panel_mode="full")
        self.assertEqual(job.shot["panels"], 1)
        self.assertTrue(any("panel mode full" in n and "out of date" in n for n in job.notes))

    def test_target_without_support_falls_back_to_grey(self):
        real = TG.Target.supports
        TG.Target.supports = lambda self, name: False if name == "compile_without" \
            else real(self, name)
        try:
            job = self.plan("sh020")
        finally:
            TG.Target.supports = real
        self.assertEqual(job.missing_mode, "blank")
        self.assertIn("can't write a shot without", job.missing_why)


class TargetsRouteTest(ApiTest):
    def test_targets(self):
        data = self.ok(A.get_targets(self.ctx, {}))
        by = {t["id"]: t for t in data["targets"]}
        self.assertEqual(set(by) - ROUTER, {H3, "hold", "h3_hybrid", "h3_singularity", "h3_singularity_fl2va", "fasth3_fl2va", "ltx2", "ltx2_ingredients", "ltx2_msr", "minimax_h3_fl2va", "pika_h3_flex", "pika_h3_flex_fl2va", "krea2",
                                   "wan22_i2v", "wan22_ti2v", "wan22_vace", "z_image_turbo",
                                   "stable_audio3", "ace_step15", "yue2", "ace_music_flash", "minimax_music3", "minimax_music3_cloud", "mrt2", "pika_music", "suno_chirp_v6", "elevenlabs_music", "mmaudio_ambience", "sa3_sfx_ambience",
                                   "h3_foley", "ltx23_foley", "hunyuan_xl_foley",
                                   "flux2_klein", "flux2_klein_edit", "flux_kontext",
                                   "flux3_klein", "flux3_klein_turbo", "minimax_h3_image",
                                   "minimax_h3_still", "qwen_image_21", "qwen_rapid_aio",
                                   "moss_image_sft", "moss_image_base", "krea2_raw",
                                   "klein_erp_360", "ltx2_voice", "drama3", "qwen3_tts", "moss_tts", "fishaudio_drama3", "seedance_2_5", "krea_2_router",
                                   "fasth3_omni", "fasth3_omni_still", "fibo2_dev", "fibo2_edit_turbo",
                                   "hidream_o1", "hidream_o1_dev", "ideogram_46"})
        for tid, label, short in (("wan22_i2v", "Wan 2.2 14B I2V", "Wan I2V"),
                                  ("wan22_ti2v", "Wan 2.2 5B TI2V", "Wan 5B"),
                                  ("wan22_vace", "Wan 2.2 14B VACE (refs)", "Wan+refs")):
            self.assertEqual((by[tid]["label"], by[tid]["short"]), (label, short))
            self.assertEqual(by[tid]["capabilities"]["audio"], "none")
            self.assertEqual(by[tid]["capabilities"]["policies"], ["silent"])
        self.assertEqual(by["wan22_i2v"]["template"]["fps"], 24.0)
        self.assertEqual(by["wan22_ti2v"]["template"]["fps"], 24.0)
        self.assertTrue(by["wan22_vace"]["capabilities"]["subject_refs"])
        self.assertEqual(by[H3]["capabilities"]["audio"], "generate")
        self.assertEqual((by["ltx2_ingredients"]["label"], by["ltx2_ingredients"]["short"]),
                         ("LTX-2.3 ingredients (character/plate refs)", "LTX+refs"))
        fl = by["minimax_h3_fl2va"]
        self.assertEqual((fl["label"], fl["short"]),
                         ("MiniMax H3 FL2VA (first/last frames)", "H3 FL2V"))
        self.assertEqual(fl["capabilities"]["keyframes"], ["first", "last"])
        self.assertEqual(fl["capabilities"]["policies"], ["generate", "dub", "dub_keep_foley", "clone"])
        self.assertEqual(fl["capabilities"]["policy_fallback"], "generate")
        self.assertFalse(fl["capabilities"]["subject_refs"])
        self.assertEqual(by[H3]["kind"], "video")
        self.assertIn("loras", by[H3]["widgets"])
        # what a target picker needs
        lt = by["ltx2"]
        self.assertFalse(lt["default"])
        self.assertEqual(lt["capabilities"]["policies"], ["generate", "dub", "dub_keep_foley", "clone"])
        self.assertEqual(lt["capabilities"]["keyframes"], ["first", "last"])
        self.assertTrue(lt["capabilities"]["voice_reference"])       # a clone made in its graph
        self.assertFalse(by["ltx2_ingredients"]["capabilities"]["voice_reference"])
        self.assertTrue(by[H3]["capabilities"]["voice_reference"])
        self.assertEqual(lt["widgets"]["model"], {"class_type": "UNETLoader", "field": "unet_name"})
        self.assertEqual(lt["widgets"]["seed"]["class_type"], "RandomNoise")
        self.assertEqual(lt["template"]["frames"], {"step": 8, "base": 1, "max": 481})
        self.assertEqual(lt["template"]["fps"], "series")
        self.assertEqual(lt["presets"]["proxy"]["width"], 768)
        # the two optional extras a picker should see: the dev transformer
        # (the quality profile) and the 2.5 ingredients IC-LoRA (sheets).
        # Neither is a preset value, so the distilled presets are unchanged.
        self.assertTrue(lt["capabilities"]["reference_sheet"])
        self.assertTrue(lt["capabilities"]["subject_refs"])
        self.assertEqual(lt["capabilities"]["prompt"], "prose")
        self.assertEqual({p: m["tier"] for p, m in lt["models"].items()
                          if m["tier"] == "optional"},
                         {"duration_head": "optional", "quality_model": "optional",
                          "reference_lora": "optional"})
        self.assertEqual(lt["models"]["quality_model"]["feature"],
                         "the quality profile (LTX-2.5 dev transformer)")
        self.assertEqual(lt["models"]["reference_lora"]["label"], "LTX 2.5 ingredients IC-LoRA")
        self.assertEqual(lt["presets"]["final"]["model"],
                         "ltx-2.5-22b-distilled-transformer-comfy-int8-convrot.safetensors")
        self.assertEqual(lt["presets"]["final"]["steps"], 8)
        # the distilled transformer is the accelerator: without it, the dev one
        self.assertEqual(lt["presets"]["final"]["base"],
                         {"model": "ltx-2.5-22b-dev-transformer-comfy-int8-convrot.safetensors",
                          "steps": 30})
        self.assertIn("ltx-2.5-22b-dev-transformer-comfy-int8-convrot.safetensors",
                      lt["downloads"])
        self.assertEqual(data["default"],
                         {"video": H3, "image": "krea2", "audio": "ltx2_voice", "music": "stable_audio3",
                          "ambience": "sa3_sfx_ambience", "foley": "h3_foley"})
        images = self.ok(A.get_targets(self.ctx, {"kind": "image"}))["targets"]
        self.assertEqual([t["id"] for t in images if t["id"] not in ROUTER],
                         ["fasth3_omni_still", "fibo2_dev", "fibo2_edit_turbo",
                          "flux2_klein", "flux2_klein_edit", "flux3_klein", "flux3_klein_turbo",
                          "flux_kontext", "hidream_o1", "hidream_o1_dev", "ideogram_46", "klein_erp_360", "krea2", "krea2_raw", "krea_2_router",
                          "minimax_h3_image", "minimax_h3_still", "moss_image_base", "moss_image_sft", "qwen_image_21",
                          "qwen_rapid_aio", "z_image_turbo"])
        # seriesmith's fields (where a job runs, whether it repeats) are the same
        # for every workflow target (test_capabilities); h3pipe's are compared here
        for t in images:
            # a hosted one runs on Router only, and the provider decides what a seed means
            want = (["router"], False) if t["id"] == "krea_2_router" or t["id"] in ROUTER else (["local", "cloud", "deployment"], True)
            self.assertEqual((t["capabilities"].pop("backends"), t["capabilities"].pop("reproducible")),
                             want, t["id"])
        caps = {t["id"]: t["capabilities"] for t in images}
        self.assertEqual(caps["krea2"], {"mode": "t2i", "max_refs": 0, "negative_prompt": False})
        self.assertEqual(caps["flux2_klein_edit"],
                         {"mode": "edit", "max_refs": 4, "negative_prompt": False})
        self.assertEqual(caps["flux_kontext"],
                         {"mode": "edit", "max_refs": 1, "negative_prompt": True})
        self.assertEqual(caps["z_image_turbo"]["mode"], "t2i")
        # MOSS-Image: text to image, with a live negative (cfg 3)
        for tid in ("moss_image_sft", "moss_image_base"):
            self.assertEqual(caps[tid], {"mode": "t2i", "max_refs": 0, "negative_prompt": True})
        # Krea 2 Raw: undistilled, cfg 3.5, so its negative is live (turbo's isn't)
        self.assertEqual(caps["krea2_raw"], {"mode": "t2i", "max_refs": 0, "negative_prompt": True})
        # FLUX.3 Klein: one graph, both jobs; only the base has a live negative
        self.assertEqual(caps["flux3_klein"],
                         {"mode": "edit", "max_refs": 10, "negative_prompt": True})
        self.assertEqual(caps["flux3_klein_turbo"],
                         {"mode": "edit", "max_refs": 10, "negative_prompt": False})
        # HiDream-O1: one graph, both jobs; only the full model has a live negative
        self.assertEqual(caps["hidream_o1"],
                         {"mode": "edit", "max_refs": 10, "negative_prompt": True})
        self.assertEqual(caps["hidream_o1_dev"],
                         {"mode": "edit", "max_refs": 10, "negative_prompt": False})
        # Ideogram 4.6: one graph, both jobs; no guidance, so no negative
        self.assertEqual(caps["ideogram_46"],
                         {"mode": "edit", "max_refs": 4, "negative_prompt": False})
        # the video model as an image target: nine reference slots (Phase 10b)
        self.assertEqual(caps["minimax_h3_still"],
                         {"mode": "edit", "max_refs": 9, "negative_prompt": False})
        # one graph, both jobs: the switch picks the references' latent or an empty one
        self.assertEqual(caps["qwen_image_21"],
                         {"mode": "edit", "max_refs": 16, "negative_prompt": True})
        self.assertTrue(by["wan22_i2v"]["capabilities"]["requires_first"])
        self.assertFalse(lt["capabilities"]["requires_first"])
        # Phase 9c-B: audio is a kind of its own (test_phase9c_voice)
        audio = self.ok(A.get_targets(self.ctx, {"kind": "audio"}))["targets"]
        self.assertEqual([t["id"] for t in audio], ["drama3", "fishaudio_drama3", "ltx2_voice", "moss_tts", "qwen3_tts"])
        self.err(A.get_targets(self.ctx, {"kind": "sound"}), 400)
        self.assertIn(("GET", "/seriesmith/targets"), {(m, p) for m, p, _f, _t in A.ROUTES})

    def test_target_in_status_detail_and_sidecar(self):
        data, shots = self.status("proxy")
        self.assertEqual(data["target"], H3)
        self.assertEqual(shots["sh010"]["target"], H3)
        self.assertIsNone(shots["sh010"]["profile"])
        self.assertEqual(shots["sh320"]["profile"], "dialogue_close")
        self.render("sh320")
        _, shots = self.status("proxy")
        self.assertEqual(shots["sh320"]["takes"][0]["target"], H3)
        d = self.ok(A.get_shot(self.ctx, {"ep": self.ep, "pass": "proxy", "shot": "sh320"}))
        self.assertEqual((d["target"], d["profile"]), (H3, "dialogue_close"))
        self.assertEqual(d["takes"][0]["sidecar"]["target"], H3)
        self.assertEqual(d["effective"]["steps"], 7)


if __name__ == "__main__":
    unittest.main()
