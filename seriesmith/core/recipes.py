"""
recipes -- the series config's `upscale.master` and `post.master`: their fields,
the values each takes, and what's wrong with one, for the build's warnings.

Standard library only, so the script-writing skill's copy of the build checks them
too; `upscale` and `post` take these from here and do the work.
"""
from __future__ import annotations

import re


# ---------------------------------------------------------------------------
# upscale.master
# ---------------------------------------------------------------------------

class UpscaleError(ValueError):
    pass


PACK = "pack"       # a recipe's `upscaler` / `windowing`: the target's fallback node pack, asked for

# delivery sizes by name (`deliver`); any "WxH" is taken too
DELIVER = {"1080p": (1920, 1080), "1440p": (2560, 1440), "4k": (3840, 2160)}
FITS = ("crop", "pad")


def parse_deliver(v) -> tuple | None:
    """(W, H) from "1080p" / "1440p" / "4k" / "WxH", None from None or ""."""
    if v in (None, ""):
        return None
    if isinstance(v, (list, tuple)) and len(v) == 2:
        w, h = v
    elif str(v).lower() in DELIVER:
        return DELIVER[str(v).lower()]
    else:
        m = re.fullmatch(r"\s*(\d+)\s*[xX×]\s*(\d+)\s*", str(v))
        if not m:
            raise UpscaleError(f"deliver {v!r}: it's 1080p, 1440p, 4k or WxH")
        w, h = m.groups()
    w, h = int(w), int(h)
    if w % 2 or h % 2 or not (64 <= w <= 8192 and 64 <= h <= 8192):
        raise UpscaleError(f"deliver {w}x{h}: both sides even, 64 to 8192")
    return (w, h)


AUTO = "auto"                           # a recipe's `scale`: the smallest that covers `deliver`
UPSCALE_METHODS = ("latent", "pixel", "seedvr2", "ltx", "steppe")
# Steppe 2.0's video upscalers (upscale.STEPPE_VIDEO): fast (one-step for Wan, four-step for H3)
# or base; or a file name
STEPPE_CHOICES = ("fast", "base")

# SeedVR2's files, as ComfyUI's own templates record them (upscale: the rest)
SEEDVR2_MODELS = {"7b": "seedvr2_7b_int8_convrot.safetensors",
                  "3b": "seedvr2_3b_int8_convrot.safetensors"}
SEEDVR2_DEFAULT = "7b"


def seedvr2_file(name: str | None) -> str:
    """A SeedVR2 model: "7b" / "3b", or a file name as it is."""
    name = name or SEEDVR2_DEFAULT
    return SEEDVR2_MODELS.get(name, name)


DEFAULT_PIXEL_MODEL = "RealESRGAN_x2.pth"
# auto: the GPU's NVENC when ffmpeg has it (H.264 up to 4096 wide, HEVC above),
# else x264; nvenc forces it (fails without); x264 forces the CPU encoder
ENCODERS = ("auto", "nvenc", "x264")
# the upscale model's precision: fp16 (autocast; about twice as fast) or fp32
PRECISIONS = ("fp16", "fp32")
DETAILS = (0, 1, 2)                     # steps earlier than the default start
MAX_SCALE = 4.0                         # the H3 latent upscaler's limit; the pixel method's too

# the whole master's (one size, one encoding)
UPSCALE_GLOBAL = ("deliver", "fit", "quality", "encoder")
# a target section's, or a shot's
UPSCALE_FIELDS = ("method", "through", "scale", "detail", "start_step", "vae", "pixel_model",
                  "seedvr2_model", "ltx_lora", "steppe_model", "then", "then_scale", "precision",
                  "frequency_split", "keep_soft", "grain", "window", "upscaler", "windowing")
WINDOW_RANGE = (2.0, 30.0)          # a re-sample window, seconds (0: off)
QUALITIES = ("review", "master")


def check_upscale(recipe) -> list[str]:
    """What's wrong with a series config's `upscale.master` ([]: nothing), for
    the build's warnings. Model files aren't checked here: readiness does that
    against the running ComfyUI when an upscale is queued."""
    if recipe is None:
        return []
    if not isinstance(recipe, dict):
        return ["series.json upscale.master is not an object"]
    out = []
    known = set(UPSCALE_GLOBAL) | {"targets", "finish", "_note"}
    for k in sorted(set(recipe) - known):
        out.append(f"series.json upscale.master.{k}: not a recipe field "
                   f"({', '.join(sorted(known - {'_note'}))})")
    try:
        parse_deliver(recipe.get("deliver"))
    except UpscaleError as e:
        out.append(f"series.json upscale.master: {e}")
    if recipe.get("fit", "crop") not in FITS:
        out.append(f"series.json upscale.master.fit {recipe['fit']!r}: it's crop or pad")
    if recipe.get("quality", "review") not in QUALITIES:
        out.append(f"series.json upscale.master.quality {recipe['quality']!r}: it's review or master")
    if recipe.get("encoder", "auto") not in ENCODERS:
        out.append(f"series.json upscale.master.encoder {recipe['encoder']!r}: it's "
                   f"{', '.join(ENCODERS)}")
    targets = recipe.get("targets")
    if not isinstance(targets, dict) or not targets:
        out.append("series.json upscale.master.targets: give at least one target section "
                   "(an id or a glob such as \"minimax_h3_*\", or \"*\")")
        targets = {}
    sections = [(f"targets.{k}", v) for k, v in targets.items()]
    if "finish" in recipe:
        sections.append(("finish", recipe["finish"]))
    for where, sec in sections:
        if not isinstance(sec, dict):
            out.append(f"series.json upscale.master.{where} is not an object")
            continue
        out += [f"series.json upscale.master.{where}: {m}" for m in check_upscale_fields(sec)]
    return out


def check_upscale_fields(sec: dict) -> list[str]:
    """What's wrong with one recipe section or per-shot recipe."""
    out = []
    for k in sorted(set(sec) - set(UPSCALE_FIELDS) - {"_note"}):
        out.append(f"{k} is not a recipe field")
    if sec.get("method", "latent") not in UPSCALE_METHODS:
        out.append(f"method {sec['method']!r}: it's {', '.join(UPSCALE_METHODS)}")
    if sec.get("scale") == AUTO and (sec.get("method", "latent") != "latent" or sec.get("then")):
        out.append('scale "auto": only for a re-sample alone (method latent, no then)')
    for k, lo, hi in (("scale", 1, MAX_SCALE), ("then_scale", 1, MAX_SCALE)):  # "auto" above
        v = sec.get(k)
        if k == "scale" and v == AUTO:
            continue
        if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not lo < v <= hi):
            out.append(f"{k} {v!r}: more than {lo:g}, up to {hi:g}")
    if sec.get("detail") not in (None, *DETAILS):
        out.append(f"detail {sec['detail']!r}: it's 0, 1 or 2")
    if sec.get("precision", "fp16") not in PRECISIONS:
        out.append(f"precision {sec['precision']!r}: it's fp16 or fp32")
    for k, hi in (("keep_soft", 1.0), ("grain", 0.2)):
        v = sec.get(k)
        if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= hi):
            out.append(f"{k} {v!r}: 0 to {hi:g}")
    if sec.get("through") is not None and not isinstance(sec["through"], str):
        out.append(f"through {sec['through']!r}: it's a video model's id")
    if sec.get("through") and sec.get("method", "latent") != "latent":
        out.append("through: only for a re-sample (method latent)")
    if sec.get("then") and sec.get("method", "latent") != "latent":
        out.append("then: only after a re-sample (method latent)")
    if sec.get("ltx_lora") is not None and (not isinstance(sec["ltx_lora"], str) or not sec["ltx_lora"]):
        out.append(f"ltx_lora {sec['ltx_lora']!r}: refine, restore or a LoRA file name")
    if sec.get("steppe_model") is not None and (not isinstance(sec["steppe_model"], str)
                                                or not sec["steppe_model"]):
        out.append(f"steppe_model {sec['steppe_model']!r}: fast, base or a Steppe upscaler's file name")
    w = sec.get("window")
    if w is not None and (isinstance(w, bool) or not isinstance(w, (int, float))
                          or not (w == 0 or WINDOW_RANGE[0] <= w <= WINDOW_RANGE[1])):
        out.append(f"window {w!r}: 0 (off), or {WINDOW_RANGE[0]:g} to {WINDOW_RANGE[1]:g} seconds")
    for k in ("upscaler", "windowing"):
        if sec.get(k) not in (None, PACK):
            out.append(f"{k} {sec[k]!r}: \"{PACK}\" for the node pack; leave it out for ComfyUI's own")
    return out


# ---------------------------------------------------------------------------
# post.master
# ---------------------------------------------------------------------------

class PostError(ValueError):
    pass


POST_METHODS = ("pixel", "seedvr2", "supir")
# production: chosen on ep01 (2026-10-06). 7B was cleaner than 3B and no slower
# (2.9 min against 4.4 for a 5 s shot at 1080p); fixed 61-frame chunks with a
# 6-frame crossfade drifted least, and auto chunks follow the free VRAM, so a
# redo would split the shot elsewhere
TIERS = {
    "draft":      {"method": "pixel"},
    "production": {"method": "seedvr2", "seedvr2_model": "7b", "chunk": "fit", "overlap": "fit"},
    "cinematic":  {"method": "supir", "strength": 0.2},
}
NONE = ("none", "off")

# SUPIR's defaults (post: the rest of its setup)
SUPIR_MODEL = "SUPIR-v0F_fp16.safetensors"
SUPIR_CHECKPOINT = "sd_xl_base_1.0_0.9vae.safetensors"
SUPIR_PROMPT = ("cinematic film still, high quality, highly detailed, sharp focus, "
                "natural skin texture, fine film grain")
SUPIR_STEPS = 10
SUPIR_CFG = 4.0
SUPIR_BATCH = 2
STRENGTH = (0.05, 0.5)                   # SUPIR's denoise: a clean-up, not a redraw
BLUR = (0.0, 1.0)

# the face pass's (post: the rest of it)
FACES_DENOISE = (0.05, 0.6)          # the scheduler's; a small face gets all of it, a 120 px one 0.35x
FACES_DEFAULT = {"denoise": 0.4}
FACES_FIELDS = ("denoise", "subjects")

POST_FIELDS = ("enhance", "faces", "motion_blur")
ENHANCE_FIELDS = ("method", "pixel_model", "seedvr2_model", "chunk", "overlap", "strength",
                  "supir_model",
                  "checkpoint", "steps", "cfg", "prompt", "batch", "restore_cfg",
                  "frequency_split", "keep_soft", "grain")


def resolve_enhance(enhance) -> dict | None:
    """A tier name, a method name, a dict (`tier` or `method` plus fields) or
    None / "none": the enhance step with every field filled in, or None."""
    if enhance is None or enhance in NONE or enhance == {}:
        return None
    if isinstance(enhance, str):
        enhance = {"tier": enhance} if enhance in TIERS else {"method": enhance}
    if not isinstance(enhance, dict):
        raise PostError(f"enhance {enhance!r}: a tier ({', '.join(TIERS)}), a method "
                        f"({', '.join(POST_METHODS)}) or an object")
    e = dict(enhance)
    tier = e.pop("tier", None)
    if tier is not None:
        if tier not in TIERS:
            raise PostError(f"enhance tier {tier!r}: it's {', '.join(TIERS)}")
        e = {**TIERS[tier], **e}
    bad = sorted(set(e) - set(ENHANCE_FIELDS) - {"_note"})
    if bad:
        raise PostError(f"enhance: not a field: {', '.join(bad)}")
    m = e.get("method")
    if m not in POST_METHODS:
        raise PostError(f"enhance method {m!r}: it's {', '.join(POST_METHODS)}")
    out = {"method": m, "frequency_split": bool(e.get("frequency_split", True)),
           "keep_soft": float(e.get("keep_soft", 0.0)), "grain": float(e.get("grain", 0.0))}
    if tier:
        out["tier"] = tier
    if m == "pixel":
        out["pixel_model"] = e.get("pixel_model") or DEFAULT_PIXEL_MODEL
    elif m == "seedvr2":
        out["seedvr2_model"] = seedvr2_file(e.get("seedvr2_model"))
        # fixed chunks: auto sizes them to the free VRAM, so a redo can split the
        # shot elsewhere and a face shift at different frames
        chunk, overlap = e.get("chunk", 0), e.get("overlap", 2)
        if chunk != "fit":
            chunk = int(chunk)
            if chunk and (chunk < 5 or (chunk - 1) % 4):
                raise PostError(f"SeedVR2 chunk {chunk}: 0 (auto), \"fit\" or a 4n+1 frame "
                                f"count (41, 49, 61...)")
        if overlap != "fit":
            try:
                overlap = int(overlap)
            except (TypeError, ValueError):
                overlap = -1
            if not 0 <= overlap <= 16:
                raise PostError(f"SeedVR2 overlap {overlap}: \"fit\" or 0 to 16 latent frames")
        if chunk:
            out["chunk"] = chunk
        if overlap != 2:
            out["overlap"] = overlap
    else:
        s = float(e.get("strength", 0.2))
        if not STRENGTH[0] <= s <= STRENGTH[1]:
            raise PostError(f"SUPIR strength {s:g}: {STRENGTH[0]:g} to {STRENGTH[1]:g} "
                            f"(a clean-up, not a redraw)")
        out.update(strength=s, supir_model=e.get("supir_model") or SUPIR_MODEL,
                   checkpoint=e.get("checkpoint") or SUPIR_CHECKPOINT,
                   steps=int(e.get("steps", SUPIR_STEPS)), cfg=float(e.get("cfg", SUPIR_CFG)),
                   prompt=e.get("prompt") or SUPIR_PROMPT,
                   batch=max(1, int(e.get("batch", SUPIR_BATCH))),
                   # SUPIR's pull toward the input; 0 skips its extra VAE round trip
                   restore_cfg=float(e.get("restore_cfg", 4.0)))
    return out


def check_blur(v) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not BLUR[0] <= v <= BLUR[1]:
        raise PostError(f"motion_blur {v!r}: {BLUR[0]:g} to {BLUR[1]:g} of the frame interval "
                        f"(0.5 is a 180-degree shutter)")
    return float(v)


def resolve_faces(faces) -> dict | None:
    """True / "on", an object (`denoise`, `subjects`), or None / False / "none":
    the face step with every field filled in, or None."""
    if faces is None or faces is False or faces in NONE or faces == {}:
        return None
    if faces is True or faces == "on":
        faces = {}
    if not isinstance(faces, dict):
        raise PostError(f"faces {faces!r}: true, false or an object (denoise, subjects)")
    bad = sorted(set(faces) - set(FACES_FIELDS) - {"_note"})
    if bad:
        raise PostError(f"faces: not a field: {', '.join(bad)}")
    d = faces.get("denoise", FACES_DEFAULT["denoise"])
    if isinstance(d, bool) or not isinstance(d, (int, float)) or not FACES_DENOISE[0] <= d <= FACES_DENOISE[1]:
        raise PostError(f"faces denoise {d!r}: {FACES_DENOISE[0]:g} to {FACES_DENOISE[1]:g} (H3's "
                        f"shifted schedule: 0.4 redraws a small face, more moves the head)")
    out: dict = {"denoise": float(d)}
    subs = faces.get("subjects")
    if subs is not None:
        if not isinstance(subs, list) or not all(isinstance(s, str) and s for s in subs):
            raise PostError("faces subjects: a list of subject ids (the shot's characters by default)")
        out["subjects"] = list(subs)
    return out


def check_post(recipe) -> list[str]:
    """What's wrong with a series config's `post.master` ([]: nothing)."""
    if recipe is None:
        return []
    if not isinstance(recipe, dict):
        return ["series.json post.master is not an object"]
    out = []
    known = set(POST_FIELDS) | {"encoder", "quality", "_note"}
    for k in sorted(set(recipe) - known):
        out.append(f"series.json post.master.{k}: not a post field "
                   f"({', '.join(sorted(known - {'_note'}))})")
    try:
        resolve_enhance(recipe.get("enhance"))
    except PostError as e:
        out.append(f"series.json post.master: {e}")
    try:
        check_blur(recipe.get("motion_blur", 0.0))
    except PostError as e:
        out.append(f"series.json post.master: {e}")
    try:
        resolve_faces(recipe.get("faces"))
    except PostError as e:
        out.append(f"series.json post.master: {e}")
    return out
