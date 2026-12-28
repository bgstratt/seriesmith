"""
Splitting and merging shots (docs/SPLITTING.md): the script (core/board.split_shot, merge_shots),
a shot's lines divided by the recording's words (splitshot.divide_lines), and on the built
kitchen_sink episode the routes: POST /seriesmith/shot/split, /merge, /split/undo (the razor
through a picked take, cut.json and mix.json kept where they were, undo).
"""
from __future__ import annotations

import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from seriesmith import api as A  # noqa: E402
from seriesmith import mix as MX  # noqa: E402
from seriesmith import splitshot as SS  # noqa: E402
from seriesmith import takes as T  # noqa: E402
from seriesmith.core import board as BD  # noqa: E402
import test_api  # noqa: E402
from test_api import ApiTest  # noqa: E402
from test_takeimport import E_order, make_video  # noqa: E402


def tearDownModule():
    test_api.tearDownModule()


SCRIPT = """= ep01  X

# sq01  porch

// section: intro
## sh010
audio: 10.000-20.000
who: dad
first: refs/a.png
continuous: first
// dur: 10   (align)
Dad sings by the fire.
DAD (singing): one two three.
DAD (singing): four five six seven.
sound: crickets

## sh020
who: kid
last: refs/b.png
dur: 3
Kid looks up.
KID: hi.
"""


class BoardSplitTest(unittest.TestCase):
    def split(self, at=4.0, way=None):
        doc = BD.read(SCRIPT)
        new = BD.split_shot(doc, BD.shot_block(doc, "sh010"), at, 10.0, way)
        return doc, new

    def test_the_left_keeps_what_it_was_and_ends_at_the_split(self):
        doc, new = self.split(way=["left", ("DAD (singing): four five", "DAD (singing): six seven.")])
        self.assertEqual(new, "sh015")
        left = doc["blocks"][BD.shot_block(doc, "sh010")]["lines"]
        right = doc["blocks"][BD.shot_block(doc, "sh015")]["lines"]
        self.assertIn("// section: intro\n", left)
        self.assertIn("audio: 10.000-14.000\n", left)
        self.assertIn("// dur: 4   (align)\n", left)
        self.assertIn("first: refs/a.png\n", left)
        self.assertIn("continuous: first\n", left)
        self.assertEqual([ln for ln in left if ln.startswith("DAD")],
                         ["DAD (singing): one two three.\n", "DAD (singing): four five\n"])
        # the new shot: the rest of the window, the cast and the action copied, marked
        self.assertEqual(right[0], "## sh015\n")
        self.assertIn("audio: 14.000-20.000\n", right)
        self.assertIn("// dur: 6   (align)\n", right)
        self.assertIn("who: dad\n", right)
        self.assertIn("sound: crickets\n", right)
        self.assertIn("// split from sh010: give it its own action\n", right)
        self.assertIn("Dad sings by the fire.\n", right)
        self.assertEqual([ln for ln in right if ln.startswith("DAD")], ["DAD (singing): six seven.\n"])
        for gone in ("first:", "continuous:", "// section"):
            self.assertFalse(any(ln.startswith(gone) for ln in right), gone)
        self.assertEqual(BD.own_action(doc, BD.shot_block(doc, "sh015")), "")
        # and it still reads as the same script around it
        self.assertEqual([b["shot"]["id"] for b in BD.read(BD.text_of(doc))["blocks"] if b["kind"] == "shot"],
                         ["sh010", "sh015", "sh020"])

    def test_merge_puts_it_back(self):
        doc, _ = self.split(way=["left", ("DAD (singing): four five", "DAD (singing): six seven.")])
        again = BD.read(BD.text_of(doc))
        self.assertEqual(BD.merge_shots(again, BD.shot_block(again, "sh010"), 10.0), "sh015")
        self.assertEqual(BD.text_of(again).rstrip("\n"), SCRIPT.rstrip("\n"))

    def test_merge_takes_the_second_s_last_and_lines(self):
        doc = BD.read(SCRIPT)
        BD.merge_shots(doc, BD.shot_block(doc, "sh010"), 13.0)
        lines = doc["blocks"][BD.shot_block(doc, "sh010")]["lines"]
        self.assertIn("last: refs/b.png\n", lines)
        self.assertIn("KID: hi.\n", lines)
        self.assertIn("audio: 10.000-23.000\n", lines)
        self.assertNotIn("Kid looks up.\n", lines)

    def test_a_held_shot_keeps_its_picture_on_both_sides(self):
        doc = BD.read("## sh010\ntarget: hold\nfirst: a.png\nStand-in.\n")
        new = BD.split_shot(doc, 1, 2, 5)
        right = doc["blocks"][BD.shot_block(doc, new)]["lines"]
        self.assertIn("first: a.png\n", right)
        self.assertIn("dur: 3\n", right)
        self.assertIn("dur: 2\n", doc["blocks"][1]["lines"])

    def test_the_new_id_is_as_wide_as_the_script_s(self):
        # a script numbered sh0180, sh0190 gets sh0185, not sh185
        doc = BD.read("## sh0180\ndur: 5\nA.\n\n## sh0190\ndur: 2\nB.\n")
        self.assertEqual(BD.split_shot(doc, BD.shot_block(doc, "sh0180"), 3, 5), "sh0185")
        doc = BD.read("## sh010\ndur: 5\nA.\n\n## sh020\ndur: 2\nB.\n")
        self.assertEqual(BD.split_shot(doc, BD.shot_block(doc, "sh010"), 3, 5), "sh015")

    def test_refusals(self):
        doc = BD.read(SCRIPT)
        with self.assertRaises(BD.BoardError):
            BD.split_shot(doc, BD.shot_block(doc, "sh010"), 10.0, 10.0)
        with self.assertRaises(BD.BoardError):
            BD.merge_shots(doc, BD.shot_block(doc, "sh020"), 3.0)
        doc = BD.read("# sq01 a\n\n## sh010\ndur: 2\nA.\n\n# sq02 b\n\n## sh020\ndur: 2\nB.\n")
        with self.assertRaises(BD.BoardError):
            BD.merge_shots(doc, BD.shot_block(doc, "sh010"), 4.0)


class HeldPictureTest(unittest.TestCase):
    def test_a_held_shot_s_new_half_holds_its_picture(self):
        import tempfile
        from seriesmith.core import fileio
        with tempfile.TemporaryDirectory() as root:
            fileio.write_bytes(SS.held_picture(root, "sh010"), b"card")
            os.makedirs(os.path.dirname(SS.held_picture(root, "sh010")), exist_ok=True)
            SS._share_held_picture(root, "sh010", "sh015")
            with open(SS.held_picture(root, "sh015"), "rb") as fh:
                self.assertEqual(fh.read(), b"card")
            fileio.write_bytes(SS.held_picture(root, "sh015"), b"its own")
            SS._share_held_picture(root, "sh010", "sh015")             # one already there is kept
            with open(SS.held_picture(root, "sh015"), "rb") as fh:
                self.assertEqual(fh.read(), b"its own")


class DivideLinesTest(unittest.TestCase):
    WORDS = [{"word": w, "start": 10.0 + i * 0.5, "end": 10.4 + i * 0.5}
             for i, w in enumerate("one two three four five six seven".split())]
    LINES = ["DAD (singing): one two three.", "DAD (singing): four five six seven."]

    def test_each_line_goes_where_it_s_heard(self):
        way, moved = SS.divide_lines(self.LINES, self.WORDS, 10.0, 20.0, 11.6)
        self.assertEqual((way, moved), (["left", "right"], 1))

    def test_a_line_across_the_split_is_divided_at_a_word(self):
        way, _ = SS.divide_lines(self.LINES, self.WORDS, 10.0, 20.0, 12.3)
        self.assertEqual(way, ["left", ("DAD (singing): four five", "DAD (singing): six seven.")])

    def test_a_word_over_goes_with_the_most_of_it(self):
        way, _ = SS.divide_lines(self.LINES, self.WORDS, 10.0, 20.0, 12.6)
        self.assertEqual(way, ["left", "left"])

    def test_the_script_s_timing_lays_out_unheard_lines(self):
        got = SS.script_words(["DAD: Bait your hook (beat) son.", "KID: Okay."], 10.0)
        self.assertEqual([w["word"] for w in got], ["Bait", "your", "hook", "son.", "Okay."])
        self.assertAlmostEqual(got[0]["start"], 0.35)                 # the air before the first word
        self.assertTrue(all(a["end"] <= b["start"] for a, b in zip(got, got[1:])))
        self.assertGreater(got[4]["start"] - got[3]["end"], 0.29)    # a change of speaker
        # a shot too short for them: squeezed to fit
        short = SS.script_words(["DAD: Bait your hook, son, and set a bit."], 1.0)
        self.assertLessEqual(short[-1]["end"], 1.0)
        self.assertEqual(SS.script_words([], 4.0), [])

    def test_nothing_heard_keeps_them_left(self):
        self.assertEqual(SS.divide_lines(self.LINES, [], 10.0, 20.0, 12.0), (["left", "left"], 0))


class SplitRouteTest(ApiTest):
    def setUp(self):
        super().setUp()
        self.shots = E_order(self.ep)
        self.sid = self.shots[1]
        clip = make_video(os.path.join(self.tmp, "clip.mp4"), "-c:v", "libx264", "-pix_fmt", "yuv420p",
                          "-c:a", "aac", seconds=2.0)
        got = self.ok(A.post_take_import(self.ctx, {"ep": self.ep, "shot": self.sid,
                                                    "source_path": clip, "pick": True}))
        self.parent = got["take"]

    def hash(self):
        return self.ok(A.get_source(self.ctx, {"ep": self.ep, "file": "script"}))["hash"]

    def script(self):
        return self.ok(A.get_source(self.ctx, {"ep": self.ep, "file": "script"}))["text"]

    def test_split_cuts_the_take_in_two_and_moves_what_s_past_it(self):
        mix = {"proxy": {"hits": [{"id": "h1", "at": {"shot": self.sid, "frame": 6}},
                                  {"id": "h2", "at": {"shot": self.sid, "frame": 30}}]}}
        self.ok(A.put_mix(self.ctx, {"ep": self.ep, "pass": "proxy", "mix": mix["proxy"]}))
        before = self.script()
        got = self.ok(A.post_shot_split(self.ctx, {"ep": self.ep, "pass": "proxy", "shot": self.sid,
                                                   "frame": 24, "base_hash": self.hash()}))
        new = got["made"]
        self.assertEqual(E_order(self.ep)[1:3], [self.sid, new])
        # the razor: each side a take cut from the parent, picked
        lt, rt = got["takes"]["proxy"]["left"], got["takes"]["proxy"]["right"]
        a, b = T.get_take(self.ep, "proxy", self.sid, lt), T.get_take(self.ep, "proxy", new, rt)
        self.assertEqual((a.sidecar["frames"], b.sidecar["frames"]), (24, 24))
        self.assertEqual(b.sidecar["cut_from"], {"shot": self.sid, "take": self.parent, "pass": "proxy",
                                                 "first": 24, "frames": 24})
        cut = {e["shot"]: e for e in T.load_cut(self.ep)["proxy"]}
        self.assertEqual((cut[self.sid]["take"], cut[new]["take"]), (lt, rt))
        st = self.ok(A.get_episode(self.ctx, {"ep": self.ep, "pass": "proxy"}))
        right = next(s for s in st["shots"] if s["shot"] == new)
        self.assertEqual(next(t for t in right["takes"] if t["take"] == rt)["stale"], [])
        # the hit past the split is on the new shot, where it was
        hits = {h["id"]: h["at"] for h in MX.load(self.ep)["proxy"]["hits"]}
        self.assertEqual(hits, {"h1": {"shot": self.sid, "frame": 6}, "h2": {"shot": new, "frame": 6}})
        # undo: the script, the cut and the mix as they were
        self.ok(A.post_shot_split_undo(self.ctx, {"ep": self.ep, "token": got["undo"]}))
        self.assertEqual(self.script(), before)
        self.assertNotIn(new, E_order(self.ep))
        self.assertEqual({h["id"]: h["at"] for h in MX.load(self.ep)["proxy"]["hits"]},
                         {"h1": {"shot": self.sid, "frame": 6}, "h2": {"shot": self.sid, "frame": 30}})

    def test_merge_joins_two_picked_takes(self):
        got = self.ok(A.post_shot_split(self.ctx, {"ep": self.ep, "pass": "proxy", "shot": self.sid,
                                                   "frame": 12, "base_hash": self.hash()}))
        merged = self.ok(A.post_shot_merge(self.ctx, {"ep": self.ep, "pass": "proxy", "shot": self.sid,
                                                      "base_hash": self.hash()}))
        self.assertEqual(merged["gone"], got["made"])
        self.assertNotIn(got["made"], E_order(self.ep))
        t = T.get_take(self.ep, "proxy", self.sid, merged["takes"]["proxy"]["take"])
        self.assertEqual(t.sidecar["frames"], 48)
        self.assertNotIn("split from", self.script())

    def test_a_take_s_own_words_show_and_place_its_lines(self):
        from seriesmith import edit as E
        from seriesmith.core import fileio
        from seriesmith.core import board as B
        t = T.get_take(self.ep, "proxy", self.sid, self.parent)
        sound = T.take_sound(t)
        doc = B.read(self.script())
        lines = B.dialogue_of(doc, B.shot_block(doc, self.sid))
        said = " ".join(ln.partition(":")[2] for ln in lines).split()
        if not said:
            self.skipTest(f"{self.sid} has no lines in the fixture")
        step = 2.0 / len(said)
        fileio.write_json(E.words_cache(sound), [{"word": w, "start": round(i * step, 3), "end": round(i * step + step * 0.8, 3)}
                                                 for i, w in enumerate(said)])
        got = self.ok(A.get_words(self.ctx, {"ep": self.ep, "pass": "proxy"}))["words"]
        mine = [w for w in got if w["at"]["shot"] == self.sid]
        self.assertEqual([w["word"] for w in mine], said)
        self.assertEqual(mine[0]["at"], {"shot": self.sid, "frame": 0})
        # a split halfway places the lines by those words
        r = self.ok(A.post_shot_split(self.ctx, {"ep": self.ep, "pass": "proxy", "shot": self.sid,
                                                 "frame": 24, "base_hash": self.hash()}))
        self.assertEqual(r["note"], "")

    def test_an_unrendered_shot_s_lines_come_from_the_script(self):
        from seriesmith.core import board as B
        doc = B.read(self.script())
        speaking = [b["shot"]["id"] for i, b in enumerate(doc["blocks"])
                    if b["kind"] == "shot" and B.dialogue_of(doc, i) and b["shot"]["id"] != self.sid]
        if not speaking:
            self.skipTest("no other shot in the fixture speaks")
        got = self.ok(A.get_words(self.ctx, {"ep": self.ep, "pass": "proxy"}))["words"]
        theirs = [w for w in got if w["at"]["shot"] == speaking[0]]
        self.assertTrue(theirs)
        self.assertTrue(all(w.get("script") for w in theirs))

    def test_refusals(self):
        h = self.hash()
        body = {"ep": self.ep, "pass": "proxy", "shot": self.sid}
        self.err(A.post_shot_split(self.ctx, dict(body, frame=24, base_hash="nope")), 409)
        self.err(A.post_shot_split(self.ctx, dict(body, frame=0, base_hash=h)), 400)
        self.err(A.post_shot_split(self.ctx, dict(body, frame=24)), 400)
        self.err(A.post_shot_split(self.ctx, dict(body, shot="sh999", frame=4, base_hash=h)), 400)
        self.err(A.post_shot_merge(self.ctx, dict(body, shot=self.shots[-1], base_hash=h)), 400)


if __name__ == "__main__":
    unittest.main()
