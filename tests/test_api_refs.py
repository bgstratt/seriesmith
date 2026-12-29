"""
The refs routes (docs/API.md, "References (Phase 5)") through
comfy_nodes/h3pipe_api.py, in test_api.py's style: the kitchen_sink episode
built in a temp dir, ComfyUI played by test_render's FakeComfy.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
from seriesmith import api as A  # noqa: E402
from seriesmith import edit as E  # noqa: E402
from seriesmith import ff as FF  # noqa: E402
from seriesmith import refs as R  # noqa: E402
from seriesmith import takes as T  # noqa: E402
import test_api  # noqa: E402
from test_api import ApiTest  # noqa: E402
from test_render import FIXTURE, play_runner, png_bytes, settle  # noqa: E402

try:
    import PIL  # noqa: F401
    HAVE_PIL = True
except ImportError:                                      # pragma: no cover
    HAVE_PIL = False


def tearDownModule():
    test_api.tearDownModule()                            # the shared build


class RefsApiTest(ApiTest):
    def refs(self):
        data = self.ok(A.get_refs(self.ctx, {"ep": self.ep}))
        return {r["id"]: r for r in data["refs"]}

    def gen(self, ref, **kw):
        return self.ok(A.post_refs_generate(self.ctx, dict({"ep": self.ep, "ref": ref}, **kw)))

    def png(self, name="in.png", rgb=(9, 9, 9)) -> str:
        p = os.path.join(self.tmp, name)
        with open(p, "wb") as fh:
            fh.write(png_bytes(32, 16, rgb))
        return p

    def test_list(self):
        refs = self.refs()
        self.assertIn("subject:ada", refs)
        ada = refs["subject:ada"]
        self.assertEqual(ada["path"], "refs/ada/ada_sheet_4panel.png")
        eff = ada["views"][0]["effective"]
        self.assertEqual(eff["seed"], str(R.seed_for("ada")))   # seeds are strings
        self.assertEqual(ada["used_by"]["proxy"][:1], ["sh010"])
        self.err(A.get_refs(self.ctx, {}), 400)
        self.err(A.get_refs(self.ctx, {"ep": os.path.join(self.tmp, "x")}), 403)
        os.remove(os.path.join(self.ep, "series.json"))
        self.err(A.get_refs(self.ctx, {"ep": self.ep}), 404)

    def test_generate_character(self):
        data = self.gen("subject:ada", view=None)
        self.assertEqual(data["errors"], [])
        self.assertEqual([q["view"] for q in data["queued"]], [R.MEDIUM_VIEW, *R.VIEW_TAGS])
        self.assertEqual({q["seed"] for q in data["queued"]}, {str(R.seed_for("ada"))})
        self.assertEqual([e for e in self.events_of("seriesmith.ref") if e["status"] == "queued"],
                         [{"ep": self.ep, "ref": "subject:ada", "view": v, "take": 1,
                           "status": "queued"} for v in [R.MEDIUM_VIEW, *R.VIEW_TAGS]])
        self.assertEqual({e["view"] for e in self.events_of("seriesmith.ref") if e["status"] == "ok"},
                         set(R.CHARACTER_VIEWS))               # each ended, on the queue
        self.assertEqual({d["ep"] for d in self.events_of("seriesmith.episode")}, {self.ep})
        views = self.refs()["subject:ada"]["views"]
        t = views[0]["takes"][0]
        self.assertEqual((t["status"], t["source"], t["seed"]),
                         ("ok", "generated", str(R.seed_for("ada"))))
        self.assertEqual(t["image"], "refs/_takes/subject__ada/subject__ada_01_threequarter_t01.png")
        f = self.ok(A.get_file(self.ctx, {"ep": self.ep, "path": t["image"]}))
        self.assertEqual(f["content_type"], "image/png")
        # typed seed as a string; count
        data = self.gen("location:kitchen", seed="123", count=2, note="try")
        self.assertEqual([(q["seed"], q["take"]) for q in data["queued"]][0], ("123", 1))
        self.assertEqual(len(data["queued"]), 2)

    def test_generate_errors(self):
        # a voice generates since Phase 9c-B (test_phase9c_voice); `seconds` is its own
        self.err(A.post_refs_generate(self.ctx, {"ep": self.ep, "ref": "subject:kettle",
                                                 "seconds": 5}), 400)
        self.err(A.post_refs_generate(self.ctx, {"ep": self.ep, "ref": "subject:nobody"}), 404)
        self.err(A.post_refs_generate(self.ctx, {"ep": self.ep}), 400)
        self.err(A.post_refs_generate(self.ctx, {"ep": self.ep, "ref": "subject:ada",
                                                 "view": "05_top"}), 400)
        self.err(A.post_refs_generate(self.ctx, {"ep": self.ep, "ref": "location:kitchen",
                                                 "view": "02_side"}), 400)
        self.err(A.post_refs_generate(self.ctx, {"ep": self.ep, "ref": "location:kitchen",
                                                 "count": 0}), 400)
        self.err(A.post_refs_generate(self.ctx, {"ep": self.ep, "ref": "location:kitchen",
                                                 "seed": 1.5}), 400)
        self.err(A.post_refs_generate(self.ctx, {"ep": self.ep, "ref": "subject:ada",
                                                 "prompt": "one for all"}), 400)
        # a graph the backend refuses: queued, and failed when its job starts
        self.comfy.mode = "reject"
        data = self.gen("location:kitchen")
        self.assertEqual([q["take"] for q in data["queued"]], [1])
        self.assertEqual(self.refs()["location:kitchen"]["takes"][0]["status"], "failed")

    def test_pick_and_conflicts(self):
        self.comfy.mode = "hold"
        self.gen("location:kitchen")
        body = {"ep": self.ep, "ref": "location:kitchen", "take": 1}
        self.err(A.put_refs_pick(self.ctx, body), 409)
        self.comfy.mode = "node"
        self.comfy.backends["local"].release()         # t01 finishes; t02 runs after it
        self.gen("location:kitchen")
        r = self.ok(A.put_refs_pick(self.ctx, dict(body, take=2)))
        self.assertEqual((r["id"], r["picked"], r["exists"]), ("location:kitchen", 2, True))
        self.assertIn({"ep": self.ep, "ref": "location:kitchen", "view": None, "take": 2,
                       "status": "picked"}, self.events_of("seriesmith.ref"))
        self.err(A.put_refs_pick(self.ctx, dict(body, take=7)), 404)
        self.err(A.put_refs_pick(self.ctx, dict(body, take="x")), 400)
        self.err(A.put_refs_pick(self.ctx, {"ep": self.ep, "ref": "subject:ada", "take": 1}), 400)

    @unittest.skipUnless(HAVE_PIL, "stitching needs PIL")
    def test_pick_views_stitches(self):
        self.gen("subject:bo")
        for v in R.VIEW_TAGS:
            r = self.ok(A.put_refs_pick(self.ctx, {"ep": self.ep, "ref": "subject:bo",
                                                   "view": v, "take": 1}))
        self.assertTrue(r["exists"])
        self.assertEqual([v["picked"] for v in r["views"]], [1, 1, 1, 1, None])

    def add_unused(self, sid="zed"):
        p = os.path.join(self.ep, "series.json")
        with open(p, encoding="utf-8") as fh:
            cfg = json.load(fh)
        cfg["subjects"][sid] = {"kind": "character", "name": "Zed", "design": "as in the reference picture", "sheet_panels": 1,
                                "sheet": f"refs/{sid}/{sid}_sheet_4panel.png"}
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(cfg, fh, indent=2)
        self.ok(A.post_build(self.ctx, {"ep": self.ep}))

    def test_rename_moves_an_unused_character_and_its_takes(self):
        self.add_unused()
        self.ok(A.post_refs_import(self.ctx, {"ep": self.ep, "ref": "subject:zed", "view": "sheet", "source_path": self.png(), "pick": True}))
        self.ok(A.post_series_rename(self.ctx, {"ep": self.ep, "id": "zed", "to": "marlowe"}))
        refs = self.refs()
        self.assertNotIn("subject:zed", refs)
        self.assertEqual(refs["subject:marlowe"]["path"], "refs/marlowe/marlowe_sheet_4panel.png")
        self.assertTrue(os.path.isfile(os.path.join(self.ep, "refs", "marlowe", "marlowe_sheet_4panel.png")))
        self.assertFalse(os.path.exists(os.path.join(self.ep, "refs", "zed")))
        self.assertIn("voice:marlowe", refs)
        folder = os.path.join(self.ep, "refs", "_takes", "subject__marlowe")
        self.assertEqual(sorted(os.listdir(folder)), ["subject__marlowe_sheet_t01.json", "subject__marlowe_sheet_t01.png"])
        with open(os.path.join(folder, "subject__marlowe_sheet_t01.json"), encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["ref"], "subject:marlowe")
        with open(os.path.join(self.ep, "refs", "_picks.json"), encoding="utf-8") as fh:
            picks = json.load(fh)["refs"]
        self.assertIn("subject:marlowe", picks)
        self.assertNotIn("subject:zed", picks)
        s = R.load_series(self.ep)
        ref = next(r for r in R.series_refs(s) if r.id == "subject:marlowe")
        self.assertEqual([(t.take, t.paths.sidecar) for t in R.list_takes(ref, "sheet")],
                         [(1, os.path.join(folder, "subject__marlowe_sheet_t01.json"))])

    def test_rename_refuses_what_is_named_or_taken(self):
        self.add_unused()
        self.err(A.post_series_rename(self.ctx, {"ep": self.ep, "id": "ada", "to": "ida"}), 400)
        self.err(A.post_series_rename(self.ctx, {"ep": self.ep, "id": "zed", "to": "ada"}), 400)
        self.err(A.post_series_rename(self.ctx, {"ep": self.ep, "id": "zed", "to": "Not Valid"}), 400)
        self.err(A.post_series_rename(self.ctx, {"ep": self.ep, "id": "nobody", "to": "x"}), 400)
        self.assertIn("subject:zed", self.refs())

    def test_import(self):
        t = self.ok(A.post_refs_import(self.ctx, {"ep": self.ep, "ref": "subject:kettle",
                                                  "source_path": self.png()}))
        self.assertEqual((t["take"], t["status"], t["source"]), (1, "ok", "imported"))
        self.err(A.post_refs_import(self.ctx, {"ep": self.ep, "ref": "subject:kettle",
                                               "source_path": os.path.join(self.tmp, "no.png")}),
                 404)
        self.err(A.post_refs_import(self.ctx, {"ep": self.ep, "ref": "subject:kettle"}), 400)
        self.err(A.post_refs_import(self.ctx, {"ep": self.ep, "ref": "subject:kettle",
                                               "source_path": "rel/x.png"}), 400)
        self.err(A.post_refs_import(self.ctx, {"ep": self.ep, "ref": "subject:ada",
                                               "source_path": self.png()}), 400)
        t = self.ok(A.post_refs_import(self.ctx, {"ep": self.ep, "ref": "shot:sh010:last",
                                                  "source_path": self.png()}))
        self.assertEqual(t["image"], "refs/_takes/shot__sh010__last/shot__sh010__last_t01.png")
        self.assertIn("shot:sh010:last", self.refs())
        self.err(A.post_refs_import(self.ctx, {"ep": self.ep, "ref": "shot:sh999:last",
                                               "source_path": self.png()}), 404)

    def test_override(self):
        body = {"ep": self.ep, "ref": "subject:ada", "view": "04_face",
                "fields": {"prompt": "only the face", "seed": "18446744073709551615",
                           "steps": 5, "loras": ["x.safetensors:0.5"]}}
        o = self.ok(A.put_refs_override(self.ctx, body))["override"]
        self.assertEqual(o, {"prompt": "only the face", "seed": "18446744073709551615",
                             "steps": 5, "loras": [{"name": "x.safetensors", "strength": 0.5}],
                             "stale": False})
        ov = T.read_json(os.path.join(self.ep, "refs", "_overrides.json"))
        self.assertIn("base_hash", ov["refs"]["subject:ada"]["views"]["04_face"])
        face = self.refs()["subject:ada"]["views"][3]
        self.assertEqual(face["override"]["fields"], ["loras", "prompt", "seed", "steps"])
        self.assertEqual(face["prompt"], "only the face")
        self.assertEqual(self.events_of("seriesmith.episode"), [{"ep": self.ep}])
        self.err(A.put_refs_override(self.ctx, {"ep": self.ep, "ref": "subject:ada",
                                                "fields": {"prompt": "x"}}), 400)
        self.err(A.put_refs_override(self.ctx, dict(body, fields={"colour": 1})), 400)
        self.err(A.put_refs_override(self.ctx, dict(body, fields={"seed": "-1"})), 400)
        o = self.ok(A.put_refs_override(self.ctx, dict(body, fields={"prompt": None})))
        self.assertNotIn("prompt", o["override"])
        o = self.ok(A.delete_refs_override(self.ctx, {"ep": self.ep, "ref": "subject:ada",
                                                      "view": "04_face"}))["override"]
        self.assertEqual(o, {"stale": False})
        self.ok(A.put_refs_override(self.ctx, {"ep": self.ep, "ref": "location:street",
                                               "fields": {"note": "rainier"}}))
        self.ok(A.delete_refs_override(self.ctx, {"ep": self.ep, "ref": "location:street"}))
        self.assertEqual(T.read_json(os.path.join(self.ep, "refs", "_overrides.json"))["refs"], {})

    def test_sweep_on_list(self):
        self.comfy.mode = "hold"
        self.gen("location:street")
        self.assertEqual(self.refs()["location:street"]["takes"][0]["status"], "queued")
        # the job vanished: the server restarted, its queue with it (the old
        # one's held run is never let go)
        self.comfy.mode = "node"
        self.ctx.runner = play_runner(self.comfy, emit=lambda e, d: self.events.append((e, d)))
        (t,) = R.list_takes(R.find_ref(R.load_series(self.ep), "location:street"))
        T.update_sidecar(t.paths.sidecar, status="queued")    # as it was before the restart
        self.events.clear()
        self.assertEqual(self.refs()["location:street"]["takes"][0]["status"], "failed")
        self.assertEqual(self.events_of("seriesmith.ref"),
                         [{"ep": self.ep, "ref": "location:street", "view": None, "take": 1,
                           "status": "failed"}])

    def test_routes_listed(self):
        got = {(m, p) for m, p, _, _ in A.ROUTES}
        for want in (("GET", "/seriesmith/refs"), ("POST", "/seriesmith/refs/generate"),
                     ("PUT", "/seriesmith/refs/pick"), ("POST", "/seriesmith/refs/import"),
                     ("PUT", "/seriesmith/refs/override"), ("DELETE", "/seriesmith/refs/override")):
            self.assertIn(want, got)


@unittest.skipUnless(test_api.HAVE_FF, "needs ffmpeg and ffprobe on PATH")
class FromFrameTest(ApiTest):
    """POST /seriesmith/refs/from-frame: a frame of a take as a character or a
    place: the frame, an edit of it, and a character's other views drawn from
    that (docs/PLAN.md step 13)."""

    def frame(self, **body):
        return A.post_refs_from_frame(self.ctx, dict({"ep": self.ep, "pass": "proxy", "shot": "sh010",
                                                      "take": 1, "frame": 8}, **body))

    def test_a_character_from_a_frame_with_its_views(self):
        from test_keyframes import make_take
        make_take(self.ep, "proxy", "sh010")
        res = self.ok(self.frame(ref="subject:ada", instruction="cut out the woman on the left",
                                 target="flux2_klein_edit", views=True, pick=True))
        self.assertEqual((res["frame"]["view"], res["frame"]["source"]), ("01_threequarter", "frame"))
        self.assertEqual(len(res["edits"]), 1)
        settle(self.ctx.runner, 60)
        ada = R.find_ref(R.load_series(self.ep), "subject:ada")
        for v in R.VIEW_TAGS:
            takes = R.list_takes(ada, v)
            self.assertTrue(any(t.sidecar.get("source") == "edited" for t in takes), (v, [t.sidecar for t in takes]))
            self.assertIsNotNone(R.picked_take(R.load_picks(ada.home), ada.id, v), v)
        # the others were drawn from the three-quarter view
        side = [t for t in R.list_takes(ada, "02_side") if t.sidecar.get("source") == "edited"][-1]
        self.assertEqual(side.sidecar["edit"]["view"], "01_threequarter")
        steps = [j for j in self.ctx.runner.queue.jobs.values() if j.kind == "step"]
        self.assertTrue(steps and all(j.status == "succeeded" for j in steps), [(j.title, j.error) for j in steps])

    def test_a_place_from_a_frame_and_a_frame_as_it_is(self):
        from test_keyframes import make_take
        make_take(self.ep, "proxy", "sh010")
        res = self.ok(self.frame(ref="location:kitchen", instruction="remove the people",
                                 target="flux2_klein_edit"))
        self.assertEqual((res["frame"]["view"], len(res["edits"])), (None, 1))
        settle(self.ctx.runner, 60)
        kitchen = R.find_ref(R.load_series(self.ep), "location:kitchen")
        self.assertEqual([t.sidecar.get("source") for t in R.list_takes(kitchen, None)], ["frame", "edited"])
        # no instruction: the frame itself, picked
        res = self.ok(self.frame(ref="location:kitchen", frame="last", pick=True))
        self.assertEqual((res["edits"], res["step"]), ([], None))
        self.assertEqual(R.picked_take(R.load_picks(kitchen.home), kitchen.id, None), res["frame"]["take"])
        self.err(self.frame(ref="location:kitchen", take=9), 404)

    def test_a_place_from_a_video_of_your_own(self):
        from test_keyframes import make_take
        src = make_take(self.ep, "proxy", "sh010").paths.mp4
        # kept in the show's refs/_videos/, once for the same bytes
        v = self.ok(A.post_refs_video(self.ctx, {"ep": self.ep, "source_path": src}))
        self.assertEqual((v["path"], v["copied"]), ("refs/_videos/" + os.path.basename(src), True))
        self.assertGreater(v["duration"], 0)
        again = self.ok(A.post_refs_video(self.ctx, {"ep": self.ep, "source_path": src}))
        self.assertEqual((again["path"], again["copied"]), (v["path"], False))
        self.assertEqual([x["path"] for x in self.ok(A.get_refs_videos(self.ctx, {"ep": self.ep}))["videos"]],
                         [v["path"]])
        # its frame at a time, as it is
        res = self.ok(A.post_refs_from_frame(self.ctx, {"ep": self.ep, "video": v["path"], "time": 0.2,
                                                        "ref": "location:kitchen", "pick": True}))
        t = R.list_takes(R.find_ref(R.load_series(self.ep), "location:kitchen"), None)[-1]
        self.assertEqual((res["frame"]["take"], t.sidecar["source"], t.sidecar["source_video"],
                          t.sidecar["source_time"]), (t.take, "frame", v["path"], 0.2))
        self.assertTrue(os.path.isfile(t.paths.image))
        # only the show's videos; only videos
        self.err(A.post_refs_from_frame(self.ctx, {"ep": self.ep, "video": "../../elsewhere.mp4",
                                                   "ref": "location:kitchen"}), 400)
        txt = os.path.join(self.tmp, "notes.txt")
        with open(txt, "w", encoding="utf-8") as fh:
            fh.write("not a video")
        self.err(A.post_refs_video(self.ctx, {"ep": self.ep, "source_path": txt}), 400)


@unittest.skipUnless(test_api.HAVE_FF, "needs ffmpeg and ffprobe on PATH")
class KeyframeApiTest(ApiTest):
    """POST /seriesmith/refs/keyframe: continuity keyframes (refs.keyframe_from_take)."""

    def kf(self, **body):
        return A.post_refs_keyframe(self.ctx, dict({"ep": self.ep, "pass": "proxy"}, **body))

    def refs(self):
        data = self.ok(A.get_refs(self.ctx, {"ep": self.ep}))
        return {r["id"]: r for r in data["refs"]}

    def test_from_the_previous_shot(self):
        from test_keyframes import make_take, rgb_frames
        src = make_take(self.ep, "proxy", "sh010")
        r = self.ok(self.kf(shot="sh020"))
        # the ref as GET /seriesmith/refs lists it
        self.assertEqual(r, self.refs()["shot:sh020:first"])
        self.assertEqual((r["id"], r["kind"], r["exists"], r["picked"], r["path"]),
                         ("shot:sh020:first", "keyframe", True, 1, "refs/shots/sh020/first.png"))
        (t,) = r["takes"]
        self.assertEqual((t["source"], t["from"]), ("frame", {"shot": "sh010", "take": 1,
                                                               "pass": "proxy", "frame": 16,
                                                               "frames": 17}))
        (px,) = rgb_frames(os.path.join(self.ep, t["image"]))
        self.assertEqual(px, rgb_frames(src.paths.mp4)[-1])
        self.assertEqual(self.events_of("seriesmith.ref"),
                         [{"ep": self.ep, "ref": "shot:sh020:first", "view": None, "take": 1,
                           "status": "ok"},
                          {"ep": self.ep, "ref": "shot:sh020:first", "view": None, "take": 1,
                           "status": "picked"}])
        self.assertEqual(self.events_of("seriesmith.episode"), [{"ep": self.ep}])
        # a given frame (a string from a form works too), not picked over the live one
        self.events.clear()
        r = self.ok(self.kf(shot="sh020", source_shot="sh010", source_take="1", frame="3"))
        self.assertEqual((r["picked"], r["takes"][1]["from"]["frame"]), (1, 3))
        self.assertEqual([e["status"] for e in self.events_of("seriesmith.ref")], ["ok"])
        r = self.ok(self.kf(shot="sh020", frame="first", pick=True))
        self.assertEqual((r["picked"], r["takes"][2]["from"]["frame"]), (3, 0))
        # the symmetric last keyframe, from the next shot's first frame
        make_take(self.ep, "proxy", "sh030")
        r = self.ok(self.kf(shot="sh020", which="last"))
        self.assertEqual((r["id"], r["takes"][0]["from"]["shot"], r["takes"][0]["from"]["frame"]),
                         ("shot:sh020:last", "sh030", 0))

    def test_errors(self):
        from test_keyframes import make_take
        self.err(self.kf(shot="sh010"), 400)                         # no previous shot
        self.assertIn("no usable proxy take", self.err(self.kf(shot="sh020"), 409))
        make_take(self.ep, "proxy", "sh010")
        self.err(self.kf(shot="sh999"), 404)                         # not in a build
        self.err(self.kf(shot="sh020", source_shot="sh010", source_take=4), 404)
        self.err(self.kf(shot="sh020", which="middle"), 400)
        self.err(self.kf(shot="sh020", frame=99), 400)
        self.err(self.kf(shot="sh020", frame=1.5), 400)
        self.err(self.kf(shot="sh020", pick="yes"), 400)
        self.err(self.kf(shot="sh020", source_take=0), 400)
        self.err(self.kf(shot="sh020", **{"pass": "rough"}), 400)
        self.err(self.kf(), 400)
        self.err(A.post_refs_keyframe(self.ctx, {"ep": os.path.join(self.tmp, "x"),
                                                 "shot": "sh020"}), 403)
        with mock.patch.object(FF, "find", return_value=None):
            self.assertIn("ffprobe", self.err(self.kf(shot="sh020"), 500))
        self.assertEqual(self.events_of("seriesmith.ref"), [])
        self.assertNotIn("shot:sh020:first", self.refs())

    def test_route_listed(self):
        self.assertIn(("POST", "/seriesmith/refs/keyframe"), {(m, p) for m, p, _, _ in A.ROUTES})
        self.assertIn(("POST", "/seriesmith/frame/save"), {(m, p) for m, p, _, _ in A.ROUTES})

    def save(self, **body):
        return A.post_frame_save(self.ctx, dict({"ep": self.ep, "pass": "proxy"}, **body))

    def test_save_frame(self):
        from test_keyframes import make_take, rgb_frames
        src = make_take(self.ep, "proxy", "sh010")
        # the first frame by default, named for its shot, take and frame, in refs/stills/
        r = self.ok(self.save(shot="sh010"))
        self.assertEqual((r["path"], r["name"], r["shot"], r["take"], r["pass"], r["frame"], r["frames"],
                          r["reused"]),
                         ("refs/stills/sh010_t01_f0.png", "sh010_t01_f0.png", "sh010", 1, "proxy", 0, 17,
                          False))
        out = os.path.join(self.ep, r["path"])
        (px,) = rgb_frames(out)
        self.assertEqual(px, rgb_frames(src.paths.mp4)[0])
        # the same frame again reuses the file; another under the same name is numbered after it
        self.assertTrue(self.ok(self.save(shot="sh010", take=1, frame="first"))["reused"])
        r2 = self.ok(self.save(shot="sh010", frame="last", name="sh010_t01_f0"))
        self.assertEqual((r2["name"], r2["frame"], r2["reused"]), ("sh010_t01_f0-2.png", 16, False))
        (px,) = rgb_frames(os.path.join(self.ep, r2["path"]))
        self.assertEqual(px, rgb_frames(src.paths.mp4)[-1])
        # a name is a file name: its folders and odd characters don't survive
        r3 = self.ok(self.save(shot="sh010", frame="5", name="../../up there!.jpg"))
        self.assertEqual((r3["path"], r3["frame"]), ("refs/stills/up_there.png", 5))
        # nothing written, nothing taken from a shot with no take
        self.err(self.save(shot="sh010", frame=99), 400)
        self.err(self.save(shot="sh010", frame=1.5), 400)
        self.err(self.save(shot="sh010", name=7), 400)
        self.err(self.save(shot="sh010", name="!!"), 400)
        self.err(self.save(shot="sh010", take=4), 404)
        self.assertIn("no usable proxy take", self.err(self.save(shot="sh020"), 409))
        self.err(A.post_frame_save(self.ctx, {"ep": os.path.join(self.tmp, "x"), "shot": "sh010"}), 403)
        self.assertEqual(sorted(os.listdir(os.path.join(self.ep, "refs", "stills"))),
                         ["sh010_t01_f0-2.png", "sh010_t01_f0.png", "up_there.png"])


class ParentSeriesConfigApiTest(ApiTest):
    build = False

    def setUp(self):
        super().setUp()
        # the series config moves up into the series folder (Shows/), its paths the
        # episode's as build hands them to the renders: refs/... becomes ../refs/...
        with open(os.path.join(self.ep, "series.json"), encoding="utf-8") as fh:
            cfg = json.load(fh)
        for block in ("subjects", "locations"):
            for e in cfg[block].values():
                if isinstance(e, dict):
                    for k in ("sheet", "plate"):
                        if str(e.get(k) or "").startswith("refs/"):
                            e[k] = "../" + e[k]
        with open(os.path.join(self.shows, "series.json"), "w", encoding="utf-8") as fh:
            json.dump(cfg, fh)
        os.remove(os.path.join(self.ep, "series.json"))
        self.assertTrue(E.build_episode(self.ep)["ok"])

    def test_refs_live_in_the_series_folder(self):
        p = os.path.join(self.tmp, "in.png")
        with open(p, "wb") as fh:
            fh.write(png_bytes(8, 8))
        t = self.ok(A.post_refs_import(self.ctx, {"ep": self.ep, "ref": "location:kitchen",
                                                  "source_path": p}))
        self.assertEqual(t["image"], "../refs/_takes/location__kitchen/location__kitchen_t01.png")
        f = self.ok(A.get_file(self.ctx, {"ep": self.ep, "path": t["image"]}))
        self.assertTrue(os.path.isfile(f["path"]))
        r = self.ok(A.put_refs_pick(self.ctx, {"ep": self.ep, "ref": "location:kitchen",
                                               "take": 1}))
        self.assertEqual((r["path"], r["exists"]), ("../refs/_bg/kitchen.png", True))
        self.assertTrue(os.path.isfile(os.path.join(self.shows, "refs", "_bg", "kitchen.png")))
        # .. still can't reach anything outside the series folder or the roots
        with open(os.path.join(self.tmp, "secret.txt"), "w") as fh:
            fh.write("x")
        self.err(A.get_file(self.ctx, {"ep": self.ep, "path": "../../secret.txt"}), 400)
        # the series folder itself is not a root here: once it isn't inside one, no
        self.ok(A.put_config(self.ctx, {"roots": [self.ep]}))
        self.err(A.get_file(self.ctx, {"ep": self.ep, "path": t["image"]}), 400)


class Phase85ApiTest(ApiTest):
    """GET /refs `defaults`, PUT /refs/defaults, DELETE /refs/pick, keyframe
    generate with a target, the negative / model_low override fields, and
    /models?param=model_low (docs/API.md "Phase 8.5")."""

    def png(self, name="in.png") -> str:
        p = os.path.join(self.tmp, name)
        with open(p, "wb") as fh:
            fh.write(png_bytes(32, 16, (5, 6, 7)))
        return p

    def test_defaults(self):
        data = self.ok(A.get_refs(self.ctx, {"ep": self.ep}))
        d = data["defaults"]
        self.assertEqual((d["target"], d["target_source"], d["keyframe_target_source"]),
                         ("krea2", "default", "default"))
        got = self.ok(A.put_refs_defaults(self.ctx, {"ep": self.ep, "target": "z_image_turbo",
                                                     "keyframe_target": "flux_kontext"}))
        self.assertEqual((got["defaults"]["target"], got["defaults"]["target_source"],
                          got["defaults"]["keyframe_target"]),
                         ("z_image_turbo", "editor", "flux_kontext"))
        ov = T.load_overrides(self.ep)
        self.assertEqual((ov["episode"]["refs_target"], ov["episode"]["keyframe_target"]),
                         ("z_image_turbo", "flux_kontext"))
        refs = {r["id"]: r for r in self.ok(A.get_refs(self.ctx, {"ep": self.ep}))["refs"]}
        self.assertEqual(refs["location:kitchen"]["effective"]["target"], "z_image_turbo")
        self.assertEqual(refs["subject:ada"]["effective"]["target"], "z_image_turbo")
        self.ok(A.put_refs_defaults(self.ctx, {"ep": self.ep, "target": None}))
        self.assertEqual(self.ok(A.get_refs(self.ctx, {"ep": self.ep}))["defaults"]["target"],
                         "krea2")
        # the edit model: one that can edit, else refused
        got = self.ok(A.put_refs_defaults(self.ctx, {"ep": self.ep, "edit_target": "flux_kontext"}))
        self.assertEqual((got["defaults"]["edit_target"], got["defaults"]["edit_target_source"]),
                         ("flux_kontext", "editor"))
        self.assertEqual(T.load_overrides(self.ep)["episode"]["edit_target"], "flux_kontext")
        self.err(A.put_refs_defaults(self.ctx, {"ep": self.ep, "edit_target": "krea2"}), 400)
        self.ok(A.put_refs_defaults(self.ctx, {"ep": self.ep, "edit_target": None}))
        self.err(A.put_refs_defaults(self.ctx, {"ep": self.ep, "target": "ltx2"}), 400)
        self.err(A.put_refs_defaults(self.ctx, {"ep": self.ep}), 400)
        # the episode's video target is kept beside them
        E.set_episode_target(self.ep, "ltx2")
        self.ok(A.put_refs_defaults(self.ctx, {"ep": self.ep, "keyframe_target": None}))
        self.assertEqual(T.episode_target(T.load_overrides(self.ep)), "ltx2")

    def test_clear_route(self):
        self.ok(A.post_refs_import(self.ctx, {"ep": self.ep, "ref": "shot:sh010:first",
                                              "source_path": self.png()}))
        self.ok(A.get_refs(self.ctx, {"ep": self.ep}))            # auto-picks it
        f = os.path.join(self.ep, "refs", "shots", "sh010", "first.png")
        self.assertTrue(os.path.isfile(f))
        self.events.clear()
        r = self.ok(A.delete_refs_pick(self.ctx, {"ep": self.ep, "ref": "shot:sh010:first"}))
        self.assertEqual((r["id"], r["exists"], r["cleared"], r["picked"]),
                         ("shot:sh010:first", False, True, None))
        self.assertEqual(self.events_of("seriesmith.ref"),
                         [{"ep": self.ep, "ref": "shot:sh010:first", "view": None, "take": 1,
                           "status": "cleared"}])
        self.assertEqual(self.events_of("seriesmith.episode"), [{"ep": self.ep}])
        # GET /refs (which auto-picks) leaves it cleared
        refs = {r["id"]: r for r in self.ok(A.get_refs(self.ctx, {"ep": self.ep}))["refs"]}
        self.assertFalse(refs["shot:sh010:first"]["exists"])
        self.assertFalse(os.path.isfile(f))
        # a voice the series config names no sample for has no file to clear
        self.err(A.delete_refs_pick(self.ctx, {"ep": self.ep, "ref": "voice:rex"}), 400)
        self.err(A.delete_refs_pick(self.ctx, {"ep": self.ep, "ref": "shot:nope:first"}), 404)
        self.assertIn(("DELETE", "/seriesmith/refs/pick"), {(m, p) for m, p, _f, _t in A.ROUTES})

    def test_generate_keyframe_with_target(self):
        data = self.ok(A.post_refs_generate(self.ctx, {"ep": self.ep, "ref": "shot:sh010:first",
                                                       "target": "z_image_turbo",
                                                       "pass": "proxy"}))
        self.assertEqual(data["errors"], [])
        self.assertEqual(data["queued"][0]["target"], "z_image_turbo")
        self.err(A.post_refs_generate(self.ctx, {"ep": self.ep, "ref": "shot:sh010:first",
                                                 "target": "ltx2"}), 400)

    def test_negative_and_model_low_overrides(self):
        body = {"ep": self.ep, "pass": "proxy", "shot": "sh010",
                "fields": {"target": "wan22_i2v", "negative": "no blur",
                           "model_low": "my_low.safetensors"}}
        self.ok(A.put_override(self.ctx, body))
        d = self.ok(A.get_shot(self.ctx, {"ep": self.ep, "pass": "proxy", "shot": "sh010"}))
        self.assertEqual((d["effective"]["negative"], d["effective"]["negative_source"],
                          d["effective"]["model_low"]),
                         ("no blur", "override", "my_low.safetensors"))
        self.assertIsInstance(d["refs_used"], list)
        self.err(A.put_override(self.ctx, dict(body, fields={"negative": 3})), 400)
        m = self.ok(A.get_models(self.ctx, {"target": "wan22_i2v", "param": "model_low"}))
        self.assertEqual((m["param"], m["family"]), ("model_low", "wan2.2-i2v-14b-low"))



class ViewOverrideProvenanceTest(ApiTest):
    """P9: a character's view override says which fields are the VIEW's own (the
    rest are the character's, merged in), and a view carries the series config's
    wording for itself so an edited prompt can be diffed and put back."""

    def refs(self):
        return {r["id"]: r for r in self.ok(A.get_refs(self.ctx, {"ep": self.ep}))["refs"]}

    def view(self, ref="subject:ada", view="03_back"):
        return next(v for v in self.refs()[ref]["views"] if v["view"] == view)

    def put(self, fields, view=None, ref="subject:ada"):
        body = {"ep": self.ep, "ref": ref, "fields": fields}
        if view:
            body["view"] = view
        return self.ok(A.put_refs_override(self.ctx, body))

    def test_a_view_carries_the_series_configs_wording_for_itself(self):
        v = self.view()
        self.assertTrue(v["built_prompt"])
        self.assertEqual(v["built_prompt"], v["prompt"])      # nothing overridden yet
        # and it is this view's wording, not the character's sheet text
        self.assertNotEqual(v["built_prompt"], self.refs()["subject:ada"]["built_prompt"])

    def test_it_survives_an_override_so_the_edit_can_be_diffed(self):
        self.put({"prompt": "Ada from behind, hood up"}, view="03_back")
        v = self.view()
        self.assertEqual(v["prompt"], "Ada from behind, hood up")
        self.assertTrue(v["built_prompt"])
        self.assertNotEqual(v["built_prompt"], v["prompt"])

    def test_each_view_gets_its_own_wording(self):
        rs = self.refs()["subject:ada"]["views"]
        texts = [v["built_prompt"] for v in rs]
        self.assertEqual(len(set(texts)), len(texts))

    def test_own_is_the_views_fields_and_fields_is_the_merge(self):
        self.put({"steps": 9})                                 # the character's, all four views
        self.put({"prompt": "from behind"}, view="03_back")     # this view's
        back = self.view()
        side = self.view(view="02_side")
        self.assertEqual(back["override"]["fields"], ["prompt", "steps"])
        self.assertEqual(back["override"]["own"], ["prompt"])
        self.assertEqual(side["override"]["fields"], ["steps"])
        self.assertEqual(side["override"]["own"], [])
        # the merged values are still there, unchanged
        self.assertEqual(back["override"]["values"]["steps"], 9)

    def test_a_view_field_shadowing_the_characters_is_its_own(self):
        self.put({"steps": 9})
        self.put({"steps": 30}, view="04_face")
        face = self.view(view="04_face")
        self.assertEqual(face["override"]["own"], ["steps"])
        self.assertEqual(face["override"]["values"]["steps"], 30)

    def test_reverting_the_view_drops_only_its_own(self):
        self.put({"steps": 9})
        self.put({"prompt": "from behind", "steps": 30}, view="03_back")
        self.assertEqual(self.view()["override"]["own"], ["prompt", "steps"])
        self.ok(A.delete_refs_override(self.ctx, {"ep": self.ep, "ref": "subject:ada",
                                                  "view": "03_back"}))
        back = self.view()
        self.assertEqual(back["override"]["own"], [])
        self.assertEqual(back["override"]["fields"], ["steps"])       # the character's stays
        self.assertEqual(back["override"]["values"]["steps"], 9)

    def test_own_is_a_views_idea_only(self):
        """A ref's own override block has no `own`: every field on it IS its own.
        The field exists to separate a view's from the character's."""
        self.put({"steps": 9}, ref="location:kitchen")
        r = self.refs()["location:kitchen"]
        self.assertEqual(r["views"], [])
        self.assertNotIn("own", r["override"])
        self.assertEqual(r["override"]["fields"], ["steps"])
        # nor on a character's own block, whose fields all four views inherit
        self.put({"steps": 9})
        self.assertNotIn("own", self.refs()["subject:ada"]["override"])

if __name__ == "__main__":
    unittest.main()


class SharedRefRoutesTest(ApiTest):
    """GET /seriesmith/refs/owner-takes, and a server's refs listing answering
    before its sweep (Context.sweep_later)."""

    def show(self):
        from seriesmith import source as S
        show = os.path.join(self.shows, "Shared")
        os.makedirs(show)
        ep1 = S.new_episode(show, "ep01")["ep"]
        s1 = R.load_series(ep1)
        ada = R.find_ref(s1, "subject:ada")
        src = os.path.join(self.tmp, "ada_sheet.png")
        with open(src, "wb") as fh:
            fh.write(png_bytes(64, 64))
        t = R.import_take(s1, ada, R.SHEET_VIEW, src)
        R.pick_take(s1, ada, R.SHEET_VIEW, t.take)
        ep2 = S.new_episode(show, "ep02")["ep"]
        return ep1, ep2

    def test_owner_takes_are_the_picking_episodes_candidates(self):
        ep1, ep2 = self.show()
        got = self.ok(A.get_refs_owner_takes(self.ctx, {"ep": ep2, "ref": "subject:ada"}))
        self.assertEqual(got["owner"], "ep01")
        (t,) = got["takes"]
        self.assertEqual((t["episode"], t["view"], t["picked"]), ("ep01", R.SHEET_VIEW, True))
        # the picture it names is one the file route serves to ep02
        self.ok(A.get_file(self.ctx, {"ep": ep2, "path": t["image"]}))
        # the owner itself has nothing extra, and an unknown ref is a 404
        self.assertEqual(self.ok(A.get_refs_owner_takes(self.ctx, {"ep": ep1, "ref": "subject:ada"}))["takes"], [])
        self.err(A.get_refs_owner_takes(self.ctx, {"ep": ep2, "ref": "subject:nobody"}), 404)

    def test_shared_takes_are_every_sharing_episodes(self):
        """The gallery: a shared ref's candidates across the episodes named."""
        ep1, ep2 = self.show()
        q = {"ep": ep2, "ref": "subject:ada"}
        (t,) = self.ok(A.get_refs_shared_takes(self.ctx, {**q, "from": "ep01"}))["takes"]
        self.assertEqual((t["episode"], t["view"], t["picked"]), ("ep01", R.SHEET_VIEW, True))
        self.ok(A.get_file(self.ctx, {"ep": ep2, "path": t["image"]}))
        # itself, a name twice, one that isn't a sibling, or none: nothing more
        self.assertEqual(len(self.ok(A.get_refs_shared_takes(self.ctx, {**q, "from": "ep02,ep01,ep01,ep09"}))["takes"]), 1)
        self.assertEqual(self.ok(A.get_refs_shared_takes(self.ctx, q))["takes"], [])
        self.err(A.get_refs_shared_takes(self.ctx, {"ep": ep2, "ref": "subject:nobody"}), 404)

    def test_a_server_lists_refs_before_it_sweeps(self):
        import threading
        swept = threading.Event()
        seen = {}

        def sweep(ctx, s):
            seen["thread"] = threading.current_thread().name
            swept.set()
        with mock.patch.object(A, "sweep_refs", side_effect=sweep):
            self.ok(A.get_refs(self.ctx, {"ep": self.ep}))
            self.assertEqual(seen["thread"], threading.current_thread().name)   # a direct caller: first
            swept.clear()
            seen.clear()
            self.ctx.sweep_later = True
            self.ok(A.get_refs(self.ctx, {"ep": self.ep}))
            self.assertTrue(swept.wait(5))
            self.assertEqual(seen["thread"], "seriesmith-sweep-refs")              # a server: after, on a thread
            swept.clear()
            seen.clear()
            self.ok(A.get_refs(self.ctx, {"ep": self.ep, "fresh": "1"}))
            self.assertEqual(seen["thread"], threading.current_thread().name)   # fresh: first


class VoiceOnH3Test(ApiTest):
    """A voice ref's candidates on a video voice model (H3): a dub track of the character's longest
    line, sound only, landed as a candidate once it's made (api._voice_ref_dub, _voiceref_step)."""

    def test_a_voice_on_h3_is_a_dub_track_then_a_candidate(self):
        from seriesmith import takes as T
        from test_hold import speech
        out = self.ok(A.post_refs_generate(self.ctx, {"ep": self.ep, "ref": "voice:cy", "count": 2,
                                                       "target": "minimax_h3_ref2va"}))
        self.assertEqual(out["queued"], [])
        self.assertEqual(len(out["dub_tracks"]), 2)
        self.assertEqual(len(out["steps"]), 2)
        self.assertIn("Absolutely everybody", out["line"])
        tracks = T.dub_tracks(self.ep, out["shot"])
        self.assertEqual(len({t.sidecar["seed"] for t in tracks}), 2)          # each its own seed
        self.assertTrue(all((t.sidecar.get("sound") or {}).get("mode") == "generate" for t in tracks))
        before = len(R.list_takes(R.find_ref(R.load_series(self.ep), "voice:cy"), None))
        # the fake ComfyUI's tracks have no sound: given one, its step lands it as a candidate
        speech(tracks[0].paths.h3_wav, 1.0)
        A._voiceref_step(self.ctx, {"ep": self.ep, "ref": "voice:cy", "shot": out["shot"], "take": tracks[0].take})
        self.settle()
        takes = R.list_takes(R.find_ref(R.load_series(self.ep), "voice:cy"), None)
        self.assertEqual(len(takes), before + 1)
        self.assertEqual(takes[-1].sidecar.get("source"), "imported")
        self.assertIn("dub track", takes[-1].sidecar.get("note") or "")

    def test_its_own_model_can_be_h3(self):
        self.ok(A.put_refs_override(self.ctx, {"ep": self.ep, "ref": "voice:cy",
                                               "fields": {"target": "minimax_h3_ref2va"}}))
        out = self.ok(A.post_refs_generate(self.ctx, {"ep": self.ep, "ref": "voice:cy"}))
        self.assertEqual(len(out["dub_tracks"]), 1)

    def test_its_own_line_is_said_in_place_of_the_scripts(self):
        from seriesmith import takes as T
        words = "Hello darling, this is Cy, and I'm so very pleased to finally meet you all."
        out = self.ok(A.post_refs_generate(self.ctx, {"ep": self.ep, "ref": "voice:cy", "target": "minimax_h3_ref2va",
                                                       "prompt": words}))
        self.assertEqual(out["line"], words)
        (t,) = T.dub_tracks(self.ep, out["shot"])
        with open(t.paths.sidecar.replace(".json", ".shotlist.json"), encoding="utf-8") as fh:
            entry = json.load(fh)["shots"][0]
        said = json.dumps(entry["prompt"])
        self.assertIn(words.replace("'", "\\u0027") if "\\u0027" in said else words, said)
        self.assertNotIn("Absolutely everybody", said)
        self.assertIn("calm, natural, everyday speaking voice", said)        # its own voice, plainly
        self.assertEqual((entry["length"] - 5) % 17, 0)
        self.assertGreater(entry["length"] / 24, 3.0)              # long enough to say it
