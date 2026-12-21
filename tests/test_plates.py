"""
Plate variants (docs/PLATE_VARIANTS.md): a crop is a location `of` another with `crop` and
`zoom`; its plate is the master's cut to that part and enlarged, made by seriesmith when missing
or out of date, and never over a picture of yours.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from seriesmith import plates as PL  # noqa: E402
from seriesmith.core import series_config as SC  # noqa: E402


def cfg(**alcove):
    return {"series": {"id": "t", "title": "T"}, "style": {"look": "a live-action drama"},
            "subjects": {"ada": {"kind": "character", "name": "Ada", "design": "a girl"}},
            "locations": {
                "alcove": {"description": "a vending alcove, two machines, a fountain",
                           "plate": "../refs/_bg/alcove.png"},
                "alcove_left": dict({"of": "alcove", "crop": "left"}, **alcove)}}


class ConfigTest(unittest.TestCase):
    def test_defaults(self):
        c = SC.series_config_from(cfg())
        e = c["locations"]["alcove_left"]
        self.assertEqual(e["plate"], "../refs/_bg/alcove_left.png")
        self.assertEqual(e["description"], "a vending alcove, two machines, a fountain")

    def test_its_own_win(self):
        e = SC.series_config_from(cfg(description="the drinks machine", plate="x/mine.png"))["locations"]["alcove_left"]
        self.assertEqual((e["description"], e["plate"]), ("the drinks machine", "x/mine.png"))

    def test_checked(self):
        for bad, why in [({"crop": "middle"}, "one of"), ({"zoom": 5}, "zoom"),
                         ({"zoom": True}, "zoom"), ({"relight": "dusk"}, "relight")]:
            with self.assertRaises(ValueError, msg=bad) as cm:
                SC.series_config_from(cfg(**bad))
            self.assertIn(why, str(cm.exception))

    def test_not_a_crop_of_a_crop(self):
        c = cfg()
        c["locations"]["alcove_far_left"] = {"of": "alcove_left", "crop": "left"}
        with self.assertRaises(ValueError):
            SC.series_config_from(c)

    def test_a_crop_of_an_angle(self):
        c = cfg()
        c["locations"]["alcove_back"] = {"of": "alcove", "description": "the other way",
                                         "plate": "../refs/_bg/back.png"}
        c["locations"]["alcove_back_right"] = {"of": "alcove_back", "crop": "right"}
        got = SC.series_config_from(c)
        self.assertEqual(SC.location_master(got, "alcove_back_right"), "alcove")


class WorkOrderTest(unittest.TestCase):
    """The build's work order (refs_todo): a crop is cut from its master's plate, so a shot on
    a crop needs the master even when no shot names it (What's Your 20? ep01 sh030, 2026-12-18:
    the crop listed missing, its master nowhere, and `seriesmith refs` never made it)."""
    CROP = "../refs/_bg/alcove_left.png"
    MASTER = "../refs/_bg/alcove.png"

    def report(self, needed, blocked=None):
        return {"needed": needed, "blocked_shots": blocked or {}}

    def test_a_needed_crop_brings_its_master(self):
        from seriesmith import build as B
        c = SC.series_config_from(cfg())
        r = B.with_crop_masters(self.report(
            {self.CROP: {"kind": "background plate", "prompt": "p"}}, {self.CROP: ["sh030", "sh080"]}), c)
        self.assertIn(self.MASTER, r["needed"])
        self.assertEqual(r["needed"][self.MASTER]["kind"], "background plate")
        self.assertIn("vending alcove", r["needed"][self.MASTER]["prompt"])
        self.assertEqual(r["blocked_shots"][self.MASTER], ["sh030", "sh080"])

    def test_a_master_already_listed_gets_the_crops_shots(self):
        from seriesmith import build as B
        c = SC.series_config_from(cfg())
        r = B.with_crop_masters(self.report(
            {self.CROP: {"kind": "background plate", "prompt": "p"},
             self.MASTER: {"kind": "background plate", "prompt": "mine"}},
            {self.CROP: ["sh170"], self.MASTER: []}), c)
        self.assertEqual(r["needed"][self.MASTER]["prompt"], "mine")
        self.assertEqual(r["blocked_shots"][self.MASTER], ["sh170"])

    def test_unchanged_without_a_crop(self):
        from seriesmith import build as B
        rep = self.report({self.MASTER: {"kind": "background plate", "prompt": "p"}})
        self.assertIs(B.with_crop_masters(rep, SC.series_config_from(cfg())), rep)

    def test_the_plate_hint_is_the_series_size(self):
        """A vertical show's plates were hinted at 1344x768, the landscape size the H3 targets'
        `size_hints` were written with; the hint takes the series' final render size."""
        from seriesmith import build as B
        rep = {"size_hints": {"background plate": "1344x768 (the render resolution)",
                              "prop reference": "1024x1024 or larger"}}
        got = B.with_render_size(rep, "768x1344")["size_hints"]
        self.assertEqual(got["background plate"], "768x1344 (the render resolution)")
        self.assertEqual(got["prop reference"], "1024x1024 or larger")
        self.assertIs(B.with_render_size(rep, "1344x768"), rep)


class BoxTest(unittest.TestCase):
    def test_parts(self):
        self.assertEqual(SC.crop_box(1600, 900, "center", 2), (400, 225, 1200, 675))
        self.assertEqual(SC.crop_box(1600, 900, "left", 2), (0, 225, 800, 675))
        self.assertEqual(SC.crop_box(1600, 900, "bottom-right", 2), (800, 450, 1600, 900))
        self.assertEqual(SC.crop_box(1600, 900, "top", 2), (400, 0, 1200, 450))

    def test_the_same_shape(self):
        l, t, r, b = SC.crop_box(1344, 768, "top-left")
        self.assertAlmostEqual((r - l) / (b - t), 1344 / 768, places=2)


class _Episode(unittest.TestCase):
    """An episode with a 160x90 plate (its left half red) and a left crop of it."""
    def setUp(self):
        from PIL import Image
        self.tmp = tempfile.mkdtemp(prefix="plates-")
        self.ep = os.path.join(self.tmp, "show", "ep01")
        os.makedirs(self.ep)
        os.makedirs(os.path.join(self.tmp, "show", "refs", "_bg"))
        self.master = os.path.join(self.tmp, "show", "refs", "_bg", "alcove.png")
        im = Image.new("RGB", (160, 90), "white")
        for x in range(80):                      # the left half red
            for y in range(90):
                im.putpixel((x, y), (255, 0, 0))
        im.save(self.master)
        self.write(cfg())
        self.crop = os.path.join(self.tmp, "show", "refs", "_bg", "alcove_left.png")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, c):
        with open(os.path.join(self.ep, "series.json"), "w", encoding="utf-8") as fh:
            json.dump(c, fh)

    def status(self):
        return [(c["id"], c["status"]) for c in PL.make_crops(self.ep)]


class NotDrawnTest(_Episode):
    def test_a_bulk_generate_cuts_a_crop_rather_than_draw_it(self):
        """Before its master had a picture, a crop looked missing and a bulk generate drew it
        from its words; a drawn crop is one of yours, never cut (2026-11-15)."""
        from seriesmith import refs as R
        os.remove(self.master)
        s = R.load_series(self.ep)
        todo, skipped = R.missing_series(s, unused=True)
        self.assertEqual([r.id for r, _ in todo], ["location:alcove"])
        why = {k["ref"]: k["reason"] for k in skipped}
        self.assertIn("cut from its plate", why["location:alcove_left"])
        by = {r.id: r for r in R.series_refs(s)}
        self.assertIsNone(R.cut_not_drawn(by["location:alcove"]))

    def test_a_master_only_its_crop_uses_is_still_made(self):
        """A shot names the crop, never its master: the master is what the crop is cut from, so
        generate missing makes it (2026-12-20: Pickett Hollow's sheriff office)."""
        from unittest import mock
        from seriesmith import refs as R
        os.remove(self.master)
        s = R.load_series(self.ep)
        use = {"location:alcove_left": {"proxy": ["sh010"], "final": ["sh010"]}}
        with mock.patch.object(R, "used_by", lambda s, refs: use):
            todo, skipped = R.missing_series(s, "final")
        self.assertEqual([r.id for r, _ in todo], ["location:alcove"])
        self.assertIn("cut from its plate", {k["ref"]: k["reason"] for k in skipped}["location:alcove_left"])
        with mock.patch.object(R, "used_by", lambda s, refs: {}):
            self.assertEqual(R.missing_series(s, "final")[0], [])          # nothing used: nothing made

    def test_refs_all_lists_the_master_not_its_crop(self):
        import subprocess
        os.remove(self.master)
        r = subprocess.run([sys.executable, "-m", "seriesmith.kreagen", "--project-root", self.ep,
                            "--all", "--list", "--comfy", "http://127.0.0.1:0", "--no-workflow"],
                           capture_output=True, text=True, encoding="utf-8",
                           env=dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("alcove.png", r.stdout)
        self.assertNotIn("alcove_left.png", r.stdout)


class MakeTest(_Episode):
    def test_made_then_current(self):
        from PIL import Image
        self.assertEqual(self.status(), [("alcove_left", "made")])
        with Image.open(self.crop) as im:
            self.assertEqual(im.size, (160, 90))
            self.assertEqual(im.getpixel((10, 45)), (255, 0, 0))   # the left part, closer
        self.assertEqual(self.status(), [("alcove_left", "current")])

    def test_made_again_when_the_master_changes(self):
        from PIL import Image
        self.status()
        Image.new("RGB", (160, 90), "blue").save(self.master)
        self.assertEqual(self.status(), [("alcove_left", "made")])

    def test_made_again_when_the_crop_changes(self):
        self.status()
        self.write(cfg(zoom=2.5))
        self.assertEqual(self.status(), [("alcove_left", "made")])

    def test_yours_is_kept(self):
        from PIL import Image
        self.status()
        Image.new("RGB", (160, 90), "green").save(self.crop)    # made by hand, or an edit
        self.write(cfg(zoom=2.5))
        self.assertEqual(self.status(), [("alcove_left", "yours")])
        with Image.open(self.crop) as im:
            self.assertEqual(im.getpixel((10, 10)), (0, 128, 0))

    def test_waiting_for_the_master(self):
        os.remove(self.master)
        got = PL.make_crops(self.ep)
        self.assertEqual(got[0]["status"], "waiting")
        self.assertFalse(os.path.exists(self.crop))

    def test_the_edit_instruction(self):
        from seriesmith import refs as R
        s = R.load_series(self.ep)
        ref = next(r for r in R.series_refs(s) if r.id == "location:alcove_left")
        got = R.built_prompt(s, ref, refs=[{"role": "plate", "path": self.master}])
        self.assertIn("left part of this place 1.6 times closer", got)

    def test_listed_as_a_crop(self):
        from seriesmith import refs as R
        s = R.load_series(self.ep)
        by = {r.id: r for r in R.series_refs(s)}
        got = R.ref_json(s, by["location:alcove_left"])
        self.assertEqual((got["of"], got["crop"], got["zoom"]), ("alcove", "left", 1.6))
        self.assertNotIn("crop", R.ref_json(s, by["location:alcove"]))


class _Out:
    def __init__(self, color, size=(320, 180)):
        self.type, self.name, self.node = "image", "crop_00001_.png", "save"
        self.color, self.size = color, size

    def save(self, path):
        from PIL import Image
        Image.new("RGB", self.size, self.color).save(path)
        return path


class _Run:
    def __init__(self, out):
        self.out, self.error = out, None

    def outputs(self):
        return [self.out]


class UpscaleTest(_Episode):
    def backend(self, unets=(PL.KANDINSKY,), vaes=("ae.safetensors",), ups=("a.pth",), node=True):
        def combo(field, names):
            return {"input": {"required": {field: [list(names)]}}}
        info = {"UNETLoader": combo("unet_name", unets), "VAELoader": combo("vae_name", vaes),
                "UpscaleModelLoader": combo("model_name", ups)}
        if node:
            info[PL.KANDINSKY_NODE] = {}
        return type("B", (), {"object_info": lambda self: info})()

    def test_pick(self):
        # Kandinsky ImageSR (compared 2026-12-21: RealESRGAN smeared mist and crushed shadows),
        # found in a subfolder too; an upscale model only when it's named
        k = {"model": PL.KANDINSKY, "file": PL.KANDINSKY, "vae": "ae.safetensors"}
        self.assertEqual(PL.pick(self.backend()), k)
        self.assertEqual(PL.pick(self.backend(unets=["sr\\" + PL.KANDINSKY], vaes=["flux/ae.safetensors"])),
                         dict(k, file="sr\\" + PL.KANDINSKY, vae="flux/ae.safetensors"))
        self.assertEqual(PL.pick(self.backend(unets=[]), "a.pth"), {"model": "a.pth"})
        self.assertEqual(PL.pick(object()), k)                       # it can't say: the job will
        with self.assertRaises(ValueError):
            PL.pick(self.backend(), "b.pth")

    def test_pick_says_what_is_missing(self):
        with self.assertRaises(ValueError) as cm:
            PL.pick(self.backend(unets=["other.safetensors"]))
        self.assertIn(PL.KANDINSKY, str(cm.exception))
        self.assertNotIn("ae.safetensors", str(cm.exception))
        self.assertIn("Features", str(cm.exception))
        with self.assertRaises(ValueError) as cm:
            PL.pick(self.backend(vaes=[]))
        self.assertIn("ae.safetensors", str(cm.exception))
        with self.assertRaises(ValueError) as cm:
            PL.pick(self.backend(node=False))
        self.assertIn("update ComfyUI", str(cm.exception))

    def test_the_kandinsky_graph(self):
        c = {"size": (1350, 760), "want": {"zoom": 2.2}}
        g = PL.job_graph(__file__, {"model": PL.KANDINSKY, "file": "sr/k", "vae": "v"}, c)
        self.assertEqual((g["size"]["inputs"]["width"], g["size"]["inputs"]["height"]), (1360, 768))
        self.assertEqual((g["merge"]["inputs"]["final_width"], g["merge"]["inputs"]["final_height"]), (1360, 768))
        self.assertEqual(g["sigmas"]["inputs"], {"scale": 2.2, "creativity": 0.0})
        self.assertEqual((g["model"]["inputs"]["unet_name"], g["vae"]["inputs"]["vae_name"]), ("sr/k", "v"))
        self.assertEqual(g["tiles"]["inputs"]["overlap"], g["merge"]["inputs"]["overlap"])
        from seriesmith import features as FT
        self.assertEqual({n["class_type"] for n in g.values()} - FT.CORE_CLASSES, set())
        g = PL.job_graph(__file__, {"model": "a.pth"}, c)                # one asked for by name
        self.assertEqual(g["model"]["inputs"]["model_name"], "a.pth")

    def test_steppe(self):
        # Steppe 2.0, by its upscaler's file: its nodes asked of the backend, its files not (its
        # loaders list them whether there or not); compared 2026-12-21 against Kandinsky
        from PIL import Image
        from seriesmith import features as FT
        base, one = list(PL.STEPPE)
        info = {PL.STEPPE_NODE: {}}
        b = type("B", (), {"object_info": lambda self: info})()
        self.assertEqual(PL.pick(b, base), {"model": base, "steppe": base, "vae": PL.STEPPE_VAE})
        self.assertEqual(PL.part_side(PL.pick(b, base)), 8)
        self.assertEqual(PL.part_side({"model": PL.KANDINSKY, "file": "k", "vae": "v"}), 1)
        with self.assertRaises(ValueError) as cm:
            PL.pick(self.backend(), one)
        self.assertIn("Features", str(cm.exception))
        PL.make_crops(self.ep)
        c = PL.crop_of(self.ep, "alcove_left")
        self.assertEqual(PL.part_size(c), (100, 56))
        part = PL.stage_part(c, 8)                     # padded to sides of 8, the edge repeated
        try:
            with Image.open(part) as im:
                self.assertEqual(im.size, (104, 56))
                self.assertEqual(im.getpixel((103, 10)), im.getpixel((99, 10)))
        finally:
            os.remove(part)
        for name, scale, fit in ((base, 2, "bicubic"), (one, 4, "lanczos")):
            g = PL.job_graph(__file__, PL.pick(b, name), dict(c, size=(300, 160)))
            ups = [k for k in g if k.startswith("up")]
            self.assertEqual(len(ups), len(PL.STEPPE[name]["passes"]))
            self.assertEqual((g["cut"]["inputs"]["width"], g["cut"]["inputs"]["height"]), (100 * scale, 56 * scale))
            self.assertEqual(g["fit"]["inputs"]["upscale_method"], fit)
            self.assertEqual(g["model"]["inputs"]["model_name"], name)
            self.assertEqual(g["save"]["inputs"]["images"], ["fit", 0])
            pack = set(FT.PACKS["ComfyUI-Steppe"]["classes"])
            self.assertEqual({n["class_type"] for n in g.values()} - FT.CORE_CLASSES - pack, set())
        PL.collect_upscale(self.ep, c, base, _Run(_Out("blue")), "succeeded", 0)
        from seriesmith import refs as R
        self.assertEqual(R._crop_upscaled(self.crop), {"upscaled": base, "creativity": None})

    def test_the_part_and_the_graph(self):
        from PIL import Image
        PL.make_crops(self.ep)
        c = PL.crop_of(self.ep, "alcove_left")
        part = PL.stage_part(c)
        try:
            with Image.open(part) as im:
                self.assertEqual(im.size, (100, 56))           # 160x90 at 1.6: not enlarged
            g = PL.upscale_graph(part, "4x-UltraSharp.pth", 160, 90)
        finally:
            os.remove(part)
        self.assertEqual(g["model"]["inputs"]["model_name"], "4x-UltraSharp.pth")
        self.assertEqual((g["fit"]["inputs"]["width"], g["fit"]["inputs"]["height"]), (160, 90))
        self.assertEqual(g["save"]["inputs"]["images"], ["fit", 0])

    def test_creativity(self):
        from unittest import mock
        from seriesmith import api as A, refs as R
        c = {"size": (160, 90), "want": {"zoom": 1.6}}
        k = {"model": PL.KANDINSKY, "file": "k", "vae": "v"}
        self.assertEqual(PL.job_graph(__file__, k, c, 8)["sigmas"]["inputs"]["creativity"], 8.0)
        PL.make_crops(self.ep)
        PL.collect_upscale(self.ep, PL.crop_of(self.ep, "alcove_left"), PL.KANDINSKY, _Run(_Out("blue")),
                           "succeeded", 6)
        self.assertEqual(R._crop_upscaled(self.crop), {"upscaled": PL.KANDINSKY, "creativity": 6})
        self.assertEqual(R._crop_upscaled(None), {"upscaled": None, "creativity": None})
        ctx = mock.Mock()
        ctx.runner.enqueue_crop_upscale.return_value = "j1"
        with mock.patch.object(A, "check_ep", lambda ctx, ep: ep), \
                mock.patch.object(A, "_opt_backend", lambda ctx, body: None):
            def post(**kw):
                return A.post_refs_upscale_crop(ctx, {"ep": self.ep, "crops": ["alcove_left"], **kw})
            self.assertEqual(post(creativity=8)[1]["queued"], [{"id": "alcove_left", "job": "j1"}])
            ctx.runner.enqueue_crop_upscale.assert_called_with(self.ep, "alcove_left", "local", None, 8)
            post()
            ctx.runner.enqueue_crop_upscale.assert_called_with(self.ep, "alcove_left", "local", None, 0)
            for bad in ({"creativity": 9}, {"creativity": -1}, {"creativity": True}, {"creativity": "4"},
                        {"creativity": 4, "model": "a.pth"}):
                with self.assertRaises(A.ApiError, msg=bad):
                    post(**bad)

    def test_collected_then_current(self):
        from PIL import Image
        PL.make_crops(self.ep)
        c = PL.crop_of(self.ep, "alcove_left")
        PL.collect_upscale(self.ep, c, "4x-UltraSharp.pth", _Run(_Out("blue")), "succeeded")
        with Image.open(self.crop) as im:
            self.assertEqual(im.size, (160, 90))             # back to the plate's size
            self.assertEqual(im.getpixel((5, 5)), (0, 0, 255))
        self.assertEqual(PL.upscaled(self.crop), "4x-UltraSharp.pth")
        got = PL.make_crops(self.ep)[0]
        self.assertEqual((got["status"], got["upscaled"]), ("current", "4x-UltraSharp.pth"))

    def test_stretched_again_when_the_master_changes(self):
        from PIL import Image
        PL.make_crops(self.ep)
        c = PL.crop_of(self.ep, "alcove_left")
        PL.collect_upscale(self.ep, c, "4x-UltraSharp.pth", _Run(_Out("blue")), "succeeded")
        Image.new("RGB", (160, 90), "green").save(self.master)
        self.assertEqual(self.status(), [("alcove_left", "made")])
        self.assertIsNone(PL.upscaled(self.crop))

    def test_not_kept_when_the_crop_changed_meanwhile(self):
        PL.make_crops(self.ep)
        c = PL.crop_of(self.ep, "alcove_left")
        self.write(cfg(zoom=2.5))
        with self.assertRaises(RuntimeError):
            PL.collect_upscale(self.ep, c, "x.pth", _Run(_Out("blue")), "succeeded")

    def test_never_over_yours(self):
        from PIL import Image
        PL.make_crops(self.ep)
        c = PL.crop_of(self.ep, "alcove_left")
        Image.new("RGB", (160, 90), "green").save(self.crop)
        with self.assertRaises(RuntimeError):
            PL.collect_upscale(self.ep, c, "x.pth", _Run(_Out("blue")), "succeeded")
        with Image.open(self.crop) as im:
            self.assertEqual(im.getpixel((5, 5)), (0, 128, 0))

    def test_a_failed_run(self):
        PL.make_crops(self.ep)
        c = PL.crop_of(self.ep, "alcove_left")
        with self.assertRaises(RuntimeError):
            PL.collect_upscale(self.ep, c, "x.pth", _Run(_Out("blue")), "failed")

    def test_listed_upscaled(self):
        from seriesmith import refs as R
        PL.make_crops(self.ep)
        c = PL.crop_of(self.ep, "alcove_left")
        s = R.load_series(self.ep)
        ref = next(r for r in R.series_refs(s) if r.id == "location:alcove_left")
        self.assertIsNone(R.ref_json(s, ref)["upscaled"])
        PL.collect_upscale(self.ep, c, "4x-UltraSharp.pth", _Run(_Out("blue")), "succeeded")
        s = R.load_series(self.ep)
        ref = next(r for r in R.series_refs(s) if r.id == "location:alcove_left")
        self.assertEqual(R.ref_json(s, ref)["upscaled"], "4x-UltraSharp.pth")

    def test_a_listing_repeats_nothing(self):
        """A long show's Refs tab took half a minute: each crop's picture was read whole
        and each place looked the episode's checks up again."""
        from unittest import mock
        from seriesmith import refs as R, takes as T
        PL.make_crops(self.ep)
        with mock.patch.object(PL.F, "file_digest", side_effect=AssertionError("read whole")):
            self.assertIsNone(PL.upscaled(self.crop))            # stretched: its record says so
        s = R.load_series(self.ep)
        with mock.patch.object(R, "_place_checks_of", return_value=({}, {})) as looked:
            with T.one_look():
                for r in R.series_refs(s):
                    R.ref_json(s, r)
        self.assertEqual(looked.call_count, 1)

    def test_take_numbers(self):
        from seriesmith import refs as R
        ref = next(r for r in R.series_refs(R.load_series(self.ep)) if r.id == "location:alcove_left")
        b = R.take_base(ref, None)
        files = dict.fromkeys([f"{b}_t02.json", f"{b}_t02.png", f"{b}_t11.png", f"{b}_t3x.png",
                               f"{b}_pano_t04.png", f"x{b}_t05.png", f"{b}_t06.png.tmp"])
        self.assertEqual(R.take_numbers(ref, None, files), [2, 11])


if __name__ == "__main__":
    unittest.main()


class UndescribedTest(unittest.TestCase):
    """A close shot with no one named on a crop with no description of its own (build.undescribed):
    it names the place by the master's first clause, the room, not the thing. Warned, and listed
    on the crop's row; a crop with its own description, a shot with someone in it, or a medium
    isn't."""

    def story(self, c):
        from seriesmith.core import ir
        def shot(i, size, plate, cast=()):
            return ir.Shot(id=i, cast=list(cast), size=size, plate=plate)
        return ir.Episode(id="ep01", title="T", sequences=[ir.Sequence(id="sq01", location="alcove", shots=[
            shot("sh010", "ecu", "alcove_left"), shot("sh020", "cu", "alcove_left", ["ada"]),
            shot("sh030", "ms", "alcove_left"), shot("sh040", "cu", "alcove"),
            shot("sh050", "mcu", "alcove_left")])])

    def test_which_shots(self):
        from seriesmith import build as B
        c = SC.series_config_from(cfg())
        self.assertEqual(B.undescribed(self.story(c), c), {"alcove_left": [("sh010", "ecu"), ("sh050", "mcu")]})
        w = B.undescribed_warnings(self.story(c), c)
        self.assertEqual(len(w), 1)
        self.assertIn("location 'alcove_left': sh010 (ecu), sh050 (mcu) hold on a detail of it", w[0])
        self.assertIn("'alcove''s first clause", w[0])

    def test_its_own_description_quiets_it(self):
        from seriesmith import build as B
        c = SC.series_config_from(cfg(description="close on the drinks machine, its lit buttons"))
        self.assertEqual(B.undescribed(self.story(c), c), {})


class UncroppedTest(unittest.TestCase):
    """Medium and close shots on a wide place's whole plate (build.uncropped): warned, and
    listed on the place's row; a crop, a place marked `framing`, an insert or a wide isn't."""


    def test_framing_checked(self):
        c = cfg()
        c["locations"]["alcove"]["framing"] = "tight"
        with self.assertRaises(ValueError):
            SC.series_config_from(c)
        c["locations"]["alcove"]["framing"] = "close"
        SC.series_config_from(c)

    def test_which_shots(self):
        from seriesmith import build as B
        from seriesmith.core import ir
        c = cfg()
        c["locations"]["door"] = {"description": "a green door", "plate": "../refs/_bg/door.png",
                                  "framing": "close"}
        c = SC.series_config_from(c)
        def shot(i, size, plate=""):
            return ir.Shot(id=i, cast=["ada"], size=size, plate=plate)
        story = ir.Episode(id="ep01", title="T", sequences=[ir.Sequence(id="sq01", location="alcove", shots=[
            shot("sh010", "ws"), shot("sh020", "ms"), shot("sh030", "cu", "alcove_left"),
            shot("sh040", "ecu"), shot("sh050", "mcu", "door"), shot("sh060", "medium close")])])
        self.assertEqual(B.uncropped(story, c), {"alcove": [("sh020", "ms"), ("sh060", "mcu")]})
        w = B.uncropped_warnings(story, c)
        self.assertEqual(len(w), 1)
        self.assertIn("location 'alcove': sh020 (ms), sh060 (mcu) play on its whole plate", w[0])
