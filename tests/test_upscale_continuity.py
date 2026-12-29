"""
A continuity shot's upscale (upscale.set_continuity): its take started from
the previous shot's last low-res frame, so its upscale starts from that shot's
UPSCALED last frame (kept by H3SaveUpscale's `last_frame`, read when it runs by
H3LoadTakeFrame), and the two upscales meet on one picture instead of jumping
in colour at the cut. Master queues a source before the shot that continues it.
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
from seriesmith import master as M  # noqa: E402
from seriesmith import takes as T  # noqa: E402
from seriesmith import upscale as U  # noqa: E402
import test_phase13 as P13  # noqa: E402
from test_api import ApiTest  # noqa: E402


class GraphTest(ApiTest):
    final_take = P13.UpscaleTest.final_take
    base = P13.UpscaleTest.base

    def test_every_upscale_keeps_its_last_frame(self):
        t = self.final_take()
        g = U.upscale_graph(self.base(), U.plan_upscale(self.ep, t))
        self.assertTrue(g["up_save"]["inputs"]["last_frame"].endswith(".up_last.png"))
        self.assertEqual(os.path.normpath(os.path.join(self.ep, g["up_save"]["inputs"]["last_frame"])),
                         os.path.normpath(t.paths.up_last))

    def test_a_continuity_shot_starts_from_the_sources_upscale(self):
        src = self.final_take("sh010")
        t = self.final_take("sh020")
        with mock.patch.object(U, "continuity_source", return_value=(src, "h3pipe/low.png")):
            up = U.plan_upscale(self.ep, t)
        self.assertIs(up.first_from, src)
        self.assertTrue(any("sh010 t01's upscaled last frame" in n for n in up.notes))
        self.assertEqual(U.settings_of(up)["first_from"], "sh010 t01")
        g = {"7": {"class_type": "LoadImage", "inputs": {"image": "h3pipe/low.png"}},
             "8": {"class_type": "LoadImage", "inputs": {"image": "h3pipe/last.png"}}}
        U.continuity_frame(g, up)
        self.assertEqual(g["7"]["class_type"], "H3LoadTakeFrame")
        self.assertEqual(g["7"]["inputs"]["fallback"], "h3pipe/low.png")
        self.assertTrue(g["7"]["inputs"]["image_file"].endswith("sh010_t01.up_last.png"))
        self.assertEqual(g["8"]["class_type"], "LoadImage")          # the last keyframe is left

    def recorded_take(self, shot="sh020", **fields):
        """A take's record as a queued render writes it: no `inputs`, its keyframe in `refs`."""
        t = self.final_take(shot)
        rel = os.path.join("refs", "shots", shot, "first.png")
        path = os.path.join(self.ep, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(b"a picture")
        T.update_sidecar(t.paths.sidecar, refs=[
            {"role": "first", "path": rel, "sha1": T.file_sha1(path)},
            {"role": "last", "path": "refs/shots/gone/last.png", "sha1": None}], **fields)
        return T.get_take(self.ep, "final", shot, t.take), path, rel

    def test_a_queued_renders_record_finds_its_source(self):
        src = self.final_take("sh010")
        t, _, _ = self.recorded_take(continuity={"shot": "sh010", "take": src.take, "pass": "final"})
        self.assertNotIn("inputs", t.sidecar)
        up = U.plan_upscale(self.ep, t)
        self.assertEqual((up.first_from.shot, up.first_from.take), ("sh010", src.take))
        self.assertTrue(up.first_fallback.startswith("seriesmith/"))
        self.assertTrue(any("sh010 t01's upscaled last frame" in n for n in up.notes))

    def test_a_queued_renders_keyframe_comes_back_for_the_upscale(self):
        from seriesmith import finishing as F
        t, path, _ = self.recorded_take()
        want = {"first": f"seriesmith/{T.file_sha1(path)[:20]}.png"}
        self.assertEqual(T.recorded_inputs(t.sidecar, self.ep), want)
        job = U.take_job(U.plan_upscale(self.ep, t))
        self.assertEqual(job.inputs, want)
        self.assertEqual(F.take_input_files(t, self.ep), {want["first"]: path})

    def test_a_replaced_keyframe_isnt_this_takes(self):
        t, path, _ = self.recorded_take()
        with open(path, "wb") as f:
            f.write(b"another picture")
        self.assertEqual(T.recorded_inputs(t.sidecar, self.ep), {})

    def test_unless_the_render_cut_it_itself(self):
        src = self.final_take("sh010")
        t, path, _ = self.recorded_take(continuity={"shot": "sh010", "take": src.take, "pass": "final"})
        with open(path, "wb") as f:
            f.write(b"cut again as it started")
        self.assertIn("first", T.recorded_inputs(t.sidecar, self.ep))

    def test_a_source_in_another_pass_isnt_followed(self):
        t, _, _ = self.recorded_take(continuity={"shot": "sh010", "take": 1, "pass": "proxy"})
        self.assertIsNone(U.plan_upscale(self.ep, t).first_from)

    def test_no_source_no_change(self):
        t = self.final_take()
        with mock.patch.object(U, "continuity_source", return_value=None):
            up = U.plan_upscale(self.ep, t)
        self.assertIsNone(up.first_from)
        self.assertNotIn("first_from", U.settings_of(up))


class OrderTest(unittest.TestCase):
    def row(self, shot, target, src=None):
        take = SimpleNamespace(shot=shot, take=1)
        job = SimpleNamespace(take=take, first_from=src, method="latent", target=SimpleNamespace(id=target),
                              then_method="pixel", then_model="", seedvr2_model="", pixel_model="")
        return SimpleNamespace(job=job, shot=shot)

    def test_target_order_puts_a_continuation_after_its_source(self):
        a = self.row("sh010", "minimax_h3_fl2va")
        b = self.row("sh020", "minimax_h3_ref2va")
        c = self.row("sh030", "minimax_h3_fl2va", src=b.job.take)       # continues sh020
        out = M.in_order([a, b, c], "target")
        shots = [r.shot for r in out]
        self.assertLess(shots.index("sh020"), shots.index("sh030"))
        self.assertEqual(M.in_order([a, b, c], "cut"), [a, b, c])


class MasterRemakeTest(unittest.TestCase):
    """Master makes a continuity shot's upscale again when it started from the
    low-res keyframe: a re-sample only, since a pixel upscale has no keyframe."""

    def run_rows(self, record):
        take = SimpleNamespace(shot="sh170", take=4)
        src = SimpleNamespace(shot="sh160", take=2)
        row = SimpleNamespace(take=take, shot="sh170", status="ok", why="", job=None)
        plan = SimpleNamespace(rows=[row], root="ep", face_shots=())
        job = SimpleNamespace(action="queue", why="")
        with mock.patch.object(U, "chain_source", return_value=None), \
             mock.patch.object(U, "continuity_source", return_value=(src, "low.png")), \
             mock.patch.object(U, "kept", return_value=False), \
             mock.patch.object(T, "upscale_of", return_value=record), \
             mock.patch.object(U, "recipe_for", return_value={}), \
             mock.patch.object(U, "plan_upscale", return_value=job):
            M.continuity_rows(plan, {}, {}, None, {}, False)
        return row

    def test_a_resample_from_the_keyframe_is_made_again(self):
        row = self.run_rows({"mode": "resample", "recipe": {"method": "latent"}})
        self.assertEqual(row.status, "upscale")
        self.assertIn("sh160's upscaled last frame", row.why)

    def test_a_resample_from_the_upscaled_frame_is_kept(self):
        row = self.run_rows({"mode": "resample", "recipe": {"first_from": "sh160 t02"}})
        self.assertEqual(row.status, "ok")

    def test_a_pixel_upscale_is_kept(self):
        row = self.run_rows({"mode": "pixel", "recipe": {"method": "pixel"}})
        self.assertEqual(row.status, "ok")


class MasterWarningsTest(unittest.TestCase):
    def test_what_assemble_warned_about_reaches_the_master(self):
        out = ("  sound: the mix\n  ! sound: diner's ambience bed is t02, picked automatically\n"
               "  ! sound: sh140's voice stem is missing\n  ! sound: sh140's voice stem is missing\n"
               "  -> x.mp4\n")
        self.assertEqual(M.warnings_of(out), ["sound: diner's ambience bed is t02, picked automatically",
                                              "sound: sh140's voice stem is missing"])


class NodeTest(unittest.TestCase):
    def setUp(self):
        try:
            import torch  # noqa: F401
            from PIL import Image  # noqa: F401
        except ImportError as e:
            self.skipTest(f"needs torch and PIL: {e}")
        import importlib
        self.N = importlib.import_module("comfy_nodes.upscale")
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)

    def test_a_kept_frame_is_the_upscales_last_picture(self):
        """Reading it back is ComfyUI's LoadImage (finishing.py puts it in)."""
        import torch
        from PIL import Image
        frame = torch.zeros(4, 6, 3)
        frame[..., 0] = 1.0
        path = os.path.join(self._tmp.name, "renders", "sh010_t01.up_last.png")
        self.N.save_frame(frame, path)
        with Image.open(path) as im:
            self.assertEqual(im.size, (6, 4))
            self.assertEqual(im.convert("RGB").getpixel((0, 0)), (255, 0, 0))


if __name__ == "__main__":
    unittest.main()
