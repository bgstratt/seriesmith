"""
H3's video VAE: every H3 target renders with the MT fine-tune's int8 file when it is
installed, else its fp16, else the stock fp16, else the stock int8 (target.json `prefer`);
a show's own model_families choice comes before all of them.

Stock, measured 2026-11-10 on an RTX 5090, the same take latents decoded by both: int8 is
58-61 dB PSNR from fp16 and 3-13 s faster, but its gradients band a little (skin, zoomed
in), so the stock fp16 leads the stock int8. MT, 2026-12-07 (docs/H3_VAE.md): the same encoder and latents,
fewer coloured specks than the stock decoder on eight shots and five 2x upscales, int8
58-61 dB from fp16 and about 2.3x faster at 2688x1536; the user chose int8.
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from seriesmith import features as FT  # noqa: E402
from seriesmith import post as P  # noqa: E402
from seriesmith import targets as TG  # noqa: E402
from seriesmith import upscale as U  # noqa: E402
from seriesmith.core import fileio as F  # noqa: E402

FP16 = "minimax_h3_video_vae_fp16.safetensors"
INT8 = "minimax_h3_video_vae_int8_convrot.safetensors"
MT8 = "minimax_h3_mt_video_vae_int8_convrot.safetensors"
MT16 = "minimax_h3_video_vae_mt_fp16.safetensors"
FAMILY = "minimax-h3-video-vae"
TARGETS = os.path.join(os.path.dirname(HERE), "seriesmith", "targets")


def h3_targets():
    for kind in sorted(os.listdir(TARGETS)):
        d = os.path.join(TARGETS, kind)
        if not os.path.isdir(d):
            continue
        for tid in sorted(os.listdir(d)):
            if os.path.isfile(os.path.join(d, tid, "target.json")):
                t = TG.load_target(tid, kind)
                spec = t.models.get("video_vae") or {}
                if spec.get("family") == "minimax-h3-video-vae":
                    yield t


class H3VaeTest(unittest.TestCase):
    def test_every_h3_target_ranks_them_alike(self):
        found = list(h3_targets())
        self.assertGreaterEqual(len(found), 11)
        for t in found:
            for installed, using in (([FP16, INT8, MT16, MT8], MT8), ([FP16, INT8, MT16], MT16),
                                     ([INT8, FP16], FP16), ([FP16], FP16), ([INT8], INT8), ([MT8], MT8),
                                     (["minimax_h3_sol_vae_fp16.safetensors"], None)):
                got = TG.resolve_file(t, "video_vae", FP16, installed)
                self.assertEqual(got and got["using"], using, f"{t.id}: {installed}")

    def test_a_shows_own_choice_comes_first(self):
        t = TG.load_target("h3_hybrid")
        have = [MT8, MT16, FP16, "my_decoder.safetensors"]
        for want in (FP16, MT16, "my_decoder.safetensors"):
            got = TG.resolve_file(t, "video_vae", FP16, have, extra={FAMILY: [want]})
            self.assertEqual(got["using"], want)
        # not installed: the target's order
        self.assertEqual(TG.resolve_file(t, "video_vae", FP16, have, extra={FAMILY: ["gone*"]})["using"], MT8)

    def test_a_choice_isnt_noted_as_a_missing_file(self):
        t = TG.load_target("h3_hybrid")
        for have, noted in (([FP16, MT8], False), ([MT8], True)):
            r = TG.resolve_models(t, "final", {"video_vae": FP16}, lambda spec: have)
            self.assertEqual((r["files"], bool(r["notes"])), ({"video_vae": MT8}, noted))

    def test_the_face_pass_loads_the_same(self):
        for have, using in (([FP16, MT8], MT8), ([FP16], FP16), ([], P.FACES_VAE), (None, P.FACES_VAE)):
            self.assertEqual(P.face_vae("", have), using)

    def test_an_upscale_loads_the_same(self):
        t = TG.load_target("h3_hybrid")
        info = {"VAELoader": {"input": {"required": {"vae_name": [[FP16, MT8]]}}}}
        with tempfile.TemporaryDirectory() as root:
            def up(method="latent"):
                return SimpleNamespace(root=root, target=t, method=method, video_vae="")
            jobs = [up(), up("pixel")]
            U.choose_vae(jobs, info)
            self.assertEqual([j.video_vae for j in jobs], [MT8, ""])
            j = up()
            U.choose_vae([j], None)                        # ComfyUI didn't answer: as it was
            self.assertEqual(j.video_vae, "")
            F.write_json(os.path.join(root, "series.json"), {"model_families": {FAMILY: [FP16]}})
            U.choose_vae([j], info)
            self.assertEqual(j.video_vae, FP16)

    def test_both_mt_files_are_in_features(self):
        by = {f.id: f for f in FT.catalog()}
        for fid, name in (("h3.vae_mt", MT8), ("h3.vae_mt_fp16", MT16)):
            (item,) = by[fid].items
            self.assertEqual((item.name, item.folder), (name, "vae"))
            self.assertTrue(item.url.endswith(name))


if __name__ == "__main__":
    unittest.main()
