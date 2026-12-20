"""
The `hold` target (targets/video/hold, seriesmith/hold.py): a shot whose
model is a picture held still. It builds as any shot (its first keyframe a
required picture), and Generate holds that picture on the queue's local lane
with ffmpeg, nothing sent to a backend: a take of the shot's length, at the
pass's size and the cut's rate, silent or with its dub under it; stale as any
take when the shot or its picture changes. On the built kitchen_sink episode.
"""
from __future__ import annotations

import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from seriesmith import api as A  # noqa: E402
from seriesmith import ff as FF  # noqa: E402
from seriesmith import finish as F  # noqa: E402
from seriesmith import hold as H  # noqa: E402
from seriesmith import jobs as J  # noqa: E402
from seriesmith import takes as T  # noqa: E402
from seriesmith import targets as TG  # noqa: E402
import test_api  # noqa: E402
from test_api import ApiTest  # noqa: E402
from test_render import ENV  # noqa: E402


def tearDownModule():
    test_api.tearDownModule()


def picture(path: str, color: str = "red", size: str = "300x300") -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    subprocess.run([*FF.tool("ffmpeg"), "-y", "-v", "error", "-f", "lavfi", "-i",
                    f"color=c={color}:size={size}", "-frames:v", "1", path],
                   check=True, capture_output=True)
    return path


class HoldEpisode(ApiTest):
    """kitchen_sink with sh010 on the hold model."""
    def setUp(self):
        super().setUp()
        self.script = os.path.join(self.ep, "ks01.md")
        with open(self.script, encoding="utf-8") as fh:
            text = fh.read()
        # sh010 held: its model is hold, and 2.5 s long
        text = text.replace("## sh010\nwho: ada\n", "## sh010\nwho: ada\ntarget: hold\n", 1)
        self.rebuild(text)
        self.first = os.path.join(self.ep, "refs", "shots", "sh010", "first.png")

    def rebuild(self, text: str) -> None:
        with open(self.script, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        for flags in ([], ["--proxy"]):
            subprocess.run([sys.executable, "-m", "seriesmith", "build",
                            os.path.join(self.ep, "series.json"), self.script, "-o", self.ep,
                            *flags], check=True, capture_output=True, env=ENV)

    def entry(self, pass_="proxy") -> dict:
        doc, i = J.find_shot(self.ep, pass_, "sh010")
        return doc["shots"][i]


class HoldTest(HoldEpisode):

    def test_the_target_loads_and_builds(self):
        t = TG.load_target("hold", "video")
        self.assertTrue(H.is_hold(t))
        self.assertEqual(t.backends, ["local"])
        e = self.entry()
        self.assertEqual(e["keyframes"], {"first": "refs/shots/sh010/first.png"})
        self.assertEqual(e["audio_policy"], "silent")

    def test_a_hold_is_the_shows_size(self):
        """A held frame is the show's shape, a vertical show's too: the pass's size, never the
        hold target's own 1344x768."""
        import json
        from seriesmith.targets.generic import video_prose as VP
        with open(os.path.join(self.ep, "series.json"), encoding="utf-8") as fh:
            cfg = json.load(fh)
        cfg["series"].update(width=768, height=1344)
        cfg["proxy"] = {**cfg.get("proxy", {}), "width": 512, "height": 896}
        t = TG.load_target("hold", "video")
        for pass_, size in (("final", (768, 1344)), ("proxy", (512, 896))):
            ctx = VP.Ctx(t, cfg, pass_)
            self.assertEqual((ctx.width, ctx.height), size)

    def test_without_its_picture_it_is_blocked(self):
        got = self.render("sh010")
        self.assertEqual(got["queued"], [])
        self.assertIn("first keyframe", got["skipped"][0]["reason"])

    def test_cut_from_the_shot_before_as_it_starts_it_is_not_blocked(self):
        """An end hold (`continuous: first`) queued with the shot before it, neither
        rendered yet: its first frame is cut as its render starts (refresh_continuity's
        `live`), so it waits for it rather than being skipped for want of the file."""
        doc, i = J.find_shot(self.ep, "proxy", "sh010")
        req = J.RenderRequest("sh010", continuity={"sh010": {"after": "sh005", "pass": "proxy"}})
        job = J.plan_job(self.ep, "proxy", doc, i, req)
        self.assertNotEqual(job.action, "blocked", job.missing)
        self.assertEqual(job.continuity, {"after": "sh005", "pass": "proxy"})
        # without it, still blocked
        self.assertEqual(J.plan_job(self.ep, "proxy", doc, i, J.RenderRequest("sh010")).action, "blocked")

    def test_the_whole_episode_queues_its_end_hold(self):
        """No shots named, nothing rendered yet: the hold after sh020 waits for sh020's
        take, as it does when a list names both (it was refused: "no keyframe yet")."""
        with open(self.script, encoding="utf-8") as fh:
            text = fh.read()
        self.rebuild(text.replace("\n## sh030\n", "\n## sh025\ntarget: hold\ncontinuous: first\ndur: 2\n"
                                  "A freeze on the last moment of the shot before.\n\n## sh030\n", 1))
        got = self.render()
        self.assertNotIn("sh025", [e["shot"] for e in got["errors"]], got["errors"])
        self.assertNotIn("sh025", [s["shot"] for s in got["skipped"]])
        self.assertIn({"shot": "sh025", "after": "its first frame is cut from sh020's new take in "
                                                 "this run when its render starts"},
                      got["continuity_at_start"])

    def card_on(self, shot: str) -> str:
        from seriesmith.core import board as BD
        path = os.path.join(self.ep, "refs", "shots", shot, "first.png")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(BD.gray_card())
        return path

    def test_the_gray_card_holds_on_the_hold_model(self):
        path = self.card_on("sh010")
        got = self.render("sh010")
        self.assertEqual(len(got["queued"]), 1)
        self.settle()
        self.assertTrue(os.path.isfile(path))

    def test_the_gray_card_never_reaches_another_model(self):
        path = self.card_on("sh020")
        self.render("sh020")
        self.settle()
        self.assertFalse(os.path.isfile(path))

    def test_a_real_first_frame_on_another_model_is_left_alone(self):
        path = os.path.join(self.ep, "refs", "shots", "sh020", "first.png")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        picture(path)
        self.render("sh020")
        self.settle()
        self.assertTrue(os.path.isfile(path))

    def test_generate_holds_its_picture(self):
        picture(self.first)
        graphs = len(self.comfy.graphs)
        got = self.render("sh010")
        (q,) = got["queued"]
        self.assertEqual((q["target"], q["backend"]), ("hold", "this machine"))
        self.settle()
        self.assertEqual(len(self.comfy.graphs), graphs)       # nothing sent to ComfyUI
        t = T.get_take(self.ep, "proxy", "sh010", q["take"])
        e = self.entry()
        sc = t.sidecar
        self.assertEqual(sc["status"], "ok", sc.get("save_notes"))
        self.assertEqual(sc["target"], "hold")
        info = F.probe(t.paths.mp4)
        self.assertEqual(info["frames"], e["length"])
        self.assertEqual((info["width"], info["height"]),
                         (J.find_shot(self.ep, "proxy", "sh010")[0]["defaults"]["width"],
                          J.find_shot(self.ep, "proxy", "sh010")[0]["defaults"]["height"]))
        self.assertFalse(info["audio"])
        self.assertTrue(os.path.isfile(t.paths.thumb))
        # fresh, then stale when the picture changes, and when its length does
        _, shots = self.status()
        tk = next(x for x in shots["sh010"]["takes"] if x["take"] == q["take"])
        self.assertEqual(tk["stale"], [])
        picture(self.first, "blue")
        _, shots = self.status()
        tk = next(x for x in shots["sh010"]["takes"] if x["take"] == q["take"])
        self.assertIn("ref", tk["stale"])
        with open(self.script, encoding="utf-8") as fh:
            text = fh.read()
        self.rebuild(text.replace("dur: 2.5", "dur: 4", 1))
        _, shots = self.status()
        tk = next(x for x in shots["sh010"]["takes"] if x["take"] == q["take"])
        self.assertIn("script", tk["stale"])

    def test_encode_lays_a_track_under_it(self):
        pic = picture(os.path.join(self.tmp, "p.png"))
        wav = os.path.join(self.tmp, "a.wav")
        subprocess.run([*FF.tool("ffmpeg"), "-y", "-v", "error", "-f", "lavfi", "-i",
                        "sine=frequency=440:duration=1", wav], check=True, capture_output=True)
        out = os.path.join(self.tmp, "held.mp4")
        H.encode(pic, out, 48, 24, (320, 180), wav)
        info = F.probe(out)
        self.assertEqual((info["frames"], info["width"], info["height"], info["audio"]),
                         (48, 320, 180, True))
        with self.assertRaises(H.HoldError):
            H.encode(pic, out, 0, 24, (320, 180))


def frames_of(path: str, w: int, h: int) -> list[bytes]:
    """Every frame of `path` as raw gray bytes."""
    r = subprocess.run([*FF.tool("ffmpeg"), "-v", "error", "-i", path, "-f", "rawvideo",
                        "-pix_fmt", "gray", "-"], check=True, capture_output=True)
    n = w * h
    return [r.stdout[i:i + n] for i in range(0, len(r.stdout), n)]


def diff(a: bytes, b: bytes) -> float:
    """The mean difference of two gray frames, 0-255."""
    return sum(abs(x - y) for x, y in zip(a, b)) / max(1, len(a))


class MoveTest(HoldEpisode):
    """A freeze held dead still reads as a player buffering: the shot's `camera:` line moves it."""

    def test_the_camera_line_says_which_way_and_how_far(self):
        self.assertEqual(H.move_of("slow push-in"), (1.0, H.MOVES["slow"]))
        self.assertEqual(H.move_of("The camera slowly zooms in on his face"), (1.0, H.MOVES["slow"]))
        self.assertEqual(H.move_of("push in"), (1.0, H.MOVES[""]))
        self.assertEqual(H.move_of("a fast push in"), (1.0, H.MOVES["fast"]))
        self.assertEqual(H.move_of("slow pull back"), (H.MOVES["slow"], 1.0))
        self.assertEqual(H.move_of("zoom out"), (H.MOVES[""], 1.0))
        for still in ("", "static", "locked off", "pan left"):
            self.assertIsNone(H.move_of(still))

    def test_a_move_changes_every_frame_and_ends_closer(self):
        pic = os.path.join(self.tmp, "grid.png")
        subprocess.run([*FF.tool("ffmpeg"), "-y", "-v", "error", "-f", "lavfi", "-i",
                        "testsrc=size=320x180", "-frames:v", "1", pic], check=True, capture_output=True)
        out = os.path.join(self.tmp, "moving.mp4")
        H.encode(pic, out, 48, 24, (320, 180), move=H.move_of("slow push in"))
        self.assertEqual(F.probe(out)["frames"], 48)
        fr = frames_of(out, 320, 180)
        self.assertEqual(len(fr), 48)
        # enlarged before it moves: no two frames in a row the same (no stepping)
        self.assertTrue(all(a != b for a, b in zip(fr[1:-1], fr[2:])))
        still = os.path.join(self.tmp, "still.mp4")
        H.encode(pic, still, 48, 24, (320, 180))
        st = frames_of(still, 320, 180)
        self.assertLess(diff(st[0], st[-1]), 1.0)              # the encoder's noise
        self.assertGreater(diff(fr[0], fr[-1]), 10 * diff(st[0], st[-1]) + 5)

    def test_a_hold_with_a_push_in_says_so(self):
        picture(self.first)
        with open(self.script, encoding="utf-8") as fh:
            text = fh.read()
        self.rebuild(text.replace("## sh010\nwho: ada\ntarget: hold\n",
                                  "## sh010\nwho: ada\ntarget: hold\ncamera: slow push-in\n", 1))
        (q,) = self.render("sh010")["queued"]
        self.settle()
        sc = T.get_take(self.ep, "proxy", "sh010", q["take"]).sidecar
        self.assertEqual(sc["status"], "ok", sc.get("save_notes"))
        self.assertIn("pushes in 1.08x across the hold", sc["save_notes"])


def speech(path: str, seconds: float, air: float = 0.5) -> str:
    """A stand-in line: `air` seconds of silence, then a tone, as a mono 16-bit 44.1 kHz wav
    (what lines.shot_sound_file joins)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    subprocess.run([*FF.tool("ffmpeg"), "-y", "-v", "error", "-f", "lavfi", "-i",
                    f"sine=frequency=300:duration={seconds}", "-af",
                    f"adelay={int(air * 1000)}:all=1", "-ac", "1", "-ar", "44100",
                    "-c:a", "pcm_s16le", path], check=True, capture_output=True)
    return path


def first_sound(path: str) -> float:
    """When `path`'s sound starts, in seconds (ffmpeg's silencedetect)."""
    r = subprocess.run([*FF.tool("ffmpeg"), "-v", "info", "-i", path, "-af",
                        "silencedetect=noise=-35dB:d=0.05", "-f", "null", "-"],
                       capture_output=True, text=True)
    import re
    ends = re.findall(r"silence_end: ([0-9.]+)", r.stderr)
    starts = re.findall(r"silence_start: ([0-9.]+)", r.stderr)
    return float(ends[0]) if ends and starts and float(starts[0]) < 0.01 else 0.0


class HoldVoiceTest(HoldEpisode):
    """A held picture voicing its own line (docs/HOLD_VOICES.md): its sound set to dub its lines'
    takes, the voice laid as it came (the cut adjusts it), the hold keeping its own length."""

    def setUp(self):
        super().setUp()
        with open(self.script, encoding="utf-8") as fh:
            text = fh.read()
        self.rebuild(text.replace("text: OPEN 24 HOURS\n", "text: OPEN 24 HOURS\nADA: We never close.\n", 1))
        picture(self.first)

    def line_take(self, seconds: float) -> None:
        from seriesmith import lines as LN
        wav = speech(os.path.join(LN.folder(self.ep), "sh010.1_t01.wav"), seconds)
        LN.save(self.ep, {"lines": {"sh010.1": {"picked": 1, "takes": [
            {"take": 1, "status": "ok", "text": "We never close.", "file": os.path.relpath(wav, self.ep)}]}}})
        from seriesmith import edit as E
        E.set_sound(self.ep, ["sh010"], {"mode": "dub", "dub": {"from": "line"}})

    def held(self) -> T.Take:
        (q,) = self.render("sh010")["queued"]
        self.settle()
        t = T.get_take(self.ep, "proxy", "sh010", q["take"])
        self.assertEqual(t.sidecar["status"], "ok", t.sidecar.get("save_notes") or t.sidecar.get("error"))
        return t

    def test_a_hold_dubs_its_line_as_it_came(self):
        self.line_take(1.0)
        t = self.held()
        info = F.probe(t.paths.mp4)
        self.assertTrue(info["audio"])
        self.assertEqual(info["frames"], self.entry()["length"])        # its own length, not the line's
        # nothing trimmed or moved: the line's own half second of air is still before it
        self.assertAlmostEqual(first_sound(t.paths.mp4), 0.5, delta=0.08)
        self.assertNotIn("past the hold's end", t.sidecar.get("save_notes") or "")

    def test_a_line_longer_than_the_hold_is_cut_at_its_end(self):
        self.line_take(4.0)
        t = self.held()
        self.assertEqual(F.probe(t.paths.mp4)["frames"], self.entry()["length"])
        self.assertIn("past the hold's end", t.sidecar.get("save_notes") or "")

    def test_a_hold_with_lines_voices_them_first(self):
        """Generate on a hold with a line and no sound set: a dub track on the voice model (H3), then
        a step that dubs the hold with it and holds it again; held over the voice as it came."""
        got = self.render("sh010")
        self.assertEqual(got["queued"], [])                      # not held silent
        (v,) = got["voiced"]
        self.assertEqual((v["shot"], v["voice"], v["model"]), ("sh010", "dub", J.dub_target(self.ep)))
        self.assertEqual(len(got["steps"]), 1)
        (d,) = T.dub_tracks(self.ep, "sh010")
        # H3's grid rounds up (17k+5): a hold's dub track is rounded down, inside the hold
        held, asked = self.entry()["length"], int(d.sidecar["length"])
        self.assertLessEqual(asked, held)
        self.assertEqual((asked - 5) % 17, 0)
        self.assertEqual(T.shot_sound(T.load_overrides(self.ep), "sh010"),
                         {"mode": "dub", "dub": {"from": "dub", "take": d.take}})
        # the fake ComfyUI's track has no sound: given one, the hold is held over it
        speech(d.paths.h3_wav, 1.0)
        t = self.held()
        info = F.probe(t.paths.mp4)
        self.assertTrue(info["audio"])
        self.assertAlmostEqual(first_sound(t.paths.mp4), 0.5, delta=0.08)
        # a hold whose sound is set isn't voiced again
        self.assertNotIn("voiced", self.render("sh010", redo=True))

    def test_the_route_voices_a_hold_and_nothing_else(self):
        code, out = A.post_hold_voice(self.ctx, {"ep": self.ep, "pass": "proxy", "shot": "sh010"})
        self.assertEqual(code, 200, out)
        self.assertEqual(out["voice"], "dub")
        self.settle()
        self.assertEqual(T.shot_sound(T.load_overrides(self.ep), "sh010")["dub"]["from"], "dub")
        code, out = A.post_hold_voice(self.ctx, {"ep": self.ep, "pass": "proxy", "shot": "sh020"})
        self.assertEqual(code, 400, out)
        self.assertIn("isn't a held picture", out["error"])
        code, out = A.post_hold_voice(self.ctx, {"ep": self.ep, "pass": "proxy", "shot": "sh999"})
        self.assertEqual(code, 404, out)


class ColorMatchTest(HoldEpisode):
    """Matching clips' colour (POST /seriesmith/color/match), on held takes:
    sh020 holds a darker, cooler copy of sh010's picture; matched to sh010 it
    comes back brighter and warmer. The rest of sq01 has no takes (skipped,
    said why); sq02's shots aren't asked."""

    def setUp(self):
        super().setUp()
        with open(self.script, encoding="utf-8") as fh:
            text = fh.read()
        self.rebuild(text.replace("## sh020\n", "## sh020\ntarget: hold\n", 1))
        # sh020 speaks: held silent, as its sound says (a hold with lines is otherwise voiced first)
        from seriesmith import edit as E
        E.set_sound(self.ep, ["sh020"], {"mode": "generate"})

    def test_match_brings_a_clip_in_line(self):
        from seriesmith import color as COL
        src = os.path.join(self.tmp, "grad.png")
        subprocess.run([*FF.tool("ffmpeg"), "-y", "-v", "error", "-f", "lavfi", "-i",
                        "gradients=size=320x180:seed=7:c0=0x704020:c1=0x3060a0:c2=0xd0c0a0:"
                        "c3=0x202818:nb_colors=4", "-frames:v", "1", src], check=True, capture_output=True)
        picture(self.first)
        os.replace(src, self.first)
        dark = os.path.join(self.ep, "refs", "shots", "sh020", "first.png")
        os.makedirs(os.path.dirname(dark), exist_ok=True)
        subprocess.run([*FF.tool("ffmpeg"), "-y", "-v", "error", "-i", self.first, "-vf",
                        ",".join(COL.filters({"exposure": -0.5, "warmth": -0.6})), dark],
                       check=True, capture_output=True)
        self.render("sh010", "sh020")
        self.settle()
        got = self.ok(A.post_color_match(self.ctx, {"ep": self.ep, "base": "sh010"}))
        self.assertEqual(got["base"], "sh010")
        c = got["colors"]["sh020"]
        self.assertGreater(c.get("exposure", 0), 0.3)
        self.assertGreater(c.get("warmth", 0), 0.3)
        # the rest of sq01, without takes, skipped; nothing of sq02's asked
        why = {s["shot"]: s["why"] for s in got["skipped"]}
        self.assertEqual(why.get("sh030"), "it has no finished take in the cut")
        self.assertNotIn("sh110", why)
        self.assertEqual(list(got["colors"]), ["sh020"])
        # by its brightness alone: only exposure, contrast and the black point
        got = self.ok(A.post_color_match(self.ctx, {"ep": self.ep, "base": "sh010", "by": "luma"}))
        self.assertGreater(got["colors"]["sh020"].get("exposure", 0), 0.3)
        self.assertLessEqual(set(got["colors"]["sh020"]), {"exposure", "contrast", "black"})
        self.err(A.post_color_match(self.ctx, {"ep": self.ep, "base": "sh010", "by": "hue"}), 400)
        # named shots; a locked one and the base itself are skipped, said why
        self.ok(A.put_cut(self.ctx, {"ep": self.ep, "pass": "proxy", "entries": [
            {"shot": "sh010"}, {"shot": "sh020", "locked": True}]}))
        got = self.ok(A.post_color_match(self.ctx, {"ep": self.ep, "base": "sh010",
                                                    "shots": ["sh020", "sh010"]}))
        self.assertEqual(got["colors"], {})
        self.assertEqual({s["shot"]: s["why"] for s in got["skipped"]},
                         {"sh020": "it's locked", "sh010": "it's the base"})
        # a base with no take
        self.err(A.post_color_match(self.ctx, {"ep": self.ep, "base": "sh030"}), 400)


class LookTest(HoldEpisode):
    """A take's look is recorded when it's made, and a clip out of line with
    the rest of its sequence says so in the status (`cut.look_off`), its colour
    in the cut counted: the timeline's badge."""

    def setUp(self):
        super().setUp()
        with open(self.script, encoding="utf-8") as fh:
            text = fh.read()
        for sid in ("sh020", "sh030", "sh040"):
            text = text.replace(f"## {sid}\n", f"## {sid}\ntarget: hold\n", 1)
        self.rebuild(text)
        # held silent, as their sound says (a hold with lines is otherwise voiced first)
        from seriesmith import edit as E
        E.set_sound(self.ep, ["sh010", "sh020", "sh030", "sh040"], {"mode": "generate"})

    def held(self, sid: str, mix: str | None = None) -> None:
        """sid's picture: a gradient, its channels scaled by `mix` (colorchannelmixer)."""
        dst = os.path.join(self.ep, "refs", "shots", sid, "first.png")
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        vf = f"colorchannelmixer={mix}" if mix else "null"
        subprocess.run([*FF.tool("ffmpeg"), "-y", "-v", "error", "-f", "lavfi", "-i",
                        "gradients=size=320x180:seed=7:c0=0x704020:c1=0x3060a0:c2=0xd0c0a0:"
                        "c3=0x202818:nb_colors=4", "-vf", vf, "-frames:v", "1", dst],
                       check=True, capture_output=True)

    def test_the_odd_one_out_is_flagged_until_its_colour_fixes_it(self):
        for sid in ("sh010", "sh020", "sh030"):
            self.held(sid)
        self.held("sh040", "rr=0.5:gg=0.55:bb=0.62")         # darker and cooler
        self.render("sh010", "sh020", "sh030", "sh040")
        self.settle()
        t = T.get_take(self.ep, "proxy", "sh040", 1)
        self.assertEqual(len(t.sidecar["look"]["px"]), 6 * 128)   # recorded as it was made
        _, shots = self.status()
        off = shots["sh040"]["cut"]["look_off"]
        self.assertTrue(any("darker" in w for w in off), off)
        self.assertIn("cooler", off)
        self.assertIsNone(shots["sh010"]["cut"]["look_off"])
        # matched to sh010, its colour in the cut brings it back in line
        got = self.ok(A.post_color_match(self.ctx, {"ep": self.ep, "base": "sh010",
                                                    "shots": ["sh040"]}))
        self.ok(A.put_cut(self.ctx, {"ep": self.ep, "pass": "proxy", "entries": [
            {"shot": "sh040", "color": got["colors"]["sh040"]}]}))
        _, shots = self.status()
        self.assertIsNone(shots["sh040"]["cut"]["look_off"])

    def test_older_takes_are_measured_on_asking(self):
        for sid in ("sh010", "sh020", "sh030"):
            self.held(sid)
        self.render("sh010", "sh020", "sh030")
        self.settle()
        for sid in ("sh010", "sh020"):
            t = T.get_take(self.ep, "proxy", sid, 1)
            T.update_sidecar(t.paths.sidecar, look=None)
        got = self.ok(A.post_color_measure(self.ctx, {"ep": self.ep}))
        self.assertEqual((sorted(got["measured"]), got["had"]), (["sh010", "sh020"], 1))
        got = self.ok(A.post_color_measure(self.ctx, {"ep": self.ep}))
        self.assertEqual((got["measured"], got["had"]), ([], 3))


if __name__ == "__main__":
    unittest.main()
