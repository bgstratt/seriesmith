"""
The editor API (docs/API.md) through comfy_nodes/h3pipe_api.py, the handler
layer the aiohttp routes wrap. No aiohttp and no ComfyUI: the kitchen_sink
episode is built in a temp dir and ComfyUI is test_render's FakeComfy.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
from seriesmith import api as A  # noqa: E402
from seriesmith import edit as E  # noqa: E402
from seriesmith import jobs as J  # noqa: E402
from seriesmith import takes as T  # noqa: E402
from seriesmith import targets as TG  # noqa: E402
from seriesmith.core.fileio import write_json  # noqa: E402
from seriesmith import ff as FF  # noqa: E402
from test_render import stub_refs, ENV, FIXTURE, FakeComfy, WORKFLOW, play_runner, settle  # noqa: E402

HAVE_FF = bool(FF.have("ffmpeg") and FF.have("ffprobe"))
_BUILT = None                                            # one build, copied per test


def built_episode() -> str:
    """A built kitchen_sink episode (both passes), made once per run."""
    global _BUILT
    if _BUILT is None or not os.path.isdir(_BUILT):   # another module may have cleaned up
        tmp = tempfile.mkdtemp(prefix="h3api_")
        ep = os.path.join(tmp, "ks01")
        os.makedirs(ep)
        shutil.copy(os.path.join(FIXTURE, "series.json"), ep)
        shutil.copy(os.path.join(FIXTURE, "script.md"), os.path.join(ep, "ks01.md"))
        r = E.build_episode(ep)
        assert r["ok"], r
        stub_refs(ep)
        _BUILT = ep
    return _BUILT


def tearDownModule():
    global _BUILT
    if _BUILT:
        shutil.rmtree(os.path.dirname(_BUILT), ignore_errors=True)
        _BUILT = None


class ApiTest(unittest.TestCase):
    build = True

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name
        self.shows = os.path.join(self.tmp, "Shows")
        self.ep = os.path.join(self.shows, "ks01")
        if self.build:
            shutil.copytree(built_episode(), self.ep)
        else:
            os.makedirs(self.ep)
            shutil.copy(os.path.join(FIXTURE, "series.json"), self.ep)
            shutil.copy(os.path.join(FIXTURE, "script.md"), os.path.join(self.ep, "ks01.md"))
        self.user = os.path.join(self.tmp, "user")
        self.comfy = FakeComfy()
        self.events: list[tuple[str, dict]] = []
        self.ctx = A.Context(self.user, self.comfy.url,
                             emit=lambda e, d: self.events.append((e, d)),
                             comfy=J.Comfy(self.comfy.url, client_id="seriesmith"), env={})
        # seriesmith's queue, its local backend playing each graph as FakeComfy would
        self.ctx.runner = play_runner(self.comfy, emit=lambda e, d: self.events.append((e, d)))
        self.ok(A.put_config(self.ctx, {"roots": [self.shows]}))

    def tearDown(self):
        for b in self.comfy.backends.values():
            b.release()
        T.MANAGED = None
        self.comfy.close()
        self._tmp.cleanup()

    def settle(self):
        """Wait for the queue's jobs (those a held run keeps aside)."""
        settle(self.ctx.runner)

    # -- helpers -------------------------------------------------------------

    def ok(self, res, status=200):
        self.settle()
        code, data = res
        self.assertEqual(code, status, data)
        json.dumps(data)                                  # always serialisable
        return data

    def waited(self, res):
        """A master or align the route queued (it answers the job) waited out,
        answered as the route did when it ran in the request: (200, what it
        made) or (its status, its error)."""
        self.settle()
        code, data = res
        if code != 200 or not isinstance(data.get("job"), dict) or "id" not in data["job"]:
            return res
        r = self.ctx.runner.queue.jobs[data["job"]["id"]].result
        if r["state"] == "failed":
            return r.get("status") or 500, {"error": r["error"], "job": r, "log": r.get("log", "")}
        if "result" in r:                                 # align: its answer
            return 200, r["result"]
        return 200, dict(data, output=r["output"], mov=r["mov"], report=r["report"],
                         titles=r["titles"], job=r)

    def err(self, res, status):
        self.settle()
        code, data = res
        self.assertEqual(code, status, data)
        self.assertIsInstance(data.get("error"), str)
        self.assertTrue(data["error"])
        return data["error"]

    def render(self, *shots, pass_="proxy", **kw):
        body = {"ep": self.ep, "pass": pass_, "shots": list(shots) or None}
        body.update(kw)
        return self.ok(A.post_render(self.ctx, body))

    def status(self, pass_="proxy"):
        data = self.ok(A.get_episode(self.ctx, {"ep": self.ep, "pass": pass_}))
        return data, {s["shot"]: s for s in data["shots"]}

    def events_of(self, name):
        return [d for e, d in self.events if e == name]


class ConfigAndRootsTest(ApiTest):
    build = False

    def test_config_roundtrip(self):
        cfg = self.ok(A.get_config(self.ctx, {}))
        self.assertEqual(cfg, {"roots": [os.path.abspath(self.shows)],
                               "comfy": self.comfy.url, "review_copy": False, "version": 1})
        self.assertTrue(os.path.isfile(os.path.join(self.user, "default", "seriesmith",
                                                    "config.json")))
        self.err(A.put_config(self.ctx, {"roots": [os.path.join(self.tmp, "nope")]}), 400)
        self.err(A.put_config(self.ctx, {"roots": "x"}), 400)
        self.err(A.put_config(self.ctx, ["x"]), 400)
        # the review copy in ComfyUI/output is off unless it is asked for, and
        # saving roots again doesn't forget the answer
        self.err(A.put_config(self.ctx, {"roots": [self.shows], "review_copy": "yes"}), 400)
        on = self.ok(A.put_config(self.ctx, {"roots": [self.shows], "review_copy": True}))
        self.assertTrue(on["review_copy"])
        self.assertTrue(self.ok(A.put_config(self.ctx, {"roots": [self.shows]}))["review_copy"])
        off = self.ok(A.put_config(self.ctx, {"roots": [self.shows], "review_copy": False}))
        self.assertFalse(off["review_copy"])

    def test_roots_from_env_without_config_file(self):
        other = os.path.join(self.tmp, "Other")
        os.makedirs(other)
        ctx = A.Context(os.path.join(self.tmp, "fresh"), env={
            "SERIESMITH_ROOTS": os.pathsep.join([self.shows, other])})
        self.assertEqual(self.ok(A.get_config(ctx, {}))["roots"], [self.shows, other])
        self.assertEqual(self.ok(A.get_config(A.Context(self.user + "2", env={}), {}))["roots"],
                         [])

    def test_ep_must_be_inside_a_root(self):
        outside = os.path.join(self.tmp, "Elsewhere", "ep01")
        os.makedirs(outside)
        self.err(A.get_episode(self.ctx, {"ep": outside}), 403)
        self.err(A.post_build(self.ctx, {"ep": outside}), 403)
        self.err(A.get_file(self.ctx, {"ep": outside, "path": "x"}), 403)
        # .. can't climb out of a root
        sneaky = os.path.join(self.shows, "..", "Elsewhere", "ep01")
        self.err(A.get_episode(self.ctx, {"ep": sneaky}), 403)
        # a root's sibling with the same prefix is not inside it
        os.makedirs(self.shows + "2")
        self.err(A.get_episode(self.ctx, {"ep": self.shows + "2"}), 403)
        self.err(A.get_episode(self.ctx, {}), 400)
        self.err(A.get_episode(self.ctx, {"ep": "Shows/ks01"}), 400)
        self.err(A.get_episode(self.ctx, {"ep": os.path.join(self.shows, "nope")}), 404)
        self.err(A.get_episode(self.ctx, {"ep": self.ep, "pass": "draft"}), 400)
        # inside, but never built
        self.err(A.get_episode(self.ctx, {"ep": self.ep}), 404)

    def test_build_ok_and_script_error(self):
        data = self.ok(A.post_build(self.ctx, {"ep": self.ep}))
        self.assertTrue(data["ok"], data)
        self.assertEqual(set(data["passes"]), {"final", "proxy"})
        for p in data["passes"].values():
            self.assertTrue(p["ok"])
            self.assertEqual(p["error"], "")
            self.assertIn("shotlist", p["report"])
        self.assertTrue(os.path.isfile(os.path.join(self.ep, "shotlist", "shotlist_proxy.json")))
        self.assertEqual(self.events_of("seriesmith.episode"), [{"ep": self.ep}])

        shutil.copy(os.path.join(HERE, "fixtures", "errors", "bad_size.md"),
                    os.path.join(self.ep, "ks01.md"))
        data = self.ok(A.post_build(self.ctx, {"ep": self.ep}))
        self.assertFalse(data["ok"])
        self.assertFalse(data["passes"]["final"]["ok"])
        self.assertIn("line 4", data["passes"]["final"]["error"])
        self.assertIn("extreme", data["passes"]["final"]["error"])

    def test_build_without_script(self):
        os.remove(os.path.join(self.ep, "ks01.md"))
        data = self.ok(A.post_build(self.ctx, {"ep": self.ep}))
        self.assertFalse(data["ok"])
        self.assertIn("script", data["error"])



class NewEpisodeTest(ApiTest):
    """P5: POST /seriesmith/episode/new. `parent` is the show's folder, and the
    checks are every other path route's: inside a configured root, or 403."""

    def test_makes_one_and_lists_it(self):
        data = self.ok(A.post_episode_new(self.ctx, {"parent": self.shows, "name": "ep09",
                                                     "title": "Nine"}))
        ep = os.path.join(self.shows, "ep09")
        self.assertEqual(os.path.normcase(data["ep"]), os.path.normcase(ep))
        self.assertEqual(data["files"], ["series.json", "ep09.md"])
        for f in data["files"]:
            self.assertTrue(os.path.isfile(os.path.join(ep, f)), f)
        # kitchen_sink's config names `refs/...`, inside the episode, so that is
        # where this show's pictures go (`../refs/...` would put them one up)
        self.assertEqual(os.path.normcase(data["refs"]),
                         os.path.normcase(os.path.join(ep, "refs")))
        self.assertTrue(os.path.isdir(data["refs"]))
        self.assertTrue(data["check"]["ok"], data["check"])
        self.assertEqual(data["episode"]["name"], "ep09")
        self.assertEqual(data["episode"]["built"], {"final": False, "proxy": False})
        self.assertIn({"ep": ep}, self.events_of("seriesmith.episode"))
        listed = {e["name"] for e in self.ok(A.get_episodes(self.ctx, {}))}
        self.assertIn("ep09", listed)

    def test_the_episode_beside_it_is_the_template(self):
        """kitchen_sink is already there, so its config carries over."""
        data = self.ok(A.post_episode_new(self.ctx, {"parent": self.shows, "name": "ep09"}))
        self.assertEqual(data["template"], "episode")
        self.assertEqual(os.path.normcase(data["from"]), os.path.normcase(self.ep))
        with open(os.path.join(data["ep"], "series.json"), encoding="utf-8") as fh:
            new = json.load(fh)
        with open(os.path.join(self.ep, "series.json"), encoding="utf-8") as fh:
            old = json.load(fh)
        self.assertEqual(new["subjects"], old["subjects"])

    def test_it_builds_straight_away(self):
        data = self.ok(A.post_episode_new(self.ctx, {"parent": self.shows, "name": "ep09"}))
        built = self.ok(A.post_build(self.ctx, {"ep": data["ep"]}))
        self.assertTrue(built["ok"], built)

    def test_outside_every_root(self):
        self.err(A.post_episode_new(self.ctx, {"parent": self.tmp, "name": "ep09"}), 403)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "ep09")))

    def test_a_relative_parent_and_a_missing_one(self):
        self.err(A.post_episode_new(self.ctx, {"parent": "Shows", "name": "ep09"}), 400)
        self.err(A.post_episode_new(self.ctx, {"parent": os.path.join(self.shows, "nope"),
                                               "name": "ep09"}), 404)

    def test_a_name_that_is_no_folder_name_and_one_already_there(self):
        self.err(A.post_episode_new(self.ctx, {"parent": self.shows, "name": "../ep09"}), 400)
        self.err(A.post_episode_new(self.ctx, {"parent": self.shows}), 400)
        self.err(A.post_episode_new(self.ctx, {"parent": self.shows, "name": "ks01"}), 409)


class RefMatchTest(ApiTest):
    """P8: POST /seriesmith/refs/match, and the sheet view through the ref routes."""

    def names(self, *names):
        return self.ok(A.post_refs_match(self.ctx, {"ep": self.ep, "names": list(names)}))

    def test_it_says_where_files_would_go_and_writes_nothing(self):
        r = self.names("ada_sheet_4panel.png", "nothing_is_called_this.png")
        self.assertEqual(len(r["matched"]), 1, r)
        m = r["matched"][0]
        self.assertEqual((m["ref"], m["view"]), ("subject:ada", "sheet"))
        self.assertIn("ada_sheet_4panel", m["why"])
        self.assertEqual(len(r["unmatched"]), 1)
        self.assertEqual(self.events_of("seriesmith.ref"), [])

    def test_an_empty_list_and_a_bad_one(self):
        self.assertEqual(self.names(), {"matched": [], "unmatched": []})
        self.err(A.post_refs_match(self.ctx, {"ep": self.ep, "names": "ada.png"}), 400)
        self.err(A.post_refs_match(self.ctx, {"ep": self.ep, "names": [1, 2]}), 400)
        self.err(A.post_refs_match(self.ctx, {"ep": self.ep}), 400)

    def test_more_names_than_it_will_take(self):
        self.err(A.post_refs_match(
            self.ctx, {"ep": self.ep, "names": [f"f{i}.png" for i in range(A.MATCH_LIMIT + 1)]}), 400)

    def test_outside_the_roots(self):
        self.err(A.post_refs_match(self.ctx, {"ep": self.tmp, "names": ["x.png"]}), 403)

    def test_a_supplied_sheet_through_import_and_pick(self):
        src = os.path.join(self.tmp, "ada_sheet_4panel.png")
        shutil.copy(os.path.join(self.ep, "refs", "ada", "ada_sheet_4panel.png"), src)
        t = self.ok(A.post_refs_import(self.ctx, {"ep": self.ep, "ref": "subject:ada",
                                                  "view": "sheet", "source_path": src,
                                                  "pick": True}))
        self.assertEqual(t["take"], 1)
        ref = next(r for r in self.ok(A.get_refs(self.ctx, {"ep": self.ep}))["refs"]
                   if r["id"] == "subject:ada")
        self.assertEqual(len(ref["takes"]), 1)
        self.assertEqual(ref["picked"], 1)
        self.assertEqual(ref["live_from"], "sheet")

    def test_generating_a_sheet_is_refused(self):
        self.err(A.post_refs_generate(self.ctx, {"ep": self.ep, "ref": "subject:ada",
                                                  "view": "sheet", "count": 1}), 400)

    def test_a_view_that_is_not_one(self):
        self.err(A.post_refs_import(self.ctx, {"ep": self.ep, "ref": "subject:ada",
                                               "view": "sheets", "source_path": "x.png"}), 400)


class ShotDetailP9Test(ApiTest):
    """P9: `GET /seriesmith/shot?target=` answers for a one-off run on that target,
    and `built_values` says what the build compiled where an override changed
    it. Both come from the same planner as `effective`, so they can be compared
    field by field."""

    def detail(self, shot="sh010", **q):
        return self.ok(A.get_shot(self.ctx, dict({"ep": self.ep, "pass": "proxy",
                                                  "shot": shot}, **q)))

    def test_a_one_off_target_sizes_the_answer_its_way(self):
        own = self.detail()
        other = self.detail(target="wan22_ti2v")
        self.assertEqual(own["effective"]["target"], own["target"])
        self.assertEqual(other["effective"]["target"], "wan22_ti2v")
        # the frame grid is the target's, so the length is really different
        self.assertNotEqual(other["effective"]["length"], own["effective"]["length"])
        self.assertTrue(other["effective"]["width"])
        # nothing is saved: asking again without the target is unchanged
        self.assertEqual(self.detail()["effective"], own["effective"])
        self.assertEqual(T.load_overrides(self.ep).get("shots", {}), {})

    def test_the_shots_own_target_answers_the_same_either_way(self):
        own = self.detail()
        self.assertEqual(self.detail(target=own["target"])["effective"]["length"],
                         own["effective"]["length"])

    def test_a_target_that_is_not_there(self):
        self.err(A.get_shot(self.ctx, {"ep": self.ep, "pass": "proxy", "shot": "sh010",
                                       "target": "nope"}), 400)
        self.err(A.get_shot(self.ctx, {"ep": self.ep, "pass": "proxy", "shot": "sh010",
                                       "target": 7}), 400)

    def test_no_built_values_without_an_override(self):
        self.assertNotIn("built_values", self.detail())

    def test_built_values_says_what_the_override_changed(self):
        self.ok(A.put_override(self.ctx, {"ep": self.ep, "shot": "sh010", "pass": "proxy",
                                          "fields": {"steps": 12}}))
        d = self.detail()
        self.assertEqual(d["effective"]["steps"], 12)
        self.assertIn("built_values", d)
        self.assertNotEqual(d["built_values"]["steps"], 12)
        # the same shape as effective, so every field can be compared
        self.assertEqual(sorted(d["built_values"]), sorted(d["effective"]))

    def test_built_values_ignores_every_override_not_just_the_field(self):
        self.ok(A.put_override(self.ctx, {"ep": self.ep, "shot": "sh010", "pass": "proxy",
                                          "fields": {"steps": 12, "seed": "1234"}}))
        d = self.detail()
        self.assertEqual(d["effective"]["seed"], "1234")
        self.assertNotEqual(d["built_values"]["seed"], "1234")
        self.assertEqual(d["built_values"]["target"], d["built_target"])

    def test_a_one_off_target_has_nothing_to_compare(self):
        """An override belongs to a target: on a different one none applies, so
        `built_values` would only repeat `effective` and is left out."""
        self.ok(A.put_override(self.ctx, {"ep": self.ep, "shot": "sh010", "pass": "proxy",
                                          "fields": {"steps": 12}}))
        own = self.detail()
        self.assertEqual(own["effective"]["steps"], 12)
        self.assertIn("built_values", own)
        other = self.detail(target="wan22_ti2v")
        self.assertEqual(other["override"], {})
        self.assertNotIn("built_values", other)


class IssuesRouteTest(ApiTest):
    """P10c: the issue routes the editor drives. The rules themselves are
    tests/test_issues.py's; this is the HTTP shape, the statuses and the event."""

    def add(self, shot="sh010", note="the truck is on the wrong side", **kw):
        body = dict({"ep": self.ep, "pass": "proxy", "shot": shot, "note": note}, **kw)
        return A.post_issues(self.ctx, body)

    def test_add_list_and_the_event(self):
        item = self.ok(self.add())
        self.assertEqual(item["shot"], "sh010")
        self.assertEqual(item["note"], "the truck is on the wrong side")
        self.assertTrue(item["id"])
        self.assertTrue(item["script"])
        self.assertTrue(item["prompt"])
        self.assertEqual(self.events_of("seriesmith.issues"),
                         [{"ep": self.ep, "pass": "proxy", "shot": "sh010", "id": item["id"]}])
        listed = self.ok(A.get_issues(self.ctx, {"ep": self.ep, "pass": "proxy"}))["issues"]
        self.assertEqual([x["id"] for x in listed], [item["id"]])
        self.assertIn("addressed", listed[0])

    def test_listing_without_a_pass_is_everything(self):
        self.add()
        self.add(note="also this", **{"pass": "final"})
        self.assertEqual(len(self.ok(A.get_issues(self.ctx, {"ep": self.ep}))["issues"]), 2)
        self.assertEqual(len(self.ok(A.get_issues(
            self.ctx, {"ep": self.ep, "pass": "proxy"}))["issues"]), 1)

    def test_a_note_that_says_nothing_and_a_shot_that_is_not_there(self):
        self.err(self.add(note="   "), 400)
        self.err(self.add(shot="sh999"), 404)
        self.err(A.post_issues(self.ctx, {"ep": self.ep, "pass": "proxy"}), 400)
        self.err(A.post_issues(self.ctx, {"ep": self.ep, "pass": "draft", "shot": "sh010",
                                          "note": "x"}), 400)

    def test_a_take_can_be_named_and_must_be_a_take(self):
        self.assertEqual(self.ok(self.add(take=2))["take"], 2)
        self.err(self.add(take="soon"), 400)
        self.err(self.add(take=0), 400)

    def test_resolve_one(self):
        a = self.ok(self.add())
        self.ok(self.add(shot="sh020", note="too dark"))
        left = self.ok(A.delete_issues(self.ctx, {"ep": self.ep, "id": a["id"]}))
        self.assertEqual(left["removed"], 1)
        self.assertEqual([x["shot"] for x in left["issues"]], ["sh020"])

    def test_clear_a_pass(self):
        self.add()
        self.add(shot="sh020", note="x")
        self.add(note="a final one", **{"pass": "final"})
        left = self.ok(A.delete_issues(self.ctx, {"ep": self.ep, "pass": "proxy", "clear": "1"}))
        self.assertEqual(left["removed"], 2)
        self.assertEqual([x["pass"] for x in
                          self.ok(A.get_issues(self.ctx, {"ep": self.ep}))["issues"]], ["final"])

    def test_delete_with_nothing_to_do(self):
        self.err(A.delete_issues(self.ctx, {"ep": self.ep}), 400)

    def test_the_export_is_markdown_by_default(self):
        self.ok(self.add())
        data = self.ok(A.get_issues_export(self.ctx, {"ep": self.ep, "pass": "proxy"}))
        self.assertEqual(data["format"], "md")
        self.assertIn("the truck is on the wrong side", data["text"])
        self.assertIn("**The script, as rendered:**", data["text"])
        self.assertNotIn("<!--", data["text"])           # nothing parses it back

    def test_the_export_as_json(self):
        self.ok(self.add())
        data = self.ok(A.get_issues_export(self.ctx, {"ep": self.ep, "pass": "proxy",
                                                      "format": "json"}))
        self.assertEqual(len(data["issues"]), 1)
        self.assertTrue(data["instruction"])
        self.err(A.get_issues_export(self.ctx, {"ep": self.ep, "format": "xml"}), 400)

    def test_no_file_until_a_note_and_outside_the_roots(self):
        self.assertEqual(self.ok(A.get_issues(self.ctx, {"ep": self.ep}))["issues"], [])
        self.assertFalse(os.path.exists(os.path.join(self.ep, "_issues.json")))
        self.err(A.get_issues(self.ctx, {"ep": self.tmp}), 403)
        self.err(A.post_issues(self.ctx, {"ep": self.tmp, "pass": "proxy", "shot": "sh010",
                                          "note": "x"}), 403)

class ReadTest(ApiTest):
    def test_episodes(self):
        eps = self.ok(A.get_episodes(self.ctx, {}))
        self.assertEqual(len(eps), 1)
        e = eps[0]
        self.assertEqual((e["ep"], e["name"], e["script"]), (self.ep, "ks01", "ks01.md"))
        self.assertEqual(e["built"], {"final": True, "proxy": True})
        self.assertGreater(e["shots"], 0)

    def test_file(self):
        q = {"ep": self.ep, "path": "shotlist/shotlist_proxy.json"}
        data = self.ok(A.get_file(self.ctx, q))
        self.assertEqual(os.path.normcase(data["path"]),
                         os.path.normcase(os.path.join(self.ep, "shotlist", "shotlist_proxy.json")))
        self.assertTrue(data["content_type"].startswith("application/json"))
        self.assertTrue(os.path.isfile(data["path"]))
        with open(os.path.join(self.shows, "secret.txt"), "w") as fh:
            fh.write("x")
        for bad in ("../secret.txt", "shotlist/../../secret.txt", "shotlist\\..\\..\\secret.txt",
                    os.path.join(self.shows, "secret.txt"), "/etc/passwd", "C:secret.txt"):
            self.err(A.get_file(self.ctx, {"ep": self.ep, "path": bad}), 400)
        self.err(A.get_file(self.ctx, {"ep": self.ep, "path": "renders/none.mp4"}), 404)
        self.err(A.get_file(self.ctx, {"ep": self.ep, "path": "shotlist"}), 404)
        self.err(A.get_file(self.ctx, {"ep": self.ep}), 400)

    def test_file_shared_refs_one_level_up(self):
        """A show with one refs folder and a series config per episode: the config
        names ../refs/..., and those files have to be servable or every sheet and
        plate in the Refs tab is a broken image. Only refs/ and audio/ of the show
        folder open up — not a sibling episode, not the show's own files."""
        show = os.path.join(self.shows, "Show")
        ep = os.path.join(show, "ep01")
        os.makedirs(os.path.join(show, "refs", "ada"), exist_ok=True)
        os.makedirs(os.path.join(show, "audio"), exist_ok=True)
        os.makedirs(os.path.join(show, "ep02", "renders"), exist_ok=True)
        os.makedirs(ep, exist_ok=True)
        shutil.copy(os.path.join(self.ep, "series.json"), ep)     # the config is IN the episode
        for rel in (("refs", "ada", "sheet.png"), ("audio", "mix.wav"),
                    ("ep02", "renders", "x.mp4"), ("secret.txt",)):
            with open(os.path.join(show, *rel), "w") as fh:
                fh.write("x")
        served = self.ok(A.get_file(self.ctx, {"ep": ep, "path": "../refs/ada/sheet.png"}))
        self.assertEqual(os.path.normcase(served["path"]),
                         os.path.normcase(os.path.join(show, "refs", "ada", "sheet.png")))
        self.ok(A.get_file(self.ctx, {"ep": ep, "path": "../audio/mix.wav"}))
        for bad in ("../secret.txt", "../ep02/renders/x.mp4", "../../secret.txt"):
            self.err(A.get_file(self.ctx, {"ep": ep, "path": bad}), 400)
        # a sibling EPISODE's ref candidates are served (a shared ref's live file
        # can be its pick: refs.owner_takes), and still nothing else of it
        ep2 = os.path.join(show, "ep02")
        shutil.copy(os.path.join(self.ep, "series.json"), ep2)
        with open(os.path.join(ep2, "ep02.md"), "w", encoding="utf-8") as fh:
            fh.write("= ep02  Two\n")
        take = os.path.join(ep2, "refs", "_takes", "subject__ada", "subject__ada_sheet_t01.png")
        os.makedirs(os.path.dirname(take))
        with open(take, "w") as fh:
            fh.write("x")
        self.ok(A.get_file(self.ctx, {"ep": ep, "path": "../ep02/refs/_takes/subject__ada/subject__ada_sheet_t01.png"}))
        for bad in ("../ep02/renders/x.mp4", "../ep02/series.json", "../ep02/refs/_picks.json"):
            self.assertIn(A.get_file(self.ctx, {"ep": ep, "path": bad})[0], (400, 404))

    def test_status_says_what_happens_in_each_shot(self):
        """`action`: the first sentence of the shot's action, for the board."""
        data, shots = self.status()
        with_action = [s for s in data["shots"] if s.get("action")]
        self.assertTrue(with_action)
        for s in with_action:
            self.assertLessEqual(len(s["action"]), E.ACTION_CHARS + 1)
            self.assertNotIn("\n", s["action"])
        self.assertEqual(E.script_actions(os.path.join(self.tmp, "nowhere")), {})

    def test_status_says_how_a_shot_continues(self):
        """`continuous`: the script's mode (a shot's own line, else its sequence's
        for every shot after its first; `none` breaks it), the shot before it in
        the cut, and the frames a latent shot holds. Shots that don't continue
        have none."""
        script = os.path.join(self.ep, "ks01.md")
        with open(script, encoding="utf-8") as fh:
            text = fh.read()
        text = text.replace("# sq04  kitchen\n", "# sq04  kitchen\ncontinuous: latent\n", 1)
        text = text.replace("## sh330\n", "## sh330\ncontinuous: none\n", 1)
        text = text.replace("## sh120\n", "## sh120\ncontinuous: first\n", 1)
        with open(script, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        r = E.build_episode(self.ep)
        self.assertTrue(r["ok"], r)
        _, shots = self.status()
        self.assertNotIn("continuous", shots["sh310"])          # the sequence's first shot
        self.assertEqual(shots["sh320"]["continuous"], {"mode": "latent", "from": "sh310", "hold": 39})
        self.assertNotIn("continuous", shots["sh330"])          # `continuous: none`
        self.assertEqual(shots["sh340"]["continuous"]["from"], "sh330")
        self.assertEqual(shots["sh120"]["continuous"], {"mode": "first", "from": "sh110"})
        self.assertNotEqual(shots["sh120"]["target"], "minimax_h3_ref2va")   # moved to read the frame
        self.assertNotIn("continuous", shots["sh010"])
        self.assertEqual(E.script_continuous(os.path.join(self.tmp, "nowhere")), {})

    def test_thumb_is_a_small_jpeg_made_once(self):
        """The Refs tab shows reference pictures at a few dozen pixels: /thumb
        serves them small, made once into the settings folder and again when
        the file changes; anything it can't shrink is served as it is."""
        from PIL import Image
        pic = os.path.join(self.ep, "refs", "big.png")
        os.makedirs(os.path.dirname(pic), exist_ok=True)
        Image.new("RGBA", (2048, 512), (200, 40, 40, 255)).save(pic)
        code, d = A.get_thumb(self.ctx, {"ep": self.ep, "path": "refs/big.png", "w": "200"})
        self.assertEqual((code, d["content_type"]), (200, "image/jpeg"))
        self.assertTrue(d["path"].startswith(os.path.join(self.ctx.user_dir, "default", "seriesmith", "thumbs")))
        with Image.open(d["path"]) as im:
            self.assertEqual(im.size, (256, 64))                    # 200 rounds up to 256
        self.assertEqual(A.get_thumb(self.ctx, {"ep": self.ep, "path": "refs/big.png", "w": "200"})[1]["path"], d["path"])
        Image.new("RGB", (1024, 1024), (0, 0, 0)).save(pic)          # changed: made again
        self.assertNotEqual(A.get_thumb(self.ctx, {"ep": self.ep, "path": "refs/big.png", "w": "200"})[1]["path"], d["path"])
        with open(os.path.join(self.ep, "refs", "notes.txt"), "w") as fh:
            fh.write("x")
        self.assertEqual(self.ok(A.get_thumb(self.ctx, {"ep": self.ep, "path": "refs/notes.txt"}))["path"],
                         os.path.join(self.ep, "refs", "notes.txt"))
        self.err(A.get_thumb(self.ctx, {"ep": self.ep, "path": "refs/big.png", "w": "big"}), 400)
        self.err(A.get_thumb(self.ctx, {"ep": self.ep, "path": "../../secret.png"}), 400)

    def test_dub_track_of_a_shot_with_no_takes(self):
        # the take it makes lives in the dub folder: announcing it as a shot's take
        # looked in renders/ and found nothing (500 on a shot never rendered)
        out = self.render("sh010", pass_="final", dub_track=True, dub_voice="generate")
        (q,) = out["queued"]
        self.assertEqual(out["errors"], [])
        self.assertNotIn("queued", [d["status"] for d in self.events_of("seriesmith.take")])
        self.assertTrue(self.events_of("seriesmith.episode"))
        self.assertEqual([d.take for d in T.dub_tracks(self.ep, "sh010")], [q["take"]])

    def test_file_after_render(self):
        (q,) = self.render("sh010")["queued"]
        data, shots = self.status()
        mp4 = shots["sh010"]["takes"][0]["mp4"]
        self.assertEqual(mp4, "renders_proxy/sh010/sh010_t01.mp4")
        f = self.ok(A.get_file(self.ctx, {"ep": self.ep, "path": mp4}))
        self.assertEqual(f["content_type"], "video/mp4")

    def test_episode_status_seeds_are_strings(self):
        self.render("sh010", "sh020")
        data, shots = self.status()
        self.assertEqual(data["pass"], "proxy")
        self.assertEqual(data["folder"], "renders_proxy")
        doc = J.load_shotlist(self.ep, "proxy")
        self.assertEqual([s["shot"] for s in data["shots"]], [s["id"] for s in doc["shots"]])
        built = {s["id"]: s["seed"] for s in doc["shots"]}
        t = shots["sh010"]["takes"][0]
        self.assertEqual((t["status"], t["seed"], t["seed_source"]),
                         ("ok", str(built["sh010"]), "stable"))
        self.assertGreater(built["sh010"], 2 ** 53)       # why they are strings
        self.assertEqual(shots["sh030"]["takes"], [])

    def test_shot_detail(self):
        self.render("sh010")
        d = self.ok(A.get_shot(self.ctx, {"ep": self.ep, "pass": "proxy", "shot": "sh010"}))
        self.assertIsInstance(d["built"]["seed"], str)
        self.assertIsInstance(d["effective"]["seed"], str)
        self.assertEqual(d["effective"]["seed"], d["built"]["seed"])
        self.assertIsInstance(d["built_prompt"], str)
        (t,) = d["takes"]
        self.assertEqual(t["sidecar"]["seed"], d["built"]["seed"])
        self.assertEqual(t["files"]["mp4"], "renders_proxy/sh010/sh010_t01.mp4")
        self.assertEqual(t["files"]["shotlist"], "renders_proxy/sh010/sh010_t01.shotlist.json")
        self.err(A.get_shot(self.ctx, {"ep": self.ep, "pass": "proxy", "shot": "sh999"}), 404)
        self.err(A.get_shot(self.ctx, {"ep": self.ep, "pass": "proxy"}), 400)

    def test_download_zip(self):
        """The gallery's Download of a selection: one zip, each file checked as /file checks it."""
        import zipfile
        self.render("sh010")
        files = ["renders_proxy/sh010/sh010_t01.mp4", "renders_proxy/sh010/sh010_t01.shotlist.json"]
        d = self.ok(A.post_download(self.ctx, {"ep": self.ep, "paths": files + files[:1], "name": "pick"}))
        self.assertEqual((d["name"], d["files"]), ("pick.zip", 2))
        path = self.ok(A.get_download(self.ctx, {"id": d["id"]}))["path"]
        with zipfile.ZipFile(path) as z:
            self.assertEqual(z.namelist(), ["sh010_t01.mp4", "sh010_t01.shotlist.json"])
        self.assertEqual(A.zip_names(["a/x.png", "b/x.png", "c/X.png"]), ["x.png", "x_2.png", "X_3.png"])
        self.err(A.post_download(self.ctx, {"ep": self.ep, "paths": ["../../secret.txt"]}), 400)
        self.err(A.post_download(self.ctx, {"ep": self.ep, "paths": []}), 400)
        self.err(A.get_download(self.ctx, {"id": "0" * 32}), 404)
        self.err(A.get_download(self.ctx, {"id": "../x"}), 400)
        # an hour on, it's swept
        A._sweep_zips(A._zips_dir(self.ctx), keep_s=-1)
        self.err(A.get_download(self.ctx, {"id": d["id"]}), 404)

    def test_take_detail(self):
        """The gallery's one take: the prompt it rendered with, even after the shot's changed."""
        self.render("sh010")
        q = {"ep": self.ep, "pass": "proxy", "shot": "sh010", "take": "1"}
        d = self.ok(A.get_take(self.ctx, q))
        shot = self.ok(A.get_shot(self.ctx, {"ep": self.ep, "pass": "proxy", "shot": "sh010"}))
        self.assertEqual(d["prompt"], shot["built_prompt"])
        self.assertEqual(d["sidecar"]["seed"], shot["built"]["seed"])
        self.assertEqual(d["files"]["mp4"], "renders_proxy/sh010/sh010_t01.mp4")
        for r in d["refs"]:
            self.assertEqual(set(r), {"id", "kind", "role", "slot", "path", "sha1", "exists"})
        # the take's prompt is its frozen shotlist's, not the shot's now
        frozen = os.path.join(self.ep, d["files"]["shotlist"])
        doc = T.read_json(frozen)
        doc["shots"][0]["prompt"] = ["what it was told then"]
        write_json(frozen, doc)
        self.assertEqual(self.ok(A.get_take(self.ctx, q))["prompt"], "what it was told then")
        self.err(A.get_take(self.ctx, {**q, "take": "9"}), 404)
        self.err(A.get_take(self.ctx, {**q, "take": "one"}), 400)


class SweepTest(ApiTest):
    def test_a_failed_job_marks_take_failed_with_its_message(self):
        self.comfy.mode = "error"
        self.render("sh010")
        _, shots = self.status()
        t = shots["sh010"]["takes"][0]
        self.assertEqual(t["status"], "failed")
        self.assertEqual(t["save_notes"], "boom")
        self.assertEqual(self.events_of("seriesmith.take")[-1],
                         {"ep": self.ep, "pass": "proxy", "shot": "sh010", "take": 1,
                          "status": "failed", "thumb": None})

    def test_pending_job_is_left_alone(self):
        self.comfy.mode = "hold"
        self.render("sh010")
        _, shots = self.status()
        self.assertEqual(shots["sh010"]["takes"][0]["status"], "queued")
        self.comfy.running, self.comfy.pending = self.comfy.pending, []
        _, shots = self.status()
        self.assertEqual(shots["sh010"]["takes"][0]["status"], "queued")

    def test_job_gone_without_history_is_swept(self):
        T.reserve_take(self.ep, "proxy", "sh010",
                       {"status": "queued", "comfy_prompt_id": "gone",
                        "queued": "2026-01-01T00:00:00+00:00"})
        _, shots = self.status()
        t = shots["sh010"]["takes"][0]
        self.assertEqual(t["status"], "failed")
        self.assertIn("left the ComfyUI queue", t["save_notes"])

    def test_each_shots_takes_are_listed_once(self):
        """The sweep's listing serves the status too (it read every take's record
        twice per load), unless the sweep closed a take: then it's listed again,
        and the closed take shows as closed (the test above)."""
        from unittest import mock
        self.comfy.mode = "hold"
        self.render("sh010")
        listed = []
        real = T.list_takes

        def counting(root, pass_, shot_id, folder=None):
            listed.append(shot_id)
            return real(root, pass_, shot_id, folder)
        with mock.patch.object(T, "list_takes", counting):
            _, shots = self.status()
        self.assertEqual(shots["sh010"]["takes"][0]["status"], "queued")
        self.assertEqual(sorted(listed), sorted(set(listed)))

    def test_no_comfy_means_no_sweep(self):
        T.reserve_take(self.ep, "proxy", "sh010",
                       {"status": "queued", "comfy_prompt_id": "gone",
                        "queued": "2026-01-01T00:00:00+00:00"})
        ctx = A.Context(self.user, "http://127.0.0.1:0", env={})
        data = self.ok(A.get_episode(ctx, {"ep": self.ep, "pass": "proxy"}))
        sh = next(s for s in data["shots"] if s["shot"] == "sh010")
        self.assertEqual(sh["takes"][0]["status"], "queued")

    def test_no_comfy_still_sweeps_what_seriesmiths_queue_lost(self):
        T.reserve_take(self.ep, "proxy", "sh010",
                       {"status": "queued", "comfy_prompt_id": "lost", "backend": "cloud",
                        "queue": "seriesmith", "queued": "2026-01-01T00:00:00+00:00"})
        self.addCleanup(setattr, T, "MANAGED", None)
        self.addCleanup(setattr, T, "QUEUE", None)
        T.MANAGED, T.QUEUE = (lambda: set()), "seriesmith"
        ctx = A.Context(self.user, "http://127.0.0.1:0", env={})
        data = self.ok(A.get_episode(ctx, {"ep": self.ep, "pass": "proxy"}))
        sh = next(s for s in data["shots"] if s["shot"] == "sh010")
        self.assertEqual(sh["takes"][0]["status"], "failed")
        self.assertIn("restarted", sh["takes"][0]["save_notes"])

    def test_another_queues_takes_are_left_alone(self):
        """The command line renders on a queue of its own ("cli") while the server's
        has takes queued: its sweep doesn't fail them (seen live 2026-10-28: two
        of the server's takes marked failed as `seriesmith render` started)."""
        T.reserve_take(self.ep, "proxy", "sh010",
                       {"status": "queued", "comfy_prompt_id": "the-servers", "backend": "local",
                        "queue": "seriesmith", "queued": "2026-01-01T00:00:00+00:00"})
        self.addCleanup(setattr, T, "MANAGED", None)
        self.addCleanup(setattr, T, "QUEUE", None)
        T.MANAGED, T.QUEUE = (lambda: set()), "cli"
        ctx = A.Context(self.user, "http://127.0.0.1:0", env={})
        data = self.ok(A.get_episode(ctx, {"ep": self.ep, "pass": "proxy"}))
        sh = next(s for s in data["shots"] if s["shot"] == "sh010")
        self.assertEqual(sh["takes"][0]["status"], "queued")


class RenderTest(ApiTest):
    def test_no_review_copy_in_comfyui_output_unless_asked(self):
        """A graph may end in its own SaveVideo branch as well as the saver (H3's
        shipped one did until 2026-09-21, and a canvas copy still may). The take
        is saved by H3SaveShot either way, so that second copy into ComfyUI's
        output folder is dropped unless the config asks for it."""
        # a saved canvas copy with a review branch, as ComfyUI would hold it
        graph = J.graph_from(json.load(open(WORKFLOW, encoding="utf-8")))
        images = next(k for k, v in graph.items() if v["class_type"] == "VAEDecode")
        graph["900"] = {"class_type": "CreateVideo", "inputs": {"images": [images, 0], "fps": 24},
                        "_meta": {"title": "Review copy"}}
        graph["901"] = {"class_type": "SaveVideo",
                        "inputs": {"video": ["900", 0], "filename_prefix": "video/H3_shot"},
                        "_meta": {"title": "Daily"}}
        name = f"workflows/{TG.load_target('minimax_h3_ref2va').binding.workflow_name}"
        self.comfy.userdata[name] = graph

        self.render("sh010")
        classes = {v["class_type"] for v in self.comfy.graphs[-1].values()}
        self.assertIn(J.PORTABLE_SAVER, classes)                   # the take itself
        self.assertNotIn("SaveVideo", classes)            # nothing in ComfyUI/output
        self.assertNotIn("CreateVideo", classes)

        self.ok(A.put_config(self.ctx, {"roots": [self.shows], "review_copy": True}))
        self.render("sh020")
        classes = {v["class_type"] for v in self.comfy.graphs[-1].values()}
        self.assertIn("SaveVideo", classes)
        self.assertIn(J.PORTABLE_SAVER, classes)

    def test_the_shipped_h3_graph_has_no_review_branch(self):
        """It was removed on 2026-09-21: renders write the take and nothing else."""
        g = J.graph_from(json.load(open(WORKFLOW, encoding="utf-8")))
        classes = {v["class_type"] for v in g.values()}
        self.assertIn(J.SAVER, classes)
        self.assertNotIn("SaveVideo", classes)
        self.assertNotIn("CreateVideo", classes)

    def test_keep_frames_is_per_render(self):
        """save_frames on the request reaches H3SaveShot, so a take can keep its
        PNG sequence for retouching; absent leaves the workflow's own value."""
        self.render("sh010")
        si = next(v["inputs"] for v in self.comfy.graphs[-1].values()
                  if v["class_type"] == J.PORTABLE_SAVER)
        self.assertFalse(si["save_frames"])               # the graph's own default
        self.render("sh020", save_frames=True)
        si = next(v["inputs"] for v in self.comfy.graphs[-1].values()
                  if v["class_type"] == J.PORTABLE_SAVER)
        self.assertTrue(si["save_frames"])
        self.err(A.post_render(self.ctx, {"ep": self.ep, "pass": "proxy", "shots": ["sh030"],
                                          "save_frames": "yes"}), 400)

    def test_latent_is_kept_on_final_by_default(self):
        """Phase 13a: a final render links the sampler's latent into H3SaveShot
        and says so in the sidecar; proxy doesn't; save_latent overrides both."""
        def saver_inputs():
            return next(v["inputs"] for v in self.comfy.graphs[-1].values()
                        if v["class_type"] == J.PORTABLE_SAVER)

        def sampler_id():
            return next(k for k, v in self.comfy.graphs[-1].items()
                        if v["class_type"] == "SamplerCustomAdvanced")

        self.render("sh010")
        self.assertNotIn("latent", saver_inputs())
        self.assertNotIn("save_latent", T.get_take(self.ep, "proxy", "sh010", 1).sidecar)

        self.render("sh010", pass_="final")
        self.assertEqual(saver_inputs()["latent"], [sampler_id(), 0])
        self.assertIs(T.get_take(self.ep, "final", "sh010", 1).sidecar["save_latent"], True)

        self.render("sh020", pass_="final", save_latent=False)
        self.assertNotIn("latent", saver_inputs())
        self.render("sh020", save_latent=True)
        self.assertEqual(saver_inputs()["latent"], [sampler_id(), 0])
        self.err(A.post_render(self.ctx, {"ep": self.ep, "pass": "final", "shots": ["sh030"],
                                          "save_latent": "yes"}), 400)

    def test_queue_skip_redo(self):
        data = self.render("sh010", "sh020", note="first")
        self.assertEqual([q["shot"] for q in data["queued"]], ["sh010", "sh020"])
        doc = J.load_shotlist(self.ep, "proxy")
        seeds = {s["id"]: s["seed"] for s in doc["shots"]}
        for q in data["queued"]:
            self.assertEqual((q["take"], q["seed"], q["seed_source"]),
                             (1, str(seeds[q["shot"]]), "stable"))
            self.assertTrue(q["prompt_id"])
        self.assertEqual((data["skipped"], data["errors"]), ([], []))
        # the queued take is on disk as the CLI writes it, then closed by the "saver"
        t = T.get_take(self.ep, "proxy", "sh010", 1)
        self.assertEqual(t.sidecar["comfy_prompt_id"], data["queued"][0]["prompt_id"])
        self.assertEqual(t.sidecar["note"], "first")
        self.assertTrue(os.path.isfile(t.paths.shotlist))
        g = self.comfy.graphs[0]
        si = next(v["inputs"] for v in g.values() if v["class_type"] == J.PORTABLE_SAVER)
        self.assertTrue(si["run"].startswith("ks01_proxy_sh010_t01_"))
        # each queued, then each ended (its job may end before the route answers)
        self.assertEqual(sorted(d["status"] for d in self.events_of("seriesmith.take")),
                         ["ok", "ok", "queued", "queued"])
        self.assertTrue(self.events_of("seriesmith.episode"))
        self.assertEqual({d["ep"] for d in self.events_of("seriesmith.episode")}, {self.ep})

        data = self.render("sh010")
        self.assertEqual(data["queued"], [])
        self.assertEqual(data["skipped"], [{"shot": "sh010", "take": 1,
                                            "reason": "has a usable take (pass redo: true)"}])

        data = self.render("sh010", redo=True, seed="123", parent_take=1,
                           loras=[{"name": "a.safetensors", "strength": 0.5}], steps=6)
        (q,) = data["queued"]
        self.assertEqual((q["take"], q["seed"], q["seed_source"]), (2, "123", "typed"))
        sc = T.get_take(self.ep, "proxy", "sh010", 2).sidecar
        self.assertEqual((sc["seed"], sc["parent_take"], sc["steps"]), (123, 1, 6))
        self.assertEqual(sc["loras"], [{"name": "a.safetensors", "strength": 0.5}])

        big = str(2 ** 63 - 25)
        (q,) = self.render("sh010", redo=True, seed=big)["queued"]
        self.assertEqual(q["seed"], big)
        self.assertEqual(T.get_take(self.ep, "proxy", "sh010", 3).sidecar["seed"], int(big))

        data = self.render("sh010", redo=True, seed_mode="new")
        self.assertEqual(data["queued"][0]["seed_source"], "new")

    def test_busy_take_is_skipped(self):
        self.comfy.mode = "hold"
        self.render("sh010")
        data = self.render("sh010")
        self.assertEqual(data["skipped"][0]["reason"], "t01 is still queued")

    def test_errors(self):
        data = self.render("sh999", "sh010")
        self.assertEqual(data["errors"][0]["shot"], "sh999")
        self.assertIn("not in", data["errors"][0]["error"])
        self.assertEqual([q["shot"] for q in data["queued"]], ["sh010"])

        # a graph the backend refuses: the take is queued, and fails when its job starts
        self.comfy.mode = "reject"
        self.events.clear()
        data = self.render("sh020")
        self.assertEqual([q["shot"] for q in data["queued"]], ["sh020"])
        t = T.get_take(self.ep, "proxy", "sh020", 1)
        self.assertEqual(t.status, "failed")
        self.assertIn("bad input", t.sidecar["save_notes"])
        self.assertEqual(self.events_of("seriesmith.take")[-1]["status"], "failed")

    def test_bad_input(self):
        for body in ({"seed": "12x"}, {"seed": -1}, {"seed_mode": "odd"}, {"shots": "sh010"},
                     {"steps": 0}, {"loras": [{"strength": 1}]}, {"redo": "yes"},
                     {"prompt": 5}, {"pass": "draft"}):
            b = {"ep": self.ep, "pass": "proxy", "shots": ["sh010"]}
            b.update(body)
            self.err(A.post_render(self.ctx, b), 400)
        self.err(A.post_render(self.ctx, "nope"), 400)
        self.assertEqual(self.comfy.graphs, [])

    def test_all_shots_when_shots_is_null(self):
        data = self.render()
        self.assertEqual(len(data["queued"]), len(J.load_shotlist(self.ep, "proxy")["shots"]))


class CancelTest(ApiTest):
    def cancel(self, take=1, status=200):
        res = A.post_cancel(self.ctx, {"ep": self.ep, "pass": "proxy", "shot": "sh010",
                                       "take": take})
        return self.ok(res) if status == 200 else self.err(res, status)

    def test_waiting_job_leaves_the_queue(self):
        self.comfy.mode = "hold"
        self.render("sh020")                              # runs, held: sh010 waits behind it
        (q,) = self.render("sh010")["queued"]
        self.assertEqual(self.ctx.runner.queue.jobs[q["prompt_id"]].status, "queued")
        data = self.cancel()
        self.assertEqual((data["status"], data["save_notes"]),
                         ("failed", "canceled before it ran"))
        self.assertEqual(self.ctx.runner.queue.jobs[q["prompt_id"]].status, "canceled")
        self.assertEqual(self.events_of("seriesmith.take")[-1]["status"], "failed")
        self.assertEqual(self.comfy.posts, [])

    def test_running_job_is_stopped(self):
        self.comfy.mode = "hold"
        (q,) = self.render("sh010")["queued"]
        data = self.cancel()
        self.assertEqual((data["status"], data["save_notes"]), ("failed", "canceled"))
        self.assertEqual(self.ctx.runner.queue.jobs[q["prompt_id"]].status, "canceled")
        self.assertEqual(self.comfy.posts, [])

    def test_not_queued(self):
        self.render("sh010")
        self.assertIn("not queued", self.cancel(status=409))
        self.cancel(take=7, status=404)
        self.cancel(take="x", status=400)


class CutTest(ApiTest):
    def pick(self, take, status=200, **kw):
        body = {"ep": self.ep, "pass": "proxy", "shot": "sh010", "take": take}
        body.update(kw)
        res = A.put_pick(self.ctx, body)
        return self.ok(res) if status == 200 else self.err(res, status)

    def test_pick(self):
        self.render("sh010")
        self.render("sh010", redo=True)
        cut = self.pick(1)["cut"]
        self.assertIn({"shot": "sh010", "take": 1}, cut["proxy"])
        self.assertEqual(cut["episode"], "ks01")
        _, shots = self.status()
        self.assertEqual((shots["sh010"]["cut"]["take"], shots["sh010"]["cut"]["picked"]),
                         (1, True))
        self.assertEqual(self.events_of("seriesmith.episode")[-1], {"ep": self.ep})
        cut = self.pick(None)["cut"]
        self.assertIn({"shot": "sh010"}, cut["proxy"])
        self.assertEqual(self.status()[1]["sh010"]["cut"]["take"], 2)

        self.comfy.mode = "error"
        self.render("sh010", redo=True)                  # t03 stays queued until swept
        self.assertIn("force", self.pick(3, status=409))
        self.assertIn({"shot": "sh010", "take": 3}, self.pick(3, force=True)["cut"]["proxy"])
        self.pick(9, status=404)
        self.pick(1, status=404, shot="sh999")
        self.pick(0, status=400)

    def test_placeholder_from_other_pass(self):
        self.render("sh010", pass_="proxy")
        cut = self.ok(A.put_pick(self.ctx, {"ep": self.ep, "pass": "final", "shot": "sh010",
                                            "take": 1, "from_pass": "proxy"}))["cut"]
        self.assertIn({"shot": "sh010", "pass": "proxy", "take": 1}, cut["final"])

    def test_cut_replace(self):
        order = [s["id"] for s in J.load_shotlist(self.ep, "proxy")["shots"]]
        entries = [{"shot": order[1], "trim_in": 3, "locked": True, "note": "tight"},
                   {"shot": order[0], "take": 2, "pass": "final"},
                   {"shot": "sh999", "trim_out": 0}]
        cut = self.ok(A.put_cut(self.ctx, {"ep": self.ep, "pass": "proxy",
                                           "entries": entries}))["cut"]
        self.assertEqual(cut["proxy"], [
            {"shot": order[1], "trim_in": 3, "locked": True, "note": "tight"},
            {"shot": order[0], "take": 2, "pass": "final"},
            {"shot": "sh999"}])
        self.assertEqual(T.load_cut(self.ep)["proxy"], cut["proxy"])
        data, shots = self.status()
        names = [s["shot"] for s in data["shots"]]
        self.assertLess(names.index(order[1]), names.index(order[0]))
        self.assertLess(names.index(order[0]), names.index("sh999"))
        self.assertEqual(len(names), len(order) + 1)
        self.assertTrue(shots["sh999"]["orphan"])
        self.assertEqual(self.events_of("seriesmith.episode")[-1], {"ep": self.ep})
        for bad in ([{"take": 1}], [{"shot": "a"}, {"shot": "a"}], [{"shot": "a", "trim_in": -1}],
                    [{"shot": "a", "colour": "red"}], "x"):
            self.err(A.put_cut(self.ctx, {"ep": self.ep, "pass": "proxy", "entries": bad}), 400)

    def test_cut_fades_and_dissolves(self):
        order = [s["id"] for s in J.load_shotlist(self.ep, "proxy")["shots"]]
        cut = self.ok(A.put_cut(self.ctx, {"ep": self.ep, "pass": "proxy", "entries": [
            {"shot": order[0], "fade_in": 12, "fade_out": 0},
            {"shot": order[1], "dissolve": 8}]}))["cut"]
        self.assertEqual(cut["proxy"][:2], [{"shot": order[0], "fade_in": 12},
                                            {"shot": order[1], "dissolve": 8}])
        _, shots = self.status()
        c = shots[order[0]]["cut"]
        self.assertEqual((c["fade_in"], c["fade_out"], c["dissolve"]), (12, 0, 0))
        self.assertEqual(shots[order[1]]["cut"]["dissolve"], 8)
        for bad in ({"fade_in": -1}, {"fade_out": 241}, {"dissolve": 2.5}, {"dissolve": "8"}):
            self.err(A.put_cut(self.ctx, {"ep": self.ep, "pass": "proxy", "entries": [
                dict({"shot": order[0]}, **bad)]}), 400)

    def test_cut_colour(self):
        order = [s["id"] for s in J.load_shotlist(self.ep, "proxy")["shots"]]
        cut = self.ok(A.put_cut(self.ctx, {"ep": self.ep, "pass": "proxy", "entries": [
            {"shot": order[0], "color": {"exposure": 0.5, "warmth": 0, "black": -0.0501}},
            {"shot": order[1], "color": {"saturation": 0}}]}))["cut"]
        # what isn't 0 is kept, rounded; all zeros is no colour
        self.assertEqual(cut["proxy"][:2], [
            {"shot": order[0], "color": {"exposure": 0.5, "black": -0.05}}, {"shot": order[1]}])
        _, shots = self.status()
        self.assertEqual(shots[order[0]]["cut"]["color"], {"exposure": 0.5, "black": -0.05})
        self.assertIsNone(shots[order[1]]["cut"]["color"])
        for bad in ({"exposure": 3}, {"hue": 0.1}, {"warmth": "warm"}, "warm"):
            msg = self.err(A.put_cut(self.ctx, {"ep": self.ep, "pass": "proxy", "entries": [
                {"shot": order[0], "color": bad}]}), 400)
            self.assertIn(order[0], msg)


class OverrideTest(ApiTest):
    def put(self, fields, status=200, **kw):
        body = {"ep": self.ep, "pass": "proxy", "shot": "sh020", "fields": fields}
        body.update(kw)
        res = A.put_override(self.ctx, body)
        return self.ok(res) if status == 200 else self.err(res, status)

    def built(self, pass_):
        return next(s for s in J.load_shotlist(self.ep, pass_)["shots"] if s["id"] == "sh020")

    def block(self):
        return T.load_overrides(self.ep)["shots"]["sh020"][T.DEFAULT_TARGET]

    def test_set_and_clear(self):
        big = str(2 ** 63 - 7)
        data = self.put({"prompt": "calmer", "seed": big, "steps": 6, "note": "n"})["override"]
        self.assertEqual(data["proxy"], {"prompt": "calmer", "seed": big, "steps": 6,
                                         "note": "n", "stale": False})
        self.assertEqual(data["final"], {"seed": big, "note": "n", "stale": False})
        b = self.block()
        self.assertEqual(b["seed"], int(big))
        self.assertEqual(b["proxy"]["base_hash"], J.story_hash(self.built("proxy")))
        self.assertNotIn("final", b)
        self.assertEqual(self.events_of("seriesmith.episode")[-1], {"ep": self.ep})
        # a render now uses it
        (q,) = self.render("sh020")["queued"]
        self.assertEqual((q["seed"], q["seed_source"]), (big, "override"))

        # null clears one field; the others stay
        data = self.put({"seed": None, "steps": None})["override"]
        self.assertEqual(data["proxy"], {"prompt": "calmer", "note": "n", "stale": False})

        # DELETE one pass keeps the shared fields; DELETE all removes the shot
        data = self.ok(A.delete_override(self.ctx, {"ep": self.ep, "shot": "sh020",
                                                    "pass": "proxy"}))["override"]
        self.assertEqual(data["proxy"], {"note": "n", "stale": False})
        self.put({"model": "m.safetensors"})
        self.ok(A.delete_override(self.ctx, {"ep": self.ep, "shot": "sh020"}))
        self.assertNotIn("sh020", T.load_overrides(self.ep)["shots"])

    def test_both_passes_stamp_their_own_build(self):
        loras = [{"name": "a.safetensors", "strength": 0.6}]
        data = self.put({"loras": loras, "model": "m.safetensors"}, both=True)["override"]
        for ps in ("final", "proxy"):
            self.assertEqual(data[ps]["loras"], loras)
            self.assertEqual(self.block()[ps]["base_hash"], J.story_hash(self.built(ps)))
        self.assertNotEqual(self.block()["final"]["base_hash"],
                            self.block()["proxy"]["base_hash"])

    def test_size_override_same_as_the_cli(self):
        self.assertEqual(self.put({"size": "1344x768"})["override"]["proxy"]["size"], "1344x768")
        self.err(A.put_override(self.ctx, {"ep": self.ep, "pass": "proxy", "shot": "sh020",
                                           "fields": {"size": "huge"}}), 400)
        via_api = T.read_json(os.path.join(self.ep, "overrides.json"))
        os.remove(os.path.join(self.ep, "overrides.json"))
        r = subprocess.run([sys.executable, "-m", "seriesmith.commands", "override", self.ep,
                            "sh020", "--proxy", "--size", "1344x768"], capture_output=True, env=ENV)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(T.read_json(os.path.join(self.ep, "overrides.json")), via_api)
        self.assertIsNone(self.put({"size": None})["override"]["proxy"].get("size"))

    def test_same_file_as_the_cli(self):
        self.put({"steps": 10, "seed": "5", "loras": ["b.safetensors:0.4"]})
        via_api = T.read_json(os.path.join(self.ep, "overrides.json"))
        os.remove(os.path.join(self.ep, "overrides.json"))
        r = subprocess.run([sys.executable, "-m", "seriesmith.commands", "override", self.ep,
                            "sh020", "--proxy", "--steps", "10", "--seed", "5",
                            "--lora", "b.safetensors:0.4"], capture_output=True, env=ENV)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(T.read_json(os.path.join(self.ep, "overrides.json")), via_api)

    def test_stale_after_rebuild(self):
        self.put({"prompt": "x"})
        ov = T.load_overrides(self.ep)
        T.set_override(ov, "sh020", "proxy", base_hash="old")
        T.save_overrides(self.ep, ov)
        data = self.ok(A.delete_override(self.ctx, {"ep": self.ep, "shot": "sh020",
                                                    "pass": "final"}))["override"]
        self.assertTrue(data["proxy"]["stale"])
        _, shots = self.status()
        self.assertTrue(shots["sh020"]["override"]["stale"])

    def test_bad_input(self):
        self.put({"colour": "red"}, status=400)
        self.put({"seed": "abc"}, status=400)
        self.put({"steps": "6"}, status=400)
        self.put("x", status=400)
        self.put({"seed": "1"}, status=404, shot="sh999")


@unittest.skipUnless(HAVE_FF, "ffmpeg/ffprobe not on PATH")
class AssembleTest(ApiTest):
    def test_errors_are_results(self):
        # nothing rendered
        data = self.ok(A.post_assemble(self.ctx, {"ep": self.ep, "pass": "proxy"}))
        self.assertFalse(data["ok"])
        self.assertIsNone(data["output"])
        self.assertIn("nothing rendered", data["report"])
        # FakeComfy's mp4s are empty files: ffmpeg fails, and says so
        self.render("sh010")
        data = self.ok(A.post_assemble(self.ctx, {"ep": self.ep, "pass": "proxy",
                                                  "partial": True}))
        self.assertFalse(data["ok"])
        self.assertTrue(data["error"])
        self.err(A.post_assemble(self.ctx, {"ep": self.ep, "partial": "yes"}), 400)
        self.err(A.post_assemble(self.ctx, {"ep": self.ep, "publish": "yes"}), 400)
        # publishing waits for a cut: a failed assemble is returned as it is
        data = self.ok(A.post_assemble(self.ctx, {"ep": self.ep, "pass": "proxy",
                                                  "publish": True}))
        self.assertFalse(data["ok"])
        self.assertNotIn("published", data)

    def test_xml(self):
        # nothing is encoded, so FakeComfy's empty mp4 is enough; a missing shot
        # is skipped, partial or not
        self.render("sh010")
        data = self.ok(A.post_assemble(self.ctx, {"ep": self.ep, "pass": "proxy",
                                                  "partial": False, "xml": True}))
        self.assertTrue(data["ok"], data["report"])
        self.assertTrue(data["output"].endswith(".xml"))
        self.assertTrue(os.path.isfile(os.path.join(self.ep, *data["output"].split("/"))))
        self.err(A.post_assemble(self.ctx, {"ep": self.ep, "xml": "yes"}), 400)
        self.err(A.post_assemble(self.ctx, {"ep": self.ep, "xml": True, "publish": True}), 400)


class SeedTest(unittest.TestCase):
    def test_seeds_out(self):
        self.assertEqual(A.seeds_out({"seed": 2 ** 63 - 1, "x": [{"seed": 5, "take": 2}],
                                      "y": {"seed": None}, "z": True}),
                         {"seed": str(2 ** 63 - 1), "x": [{"seed": "5", "take": 2}],
                          "y": {"seed": None}, "z": True})

    def test_seed_in(self):
        self.assertEqual(A.seed_in("6430499148929255544"), 6430499148929255544)
        self.assertEqual(A.seed_in(12), 12)
        self.assertIsNone(A.seed_in(None))
        for bad in ("", "1.5", "-3", True, 1.0, "1e5", str(2 ** 64)):
            with self.assertRaises(A.ApiError):
                A.seed_in(bad)


if __name__ == "__main__":
    unittest.main()


class MissingRefsAndBrowseTest(ApiTest):
    def remove_plate(self, rel):
        os.remove(os.path.join(self.ep, rel))

    def test_missing_ref_blocks_unless_render_anyway(self):
        _, shots = self.status()
        self.assertEqual(shots["sh010"]["missing_refs"], [])
        plate = next(r for r in J.ref_slots(J.load_shotlist(self.ep, "proxy"),
                                            J.load_shotlist(self.ep, "proxy")["shots"][0])
                     if r["slot"] == "Picture 4")["path"]
        self.remove_plate(plate)
        _, shots = self.status()
        self.assertEqual([m["slot"] for m in shots["sh010"]["missing_refs"]], ["Picture 4"])
        res = self.render("sh010")
        self.assertEqual(res["queued"], [])
        self.assertIn("missing refs", res["skipped"][0]["reason"])
        self.assertEqual(self.comfy.graphs, [])
        res = self.render("sh010", allow_missing_refs=True)
        self.assertEqual(len(res["queued"]), 1)
        t = T.get_take(self.ep, "proxy", "sh010", res["queued"][0]["take"])
        self.assertEqual(T.read_json(t.paths.shotlist)["shots"][0]["missing_refs"], "blank")
        self.assertEqual(t.sidecar["missing_refs"], ["Picture 4"])
        self.err(A.post_render(self.ctx, {"ep": self.ep, "allow_missing_refs": "yes"}), 400)

    def test_browse(self):
        top = self.ok(A.get_browse(self.ctx, {}))
        self.assertIsNone(top["parent"])
        self.assertTrue(top["dirs"])
        res = self.ok(A.get_browse(self.ctx, {"path": self.shows}))
        (d,) = res["dirs"]
        self.assertEqual((d["name"], d["episode"], d["series_config"]), ("ks01", True, True))
        self.assertEqual(os.path.normcase(res["parent"]), os.path.normcase(self.tmp))
        self.assertTrue(self.ok(A.get_browse(self.ctx, {"path": self.ep}))["episode"])
        self.err(A.get_browse(self.ctx, {"path": os.path.join(self.tmp, "nope")}), 404)


class BrowseFilesTest(ApiTest):
    build = False

    def test_files_mode(self):
        open(os.path.join(self.ep, "a.PNG"), "wb").close()
        open(os.path.join(self.ep, "b.wav"), "wb").close()
        res = self.ok(A.get_browse(self.ctx, {"path": self.ep, "files": "image"}))
        self.assertEqual([f["name"] for f in res["files"]], ["a.PNG"])
        res = self.ok(A.get_browse(self.ctx, {"path": self.ep, "files": "audio"}))
        self.assertEqual([f["name"] for f in res["files"]], ["b.wav"])
        self.assertNotIn("files", self.ok(A.get_browse(self.ctx, {"path": self.ep})))
        self.err(A.get_browse(self.ctx, {"path": self.ep, "files": "text"}), 400)
