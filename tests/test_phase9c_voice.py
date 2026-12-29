"""
Phase 9c-B (docs/API.md "Phase 9c", part B): voice refs, generated.

The `audio` target kind and its readiness, the ltx2_voice target (its graph
against a trimmed /object_info, its length grid, the reference-audio chain),
the brief a voice generate uses, generating and picking a voice candidate
(including writing `voice_sample` into the series config), the no-model path
(`voice-from-take`), the defaults and the CLI flags.

The graph is validated here against tests/fixtures/workflows/object_info_audio.json,
trimmed from the live ComfyUI; it was also queued live (see the "Phase 9c-B as
built" section of docs/API.md).
"""
from __future__ import annotations

import json
import os
import random
import shutil
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
from seriesmith import edit as E  # noqa: E402
from seriesmith import jobs as J  # noqa: E402
from seriesmith import peaks as PK  # noqa: E402
from seriesmith import api as A  # noqa: E402
from seriesmith import refs as R  # noqa: E402
from seriesmith import takes as T  # noqa: E402
from seriesmith import targets as TG  # noqa: E402
import test_api  # noqa: E402
from seriesmith.targets.audio import common as AC  # noqa: E402
from seriesmith import ff as FF  # noqa: E402
from test_api import ApiTest  # noqa: E402
from test_phase85 import Episode  # noqa: E402
from test_render import queue_generate, wav_bytes  # noqa: E402

OBJECT_INFO = json.load(open(os.path.join(HERE, "fixtures", "workflows",
                                          "object_info_audio.json"), encoding="utf-8"))
VOICE = "ltx2_voice"
# every shipped audio target, in list order (its id's)
AUDIO_TARGETS = ["drama3", "fishaudio_drama3", "ltx2_voice", "moss_tts", "qwen3_tts"]
HAVE_FFMPEG = FF.have("ffmpeg") is not None
needs_ffmpeg = unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not on PATH")


def wav(path: str, seconds: float = 1.0) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(wav_bytes(seconds))
    return path


# ---------------------------------------------------------------------------
# the audio kind and the ltx2_voice target
# ---------------------------------------------------------------------------

class AudioTargetTest(unittest.TestCase):
    def setUp(self):
        self.t = TG.load_target(VOICE, "audio")

    def test_kind_and_defaults(self):
        self.assertIn("audio", TG.KINDS)
        self.assertEqual(TG.DEFAULT_TARGETS["audio"], VOICE)
        self.assertEqual([t.id for t in TG.list_targets("audio")], AUDIO_TARGETS)
        self.assertEqual(TG.audio_target(None).id, VOICE)
        self.assertEqual(TG.audio_target({"refs": {"voice_target": VOICE}}).id, VOICE)
        with self.assertRaises(ValueError):
            TG.refs_block({"refs": {"voice_target": "krea2"}})      # an image target
        with self.assertRaises(ValueError):
            TG.refs_block({"refs": {"target": VOICE}})              # an audio one

    def test_described(self):
        d = self.t.describe()
        self.assertEqual(d["kind"], "audio")
        self.assertTrue(d["default"])
        self.assertEqual(d["capabilities"]["mode"], "t2a")
        self.assertEqual(d["capabilities"]["max_seconds"], 20.0)
        # the whole range is published: a picker must not guess the floor
        caps, rng = d["capabilities"], TG.load_target("ltx2_voice", "audio").seconds_range()
        self.assertEqual((caps["default_seconds"], caps["max_seconds"], caps["min_seconds"]),
                         rng)
        self.assertTrue(d["capabilities"]["negative_prompt"])
        # a voice with a sample is continued from it (target.json, patch_graph)
        self.assertTrue(d["capabilities"]["reference_audio"])
        self.assertEqual(d["saver"], "H3SaveRefAudio")
        self.assertTrue(d["workflow"].startswith("seriesmith_"))
        self.assertEqual(set(d["models"]), {"model", "text_encoder", "audio_vae"})
        for param, m in d["models"].items():
            self.assertTrue(m["family"] and m["tier"] and m["folder"], param)
        # every file it names has a download record
        self.assertEqual(set(self.t.named_files()) - set(self.t.downloads), set())
        self.assertEqual(self.t.models["model"]["tier"], "accelerator")
        self.assertIsNotNone(self.t.presets["final"].base)

    def test_length_grid(self):
        default, hi, lo = self.t.seconds_range()
        self.assertEqual((default, hi, lo), (8.0, 20.0, 2.0))
        secs, frames, fps = self.t.snap_seconds(6.0)
        self.assertEqual((frames, fps), (145, 24.0))
        self.assertAlmostEqual(secs, 145 / 24.0)
        self.assertEqual((frames - 1) % 8, 0)               # LTX's 8k+1 grid
        # clamped into the target's range, both ways
        self.assertEqual(self.t.snap_seconds(0.1)[1], self.t.snap_seconds(lo)[1])
        self.assertEqual(self.t.snap_seconds(1000)[1], self.t.snap_seconds(hi)[1])
        self.assertEqual(self.t.snap_seconds(None)[1], self.t.snap_seconds(default)[1])

    def test_graph_passes_object_info(self):
        base = J.load_graph(self.t.binding.workflow)
        self.assertEqual(J.check_graph(base, OBJECT_INFO), [])
        # titled nodes, so the binding's `title` selectors work
        titles = {(v.get("_meta") or {}).get("title") for v in base.values()}
        self.assertIn("Positive prompt", titles)
        self.assertIn("Negative prompt", titles)
        self.assertNotIn(None, titles)

    def test_readiness_on_this_object_info(self):
        rd = E.readiness([self.t], OBJECT_INFO)[VOICE]
        self.assertEqual((rd["status"], rd["missing"], rd["nodes_missing"]),
                         ("ready", [], []))
        self.assertEqual(rd["resolved"]["model"]["how"], "exact")
        # the accelerator missing: the dev model and 30 steps take over
        info = json.loads(json.dumps(OBJECT_INFO))
        files = info["UNETLoader"]["input"]["required"]["unet_name"][0]
        info["UNETLoader"]["input"]["required"]["unet_name"][0] = [
            f for f in files if "2.5" not in f]
        rd = E.readiness([self.t], info)[VOICE]
        self.assertEqual(rd["status"], "not_ready")         # no 2.5 dev installed either
        self.assertEqual([m["param"] for m in rd["missing"]], ["model", "model"])
        # a ComfyUI without the nodes that hold a voice sample is only degraded
        info = json.loads(json.dumps(OBJECT_INFO))
        info.pop("TrimAudioDuration")
        rd = E.readiness([self.t], info)[VOICE]
        self.assertEqual((rd["status"], rd["nodes_missing"]),
                         ("degraded", ["TrimAudioDuration"]))
        self.assertEqual(rd["features_off"], ["voice cloning (a held voice sample)"])


class BriefTest(unittest.TestCase):
    def test_wording(self):
        p = AC.voice_prompt("Ada", "dry, quick and precise",
                            "a tall woman in her thirties. She wears red glasses.",
                            "You know that one whistles.", 8.0)
        self.assertIn("one voice only", p)
        self.assertIn("Ada is a tall woman in her thirties.", p)   # one sentence of the design
        self.assertNotIn("red glasses", p)
        self.assertIn("Voice: dry, quick and precise.", p)
        self.assertIn("About 8 seconds of speech.", p)
        self.assertTrue(p.endswith('Ada says: "You know that one whistles."'))
        # whole seconds, however the grid snapped it
        self.assertIn("About 8 seconds", AC.voice_prompt("Ada", line="hi", seconds=8.0416))
        # no line: the neutral sentence
        self.assertIn(AC.NEUTRAL_LINE, AC.voice_prompt("Ada"))


# ---------------------------------------------------------------------------
# generating a voice ref
# ---------------------------------------------------------------------------

class VoiceGenerateTest(Episode):
    def test_listed_and_can_generate(self):
        refs = {r["id"]: r for r in R.list_refs(self.ep)}
        self.assertIn("voice:ada", refs)
        # a character with no `voice_sample` gets a ref of his own
        rex = refs["voice:rex"]
        self.assertEqual((rex["kind"], rex["path"], rex["exists"], rex["can_generate"]),
                         ("voice", None, False, True))
        # props and vehicles never speak
        self.assertNotIn("voice:kettle", refs)
        self.assertNotIn("voice:van", refs)
        ada = refs["voice:ada"]
        self.assertTrue(ada["can_generate"])
        self.assertIsNone(ada["why_not"])
        self.assertEqual(ada["effective"]["target"], VOICE)
        self.assertEqual(ada["effective"]["line_source"], "script")
        self.assertIn(ada["effective"]["line"], ada["prompt"])

    def test_plan(self):
        (job,) = R.plan_generate(self.s, R.GenRequest("voice:ada", seconds=6.0),
                                 rng=random.Random(1))
        self.assertTrue(job.is_audio)
        self.assertEqual((job.frames, job.fps), (145, 24.0))
        self.assertAlmostEqual(job.seconds, 145 / 24.0)
        self.assertEqual((job.width, job.height), (0, 0))
        self.assertEqual(job.line_source, "script")
        self.assertIn('Ada says: "', job.prompt)
        self.assertEqual(job.seed, R.stable_seed(R.find_ref(self.s, "voice:ada")))
        # rex barks once: the longest line he has is still his own
        (rex,) = R.plan_generate(self.s, R.GenRequest("voice:rex"), rng=random.Random(1))
        # (opened with a sentence no shot asks for: the head a clone continues)
        self.assertEqual((rex.line_source, rex.line), ("script", "Hello, this is Rex speaking. Woof."))
        # a character with nothing to say in this episode gets the neutral
        # sentence (everyone in the fixture speaks, so ask the writer directly)
        story = R.episode_story(self.ep)
        self.assertEqual(AC.voice_line(story, "ada")[1], "script")
        self.assertEqual(AC.voice_line(story, "nobody"), (AC.NEUTRAL_LINE, "neutral"))
        self.assertEqual(AC.voice_line(None, "ada"), (AC.NEUTRAL_LINE, "neutral"))
        # a length to fill: her lines, longest first, as many as fit it, said in script
        # order; never a seconds left over for the model to invent words in
        said = AC.lines_of(story, "ada")
        self.assertGreater(len(said), 1)
        longest = max(said, key=len)
        self.assertEqual(AC.voice_line(story, "ada", 0.5)[0], longest)        # at least the longest
        full = AC.voice_line(story, "ada", 60)[0]
        self.assertEqual(full, " ".join(said))                                 # room for all of them
        some = AC.voice_line(story, "ada", AC.spoken_seconds(longest) + 1.0)[0]
        self.assertIn(longest, some)
        self.assertLessEqual(AC.spoken_seconds(some), AC.spoken_seconds(longest) + 1.0)
        # no length asked: as long as the words take, up to the default, never under the minimum
        (rex,) = R.plan_generate(self.s, R.GenRequest("voice:rex"), rng=random.Random(1))
        default, _, lo = rex.target.seconds_range()
        self.assertAlmostEqual(rex.seconds, AC.spoken_seconds(rex.line), delta=0.34)  # the opener and "Woof.", not 8 s
        self.assertLess(rex.seconds, default)
        (ada8,) = R.plan_generate(self.s, R.GenRequest("voice:ada"), rng=random.Random(1))
        self.assertLessEqual(ada8.seconds, default + 0.34)
        self.assertLessEqual(AC.spoken_seconds(ada8.line), ada8.seconds + 0.5)
        self.assertIn(f"About {round(ada8.seconds):g} seconds of speech.", ada8.prompt)
        # the opener names them and leads; the neutral sentence needs none
        self.assertTrue(AC.voice_line(story, "ada", 60, name="Ada")[0].startswith("Hello, this is Ada speaking. "))
        self.assertEqual(AC.voice_line(story, "nobody", 60, name="Nobody")[0], AC.NEUTRAL_LINE)
        # continuing a held sample (whose head says the opener, which it then skips):
        # another opener, so the take, picked, still opens with a sentence no shot says
        self.assertTrue(AC.voice_line(story, "ada", 60, name="Ada", held=True)[0].startswith(AC.OPENER_HELD + " "))
        # a typed prompt is the caller's, and says so
        (own,) = R.plan_generate(self.s, R.GenRequest("voice:ada", prompt="say something"),
                                 rng=random.Random(1))
        self.assertEqual((own.prompt, own.line_source), ("say something", "request"))
        # out-of-range lengths and an image target are refused
        for bad in (dict(ref="voice:ada", seconds=0.5), dict(ref="voice:ada", seconds=90),
                    dict(ref="voice:ada", target="krea2")):
            with self.assertRaises(R.RefError, msg=bad):
                R.plan_generate(self.s, R.GenRequest(**bad))

    def test_graph(self):
        (job,) = R.plan_generate(self.s, R.GenRequest("voice:ada", seconds=6.0, seed=7),
                                 rng=random.Random(1))
        take = R.start_gen(self.s, job)
        self.assertTrue(take.paths.image.endswith(".wav"))
        base = J.load_graph(job.target.binding.workflow)
        g = R.graph_for(base, job, take)
        self.assertEqual(J.check_graph(g, OBJECT_INFO), [])
        saver = next(v for v in g.values() if v["class_type"] == "H3SaveRefAudio")
        self.assertEqual(saver["inputs"]["sidecar"], os.path.abspath(take.paths.sidecar))
        self.assertFalse([v for v in g.values() if v["class_type"] == "SaveAudio"])
        lat = next(v["inputs"] for v in g.values()
                   if v["class_type"] == "LTXVEmptyLatentAudio")
        self.assertEqual((lat["frames_number"], lat["frame_rate"]), (145, 24.0))
        self.assertEqual(next(v["inputs"]["frame_rate"] for v in g.values()
                              if v["class_type"] == "LTXVConditioning"), 24.0)
        self.assertEqual(next(v["inputs"]["noise_seed"] for v in g.values()
                              if v["class_type"] == "RandomNoise"), 7)
        self.assertEqual(next(v["inputs"]["steps"] for v in g.values()
                              if v["class_type"] == "LTXVScheduler"), 8)
        self.assertEqual(next(v["inputs"]["audio_cfg"] for v in g.values()
                              if v["class_type"] == "LTXVDualCFGGuider"), 1.0)
        pos = next(v["inputs"]["text"] for k, v in g.items()
                   if (v.get("_meta") or {}).get("title") == "Positive prompt")
        self.assertEqual(pos, job.prompt)
        neg = next(v["inputs"]["text"] for k, v in g.items()
                   if (v.get("_meta") or {}).get("title") == "Negative prompt")
        self.assertIn("music", neg)
        # no held sample: nothing was staged (stage_voice_reference wasn't run)
        self.assertFalse([v for v in g.values() if v["class_type"] == "LoadAudio"])
        # the sidecar records the length and the line
        sc = T.read_sidecar(take.paths.sidecar)
        self.assertEqual((sc["frames"], sc["fps"], sc["line_source"], sc["target"]),
                         (145, 24.0, "script", VOICE))
        self.assertIsNone(sc["width"])

    def test_reference_audio_chain(self):
        """The voice clone: the sample held at the head of the clip, LTX
        generating the rest, the sample trimmed back off."""
        (job,) = R.plan_generate(self.s, R.GenRequest("voice:ada", seconds=6.0),
                                 rng=random.Random(1))
        self.assertEqual(R.stage_voice_reference(self.s, job, None), {})   # no sample yet
        wav(os.path.join(self.s.home, "audio", "voices", "ada_sample.wav"))
        caps = job.target.spec["capabilities"]
        caps["reference_audio"] = False
        try:
            self.assertEqual(R.stage_voice_reference(self.s, job, None), {})   # switched off
        finally:
            caps["reference_audio"] = True
        inputs = R.stage_voice_reference(self.s, job, None)
        self.assertTrue(inputs["reference_audio"].startswith(J.INPUT_SUBFOLDER + "/"))
        self.assertTrue(inputs["reference_audio"].endswith(".wav"))
        self.assertAlmostEqual(inputs["reference_seconds"], 1.0, places=2)  # short: used whole
        take = R.start_gen(self.s, job)
        g = R.graph_for(J.load_graph(job.target.binding.workflow), job, take)
        self.assertEqual(J.check_graph(g, OBJECT_INFO), [])
        by = {v["class_type"]: (k, v) for k, v in g.items()}
        load = by["LoadAudio"][1]
        self.assertEqual(load["inputs"]["audio"], inputs["reference_audio"])
        # encoded by the decode's VAE, held with a mask of 0
        enc = by["LTXVAudioVAEEncode"][1]["inputs"]
        self.assertEqual(enc["audio"], [by["LoadAudio"][0], 0])
        self.assertEqual(enc["audio_vae"], by["LTXVAudioVAEDecode"][1]["inputs"]["audio_vae"])
        self.assertEqual(by["SolidMask"][1]["inputs"]["value"], 0.0)
        held = by["SetLatentNoiseMask"][0]
        # swapped into the clip's audio, and that is what is sampled
        concats = [k for k, v in g.items() if v["class_type"] == "LTXVConcatAVLatent"]
        swap = next(k for k in concats if g[k]["inputs"]["audio_latent"] == [held, 0])
        self.assertIn(g[swap]["inputs"]["video_latent"][0], concats)
        self.assertEqual(by["SamplerCustomAdvanced"][1]["inputs"]["latent_image"], [swap, 0])
        # the clip is longer by the sample (8k+1 at 24 fps), and the sample comes off
        self.assertEqual(job.frames, 145)
        self.assertEqual(by["LTXVEmptyLatentAudio"][1]["inputs"]["frames_number"], 169)
        trim = by["TrimAudioDuration"]
        self.assertEqual(trim[1]["inputs"]["audio"], [by["LTXVAudioVAEDecode"][0], 0])
        self.assertAlmostEqual(trim[1]["inputs"]["start_index"], 1.0, places=2)
        self.assertAlmostEqual(trim[1]["inputs"]["duration"], 6.0, places=2)
        self.assertEqual(by["H3SaveRefAudio"][1]["inputs"]["audio"], [trim[0], 0])
        side = T.read_sidecar(take.paths.sidecar)["references"][0]
        self.assertEqual((side["role"], side["seconds"]), ("voice", inputs["reference_seconds"]))

    @needs_ffmpeg
    def test_reference_audio_cut_between_words(self):
        """A long sample: only its head goes up, cut at its quietest point
        between 1.5 and 2.5 s, kept in _cuts/ beside the sample."""
        from seriesmith import audiocut as CUT
        sample = os.path.join(self.s.home, "audio", "voices", "ada_sample.wav")
        os.makedirs(os.path.dirname(sample), exist_ok=True)
        # a tone with a gap of silence at 1.8-2.0 s
        subprocess.run([*FF.tool("ffmpeg"), "-v", "error", "-y", "-f", "lavfi", "-i",
                        "sine=frequency=220:duration=5", "-af",
                        "volume=enable='between(t,1.8,2.0)':volume=0", sample], check=True)
        (job,) = R.plan_generate(self.s, R.GenRequest("voice:ada"), rng=random.Random(1))
        self.assertTrue(job.line.startswith(AC.OPENER_HELD), job.line)       # it continues the sample
        inputs = R.stage_voice_reference(self.s, job, None)
        self.assertTrue(1.8 <= inputs["reference_seconds"] <= 2.0, inputs)
        clip = os.path.join(os.path.dirname(sample), CUT.CUTS)
        (made,) = os.listdir(clip)
        self.assertAlmostEqual(CUT.duration(os.path.join(clip, made)), inputs["reference_seconds"],
                               delta=0.02)
        # the same cut is made once
        self.assertEqual(R.stage_voice_reference(self.s, job, None), inputs)
        self.assertEqual(os.listdir(clip), [made])

    @needs_ffmpeg
    def test_a_short_sample_loses_the_silence_after_its_last_word(self):
        """A model continuing a head that ends in silence continues the silence:
        a 2 s sample with 1.1 s of speech goes up as that 1.1 s (and a breath)."""
        from seriesmith import audiocut as CUT
        sample = os.path.join(self.s.home, "audio", "voices", "short.wav")
        os.makedirs(os.path.dirname(sample), exist_ok=True)
        subprocess.run([*FF.tool("ffmpeg"), "-v", "error", "-y", "-f", "lavfi", "-i",
                        "sine=frequency=220:duration=2", "-af",
                        "volume=enable='gte(t,1.1)':volume=0", sample], check=True)
        head, secs = CUT.voice_clip(sample)
        self.assertNotEqual(head, sample)
        self.assertAlmostEqual(secs, 1.1 + CUT.SPEECH_TAIL, delta=0.05)
        self.assertAlmostEqual(CUT.duration(head), secs, delta=0.02)
        # one that's sound to its end is sent whole
        whole = os.path.join(os.path.dirname(sample), "whole.wav")
        subprocess.run([*FF.tool("ffmpeg"), "-v", "error", "-y", "-f", "lavfi", "-i",
                        "sine=frequency=220:duration=2", whole], check=True)
        self.assertEqual(CUT.voice_clip(whole)[0], whole)

    def test_queue_and_close(self):
        comfy = J.Comfy(self.fake().url)
        out = queue_generate(self.fake(), self.s, R.GenRequest("voice:ada", seconds=6.0), comfy,
                             listing=J.model_lister(comfy))
        self.assertEqual(out["errors"], [])
        (q,) = out["queued"]
        self.assertEqual((q["ref"], q["target"], q["take"]), ("voice:ada", VOICE, 1))
        ref = R.find_ref(self.s, "voice:ada")
        t = R.get_take(ref, None, 1)
        self.assertEqual(t.status, "ok")
        # ComfyUI's own SaveAudio writes flac: the take is converted to a wav
        self.assertTrue(t.paths.image.endswith("_t01.wav"))
        self.assertAlmostEqual(PK.media_info(t.paths.image)["duration"], 145 / 24.0, places=2)
        j = R.take_json(self.ep, ref, t)
        self.assertIsNone(j["image"])
        self.assertTrue(j["audio"].endswith(".wav"))
        self.assertEqual(j["line"], t.sidecar["line"])
        # a ComfyUI whose SaveAudio wrote a flac: the take keeps that extension
        t2 = R.reserve_take(ref, None, {"status": "queued", "queued": T.now()}, ext=".wav")
        entry = {"status": {"status_str": "success", "completed": True},
                 "outputs": {"9": {"audio": [{"filename": "x.flac", "subfolder": "",
                                              "type": "output"}]}}}

        class Fetch:
            def view(self, a):
                return wav_bytes(1.0)
        self.assertEqual(R.finish_from_history(t2, entry, Fetch()), "ok")
        self.assertTrue(R.get_take(ref, None, t2.take).paths.image.endswith(".flac"))


# ---------------------------------------------------------------------------
# picking: the series config's voice_sample
# ---------------------------------------------------------------------------

class VoicePickTest(Episode):
    def sample(self, ref_id: str) -> R.RefTake:
        ref = R.find_ref(self.s, ref_id)
        return R.import_take(self.s, ref, None,
                             wav(os.path.join(self._t.name, f"{ref.key}.wav")))

    def test_pick_existing_sample(self):
        ref = R.find_ref(self.s, "voice:ada")
        t = self.sample("voice:ada")
        res = R.pick_take(self.s, ref, None, t.take)
        self.assertFalse(res.series_changed)
        self.assertTrue(os.path.isfile(os.path.join(self.ep, "audio", "voices",
                                                    "ada_sample.wav")))
        self.assertEqual(R.picked_take(R.load_picks(ref.home), ref.id), t.take)

    def test_pick_writes_voice_sample(self):
        ref = R.find_ref(self.s, "voice:rex")
        self.assertEqual(ref.path, "")
        before = open(self.s.config_file, encoding="utf-8").read()
        t = self.sample("voice:rex")
        res = R.pick_take(self.s, ref, None, t.take)
        self.assertTrue(res.series_changed)
        self.assertEqual(R.ep_rel(self.ep, res.live), "refs/voices/rex.wav")
        self.assertTrue(os.path.isfile(os.path.join(self.ep, "refs", "voices", "rex.wav")))
        cfg = json.load(open(self.s.config_file, encoding="utf-8"))
        self.assertEqual(cfg["subjects"]["rex"]["voice_sample"], "refs/voices/rex.wav")
        # written through the Phase 9a save path: a history copy is kept
        hist = os.path.join(self.ep, "_history")
        self.assertTrue(any(f.startswith("series") for f in os.listdir(hist)))
        self.assertNotEqual(open(self.s.config_file, encoding="utf-8").read(), before)
        # and the ref now has a live file
        s2 = R.load_series(self.ep)
        rex = R.find_ref(s2, "voice:rex")
        self.assertEqual(rex.path, "refs/voices/rex.wav")
        self.assertTrue(os.path.isfile(rex.file))
        # picking again changes nothing in the series config
        t2 = self.sample("voice:rex")
        self.assertFalse(R.pick_take(s2, rex, None, t2.take).series_changed)

    def test_clear_and_discard(self):
        ref = R.find_ref(self.s, "voice:ada")
        t = self.sample("voice:ada")
        R.pick_take(self.s, ref, None, t.take)
        res = R.clear_pick(self.s, ref, None)
        self.assertEqual(res.was, t.take)
        self.assertFalse(os.path.isfile(ref.file))
        # the series config still names the sample: the ref stays listed
        self.assertEqual(json.load(open(self.s.config_file, encoding="utf-8"))
                         ["subjects"]["ada"]["voice_sample"], "audio/voices/ada_sample.wav")
        self.assertTrue(R.is_cleared(R.load_picks(ref.home), ref.id))
        # a voice with no sample named has no file to clear
        with self.assertRaises(R.RefError):
            R.clear_pick(self.s, R.find_ref(self.s, "voice:rex"))
        # discarding the pick clears it too
        t2 = self.sample("voice:ada")
        R.pick_take(self.s, ref, None, t2.take)
        d = R.discard_take(self.s, ref, None, t2.take)
        self.assertIsNotNone(d.cleared)
        self.assertTrue(d.moved)

    def test_auto_pick_takes_a_voice_with_no_sample(self):
        # a character with no voice sample named takes its first finished voice, and the
        # series config gains the line; one with a live sample is left alone
        rex = R.find_ref(self.s, "voice:rex")
        self.assertEqual(R.auto_pick(self.s, rex), [])                 # nothing made yet
        t = self.sample("voice:rex")
        self.sample("voice:rex")
        res = R.auto_pick(self.s, rex)
        self.assertEqual([r.take.take for r in res], [t.take])
        self.assertTrue(res[0].series_changed)
        cfg = json.load(open(self.s.config_file, encoding="utf-8"))
        self.assertEqual(cfg["subjects"]["rex"]["voice_sample"], "refs/voices/rex.wav")
        rex = R.find_ref(R.load_series(self.ep), "voice:rex")
        self.assertEqual(R.auto_pick(self.s, rex), [])                 # live now: left alone

    def test_auto_pick_leaves_a_live_or_cleared_voice_alone(self):
        ada = R.find_ref(self.s, "voice:ada")
        t = self.sample("voice:ada")
        R.pick_take(self.s, ada, None, t.take)
        self.sample("voice:ada")
        self.assertEqual(R.auto_pick(self.s, ada), [])                 # its sample is live
        R.clear_pick(self.s, ada)
        self.assertEqual(R.auto_pick(self.s, R.find_ref(self.s, "voice:ada")), [])   # cleared: your choice


# ---------------------------------------------------------------------------
# a voice sample out of a take (no model)
# ---------------------------------------------------------------------------

class VoiceFromTakeTest(Episode):
    def video_take(self, shot: str = "sh020", pass_: str = "proxy", seconds: float = 3.0):
        """A take of `shot` whose _h3.wav carries the sound."""
        t = T.reserve_take(self.ep, pass_, shot, {"status": "queued", "queued": T.now()})
        open(t.paths.mp4, "wb").close()
        wav(t.paths.h3_wav, seconds)
        T.update_sidecar(t.paths.sidecar, status="ok", finished=T.now(),
                         mp4=os.path.basename(t.paths.mp4))
        return T.get_take(self.ep, pass_, shot, t.take)

    @needs_ffmpeg
    def test_cut_and_pick(self):
        src = self.video_take()
        ref = R.find_ref(self.s, "voice:ada")
        res = R.voice_from_take(self.s, ref, "sh020", src.take, "proxy", 0.5, 2.0)
        self.assertEqual(res.take.status, "ok")
        self.assertTrue(res.take.paths.image.endswith(".wav"))
        self.assertAlmostEqual(PK.media_info(res.take.paths.image)["duration"], 1.5,
                               places=1)
        sc = res.take.sidecar
        self.assertEqual((sc["source"], sc["source_shot"], sc["source_take"],
                          sc["source_pass"], sc["source_start"], sc["source_end"]),
                         ("from_take", "sh020", src.take, "proxy", 0.5, 2.0))
        # picked: the voice had no live file
        self.assertTrue(res.picked)
        self.assertTrue(os.path.isfile(ref.file))
        j = R.take_json(self.ep, ref, res.take)
        self.assertEqual(j["from"], {"shot": "sh020", "take": src.take, "pass": "proxy",
                                     "start": 0.5, "end": 2.0})

    @needs_ffmpeg
    def test_errors(self):
        src = self.video_take()
        ref = R.find_ref(self.s, "voice:ada")
        for kw in (dict(start=0.0, end=0.05),             # too short
                   dict(start=0.0, end=60.0),             # too long
                   dict(start=9.0, end=10.0)):            # after the end
            with self.assertRaises(R.RefError, msg=kw):
                R.voice_from_take(self.s, ref, "sh020", src.take, "proxy", **kw)
        with self.assertRaises(R.RefError):               # not a voice ref
            R.voice_from_take(self.s, R.find_ref(self.s, "subject:ada"), "sh020",
                              src.take, "proxy", 0.0, 1.0)
        with self.assertRaises(R.UnknownRef):
            R.voice_from_take(self.s, ref, "sh020", 99, "proxy", 0.0, 1.0)
        # a take with no sound at all
        silent = T.reserve_take(self.ep, "proxy", "sh030", {"status": "queued",
                                                            "queued": T.now()})
        open(silent.paths.mp4, "wb").close()
        T.update_sidecar(silent.paths.sidecar, status="ok", finished=T.now(),
                         mp4=os.path.basename(silent.paths.mp4))
        with self.assertRaises(R.NotUsable):
            R.voice_from_take(self.s, ref, "sh030", silent.take, "proxy", 0.0, 1.0)


# ---------------------------------------------------------------------------
# defaults
# ---------------------------------------------------------------------------

class VoiceDefaultsTest(Episode):
    def test_layers(self):
        d = R.image_defaults(self.s)
        self.assertEqual((d["voice_target"], d["voice_target_source"]), (VOICE, "default"))
        # the series config's refs block
        cfg = json.load(open(self.s.config_file, encoding="utf-8"))
        cfg["refs"] = {"voice_target": VOICE}
        with open(self.s.config_file, "w", encoding="utf-8") as fh:
            json.dump(cfg, fh)
        s = R.load_series(self.ep)
        self.assertEqual(R.image_defaults(s)["voice_target_source"], "series")
        # the editor's episode choice of the same model is still the series's
        R.set_image_defaults(self.ep, {"voice_target": VOICE})
        self.assertEqual(R.image_defaults(s)["voice_target_source"], "series")
        self.assertEqual(T.episode_field(T.load_overrides(self.ep), "voice_target"), VOICE)
        R.set_image_defaults(self.ep, {"voice_target": None})
        self.assertEqual(R.image_defaults(s)["voice_target_source"], "series")
        with self.assertRaises(R.RefError):
            R.set_image_defaults(self.ep, {"voice_target": "krea2"})

    def test_one_list_of_voice_models(self):
        """The voice model is one list (TG.voice_targets): the audio targets and the video
        targets whose target.json says they render a dub track. A video one is the dub
        track's model and leaves voice samples on the default audio target."""
        ids = {t.id: t.kind for t in TG.voice_targets()}
        for tid in (VOICE, "minimax_h3_ref2va", "fasth3_omni", "ltx2"):
            self.assertIn(tid, ids)
        for tid in ("wan22_i2v", "minimax_h3_fl2va", "krea2"):
            self.assertNotIn(tid, ids)
        self.assertTrue(TG.load_target("fasth3_omni").capabilities()["dub_track"])
        self.assertFalse(TG.load_target("wan22_i2v").capabilities()["dub_track"])
        cfg = {"refs": {"voice_target": "fasth3_omni"}}
        self.assertEqual(TG.refs_block(cfg)["voice_target"], "fasth3_omni")
        self.assertEqual(TG.audio_target(cfg).id, TG.DEFAULT_AUDIO_TARGET)   # samples: audio
        self.assertEqual(TG.dub_target(cfg), "fasth3_omni")
        self.assertEqual(TG.dub_target({"refs": {"voice_target": VOICE}}), TG.DEFAULT_DUB_TARGET)
        with self.assertRaises(ValueError):
            TG.refs_block({"refs": {"voice_target": "wan22_i2v"}})          # no dub track
        # the defaults: an audio choice is the samples', a video one the dub track's
        d = R.image_defaults(self.s)
        self.assertEqual((d["dub_target"], d["dub_target_source"]), (TG.DEFAULT_DUB_TARGET, "default"))
        R.set_image_defaults(self.ep, {"voice_target": "ltx2"})
        d = R.image_defaults(self.s)
        self.assertEqual((d["voice_target"], d["voice_target_source"]), (VOICE, "default"))
        self.assertEqual((d["dub_target"], d["dub_target_source"]), ("ltx2", "editor"))
        self.assertEqual(J.dub_target(self.ep), "ltx2")
        with self.assertRaises(R.RefError):
            R.set_image_defaults(self.ep, {"voice_target": "wan22_i2v"})
        R.set_image_defaults(self.ep, {"voice_target": None})
        self.assertEqual(J.dub_target(self.ep), J.VOICE_TARGET)

    def test_per_ref_override(self):
        ref = R.find_ref(self.s, "voice:ada")
        ov = R.load_overrides(ref.home)
        R.set_ref_override(ov, ref, None, {"target": VOICE}, None)
        R.save_overrides(ref.home, ov)
        self.assertEqual(R.image_target_for(self.s, ref).id, VOICE)
        # a voice ref's target override must be an audio target
        with self.assertRaises(R.RefError):
            R.set_ref_override(R.load_overrides(ref.home), ref, None,
                               {"target": "krea2"}, None)
        # and an image ref's must not be one
        with self.assertRaises(R.RefError):
            R.set_ref_override(R.load_overrides(ref.home),
                               R.find_ref(self.s, "location:kitchen"), None,
                               {"target": VOICE}, None)
        # the request still beats the override
        self.assertEqual(R.image_target_for(self.s, ref, VOICE).id, VOICE)


# ---------------------------------------------------------------------------
# the routes
# ---------------------------------------------------------------------------

def tearDownModule():
    test_api.tearDownModule()


class VoiceApiTest(ApiTest):
    def refs(self):
        return {r["id"]: r for r in self.ok(A.get_refs(self.ctx, {"ep": self.ep}))["refs"]}

    def test_targets_kind_audio(self):
        data = self.ok(A.get_targets(self.ctx, {"kind": "audio"}))
        self.assertEqual([t["id"] for t in data["targets"]], AUDIO_TARGETS)
        self.assertEqual(data["default"]["audio"], VOICE)
        self.assertEqual({t["id"]: t["capabilities"]["mode"] for t in data["targets"]},
                         {"ltx2_voice": "t2a", "drama3": "voice_clone", "qwen3_tts": "voice_clone",
                          "moss_tts": "voice_clone",
                          "fishaudio_drama3": "voice_clone"})
        self.err(A.get_targets(self.ctx, {"kind": "voice"}), 400)

    def test_defaults_route(self):
        d = self.ok(A.get_refs(self.ctx, {"ep": self.ep}))["defaults"]
        self.assertEqual(d["voice_target"], VOICE)
        out = self.ok(A.put_refs_defaults(self.ctx, {"ep": self.ep, "voice_target": VOICE}))
        self.assertEqual(out["defaults"]["voice_target_source"], "editor")
        self.err(A.put_refs_defaults(self.ctx, {"ep": self.ep, "voice_target": "krea2"}), 400)

    def test_generate_and_pick(self):
        data = self.ok(A.post_refs_generate(self.ctx, {"ep": self.ep, "ref": "voice:rex",
                                                       "seconds": 6}))
        self.assertEqual(data["errors"], [])
        (q,) = data["queued"]
        self.assertEqual((q["ref"], q["target"], q["take"]), ("voice:rex", VOICE, 1))
        self.assertEqual([e for e in self.events_of("seriesmith.ref") if e["status"] == "queued"],
                         [{"ep": self.ep, "ref": "voice:rex", "view": None, "take": 1,
                           "status": "queued"}])
        rex = self.refs()["voice:rex"]
        t = rex["takes"][0]
        self.assertEqual((t["status"], t["source"]), ("ok", "generated"))
        self.assertTrue(t["audio"].endswith(".wav"))
        self.assertIsNone(t["image"])
        # rex had no voice sample: the listing took his first voice and wrote the series
        # config (auto-pick), so picking it again changes nothing there
        cfg = json.load(open(os.path.join(self.ep, "series.json"), encoding="utf-8"))
        self.assertEqual(cfg["subjects"]["rex"]["voice_sample"], "refs/voices/rex.wav")
        out = self.ok(A.put_refs_pick(self.ctx, {"ep": self.ep, "ref": "voice:rex",
                                                 "take": 1}))
        self.assertFalse(out["series_changed"])
        self.assertEqual(out["path"], "refs/voices/rex.wav")
        self.assertTrue(out["exists"])
        cfg = json.load(open(os.path.join(self.ep, "series.json"), encoding="utf-8"))
        self.assertEqual(cfg["subjects"]["rex"]["voice_sample"], "refs/voices/rex.wav")
        # seconds is only a voice's
        self.err(A.post_refs_generate(self.ctx, {"ep": self.ep, "ref": "location:kitchen",
                                                 "seconds": 6}), 400)
        self.err(A.post_refs_generate(self.ctx, {"ep": self.ep, "ref": "voice:rex",
                                                 "target": "krea2"}), 400)

    @needs_ffmpeg
    def test_voice_from_take_route(self):
        self.render("sh020")                      # a take to cut the voice out of
        t = T.list_takes(self.ep, "proxy", "sh020")[-1]
        wav(t.paths.h3_wav, 3.0)
        out = self.ok(A.post_refs_voice_from_take(self.ctx, {
            "ep": self.ep, "ref": "voice:rex", "shot": "sh020", "take": t.take,
            "pass": "proxy", "start": 0.5, "end": 2.0}))
        self.assertEqual(out["source"]["shot"], "sh020")
        # rex had no sample: the pick writes refs/voices/rex.wav and series.json
        self.assertTrue(out["picked"])
        self.assertEqual(out["path"], "refs/voices/rex.wav")
        take = next(x for x in out["takes"] if x["take"] == out["take"])
        self.assertEqual(take["source"], "from_take")
        self.assertEqual(take["from"]["start"], 0.5)
        self.assertIn(("POST", "/seriesmith/refs/voice-from-take"),
                      {(m, p) for m, p, _f, _t in A.ROUTES})
        self.err(A.post_refs_voice_from_take(self.ctx, {
            "ep": self.ep, "ref": "subject:ada", "shot": "sh020", "take": t.take,
            "start": 0.0, "end": 1.0}), 400)
        self.err(A.post_refs_voice_from_take(self.ctx, {
            "ep": self.ep, "ref": "voice:rex", "shot": "sh020", "take": 99,
            "start": 0.0, "end": 1.0}), 404)


# ---------------------------------------------------------------------------
# the CLI
# ---------------------------------------------------------------------------

class VoiceCliTest(Episode):
    def kreagen(self, *args) -> tuple[int, str]:
        r = subprocess.run([sys.executable, "-m", "seriesmith.kreagen",
                            "--project-root", self.ep, *args],
                           capture_output=True, timeout=300)
        return r.returncode, (r.stdout + r.stderr).decode("utf-8", "replace")

    def test_list_with_voices(self):
        rc, out = self.kreagen("--all", "--voices", "--list")
        self.assertEqual(rc, 0, out)
        self.assertIn("voices on ltx2_voice", out)
        self.assertIn("ada_sample.wav", out)
        self.assertIn(os.path.join("voices", "rex.wav"), out)   # no sample yet
        rc, out = self.kreagen("--all", "--list")          # off by default
        self.assertEqual(rc, 0, out)
        self.assertNotIn("ada_sample.wav", out)

    def test_dry_run_prompt_and_target(self):
        rc, out = self.kreagen("--all", "--voices", "--only", "voice:ada",
                               "--voice-seconds", "6", "--dry-run")
        self.assertEqual(rc, 0, out)
        self.assertIn('Ada says: "', out)
        self.assertIn("About 6 seconds", out)
        rc, out = self.kreagen("--all", "--voices", "--voice-target", "krea2", "--list")
        self.assertEqual(rc, 1, out)

    def test_parse_from_take(self):
        sys.path.insert(0, ROOT)
        from seriesmith import kreagen
        self.assertEqual(kreagen.parse_from_take("sh020:3:1.2-6.4"),
                         ("sh020", 3, 1.2, 6.4))
        self.assertEqual(kreagen.parse_from_take("sh020:t03:0-5")[1], 3)
        with self.assertRaises(ValueError):
            kreagen.parse_from_take("sh020:3")

    @needs_ffmpeg
    def test_from_take(self):
        t = T.reserve_take(self.ep, "proxy", "sh020", {"status": "queued", "queued": T.now()})
        open(t.paths.mp4, "wb").close()
        wav(t.paths.h3_wav, 3.0)
        T.update_sidecar(t.paths.sidecar, status="ok", finished=T.now(),
                         mp4=os.path.basename(t.paths.mp4))
        rc, out = self.kreagen("--all", "--only", "voice:ada",
                               "--from-take", f"sh020:{t.take}:0.5-2.0")
        self.assertEqual(rc, 0, out)
        self.assertIn("voice:ada: t01", out)
        self.assertIn("picked", out)
        self.assertTrue(os.path.isfile(os.path.join(self.ep, "audio", "voices",
                                                    "ada_sample.wav")))
        # more than one voice selected: it must be narrowed
        rc, out = self.kreagen("--all", "--from-take", f"sh020:{t.take}:0.5-2.0")
        self.assertEqual(rc, 1, out)
        self.assertIn("narrow the run to one voice ref", out)


if __name__ == "__main__":
    unittest.main()
