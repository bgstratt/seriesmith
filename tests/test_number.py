"""
A cue's take as a musical number (seriesmith/number.py; docs/MUSICAL_NUMBERS.md "Made from a take"):
POST /seriesmith/cue/number on the built kitchen_sink episode, with a song cue and a finished take
written in by hand.
"""
from __future__ import annotations

import json
import os
import sys
import unittest
import wave

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from seriesmith import api as A  # noqa: E402
from seriesmith import jobs as J  # noqa: E402
from seriesmith import number as NB  # noqa: E402
from seriesmith.core import fileio as F  # noqa: E402
import test_api  # noqa: E402
from test_api import ApiTest  # noqa: E402
from test_takeimport import E_order  # noqa: E402


def tearDownModule():
    test_api.tearDownModule()


def silence(path: str, seconds: float) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\0\0" * int(8000 * seconds))


class SectionTimesTest(unittest.TestCase):
    def test_each_section_its_share_of_the_take_by_bars(self):
        secs = [{"name": "intro", "bars": 2}, {"name": "verse", "bars": 8}, {"name": "outro", "bars": 2}]
        got = NB.section_times(secs, {"measured": {"downbeat": 4.0}, "plan": {"bar": 2.0}}, 40.0)
        self.assertEqual(got, [(0.0, 10.0), (10.0, 34.0), (34.0, 40.0)])   # 4 s, then 36 s over 12 bars

    def test_without_bars_they_share_it_evenly(self):
        self.assertEqual(NB.section_times([{"name": "a"}, {"name": "b"}], {}, 10.0), [(0.0, 5.0), (5.0, 10.0)])


class NumberRouteTest(ApiTest):
    def setUp(self):
        super().setUp()
        cfg = J.series_config(self.ep)
        self.singer = next(k for k, v in cfg["subjects"].items()
                           if isinstance(v, dict) and v.get("kind", "character") == "character")
        self.place = next(k for k, v in cfg["locations"].items() if isinstance(v, dict))
        shots = E_order(self.ep)
        d = os.path.join(self.ep, "sound", "m01")
        F.write_json(os.path.join(d, "spec.json"), {
            "id": "m01", "kind": "song", "label": "The Porch Song",
            "in": {"shot": shots[0], "frame": 0}, "out": {"shot": shots[1], "frame": 10},
            "sections": [{"name": "intro", "bars": 2}, {"name": "verse", "bars": 8, "lyrics": "Rain all night\nNobody saw"},
                         {"name": "outro", "bars": 2}]})
        silence(os.path.join(d, "t01.wav"), 24.0)
        F.write_json(os.path.join(d, "t01.json"), {"status": "ok", "pass": "final", "file": "sound/m01/t01.wav",
                                                    "plan": {"bar": 2.0, "preroll": 2.0},
                                                    "measured": {"downbeat": 2.0}})

    def make(self, status=200, **body):
        res = A.post_cue_number(self.ctx, dict({"ep": self.ep, "cue": "m01", "take": 1, "name": "porch_song",
                                                "singer": self.singer, "place": self.place}, **body))
        return self.ok(res) if status == 200 else self.err(res, status)

    def test_a_take_becomes_a_number_beside_the_songbook(self):
        got = self.make()
        ep = got["ep"]
        self.assertEqual(os.path.dirname(ep), os.path.dirname(self.ep))
        for f in ("audio/song.wav", "audio/song_full.wav"):
            self.assertTrue(os.path.isfile(os.path.join(ep, *f.split("/"))), f)
        cfg = json.load(open(os.path.join(ep, "series.json"), encoding="utf-8"))
        self.assertEqual(cfg["audio"], {**cfg["audio"], **NB.MUSIC_VIDEO_AUDIO})
        text = open(os.path.join(ep, "porch_song.md"), encoding="utf-8").read()
        self.assertTrue(text.startswith("= porch_song  The Porch Song\n"))
        self.assertEqual(text.count("target: hold"), 3)
        self.assertIn("// section: verse\n## sh020\ntarget: hold\n", text)
        self.assertIn(f"{self.singer.upper()} (singing): Rain all night\n", text)
        self.assertRegex(text, r"## sh010\ntarget: hold\naudio: 0\.000-\d+\.\d{3}\n")   # a window to start, so it builds
        self.assertTrue(got["build"]["ok"], got["build"])
        self.assertTrue(os.path.isfile(os.path.join(ep, "shotlist", "shotlist_proxy.json")))
        # the mix: the whole song on the Music track, the stem's windows on Dialogue muted
        from seriesmith import mix as MX
        for p in ("final", "proxy"):
            m = MX.load(ep)[p]
            self.assertEqual([(i["track"], i["path"], i["in"]) for i in m["items"]],
                             [("music", "audio/song.wav", {"shot": "sh010", "frame": 0})])
            self.assertTrue(m["tracks"]["dialogue"]["mute"])
        # each held shot has its grey card as its picture, so none waits for one to be made
        from seriesmith.core import board as BD
        for sid in ("sh010", "sh020", "sh030"):
            with open(os.path.join(ep, "refs", "shots", sid, "first.png"), "rb") as fh:
                self.assertEqual(fh.read(), BD.gray_card(), sid)
        self.assertEqual([s["name"] for s in got["sections"]], ["intro", "verse", "outro"])
        self.assertAlmostEqual(sum(s["seconds"] for s in got["sections"]), 24.0, places=1)
        # a second one of that name is refused
        self.make(409)

    def test_refusals(self):
        self.make(400, take=2)
        self.make(400, place="nowhere")
        self.make(400, singer="nobody")
        self.make(400, singer=None)
        self.make(400, name="a/b")


if __name__ == "__main__":
    unittest.main()
