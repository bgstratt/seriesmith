"""
P5: a location's camera tour (tour.py) and a character's views turned from
one it has (refs.plan_edit `from_view` / `turn`).

The tour's ComfyUI run and its stills step are faked: the graph it queues,
what it refuses, and what happens to its holds (takes of the location's
`tour` view, never picked there, copied into an angle as a candidate) are
what is checked.
"""
from __future__ import annotations

import json
import os
import random
import shutil
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

from seriesmith import refs as R  # noqa: E402
from seriesmith import tour as TOUR  # noqa: E402
from seriesmith import ff as FF  # noqa: E402
from test_render import png_bytes  # noqa: E402

FIXTURE = os.path.join(HERE, "fixtures", "kitchen_sink")


class FakeComfy:
    def __init__(self, video: bytes = b"mp4"):
        self.queued, self.uploaded, self.video = [], [], video

    def upload_input(self, path, name):
        self.uploaded.append(name)
        return name

    def queue(self, g):
        self.queued.append(g)
        return f"pid{len(self.queued)}"

    def wait(self, pid, timeout):
        return {"92": {"images": [{"filename": "tour_00001.mp4", "subfolder": "h3pipe/tours",
                                   "type": "output"}]}}

    def view(self, f):
        return self.video


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.ep = os.path.join(self._tmp.name, "ks01")
        os.makedirs(self.ep)
        with open(os.path.join(FIXTURE, "series.json"), encoding="utf-8") as fh:
            c = json.load(fh)
        c["locations"]["kitchen_on_sink"] = {"of": "kitchen", "description": "the sink",
                                             "plate": "refs/_bg/kitchen_on_sink.png"}
        with open(os.path.join(self.ep, "series.json"), "w", encoding="utf-8") as fh:
            json.dump(c, fh)
        shutil.copy(os.path.join(FIXTURE, "script.md"), os.path.join(self.ep, "ks01.md"))
        from seriesmith import edit as E
        self.assertTrue(E.build_episode(self.ep)["ok"])
        s = R.load_series(self.ep)
        self.png = os.path.join(self._tmp.name, "p.png")
        with open(self.png, "wb") as fh:
            fh.write(png_bytes(1344, 768))
        kitchen = R.find_ref(s, "location:kitchen")
        R.pick_take(s, kitchen, None, R.import_take(s, kitchen, None, self.png).take)
        ada = R.find_ref(s, "subject:ada")
        R.pick_take(s, ada, "01_threequarter", R.import_take(s, ada, "01_threequarter", self.png).take)
        self.s = R.load_series(self.ep)

    def tearDown(self):
        self._tmp.cleanup()


class TourTest(Base):
    def tour(self, move="turn left and hold", found=None, mode="node", seconds=6.0):
        """One tour on seriesmith's queue (Runner.enqueue_tour), its backend
        playing the graph (FakeComfy `mode`), its holds `found`: the sidecar."""
        from test_render import FakeComfy as Played, settle
        c = Played()
        self.addCleanup(c.close)
        c.mode = mode
        ref = R.find_ref(self.s, "location:kitchen")
        with mock.patch.object(TOUR, "find_holds", return_value=found or {"fps": 24, "holds": []}):
            ((side, g),) = TOUR.plan_tours(self.s, ref, move, None, seconds)
            n, qid = c.runner.enqueue_tour(self.s, ref, side, g, "local")
            settle(c.runner)
        return next(d for d in TOUR.list_tours(ref) if d["tour"] == n)

    def test_the_graph_gets_the_frame_move_length_and_seed(self):
        ref = R.find_ref(self.s, "location:kitchen")
        ((side, g),) = TOUR.plan_tours(self.s, ref, "The camera turns left and holds", None, 5)
        by = {v["class_type"]: v["inputs"] for v in g.values()}
        self.assertIsNone(by["LoadImage"]["image"])     # the plate, put in as it's queued
        self.assertTrue(by["MiniMaxH3ImageToVideo"]["prompt"].startswith(
            "The camera turns left and holds. Nothing in the place moves"))
        self.assertEqual(by["PrimitiveFloat"]["value"], 5.0)
        self.assertEqual(by["RandomNoise"]["noise_seed"], side["seed"])
        self.assertEqual((side["status"], side["comfy_prompt_id"]), ("queued", None))
        self.assertEqual([d["tour"] for d in TOUR.list_tours(ref)], [1])

    def test_the_series_tour_size_sets_the_graphs_size(self):
        ref = R.find_ref(self.s, "location:kitchen")
        ((side, g),) = TOUR.plan_tours(self.s, ref, "The camera turns left and holds", None, 5)
        self.assertIn("ImageScaleToTotalPixels", {v["class_type"] for v in g.values()})
        self.assertNotIn("size", side)
        self.s.series_cfg.setdefault("refs", {})["tour_size"] = "2690x1536"
        ((side, g),) = TOUR.plan_tours(self.s, ref, "The camera turns left and holds", None, 5)
        by = {v["class_type"]: v["inputs"] for v in g.values()}
        self.assertNotIn("ImageScaleToTotalPixels", by)
        # onto H3's 16-pixel cells, the frame cropped to the shape
        self.assertEqual((by["ImageScale"]["width"], by["ImageScale"]["height"], by["ImageScale"]["crop"]),
                         (2688, 1536, "center"))
        self.assertEqual(side["size"], [2690, 1536])
        # the size node still feeds the video's width and height
        scale_id = next(k for k, v in g.items() if v["class_type"] == "ImageScale")
        size_node = next(v for v in g.values() if v["class_type"] == "GetImageSize")
        self.assertEqual(size_node["inputs"]["image"], [scale_id, 0])

    def test_tour_steps_other_than_the_turbos_render_the_full_model(self):
        ref = R.find_ref(self.s, "location:kitchen")
        self.s.series_cfg.setdefault("refs", {})["tour_steps"] = 20
        ((side, g),) = TOUR.plan_tours(self.s, ref, "The camera turns left and holds", None, 5)
        by = {v["class_type"]: v["inputs"] for v in g.values()}
        self.assertNotIn("LoraLoaderModelOnly", by)
        self.assertEqual((by["BasicScheduler"]["steps"], by["KSamplerSelect"]["sampler_name"]),
                         (20, "res_multistep"))
        unet = next(k for k, v in g.items() if v["class_type"] == "UNETLoader")
        self.assertEqual(by["BlockSparseAttention"]["model"], [unet, 0])     # rewired past the LoRA
        self.assertEqual(side["steps"], 20)
        self.s.series_cfg["refs"]["tour_steps"] = 8                    # the turbo's own: kept
        ((side, g),) = TOUR.plan_tours(self.s, ref, "The camera turns left and holds", None, 5)
        self.assertIn("LoraLoaderModelOnly", {v["class_type"] for v in g.values()})
        for bad in (0, 99, "20", True):
            self.s.series_cfg["refs"]["tour_steps"] = bad
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "tour_steps"):
                TOUR.plan_tours(self.s, ref, "The camera turns left and holds", None, 5)

    def test_what_is_refused(self):
        ref = R.find_ref(self.s, "location:kitchen")
        for args, why in ((("", 6, 1), "needs a move"), (("go", 30, 1), "seconds"),
                          (("go", 6, 9), "count")):
            with self.subTest(args=args), self.assertRaisesRegex(TOUR.TourError, why):
                TOUR.check_request(ref, *args)
        with self.assertRaisesRegex(TOUR.TourError, "not a location"):
            TOUR.check_request(R.find_ref(self.s, "subject:ada"), "go", 6, 1)
        with self.assertRaisesRegex(TOUR.TourError, "no live plate"):
            TOUR.check_request(R.find_ref(self.s, "location:kitchen_on_sink"), "go", 6, 1)

    def test_holds_land_on_the_tour_view_and_copy_into_an_angle(self):
        ref = R.find_ref(self.s, "location:kitchen")
        holds_dir = os.path.join(self._tmp.name, "holds")
        os.makedirs(holds_dir)
        found = {"fps": 24, "holds": []}
        for k in (1, 2):
            p = os.path.join(holds_dir, f"hold_{k:02d}.png")
            shutil.copy(self.png, p)
            found["holds"].append({"hold": k, "start": k - 1.0, "end": k - 0.5, "frame": k,
                                   "sharpness": 1.0, "path": p})
        side = self.tour(found=found)
        self.assertEqual(side["status"], "ok", side.get("error"))
        self.assertEqual(len(side["holds"]), 2)
        js = R.ref_json(self.s, ref)
        self.assertEqual([t["take"] for t in js["tour_holds"]], side["holds"])
        self.assertEqual(js["tours"][0]["status"], "ok")
        with self.assertRaisesRegex(R.RefError, "isn't picked where it is"):
            R.pick_take(self.s, ref, R.TOUR_VIEW, side["holds"][1])
        angle = R.find_ref(self.s, "location:kitchen_on_sink")
        t = R.copy_take(self.s, ref, R.TOUR_VIEW, side["holds"][1], angle)
        self.assertEqual(t.sidecar["copied_from"]["source"], "tour")
        self.assertIn("tour t01 hold 2", t.sidecar["note"])

    def test_a_failed_tour_says_why(self):
        side = self.tour(mode="error")
        self.assertEqual(side["status"], "failed")
        self.assertIn("boom", side["error"])


class TourQueueTest(Base):
    """A tour on seriesmith's queue (Runner.enqueue_tour), on the fake backend:
    the plate goes up as the LoadImage, and the video that comes back is kept
    and its holds found."""

    def test_a_queued_tour_uploads_its_plate_and_keeps_its_holds(self):
        import time
        from seriesmith import takes as T
        from seriesmith.backends import File
        from seriesmith.backends.fake import FakeBackend
        from seriesmith.queue import Queue
        from seriesmith.runner import Runner

        fb = FakeBackend("local", "local", outputs=lambda g: {"92": [("tour_00001.mp4", "video", b"mp4")]})
        events = []
        runner = Runner(Queue(), {"local": fb}, emit=lambda e, d: events.append((e, d)))
        self.addCleanup(setattr, T, "MANAGED", None)
        ref = R.find_ref(self.s, "location:kitchen")
        found = {"fps": 24, "holds": [{"hold": 1, "start": 0.0, "end": 0.5, "frame": 3,
                                       "sharpness": 1.0, "path": self.png}]}
        from seriesmith.core import fileio as F
        replace = F.replace

        def one_drive(src, dst):
            # a rename can't cross drives (the system temp on C:, the project on F:): every
            # file is moved into place from its own folder
            if os.path.dirname(os.path.abspath(src)) != os.path.dirname(os.path.abspath(dst)):
                raise OSError(17, "The system cannot move the file to a different disk drive")
            replace(src, dst)
        with mock.patch.object(TOUR, "find_holds", return_value=found), \
                mock.patch.object(F, "replace", side_effect=one_drive):
            ((side, g),) = TOUR.plan_tours(self.s, ref, "turn left and hold", None)
            n, qid = runner.enqueue_tour(self.s, ref, side, g, "local")
            end = time.time() + 15
            while runner.queue.jobs[qid].status not in ("succeeded", "failed") and time.time() < end:
                time.sleep(0.02)
        job = runner.queue.jobs[qid]
        self.assertEqual(job.status, "succeeded", (job.error, job.log))
        image = next(v for v in fb.submitted[0].values() if v["class_type"] == "LoadImage")
        self.assertIsInstance(image["inputs"]["image"], File)
        self.assertEqual(image["inputs"]["image"].path, ref.file)
        (d,) = TOUR.list_tours(ref)
        self.assertEqual((d["tour"], d["status"], d["comfy_prompt_id"], d["queue"]),
                         (n, "ok", qid, "seriesmith"))
        self.assertEqual(len(d["holds"]), 1)
        with open(R.ref_file(self.s.ep, d["video"]), "rb") as fh:
            self.assertEqual(fh.read(), b"mp4")
        self.assertIn(("seriesmith.ref", {"ep": self.s.ep, "ref": ref.id, "view": R.TOUR_VIEW,
                                      "take": d["holds"][0], "status": "ok"}), events)


class AngleTourTest(Base):
    def test_an_angle_with_no_plate_tours_from_its_place(self):
        angle = R.find_ref(self.s, "location:kitchen_on_sink")
        kitchen = R.find_ref(self.s, "location:kitchen")
        self.assertFalse(os.path.isfile(angle.file))
        self.assertEqual(TOUR.tour_source(self.s, angle), kitchen.file)
        ((side, g),) = TOUR.plan_tours(self.s, angle, "The camera pushes in and holds", None)
        self.assertEqual(side["frame"], R.ep_rel(self.s.ep, kitchen.file))
        # the place's own plate, once it has one
        R.pick_take(self.s, angle, None, R.import_take(self.s, angle, None, self.png).take)
        s2 = R.load_series(self.ep)
        a2 = R.find_ref(s2, "location:kitchen_on_sink")
        self.assertEqual(TOUR.tour_source(s2, a2), a2.file)
        # no plate anywhere: it says why
        os.remove(kitchen.file)
        os.remove(a2.file)
        s3 = R.load_series(self.ep)
        with self.assertRaises(TOUR.TourError) as cm:
            TOUR.plan_tours(s3, R.find_ref(s3, "location:kitchen_on_sink"), "pushes in", None)
        self.assertIn("nor has kitchen", str(cm.exception))

    def test_an_angle_with_no_plate_makes_its_360_from_its_place(self):
        kitchen = R.find_ref(self.s, "location:kitchen")
        req = R.GenRequest("location:kitchen_on_sink", None, pano={"engine": "qwen"})
        jobs = R.plan_generate(self.s, req)
        self.assertEqual(jobs[0].references[0]["path"], kitchen.file)
        self.assertEqual(jobs[0].ref.id, "location:kitchen_on_sink")   # it lands on the angle


class LostTourTest(Base):
    def test_a_tour_the_server_lost_in_a_restart_is_failed(self):
        from seriesmith import takes as T
        ref = R.find_ref(self.s, "location:kitchen")
        ((side, g),) = TOUR.plan_tours(self.s, ref, "turn left and hold", None)
        side.update(comfy_prompt_id="lost", queue="seriesmith", backend="local")
        TOUR.save_side(ref, side)
        self.addCleanup(setattr, T, "MANAGED", T.MANAGED)
        # this queue's records only (takes.lost_job): set here, not left by another test
        self.addCleanup(setattr, T, "QUEUE", T.QUEUE)
        T.QUEUE = "seriesmith"
        T.MANAGED = lambda: {"lost"}                 # still on the queue: left alone
        self.assertEqual(TOUR.list_tours(ref)[0]["status"], "queued")
        T.MANAGED = lambda: set()                   # the server restarted
        (d,) = TOUR.list_tours(ref)
        self.assertEqual(d["status"], "failed")
        self.assertIn("restarted", d["error"])


class TurnTest(Base):
    def test_a_view_is_turned_from_another(self):
        req = R.GenRequest("subject:ada", "03_back",
                           edit={"take": None, "from_view": "01_threequarter", "turn": True})
        (job,) = R.plan_generate(self.s, req, rng=random.Random(0))
        self.assertEqual(job.view, "03_back")
        self.assertEqual(job.references[0]["view"], "01_threequarter")
        self.assertEqual(job.target.id, R.TURN_TARGET)
        self.assertEqual(job.prompt, R.VIEW_TURNS["03_back"])
        self.assertEqual(job.loras, [{"name": R.TURN_LORA, "strength": R.TURN_STRENGTH}])
        self.assertEqual(job.edit["view"], "01_threequarter")
        self.assertTrue(job.edit["turn"])

    def turn(self, target=None, ready=None):
        req = R.GenRequest("subject:ada", "03_back", target=target,
                           edit={"take": None, "from_view": "01_threequarter", "turn": True})
        (job,) = R.plan_generate(self.s, req, rng=random.Random(0), ready=ready)
        return job

    def test_the_waist_up_is_a_step_closer_with_the_face_beside_it(self):
        req = R.GenRequest("subject:ada", R.MEDIUM_VIEW, target="qwen_image_21",
                           edit={"take": None, "from_view": "01_threequarter", "turn": True})
        (job,) = R.plan_generate(self.s, req, rng=random.Random(0))
        self.assertIsNone(job.loras)
        self.assertTrue(job.prompt.startswith(R.VIEW_TURNS_PROSE[R.MEDIUM_VIEW]))
        face = R.picked_view_file(self.s, "ada", "04_face")
        self.assertEqual([r["view"] for r in job.references],
                         ["01_threequarter", "04_face"] if face else ["01_threequarter"])
        self.assertEqual("second picture" in job.prompt, bool(face))

    def test_any_edit_model_turns_in_words(self):
        job = self.turn("flux2_klein_edit")
        self.assertEqual(job.target.id, "flux2_klein_edit")
        self.assertEqual(job.prompt, R.VIEW_TURNS_PROSE["03_back"])
        self.assertIsNone(job.loras)
        self.assertEqual(job.edit["view"], "01_threequarter")
        self.assertTrue(job.edit["turn"])
        self.assertNotIn("<mva>", " ".join(R.VIEW_TURNS_PROSE.values()))
        self.assertEqual(set(R.VIEW_TURNS_PROSE), {*R.VIEW_TURNS, R.MEDIUM_VIEW})
        # Qwen 2.1 named: the angles LoRA and its phrase, as before
        job = self.turn(R.TURN_TARGET)
        self.assertEqual(job.prompt, R.VIEW_TURNS["03_back"])
        self.assertEqual(job.loras, [{"name": R.TURN_LORA, "strength": R.TURN_STRENGTH}])

    def test_with_no_model_named_qwen_when_ready_else_the_edit_model(self):
        self.assertEqual(self.turn(ready=lambda t: True).target.id, R.TURN_TARGET)
        job = self.turn(ready=lambda t: t.id != R.TURN_TARGET)
        self.assertEqual(job.target.id, "flux3_klein")      # the episode's edit model, for a character
        self.assertIsNone(job.loras)
        self.assertEqual(job.prompt, R.VIEW_TURNS_PROSE["03_back"])
        R.set_image_defaults(self.ep, {"edit_target": "flux_kontext"})
        self.assertEqual(self.turn(ready=lambda t: t.id != R.TURN_TARGET).target.id,
                         "flux_kontext")

    def test_the_episodes_turn_model(self):
        # chosen (Made with's Turns with): it wins over Qwen even when Qwen is ready
        self.assertIsNone(R.image_defaults(self.s)["turn_target"])
        R.set_image_defaults(self.ep, {"turn_target": "flux_kontext"})
        d = R.image_defaults(R.load_series(self.ep))
        self.assertEqual((d["turn_target"], d["turn_target_source"]), ("flux_kontext", "editor"))
        job = self.turn(ready=lambda t: True)
        self.assertEqual((job.target.id, job.prompt), ("flux_kontext", R.VIEW_TURNS_PROSE["03_back"]))
        # Qwen chosen: the angles LoRA
        R.set_image_defaults(self.ep, {"turn_target": R.TURN_TARGET})
        self.assertEqual(self.turn(ready=lambda t: True).loras,
                         [{"name": R.TURN_LORA, "strength": R.TURN_STRENGTH}])
        # the request's model still wins; a text-only model is refused
        self.assertEqual(self.turn("flux2_klein_edit").target.id, "flux2_klein_edit")
        with self.assertRaisesRegex(R.RefError, "can't edit"):
            R.set_image_defaults(self.ep, {"turn_target": "krea2"})
        R.set_image_defaults(self.ep, {"turn_target": None})
        self.assertEqual(R.image_defaults(R.load_series(self.ep))["turn_target_source"], "default")

    def test_turn_ready_needs_the_angles_lora(self):
        def ready_with(loras):
            def ready(t):
                return True
            # other folders: can't tell (left alone); the LoRAs as given
            ready.listing = lambda spec: loras if spec.get("folder") == "loras" else None
            return ready
        self.assertTrue(R.turn_ready(None))
        self.assertTrue(R.turn_ready(ready_with([R.TURN_LORA])))
        self.assertFalse(R.turn_ready(ready_with(["something_else.safetensors"])))
        self.assertFalse(R.turn_ready(lambda t: False))
        job = self.turn(ready=ready_with([]))
        self.assertNotEqual(job.target.id, R.TURN_TARGET)

    def test_turning_is_for_a_characters_views(self):
        with self.assertRaisesRegex(R.RefError, "no views"):
            R.plan_generate(self.s, R.GenRequest("location:kitchen", prompt="x",
                                                 edit={"take": None, "from_view": "02_side"}))
        with self.assertRaisesRegex(R.RefError, "no picked take"):
            R.plan_generate(self.s, R.GenRequest("subject:ada", "01_threequarter",
                                                 edit={"take": None, "from_view": "02_side",
                                                       "turn": True}))


if __name__ == "__main__":
    unittest.main()


class TurningPointTest(unittest.TestCase):
    """h3_stills.turning_points: a pan that reverses without holding still
    dips in motion for a few frames, too briefly for a hold."""

    def setUp(self):
        from seriesmith.helpers import stills as h3_stills
        self.H = h3_stills

    def test_a_reversal_is_found(self):
        motion = [1, 1] + [8] * 50 + [1.5, 1.5] + [12] * 50 + [0.2] * 40
        found = self.H.holds(motion, 3.0, 6)
        turns = self.H.turning_points(motion, 24.0, found)
        self.assertEqual(len(turns), 1)
        self.assertTrue(50 <= turns[0][0] <= 53, turns)

    def test_a_steady_pan_has_none(self):
        motion = [1, 1] + [8] * 100 + [0.2] * 40
        found = self.H.holds(motion, 3.0, 6)
        self.assertEqual(self.H.turning_points(motion, 24.0, found), [])


@unittest.skipUnless(FF.have("ffmpeg") and FF.have("ffprobe"), "needs ffmpeg")
class HoldUpscaleTest(Base):
    """A hold taken to a plate's size on H3 (tour.plan_hold_upscale, Runner.enqueue_hold_upscale)."""

    def hold(self, w=1344, h=768):
        ref = R.find_ref(self.s, "location:kitchen")
        t = R.reserve_take(ref, R.TOUR_VIEW, {"status": "queued", "source": "tour", "tour": 1, "hold": 2,
                                              "prompt": "The camera turns left."})
        R.close_take(t, png_bytes(w, h))
        return ref, t.take

    def test_the_graph_redraws_the_hold_at_twice_its_size(self):
        ref, n = self.hold()
        new, g = TOUR.plan_hold_upscale(self.s, ref, n)
        by = {v["class_type"]: v["inputs"] for v in g.values()}
        self.assertEqual({k: by["MiniMaxH3ImageToVideo"][k] for k in ("width", "height", "length")},
                         {"width": 2688, "height": 1536, "length": 22})
        self.assertNotIn("first_frame", by["MiniMaxH3ImageToVideo"])
        self.assertEqual(by["SplitSigmas"]["step"], 18)
        self.assertEqual(by["BasicScheduler"]["steps"], 20)
        # the full model, its picture only: no turbo, no video or sound saved
        self.assertFalse({"LoraLoaderModelOnly", "SaveVideo", "CreateVideo", "VAEDecodeAudio"} & set(by))
        # every link leads to a node that's there
        for v in g.values():
            for x in v["inputs"].values():
                if isinstance(x, list):
                    self.assertIn(x[0], g)
        self.assertEqual((new.sidecar["upscaled_from"], new.sidecar["tour"], new.sidecar["hold"]), (n, 1, 2))

    def test_an_upscale_and_a_plate_sized_hold_are_refused(self):
        ref, n = self.hold()
        new, _g = TOUR.plan_hold_upscale(self.s, ref, n)
        R.close_take(new, png_bytes(2688, 1536))
        with self.assertRaisesRegex(TOUR.TourError, "an upscale already"):
            TOUR.plan_hold_upscale(self.s, ref, new.take)
        ref, big = self.hold(2688, 1536)
        with self.assertRaisesRegex(TOUR.TourError, "too large"):
            TOUR.plan_hold_upscale(self.s, ref, big)

    def test_the_picture_comes_back_as_a_new_hold(self):
        import time
        from seriesmith.backends import File
        from seriesmith.backends.fake import FakeBackend
        from seriesmith.queue import Queue
        from seriesmith.runner import Runner
        fb = FakeBackend("local", "local", outputs=lambda g: {
            "hold_save": [("hold_00001.png", "image", png_bytes(2688, 1536))]})
        runner = Runner(Queue(), {"local": fb}, emit=lambda e, d: None)
        self.addCleanup(setattr, TOUR.T, "MANAGED", None)
        ref, n = self.hold()
        new, qid = runner.enqueue_hold_upscale(self.s, ref, n)
        end = time.time() + 15
        while runner.queue.jobs[qid].status not in ("succeeded", "failed") and time.time() < end:
            time.sleep(0.02)
        self.assertEqual(runner.queue.jobs[qid].status, "succeeded", runner.queue.jobs[qid].error)
        t = R.get_take(ref, R.TOUR_VIEW, new.take)
        self.assertEqual((t.status, t.sidecar["width"], t.sidecar["height"]), ("ok", 2688, 1536))
        self.assertIsInstance(next(v for v in fb.submitted[0].values()
                                   if v["class_type"] == "LoadImage")["inputs"]["image"], File)


class GrabFrameTest(Base):
    def test_any_moment_becomes_a_hold(self):
        import subprocess
        ref = R.find_ref(self.s, "location:kitchen")
        ((side, _g),) = TOUR.plan_tours(self.s, ref, "turn left and hold", None)
        mp4 = TOUR._tour_file(ref, side["tour"], ".mp4")
        subprocess.run([*FF.tool("ffmpeg"), "-v", "error", "-y", "-f", "lavfi", "-i",
                        "testsrc=size=320x180:rate=24:duration=2", "-pix_fmt", "yuv420p", mp4],
                       check=True)
        side.update(status="ok", video=R.ep_rel(self.s.ep, mp4), fps=24)
        TOUR.T.write_json(TOUR._tour_file(ref, side["tour"], ".json"), side)
        t = TOUR.grab_frame(self.s, ref, side["tour"], 1.0)
        self.assertEqual(t.sidecar["frame"], 24)
        self.assertEqual((t.sidecar["width"], t.sidecar["height"]), (320, 180))
        self.assertIn(t.take, TOUR.list_tours(ref)[0]["holds"])
        with self.assertRaisesRegex(TOUR.TourError, "no finished tour"):
            TOUR.grab_frame(self.s, ref, 9, 1.0)
