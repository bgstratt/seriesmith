#!/usr/bin/env python3
"""
upscale.py — a take, refined at 2x (either pass).

An upscale is a version of its take, not a new take: <stem>.up.mp4 beside it,
with <stem>.up.json. It re-samples the take at twice the size from late in the
schedule (step 7 of 8 by default), under the take's own frozen shotlist, so it
adds detail without re-inventing the shot, and it holds the take's audio so
the lips are re-drawn to the finished line. The mp4's audio is the take's own
stream, copied on. The start is a fraction of the take's own schedule (the
target's `start`, 0.875: step 7 of 8), so a take on the no-turbo base preset
starts at the same noise level.

    python upscale.py <episode> [--proxy] [--only sh760,sh770] [--take N] [--redo]
                        [--scale 2] [--start-step 7] [--vae] [--check]

Without --only: every shot of the pass's cut (final, or --proxy) whose take (the pick, else the
latest usable) has no fresh upscale. The graph is the take's target's render
graph (`upscale` in its target.json says how), with the sampler's latent
replaced by the take's latent (<stem>.latent.safetensors, Phase 13a) or, for
a take without one, its frames and audio through the VAE (`--vae` forces it).

Four methods. `latent` (the targets with an `upscale` block: every built-in
video target) re-samples as above; Wan's, with no latent upscaler, from its
frames through a pixel model. `pixel` (any target, the default for the rest) runs an
upscale model from ComfyUI's models/upscale_models (RealESRGAN, UltraSharp...)
over the take's frames and copies its audio on: fast, adds no generated detail.
`--method pixel --pixel-model RealESRGAN_x4.pth` picks it for any take;
`--pixel-model rtx_vsr` runs NVIDIA RTX Video Super Resolution instead (an RTX
card and Comfy-Org's RTX nodes; no model file), wherever a pixel model goes.
`seedvr2` (any target) restores the frames with SeedVR2. `ltx` (any target) is the
LTX-2.5 detail pass: the frames as an IC-LoRA's guide, redrawn at the new size in
tiles (docs/LTX_UPSCALE.md). `steppe` (H3's and Wan 2.1's VAE) is Steppe 2.0's video
upscaler: the take's latent (kept, or its frames encoded) 2x per pass, decoded, no
sampler (docs/STEPPE_UPSCALE.md).

Stdlib only.
"""
from __future__ import annotations

import argparse
import copy
import math
import os
import re
import sys
import time
from dataclasses import dataclass, field

from seriesmith.core import fileio as F
from seriesmith.core.recipes import (  # noqa: F401  (the recipe's checks live in core, for the skill)
    AUTO, DEFAULT_PIXEL_MODEL, DELIVER, DETAILS, ENCODERS, FITS, MAX_SCALE, PACK, PRECISIONS,
    QUALITIES, SEEDVR2_DEFAULT, SEEDVR2_MODELS, STEPPE_CHOICES, WINDOW_RANGE, UpscaleError,
    parse_deliver, seedvr2_file)
from seriesmith.core.recipes import UPSCALE_FIELDS as RECIPE_FIELDS  # noqa: F401
from seriesmith.core.recipes import UPSCALE_GLOBAL as RECIPE_GLOBAL  # noqa: F401
from seriesmith.core.recipes import UPSCALE_METHODS as METHODS  # noqa: F401
from seriesmith.core.recipes import check_upscale as check_recipe  # noqa: F401
from seriesmith.core.recipes import check_upscale_fields as check_fields  # noqa: F401
from seriesmith import jobs as J
from seriesmith import takes as T
from seriesmith import targets as TG

PASS = "final"                          # the default pass; a proxy take upscales too
ROUTES = ("latent", "vae")


@dataclass
class UpscaleJob:
    root: str
    take: T.Take
    target: "TG.Target"
    spec: dict
    route: str                          # latent | vae | pixel
    scale: float
    start_step: int | None              # None for the pixel method
    width: int
    height: int
    action: str = "upscale"             # upscale | skip | error
    method: str = "latent"              # latent | pixel | seedvr2 | ltx | steppe
    # a re-sample through another model than the take's (`through`): that shot's
    # shotlist compiled for it, the size its frames are fitted to, and how many to
    # keep of the frames it samples
    through_doc: dict | None = None
    through_size: tuple | None = None
    keep_frames: int = 0
    pixel_model: str = ""
    seedvr2_model: str = ""             # the SeedVR2 method's model file
    steppe_model: str = ""              # the Steppe method's upscaler file (STEPPE_VIDEO)
    # the LTX detail pass: its IC-LoRA file, and the base files this ComfyUI has
    # (not_ready chooses them; the ltx2 target's int8 ones until it has)
    ltx_lora: str = ""
    ltx_files: dict = field(default_factory=dict)
    # "then pixel": after a re-sample, an upscale model takes width x height on
    # to out_width x out_height in the same job ("" / 1.0: no second step)
    then_model: str = ""
    then_scale: float = 1.0
    # what the then step is: "pixel" (then_model is an upscale model) or
    # "seedvr2" (then_model is a SeedVR2 model file)
    then_method: str = "pixel"
    # the pixel method on top of the take's existing upscale: that record (its
    # .up.mp4 is the input, replaced by the result); None: from the take
    previous: dict | None = None
    # how the .up.mp4 is written and the upscale model run (ENCODERS, PRECISIONS)
    encoder: str = "auto"
    precision: str = "fp16"
    # finishing a pixel model's output (SeriesmithPixelUpscale): colour and tone from
    # the source, invented detail faded where it was soft, grain
    frequency_split: bool = True
    keep_soft: float = 0.0
    grain: float = 0.0
    # a delivery size (W, H): the last step makes the frame, aspect kept, just
    # big enough to cover it (fit "crop") or fit inside it ("pad"), and the
    # saver crops or pads it to exactly W x H (and resizes it first when no
    # step made that size: a re-sample alone). None: the size the scale makes
    deliver: tuple | None = None
    fit: str = "crop"
    # how the .up.mp4 is encoded: review, or master (Phase 13e3: for delivery)
    quality: str = "review"
    # a long re-sample sampled in windows of `window` seconds overlapping by
    # `window_overlap` (the target's `windows`), so a take longer than a window
    # fits the card; 0: one pass however long
    window: float = 0.0
    window_overlap: float = 0.0
    # the node pack asked for in place of ComfyUI's own nodes ("pack"; None:
    # ComfyUI's), and whether this job uses the pack's (choose_nodes: asked,
    # or ComfyUI's aren't there)
    upscaler_asked: str | None = None
    windowing_asked: str | None = None
    upscaler_pack: bool = False
    windowing_pack: bool = False
    # a continuity shot (its first keyframe a frame of the previous shot's
    # take): that take, whose upscale's last frame this upscale starts from
    # (continuity_frame), and the staged name of the low-res keyframe it falls
    # back to when that frame isn't there when it runs
    first_from: "T.Take | None" = None
    first_fallback: str = ""
    # continuous: latent (phase c): the take this one's render held the tail
    # of, whose upscaled latent this re-sample holds at its head (set_chain);
    # and whether this upscale keeps its own re-sampled latent, because the
    # next shot in the cut holds it
    held_from: "T.Take | None" = None
    keep_latent: bool = False
    # the installed video VAE a render would load now, whichever the take was made
    # with (choose_vae: H3's, where several can be installed); "": the take's own
    video_vae: str = ""

    def finish_inputs(self, grain: bool = True) -> dict:
        """The finishing inputs of an SeriesmithPixelUpscale node (`grain` False: before a
        re-sample, which would take grain for noise). The grain is seeded by
        the take's seed, so a redo repeats it."""
        seed = int((self.take.sidecar or {}).get("seed") or 0) % (1 << 32)
        return {"frequency_split": self.frequency_split, "keep_soft": self.keep_soft,
                "grain": self.grain if grain else 0.0, "grain_seed": seed}

    def finish_record(self) -> dict:
        return {"frequency_split": self.frequency_split, "keep_soft": self.keep_soft,
                "grain": self.grain}
    out_width: int = 0
    out_height: int = 0

    @property
    def out_size(self) -> tuple[int, int]:
        """What the .up.mp4 is: the delivery size, else after the then-pixel step
        if there is one."""
        if self.deliver:
            return tuple(self.deliver)
        return (self.out_width or self.width, self.out_height or self.height)

    @property
    def made_size(self) -> tuple[int, int]:
        """What the last step makes, before the saver crops or pads it."""
        return (self.out_width or self.width, self.out_height or self.height)

    def save_inputs(self) -> dict:
        """H3SaveUpscale's delivery and quality inputs (only what isn't its default)."""
        out = {"quality": self.quality} if self.quality != "review" else {}
        if self.deliver:
            out.update(width=self.deliver[0], height=self.deliver[1], fit=self.fit)
        return out
    why: str = ""
    notes: list = field(default_factory=list)

    @property
    def shot(self) -> str:
        return self.take.shot

    @property
    def label(self) -> str:
        return f"{self.shot} t{self.take.take:02d}"


def rel(root: str, path: str) -> str:
    return os.path.relpath(path, root)


RESAMPLE, SECOND_STAGE, PIXEL_REFINE = "resample", "second_stage", "pixel_refine"


def upscale_spec(target: "TG.Target") -> dict | None:
    """The target's `upscale` block (target.json), or None: it can't upscale.

    Three modes. `resample` (H3, LTX-2.3 ingredients; the default): the take's
    latent through a latent upscaler (`upscaler`), then the target's sampler
    from late in its schedule, conditioned at the new size (`size`: the loader's
    resolution_override, or "params": the binding's width and height).
    `second_stage` (LTX-2): the target's render graph is already two-stage (a
    latent upsampler and a short fixed schedule), so an upscale is that second
    stage run again on the take: its own `upsampler` node fed the take's latent,
    the stage's `sigmas` cut to their tail. `pixel_refine` (Wan): no latent
    upscaler, so the take's frames through a pixel model, then the sampler."""
    s = target.spec.get("upscale")
    if not isinstance(s, dict):
        return None
    mode = s.get("mode", RESAMPLE)
    if mode == RESAMPLE and s.get("upscaler"):
        return s
    if mode == SECOND_STAGE and s.get("upsampler") and s.get("steps"):
        return s
    if mode == PIXEL_REFINE and s.get("sampler"):
        return s
    return None


def scaled(w: int, h: int, scale: float, align: int = 32) -> tuple[int, int]:
    """The upscaled size; UpscaleError unless both sides land on `align`, so the
    conditioning's size is exactly what the latent upscaler makes."""
    sw, sh = w * scale, h * scale
    if sw != int(sw) or sh != int(sh) or int(sw) % align or int(sh) % align:
        raise UpscaleError(f"{w}x{h} at {scale}x is {sw:g}x{sh:g}, not a multiple of {align}: "
                           f"use a scale that is")
    return int(sw), int(sh)


def start_of(steps: int, spec: dict) -> int:
    """The default start step: `start` (a fraction of the take's own schedule,
    0.875 = step 7 of 8, step 5 of 6, step 18 of 20), never the last step's end."""
    return min(steps - 1, max(0, round(steps * float(spec.get("start", 0.875)))))


def schedule_steps(spec: dict, take_steps: int) -> int:
    """How many steps the upscale's schedule has: the take's own (resample), or
    the target's second stage's (LTX-2: its fixed tail, whatever the take's
    `steps` say)."""
    if spec.get("mode", RESAMPLE) == SECOND_STAGE:
        return int(spec["steps"])
    return take_steps


def fit_size(w: int, h: int, W: int, H: int, fit: str = "crop") -> tuple[int, int]:
    """What a w x h frame is scaled to, keeping its aspect, before it is cropped
    (`crop`: it covers W x H) or padded (`pad`: it fits inside) to W x H; even
    sides. 1344x768 to 3840x2160: 3840x2196 cropped (18 rows off the top and
    bottom), or 3780x2160 padded (30 columns of black each side)."""
    if fit == "crop":
        s = max(W / w, H / h)
        return (max(W, 2 * math.ceil(w * s / 2 - 1e-9)), max(H, 2 * math.ceil(h * s / 2 - 1e-9)))
    s = min(W / w, H / h)
    return (min(W, 2 * math.floor(w * s / 2 + 1e-9)), min(H, 2 * math.floor(h * s / 2 + 1e-9)))


def auto_scale(w: int, h: int, deliver: tuple | None, fit: str = "crop", align: int = 32,
               default: float = 2.0) -> float:
    """The re-sample scale "auto" means: the smallest in eighths (above 1, up to
    MAX_SCALE) whose size lands on `align` and is at least the frame `deliver`
    needs (fit_size), so the saver only scales down and crops, never stretches.
    960x544 to 1080p is 2 (1920x1088); 1344x768 is 1.5 (2016x1152, scaled to
    1920x1098 and cropped). No delivery size: `default`. UpscaleError when no
    scale up to MAX_SCALE covers it."""
    if not deliver:
        return default
    nw, nh = fit_size(w, h, *deliver, fit)
    for k in range(9, int(MAX_SCALE * 8) + 1):
        s = k / 8
        sw, sh = w * s, h * s
        if (sw == int(sw) and sh == int(sh) and not int(sw) % align and not int(sh) % align
                and sw >= nw and sh >= nh):
            return s
    raise UpscaleError(f"no re-sample scale up to {MAX_SCALE:g}x takes {w}x{h} onto the {align} grid "
                       f"at {nw}x{nh} or more: give the recipe a scale")


def align_of(spec: dict) -> int:
    return int(spec.get("align") or (spec.get("upscaler") or {}).get("align") or 32)


def fixed_scale(spec: dict) -> float | None:
    """The one scale a re-sample makes, or None: any. A second stage's
    upsampler, or a resample upscaler with no scale input (LTX's latent
    upsampler, a 2x model), makes only its own."""
    mode = spec.get("mode", RESAMPLE)
    if mode == SECOND_STAGE or (mode == RESAMPLE and spec.get("upscaler")
                                and not spec["upscaler"].get("scale")
                                and not spec["upscaler"].get("size")):
        return float(spec.get("scale", 2))
    return None


def upscaler_model(spec: dict) -> str | None:
    """The model file a resample's upscaler loads (in its own inputs, or its
    loader's)."""
    u = spec.get("upscaler") or {}
    return ((u.get("inputs") or {}).get("model_name")
            or ((u.get("model") or {}).get("inputs") or {}).get("model_name"))


# the nodes an upscale graph adds to the target's (besides its upscaler), as the
# backend runs them: the H3 loaders and saver the graphs are built with become
# seriesmith's when the job starts (finishing.portable), so these name those
UPSCALE_NODES = ("SeriesmithLoadTakeLatent", "SeriesmithLoadTakeVideo", "SeriesmithHoldAudio",
                 "SeriesmithSaveUpscale", "LTXVSeparateAVLatent", "LTXVConcatAVLatent", "SplitSigmas", "VAEEncode",
                 "VAEEncodeAudio")
AUDIO_ENCODE = {"class_type": "VAEEncodeAudio", "audio": "audio", "vae": "vae"}

PIXEL_NODES = ("SeriesmithLoadTakeVideo", "SeriesmithPixelUpscale", "UpscaleModelLoader", "SeriesmithSaveUpscale")

# SeedVR2 (ByteDance, Apache 2.0), native in ComfyUI core: a one-step video
# restoration model, any take, no prompt. Its files, as ComfyUI's own templates
# record them (utility_seedvr2_*_int8_upscale_*.json, properties.models).
SEEDVR2_VAE = "seedvr2_ema_vae_fp16.safetensors"
SEEDVR2_DOWNLOADS = {
    "seedvr2_ema_vae_fp16.safetensors": ("vae", "https://huggingface.co/Comfy-Org/SeedVR2/resolve/main/vae/seedvr2_ema_vae_fp16.safetensors"),
    "seedvr2_7b_int8_convrot.safetensors": ("diffusion_models", "https://huggingface.co/Comfy-Org/SeedVR2/resolve/main/diffusion_models/seedvr2_7b_int8_convrot.safetensors"),
    "seedvr2_3b_int8_convrot.safetensors": ("diffusion_models", "https://huggingface.co/Comfy-Org/SeedVR2/resolve/main/diffusion_models/seedvr2_3b_int8_convrot.safetensors"),
}
SEEDVR2_SOURCE = "ComfyUI templates utility_seedvr2_3b_int8_upscale_video.json / utility_seedvr2_7b_int8_upscale_image.json (properties.models)"
SEEDVR2_NODES = ("SeriesmithLoadTakeVideo", "ImageScale", "SeedVR2Preprocess", "VAEEncodeTiled",
                 "SeedVR2TemporalChunk", "SeedVR2Conditioning", "KSampler", "SeedVR2TemporalMerge",
                 "VAEDecodeTiled", "SeedVR2PostProcessing", "SeriesmithFinishUpscale", "SeriesmithSaveUpscale",
                 "UNETLoader", "VAELoader")


def seedvr2_readiness(object_info: dict | None, want: str | None = None) -> dict:
    """Whether this ComfyUI can run SeedVR2 (core nodes since 0.3x, its model and
    VAE, our finish node). {"status", "missing", "models", "default"}."""
    if object_info is None:
        return {"status": "unknown", "missing": [], "models": [], "default": seedvr2_file(None)}
    missing = [f"node {c} (update ComfyUI and its node packs -- seriesmith's, h3pipe's -- and restart it)"
               for c in SEEDVR2_NODES if c not in object_info]
    unets = J.choices_in(object_info, "UNETLoader", "unet_name") or []
    models = [m for m in unets if "seedvr2" in m.lower()]
    vaes = J.choices_in(object_info, "VAELoader", "vae_name") or []
    if SEEDVR2_VAE not in vaes:
        missing.append(f"{SEEDVR2_VAE} in models/vae/")
    want = seedvr2_file(want)
    if want not in models:
        missing.append(f"{want} in models/diffusion_models/")
    default = seedvr2_file(None) if seedvr2_file(None) in models else (models or [seedvr2_file(None)])[0]
    return {"status": "not_ready" if missing else "ready", "missing": missing,
            "models": models, "default": default}


# Steppe 2.0's video upscalers (docs/STEPPE_UPSCALE.md): TensorForger's ComfyUI-Steppe and
# a model per VAE, each 2x a pass with no sampler. H3's take its kept latent (or its frames
# encoded by H3's video VAE); Wan 2.1's (Wan 2.2 14B's VAE) its frames encoded by that VAE.
# Their loader lists them whether downloaded or not and fetches a missing one from Hugging
# Face as the job runs: the Features window downloads them first. The sha256s are the repos'
# (checked 2026-12-21). H3's weights are under the MiniMax H3 Community licence; Wan's MIT.
STEPPE_HF = "https://huggingface.co/TensorForger/"
STEPPE_VIDEO = {
    "h3": {"repo": "Steppe-H3-Video",
           "fast": "steppe_h3_video_259M_4step.safetensors",
           "base": "steppe_h3_video_259M_base.safetensors",
           "sha256": {"steppe_h3_video_259M_4step.safetensors":
                      "1cf8f2460b16106a50d7d87d0640bc1f5e0c6a74612ce6e9a2f11dada689d31c",
                      "steppe_h3_video_259M_base.safetensors":
                      "5c2901bfaab76f02b6832e45e0abbc2ef68d76b48ebc28d829525e80042366df"}},
    "wan": {"repo": "Steppe-Wan2.1", "vae": "wan_2.1_vae.safetensors",
            "fast": "steppe_wan_2_1_200M_1step.safetensors",
            "base": "steppe_wan_2_1_200M_base.safetensors",
            "sha256": {"steppe_wan_2_1_200M_1step.safetensors":
                       "ee61db8a6b754d690bdbd0deac31633beb1e0b2c46e14779133ba5f9230c0ce0",
                       "steppe_wan_2_1_200M_base.safetensors":
                       "85503d7004174431d40aa57ebeb3bfeb4501cbb5449800905c412fd73159f55e"}},
}
STEPPE_DEFAULT = "fast"
STEPPE_NODES = ("SeriesmithLoadTakeVideo", "SeriesmithLoadTakeLatent", "LTXVSeparateAVLatent", "SteppeLoadUpscaler", "SteppeUpscaleLatent", "VAELoader",
                "VAEEncode", "VAEDecodeTiled", "ImageScale", "SeriesmithFinishUpscale",
                "SeriesmithSaveUpscale")


def steppe_url(family: str, name: str) -> str:
    """Where Steppe's video upscaler `name` (of `family`) is downloaded from."""
    return f"{STEPPE_HF}{STEPPE_VIDEO[family]['repo']}/resolve/main/{name}"


def steppe_family(target: "TG.Target") -> str | None:
    """Which of Steppe's video upscalers takes this target's latents: "h3" (its video VAE is
    H3's), "wan" (its workflow loads Wan 2.1's VAE: Wan 2.2 14B), None (neither)."""
    want = (TG.wanted_files(target, "final").get("video_vae") or "").lower()
    if "h3" in want and "video" in want:
        return "h3"
    vae = STEPPE_VIDEO["wan"]["vae"]
    if vae in str(target.spec):
        return "wan"
    try:
        with open(os.path.join(target.folder, "workflow.json"), encoding="utf-8") as f:
            return "wan" if vae in f.read() else None
    except OSError:
        return None


def steppe_file(family: str, name: str | None) -> str:
    """A Steppe video upscaler: "fast" / "base" (STEPPE_VIDEO), or a file name as it is."""
    name = name or STEPPE_DEFAULT
    return STEPPE_VIDEO[family].get(name, name) if name in STEPPE_CHOICES else name


def steppe_readiness(object_info: dict | None) -> dict:
    """Whether this ComfyUI can run the Steppe method: its node pack and our nodes (its
    models aren't asked: its loader lists them whether there or not). {"status",
    "missing", "default", "families": {h3, wan: {fast, base}}}."""
    fams = {k: {c: v[c] for c in STEPPE_CHOICES} for k, v in STEPPE_VIDEO.items()}
    if object_info is None:
        return {"status": "unknown", "missing": [], "default": STEPPE_DEFAULT, "families": fams}
    missing = []
    if "SteppeUpscaleLatent" not in object_info:
        missing.append("Steppe 2.0's node pack (Features, Upscaling: Steppe 2.0 video), then "
                       "restart ComfyUI")
    missing += [f"node {c} (update ComfyUI and seriesmith's node pack, and restart it)"
                for c in STEPPE_NODES if c not in object_info and not c.startswith("Steppe")]
    return {"status": "not_ready" if missing else "ready", "missing": missing,
            "default": STEPPE_DEFAULT, "families": fams}


# The LTX-2.5 detail pass (docs/LTX_UPSCALE.md): the take's frames as the guide of
# one of Lightricks' detail IC-LoRAs, sampled at the new size in overlapping tiles
# that share one canvas (ComfyUI-LTXVideo's Tiled Fusion). The base files are the
# ltx2 target's (the int8 ones it ships with, or the bf16 ones), whichever is there.
LTX_LORAS = {"refine": "ltx-2.5-22b-ic-lora-refine-details-1.0.safetensors",
             "restore": "ltx-2.5-22b-ic-lora-restore-1.0.safetensors"}
LTX_LORA_DEFAULT = "refine"
LTX_DOWNLOADS = {
    "ltx-2.5-22b-ic-lora-refine-details-1.0.safetensors": ("loras", "https://huggingface.co/Lightricks/LTX-2.5-22b-IC-LoRA-Refine-Details/resolve/main/ltx-2.5-22b-ic-lora-refine-details-1.0.safetensors"),
    "ltx-2.5-22b-ic-lora-restore-1.0.safetensors": ("loras", "https://huggingface.co/Lightricks/LTX-2.5-22b-IC-LoRA-Restore/resolve/main/ltx-2.5-22b-ic-lora-restore-1.0.safetensors"),
}
LTX_SOURCE = "ComfyUI-LTXVideo example_workflows/2.5/LTX-2.5_V2V_TiledFusion_Upscale.json (properties.models)"
LTX_UNETS = ("ltx-2.5-22b-distilled-transformer-comfy-int8-convrot.safetensors",
             "ltx-2.5-22b-distilled-transformer-bf16.safetensors")
LTX_TEXT = ("gemma4-12b-with-proj-ltx-2.5-comfy-int8-convrot.safetensors",
            "gemma4-12b-with-proj-ltx-2.5-bf16.safetensors")
LTX_VAE = "ltx-2.5-video-vae-bf16.safetensors"
LTX_NODES = ("SeriesmithLoadTakeVideo", "UNETLoader", "LTXICLoRALoaderModelOnly", "CLIPLoader",
             "CLIPTextEncode", "VAELoader", "LTXVConditioning", "ImageScale", "EmptyLTXVLatentVideo",
             "LTXAddVideoICLoRAGuide", "KSamplerSelect", "ManualSigmas", "LTXVTiledFusionSampler",
             "VAEDecodeTiled", "ImageFromBatch", "SeriesmithFinishUpscale", "SeriesmithSaveUpscale")
# the example's 8 distilled steps, and its advice: the look, never a named thing
# (a named thing can stamp into every tile)
LTX_SIGMAS = "1.0, 0.99375, 0.9875, 0.98125, 0.975, 0.909375, 0.725, 0.421875, 0.0"
LTX_PROMPT = ("Cinematic live-action film footage, crisp natural fine detail and texture, "
              "clean sharp focus, subtle film grain, faithful original lighting, palette and grade.")
LTX_GRID = 32
LTX_TILE_EDGE, LTX_TILE_SLACK = 1280, 200      # the HD tile: tiled_fusion_sizes.py
LTX_WINDOW, LTX_WINDOW_MAX = 97, 121


def ltx_lora_file(name: str | None) -> str:
    """An LTX detail LoRA: "refine" / "restore", or a file name as it is."""
    name = name or LTX_LORA_DEFAULT
    return LTX_LORAS.get(name, name)


def ltx_frames(n: int) -> int:
    """The frames LTX samples for n: the next 8k+1."""
    return ((max(1, int(n)) - 1 + 7) // 8) * 8 + 1


def ltx_tiling(width: int, height: int, frames: int) -> dict:
    """The tile and temporal window for a w x h take of `frames` (8k+1), by the
    rules of ComfyUI-LTXVideo's tiled_fusion_sizes.py (2026-11-12): the HD tile, the
    take's shape at a 1280 long edge on the 32 grid (its own size when within 200
    px of that), overlap 0.5; the window 97 frames, or the clip itself up to 121."""
    s = LTX_TILE_EDGE / max(width, height)
    tw, th = width * s, height * s
    if abs(width - tw) <= LTX_TILE_SLACK and abs(height - th) <= LTX_TILE_SLACK:
        tw, th = float(width), float(height)

    def snap(v: float) -> int:
        return max(LTX_GRID, int(math.floor(max(float(LTX_GRID), v) / LTX_GRID + 0.5) * LTX_GRID))
    n = ltx_frames(frames)
    window = n if n <= LTX_WINDOW_MAX else LTX_WINDOW
    return {"tile_width": snap(tw), "tile_height": snap(th), "overlap": 0.5, "frames": n,
            "window": window}


def ltx_files(object_info: dict | None) -> dict:
    """The base files this ComfyUI has for the detail pass: {"unet", "text", "vae"}
    (None for one it hasn't)."""
    unets = J.choices_in(object_info, "UNETLoader", "unet_name") or []
    texts = J.choices_in(object_info, "CLIPLoader", "clip_name") or []
    vaes = J.choices_in(object_info, "VAELoader", "vae_name") or []
    return {"unet": next((f for f in LTX_UNETS if f in unets), None),
            "text": next((f for f in LTX_TEXT if f in texts), None),
            "vae": LTX_VAE if LTX_VAE in vaes else None}


def ltx_readiness(object_info: dict | None, want: str | None = None) -> dict:
    """Whether this ComfyUI can run the LTX-2.5 detail pass (ComfyUI-LTXVideo's
    Tiled Fusion nodes, the ltx2 target's base files, the LoRA, our finish).
    {"status", "missing", "loras", "default"}."""
    if object_info is None:
        return {"status": "unknown", "missing": [], "loras": [], "default": LTX_LORA_DEFAULT}
    missing = [f"node {c} (install or update ComfyUI-LTXVideo, and seriesmith's node pack, "
               f"and restart ComfyUI)" for c in LTX_NODES if c not in object_info]
    files = ltx_files(object_info)
    if not files["unet"]:
        missing.append(f"{LTX_UNETS[0]} in models/diffusion_models/")
    if not files["text"]:
        missing.append(f"{LTX_TEXT[0]} in models/text_encoders/")
    if not files["vae"]:
        missing.append(f"{LTX_VAE} in models/vae/")
    have = J.choices_in(object_info, "LTXICLoRALoaderModelOnly", "lora_name") or []
    loras = [k for k, f in LTX_LORAS.items() if f in have]
    want = ltx_lora_file(want)
    if want not in have:
        missing.append(f"{want} in models/loras/")
    return {"status": "not_ready" if missing else "ready", "missing": missing,
            "loras": loras, "default": LTX_LORA_DEFAULT}


# where the Features installer gets the pixel models (ai-forever's copies of
# xinntao's Real-ESRGAN weights, checked 2026-10-18), into models/upscale_models/
PIXEL_DOWNLOADS = {
    "RealESRGAN_x2.pth": "https://huggingface.co/ai-forever/Real-ESRGAN/resolve/main/RealESRGAN_x2.pth",
    "RealESRGAN_x4.pth": "https://huggingface.co/ai-forever/Real-ESRGAN/resolve/main/RealESRGAN_x4.pth",
}

# 4x-UltraSharp (ESRGAN, 4x), the safetensors copy in its author's own repo (Kim2091/UltraSharp,
# the one Comfy's model hub links; checked 2026-12-20), into models/upscale_models/; CC BY-NC-SA
# 4.0, non-commercial. Its sha256 from the repo's LFS record: the installer keeps only that file.
ULTRASHARP = "4x-UltraSharp.safetensors"
ULTRASHARP_URL = "https://huggingface.co/Kim2091/UltraSharp/resolve/main/4x-UltraSharp.safetensors"
ULTRASHARP_SHA256 = "36a340b5509b699d2c06cb445ddc1d3d39199ac734d889ed6d7915f60e05bcbc"


# NVIDIA RTX Video Super Resolution (Comfy-Org's Nvidia_RTX_Nodes_ComfyUI pack,
# on the nvidia-vfx wheel; RTX cards only): fast, no model file, so it is offered
# beside the upscale models by name. "rtx_vsr" runs it at ULTRA; "rtx_vsr:<level>"
# names another of its quality levels (HIGHBITRATE_ULTRA: tuned for clean
# sources rather than streamed ones; DEBLUR_ / DENOISE_ levels restore at the
# input's size, for a post). Its output is a multiple of 8 each way.
VSR = "rtx_vsr"
VSR_NODE = "RTXVideoSuperResolution"
VSR_OFFERED = (VSR, VSR + ":HIGHBITRATE_ULTRA")
VSR_STEP = "SeriesmithRTXUpscale"         # VSR_NODE run a window of frames at a time
VSR_CHUNK = 32                           # frames a window
VSR_NODES = ("SeriesmithLoadTakeVideo", VSR_NODE, VSR_STEP, "SeriesmithSaveUpscale")
VSR_PACK = ("install Comfy-Org's Nvidia RTX Nodes pack (ComfyUI Manager: search \"RTX\"; "
            "an NVIDIA RTX card and its nvidia-vfx wheel)")


def is_vsr(model: str | None) -> bool:
    """A pixel model that is RTX Video Super Resolution, not a file."""
    return model == VSR or str(model or "").startswith(VSR + ":")


def vsr_quality(model: str) -> str:
    return model.split(":", 1)[1] if ":" in model else "ULTRA"


def pixel_nodes(g: dict, model_id: str, step_id: str, images: list, model: str,
                width: int, height: int, precision: str, finish: dict, chunk: int = 4,
                compact: bool = False) -> list:
    """A pixel model's step on `images` to width x height, finished against them
    (`finish`: SeriesmithPixelUpscale's finish inputs); returns the link to the
    result. An upscale model is loaded as `model_id` and run as `step_id`; RTX
    VSR runs as `step_id` (SeriesmithRTXUpscale: Comfy-Org's node a window of
    VSR_CHUNK frames at a time, each to the size rounded up to 8, lanczos to the
    exact size when that differs, and our finish), its frames kept 8-bit when
    `compact` (only for the saver: a long take at 4K, measured 2026-11-02)."""
    if not is_vsr(model):
        g[model_id] = {"class_type": "UpscaleModelLoader", "inputs": {"model_name": model}}
        g[step_id] = {"class_type": "SeriesmithPixelUpscale", "inputs": {
            "images": images, "upscale_model": [model_id, 0], "width": width, "height": height,
            "chunk": chunk, "precision": precision, **finish}}
        return [step_id, 0]
    g[step_id] = {"class_type": VSR_STEP, "inputs": {
        "images": images, "width": int(width), "height": int(height),
        "quality": vsr_quality(model), "strength": 1.0, "chunk": VSR_CHUNK,
        "compact": bool(compact), **finish}}
    return [step_id, 0]


def pixel_models(object_info: dict | None) -> list[str] | None:
    """The upscale models this ComfyUI lists (models/upscale_models), then RTX
    VSR's levels when it has that node; None without object_info."""
    if not object_info:
        return None
    files = J.choices_in(object_info, "UpscaleModelLoader", "model_name")
    if VSR_NODE not in object_info:
        return files
    return [*(files or []), *VSR_OFFERED]


def default_pixel_model(models: list[str] | None) -> str:
    """RealESRGAN_x2 when installed (exactly 2x, gentle on grain), else the
    first 2x model, else the first one."""
    models = models or []
    if DEFAULT_PIXEL_MODEL in models:
        return DEFAULT_PIXEL_MODEL
    two = [m for m in models if "x2" in m.lower() or m.lower().startswith("2x")]
    return (two or models or [DEFAULT_PIXEL_MODEL])[0]


def pixel_readiness(object_info: dict | None, want: str | None = None) -> dict:
    """Whether this ComfyUI can run the pixel method: its nodes, and an upscale
    model (`want`, if named). {"status", "missing", "models", "default"}."""
    if object_info is None:
        return {"status": "unknown", "missing": [], "models": [], "default": DEFAULT_PIXEL_MODEL}
    models = pixel_models(object_info) or []
    if is_vsr(want):
        missing = [f"node {c}: {VSR_PACK}" if c == VSR_NODE else
                   f"node {c} (update ComfyUI and its node packs -- seriesmith's, h3pipe's -- and restart it)"
                   for c in VSR_NODES if c not in object_info]
        levels = J.choices_in(object_info, VSR_NODE, "quality")
        if levels and vsr_quality(want) not in levels:
            missing.append(f"RTX VSR quality {vsr_quality(want)}: it's {', '.join(levels)}")
        return {"status": "not_ready" if missing else "ready", "missing": missing,
                "models": models, "default": default_pixel_model(models)}
    missing = [f"node {c} (update ComfyUI and its node packs -- seriesmith's, h3pipe's -- and restart it)"
               for c in PIXEL_NODES if c not in object_info]
    if not models:
        missing.append("an upscale model in models/upscale_models/ (RealESRGAN_x2.pth, say)")
    elif want and want not in models:
        missing.append(f"{want} in models/upscale_models/ (it has {', '.join(models)})")
    return {"status": "not_ready" if missing else "ready", "missing": missing,
            "models": models, "default": default_pixel_model(models)}


def has_upscaler(u: dict, object_info: dict) -> bool:
    """Whether this ComfyUI has a resample upscaler's nodes."""
    return u["class_type"] in object_info and (
        not u.get("model") or u["model"]["class_type"] in object_info)


def upscaler_for(spec: dict, object_info: dict | None, asked: str | None = None) -> dict | None:
    """The `upscaler` a re-sample uses on this ComfyUI: the target's (ComfyUI's
    own nodes, for H3), else its `fallback` (a node pack) when that's there or
    asked for. None: asked for, or needing, nodes this ComfyUI doesn't have. A
    target with no fallback always answers its own (its nodes reported as missing)."""
    u = spec["upscaler"]
    pack = u.get("fallback")
    if not pack:
        return u
    if object_info is None:
        return pack if asked == PACK else u
    if asked == PACK:
        return pack if has_upscaler(pack, object_info) else None
    if has_upscaler(u, object_info):
        return u
    return pack if has_upscaler(pack, object_info) else None


def upscaler_missing(spec: dict, asked: str | None = None) -> str:
    """What to do about a re-sample with no upscaler here."""
    u = spec["upscaler"]
    pack = (u.get("fallback") or {}).get("pack", "the node pack")
    if asked == PACK:
        return f"this upscale asks for {pack}: install it, or leave out the upscaler setting"
    return (f"this ComfyUI has no {u['class_type']}: update ComfyUI to {u.get('comfyui', 'the latest')} "
            f"or later, or install {pack}")


def windows_for(spec: dict, object_info: dict | None, asked: str | None = None) -> dict | None:
    """The `windows` a long re-sample uses on this ComfyUI, as upscaler_for."""
    w = spec.get("windows") or {}
    pack = w.get("fallback")
    if not pack:
        return w if object_info is None or w.get("class_type") in object_info else None
    if object_info is None:
        return pack if asked == PACK else w
    if asked == PACK:
        return pack if pack["class_type"] in object_info else None
    if w["class_type"] in object_info:
        return w
    return pack if pack["class_type"] in object_info else None


def node_choices(spec: dict, object_info: dict | None) -> dict:
    """What the Upscale dialog can offer for a re-sample here: `upscalers` and
    `windowings`, each [{"id": "" (ComfyUI's own) or "pack", "label"}], listed
    only when there's a choice to make: both sets of nodes on this ComfyUI."""
    out = {"upscalers": [], "windowings": []}
    if not object_info or spec.get("mode", RESAMPLE) != RESAMPLE:
        return out
    u, w = spec.get("upscaler") or {}, spec.get("windows") or {}
    pack = u.get("fallback")
    if pack and has_upscaler(u, object_info) and has_upscaler(pack, object_info):
        req = ((object_info[pack["class_type"]].get("input") or {}).get("required") or {})
        label = "LBH-123-AI's pack" if "enable_temporal_chunking" in req else "LBH-123-AI's Plus"
        out["upscalers"] = [{"id": "", "label": "ComfyUI's own"}, {"id": PACK, "label": label}]
    pack = w.get("fallback")
    if pack and w["class_type"] in object_info and pack["class_type"] in object_info:
        out["windowings"] = [{"id": "", "label": "ComfyUI's own"},
                             {"id": PACK, "label": pack.get("pack", "the node pack")}]
    return out


def choose_nodes(jobs: list["UpscaleJob"], object_info: dict | None) -> None:
    """Which nodes each job's graph uses on this ComfyUI: ComfyUI's own, else
    the target's fallback pack (or the pack, asked for). Unknown (no answer from
    ComfyUI): what was asked. not_ready does this first, so a job's nodes are
    settled before its graph is built."""
    for j in jobs:
        if j.method != "latent" or j.spec.get("mode", RESAMPLE) != RESAMPLE:
            continue
        u, w = j.spec.get("upscaler") or {}, j.spec.get("windows") or {}
        if u.get("fallback"):
            j.upscaler_pack = upscaler_for(j.spec, object_info, j.upscaler_asked) is u["fallback"]
        if w.get("fallback"):
            j.windowing_pack = windows_for(j.spec, object_info, j.windowing_asked) is w["fallback"]


def choose_vae(jobs: list["UpscaleJob"], object_info: dict | None) -> None:
    """The video VAE each latent upscale loads on a target whose `video_vae` ranks its
    files (`prefer`: H3's): the one a render of the show would load now (the target's
    order, the show's own model_families first), not the one its take or the workflow
    names. Unknown (no answer from ComfyUI): as it was."""
    families: dict = {}
    for j in jobs:
        spec = j.target.models.get("video_vae") if j.method in ("latent", "steppe") else None
        if not spec or not spec.get("prefer"):
            continue
        have = J.choices_in(object_info, spec["class_type"], spec["field"], strict=True)
        if not have:
            continue
        if j.root not in families:
            families[j.root] = J.own_families(j.root)
        want = TG.wanted_files(j.target, "final").get("video_vae") or ""
        r = TG.resolve_file(j.target, "video_vae", want, have, extra=families[j.root])
        j.video_vae = r["using"] if r else ""


def upscale_readiness(target: "TG.Target", object_info: dict | None,
                      upscaler: str | None = None) -> dict | None:
    """Whether the running ComfyUI can upscale this target's takes (None: the
    target can't upscale at all). {"status": "ready" | "not_ready" | "unknown",
    "missing": [sentences]}. Separate from render readiness: a render never
    needs any of it. A `resample` upscaler with a `fallback` is ready with either
    (asked: `upscaler` "pack", the fallback alone); a `second_stage` target's
    upsampler and its model file are its render's own, so render readiness
    already covers them."""
    spec = upscale_spec(target)
    if spec is None:
        return None
    if object_info is None:
        return {"status": "unknown", "missing": []}
    need = list(UPSCALE_NODES)
    enc = (spec.get("encode_audio") or AUDIO_ENCODE)["class_type"]
    if enc not in need:
        need.append(enc)
    if spec.get("mode", RESAMPLE) == SECOND_STAGE:
        need.append(spec["upsampler"]["class_type"])
    if spec.get("mode", RESAMPLE) == PIXEL_REFINE:
        # Wan: no latent, no audio; the pixel model's pieces instead
        need = ["SeriesmithLoadTakeVideo", "SeriesmithPixelUpscale", "UpscaleModelLoader", "VAEEncode",
                "SeriesmithSaveUpscale"]
        if spec.get("reference"):
            need += ["ImageScale", "LatentConcat"]
    resample = spec.get("mode", RESAMPLE) == RESAMPLE
    u = upscaler_for(spec, object_info, upscaler) if resample else None
    if resample and u is not None and u.get("model"):
        # a model-loading upscaler (ComfyUI's own: H3's, LTX's latent upsampler)
        need += [u["class_type"], u["model"]["class_type"]]
        if spec.get("trim"):
            need.append("LatentCut")
        if spec.get("sampler_tail") == "advanced":
            need.append("KSamplerAdvanced")
    missing = [f"node {c} (update ComfyUI and its node packs -- seriesmith's, h3pipe's -- and restart it)"
               for c in need if c not in object_info]
    if resample and u is None:
        missing.append(upscaler_missing(spec, upscaler))
    elif resample:
        m = u.get("model") or {}
        ct = m.get("class_type") or u["class_type"]
        want = (m.get("inputs") or u.get("inputs") or {}).get("model_name")
        choices = J.choices_in(object_info, ct, "model_name")
        if ct not in object_info:
            if not u.get("model"):
                missing.append(f"node {ct}: install the node pack it comes from")
        elif want and choices is not None and want not in choices:
            missing.append(f"{want} in models/latent_upscale_models/")
    return {"status": "not_ready" if missing else "ready", "missing": missing}


# ---------------------------------------------------------------------------
# The master recipe (Phase 13e): series.json `upscale.master`
# ---------------------------------------------------------------------------
#
# "upscale": {"master": {
#     "deliver": "4k", "fit": "crop", "quality": "master", "encoder": "auto",
#     "finish": {"frequency_split": true, "keep_soft": 0, "grain": 0},
#     "targets": {"minimax_h3_*": {"method": "latent", "then": "RealESRGAN_x2.pth"},
#                 "wan22_*": {"method": "seedvr2"},
#                 "*": {"method": "pixel"}}}}
#
# and per shot, overrides.json's top-level "upscale": {"sh020": {"detail": 1}}
# (merged over its target's section). A target key is an id or a glob; the
# exact id wins, then the longest matching glob. The fields, and what's wrong with a
# recipe, are core/recipes.py's (the script-writing skill's copy of the build checks them).


def master_recipe(root: str) -> dict | None:
    """The series config's `upscale.master` (None: it has none)."""
    m = ((J.series_config(root) or {}).get("upscale") or {}).get("master")
    return m if isinstance(m, dict) else None


def recipe_section(recipe: dict, target_id: str) -> tuple[str | None, dict]:
    """(the key that matched, its section) of `recipe.targets` for a target:
    the exact id, else the longest matching glob; (None, {}) when none."""
    import fnmatch
    targets = recipe.get("targets") or {}
    if isinstance(targets.get(target_id), dict):
        return target_id, targets[target_id]
    hits = [k for k, v in targets.items()
            if isinstance(v, dict) and k != target_id and fnmatch.fnmatchcase(target_id, k)]
    if not hits:
        return None, {}
    best = max(hits, key=lambda k: (len(k.replace("*", "")), len(k)))
    return best, targets[best]


def shot_recipes(root: str) -> dict:
    """overrides.json's per-shot upscale recipes: {shot: {field: value}}."""
    data = T.load_overrides(root).get("upscale")
    return {k: v for k, v in data.items() if isinstance(v, dict)} if isinstance(data, dict) else {}


def set_shot_recipe(root: str, shot: str, fields: dict | None) -> dict:
    """Set (a dict of RECIPE_FIELDS) or clear (None / {}) one shot's upscale
    recipe in overrides.json. Returns what the shot has now."""
    bad = sorted(set(fields or {}) - set(RECIPE_FIELDS))
    if bad:
        raise UpscaleError(f"not a per-shot upscale field: {', '.join(bad)}")
    data = T.load_overrides(root)
    ups = data.get("upscale") if isinstance(data.get("upscale"), dict) else {}
    if fields:
        ups[shot] = dict(fields)
    else:
        ups.pop(shot, None)
    if ups:
        data["upscale"] = ups
    else:
        data.pop("upscale", None)
    T.save_overrides(root, data)
    return ups.get(shot) or {}


def recipe_for(root: str, take: T.Take, recipe: dict | None = None,
               shots: dict | None = None) -> dict:
    """The plan_upscale keyword arguments the master recipe gives a take: its
    target's section, the shot's override over it, the finish and the master's
    size and encoding. UpscaleError when the series has no recipe, or none for
    this take's target."""
    recipe = master_recipe(root) if recipe is None else recipe
    if not recipe:
        raise UpscaleError("the series config has no upscale.master recipe")
    target_id = (take.sidecar or {}).get("target") or T.DEFAULT_TARGET
    key, section = recipe_section(recipe, target_id)
    if key is None:
        raise UpscaleError(f"upscale.master has no section for {target_id} (add it, or \"*\")")
    fields = {**(recipe.get("finish") or {}), **section,
              **((shot_recipes(root) if shots is None else shots).get(take.shot) or {})}
    return recipe_kwargs(fields, recipe)


def recipe_kwargs(fields: dict, recipe: dict | None = None) -> dict:
    """RECIPE_FIELDS (and the master's RECIPE_GLOBAL) as plan_upscale's kwargs."""
    g = recipe or {}
    kw = {k: fields[k] for k in ("method", "through", "scale", "detail", "start_step", "pixel_model",
                                 "seedvr2_model", "ltx_lora", "steppe_model", "then_scale", "precision",
                                 "frequency_split", "keep_soft", "grain", "window",
                                 "upscaler", "windowing")
          if k in fields}
    if fields.get("vae"):
        kw["route"] = "vae"
    then = fields.get("then")
    if then == "seedvr2":
        kw["then_method"] = "seedvr2"
    elif then:
        kw["then_model"] = then
    for k in ("deliver", "fit", "encoder", "quality"):
        if g.get(k) is not None:
            kw[k] = g[k]
    return kw


def recipe_from_request(body: dict) -> dict:
    """The upscale request's choices (POST /seriesmith/upscale's fields) as a
    per-shot recipe (RECIPE_FIELDS): what the dialog saves for one shot."""
    out = {}
    for k in ("method", "through", "scale", "detail", "start_step", "pixel_model", "seedvr2_model",
              "ltx_lora", "steppe_model", "then_scale", "precision", "frequency_split", "keep_soft",
              "grain", "window",
              "upscaler", "windowing"):
        if body.get(k) is not None:
            out[k] = body[k]
    if body.get("vae"):
        out["vae"] = True
    if body.get("then_method") == "seedvr2":
        out["then"] = "seedvr2"
    elif body.get("then_pixel_model"):
        out["then"] = body["then_pixel_model"]
    return out


def describe_recipe(fields: dict, recipe: dict | None = None) -> str:
    """A recipe section in words, for the dialog and the master's report."""
    m = fields.get("method") or "latent"
    if m == "latent":
        sc = fields.get('scale', 2)
        s = ("re-sample at the smallest scale that covers the size" if sc == AUTO
             else f"re-sample {sc:g}x")
        if fields.get("through"):
            s += f" through {fields['through']}"
        if fields.get("detail"):
            s += f" (detail {fields['detail']})"
        then = fields.get("then")
        if then:
            s += f", then {'SeedVR2 ' + str(fields.get('seedvr2_model') or SEEDVR2_DEFAULT) if then == 'seedvr2' else then}"
    elif m == "seedvr2":
        s = f"SeedVR2 {fields.get('seedvr2_model') or SEEDVR2_DEFAULT}"
    elif m == "ltx":
        s = f"LTX-2.5 detail pass ({fields.get('ltx_lora') or LTX_LORA_DEFAULT})"
    elif m == "steppe":
        s = f"Steppe {fields.get('steppe_model') or STEPPE_DEFAULT} {fields.get('scale', 2):g}x"
    else:
        s = f"pixel {fields.get('pixel_model') or DEFAULT_PIXEL_MODEL}"
    g = recipe or {}
    if g.get("deliver"):
        s += f" → {g['deliver']} ({g.get('fit') or 'crop'})"
    return s


def plan_upscale(root: str, take: T.Take, *, encoder: str = "auto", precision: str = "fp16",
                 frequency_split: bool = True, keep_soft: float = 0.0, grain: float = 0.0,
                 deliver=None, fit: str = "crop", respect_keep: bool = False,
                 quality: str = "review", window: float | None = None,
                 upscaler: str | None = None, windowing: str | None = None, **kw) -> UpscaleJob:
    """_plan (below), with how the result is encoded (`encoder`) and the upscale
    model run (`precision`), both checked, and sized to `deliver` (see
    deliver_to). A `scale` of "auto" is worked out here, per take (auto_scale)."""
    if kw.get("scale") == AUTO:
        try:
            kw["scale"] = resolve_auto_scale(root, take, deliver, fit or "crop", kw)
        except UpscaleError as e:
            job = _plan(root, take, **{**kw, "scale": None})
            job.action, job.why = "error", str(e)
            return job
    job = _plan(root, take, **kw)
    if respect_keep and job.action == "upscale" and kept(take):
        job.action, job.why = "skip", "kept (its upscale is marked Keep)"
    if job.action != "error" and (deliver not in (None, "") or fit != "crop"):
        try:
            deliver_to(job, parse_deliver(deliver), fit or "crop")
        except UpscaleError as e:
            job.action, job.why = "error", str(e)
    job.encoder, job.precision = encoder or "auto", precision or "fp16"
    job.frequency_split = bool(frequency_split)
    job.keep_soft, job.grain = float(keep_soft or 0), float(grain or 0)
    if job.action != "error" and not 0 <= job.keep_soft <= 1:
        job.action, job.why = "error", f"keep_soft {keep_soft}: it's 0 to 1"
    if job.action != "error" and not 0 <= job.grain <= 0.2:
        job.action, job.why = "error", f"grain {grain}: it's 0 to 0.2"
    if job.action != "error" and job.encoder not in ENCODERS:
        job.action, job.why = "error", f"encoder {encoder!r}: it's {', '.join(ENCODERS)}"
    if job.action != "error" and job.precision not in PRECISIONS:
        job.action, job.why = "error", f"precision {precision!r}: it's fp16 or fp32"
    job.quality = quality or "review"
    if job.action != "error" and job.quality not in QUALITIES:
        job.action, job.why = "error", f"quality {quality!r}: it's review or master"
    if job.method == "latent" and job.action != "error":
        problems = check_fields({"upscaler": upscaler, "windowing": windowing,
                                 **({} if window is None else {"window": window})})
        if problems:
            job.action, job.why = "error", problems[0]
        else:
            # asking only means something to a target with a pack to fall back on
            job.upscaler_asked = upscaler if (job.spec.get("upscaler") or {}).get("fallback") else None
            job.windowing_asked = windowing if (job.spec.get("windows") or {}).get("fallback") else None
            job.upscaler_pack = job.upscaler_asked == PACK
            job.windowing_pack = job.windowing_asked == PACK
            set_window(job, window)
            if not job.through_doc:
                set_continuity(job)
                set_chain(job)
    return job


def continuity_source(take: T.Take, root: str) -> "tuple[T.Take, str] | None":
    """The take a continuity shot's first keyframe was cut from, when it was
    that take's LAST frame and of the same pass, and the staged name of the
    keyframe the take rendered with: (source take, input name), else None.
    A take cut as its render started says so (`continuity`). Otherwise its sidecar
    names its first keyframe's sha1 (`refs`, role first), and the keyframe candidate
    with that picture says where it was cut from (refs.keyframe_from_take: source
    shot, take, pass, frame)."""
    sc = take.sidecar or {}
    first = T.recorded_inputs(sc, root).get("first")
    ref = next((r for r in sc.get("refs") or [] if r.get("role") == "first"), None)
    sha = (ref or {}).get("sha1")
    if not first or not sha:
        return None
    cut = sc.get("continuity") or {}
    if cut.get("shot") and cut.get("take") is not None and (cut.get("pass") or take.pass_) == take.pass_:
        try:
            return T.get_take(root, take.pass_, cut["shot"], int(cut["take"])), first
        except Exception:
            return None
    from seriesmith import refs as R
    try:
        kref = R.keyframe_ref(root, take.shot, "first")
        cands = R.list_takes(kref, None)
    except Exception:
        return None
    for k in cands:
        ks = k.sidecar or {}
        if ks.get("source") != "frame" or not os.path.isfile(k.paths.image):
            continue
        if T.file_sha1(k.paths.image) != sha:
            continue
        n, i = ks.get("source_frames"), ks.get("source_frame")
        if ks.get("source_pass") != take.pass_ or n is None or i is None or int(i) != int(n) - 1:
            return None                     # not the previous take's last frame
        try:
            src = T.get_take(root, ks["source_pass"], ks["source_shot"], int(ks["source_take"]))
        except Exception:
            return None
        return src, first
    return None


def set_continuity(job: UpscaleJob) -> None:
    """A continuity shot's upscale starts from the previous shot's upscaled
    last frame instead of the low-res keyframe its take rendered from. The two
    upscales then meet on one picture: re-sampling each clip from the same
    low-res frame made two different 2x pictures of it, a colour jump at a cut
    that should be seamless. The frame is read when the upscale runs
    (H3LoadTakeFrame), so the previous shot's upscale only has to be queued
    first; without it the keyframe is used, as before."""
    if job.spec.get("mode", RESAMPLE) != RESAMPLE:
        return
    found = continuity_source(job.take, job.root)
    if not found:
        return
    job.first_from, job.first_fallback = found
    src = job.first_from
    have = os.path.isfile(src.paths.up_last)
    job.notes.append(f"starts from {src.shot} t{src.take:02d}'s upscaled last frame"
                     + ("" if have else " (once that upscale has run; the low-res keyframe "
                                        "if it hasn't when this one runs)"))


def chain_source(take: T.Take, root: str) -> "T.Take | None":
    """The take a `continuous: latent` take held the tail of (its sidecar's
    `hold` and `continued_from`), else None."""
    sc = take.sidecar or {}
    cf = sc.get("continued_from") or {}
    if not sc.get("hold") or not cf.get("shot") or cf.get("take") is None:
        return None
    return T.get_take(root, cf.get("pass") or take.pass_, cf["shot"], int(cf["take"]))


def holds_next(take: T.Take, root: str) -> str | None:
    """The shot after this take's in its pass's cut when that shot is
    `continuous: latent` (its built entry's `hold`), else None."""
    from seriesmith import edit as E
    try:
        nxt = E.cut_neighbour(root, take.pass_, take.shot, 1)
        if nxt is None:
            return None
        doc, i = J.find_shot(root, take.pass_, nxt.shot)
    except (KeyError, FileNotFoundError, ValueError):
        return None
    return nxt.shot if doc["shots"][i].get("hold") else None


def set_chain(job: UpscaleJob) -> None:
    """continuous: latent, upscaled. A take whose render held the previous
    take's tail re-samples with its head held on that take's upscaled latent
    (`held_from`), read when it runs, so the two upscales meet on one picture;
    re-sampling each on its own drew the join twice. And an upscale whose next
    shot in the cut does that keeps its re-sampled latent (`keep_latent`)."""
    if job.spec.get("mode", RESAMPLE) != RESAMPLE:
        return
    nxt = holds_next(job.take, job.root)
    if nxt:
        job.keep_latent = True
        job.notes.append(f"keeps its latent: {nxt} holds its tail")
    if not (job.take.sidecar or {}).get("hold"):
        return
    src = chain_source(job.take, job.root)
    if src is None:
        job.notes.append("its render held the shot before it, whose take is gone: the head "
                         "isn't held")
        return
    tail = int(((job.take.sidecar or {}).get("continued_from") or {}).get("tail") or 0)
    if tail:
        # the render held that take's frames up to the cut's out point; its upscaled latent
        # ends at the take's own end, so holding it would bring the trimmed frames back
        job.notes.append(f"its render held {src.shot} t{src.take:02d} up to the cut's out point "
                         f"({tail} frames before its end): the head isn't held on its upscale")
        return
    job.held_from = src
    have = os.path.isfile(src.paths.up_latent)
    job.notes.append(f"holds {src.shot} t{src.take:02d}'s upscaled tail"
                     + ("" if have else " (once that upscale has run keeping its latent; "
                                        "unheld if it hasn't when this one runs)"))


def frozen_steps(take: T.Take) -> int | None:
    """The steps the take's frozen shotlist renders with (its shot's, else the
    shotlist's defaults), for a take whose sidecar records none (an imported
    one given a shotlist). The re-sample's graph is built from that shotlist, so
    its schedule is that long: a start step worked out on 8 steps instead ran 13
    of 20, and changed what happens in the shot (2026-11-20)."""
    try:
        doc = F.read_json_or(take.paths.shotlist, None)
        if isinstance(doc, dict) and doc.get("shots"):
            return int(J.built_values(doc["shots"][0], doc.get("defaults") or {})[2]) or None
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return None


def take_seconds(take: T.Take) -> float:
    """How long a take is, from its sidecar's frames and rate (0: unknown): the
    length it was rendered at (`length`), else the frames its file has
    (`frames`). An imported take records only `frames`; read from `length`
    alone it was 0 s, never windowed, and a 15 s import ran out of memory in
    one pass at 2688x1536 (2026-11-20)."""
    sc = take.sidecar or {}
    n, fps = int(sc.get("length") or sc.get("frames") or 0), float(sc.get("fps") or 24)
    return n / fps if n and fps else 0.0


def set_window(job: UpscaleJob, window: float | None = None) -> None:
    """Window the job's re-sample when its take is longer than one window: the
    recipe's `window` (seconds, 0: off), else the target's `windows.seconds`.
    A re-sample at 2x holds four times the tokens of the take: 1344x768 x2 is
    2688x1536, about twice the pixels of the 1920x1088 obvpm measured at ~7 GB
    of activations per 5 s window, so a long shot runs out of memory on one
    pass. The target says how (its `windows`); the job only says how long."""
    spec = job.spec.get("windows") or {}
    if not spec or job.spec.get("mode", RESAMPLE) != RESAMPLE:
        return
    w = float(spec.get("seconds", 0) if window is None else window)
    if w <= 0 or take_seconds(job.take) <= w:
        return
    job.window = w
    job.window_overlap = min(float(spec.get("overlap", w / 4)), w / 2)
    job.notes.append(f"sampled in {w:g}s windows overlapping by {job.window_overlap:g}s "
                     f"({take_seconds(job.take):.1f}s take)")


def resolve_auto_scale(root: str, take: T.Take, deliver, fit: str, kw: dict) -> float | None:
    """What "auto" is for this take: auto_scale from its size, the delivery and
    its target's grid, for a re-sample alone. A target whose upsampler is fixed
    keeps its scale; with a `then` step after the re-sample (it makes the
    delivery size), and for the pixel and SeedVR2 methods (deliver_to sizes
    those), "auto" is the target's default."""
    sc = take.sidecar or {}
    target = TG.load_target(sc.get("target") or T.DEFAULT_TARGET, "video", root=root)
    spec = upscale_spec(target) or {}
    via = through_target(root, spec, kw.get("through"), kw.get("method"), kw.get("from_upscale"))
    if via:
        spec = upscale_spec(via) or {}
    m = kw.get("method") or ("pixel" if kw.get("from_upscale") or not spec else "latent")
    if m != "latent" or kw.get("then_model") or kw.get("then_method"):
        return None
    if fixed_scale(spec) is not None:
        return fixed_scale(spec)
    w, h = int(sc.get("width") or 0), int(sc.get("height") or 0)
    if not w or not h:
        return None                                     # _plan says what's wrong
    if via:
        w, h = fitted_size(w, h, align_of(spec))
    return auto_scale(w, h, parse_deliver(deliver), fit, align_of(spec),
                      float(spec.get("scale", 2)))


def family(spec: dict) -> str | None:
    """What a re-sample's latents are, by the upscaler that takes them: H3's models
    share one. None: a model that has no latent upscaler."""
    return (spec.get("upscaler") or {}).get("class_type")


def through_target(root: str, spec: dict, through: str | None, method: str | None = None,
                   from_upscale: bool = False) -> "TG.Target | None":
    """The model a take of a model with this `spec` re-samples through, asked for by
    `through`: None when none was asked, the method isn't a re-sample, or the take's
    model shares its latents (an H3 take keeps its own re-sample and kept latent).
    UpscaleError when `through` can't take another model's frames (target.json's
    `upscale.any_take`)."""
    if not through or method not in (None, "latent") or from_upscale:
        return None
    try:
        target = TG.load_target(through, "video", root=root)
    except Exception:
        raise UpscaleError(f"through {through!r}: no such video model") from None
    other = upscale_spec(target)
    if not other or not other.get("any_take"):
        raise UpscaleError(f"{target.short} can't re-sample another model's take")
    return None if spec and family(spec) == family(other) else target


def model_files(t: "TG.Target", pass_: str, info: dict | None, wanted: dict | None = None) -> dict | None:
    """targets.resolve_models for what `t` loads, against this ComfyUI's loaders in
    `info` (/object_info); None when it can't tell."""
    def listing(spec: dict):
        field = ((((info or {}).get(spec.get("class_type")) or {}).get("input") or {}).get("required") or {}).get(spec.get("field"))
        if not isinstance(field, list) or not field:
            return None
        if isinstance(field[0], list):
            return field[0]
        return (field[1] or {}).get("options") if len(field) > 1 and isinstance(field[1], dict) else None
    if not info:
        return None
    try:
        return TG.resolve_models(t, pass_, wanted or TG.wanted_files(t, pass_), listing)
    except Exception:
        return None


def through_choices(info: dict | None) -> list[dict]:
    """The models an Upscale can re-sample any take through, with whether they're
    ready on this ComfyUI (their latent upscale and their own model files):
    [{"id", "label", "status", "family"}]."""
    out = []
    for t in TG.list_targets("video"):
        spec = upscale_spec(t) or {}
        if spec.get("any_take"):
            r = upscale_readiness(t, info) or {}
            status = r.get("status")
            if status == "ready" and (model_files(t, "final", info) or {}).get("blocked"):
                status = "not_ready"
            out.append({"id": t.id, "label": t.label, "status": status, "family": family(spec)})
    return out


def fitted_size(w: int, h: int, align: int) -> tuple[int, int]:
    """The size a take's frames are fitted to for a model's grid: up, so what the
    re-sample makes still covers the delivery. 1344x768 stays; 1280x720 is 1280x736."""
    return (align * math.ceil(w / align), align * math.ceil(h / align))


def through_doc(root: str, take: T.Take, target: "TG.Target") -> tuple[dict, int, list[str]]:
    """(the take's shot compiled for `target` as it is now, the frames of the take to
    keep, notes). The prompt and references are written for that model, from the
    script: what the take was asked isn't in that model's form. The take's length,
    rounded up onto the model's grid: its last frame is held to fill, and cut off after."""
    sc = take.sidecar or {}
    length = int(sc.get("frames") or sc.get("length") or 0)
    fps = float(sc.get("fps") or 0)
    if not length or not fps:
        raise UpscaleError(f"{take.shot} t{take.take:02d}'s sidecar doesn't say its length and frame rate")
    wants = target.template.fps_for(J.series_config(root))
    if abs(fps - wants) > 0.01:
        raise UpscaleError(f"{take.shot} t{take.take:02d} is {fps:g} fps; {target.short} renders at {wants:g} fps")
    try:
        built, index = J.find_shot(root, take.pass_, take.shot)
        doc, entry = J.retarget(root, take.pass_, built, built["shots"][index], target.id)
        grid = target.template.snap(length)
    except (ValueError, KeyError, OSError) as e:
        raise UpscaleError(f"{take.shot} has no prompt for {target.short}: {e}") from None
    entry = {k: v for k, v in entry.items() if k != "hold"}
    entry.update(length=grid, duration=length / fps)
    behind = doc.pop(J.BEHIND, None)
    return {**doc, "shots": [entry]}, length, [behind] if behind else []


def _plan(root: str, take: T.Take, *, scale: float | None = None,
                 start_step: int | None = None, route: str | None = None,
                 redo: bool = False, method: str | None = None,
                 pixel_model: str | None = None, detail: int | None = None,
                 then_model: str | None = None, then_scale: float | None = None,
                 then_method: str | None = None,
                 from_upscale: bool = False, seedvr2_model: str | None = None,
                 ltx_lora: str | None = None, through: str | None = None,
                 steppe_model: str | None = None) -> UpscaleJob:
    """What upscaling `take` would do. action "error" (with `why`) when it
    can't: not final, not usable, a latent upscale on a target without
    `upscale`, a size that doesn't scale evenly; "skip" when it already has a
    fresh upscale. `method`: latent (default where the target has one) or
    pixel (the default elsewhere). `detail` (0-2) starts that many steps
    earlier than the default; `start_step` names the step outright.
    `then_model` (a latent upscale only) adds a pixel step after the re-sample:
    that upscale model takes the result on by `then_scale` (default 2) in the
    same job, so re-sample 2x then RealESRGAN_x2 makes 4x. `through` re-samples
    a take of another model through this one (through_target): its frames
    through this model's VAEs, its prompt and references written for this model."""
    sc = take.sidecar or {}
    target_id = sc.get("target") or T.DEFAULT_TARGET
    target = TG.load_target(target_id, "video", root=root)
    spec = upscale_spec(target) or {}
    kw_seedvr2 = seedvr2_model
    w, h = int(sc.get("width") or 0), int(sc.get("height") or 0)
    via = doc = None
    keep, notes = 0, []
    try:
        via = through_target(root, spec, through, method, from_upscale)
        if via:
            target, spec = via, upscale_spec(via)
            doc, keep, notes = through_doc(root, take, via)
    except UpscaleError as e:
        return UpscaleJob(root, take, target, spec, "vae", float(scale or 2), None, w, h,
                          action="error", why=str(e))
    m = method or ("pixel" if from_upscale or not spec else "latent")
    if m == "ltx":
        return _plan_ltx(root, take, target, spec, float(scale or 2), w, h, ltx_lora,
                         redo, from_upscale)
    if m == "steppe":
        return _plan_steppe(root, take, target, spec, float(scale or 2), w, h, steppe_model,
                            redo, from_upscale)
    if m in ("pixel", "seedvr2"):
        job = UpscaleJob(root, take, target, spec, m, float(scale or 2), None, w, h,
                         method=m, pixel_model=pixel_model or DEFAULT_PIXEL_MODEL)
        if m == "seedvr2":
            job.pixel_model = ""
            job.seedvr2_model = seedvr2_file(kw_seedvr2)
        try:
            if not take.usable:
                raise UpscaleError(f"{job.label} isn't a finished take ({take.status})")
            if from_upscale:
                # the take's upscale is the input: it must be finished and made from
                # the take as it is now, and its size is what gets scaled
                prev = T.upscale_of(take)
                if not prev or prev.get("status") != "ok" or not prev.get("fresh"):
                    raise UpscaleError(f"{job.label} has no fresh upscale to start from")
                job.previous = prev
                w, h = int(prev.get("width") or 0), int(prev.get("height") or 0)
            if not w or not h:
                raise UpscaleError(f"{job.label}'s sidecar doesn't say its size")
            if not 1 < job.scale <= MAX_SCALE:
                raise UpscaleError(f"scale {job.scale:g}: it's more than 1, up to {MAX_SCALE:g}")
            job.width, job.height = scaled(w, h, job.scale, 2)
        except UpscaleError as e:
            job.action, job.why = "error", str(e)
            return job
        up = T.upscale_of(take)
        if up and up["fresh"] and not redo and not from_upscale:
            job.action, job.why = "skip", "already upscaled"
        return job
    if from_upscale:
        job = UpscaleJob(root, take, target, spec, "latent", 2.0, None, w, h, action="error",
                         why="only the pixel and SeedVR2 methods run on top of an upscale")
        return job
    s = float(scale or spec.get("scale", 2))
    own_steps = int(J.built_values(doc["shots"][0], doc.get("defaults") or {})[2] if via
                    else (sc.get("steps") or frozen_steps(take) or 8))
    steps = schedule_steps(spec, own_steps) if spec else 8
    if start_step is not None:
        step = int(start_step)
    elif detail:
        step = max(0, start_of(steps, spec) - int(detail))
    else:
        step = start_of(steps, spec)
    has_latent = bool(sc.get("latent")) and os.path.isfile(take.paths.latent)
    refine = spec.get("mode") == PIXEL_REFINE
    r = "vae" if via else route or ("latent" if has_latent and not refine else "vae")
    job = UpscaleJob(root, take, target, spec, r, s, step, w, h)
    if via:
        job.through_doc, job.through_size, job.keep_frames = doc, fitted_size(w, h, align_of(spec)), keep
        job.notes += [*notes, f"re-sampled through {via.short}: its frames through {via.short}'s VAEs, "
                              f"its prompt and references from the script as they are now"]
    if refine:
        # Wan: the take's frames through an upscale model first, then its sampler
        job.pixel_model = pixel_model or spec.get("pixel_model") or DEFAULT_PIXEL_MODEL
    try:
        if refine and r == "latent":
            raise UpscaleError(f"{target.short} re-samples from the take's frames, not a latent")
        if m not in METHODS:
            raise UpscaleError(f"method {m!r}: it's latent or pixel")
        if not take.usable:
            raise UpscaleError(f"{job.label} isn't a finished take ({take.status})")
        if not spec:
            raise UpscaleError(f"{target.short} has no latent upscale: use the pixel method")
        if not via and not os.path.isfile(take.paths.shotlist):
            raise UpscaleError(f"{job.label} has no frozen shotlist to upscale from")
        if r == "latent" and not has_latent:
            raise UpscaleError(f"{job.label} kept no latent: upscale it through the VAE")
        if via and sc.get("hold"):
            raise UpscaleError(f"{job.label} continues the shot before it (it held {sc['hold']} frames "
                               f"of it): only its own model can re-sample it")
        if r == "vae" and sc.get("hold"):
            # continuous: latent: the render was the held frames and the take;
            # its frames alone don't rebuild it
            raise UpscaleError(f"{job.label} continues the shot before it (it held "
                               f"{sc['hold']} frames of it): its upscale re-samples its kept "
                               f"latent, and it has none. Render it again keeping its latent")
        if not w or not h:
            raise UpscaleError(f"{job.label}'s sidecar doesn't say its size")
        if fixed_scale(spec) is not None and s != fixed_scale(spec):
            raise UpscaleError(f"{target.short}'s upsampler is fixed at {fixed_scale(spec):g}x")
        if not 1 < s <= MAX_SCALE:
            raise UpscaleError(f"scale {s:g}: it's more than 1, up to {MAX_SCALE:g}")
        job.width, job.height = scaled(*(job.through_size or (w, h)), s, align_of(spec))
        if then_method not in (None, "", "pixel", "seedvr2"):
            raise UpscaleError(f"then_method {then_method!r}: it's pixel or seedvr2")
        if then_method == "seedvr2":
            # SeedVR2 after the re-sample: its model, not an upscale model's
            then_model = seedvr2_file(kw_seedvr2)
            job.then_method = "seedvr2"
        if then_model:
            job.then_model, job.then_scale = then_model, float(then_scale or 2)
            if not 1 < job.then_scale <= MAX_SCALE:
                raise UpscaleError(f"then-scale {job.then_scale:g}: it's more than 1, up to {MAX_SCALE:g}")
            job.out_width, job.out_height = scaled(job.width, job.height, job.then_scale, 2)
        if not 0 <= step < steps:
            raise UpscaleError(f"start step {step} isn't inside the {steps}-step schedule")
    except UpscaleError as e:
        job.action, job.why = "error", str(e)
        return job
    up = T.upscale_of(take)
    if up and up["fresh"] and not redo:
        job.action, job.why = "skip", "already upscaled"
    return job


def _plan_steppe(root: str, take: T.Take, target: "TG.Target", spec: dict, scale: float,
                 w: int, h: int, model: str | None, redo: bool, from_upscale: bool) -> UpscaleJob:
    """The Steppe method (docs/STEPPE_UPSCALE.md): the take's latent, 2x a pass (one pass
    up to 2x, two up to 4x), decoded and fitted to the size."""
    job = UpscaleJob(root, take, target, spec, "steppe", scale, None, w, h, method="steppe")
    try:
        fam = steppe_family(target)
        if fam is None:
            raise UpscaleError(f"{target.short}'s takes aren't a latent Steppe upscales "
                               f"(H3's or Wan 2.1's VAE)")
        job.steppe_model = steppe_file(fam, model)
        if from_upscale:
            raise UpscaleError("Steppe upscales the take's own latent, not its upscale")
        if not take.usable:
            raise UpscaleError(f"{job.label} isn't a finished take ({take.status})")
        if not w or not h:
            raise UpscaleError(f"{job.label}'s sidecar doesn't say its size")
        if not 1 < scale <= MAX_SCALE:
            raise UpscaleError(f"scale {scale:g}: it's more than 1, up to {MAX_SCALE:g}")
        job.width, job.height = scaled(w, h, scale, 2)
        job.route = "latent" if fam == "h3" and steppe_latent(take) else "vae"
    except UpscaleError as e:
        job.action, job.why = "error", str(e)
        return job
    up = T.upscale_of(take)
    if up and up["fresh"] and not redo:
        job.action, job.why = "skip", "already upscaled"
    return job


def steppe_latent(take: T.Take) -> bool:
    """Whether an H3 take kept its latent (what Steppe takes; otherwise its frames, encoded)."""
    return bool((take.sidecar or {}).get("latent")) and os.path.isfile(take.paths.latent)


def steppe_passes(scale: float) -> int:
    """Steppe's 2x passes a scale takes: one up to 2x, two past it."""
    return 1 if scale <= 2 else 2


def ltx_take_frames(take: T.Take) -> int:
    """How many frames a take has, by its sidecar (0: it doesn't say)."""
    sc = take.sidecar or {}
    return int(sc.get("frames") or sc.get("length") or 0)


def ltx_size(w: int, h: int, scale: float) -> tuple[int, int]:
    """w x h at `scale`, up onto LTX's 32 grid (so it still covers what was asked)."""
    return (LTX_GRID * math.ceil(w * scale / LTX_GRID - 1e-9),
            LTX_GRID * math.ceil(h * scale / LTX_GRID - 1e-9))


def _plan_ltx(root: str, take: T.Take, target: "TG.Target", spec: dict, scale: float,
              w: int, h: int, lora: str | None, redo: bool, from_upscale: bool) -> UpscaleJob:
    """The LTX-2.5 detail pass on a take: any target's, from its frames."""
    job = UpscaleJob(root, take, target, spec, "ltx", scale, None, w, h, method="ltx",
                     ltx_lora=ltx_lora_file(lora))
    try:
        if from_upscale:
            raise UpscaleError("the LTX detail pass runs on the take, not on an earlier upscale")
        if not take.usable:
            raise UpscaleError(f"{job.label} isn't a finished take ({take.status})")
        if not w or not h:
            raise UpscaleError(f"{job.label}'s sidecar doesn't say its size")
        if not ltx_take_frames(take):
            raise UpscaleError(f"{job.label}'s sidecar doesn't say how many frames it has")
        if not 1 < scale <= MAX_SCALE:
            raise UpscaleError(f"scale {scale:g}: it's more than 1, up to {MAX_SCALE:g}")
        job.width, job.height = ltx_size(w, h, scale)
    except UpscaleError as e:
        job.action, job.why = "error", str(e)
        return job
    up = T.upscale_of(take)
    if up and up["fresh"] and not redo:
        job.action, job.why = "skip", "already upscaled"
    return job


def deliver_to(job: UpscaleJob, size: tuple | None, fit: str) -> None:
    """Size a planned job to deliver `size`: the last step that can make any size
    (the pixel method, SeedVR2, a then-pixel step) makes the frame that covers
    or fits it (fit_size), its scale worked out from what it starts from; a
    re-sample alone keeps its own scale and the saver resizes. UpscaleError
    when the delivery needs a step to shrink."""
    if fit not in FITS:
        raise UpscaleError(f"fit {fit!r}: it's crop or pad")
    job.fit = fit
    if size is None:
        return
    job.deliver = size
    W, H = size
    if job.method in ("pixel", "seedvr2", "steppe"):
        # the step's input: the take, or the upscale it runs on
        src = job.previous or job.take.sidecar or {}
        w, h = int(src.get("width") or 0), int(src.get("height") or 0)
        iw, ih = fit_size(w, h, W, H, fit)
        s = round(iw / w, 4)
        if not 1 < s <= MAX_SCALE:
            raise UpscaleError(f"{W}x{H} from {w}x{h} is {s:g}x: it's more than 1, up to {MAX_SCALE:g}")
        job.scale, job.width, job.height = s, iw, ih
    elif job.method == "ltx":
        w, h = int((job.take.sidecar or {}).get("width") or 0), int((job.take.sidecar or {}).get("height") or 0)
        iw, ih = fit_size(w, h, W, H, fit)
        s = round(iw / w, 4)
        if not 1 < s <= MAX_SCALE:
            raise UpscaleError(f"{W}x{H} from {w}x{h} is {s:g}x: it's more than 1, up to {MAX_SCALE:g}")
        job.scale = s
        job.width, job.height = (LTX_GRID * math.ceil(iw / LTX_GRID), LTX_GRID * math.ceil(ih / LTX_GRID))
    elif job.then_model:
        iw, ih = fit_size(job.width, job.height, W, H, fit)
        s = round(iw / job.width, 4)
        if s <= 1:
            raise UpscaleError(f"the re-sample makes {job.width}x{job.height} already: {W}x{H} "
                               f"needs no {'SeedVR2' if job.then_method == 'seedvr2' else 'upscale model'} "
                               f"after it")
        if s > MAX_SCALE:
            raise UpscaleError(f"{W}x{H} from the re-sample's {job.width}x{job.height} is {s:g}x: "
                               f"at most {MAX_SCALE:g}")
        job.then_scale, job.out_width, job.out_height = s, iw, ih
    else:
        iw, ih = fit_size(job.width, job.height, W, H, fit)
        if iw > job.width:
            job.notes.append(f"the re-sample's {job.width}x{job.height} is stretched to {iw}x{ih} "
                             f"for {W}x{H}: an upscale model after it adds detail instead")


def take_job(up: UpscaleJob) -> J.Job:
    """The render job the take was, rebuilt from its frozen shotlist and
    sidecar: graph_for then patches the target's graph exactly as for the take.
    Its staged inputs come back too (a first frame the second stage re-imposes,
    keyframes, VACE's reference, the ingredients sheet its guide re-encodes),
    except, for a second stage, a reference sheet, which only its first stage reads."""
    take, sc = up.take, up.take.sidecar or {}
    values = {"video_vae": up.video_vae} if up.video_vae else {}
    if up.through_doc:
        # nothing of the take's own render but its frames (take_source)
        doc = up.through_doc
        shot = doc["shots"][0]
        model, loras, steps = J.built_values(shot, doc.get("defaults") or {})
        return J.Job(root=up.root, pass_=take.pass_, index=0, shot=shot, doc=doc, folder=None,
                     action="render", take=take.take, seed=int(shot.get("seed", 0)),
                     seed_source="stable", model=model, loras=copy.deepcopy(loras),
                     steps=int(steps), prompt=shot.get("prompt", ""),
                     target=up.target.id, based=False, inputs={}, values=values)
    doc = T.read_json(take.paths.shotlist)
    shot = doc["shots"][0]
    first_only = ("sheet",) if up.spec.get("mode") == SECOND_STAGE else ()
    inputs = {k: v for k, v in T.recorded_inputs(sc, up.root).items() if k not in first_only}
    return J.Job(root=up.root, pass_=take.pass_, index=0, shot=shot, doc=doc, folder=None,
                 action="render", take=take.take, seed=int(shot.get("seed", sc.get("seed", 0))),
                 seed_source=sc.get("seed_source", "stable"),
                 model=shot.get("model") or sc.get("model") or "",
                 loras=copy.deepcopy(shot["loras"]) if "loras" in shot else sc.get("loras"),
                 steps=int(shot.get("steps", sc.get("steps", 8))), prompt=shot.get("prompt", ""),
                 target=up.target.id, based=bool(sc.get("base")), inputs=inputs, values=values)


def take_source(g: dict, up: UpscaleJob) -> list:
    """Nodes that give the take's joint AV latent at the take's size: its kept
    latent, or its frames and the audio its lips were made against through the
    VAEs. Returns the link to it."""
    b, take, root = up.target.binding, up.take, up.root
    if up.route == "latent":
        g["up_source"] = {"class_type": "H3LoadTakeLatent", "inputs": {
            "project_root": root, "latent_file": rel(root, take.paths.latent)}}
        return ["up_source", 0]
    vvae, avae = vae_link(g, up, "video_vae"), vae_link(g, up, "audio_vae")
    wav = take.paths.h3_wav if os.path.isfile(take.paths.h3_wav) else ""
    pixels: list = ["up_video", 0]
    enc = up.spec.get("encode_audio") or AUDIO_ENCODE
    g["up_video"] = {"class_type": "H3LoadTakeVideo", "inputs": {
        "project_root": root, "video_file": rel(root, take.paths.mp4),
        "audio_file": rel(root, wav) if wav else ""}}
    if up.through_doc:
        # another model's frames: as many as this model samples, at a size on its grid
        g["up_video"]["inputs"]["frames"] = int(up.through_doc["shots"][0]["length"])
        sc = take.sidecar or {}
        if up.through_size != (int(sc.get("width") or 0), int(sc.get("height") or 0)):
            g["up_fit"] = {"class_type": "ImageScale", "inputs": {
                "image": pixels, "upscale_method": "lanczos", "width": up.through_size[0],
                "height": up.through_size[1], "crop": "center"}}
            pixels = ["up_fit", 0]
    g["up_venc"] = {"class_type": "VAEEncode", "inputs": {"pixels": pixels, "vae": vvae}}
    g["up_aenc"] = {"class_type": enc["class_type"], "inputs": {enc["audio"]: ["up_video", 1],
                                                                enc["vae"]: avae}}
    g["up_source"] = {"class_type": "LTXVConcatAVLatent", "inputs": {
        "video_latent": ["up_venc", 0], "audio_latent": ["up_aenc", 0]}}
    return ["up_source", 0]


def vae_link(g: dict, up: UpscaleJob, name: str) -> list:
    """A link to the graph's `name` VAE (video_vae / audio_vae): the spec's own
    {class_type, output} (a checkpoint's third output), else the binding's
    param of that name (a VAELoader)."""
    s = up.spec.get(name)
    if s:
        return [J.node_of(g, s["class_type"]), int(s.get("output", 0))]
    return [J.select_nodes(g, up.target.binding.specs(name)[0])[0], 0]


def sampler_tail(g: dict, sampler: str, start: int) -> None:
    """Start `sampler` at step `start` of its own schedule. A KSampler becomes
    the KSamplerAdvanced it is plus a start (same schedule, same seed), since
    its denoise would stretch the schedule, not cut it."""
    n = g[sampler]
    if n["class_type"] == "KSampler":
        i = n["inputs"]
        n["class_type"] = "KSamplerAdvanced"
        n["inputs"] = {**{k: v for k, v in i.items() if k not in ("seed", "denoise")},
                       "noise_seed": i["seed"], "add_noise": "enable", "start_at_step": start,
                       "end_at_step": 10000, "return_with_leftover_noise": "disable"}
    elif n["class_type"] == "KSamplerAdvanced":
        n["inputs"].update(add_noise="enable", start_at_step=start, end_at_step=10000,
                           return_with_leftover_noise="disable")
    else:
        raise UpscaleError(f"can't start a {n['class_type']} late")


def upscale_graph(base: dict, up: UpscaleJob) -> dict:
    """The target's render graph (API form) turned into this upscale. Both modes:
    the take's latent in (take_source), its audio held (SeriesmithHoldAudio), its
    schedule started late, and H3SaveUpscale writing <stem>.up.mp4 with the
    take's audio copied on.

    - resample (H3, LTX-2.3 ingredients): the conditioning is rebuilt at the
      new size (the loader reads the take's frozen shotlist at it; or the
      width/height params: an I2V node's keyframes, LTX's guide image), so the
      prompt and references are encoded as for the take; the video goes
      through the upscaler (the external H3 pack, or a model-loading one: LTX's
      latent upsampler), into the graph's own guide node when it has one
      (`into`: LTX's IC-LoRA guide is appended to it again); SplitSigmas (or a
      KSampler's start step) starts the sampler's own schedule at `start_step`.
    - second_stage (LTX-2): the final stage's own upsampler takes the take's
      video, its join takes the take's audio, and its fixed sigmas are cut to
      their tail from `start_step`; the first stage falls away in the prune."""
    t, spec, take = up.target, up.spec, up.take
    b = t.binding
    g = J.graph_for(base, take_job(up), take, review_copy=False)
    for v in g.values():
        if v["class_type"] == "H3ChainTrim":
            # continuous: latent: the re-sample is the whole render, held frames
            # and all, cut back to the take here; its sound comes from the take
            v["inputs"].pop("audio", None)
    if up.first_from is not None:
        continuity_frame(g, up)
    if up.through_doc:
        # the loader reads this model's shotlist, kept beside the upscale
        F.write_json(take.paths.up_shotlist, up.through_doc)
        loader = g[J.node_of(g, b.loader_class)]["inputs"]
        loader[(b.loader.get("inputs") or {}).get("shotlist", "shotlist_file")] = rel(up.root, take.paths.up_shotlist)
    saver = J.node_of(g, b.saver_class)
    sampler = J.latent_node(g, saver, spec.get("sampler") or b.saver["latent"])
    si = g[sampler]["inputs"]

    if spec.get("mode") == PIXEL_REFINE:
        pixel_refine(g, up, sampler)
        images = g[saver]["inputs"]["images"]
        del g[saver]
        return finish_graph(g, up, images)

    av = take_source(g, up)
    g["up_split_av"] = {"class_type": "LTXVSeparateAVLatent", "inputs": {"av_latent": av}}

    if spec.get("mode", RESAMPLE) == SECOND_STAGE:
        join = si["latent_image"][0]
        u = spec["upsampler"]
        ups = J.upstream_node(g, join, u["class_type"])
        if ups is None:
            raise UpscaleError(f"{t.short}'s graph has no {u['class_type']} before its last sampler")
        g[ups]["inputs"][u.get("input", "samples")] = ["up_split_av", 0]
        g[join]["inputs"]["audio_latent"] = ["up_split_av", 1]
        g["up_hold"] = {"class_type": "SeriesmithHoldAudio", "inputs": {"latent": [join, 0]}}
        si["latent_image"] = ["up_hold", 0]
        sig = si["sigmas"][0]
        sspec = spec.get("sigmas") or {"class_type": "ManualSigmas", "field": "sigmas"}
        if g[sig]["class_type"] != sspec["class_type"]:
            raise UpscaleError(f"{t.short}'s last sampler's sigmas aren't a {sspec['class_type']}")
        vals = [v.strip() for v in str(g[sig]["inputs"][sspec["field"]]).split(",") if v.strip()]
        if up.start_step >= len(vals) - 1:
            raise UpscaleError(f"start step {up.start_step} leaves nothing of {', '.join(vals)}")
        g[sig]["inputs"][sspec["field"]] = ", ".join(vals[up.start_step:])
    else:
        resample(g, up, sampler)
        if up.held_from is not None:
            chain_hold(g, up, sampler)

    images = g[saver]["inputs"]["images"]
    del g[saver]
    if up.through_doc and up.keep_frames != int(up.through_doc["shots"][0]["length"]):
        g["up_keep"] = {"class_type": "ImageFromBatch", "inputs": {
            "image": images, "batch_index": 0, "length": up.keep_frames}}
        images = ["up_keep", 0]
    g = finish_graph(g, up, images)
    if up.keep_latent:
        g["up_save"]["inputs"].update(latent=[sampler, 0],
                                      latent_file=rel(up.root, take.paths.up_latent))
    if "up_chain" in g:
        g["up_save"]["inputs"]["chain_hold"] = ["up_chain", 1]
    return g


def chain_hold(g: dict, up: UpscaleJob, sampler: str) -> None:
    """A `continuous: latent` take's re-sample held, at its head, on the
    previous take's upscaled latent (set_chain): H3ChainLatent in its upscale
    mode (missing_ok) on the sampler's latent, video only (SeriesmithHoldAudio holds
    the sound). Whether it held goes to the saver (`chain_hold`, linked in
    upscale_graph), which writes it into the record when the job ends."""
    si = g[sampler]["inputs"]
    take = up.take
    g["up_chain"] = {"class_type": "H3ChainLatent", "inputs": {
        "latent": si["latent_image"], "project_root": up.root, "shot": take.shot,
        "pass_": take.pass_, "overlap": int((take.sidecar or {})["hold"]), "hold_audio": False,
        "previous_latent": rel(up.root, up.held_from.paths.up_latent), "missing_ok": True,
        "fps": float((take.sidecar or {}).get("fps") or 24)},
        "_meta": {"title": "Hold the previous upscale's tail (continuous: latent)"}}
    si["latent_image"] = ["up_chain", 0]


def continuity_frame(g: dict, up: UpscaleJob) -> None:
    """The LoadImage that reads the take's first keyframe becomes an
    H3LoadTakeFrame of the source take's upscaled last frame (set_continuity),
    with the keyframe as its fallback."""
    for v in g.values():
        if v.get("class_type") == "LoadImage" and v["inputs"].get("image") == up.first_fallback:
            v["class_type"] = "H3LoadTakeFrame"
            v["inputs"] = {"project_root": up.root,
                           "image_file": rel(up.root, up.first_from.paths.up_last),
                           "fallback": up.first_fallback}
            return
    up.notes.append("no first-frame LoadImage to point at the previous upscale")


def resample(g: dict, up: UpscaleJob, sampler: str) -> None:
    """upscale_graph's resample mode, from the take's latent split in two
    (`up_split_av`)."""
    spec, b, take = up.spec, up.target.binding, up.take
    si = g[sampler]["inputs"]
    size = spec.get("size") or {"class_type": b.loader_class, "field": "resolution_override"}
    if size == "params":
        for name, value in (("width", up.width), ("height", up.height)):
            J.patch_param(g, b, name, value)
    else:
        for nid in J.select_nodes(g, size):
            g[nid]["inputs"][size["field"]] = f"{up.width}x{up.height}"
    video = ["up_split_av", 0]
    if spec.get("trim") and up.route == "latent":
        # a kept latent is the sampler's, guide frames and all: the take's own
        # frames are the first (length - 1) / temporal + 1
        n = int((take.sidecar or {}).get("length") or 0)
        g["up_trim"] = {"class_type": "LatentCut", "inputs": {
            "samples": video, "dim": "t", "index": 0,
            "amount": (n - 1) // int(spec["trim"]["temporal"]) + 1 if n else 4096}}
        video = ["up_trim", 0]
    u = (spec["upscaler"].get("fallback") if up.upscaler_pack else None) or spec["upscaler"]
    g["up_scale"] = {"class_type": u["class_type"], "inputs": {
        **copy.deepcopy(u.get("inputs") or {}), u.get("latent", "latent"): video}}
    if u.get("scale"):
        g["up_scale"]["inputs"][u["scale"]] = up.scale
    if u.get("size"):
        g["up_scale"]["inputs"].update(dict(zip(u["size"], (up.width, up.height))))
    if u.get("model"):
        m = u["model"]
        g["up_scale_model"] = {"class_type": m["class_type"],
                               "inputs": copy.deepcopy(m.get("inputs") or {})}
        g["up_scale"]["inputs"][m["input"]] = ["up_scale_model", 0]
    if u.get("vae"):
        g["up_scale"]["inputs"][u["vae"]] = vae_link(g, up, "video_vae")
    if spec.get("into"):
        # the graph's own guide node takes the upscaled video (its guide
        # re-encoded at the new size and appended), and the join after it the
        # take's audio
        into = spec["into"]
        guide = J.upstream_node(g, sampler, into["class_type"])
        join = si["latent_image"][0]
        if guide is None or g[join]["class_type"] != "LTXVConcatAVLatent":
            raise UpscaleError(f"{up.target.short}'s sampler isn't fed a {into['class_type']} "
                               f"through an LTXVConcatAVLatent")
        g[guide]["inputs"][into["input"]] = ["up_scale", 0]
        g[join]["inputs"]["audio_latent"] = ["up_split_av", 1]
        g["up_hold"] = {"class_type": "SeriesmithHoldAudio", "inputs": {"latent": [join, 0]}}
    else:
        g["up_join"] = {"class_type": "LTXVConcatAVLatent", "inputs": {
            "video_latent": ["up_scale", 0], "audio_latent": ["up_split_av", 1]}}
        g["up_hold"] = {"class_type": "SeriesmithHoldAudio", "inputs": {"latent": ["up_join", 0]}}
    si["latent_image"] = ["up_hold", 0]
    if "sigmas" in si:
        g["up_sigmas"] = {"class_type": "SplitSigmas", "inputs": {"sigmas": si["sigmas"],
                                                                  "step": up.start_step}}
        si["sigmas"] = ["up_sigmas", 1]
    else:
        sampler_tail(g, sampler, up.start_step)
    if up.window:
        windowed(g, up, sampler)


def window_frames(seconds: float, overlap: float, fps: float, step: int, offset: int) -> tuple[int, int]:
    """A window and its overlap in real frames, for a node that counts them in
    `step`*n + `offset`: the length rounded down (it's what the card pays for), the
    overlap rounded up (it's where the windows blend), always shorter than the window."""
    length = offset + step * max(1, int((seconds * fps - offset) // step))
    over = offset + step * max(0, math.ceil((overlap * fps - offset) / step))
    return length, over if over < length else max(offset, length - step)


def windowed(g: dict, up: UpscaleJob, sampler: str) -> None:
    """The re-sample's model sampled in windows along time (the target's
    `windows`: MultiDiffusion with pyramid weights over each overlap, every
    step): the model that feeds the sampler, or its guider, goes through it
    first. One window's worth of memory, the same work per step."""
    spec = up.spec["windows"]
    if up.windowing_pack:
        spec = spec.get("fallback") or spec
    si = g[sampler]["inputs"]
    host, field = sampler, "model"
    if "model" not in si and isinstance(si.get("guider"), list):
        host = si["guider"][0]
    if not isinstance(g[host]["inputs"].get(field), list):
        raise UpscaleError(f"{up.target.short}'s re-sample has no model input to window")
    length, overlap = up.window, up.window_overlap
    if spec.get("frames"):
        f = spec["frames"]
        length, overlap = window_frames(length, overlap, float((up.take.sidecar or {}).get("fps") or 24),
                                        int(f["step"]), int(f["offset"]))
    g["up_windows"] = {"class_type": spec.get("class_type", "H3ContextWindows"), "inputs": {
        **copy.deepcopy(spec.get("inputs") or {}),
        "model": g[host]["inputs"][field],
        spec.get("seconds_input", "window_seconds"): length,
        spec.get("overlap_input", "overlap_seconds"): overlap}}
    g[host]["inputs"][field] = ["up_windows", 0]


def pixel_refine(g: dict, up: UpscaleJob, sampler: str) -> None:
    """Wan: the take's frames upscaled by a pixel model, encoded with the target's
    VAE, and handed to its final sampler from late in its schedule; the sized
    conditioning (a first frame, references) rebuilt at the new size. The
    earlier samplers fall away in the prune."""
    b, take, root = up.target.binding, up.take, up.root
    for name, value in (("width", up.width), ("height", up.height)):
        if b.specs(name):
            J.patch_param(g, b, name, value)
    vae = J.select_nodes(g, b.specs("vae")[0])[0]
    g["up_video"] = {"class_type": "H3LoadTakeVideo", "inputs": {
        "project_root": root, "video_file": rel(root, take.paths.mp4), "audio_file": ""}}
    pixels = pixel_nodes(g, "up_model", "up_pixels", ["up_video", 0], up.pixel_model, up.width,
                         up.height, up.precision, up.finish_inputs(grain=False))
    g["up_venc"] = {"class_type": "VAEEncode", "inputs": {"pixels": pixels, "vae": [vae, 0]}}
    si = g[sampler]["inputs"]
    si["latent_image"] = ["up_venc", 0]
    ref = up.spec.get("reference")
    if ref:
        # VACE: its latent starts with the reference picture's frame (cut off
        # after sampling by trim_latent); the refine's starts with it too,
        # sized as the node sizes it (bilinear, centre crop)
        node = J.node_of(g, ref["class_type"])
        image = g[node]["inputs"].get(ref["image"])
        if J.is_link(image):
            g["up_ref"] = {"class_type": "ImageScale", "inputs": {
                "image": image, "upscale_method": "bilinear", "width": up.width,
                "height": up.height, "crop": "center"}}
            g["up_ref_enc"] = {"class_type": "VAEEncode", "inputs": {"pixels": ["up_ref", 0],
                                                                     "vae": [vae, 0]}}
            g["up_with_ref"] = {"class_type": "LatentConcat", "inputs": {
                "samples1": ["up_ref_enc", 0], "samples2": ["up_venc", 0], "dim": "t"}}
            si["latent_image"] = ["up_with_ref", 0]
    steps = schedule_steps(up.spec, int((take.sidecar or {}).get("steps") or 0))
    if g[sampler]["class_type"] == "KSamplerAdvanced":
        # the last expert alone, from the start step: noise added at that level
        si.update(add_noise="enable", start_at_step=up.start_step, end_at_step=10000,
                  return_with_leftover_noise="disable")
    else:
        # a plain KSampler: its tail, as a denoise
        si["denoise"] = round(1.0 - up.start_step / max(1, steps), 4)


def finish_graph(g: dict, up: UpscaleJob, images: list) -> dict:
    """The saver on `images` (and a then-pixel step before it), then the prune."""
    take = up.take
    g["up_save"] = {"class_type": "H3SaveUpscale", "inputs": {
        "images": images, "project_root": up.root, "source_mp4": rel(up.root, take.paths.mp4),
        "out_mp4": rel(up.root, take.paths.up_mp4), "fps": float((take.sidecar or {}).get("fps") or 24),
        "sidecar": rel(up.root, take.paths.up_sidecar), "encoder": up.encoder,
        # the last frame at the size it was made: a continuity shot after this
        # one starts its upscale from it
        "last_frame": rel(up.root, take.paths.up_last),
        **up.save_inputs()}}
    if up.then_model and up.then_method == "seedvr2":
        # the re-sample's frames through SeedVR2 before they're saved
        g["up_save"]["inputs"]["images"] = seedvr2_nodes(g, up, images, up.then_model,
                                                          *up.made_size)
    elif up.then_model:
        # the re-sample's frames through an upscale model before they're saved
        g["up_save"]["inputs"]["images"] = pixel_nodes(
            g, "up_then_model", "up_then", images, up.then_model, *up.made_size,
            up.precision, up.finish_inputs(), chunk=2, compact=True)
    J.prune(g, "up_save")
    return g


def seedvr2_graph(up: UpscaleJob) -> dict:
    """SeedVR2, as ComfyUI's own video template runs it (lanczos to the target
    size, pre-process, tiled encode, one step, tiled decode, LAB colour
    correction), with the clip split in time as VRAM needs (auto) and our finish
    after it: the frequency split halved its frame-to-frame shimmer and its colour
    drift in the evaluation. The take's audio copied on."""
    take, root = up.take, up.root
    g = {"up_video": {"class_type": "H3LoadTakeVideo", "inputs": {
        "project_root": root, "audio_file": "",
        "video_file": rel(root, take.paths.up_mp4 if up.previous else take.paths.mp4)}}}
    out = seedvr2_nodes(g, up, ["up_video", 0], up.seedvr2_model, up.width, up.height)
    g["up_save"] = {"class_type": "H3SaveUpscale", "inputs": {
        "images": out, "project_root": root,
        "source_mp4": rel(root, take.paths.mp4), "out_mp4": rel(root, take.paths.up_mp4),
        "fps": float((take.sidecar or {}).get("fps") or 24),
        "sidecar": rel(root, take.paths.up_sidecar), "encoder": up.encoder,
        **up.save_inputs()}}
    return g


def seedvr2_nodes(g: dict, up: UpscaleJob, images: list, model: str, width: int,
                  height: int) -> list:
    """SeedVR2's nodes on `images` (the take's frames, or a re-sample's) to
    width x height, finished against them; returns the link to the result."""
    seed = int((up.take.sidecar or {}).get("seed") or 0) % (1 << 50)
    return seedvr2_chain(g, images, model, width, height, seed, up.finish_inputs())


def seedvr2_chain(g: dict, images: list, model: str, width: int, height: int, seed: int,
                  finish: dict, prefix: str = "up_", chunk: int = 0, overlap: int = 2) -> list:
    """SeedVR2 on `images` to width x height (the same size: a restoration),
    finished against them by SeriesmithFinishUpscale with `finish`; the node ids start
    with `prefix`. Returns the link to the result. The upscale's and the post
    pass's (post). `chunk`: pixel frames per temporal chunk (4n+1), 0 for
    auto, which sizes chunks to the VRAM free at the time, so two runs can split
    a shot differently; `overlap`: latent frames crossfaded between chunks."""
    p = prefix
    chunking = ({"chunking_mode": "manual", "chunking_mode.frames_per_chunk": int(chunk)}
                if chunk else {"chunking_mode": "auto"})
    tile = {"tile_size": 512, "overlap": 128, "temporal_size": 64, "temporal_overlap": 8}
    g.update({
        p + "resize": {"class_type": "ImageScale", "inputs": {
            "image": images, "upscale_method": "lanczos", "width": width,
            "height": height, "crop": "disabled"}},
        p + "pre": {"class_type": "SeedVR2Preprocess", "inputs": {"resized_images": [p + "resize", 0]}},
        p + "vae": {"class_type": "VAELoader", "inputs": {"vae_name": SEEDVR2_VAE}},
        p + "enc": {"class_type": "VAEEncodeTiled", "inputs": {"pixels": [p + "pre", 0], "vae": [p + "vae", 0], **tile}},
        p + "chunk": {"class_type": "SeedVR2TemporalChunk", "inputs": {
            "latent": [p + "enc", 0], "temporal_overlap": int(overlap), **chunking}},
        p + "unet": {"class_type": "UNETLoader", "inputs": {"unet_name": model,
                                                           "weight_dtype": "default"}},
        p + "cond": {"class_type": "SeedVR2Conditioning", "inputs": {
            "model": [p + "unet", 0], "vae_conditioning": [p + "chunk", 0]}},
        p + "ks": {"class_type": "KSampler", "inputs": {
            "model": [p + "unet", 0], "positive": [p + "cond", 0], "negative": [p + "cond", 1],
            "latent_image": [p + "chunk", 0], "seed": seed, "steps": 1, "cfg": 1.0,
            "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}},
        p + "merge": {"class_type": "SeedVR2TemporalMerge", "inputs": {
            "latents": [p + "ks", 0], "temporal_overlap": [p + "chunk", 1]}},
        p + "dec": {"class_type": "VAEDecodeTiled", "inputs": {"samples": [p + "merge", 0], "vae": [p + "vae", 0], **tile}},
        p + "post": {"class_type": "SeedVR2PostProcessing", "inputs": {
            "images": [p + "dec", 0], "original_resized_images": [p + "resize", 0],
            "color_correction_method": "lab"}},
        p + "finish": {"class_type": "SeriesmithFinishUpscale", "inputs": {
            "images": [p + "post", 0], "source": images, "chunk": 8, **finish}},
    })
    return [p + "finish", 0]


def steppe_graph(up: UpscaleJob) -> dict:
    """Steppe 2.0 (docs/STEPPE_UPSCALE.md): the take's latent (an H3 take's kept one, its
    video part; else its frames through its model's video VAE) 2x a pass by Steppe's
    upscaler (no sampler, the pack's defaults), decoded in tiles, fitted to the size, then
    finished against the take's frames as after SeedVR2, saved with its audio copied on."""
    take, root = up.take, up.root
    fam = steppe_family(up.target) or "h3"
    vae = (STEPPE_VIDEO[fam].get("vae") or up.video_vae
           or TG.wanted_files(up.target, "final").get("video_vae") or "")
    seed = int((take.sidecar or {}).get("seed") or 0) % (1 << 50)
    g = {
        "up_video": {"class_type": "H3LoadTakeVideo", "inputs": {
            "project_root": root, "audio_file": "", "video_file": rel(root, take.paths.mp4)}},
        "up_vae": {"class_type": "VAELoader", "inputs": {"vae_name": vae}},
        "up_model": {"class_type": "SteppeLoadUpscaler", "inputs": {
            "model_name": up.steppe_model, "dtype": "auto", "compile": False,
            **({"h3_tiling": "auto"} if fam == "h3" else {})}},
    }
    if up.route == "latent":
        g["up_source"] = {"class_type": "H3LoadTakeLatent", "inputs": {
            "project_root": root, "latent_file": rel(root, take.paths.latent)}}
        g["up_split"] = {"class_type": "LTXVSeparateAVLatent", "inputs": {"av_latent": ["up_source", 0]}}
        last = ["up_split", 0]
    else:
        g["up_enc"] = {"class_type": "VAEEncode", "inputs": {"pixels": ["up_video", 0], "vae": ["up_vae", 0]}}
        last = ["up_enc", 0]
    for i in range(steppe_passes(up.scale)):
        g[f"up_steppe{i}"] = {"class_type": "SteppeUpscaleLatent", "inputs": {
            "upscaler": ["up_model", 0], "latent": last, "spatial": True, "temporal": False,
            "hff": -1.0, "guidance": 1.0, "steps": 0, "seed": seed + i}}
        last = [f"up_steppe{i}", 0]
    g.update({
        "up_dec": {"class_type": "VAEDecodeTiled", "inputs": {
            "samples": last, "vae": ["up_vae", 0], "tile_size": 512, "overlap": 64,
            "temporal_size": 64, "temporal_overlap": 8}},
        "up_fit": {"class_type": "ImageScale", "inputs": {
            "image": ["up_dec", 0], "upscale_method": "lanczos", "width": up.width,
            "height": up.height, "crop": "disabled"}},
        "up_finish": {"class_type": "SeriesmithFinishUpscale", "inputs": {
            "images": ["up_fit", 0], "source": ["up_video", 0], "chunk": 8, **up.finish_inputs()}},
        "up_save": {"class_type": "H3SaveUpscale", "inputs": {
            "images": ["up_finish", 0], "project_root": root,
            "source_mp4": rel(root, take.paths.mp4), "out_mp4": rel(root, take.paths.up_mp4),
            "fps": float((take.sidecar or {}).get("fps") or 24),
            "sidecar": rel(root, take.paths.up_sidecar), "encoder": up.encoder,
            **up.save_inputs()}},
    })
    return g


def ltx_graph(up: UpscaleJob) -> dict:
    """The LTX-2.5 detail pass (docs/LTX_UPSCALE.md): ComfyUI-LTXVideo's
    LTX-2.5_V2V_TiledFusion_Upscale.json flattened, with the take's frames held to
    8k+1 as the IC-LoRA's guide at the new size, 8 distilled steps over tiles that
    share one canvas, then finished against the take's frames (their colour and
    tone, as after SeedVR2), trimmed to its length and saved with its audio copied on."""
    take, root = up.take, up.root
    sc = take.sidecar or {}
    n = ltx_take_frames(take)
    t = ltx_tiling(int(sc.get("width") or up.width), int(sc.get("height") or up.height), n)
    files = {"unet": LTX_UNETS[0], "text": LTX_TEXT[0], "vae": LTX_VAE, **(up.ltx_files or {})}
    fps = float(sc.get("fps") or 24)
    seed = int(sc.get("seed") or 0) % (1 << 50)
    return {
        "up_video": {"class_type": "H3LoadTakeVideo", "inputs": {
            "project_root": root, "audio_file": "", "video_file": rel(root, take.paths.mp4),
            "frames": t["frames"]}},
        "up_unet": {"class_type": "UNETLoader", "inputs": {"unet_name": files["unet"],
                                                           "weight_dtype": "default"}},
        "up_lora": {"class_type": "LTXICLoRALoaderModelOnly", "inputs": {
            "model": ["up_unet", 0], "lora_name": up.ltx_lora, "strength_model": 1.0}},
        "up_clip": {"class_type": "CLIPLoader", "inputs": {"clip_name": files["text"], "type": "ltxv",
                                                           "device": "default"}},
        "up_vae": {"class_type": "VAELoader", "inputs": {"vae_name": files["vae"]}},
        "up_pos": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["up_clip", 0], "text": LTX_PROMPT}},
        "up_neg": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["up_clip", 0], "text": ""}},
        "up_cond": {"class_type": "LTXVConditioning", "inputs": {
            "positive": ["up_pos", 0], "negative": ["up_neg", 0], "frame_rate": fps}},
        "up_resize": {"class_type": "ImageScale", "inputs": {
            "image": ["up_video", 0], "upscale_method": "lanczos", "width": up.width,
            "height": up.height, "crop": "disabled"}},
        "up_empty": {"class_type": "EmptyLTXVLatentVideo", "inputs": {
            "width": up.width, "height": up.height, "length": t["frames"], "batch_size": 1}},
        # the guide encoded whole each window (a tiled encode imprints a grid);
        # streaming: a fresh encode per temporal window, and the plan the sampler reads
        "up_guide": {"class_type": "LTXAddVideoICLoRAGuide", "inputs": {
            "positive": ["up_cond", 0], "negative": ["up_cond", 1], "vae": ["up_vae", 0],
            "latent": ["up_empty", 0], "image": ["up_resize", 0], "frame_idx": 0, "strength": 1.0,
            "latent_downscale_factor": ["up_lora", 1], "crop": "disabled",
            "use_tiled_encode": False, "tile_size": 256, "tile_overlap": 64,
            "use_streaming": True, "tile_frames": t["window"]}},
        "up_ksel": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler"}},
        "up_sigmas": {"class_type": "ManualSigmas", "inputs": {"sigmas": LTX_SIGMAS}},
        "up_fuse": {"class_type": "LTXVTiledFusionSampler", "inputs": {
            "model": ["up_lora", 0], "positive": ["up_guide", 0], "negative": ["up_guide", 1],
            "latents": ["up_guide", 2], "sigmas": ["up_sigmas", 0], "sampler": ["up_ksel", 0],
            "seed": seed, "cfg": 1.0, "tile_width": t["tile_width"], "tile_height": t["tile_height"],
            "overlap_frac": t["overlap"], "blend_var": 0.05, "grid_cycle": 1,
            "tile_frames": t["window"], "vae": ["up_vae", 0], "canvas_device": "auto"}},
        "up_dec": {"class_type": "VAEDecodeTiled", "inputs": {
            "samples": ["up_fuse", 0], "vae": ["up_vae", 0], "tile_size": 512, "overlap": 64,
            "temporal_size": 128, "temporal_overlap": 32}},
        "up_finish": {"class_type": "SeriesmithFinishUpscale", "inputs": {
            "images": ["up_dec", 0], "source": ["up_video", 0], "chunk": 8, **up.finish_inputs()}},
        "up_keep": {"class_type": "ImageFromBatch", "inputs": {
            "image": ["up_finish", 0], "batch_index": 0, "length": n}},
        "up_save": {"class_type": "H3SaveUpscale", "inputs": {
            "images": ["up_keep", 0], "project_root": root,
            "source_mp4": rel(root, take.paths.mp4), "out_mp4": rel(root, take.paths.up_mp4),
            "fps": fps, "sidecar": rel(root, take.paths.up_sidecar), "encoder": up.encoder,
            **up.save_inputs()}},
    }


def pixel_graph(up: UpscaleJob) -> dict:
    """The pixel method: the take's frames through an upscale model, resized to
    the target size, saved with the take's audio copied on. No model of the
    take's target is loaded, so it works for any take."""
    take, root = up.take, up.root
    g = {"up_video": {"class_type": "H3LoadTakeVideo", "inputs": {
        "project_root": root, "audio_file": "",
        # on top of its existing upscale, or from the take
        "video_file": rel(root, take.paths.up_mp4 if up.previous else take.paths.mp4)}}}
    pixels = pixel_nodes(g, "up_model", "up_pixels", ["up_video", 0], up.pixel_model, up.width,
                         up.height, up.precision, up.finish_inputs(), compact=True)
    g.update({
        "up_save": {"class_type": "H3SaveUpscale", "inputs": {
            "images": pixels, "project_root": root,
            "source_mp4": rel(root, take.paths.mp4), "out_mp4": rel(root, take.paths.up_mp4),
            "fps": float((take.sidecar or {}).get("fps") or 24),
            "sidecar": rel(root, take.paths.up_sidecar), "encoder": up.encoder,
            **up.save_inputs()}},
    })
    return g


def not_ready(jobs: list[UpscaleJob], object_info: dict | None) -> list[str]:
    """Why this ComfyUI can't run these jobs ([] when it can)."""
    out = []
    choose_nodes(jobs, object_info)
    choose_vae(jobs, object_info)
    asked = {(j.target.id, j.upscaler_asked): j for j in jobs if j.method == "latent"}
    for j in asked.values():
        t = j.target
        r = upscale_readiness(t, object_info, j.upscaler_asked)
        if r and r["status"] == "not_ready":
            out += [m for m in (f"{t.short}: {x}" for x in r["missing"]) if m not in out]
    if object_info is not None:
        for j in jobs:
            if j.through_doc:
                out += [f"ComfyUI has no {c} node: update it" for c in ("ImageScale", "ImageFromBatch")
                        if c not in object_info]
                # the installed file of the model, as a render of it would choose
                entry = j.through_doc["shots"][0]
                r = model_files(j.target, j.take.pass_, object_info) or {}
                if r.get("blocked"):
                    out.append(f"{j.target.short}: its model isn't installed, so it can't re-sample {j.label}")
                elif (r.get("files") or {}).get("model"):
                    entry["model"] = r["files"]["model"]
    wants = {j.pixel_model for j in jobs if j.method == "pixel"}
    wants |= {j.then_model for j in jobs
              if j.method == "latent" and j.then_model and j.then_method == "pixel"}
    wants |= {j.pixel_model for j in jobs
              if j.method == "latent" and j.spec.get("mode") == PIXEL_REFINE}
    for j in jobs:
        spec = j.spec.get("windows") or {}
        if j.window and object_info is not None and windows_for(j.spec, object_info, j.windowing_asked) is None:
            pack = (spec.get("fallback") or spec).get("pack", "the node pack")
            how = (f"install {pack}" if j.windowing_asked == PACK or not spec.get("fallback")
                   else f"update ComfyUI to {spec.get('comfyui', 'the latest')} or later, or install {pack}")
            out.append(f"{j.label} is {take_seconds(j.take):.1f}s, longer than one "
                       f"{j.window:g}s window, and windowing it needs a node this ComfyUI doesn't have: "
                       f"{how}, or set the recipe's window to 0 to try one pass")
    sv2 = {j.seedvr2_model for j in jobs if j.method == "seedvr2"}
    sv2 |= {j.then_model for j in jobs if j.method == "latent" and j.then_method == "seedvr2"}
    for want in sorted(sv2):
        r = seedvr2_readiness(object_info, want)
        if r["status"] == "not_ready":
            out += [f"SeedVR2: {m}" for m in r["missing"]]
    if any(j.method == "steppe" for j in jobs):
        r = steppe_readiness(object_info)
        out += [f"Steppe: {m}" for m in r["missing"]]
        vaes = J.choices_in(object_info, "VAELoader", "vae_name") if object_info else None
        wan = STEPPE_VIDEO["wan"]["vae"]
        if vaes is not None and wan not in vaes and any(
                j.method == "steppe" and steppe_family(j.target) == "wan" for j in jobs):
            out.append(f"Steppe: {wan} in models/vae/")
    lj = [j for j in jobs if j.method == "ltx"]
    for want in sorted({j.ltx_lora for j in lj}):
        r = ltx_readiness(object_info, want)
        if r["status"] == "not_ready":
            out += [f"LTX detail pass: {m}" for m in r["missing"]]
    if lj and object_info is not None:
        # the base files this ComfyUI has (int8 or bf16), for the graph
        files = {k: v for k, v in ltx_files(object_info).items() if v}
        for j in lj:
            j.ltx_files = files
    for want in sorted(wants):
        r = pixel_readiness(object_info, want)
        if r["status"] == "not_ready":
            out += [f"pixel: {m}" for m in r["missing"]]
    return list(dict.fromkeys(out))


def graph_of(up: UpscaleJob, bases: dict, comfy_url: str) -> dict:
    """The graph that runs this upscale (a latent one reads its target's graph
    once per `bases`)."""
    if up.method == "pixel":
        return pixel_graph(up)
    if up.method == "seedvr2":
        return seedvr2_graph(up)
    if up.method == "ltx":
        return ltx_graph(up)
    if up.method == "steppe":
        return steppe_graph(up)
    if up.target.id not in bases:
        bases[up.target.id] = J.target_workflow(up.target, None, comfy_url)[0]
    return upscale_graph(bases[up.target.id], up)


def waits_for(up: UpscaleJob, queued: dict) -> str | None:
    """The queue job (of `queued`: shot -> job id) this upscale waits for: the
    previous shot's upscale it starts from (a continuity frame) or holds (a
    continuous: latent tail), when it was queued in the same run."""
    src = up.first_from or up.held_from
    return queued.get(src.shot) if src is not None else None


def describe(up: UpscaleJob) -> str:
    d = (f" -> {up.deliver[0]}x{up.deliver[1]} ({'cropped' if up.fit == 'crop' else 'padded'})"
         if up.deliver and tuple(up.deliver) != up.made_size else "")
    return _describe(up) + d + "".join(f"\n       note: {n}" for n in up.notes)


def _describe(up: UpscaleJob) -> str:
    if up.method == "steppe":
        return (f"Steppe ({up.steppe_model}, from its {'latent' if up.route == 'latent' else 'frames'}), "
                f"{up.scale:g}x -> {up.width}x{up.height}")
    if up.method == "ltx":
        return f"LTX-2.5 detail pass ({up.ltx_lora}), {up.scale:g}x -> {up.width}x{up.height}"
    if up.method == "seedvr2":
        on = " on its upscale" if up.previous else ""
        return f"SeedVR2 ({up.seedvr2_model}){on}, {up.scale:g}x -> {up.width}x{up.height}"
    if up.method == "pixel":
        on = " on its upscale" if up.previous else ""
        return f"pixel ({up.pixel_model}){on}, {up.scale:g}x -> {up.width}x{up.height}"
    then = (f", then {'SeedVR2 (' + up.then_model + ')' if up.then_method == 'seedvr2' else up.then_model}"
            f" {up.then_scale:g}x -> {up.made_size[0]}x{up.made_size[1]}"
            if up.then_model else "")
    through = f"through {up.target.short}, " if up.through_doc else ""
    return (f"{through}{up.route}, {up.scale:g}x -> {up.width}x{up.height}, from step {up.start_step}{then}")


def previous_summary(prev: dict) -> dict:
    """The parts of an upscale record that say what it was (for the next one's
    `on_upscale`), its own `on_upscale` kept, so a chain reads back in full."""
    keep = ("method", "route", "mode", "scale", "start_step", "pixel_model", "then_pixel",
            "deliver", "width", "height", "finished", "on_upscale")
    return {k: prev[k] for k in keep if prev.get(k) is not None}


def deliver_record(up: UpscaleJob) -> dict:
    """`deliver`: the size asked for, the fit, and what the last step made."""
    if not up.deliver:
        return {}
    return {"deliver": {"width": up.deliver[0], "height": up.deliver[1], "fit": up.fit,
                        "made": list(up.made_size)}}


def settings_of(up: UpscaleJob) -> dict:
    """What decides an upscale's picture, normalised (the record's `recipe`):
    method, scales, start, models, the then step, the finish, the size and fit.
    Not the route (latent or VAE: the same settings either way) or the
    encoder. Two upscales of a take with equal settings are the same recipe."""
    d: dict = {"method": up.method, "scale": up.scale}
    model = up.method == "pixel" or (up.method == "latent" and up.spec.get("mode") == PIXEL_REFINE)
    if up.method == "latent":
        d.update(mode=up.spec.get("mode", RESAMPLE), start_step=up.start_step)
        if up.through_doc:
            d["through"] = up.target.id
    if model:
        d["pixel_model"] = up.pixel_model
    if up.method == "seedvr2":
        d["seedvr2_model"] = up.seedvr2_model
    if up.method == "ltx":
        d["ltx_lora"] = up.ltx_lora
    if up.method == "steppe":
        d["steppe_model"] = up.steppe_model
    if up.then_model:
        d["then"] = {"method": up.then_method, "model": up.then_model, "scale": up.then_scale}
        model = model or up.then_method == "pixel"
    if model:
        d["precision"] = up.precision
    if up.method != "latent" or up.then_model or up.spec.get("mode") == PIXEL_REFINE:
        d["finish"] = up.finish_record()
    if up.previous:
        d["on_upscale"] = True
    d["size"] = list(up.out_size)
    if up.deliver:
        d["fit"] = up.fit
    if up.quality != "review":
        d["quality"] = up.quality
    if up.window:
        d["window"] = [up.window, up.window_overlap]
        if up.windowing_asked:
            d["windowing"] = up.windowing_asked
    if up.upscaler_asked:
        d["upscaler"] = up.upscaler_asked
    if up.first_from is not None:
        d["first_from"] = f"{up.first_from.shot} t{up.first_from.take:02d}"
    if up.held_from is not None:
        d["held_from"] = f"{up.held_from.shot} t{up.held_from.take:02d}"
    return d


settings_hash = T.settings_hash


def recipe_status(root: str, take: T.Take, recipe: dict | None = None,
                  shots: dict | None = None, rec: dict | None = None) -> str | None:
    """How a take's upscale stands against the master recipe: "same" (made with
    the settings the recipe gives it now), "different", "unknown" (made before
    upscales recorded their settings), or None (no upscale, or no recipe)."""
    rec = T.upscale_of(take) if rec is None else rec
    recipe = master_recipe(root) if recipe is None else recipe
    if not rec or not recipe:
        return None
    if not rec.get("recipe_hash"):
        return "unknown"
    try:
        job = plan_upscale(root, take, redo=True, **recipe_for(root, take, recipe, shots))
    except UpscaleError:
        return "different"
    if job.action == "error":
        return "different"
    return "same" if settings_hash(settings_of(job)) == rec["recipe_hash"] else "different"


def set_keep(take: T.Take, keep: bool) -> dict:
    """Mark (or unmark) a take's upscale Keep: nothing that redoes a cut's
    upscales wholesale (Master, --conform, the whole cut's redo) replaces it
    while it is fresh; naming the take does. UpscaleError without a finished one."""
    rec = T.upscale_of(take)
    if not rec or rec.get("status") != "ok":
        raise UpscaleError(f"{take.shot} t{take.take:02d} has no finished upscale to keep")
    T.update_sidecar(take.paths.up_sidecar, keep=bool(keep) or None)
    return T.upscale_of(take) or {}


def kept(take: T.Take, rec: dict | None = None) -> bool:
    """A fresh upscale marked Keep."""
    rec = T.upscale_of(take) if rec is None else rec
    return bool(rec and rec.get("keep") and rec.get("fresh"))


def nodes_used(up: UpscaleJob) -> dict | None:
    """The upscaler's and the windows' nodes this job's graph uses, for its record."""
    if up.spec.get("mode", RESAMPLE) != RESAMPLE:
        return None
    u = up.spec["upscaler"]
    out = {"upscaler": ((u.get("fallback") if up.upscaler_pack else None) or u)["class_type"]}
    if up.window:
        w = up.spec["windows"]
        out["windows"] = ((w.get("fallback") if up.windowing_pack else None) or w).get("class_type")
    return out


def queued_record(up: UpscaleJob) -> dict:
    s = settings_of(up)
    return {**_queued_record(up), "quality": up.quality, "recipe": s,
            "recipe_hash": settings_hash(s)}


def _queued_record(up: UpscaleJob) -> dict:
    if up.method == "ltx":
        sc = up.take.sidecar or {}
        t = ltx_tiling(int(sc.get("width") or up.width), int(sc.get("height") or up.height),
                       ltx_take_frames(up.take))
        return {"shot": up.shot, "take": up.take.take, "status": "queued", "queued": T.now(),
                "comfy_prompt_id": None, "target": up.target.id, "route": "ltx",
                "method": "ltx", "mode": "ltx", "scale": up.scale, "start_step": None,
                "steps": 8, "seed": sc.get("seed"),
                "upscaler": up.ltx_lora, "ltx_lora": up.ltx_lora,
                "ltx_files": dict(up.ltx_files) or None,
                "tiles": [t["tile_width"], t["tile_height"]], "window": t["window"],
                "encoder_asked": up.encoder, "finish": up.finish_record(),
                **deliver_record(up),
                "width": up.out_size[0], "height": up.out_size[1], **T.source_stamp(up.take.paths.mp4)}
    if up.method == "steppe":
        return {"shot": up.shot, "take": up.take.take, "status": "queued", "queued": T.now(),
                "comfy_prompt_id": None, "target": up.target.id, "route": up.route,
                "method": "steppe", "mode": "steppe", "scale": up.scale, "start_step": None,
                "steps": None, "seed": (up.take.sidecar or {}).get("seed"),
                "upscaler": up.steppe_model, "steppe_model": up.steppe_model,
                "passes": steppe_passes(up.scale), "encoder_asked": up.encoder,
                "finish": up.finish_record(), **deliver_record(up),
                "width": up.out_size[0], "height": up.out_size[1], **T.source_stamp(up.take.paths.mp4)}
    if up.method == "seedvr2":
        return {"shot": up.shot, "take": up.take.take, "status": "queued", "queued": T.now(),
                "comfy_prompt_id": None, "target": up.target.id, "route": "seedvr2",
                "method": "seedvr2", "mode": "seedvr2", "scale": up.scale, "start_step": None,
                "steps": 1, "seed": (up.take.sidecar or {}).get("seed"),
                "upscaler": up.seedvr2_model, "seedvr2_model": up.seedvr2_model,
                "color_correction": "lab", "encoder_asked": up.encoder,
                "finish": up.finish_record(),
                **({"on_upscale": previous_summary(up.previous)} if up.previous else {}),
                **deliver_record(up),
                "width": up.out_size[0], "height": up.out_size[1], **T.source_stamp(up.take.paths.mp4)}
    if up.method == "pixel":
        return {"shot": up.shot, "take": up.take.take, "status": "queued", "queued": T.now(),
                "comfy_prompt_id": None, "target": up.target.id, "route": "pixel",
                "method": "pixel", "mode": "pixel", "scale": up.scale, "start_step": None,
                "steps": None, "seed": None, "upscaler": up.pixel_model,
                "pixel_model": up.pixel_model, "precision": up.precision,
                "encoder_asked": up.encoder, "finish": up.finish_record(),
                # the chain: what the upscale it ran on was (so a later look can
                # tell "re-sample 2x, then pixel 2x"); the stamp stays the take's
                **({"on_upscale": previous_summary(up.previous)} if up.previous else {}),
                **deliver_record(up),
                "width": up.out_size[0], "height": up.out_size[1], **T.source_stamp(up.take.paths.mp4)}
    if up.spec.get("mode") == PIXEL_REFINE:
        upscaler = f"{up.pixel_model}, then the target's own sampler"
    elif up.spec.get("mode", RESAMPLE) == SECOND_STAGE:
        upscaler = f"{up.spec['upsampler']['class_type']} (the target's own second stage)"
    else:
        upscaler = upscaler_model(up.spec) or up.spec["upscaler"]["class_type"]
    return {"shot": up.shot, "take": up.take.take, "status": "queued", "queued": T.now(),
            "comfy_prompt_id": None, "target": up.target.id, "route": up.route,
            "method": "latent", "mode": up.spec.get("mode", RESAMPLE),
            "scale": up.scale, "start_step": up.start_step,
            "steps": schedule_steps(up.spec, int(J.built_values(up.through_doc["shots"][0], up.through_doc.get("defaults") or {})[2]
                                                 if up.through_doc else (up.take.sidecar or {}).get("steps") or 0)),
            "seed": up.through_doc["shots"][0].get("seed") if up.through_doc else (up.take.sidecar or {}).get("seed"),
            **({"through": up.target.id, "from_target": (up.take.sidecar or {}).get("target")} if up.through_doc else {}),
            "upscaler": upscaler, "upscaler_nodes": nodes_used(up), "encoder_asked": up.encoder,
            **({"video_vae": up.video_vae} if up.video_vae else {}),
            **({"precision": up.precision, "finish": up.finish_record()}
               if up.then_model or up.spec.get("mode") == PIXEL_REFINE else {}),
            **({"then_pixel": {"model": up.then_model, "scale": up.then_scale,
                               "from": [up.width, up.height],
                               **({"method": "seedvr2"} if up.then_method == "seedvr2" else {})}}
               if up.then_model else {}),
            **deliver_record(up),
            "width": up.out_size[0], "height": up.out_size[1], **T.source_stamp(up.take.paths.mp4)}


def start(up: UpscaleJob) -> None:
    T.write_json(up.take.paths.up_sidecar, queued_record(up))


def mark_queued(up: UpscaleJob, pid: str) -> None:
    T.record_queued(up.take.paths.up_sidecar, pid)


def mark_failed(up: UpscaleJob, why: str) -> None:
    T.record_failed(up.take.paths.up_sidecar, why)


def cut_takes(root: str, only: set[str] | None = None, take_n: int | None = None,
              pass_: str = PASS, include_out: bool = False) -> list:
    """(shot, Take | None, why) for each shot of the pass's cut (or `only`): the
    pick, else the latest usable take; `take_n` forces a number. A placeholder
    (a take from the other pass) is left out. A shot left out of the cut isn't
    listed unless `only` names it or `include_out`."""
    from seriesmith.assemble import choose_take
    # the built ids, as the editor's cut holds them: a multishot group is one
    entries = T.resolve_cut(T.load_cut(root), pass_, J.built_order(root, pass_))
    out = []
    for e in entries:
        if only is not None and e.shot not in only:
            continue
        if e.out and not include_out and only is None:
            continue
        if e.pass_ != pass_:
            out.append((e.shot, None, f"the cut uses its {e.pass_} take"))
            continue
        t, why = choose_take(root, e, None, take_n)
        out.append((e.shot, t, why))
    return out


def prune_latents(root: str, only: set[str] | None = None,
                  dry_run: bool = False, pass_: str = PASS) -> list[tuple[str, int, str]]:
    """Delete the latents nothing needs: of the pass's takes its cut doesn't use, and
    of takes with a fresh upscale (either can still be upscaled, through the
    VAE). Returns (path, bytes, why) for each; `dry_run` deletes nothing. The
    sidecar's `latent` goes with the file (and `latent_pruned` says when)."""
    # a shot left out keeps its pick's latent: it may come back
    picked = {shot: take.take for shot, take, _ in cut_takes(root, only, pass_=pass_,
                                                           include_out=True)
              if take is not None}
    out = []
    for shot in J.script_order(root):
        if only is not None and shot not in only:
            continue
        for t in T.list_takes(root, pass_, shot):
            if not os.path.isfile(t.paths.latent):
                continue
            up = T.upscale_of(t)
            why = ("not in the cut" if picked.get(shot) != t.take
                   else "upscaled" if up and up["fresh"] else None)
            if why is None:
                continue
            out.append((t.paths.latent, os.path.getsize(t.paths.latent), why))
            if not dry_run:
                os.remove(t.paths.latent)
                if t.sidecar is not None and "latent" in t.sidecar:
                    sc = dict(t.sidecar)
                    sc.pop("latent")
                    sc["latent_pruned"] = T.now()
                    T.write_json(t.paths.sidecar, sc)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="seriesmith upscale", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("episode", help="episode folder")
    ap.add_argument("--proxy", action="store_true", help="the proxy pass's takes and cut")
    ap.add_argument("--only", help="comma-separated shot ids")
    ap.add_argument("--take", type=int, help="this take number instead of the cut's")
    ap.add_argument("--redo", action="store_true", help="upscale again even if fresh")
    ap.add_argument("--scale", type=float, help="default: the target's (2)")
    ap.add_argument("--start-step", type=int,
                    help="where the re-sample starts, a step of the take's schedule "
                         "(default 7/8 of the way: step 7 of 8, which keeps the take's "
                         "performance; 6 or 5 of 8 add detail and change more)")
    ap.add_argument("--method", choices=METHODS,
                    help="latent (re-sample; the default where the target has one), pixel "
                         "(an upscale model over the frames; any target), seedvr2, ltx "
                         "(the LTX-2.5 detail pass; any target) or steppe (Steppe 2.0; H3 "
                         "and Wan 2.2 14B takes)")
    ap.add_argument("--ltx-lora", help="the LTX detail pass's IC-LoRA: refine (Refine Details, "
                                       "the default) or restore, or a LoRA file name")
    ap.add_argument("--pixel-model", help=f"the pixel method's model (default {DEFAULT_PIXEL_MODEL}), "
                                          f"or {VSR} for NVIDIA RTX Video Super Resolution "
                                          f"({VSR}:HIGHBITRATE_ULTRA, say, for another level)")
    ap.add_argument("--seedvr2-model", help="the SeedVR2 method's model: 7b (default) or 3b, or a file name")
    ap.add_argument("--steppe-model", help="the Steppe method's upscaler: fast (default) or base, "
                                           "or a file name")
    ap.add_argument("--encoder", choices=ENCODERS, default="auto",
                    help="auto: H.264, on the GPU (NVENC) up to 4096 wide, x264 past it; "
                         "nvenc forces the GPU (HEVC past 4096); x264 the CPU")
    ap.add_argument("--quality", choices=QUALITIES, default="review",
                    help="how the .up.mp4 is encoded: review (the default) or master "
                         "(x264 CRF 12, slower: for delivery)")
    ap.add_argument("--precision", choices=PRECISIONS, default="fp16",
                    help="the upscale model's precision (fp16: about twice as fast)")
    ap.add_argument("--no-frequency-split", dest="frequency_split", action="store_false",
                    help="a pixel model's colour and tone as it made them (default: the source's)")
    ap.add_argument("--keep-soft", type=float, default=0.0,
                    help="0-1: fade the model's invented detail where the source was soft")
    ap.add_argument("--grain", type=float, default=0.0,
                    help="film grain after a pixel model, 0-0.2 (0.02 is light)")
    ap.add_argument("--from-upscale", action="store_true",
                    help="the pixel method on the take's existing upscale (its .up.mp4 is the "
                         "input and is replaced): e.g. a re-sample first, pixel 2x later")
    ap.add_argument("--then-pixel", metavar="MODEL",
                    help="after a re-sample, an upscale model takes it on by --then-scale "
                         "(e.g. re-sample 2x then RealESRGAN_x2.pth: 4x)")
    ap.add_argument("--then-seedvr2", action="store_true",
                    help="after a re-sample, SeedVR2 (--seedvr2-model) takes it on by --then-scale, "
                         "instead of an upscale model")
    ap.add_argument("--then-scale", type=float, help="the --then-pixel step's scale (default 2)")
    ap.add_argument("--deliver", metavar="SIZE",
                    help="the upscale's exact size: 1080p, 1440p, 4k or WxH. The last pixel step "
                         "(pixel, SeedVR2, --then-pixel) is scaled to it, aspect kept, then --fit "
                         "crops or pads; a re-sample alone is resized to it")
    ap.add_argument("--fit", choices=FITS, default="crop",
                    help="when the take's aspect isn't the delivery's: crop (fill, trim the "
                         "overhang; the default) or pad (fit inside, black bars)")
    ap.add_argument("--detail", type=int, choices=DETAILS,
                    help="latent: start 0-2 steps earlier than the default (more detail, more change)")
    ap.add_argument("--upscaler", choices=(PACK,),
                    help="latent: the node pack's upscaler (LBH's, or its Plus) in place of ComfyUI's own")
    ap.add_argument("--windowing", choices=(PACK,),
                    help="latent: the node pack's windows (obvpm's) in place of ComfyUI's own")
    ap.add_argument("--vae", action="store_true",
                    help="encode the take's frames even if it kept a latent")
    ap.add_argument("--keep", action="store_true",
                    help="mark the upscales of these takes (--only / --take) Keep: nothing that "
                         "redoes the cut's upscales wholesale replaces them")
    ap.add_argument("--unkeep", action="store_true", help="clear Keep on these takes' upscales")
    ap.add_argument("--recipe", action="store_true",
                    help="each take by the series config's upscale.master recipe (its target's "
                         "section, its shot's override); the method and size flags are ignored")
    ap.add_argument("--check", action="store_true", help="list the jobs, queue nothing")
    ap.add_argument("--prune-latents", action="store_true",
                    help="delete the latents of the pass's takes its cut doesn't use, and of takes "
                         "whose upscale is fresh (with --check: only list them)")
    ap.add_argument("--comfy", default="http://127.0.0.1:8188")
    ap.add_argument("--backend", default=None,
                    help="where they run (default local: this machine's ComfyUI, through "
                         "comfy-api-proxy)")
    ap.add_argument("--timeout", type=int, default=3600)
    args = ap.parse_args(argv)

    root = os.path.abspath(args.episode)
    TG.add_thread_root(root)
    only = {s.strip() for s in args.only.split(",")} if args.only else None
    pass_ = "proxy" if args.proxy else PASS
    if args.prune_latents:
        gone = prune_latents(root, only, dry_run=args.check, pass_=pass_)
        for path, _, why in gone:
            print(f"  {'-' if args.check else 'x'}  {rel(root, path)}  ({why})")
        mb = sum(n for _, n, _ in gone) / 1e6
        print(f"\n  {len(gone)} latent(s), {mb:.1f} MB"
              + (" would be deleted" if args.check else " deleted"))
        return 0
    if args.keep or args.unkeep:
        for shot, take, why in cut_takes(root, only, args.take, pass_=pass_):
            if take is None:
                print(f"  -  {shot}: {why}")
                continue
            try:
                set_keep(take, args.keep)
                print(f"  {'kept' if args.keep else 'unkept'}  {shot} t{take.take:02d}")
            except UpscaleError as e:
                print(f"  !! {e}")
        return 0
    jobs = []
    recipe = master_recipe(root) if args.recipe else None
    if args.recipe and not recipe:
        print("  !! the series config has no upscale.master recipe")
        return 2
    for shot, take, why in cut_takes(root, only, args.take, pass_=pass_):
        if take is None:
            print(f"  -  {shot}: {why}")
            continue
        if recipe:
            try:
                up = plan_upscale(root, take, redo=args.redo, respect_keep=only is None,
                                  **recipe_for(root, take, recipe))
            except UpscaleError as e:
                print(f"  !! {shot} t{take.take:02d}: {e}")
                continue
        else:
            up = plan_upscale(root, take, scale=args.scale, start_step=args.start_step,
                              route="vae" if args.vae else None, redo=args.redo,
                              respect_keep=only is None and args.take is None,
                              method=args.method, pixel_model=args.pixel_model, detail=args.detail,
                              then_model=args.then_pixel, then_scale=args.then_scale,
                              then_method="seedvr2" if args.then_seedvr2 else None,
                              from_upscale=args.from_upscale, encoder=args.encoder,
                              precision=args.precision, frequency_split=args.frequency_split,
                              keep_soft=args.keep_soft, grain=args.grain,
                              seedvr2_model=args.seedvr2_model, ltx_lora=args.ltx_lora,
                              steppe_model=args.steppe_model, deliver=args.deliver, fit=args.fit,
                              quality=args.quality, upscaler=args.upscaler, windowing=args.windowing)
        mark = {"upscale": "..", "skip": "= ", "error": "!!"}[up.action]
        what = describe(up) if up.action == "upscale" else up.why
        print(f"  {mark} {up.label}: {what}")
        jobs.append(up)
    todo = [j for j in jobs if j.action == "upscale"]
    print(f"\n  {len(todo)} to upscale")
    if args.check or not todo:
        return 0

    comfy = J.Comfy(args.comfy)
    try:
        info = comfy.object_info()
    except Exception as e:
        print(f"  !! cannot reach ComfyUI at {args.comfy}: {e}")
        return 1
    missing = not_ready(todo, info)
    if missing:
        print("  !! this ComfyUI can't run these upscales:")
        for m in missing:
            print(f"       {m}")
        return 1
    from seriesmith import finishing as F
    from seriesmith import runner as RN
    try:
        runner = RN.cli_runner(args.backend)
    except ValueError as e:
        print(f"  !! {e}")
        return 1
    bases: dict = {}
    done = failed = 0
    t_all = time.time()
    for up in todo:
        t0 = time.time()
        try:
            g = graph_of(up, bases, args.comfy)
            start(up)
            qid = runner.enqueue_finish(F.of_upscale(up, g), args.backend or "local")
            if RN.wait(runner.queue, [qid], args.timeout)[qid] == "timeout":
                raise RuntimeError(f"not done after {args.timeout}s (cancelled)")
            rec = T.upscale_of(up.take) or {}
            if rec.get("status") != "ok":
                raise RuntimeError(rec.get("save_notes") or "the upscale wasn't written")
            done += 1
            print(f"  -> {up.take.paths.up_mp4}  [{time.time() - t0:.1f}s]", flush=True)
        except Exception as e:
            failed += 1
            if os.path.isfile(up.take.paths.up_sidecar):
                mark_failed(up, str(e)[:800])
            print(f"  !! {up.label}: {e}", flush=True)
    print(f"\n  done in {time.time() - t_all:.0f}s: {done} upscaled"
          + (f", {failed} failed" if failed else "") + "\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
