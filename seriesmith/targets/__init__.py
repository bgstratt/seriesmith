"""
targets — everything model-specific, one folder per model.

    targets/<kind>/<id>/target.json   data: template, recipe, binding, presets
    targets/<kind>/<id>/*.py          code: the prompt writer and the compile
    targets/<kind>/<id>/workflow.json the ComfyUI graph the binding patches

`kind` is "video" (a shot model: story IR -> shotlist entries), "image" (a
reference model: a ref request -> a picture), "audio" (a voice model: a
voice ref -> a wav), "music" (a score model: a cue -> a wav; docs/SOUND.md), "ambience"
(a place's words -> its ambience bed, a wav: docs/SOUND.md phase 3) or "foley" (a take's
picture -> its effects, a wav: docs/SOUND.md phase 4). The core (core, build,
jobs, refs, the routes) only talks to a target through this module:

    load_target(id)            -> Target            (cached; TargetError if unknown)
    list_targets(kind=None)    -> [Target]          (video, then image; by id)
    episode_target(story, series_cfg) -> Target     (validates target:/profile:)
    shot_targets(story, series_cfg)   -> {shot id: target id}
    episode_targets(story, series_cfg) -> [(Target, shot ids)]  (how a build splits)

A Target has four parts:

    template   legal lengths and sizes: snap(frames), frames(seconds, fps),
               validate_size(w, h)
    recipe     how subjects, plates and voices become inputs (target.json
               "recipe"; the packing itself is the target's code)
    binding    the workflow file, the loader/saver node classes, and which
               node widget takes the model, LoRAs, steps and seed
    presets    "final" / "proxy": model, lora, steps, width, height
    models     the model family each model param needs ({"family", "patterns"});
               check_model(target, param, file, ...) checks a file by name, then
               by its safetensors header (targets/modelid.py)

and, for a video target, the code behind it:

    compile_episode(story, series_cfg, pass_, only=None) -> (shotlist doc, report)
    compile(shot_ir, series_cfg, preset, ctx)       -> one shotlist entry
    required_refs(shot_ir, series_cfg)              -> [RefRequest]
    ref_slots(doc, shot)                            -> what the loader reads
    compile_without(story, series_cfg, pass_, entry, missing)   (optional)
                                                    -> the entry without some refs
    patch_graph(graph, job, inputs)                 (optional) graph surgery the
                                                    binding's data can't express
                                                    (LTX: keyframe conditioning)
    stage_inputs(job, comfy)                        (optional) inputs the target
                                                    makes at queue time (the
                                                    ingredients reference sheet)

or, for an image target:

    ref_prompt(request, series_cfg)                 -> the wording of one ref

or, for a music target (targets/music/common.py):

    cue_prompt(cue)                                 -> {"prompt", "negative", "values"}
    cue_graph(graph, plan, values, audio)           (optional) graph surgery for a
                                                    cue's theme (YuE2: the planner
                                                    replaced; ACE-Step: its timbre)

or, for an ambience target (targets/ambience/common.py):

    ambience_prompt(words, seconds)                 -> {"prompt", "negative", "values"}

or, for a foley target (targets/foley/common.py):

    foley_prompt(text, video)                       -> {"prompt", "negative", "values"}

or, for an audio target:

    voice_prompt(name, voice, design, line, seconds) -> the brief for one voice
    patch_graph(graph, job, inputs)                 (optional) the reference-audio
                                                    chain, when the ref has a
                                                    sample to copy

Render settings (model, LoRAs, steps, target) layer, later wins:

    target preset -> the series config's pass block (`series` / `proxy`)
      -> sequence profile -> sequence lines -> shot profile -> shot lines
      -> overrides.json -> the request (CLI flags / redo dialog)

A profile is a named bundle in the series config's `profiles` block, picked
with `profile:` on a sequence or a shot. It sits just below the explicit lines
at the level that names it, so `profile: dialogue_close` plus `steps: 9` on a
shot renders dialogue_close's model at 9 steps.

Stdlib only.
"""
from __future__ import annotations

import contextlib
import contextvars
import copy
import functools
import importlib
import json
import math
import os
import re
import threading
import time
from dataclasses import dataclass, field

from . import modelid
from seriesmith.core import fileio as F
from seriesmith.core import framing
from seriesmith.core import ir
from seriesmith.core import paths as P

HERE =os.path.dirname(os.path.abspath(__file__))
KINDS = ("video", "image", "audio", "music", "ambience", "foley")
TIERS = ("required", "accelerator", "optional")
DEFAULT_VIDEO_TARGET = "minimax_h3_ref2va"
DEFAULT_IMAGE_TARGET = "krea2"
DEFAULT_AUDIO_TARGET = "ltx2_voice"
# a dub track's model when the series names none of its own (jobs.VOICE_TARGET; measured
# live 2026-10-28: the line word for word in the speaker's voice at 64x64)
DEFAULT_DUB_TARGET = "minimax_h3_ref2va"
DEFAULT_MUSIC_TARGET = "stable_audio3"
DEFAULT_AMBIENCE_TARGET = "sa3_sfx_ambience"
DEFAULT_FOLEY_TARGET = "h3_foley"
DEFAULT_TARGETS = {"video": DEFAULT_VIDEO_TARGET, "image": DEFAULT_IMAGE_TARGET,
                   "audio": DEFAULT_AUDIO_TARGET, "music": DEFAULT_MUSIC_TARGET,
                   "ambience": DEFAULT_AMBIENCE_TARGET, "foley": DEFAULT_FOLEY_TARGET}
PASSES = ("final", "proxy")
# Where a job can run (docs/DESIGN.md, "Backends"): your own ComfyUI, Comfy
# Cloud, a Comfy API deployment of the target's workflow, or a hosted model
# through Comfy Router.
# `api` is a provider of the user's own (providers.py, backends/http.py): "api:<provider>".
BACKENDS = ("local", "cloud", "deployment", "router", "api")


def is_hosted(spec: dict) -> bool:
    """Whether a target.json is a hosted model, rendered by a call rather than a workflow.
    Ask this rather than looking for its block: where a model is hosted can change, and
    what follows from being hosted (no workflow, no model files) doesn't."""
    return spec.get("router") is not None or spec.get("api") is not None


def runs_partner(target) -> bool:
    """Whether a target's own workflow runs a Comfy partner node (`"_meta": {"partner":
    true}`, backends.partner): a local job that's paid per run, on the Comfy API key."""
    b = (target.spec.get("binding") or {}) if target is not None else {}
    if not b.get("workflow"):
        return False
    path = os.path.join(target.folder, b["workflow"])
    try:
        with open(path, encoding="utf-8") as fh:
            graph = json.load(fh)
    except (OSError, ValueError):
        return False
    return any(isinstance(v, dict) and (v.get("_meta") or {}).get("partner") for v in graph.values())


def hosted_block(spec: dict) -> dict:
    """The block of a target.json saying how its hosted model is called (its model id,
    its fixed arguments, where each value goes): {} when it has none."""
    block = spec.get("router") if spec.get("router") is not None else spec.get("api")
    return block if isinstance(block, dict) else {}


def _service_json(service: str) -> dict:
    """What a model's listing says of the provider of the user's own that runs it: its id, its name,
    and whether its speakers can be listed. {} for a model that has none."""
    if not service:
        return {}
    from seriesmith import providers as PR
    d = PR.definitions().get(service) or {}
    return {"service": service, "service_label": d.get("label") or service,
            **({"service_voices": True} if PR.voices_of(d) else {})}


def service_of(spec: dict) -> str:
    """The provider of the user's own a target.json names ("": none; it's on Router or local)."""
    block = spec.get("api")
    return str(block.get("service") or "") if isinstance(block, dict) else ""


def billing(target) -> str | None:
    """Where a render on `target` is billed, in words, or None when it isn't (your own GPU):
    a hosted model (Comfy Router, or a provider of the user's), or a workflow that runs a Comfy
    partner node. What the editor shows before it sends one."""
    if target is None:
        return None
    name = target.short or target.label
    if is_hosted(target.spec):
        service = service_of(target.spec)
        if service:
            from seriesmith import providers as PR
            who = (PR.definitions().get(service) or {}).get("label") or service
            return f"{name} runs on {who}: each take is billed to your account there"
        return f"{name} runs on Comfy Router: each take is billed to your Comfy account"
    if runs_partner(target):
        return f"{name} runs a Comfy partner node: each take is billed to your Comfy account"
    return None
# A target that renders a ComfyUI workflow runs where that workflow can: your
# own ComfyUI, Comfy Cloud (with Cloud's own nodes in place of seriesmith's:
# seriesmith/cloud.py; what Cloud hasn't, it says when the job starts), or a
# deployment built from it.
GRAPH_BACKENDS = ("local", "cloud", "deployment")


class TargetError(ValueError):
    """An unknown target, or one used for something it can't do."""


# ---------------------------------------------------------------------------
# the parts
# ---------------------------------------------------------------------------

class Template:
    """Legal lengths and sizes. `frames` is a grid of `step * k + base`
    frames, capped at `max`; `size_multiple` applies to width and height.

    `fps` is a number, or "series": the target renders at whatever the series
    config's `series.fps` says (fps_for). `max_size` caps the picture:
    {"long_side": n} and/or {"pixels": n}. `size_fit` is how a size that isn't
    legal is treated: "error" (the default; the build names the nearest legal
    sizes) or "snap" (rounded down to the multiple, then shrunk under the
    maximum, keeping the aspect ratio; fit_size). `sizes`, when given, is the
    only sizes the model takes ([[1280, 720], ...]): a size is fitted to the
    nearest of them in shape, then in area (seriesmith.limits edits it)."""

    def __init__(self, spec: dict, short: str):
        fr = spec.get("frames") or {"step": 1, "base": 1, "max": 1 << 30}
        self.step, self.base, self.max = int(fr["step"]), int(fr["base"]), int(fr["max"])
        raw_fps = spec.get("fps", 24)
        self.fps_from_series = raw_fps == "series"
        self.fps = float(spec.get("default_fps", 24) if self.fps_from_series else raw_fps)
        self.size_multiple = int(spec.get("size_multiple", 1))
        self.max_size = dict(spec.get("max_size") or {})
        self.size_fit = spec.get("size_fit", "error")
        self.sizes = [(int(w), int(h)) for w, h in (spec.get("sizes") or [])]
        self.short = short
        self.spec = spec

    def fps_for(self, series_cfg: dict | None) -> float:
        """The frame rate this target renders at for a series."""
        if self.fps_from_series:
            return float(((series_cfg or {}).get("series") or {}).get("fps", self.fps))
        return self.fps

    def fit_size(self, width: int, height: int) -> tuple[int, int]:
        """(width, height) made legal: validate_size's rules, or with
        `size_fit: snap`, snapped down to the multiple and shrunk under the
        maximum size, keeping the aspect ratio as near as the grid allows."""
        if self.sizes:
            return self.nearest_size(width, height)
        if self.size_fit != "snap":
            self.validate_size(width, height)
            return width, height
        m = max(1, self.size_multiple)
        k = 1.0
        long_side = self.max_size.get("long_side")
        if long_side and max(width, height) > long_side:
            k = min(k, long_side / max(width, height))
        pixels = self.max_size.get("pixels")
        if pixels and width * height * k * k > pixels:
            k = min(k, math.sqrt(pixels / (width * height)))
        w, h = max(m, int(width * k) // m * m), max(m, int(height * k) // m * m)
        return w, h

    def nearest_size(self, width: int, height: int) -> tuple[int, int]:
        """The listed size nearest (width, height): the closest shape, then the
        closest area."""
        want = width / height
        return min(self.sizes, key=lambda s: (round(abs(math.log((s[0] / s[1]) / want)), 3),
                                              abs(s[0] * s[1] - width * height)))

    def validate_size(self, width: int, height: int) -> None:
        if self.sizes:
            if (width, height) not in self.sizes:
                w, h = self.nearest_size(width, height)
                raise ValueError(f"{width}x{height} isn't a size {self.short} takes "
                                 f"({', '.join(f'{a}x{b}' for a, b in self.sizes)}); nearest: {w}x{h}")
            return
        m = self.size_multiple
        for nm, v in (("width", width), ("height", height)):
            if m > 1 and v % m:
                raise ValueError(
                    f"{nm}={v} is not a multiple of {m} — {self.short} rejects it. "
                    f"Nearest legal: {v // m * m} or {(v // m + 1) * m}.")
        long_side = self.max_size.get("long_side")
        if long_side and max(width, height) > long_side:
            raise ValueError(f"{width}x{height} is larger than {self.short}'s maximum "
                             f"({long_side} on the long side)")
        pixels = self.max_size.get("pixels")
        if pixels and width * height > pixels:
            raise ValueError(f"{width}x{height} is more than {self.short}'s maximum of "
                             f"{pixels} pixels")

    def snap(self, frames: int) -> int:
        """Round a frame count UP onto the grid (ValueError past the maximum)."""
        if frames <= self.base:
            return self.base
        v = self.step * math.ceil((frames - self.base) / self.step) + self.base
        if v > self.max:
            raise ValueError(
                f"{frames} frames is longer than {self.short}'s maximum of {self.max} "
                f"({self.max / self.fps:.2f}s). Split this shot into two.")
        return v

    def frames(self, seconds: float, fps: float) -> int:
        """The frames a render of `seconds` at `fps` will actually have."""
        return self.snap(max(1, round(seconds * fps)))

    def to_json(self) -> dict:
        d = {"fps": "series" if self.fps_from_series else self.fps,
             "frames": {"step": self.step, "base": self.base, "max": self.max},
             "size_multiple": self.size_multiple}
        # only when set, so an H3 description is what it always was
        if self.max_size:
            d["max_size"] = dict(self.max_size)
        if self.size_fit != "error":
            d["size_fit"] = self.size_fit
        if self.sizes:
            d["sizes"] = [list(s) for s in self.sizes]
        return d


@dataclass
class Binding:
    """Which workflow a target drives and which widgets take what.

    `params` maps a render parameter (model, loras, steps, seed, prompt,
    width, ...) to one widget spec or a list of them (one value patched into
    several widgets, e.g. both stages' seeds). A widget spec is
    {"class_type", "field"} plus optional selectors when the class occurs more
    than once: "title" (the node's title), "feeds": [class, input] (the node
    whose output feeds that input of a node of that class), or "all": true
    (every node of the class); and "scale" (the value is multiplied first:
    a two-stage graph's base latent is half the output size). A LoRA spec is
    {"class_type", "name", "strength", "input", "chain", "insert_after"?}
    (see jobs.apply_loras). {"via": "loader"} means the loader node reads it
    from the frozen shotlist, so the graph needs no patch.

    `loader` is optional: a target with none (LTX) gets every value patched
    into widgets. `saver.replace` names a node class the saver takes the place
    of ({"class_type", "inputs": {saver input: that node's input}}), with
    `saver.drop` (classes deleted with it) and `saver.set` (fixed saver
    inputs), so a stock workflow ending in CreateVideo/SaveVideo can feed
    H3SaveShot. `prune` drops every node the saver doesn't depend on.
    `bypass_if_missing` maps a node class a job can do without to the input
    its output passes through ({"BlockSparseAttention": "model"}): a ComfyUI that
    hasn't the class runs the graph with the node spliced out
    (jobs.bypass_nodes) and the target is degraded, not not-ready."""
    workflow: str                       # the repo copy (absolute path), or ""
    workflow_name: str                  # its name among ComfyUI's saved workflows
    env: str = ""                       # environment variable naming a file to use
    loader: dict = field(default_factory=dict)
    saver: dict = field(default_factory=dict)
    params: dict = field(default_factory=dict)
    review_nodes: list = field(default_factory=list)
    prune: bool = False
    bypass: dict = field(default_factory=dict)

    @property
    def loader_class(self) -> str:
        return self.loader.get("class_type", "")

    @property
    def saver_class(self) -> str:
        return self.saver.get("class_type", "")

    def param(self, name: str) -> dict | None:
        return self.params.get(name)

    def widgets(self) -> dict:
        """The render parameters this binding exposes, for pickers: one spec
        each (for a list of specs, the first; the rest take the same value)."""
        return {k: dict(v[0] if isinstance(v, list) else v) for k, v in self.params.items()}

    def specs(self, name: str) -> list[dict]:
        """Every widget spec of a param ([]: not a setting of this binding)."""
        v = self.params.get(name)
        if not v:
            return []
        return [dict(x) for x in (v if isinstance(v, list) else [v])]


@dataclass
class Preset:
    name: str
    model: str | None = None
    lora: str | None = None
    steps: int | None = None
    width: int | None = None
    height: int | None = None
    extra: dict = field(default_factory=dict)
    # target.json `presets.<pass>.base`: what the pass renders with when an
    # `accelerator` model file (a turbo / distilled LoRA or checkpoint) isn't
    # installed: steps, cfg, sampler, `loras` (usually []), a model... in the
    # target's own terms (resolve_models). Kept out of `extra`, so it never
    # reaches a shotlist.
    base: dict | None = None

    def to_json(self) -> dict:
        d = {"model": self.model, "lora": self.lora, "steps": self.steps,
             "width": self.width, "height": self.height}
        d.update(self.extra)
        if self.base is not None:
            d["base"] = copy.deepcopy(self.base)
        return d


@dataclass
class RefRequest:
    """One reference a video target needs, in its shape; the image target that
    makes it supplies the wording (`ref_prompt`)."""
    path: str                           # as the series config names it ("" if none)
    kind: str                           # the label refs_todo prints, e.g. "character sheet"
    shape: str                          # "sheet" | "object" | "plate" | "voice"
    subject: str | None = None          # series config subject id
    location: str | None = None         # series config location id
    views: int = 1                      # a sheet's panel count
    slot: str | None = None             # where the video target puts it, e.g. "Picture 4"
    entry: dict = field(default_factory=dict)
    size_hint: str = ""

    def to_json(self) -> dict:
        return {"path": self.path, "kind": self.kind, "shape": self.shape,
                "subject": self.subject, "location": self.location, "views": self.views,
                "slot": self.slot, "size_hint": self.size_hint}


GENERATE_MODES = ("generate", "generated", "generated_audio")


def audio_mode(audio_cfg: dict) -> str:
    """The series config's `audio.mode`; left out, `generate` (the model
    invents the voices: nothing to record first), or `source_track` when
    `audio.track` names a recording."""
    return audio_cfg.get("mode") or ("source_track" if audio_cfg.get("track") else "generate")


def audio_intent(shot_ir, series_cfg: dict, pass_: str) -> str:
    """What the script and series config ask of a shot's audio, before any
    target decides how: the shot's own `policy:`, else for a shot with
    dialogue the series config's default (`audio.default_policy`, else from
    `audio.mode`, which the proxy may replace with `proxy.audio_mode`:
    source_track -> dub_keep_foley, generate -> generate, anything else ->
    clone), else generate. A target then renders it (Target.audio_policy)."""
    if shot_ir.audio:
        return shot_ir.audio
    if not shot_ir.dialogue:
        return "generate"
    audio_cfg = series_cfg.get("audio", {})
    mode = audio_mode(audio_cfg)
    if pass_ == "proxy":
        mode = series_cfg.get("proxy", {}).get("audio_mode") or mode
    if mode == "source_track":
        speaking = "dub_keep_foley"
    elif mode in GENERATE_MODES:
        speaking = "generate"
    else:
        speaking = "clone"
    return audio_cfg.get("default_policy", speaking)


# `dur: model`: preset values a target may give (target.json presets). They are
# read at build and queue time from the target, not written into a shotlist's
# `defaults`, so a shotlist without `dur: model` shots is what it always was.
DURATION_PRESET_KEYS = ("duration_head", "default_seconds", "min_seconds", "max_seconds")
DEFAULT_SHOT_SECONDS = 5.0          # a silent `dur: model` shot's estimate without a preset
PREDICT_RANGE = (1.0, 20.0)         # the predictor's clamp without a script's or a preset's


def duration_estimate(target: "Target", timing: dict, preset: "Preset | None",
                      speech_s: float | None = None) -> tuple[float, dict | None, str]:
    """A `dur: model` shot ({"model": true, "min"?, "max"?}) at build time:
    (the estimate the shotlist writes, the predictor's range {"min_seconds",
    "max_seconds"} or None, a warning or ""). The estimate is `speech_s` (the
    dialogue's `dur: auto` length) for a shot with dialogue, else the preset's
    `default_seconds`; it keeps inside the script's clamp. A target without
    `capabilities.duration: "predict"` renders the estimate, and says so."""
    extra = preset.extra if preset is not None else {}
    lo, hi = timing.get("min"), timing.get("max")
    est = float(speech_s if speech_s is not None
                else extra.get("default_seconds", DEFAULT_SHOT_SECONDS))
    predict = None
    if target.duration == "predict":
        lo = float(lo if lo is not None else extra.get("min_seconds", PREDICT_RANGE[0]))
        hi = float(hi if hi is not None else extra.get("max_seconds", PREDICT_RANGE[1]))
        predict = {"min_seconds": lo, "max_seconds": hi}
    if lo is not None:
        est = min(max(est, float(lo)), float(hi))
    note = "" if predict else (f"`dur: model` renders the estimate, {est:.2f}s: "
                               f"{target.short} can't predict a shot's length")
    return est, predict, note


def keyframe_ends(recipe: dict, shot_ir, seq_ir=None) -> list[str]:
    """The keyframes a shot's entry names: the recipe's (`keyframes`), less
    any the script turns off with `first: none` / `last: none` (the shot's
    line, else its sequence's). A keyframe the target requires
    (`keyframe_required`: Wan 14B I2V's first frame) is always named: `none`
    can't make the target work without it, so the shot stays blocked."""
    hard = recipe.get("keyframe_required") or {}
    return [e for e in recipe.get("keyframes") or ()
            if e in hard or shot_ir.keyframe(e, seq_ir) != "none"]


def voice_prompt(name: str, voice: str) -> str:
    """What a voice sample should be. No audio target exists (nothing generates
    voices); this is the note refs_todo prints for a person recording one."""
    return (f"A 5-15 second clean recording of {name} speaking. "
            f"Voice: {voice}.")


# ---------------------------------------------------------------------------
# the target
# ---------------------------------------------------------------------------

class Target:
    def __init__(self, folder: str, spec: dict):
        self.folder = folder
        self.spec = spec
        # a show's own target (<show>/targets/<id>/): data only, no Python
        self.custom = is_custom(folder)
        # a built-in's target.json as shipped, when this machine overrides its
        # limits (settings target_limits; _load_folder)
        self.shipped_spec: dict | None = None
        # what a show changes of it (<show>/targets/overrides.json), and the target without
        # them (_with_fields)
        self.show_fields: dict = {}
        self.before_overrides: "Target | None" = None
        self.id: str = spec["id"]
        self.kind: str = spec["kind"]
        self.label: str = spec.get("label", self.id)
        self.short: str = spec.get("short", self.label)
        self.template = Template(spec.get("template") or {}, self.short)
        self.recipe: dict = dict(spec.get("recipe") or {})
        b = dict(spec.get("binding") or {})
        # a target.json is data (a show's own comes with the show): its workflow is a file in
        # its own folder by name, never a path elsewhere, and the variable that can point at
        # another is a workflow's by its name, never any variable of the environment
        wf = b.get("workflow", "")
        if not isinstance(wf, str) or wf != os.path.basename(wf.replace("\\", "/")) or wf in (".", ".."):
            wf = ""
        env = b.get("env", "")
        if not isinstance(env, str) or not re.fullmatch(r"[A-Z][A-Z0-9_]*WORKFLOW", env):
            env = ""
        self.binding = Binding(
            workflow=os.path.join(folder, wf) if wf else "",
            workflow_name=b.get("workflow_name") or wf,
            env=env, loader=dict(b.get("loader") or {}),
            saver=dict(b.get("saver") or {}), params=dict(b.get("params") or {}),
            review_nodes=list(b.get("review_nodes") or []), prune=bool(b.get("prune")),
            bypass={str(k): str(v) for k, v in (b.get("bypass_if_missing") or {}).items()})
        self.presets: dict[str, Preset] = {}
        for name, p in (spec.get("presets") or {}).items():
            if name.startswith("_"):                      # a comment
                continue
            p = dict(p)
            base = p.pop("base", None)
            self.presets[name] = Preset(name, p.pop("model", None), p.pop("lora", None),
                                        p.pop("steps", None), p.pop("width", None),
                                        p.pop("height", None), p,
                                        {k: v for k, v in base.items() if not k.startswith("_")}
                                        if isinstance(base, dict) else None)
        self._module = None
        bad = [b for b in self.backends if b not in BACKENDS]
        if bad:
            raise TargetError(f"{self.kind} target {self.id}: capabilities.backends "
                              f"{', '.join(map(repr, bad))} is not a backend "
                              f"({', '.join(BACKENDS)})")

    def __repr__(self) -> str:
        return f"<Target {self.kind}/{self.id}>"

    @property
    def retry_fallback(self) -> str | None:
        """The video target a render asking for retries falls through to once its new seeds
        keep failing their checks (target.json `retry.fallback`), led by the failed take's
        first frame; None: no fallback."""
        return ((self.spec.get("retry") or {}).get("fallback")) or None

    # -- draft ---------------------------------------------------------------

    @property
    def shipped_draft(self) -> bool:
        """A built-in target that ships as a draft (an untested Router model)."""
        return not self.custom and bool(self.spec.get("draft"))

    @property
    def default_rank(self) -> int | None:
        """Where this target comes in choosing the default from what's
        installed (target.json `default_rank`, lower first; None: never the
        default by itself)."""
        r = self.spec.get("default_rank")
        return r if isinstance(r, int) and not isinstance(r, bool) else None

    @property
    def draft(self) -> bool:
        """Not offered for shots yet: target.json says `draft`, and (for a
        built-in) the settings' `enabled_drafts` doesn't switch it on."""
        if not self.spec.get("draft"):
            return False
        return self.custom or self.id not in enabled_drafts()

    # -- code --------------------------------------------------------------

    @property
    def module(self):
        """The target's code, imported on first use. target.json "code" is a
        file beside target.json (default: compile.py for a video target,
        prompt.py for an image or audio one) or **`builtin:<name>`**, one of the
        shared modules in targets/generic/ — which is what a show's own target
        uses, since it ships no Python (its default is
        `builtin:video_prose`)."""
        if self._module is None:
            code = self.spec.get("code") or self.default_code
            if code.startswith("builtin:"):
                name = code.split(":", 1)[1].strip()
                if not name.isidentifier():
                    raise TargetError(f"{self.kind} target {self.id}: {code!r} is not a builtin "
                                      f"module name")
                try:
                    self._module = importlib.import_module(f"{__name__}.generic.{name}")
                except ImportError as e:
                    raise TargetError(f"{self.kind} target {self.id}: there is no builtin "
                                      f"{name!r} ({e})") from None
            else:
                # a file beside a shipped target.json, by its plain name: a show's own target
                # ships no Python, so it names a builtin or nothing
                mod = os.path.splitext(code)[0]
                if self.custom:
                    raise TargetError(f"{self.kind} target {self.id}: a show's own target runs a "
                                      f"builtin (code: \"builtin:<name>\"), not {code!r}")
                if not (mod.isidentifier() and self.kind.isidentifier() and self.id.isidentifier()):
                    raise TargetError(f"{self.kind} target {self.id}: {code!r} is not a module name")
                self._module = importlib.import_module(f"{__name__}.{self.kind}.{self.id}.{mod}")
        return self._module

    @property
    def default_code(self) -> str:
        """The code a target.json with no `code` gets: a show's own target has
        no package to import from, so it is the builtin prose compile."""
        if self.custom:
            return "builtin:video_prose" if self.kind == "video" else "builtin:" + self.kind
        return "compile.py" if self.kind == "video" else "prompt.py"

    def _need(self, name: str):
        fn = getattr(self.module, name, None)
        if fn is None:
            raise TargetError(f"{self.kind} target {self.id} has no {name}()")
        return fn

    # video
    def compile_episode(self, story, series_cfg: dict, pass_: str, only=None):
        """(shotlist doc, report) for the episode's shots, or only the shots
        whose ids are in `only` (an episode that mixes targets compiles each
        target's own shots; a retarget compiles one)."""
        fn = self._need("compile_episode")
        if only is None:
            return fn(self, story, series_cfg, pass_)
        return fn(self, story, series_cfg, pass_, only=set(only))

    def compile(self, shot_ir, series_cfg: dict, preset: "Preset | str", ctx=None) -> dict:
        return self._need("compile_shot")(self, shot_ir, series_cfg, preset, ctx)

    def compile_without(self, story, series_cfg: dict, pass_: str, entry: dict,
                        missing: list[dict]) -> dict:
        """A built shot recompiled as if the `missing` refs didn't exist (render
        anyway). Only targets that can write such a prompt have it; check
        supports("compile_without")."""
        return self._need("compile_without")(self, story, series_cfg, pass_, entry, missing)

    def compile_panels(self, story, series_cfg: dict, pass_: str, entry: dict,
                       mode: str) -> dict:
        """A built shot recompiled for `mode` of each character's sheet (full,
        pair, face, body: seriesmith render --panel-mode), so its prompt names
        the panels the loader sends. Only targets that write their prompt for a
        panel count have it; check supports("compile_panels")."""
        return self._need("compile_panels")(self, story, series_cfg, pass_, entry, mode)

    def required_refs(self, shot_ir, series_cfg: dict, ctx=None) -> list[RefRequest]:
        return self._need("required_refs")(self, shot_ir, series_cfg, ctx)

    def ref_slots(self, doc: dict, shot: dict) -> list[dict]:
        return self._need("ref_slots")(self, doc, shot)

    def patch_graph(self, graph: dict, job, inputs: dict) -> None:
        """The target's own graph surgery for one job, after the binding's
        widgets are patched (only targets that have it: supports("patch_graph")).
        `inputs` maps an input role ("first", "last") to the name ComfyUI's
        LoadImage reads (see jobs.stage_inputs)."""
        self._need("patch_graph")(self, graph, job, inputs)

    def stage_inputs(self, job, comfy=None) -> dict:
        """Inputs the target makes itself for one job, before its take is
        reserved (only targets that have it: supports("stage_inputs")):
        {role: the name LoadImage reads}. ltx2_ingredients composes the shot's
        reference sheet and uploads it (`comfy`; None is a dry run). Called by
        jobs.stage_inputs."""
        return self._need("stage_inputs")(self, job, comfy)

    def supports(self, name: str) -> bool:
        return getattr(self.module, name, None) is not None

    # -- capabilities (target.json "recipe") ---------------------------------

    @property
    def policies(self) -> list[str]:
        """The audio policies this target renders (recipe.policies)."""
        return list(self.recipe.get("policies") or ["generate"])

    def audio_policy(self, intent: str) -> tuple[str, str]:
        """(policy it renders with, note) for a shot's audio intent. A policy
        the target doesn't declare falls back to `recipe.policy_fallback`
        ({"to", "why"}) with a note saying so, or is a ValueError when the
        target declares no fallback. This is the check the core relies on:
        no code outside a target asks which model it is."""
        if intent in self.policies:
            return intent, ""
        fb = self.recipe.get("policy_fallback") or {}
        if fb.get("to") in self.policies:
            why = fb.get("why") or f"{self.short} doesn't support it"
            return fb["to"], f"audio {intent} renders as {fb['to']} on {self.short}: {why}"
        raise ValueError(f"{self.short} can't render audio policy {intent!r} "
                         f"(it renders {', '.join(self.policies)})")

    @property
    def duration(self) -> str:
        """How a shot's length is decided: "predict" (target.json
        `capabilities.duration`: the model can predict it at render time, so
        `dur: model` means something) or "script" (the build's length)."""
        return (self.spec.get("capabilities") or {}).get("duration") or "script"

    @property
    def backends(self) -> list[str]:
        """Where this target's jobs can run (BACKENDS), in order of preference:
        target.json `capabilities.backends`, else GRAPH_BACKENDS."""
        raw = (self.spec.get("capabilities") or {}).get("backends")
        if raw is None:
            return list(GRAPH_BACKENDS)
        return [raw] if isinstance(raw, str) else list(raw)

    @property
    def moderated(self) -> bool:
        """Whether its provider's content filter reads what we send it: a hosted
        model (it runs on Router alone), unless target.json says otherwise
        (`capabilities.moderated`). For one, a subject's design leaves out what
        describes a body (targets.moderate): in the prose, and in a reference
        picture's prompt."""
        caps = self.spec.get("capabilities") or {}
        if "moderated" in caps:
            return bool(caps["moderated"])
        return self.backends in (["router"], ["api"])

    @property
    def reproducible(self) -> bool:
        """Whether the same seed and settings render the same take again
        (`capabilities.seed`: "fixed", the default, or "provider" for a hosted
        model that may change behind its name). A take from a target that
        isn't is marked so."""
        return (self.spec.get("capabilities") or {}).get("seed", "fixed") == "fixed"

    @property
    def latents(self) -> bool:
        """Whether a take can keep its latent (for latent continuity and the
        latent upscale): a target that chains latents, or one that says
        `capabilities.latents`. A hosted model never can: it returns finished
        video only."""
        caps = self.spec.get("capabilities") or {}
        if "latents" in caps:
            return bool(caps["latents"])
        return "latent" in continuous_modes(self)

    # -- model families (target.json "models") -------------------------------

    @property
    def models(self) -> dict[str, dict]:
        """The params that take a model file, each with the family it must be
        (target.json `models`): {param: {"family", "patterns", "folder",
        "class_type", "field"}}. `folder` is ComfyUI's models folder the file
        lives in, `class_type`/`field` the loader widget whose choices list
        it: the target.json entry's own, else the binding's widget for the
        param and the folder that loader reads (MODEL_FOLDERS)."""
        out = {}
        for param, m in (self.spec.get("models") or {}).items():
            if param.startswith("_") or not isinstance(m, dict) or not m.get("family"):
                continue
            w = self.binding.specs(param)
            ct = m.get("class_type") or (w[0].get("class_type") if w else None)
            # a LoRA spec names its file widget `name`
            fld = m.get("field") or (w[0].get("field") or w[0].get("name") if w else None)
            tier = m.get("tier") or "required"
            if tier not in TIERS:
                raise TargetError(f"{self.id}: models.{param}.tier must be one of "
                                  f"{', '.join(TIERS)}, not {tier!r}")
            out[param] = {"family": m["family"],
                          "patterns": [str(p) for p in m.get("patterns") or []],
                          "folder": m.get("folder") or MODEL_FOLDERS.get((ct, fld)),
                          "class_type": ct, "field": fld,
                          # requirement tier (resolve_models): required |
                          # accelerator | optional
                          "tier": tier,
                          # what an optional file switches on
                          "feature": m.get("feature") or "",
                          # the file the workflow loads when nothing names one
                          "default": m.get("default") or None,
                          # regexes whose captured word a substitute must share
                          # with the wanted file (a step count, a noise stage,
                          # distilled vs dev), and globs it must not match
                          "keep": [str(k) for k in m.get("keep") or []],
                          "exclude": [str(x) for x in m.get("exclude") or []],
                          # globs, best first: which substitute wins (resolve_file)
                          "prefer": [str(x) for x in m.get("prefer") or []],
                          # the audio policies it serves (none: every shot);
                          # a shot rendering another doesn't load it
                          "policies": [str(x) for x in m.get("policies") or []]}
        return out

    @property
    def downloads(self) -> dict[str, dict]:
        """target.json `downloads`: {file name: {"folder", "url" (None: no
        trustworthy record), "source"}}. A record the Features window mustn't act on
        (core.downloads: a URL that isn't Hugging Face's or Civitai's, a folder that isn't a
        models folder, a file that isn't a model) keeps its name and loses its URL and
        folder, with why in `source`."""
        from seriesmith.core import downloads as DL
        out = {}
        for k, v in (self.spec.get("downloads") or {}).items():
            if k.startswith("_") or not isinstance(v, dict):
                continue
            why = DL.download_problem(k, v)
            out[k] = {**v, "url": None, "folder": "", "source": why} if why else dict(v)
        return out

    @property
    def fetches(self) -> dict[str, dict]:
        """target.json `fetches`: what the target's node pack downloads by
        itself the first time it runs, recorded so the Features window
        downloads it instead and readiness holds the target back until it's
        there (seriesmith.hubcache): {Hugging Face repo: {"into": "hf" (its
        cache) | a models folder (the repo's files in <folder>/<repo>/),
        "files": [the patterns it reads], "extra"?: [more to fetch]}}."""
        from seriesmith.core import downloads as DL
        return {k: dict(v) for k, v in (self.spec.get("fetches") or {}).items()
                if not k.startswith("_") and isinstance(v, dict) and v.get("into")
                and not DL.fetch_problem(k, v)}

    @property
    def nodes(self) -> dict[str, dict]:
        """Node classes the target needs beyond its workflow's own (target.json
        `nodes`): {class: {"tier": "required" | "optional", "feature"}}. A list
        names required ones."""
        raw = self.spec.get("nodes") or {}
        if isinstance(raw, list):
            raw = {n: {} for n in raw}
        return {k: {"tier": (v or {}).get("tier") or "required",
                    "feature": (v or {}).get("feature") or ""}
                for k, v in raw.items() if not k.startswith("_")}

    def named_files(self) -> dict[str, str]:
        """{file name: the param that loads it} for every model file this
        target names: each preset's (model, LoRAs, every model param's value),
        its `base`, and the models' defaults. Each should have a `downloads`
        entry. A hosted model (target.json `router`) names none: its preset's
        `model` is the provider's model id, not a file."""
        out: dict[str, str] = {}
        if is_hosted(self.spec):
            return out

        def add(name, param):
            if isinstance(name, str) and name and name.lower() not in ("none", "off"):
                out.setdefault(name, param)

        def add_loras(v):
            for lo in (v or []) if isinstance(v, list) else []:
                add(lo.get("name") if isinstance(lo, dict) else lo, "loras")

        models = self.models
        for p in self.presets.values():
            for layer in (dict(p.extra, model=p.model, lora=p.lora), p.base or {}):
                add(layer.get("model"), "model")
                # a `lora:` value may be a chain ("a:0.6, b")
                for lo in _lora_names(layer.get("lora")):
                    add(lo, "loras")
                add_loras(layer.get("loras"))
                for param in models:
                    if param not in ("model", "loras"):
                        add(layer.get(param), param)
        for param, m in models.items():
            add(m.get("default"), param)
        add(self.recipe.get("ic_lora"), "loras")
        return out

    def capabilities(self) -> dict:
        """What a picker or the core may need to know without asking which
        model this is (GET /targets). Every target: {"backends",
        "reproducible"}. An image target adds {"mode": "t2i" | "edit",
        "max_refs", "negative_prompt"}. An audio target adds {"mode": "t2a" |
        "voice_clone", "reference_audio", "max_seconds", "negative_prompt"}. A
        video target adds what a shot can ask of it: audio policies, keyframes,
        how many subjects and voices it takes, `continuous:` modes, latents."""
        r = self.recipe
        common = {"backends": self.backends, "reproducible": self.reproducible}
        if self.kind == "image":
            caps = self.spec.get("capabilities") or {}
            return {**common, "mode": caps.get("mode") or "t2i",
                    "max_refs": int(caps.get("max_refs") or 0),
                    "negative_prompt": bool(self.binding.specs("negative"))}
        if self.kind == "music":
            caps = self.spec.get("capabilities") or {}
            default, hi, lo = self.seconds_range()
            # how it takes a tempo ("bpm": an input; "text": in the words; "abc": in
            # its plan's Q: line), its sections ("sections": its own tags; "story": told
            # in prose; "plan": its own plan), lyrics (and whether a song must have
            # them), a cue's theme ("melody": sung; "timbre": its sound; None), and
            # whether bars of a take can be made again (cue.repaint)
            return {**common, "mode": caps.get("mode") or "t2m",
                    "tempo": caps.get("tempo") or "text",
                    "structure": caps.get("structure") or "story",
                    "lyrics": bool(caps.get("lyrics")),
                    "needs_lyrics": bool(caps.get("needs_lyrics")),
                    "theme": caps.get("theme") or None,
                    "repaint": bool(caps.get("repaint")),
                    "max_seconds": float(caps.get("max_seconds") or hi),
                    "min_seconds": lo, "default_seconds": default}
        if self.kind == "ambience":
            caps = self.spec.get("capabilities") or {}
            default, hi, lo = self.seconds_range()
            return {**common, "mode": caps.get("mode") or "t2a",
                    "max_seconds": float(caps.get("max_seconds") or hi),
                    "min_seconds": lo, "default_seconds": default,
                    "negative_prompt": bool(self.binding.specs("negative"))}
        if self.kind == "foley":
            caps = self.spec.get("capabilities") or {}
            # what the take is made into before it goes up (fx.stage): a size (a
            # height of 0 keeps the take's shape), a frame rate (None: the take's)
            # and a frame grid ([step, base]: LTX's 8k+1)
            p = self.presets.get("final")
            return {**common, "mode": caps.get("mode") or "v2a",
                    "width": int((p.width if p else 0) or 0), "height": int((p.height if p else 0) or 0),
                    "fps": caps.get("fps"), "frame_grid": caps.get("frame_grid"),
                    "negative_prompt": bool(self.binding.specs("negative"))}
        if self.kind == "audio":
            caps = self.spec.get("capabilities") or {}
            default, hi, lo = self.seconds_range()
            # the whole range, so a picker can offer what a generate accepts
            # (a request outside it is 400)
            return {**common, "mode": caps.get("mode") or "t2a",
                    "reference_audio": bool(caps.get("reference_audio")),
                    "max_seconds": float(caps.get("max_seconds") or hi),
                    "min_seconds": lo, "default_seconds": default,
                    "negative_prompt": bool(self.binding.specs("negative"))}
        caps = self.spec.get("capabilities") or {}
        # how many subjects (characters, props) one shot can carry as
        # references: one slot each, or None when they are packed into one
        # picture (a reference sheet) with no fixed limit; 0: it takes none
        if caps.get("max_subjects") is not None:
            max_subjects = int(caps["max_subjects"])
        elif r.get("subject_slots"):
            max_subjects = len(r["subject_slots"])
        elif r.get("reference_sheet") or r.get("reference_image"):
            max_subjects = None
        else:
            max_subjects = 0
        return {**common,
                "policies": self.policies, "duration": self.duration,
                "max_subjects": max_subjects,
                "max_voices": int(caps.get("max_voices") or len(r.get("voice_slots") or ())),
                "continuous": sorted(continuous_modes(self)),
                "latents": self.latents,
                # the first keyframe is required (Wan 14B I2V: the picture it animates)
                "requires_first": "first" in (r.get("keyframe_required") or {}),
                # "none": the model makes no sound (Wan 2.2): every take is silent
                "audio": (self.spec.get("capabilities") or {}).get("audio") or "generate",
                "policy_fallback": (r.get("policy_fallback") or {}).get("to"),
                # it speaks in a character's voice sample (H3's voice slots; a
                # clone made in the graph, or sent as an audio reference)
                "voice_reference": bool(r.get("voice_slots")) or "clone" in self.policies,
                # it can dub a file: a take's sound, a dub track (jobs.apply_sound)
                "dubs_tracks": self.supports("DUB_BY_FILE") or self.spec.get("local_render") == "hold",
                # a held picture: its lines voiced on a voice model, then held over them
                # (POST /seriesmith/hold/voice, docs/HOLD_VOICES.md)
                "voices_dialogue": bool(r.get("voices_dialogue")),
                # frames of a take made again, the rest held (jobs.plan_range)
                "remakes_frames": bool(self.spec.get("range") or (self.spec.get("continuous") or {}).get("latent")),
                # it can make a dub track (a voice model: refs.voice_target)
                "dub_track": renders_dub_track(self),
                "subject_refs": bool(r.get("subject_slots") or r.get("reference_sheet")
                                     or r.get("reference_image")),
                "reference_sheet": bool(r.get("reference_sheet")),
                "keyframes": list(r.get("keyframes") or []),
                # where a take that keeps failing its checks goes on, from a first frame (retries.py)
                "retry_fallback": self.retry_fallback,
                "prompt": r.get("prompt", "sections" if r.get("subject_slots") else "prose"),
                "negative_prompt": bool(self.binding.specs("negative"))}

    # image
    def ref_prompt(self, req: RefRequest, series_cfg: dict) -> str:
        return self._need("ref_prompt")(self, req, series_cfg)

    # music
    def cue_prompt(self, cue: dict) -> dict:
        """A cue's brief on this model: {"prompt", "negative", "values"}
        (targets/music/common.py)."""
        return self._need("cue_prompt")(self, cue)

    # ambience
    def ambience_prompt(self, words: str, seconds: float) -> dict:
        """A place's bed on this model: {"prompt", "negative", "values"}
        (targets/ambience/common.py)."""
        return self._need("ambience_prompt")(self, words, seconds)

    # foley
    def foley_prompt(self, text: str, video: dict) -> dict:
        """A take's effects on this model: {"prompt", "negative", "values"}
        (targets/foley/common.py)."""
        return self._need("foley_prompt")(self, text, video)

    # audio
    def voice_prompt(self, name: str, voice: str = "", design: str = "",
                     line: str = "", seconds: float | None = None) -> str:
        """The brief for one generated voice sample (targets/audio/common.py's
        wording unless the target writes its own)."""
        return self._need("voice_prompt")(name, voice, design, line, seconds)

    def voice_line(self, story, subject: str, seconds: float | None = None,
                   pace: str = "normal", name: str | None = None,
                   held: bool = False) -> tuple[str, str]:
        """(the words a voice sample should say, "script" | "neutral"): an
        opener (naming `name`, or another continuing a `held` sample), then as
        many of the character's lines as fill `seconds`."""
        return self._need("voice_line")(story, subject, seconds, pace, name, held)

    def seconds_range(self) -> tuple[float, float, float]:
        """(default, maximum, minimum) seconds an audio target generates: its
        template's, else its `final` preset's, else 8 / 20 / 2."""
        tpl = self.spec.get("template") or {}
        p = self.presets.get("final")
        extra = p.extra if p is not None else {}

        def val(key, default):
            v = tpl.get(key, extra.get(key, default))
            return float(v if v is not None else default)
        return val("default_seconds", 8.0), val("max_seconds", 20.0), \
            val("min_seconds", 2.0)

    def snap_seconds(self, seconds: float) -> tuple[float, int, float]:
        """(the length actually rendered, its frame count, the frame rate) for
        a request of `seconds` on this audio target: clamped into
        seconds_range, then snapped onto the template's frame grid."""
        default, hi, lo = self.seconds_range()
        s = float(default if seconds is None else seconds)
        s = min(max(s, lo), hi)
        fps = self.template.fps_for(None)
        p = self.presets.get("final")
        if p is not None and p.extra.get("fps"):
            fps = float(p.extra["fps"])
        frames = self.template.snap(max(1, round(s * fps)))
        return frames / fps, frames, fps

    # -- presets -----------------------------------------------------------

    def preset(self, pass_: str, series_cfg: dict | None = None) -> Preset:
        """The pass's preset with the series config's pass block over it:
        `series` for final, `proxy` for proxy. A proxy with no model of its own
        renders the series model, then the target's."""
        if pass_ not in self.presets:
            raise TargetError(f"target {self.id} has no {pass_!r} preset "
                              f"({', '.join(self.presets)})")
        # series_cfg["series"] is required, as it always was (a KeyError names it)
        s = series_cfg["series"] if series_cfg is not None else {}
        base = self.presets[pass_]
        final = self.presets.get("final", base)
        block = s if pass_ == "final" else (series_cfg or {}).get(pass_, {})
        extra = dict(base.extra)
        # the show's pictures, whichever model of the family a shot renders on
        if self.kind == "video" and "ref_image_size" in extra and "ref_image_size" in block:
            size = block["ref_image_size"]
            if isinstance(size, int) and not isinstance(size, bool) \
                    and REF_IMAGE_SHORT[0] <= size <= REF_IMAGE_SHORT[1]:
                # pixels: the loader brings each subject's picture down to it
                extra["ref_image_short"] = size
                size = "match"
            if size not in REF_IMAGE_SIZES:
                raise ValueError(f"series.json `{'series' if pass_ == 'final' else pass_}."
                                 f"ref_image_size` is {size!r}: match or max, or the "
                                 f"short side in pixels, {REF_IMAGE_SHORT[0]} to "
                                 f"{REF_IMAGE_SHORT[1]}")
            extra["ref_image_size"] = size
        if (s.get("target") or machine_default("video")) != self.id and self.kind == "video":
            # Not the series target (a shot or profile picked this one): the
            # pass block's model / LoRA / steps were written for another model,
            # so only its picture size carries over (made legal by fit_size). A `lora`
            # naming no file (none / off / -) on a model whose own LoRA for the pass is a
            # turbo is the show's choice to render without the turbo, not another model's
            # file: it carries over too, and the turbo-off render takes this model's base
            # preset (its steps and sampler). Where the pass's LoRA is something else (LTX
            # MSR's reference sheet) it doesn't: no turbo was what the show turned off.
            turbo = any(lora_spec(self, n, True)["tier"] == "accelerator"
                        for n in _lora_names(base.lora))
            keep = lambda b: {k: v for k, v in b.items() if k in ("width", "height") or (
                turbo and k == "lora" and isinstance(v, str) and not _lora_names(v))}
            s, block = keep(s), keep(block)
        # evaluated in this order so a bad value is reported as it always was
        width, height = int(block.get("width", base.width)), int(block.get("height", base.height))
        steps = int(block.get("steps", base.steps))
        lora = block.get("lora", base.lora)
        if pass_ == "final":
            model = s.get("model", base.model or final.model)
        else:
            model = block.get("model", s.get("model", base.model or final.model))
        return Preset(pass_, model=model, lora=lora, steps=steps, width=width, height=height,
                      extra=extra, base=copy.deepcopy(base.base))

    # -- description (GET /seriesmith/targets) ----------------------------------

    def describe(self) -> dict:
        return {"id": self.id, "kind": self.kind, "label": self.label,
                "default": self.id == machine_default(self.kind),
                "presets": {k: p.to_json() for k, p in self.presets.items()},
                "widgets": self.binding.widgets(),
                "workflow": self.binding.workflow_name,
                "loader": self.binding.loader_class or None,
                "saver": self.binding.saver_class or None,
                "template": self.template.to_json(),
                "short": self.short,
                # Phase 12: a show's own target, and one that hasn't rendered yet
                **({"custom": True} if self.custom else {}),
                **({"draft": True} if self.draft else {}),
                # a built-in draft: listed with the show's own, Enable or Back to draft
                **({"shipped_draft": True} if self.shipped_draft else {}),
                # where it lives (builtin, user: every show's, show), and its limits
                # (seriesmith.limits), changed on this machine or as shipped
                "scope": scope_of(self.folder),
                **({"limits": _limits_json(self)} if self.kind in ("video", "image") else {}),
                # this show has changed how its prompt is written
                **({"show_fields": sorted(self.show_fields)} if self.show_fields else {}),
                # the provider of the user's own that runs it (providers.py)
                **_service_json(service_of(self.spec)),
                "capabilities": self.capabilities(),
                "models": {k: {"family": v["family"], "label": modelid.family_label(v["family"]),
                               "patterns": list(v["patterns"]), "folder": v["folder"],
                               "tier": v["tier"],
                               **({"feature": v["feature"]} if v["feature"] else {})}
                           for k, v in self.models.items()},
                "downloads": self.downloads}


# ---------------------------------------------------------------------------
# loading
# ---------------------------------------------------------------------------

_CACHE: dict[str, Target] = {}                            # folder -> Target
_STAMPS: dict[str, int | None] = {}                       # folder -> its target.json mtime
CUSTOM_DIR = "targets"                                    # <show>/targets/<id>/target.json


# ---------------------------------------------------------------------------
# a show's own targets (Phase 12): <series folder>/targets/<id>/target.json
# ---------------------------------------------------------------------------

_THREAD = threading.local()


def show_folder(root: str) -> str:
    """The folder whose `targets/` holds a show's own targets: the one with
    series.json — the episode folder, else its parent, as every other reader of
    the series config looks for it."""
    root = os.path.abspath(root)
    return P.series_home(root) or root


def use_roots(*roots: str):
    """Context manager: while it is open, `load_target` and `list_targets` also
    see the targets of these shows (each an episode or series folder). Used at
    the entry points — a build, a queued render, one route — so the deep callers
    that only have an id keep working. Always a `with`, because the routes run
    handlers on pooled threads: the roots must not outlive the request."""
    import contextlib

    @contextlib.contextmanager
    def scope():
        before = getattr(_THREAD, "roots", ())
        _THREAD.roots = tuple(dict.fromkeys(list(before) + [r for r in roots if r]))
        try:
            yield _THREAD.roots
        finally:
            _THREAD.roots = before
    return scope()


def add_thread_root(root: str) -> None:
    """Put one show's targets in force for this thread, without a `with`. For
    the routes, where the episode is only known once a handler has validated it
    (h3pipe_api.check_ep) — the route wrapper calls clear_thread_roots() before
    each handler, so nothing carries over to the next request on that thread."""
    if not root:
        return
    _THREAD.roots = tuple(dict.fromkeys(list(thread_roots()) + [root]))


def thread_roots() -> tuple:
    """The show folders in force for this thread."""
    return tuple(getattr(_THREAD, "roots", ()))


def clear_thread_roots() -> None:
    """Forget them (the routes call this before each handler)."""
    _THREAD.roots = ()


def custom_folders(root: str) -> list[tuple[str, str, str]]:
    """(kind, id, folder) of one show's own targets: every
    `<show>/targets/<id>/target.json`, its kind read from the file (a custom
    target has no kind folder). An unreadable or mislabelled one is skipped
    here and named by load_target."""
    return _targets_in(os.path.join(show_folder(root), CUSTOM_DIR))


def _limits_json(t: "Target") -> dict:
    """A video or image target's limits for the editor: describe's dict, plus
    whether this machine overrides a built-in's (and what it shipped with)."""
    from seriesmith import limits as L
    d = L.describe(t.spec)
    if t.shipped_spec is not None:
        d["overridden"] = True
        d["shipped"] = {k: v for k, v in L.describe(t.shipped_spec).items() if k != "editable"}
    return d


def user_folder() -> str:
    """Where the targets for every show live: `targets/` beside the settings
    file (a Router model added in the editor, `scope: user`)."""
    from seriesmith import settings as S
    return os.path.join(os.path.dirname(os.path.abspath(S.settings_path())), CUSTOM_DIR)


def scope_of(folder: str) -> str:
    """"builtin" (this repo's), "user" (every show's: user_folder) or "show"."""
    if not is_custom(folder):
        return "builtin"
    user = os.path.normcase(os.path.abspath(user_folder()))
    return "user" if os.path.normcase(os.path.abspath(folder)).startswith(user + os.sep) else "show"


def _targets_in(d: str) -> list[tuple[str, str, str]]:
    """(kind, id, folder) of every `<d>/<id>/target.json`."""
    out = []
    if not os.path.isdir(d):
        return out
    for name in sorted(os.listdir(d)):
        p = os.path.join(d, name, "target.json")
        if not os.path.isfile(p):
            continue
        kind = F.read_json_or(p, {}, want=dict).get("kind")
        if kind in KINDS:
            out.append((kind, name, os.path.join(d, name)))
    return out


# (root, thread roots) -> (monotonic time, folders). load_target is called per
# take, several times, on every episode status: rescanning every kind folder
# and re-reading each custom target.json each time was seconds per request.
# A listing is reused for FOLDERS_TTL seconds; a target saved or deleted in this
# process clears it at once (forget_targets), one written by another process
# (inspector on the command line) shows up within the TTL.
_FOLDERS: dict[tuple, tuple[float, list]] = {}
FOLDERS_TTL = 2.0


def _folders(root: str | None = None) -> list[tuple[str, str, str]]:
    """(kind, id, folder) of every target on disk: the repo's, then the custom
    ones of `root`'s show and of any show this thread has open (use_roots).
    A custom target may not take a repo target's id; load_target says so."""
    key = (root, thread_roots())
    hit = _FOLDERS.get(key)
    now = time.monotonic()
    if hit and now - hit[0] < FOLDERS_TTL:
        return list(hit[1])
    out = _scan_folders(root)
    if len(_FOLDERS) > 64:
        _FOLDERS.clear()
    _FOLDERS[key] = (now, out)
    return list(out)


def _scan_folders(root: str | None) -> list[tuple[str, str, str]]:
    out = []
    for kind in KINDS:
        d = os.path.join(HERE, kind)
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            if os.path.isfile(os.path.join(d, name, "target.json")):
                out.append((kind, name, os.path.join(d, name)))
    seen = {os.path.normcase(f) for _, _, f in out}
    # every show's (user_folder), then the shows' own
    entries = _targets_in(user_folder())
    for r in ((root,) if root else ()) + thread_roots():
        entries += custom_folders(r)
    for entry in entries:
        if os.path.normcase(entry[2]) not in seen:
            seen.add(os.path.normcase(entry[2]))
            out.append(entry)
    return out


_SETTINGS: dict = {}                                      # path -> (mtime, Settings | None)

# One load (a listing, an episode's status) asks for the same targets thousands
# of times: inside one_load() each answer is worked out once and kept until the
# load ends, so the settings file and every target.json are checked once, not
# once per ref or shot. Outside it nothing changes.
_SCOPE: contextvars.ContextVar[dict | None] = contextvars.ContextVar("targets_one_load", default=None)


class one_load:
    """`with one_load():` the targets as they are when it starts, for its length
    (nested: the outer one's)."""

    def __enter__(self):
        self._token = _SCOPE.set({}) if _SCOPE.get() is None else None
        return self

    def __exit__(self, *exc):
        if self._token is not None:
            _SCOPE.reset(self._token)
        return False


def _scoped(key: tuple, make):
    """`make()` once per one_load (every time outside one)."""
    scope = _SCOPE.get()
    if scope is None:
        return make()
    if key not in scope:
        scope[key] = make()
    return scope[key]


def _settings() -> tuple:
    return _scoped(("settings",), _read_settings)


def _read_settings() -> tuple:
    """(the settings file's mtime or None, its Settings or None), read again
    when the file changes: the targets' part of the settings (enabled_drafts,
    target_limits) is asked for on every listing."""
    from seriesmith import settings as S
    path = S.settings_path()
    try:
        stamp = os.stat(path).st_mtime_ns
    except OSError:
        stamp = None
    hit = _SETTINGS.get(path)
    if hit and hit[0] == stamp:
        return hit
    try:
        s = S.load_settings(path) if stamp else None
    except ValueError:
        s = None
    _SETTINGS.clear()
    _SETTINGS[path] = (stamp, s)
    return stamp, s


def enabled_drafts() -> frozenset[str]:
    """The built-in drafts the settings switch on (`enabled_drafts`)."""
    s = _settings()[1]
    return frozenset(s.enabled_drafts) if s else frozenset()


def limit_overrides() -> dict[str, dict]:
    """This machine's changes to built-in targets' limits (`target_limits`:
    {id: seriesmith.limits sections}), applied as the target is loaded."""
    s = _settings()[1]
    return dict(s.target_limits) if s else {}


@functools.lru_cache(maxsize=4096)
def is_custom(folder: str) -> bool:
    """A target outside this repo: a show's own (it ships no Python)."""
    here = os.path.normcase(os.path.abspath(HERE))
    return not os.path.normcase(os.path.abspath(folder)).startswith(here)


def load_target(target_id: str, kind: str | None = None, root: str | None = None) -> Target:
    """The target called `target_id` (of `kind`, when given). `root` is a show
    (episode or series folder) whose own targets count too, as use_roots' do.

    Cached per folder, so two shows may have a custom target of the same name.
    """
    return _scoped(("load", target_id, kind, root, thread_roots()), lambda: _load_target(target_id, kind, root))


def _load_target(target_id: str, kind: str | None, root: str | None) -> Target:
    tried = _TRYING.get()
    if tried and tried["id"] == target_id and tried["spec"] is not None:
        return _with_fields(_unsaved(tried), tried["fields"])
    folders = _folders(root)
    repo_ids = {(k, n) for k, n, f in folders if not is_custom(f)}
    for k, name, folder in folders:
        if name != target_id or (kind is not None and k != kind):
            continue
        # a custom target that took a built-in's name is ignored: the built-in
        # is what renders. Saving one is refused instead (the routes' 400), and
        # shadowed_custom() finds any that got there another way.
        if is_custom(folder) and (k, name) in repo_ids:
            continue
        return _with_show_fields(_load_folder(k, name, folder), root)
    known = ", ".join(t.id for t in list_targets(kind, root)) or "none"
    raise TargetError(f"no {kind + ' ' if kind else ''}target called {target_id!r} "
                      f"(known: {known})")


def _load_folder(kind: str, name: str, folder: str) -> Target:
    """The target in one folder, cached by folder (so two shows may each have a
    custom target of the same name), read again when its target.json changes
    (a hand edit while the server runs). A built-in one gets this machine's
    limit overrides (settings `target_limits`), so the settings' stamp counts
    too."""
    path = os.path.join(folder, "target.json")
    try:
        stamp = os.stat(path).st_mtime_ns
    except OSError:
        stamp = None
    builtin = not is_custom(folder)
    override = limit_overrides().get(name) if builtin else None
    stamp = (stamp, _settings()[0] if builtin else None)
    hit = _CACHE.get(folder)
    if hit is not None and _STAMPS.get(folder) == stamp:
        return hit
    with open(path, encoding="utf-8") as fh:
        spec = json.load(fh)
    if spec.get("id") != name or spec.get("kind") != kind:
        raise TargetError(f"{folder}/target.json must say id {name!r} and kind {kind!r}")
    shipped = None
    if override:
        from seriesmith import limits as L
        shipped = spec
        try:
            spec = L.apply(spec, override)
        except ValueError:
            spec = shipped                # a bad override is ignored, the shipped limits kept
            shipped = None
    t = Target(folder, spec)
    t.shipped_spec = shipped              # the target.json as shipped, when overridden
    _CACHE[folder] = t
    _STAMPS[folder] = stamp
    return t


# ---------------------------------------------------------------------------
# what a show changes of a model: <show>/targets/overrides.json
# ---------------------------------------------------------------------------

OVERRIDES_FILE = "overrides.json"
# what a show may change of a model it doesn't own, by its place in the target.json: how its
# prompt is written, and where a hosted model's values go. Only these are read: a shared show
# can't repoint a model at another model or host.
SHOW_FIELDS = ("recipe.prompt_template", "recipe.prompt_request", "router.arguments")
SHOW_FIELD_PREFIX = "router.inputs."


def is_show_field(place: str) -> bool:
    return place in SHOW_FIELDS or place.startswith(SHOW_FIELD_PREFIX)
_OVERRIDES: dict[str, tuple[float, dict]] = {}            # show folder -> (monotonic time, its file)
_OVERLAID: dict[tuple, tuple] = {}                        # (folder, fields) -> (base Target, Target)
_TRYING: contextvars.ContextVar[dict | None] = contextvars.ContextVar("targets_trying", default=None)


def overrides_path(root: str) -> str:
    return os.path.join(show_folder(root), CUSTOM_DIR, OVERRIDES_FILE)


def show_overrides(root: str) -> dict[str, dict]:
    """{target id: {field: value}}: what this show changes of models it doesn't own. Read again
    after FOLDERS_TTL; a save here clears it at once (forget_targets)."""
    now = time.monotonic()
    hit = _OVERRIDES.get(root)
    if hit and now - hit[0] < FOLDERS_TTL:
        return hit[1]
    got = F.read_json_or(overrides_path(root), {}, want=dict)
    got = {str(k): {f: x for f, x in v.items() if is_show_field(f)}
           for k, v in got.items() if isinstance(v, dict)}
    _OVERRIDES[root] = (now, got)
    return got


def save_show_overrides(root: str, target_id: str, fields: dict) -> str:
    """This show's changes to one model, replaced; empty values go, none at all removes it.
    Only is_show_field's are kept; a mapping's null stays (that value isn't sent). The path
    written."""
    path = overrides_path(root)
    all_ = dict(F.read_json_or(path, {}, want=dict))
    kept = {f: v for f, v in fields.items() if is_show_field(f)
            and (v or (v is None and f.startswith(SHOW_FIELD_PREFIX)))}
    if kept:
        all_[target_id] = kept
    else:
        all_.pop(target_id, None)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    F.write_json(path, all_)
    forget_targets()
    return path


@contextlib.contextmanager
def trying(target_id: str, fields: dict | None = None, spec: dict | None = None):
    """While it is open, `target_id` loads with `fields` over what is saved (and, given `spec`,
    as that target.json, not saved yet), as a render would see it: how a change is previewed
    before it is saved."""
    token = _TRYING.set({"id": target_id, "fields": dict(fields or {}), "spec": spec})
    scope = _SCOPE.set({})
    try:
        yield
    finally:
        _SCOPE.reset(scope)
        _TRYING.reset(token)


def _unsaved(tried: dict) -> Target:
    """A target.json not saved yet, as a target: it has no folder of its own, so it loads from
    a hosted model's (its code is a builtin's)."""
    if "target" not in tried:
        spec = tried["spec"]
        base = _load_folder("video", "seedance_2_5", os.path.join(HERE, "video", "seedance_2_5"))
        tried["target"] = Target(base.folder, spec)
    return tried["target"]


def _with_show_fields(t: Target, root: str | None) -> Target:
    """`t` with what the show changes of it: `root`'s, else the first show in force that does.
    A show's own target has it in its target.json, so it has none here."""
    fields = {}
    if not (t.custom and scope_of(t.folder) == "show"):
        for r in ((root,) if root else ()) + thread_roots():
            fields = show_overrides(r).get(t.id) or {}
            if fields:
                break
    tried = _TRYING.get()
    if tried and tried["id"] == t.id:
        fields = {**fields, **tried["fields"]}
    return _with_fields(t, fields)


def _with_fields(t: Target, fields: dict) -> Target:
    """A copy of `t` with `fields` (dotted places in its target.json) set; `t` for none."""
    if not fields:
        return t
    key = (t.folder, t.id, json.dumps(fields, sort_keys=True))
    hit = _OVERLAID.get(key)
    if hit and hit[0] is t:
        return hit[1]
    spec = copy.deepcopy(t.spec)
    for place, value in fields.items():
        at = spec
        *path, last = place.split(".")
        # the same place whoever serves the model
        if path[0] == "router" and spec.get("router") is None and spec.get("api") is not None:
            path[0] = "api"
        for name in path:
            at = at.setdefault(name, {})
        if value is None:
            at.pop(last, None)
        else:
            at[last] = value
    made = Target(t.folder, spec)
    made.shipped_spec = t.shipped_spec
    made.show_fields = dict(fields)
    made.before_overrides = t
    if len(_OVERLAID) > 256:
        _OVERLAID.clear()
    _OVERLAID[key] = (t, made)
    return made


def list_targets(kind: str | None = None, root: str | None = None) -> list[Target]:
    """Every target, the repo's first, then the custom ones of `root`'s show and
    of the shows this thread has open. A custom target that takes a built-in's
    name is left out — the built-in is what renders — and one whose target.json
    can't be read is skipped here; load_target names both."""
    return list(_scoped(("list", kind, root, thread_roots()), lambda: _list_targets(kind, root)))


def _list_targets(kind: str | None, root: str | None) -> list[Target]:
    folders = _folders(root)
    repo_ids = {(k, n) for k, n, f in folders if not is_custom(f)}
    out = []
    for k, name, folder in folders:
        if kind is not None and k != kind:
            continue
        if is_custom(folder) and (k, name) in repo_ids:
            continue
        try:
            out.append(_with_show_fields(_load_folder(k, name, folder), root))
        except (TargetError, OSError, ValueError, KeyError):
            continue
    return out


def shadowed_custom(root: str) -> list[str]:
    """Folders of one show's custom targets that take a built-in's name, so they
    are ignored. Saving such a target is refused; this finds the ones that got
    there another way (a copied folder, a renamed built-in), for a warning."""
    repo_ids = {(k, n) for k, n, f in _folders() if not is_custom(f)}
    return [f for k, n, f in custom_folders(root) if (k, n) in repo_ids]


# what a shipped graph once held and can do without, still in a workflow saved in ComfyUI or
# a job queued before the target changed: H3's sparse attention before Spark
# (docs/SPARSE_ATTENTION.md), which `attention: sla` still puts in; and the node
# `attention: full_fast` does
RETIRED_BYPASS = {"H3SLAAttention": "model", "ModelAttentionBackend": "model"}


def bypassable() -> dict[str, str]:
    """Every node class some target can do without, and the input its output
    passes through when it's spliced out (bindings' `bypass_if_missing`, and
    RETIRED_BYPASS)."""
    out: dict[str, str] = dict(RETIRED_BYPASS)
    for t in list_targets():
        for ctype, via in t.binding.bypass.items():
            out.setdefault(ctype, via)
    return out


def forget_targets() -> None:
    """Drop the cache (a custom target.json was written or deleted)."""
    _CACHE.clear()
    _FOLDERS.clear()
    _OVERRIDES.clear()
    _OVERLAID.clear()


def machine_default(kind: str) -> str:
    """The target a series that names none uses on this machine, for `kind`
    (video, image): the settings' `default_targets` (the user's choice), else
    `detected_targets` (what edit.detect_defaults found installed), else the
    built-in default (DEFAULT_TARGETS). One that no longer exists is skipped."""
    builtin = DEFAULT_TARGETS[kind]
    s = _settings()[1]
    if s is None:
        return builtin
    for tid in (s.default_targets.get(kind), s.detected_targets.get(kind)):
        if not tid:
            continue
        try:
            load_target(tid, kind)
        except (TargetError, ValueError, OSError):
            continue
        return tid
    return builtin


def default_candidates(kind: str) -> list[Target]:
    """The targets that may become the default by being installed, in the
    order they're preferred (target.json `default_rank`): local ones only,
    never a draft or a paid hosted model."""
    out = [t for t in list_targets(kind)
           if t.default_rank is not None and not t.draft and not is_hosted(t.spec)]
    return sorted(out, key=lambda t: (t.default_rank, t.id))


def video_target(series_cfg: dict | None = None) -> Target:
    """The series config's video target (`series.target`, else this machine's
    default: machine_default)."""
    tid = ((series_cfg or {}).get("series") or {}).get("target") or machine_default("video")
    return load_target(tid, "video")


def first_target(series_cfg: dict | None = None) -> str | None:
    """The series config's `series.first_target`: the video target a
    `continuous: first` shot renders on when its own target reads no first
    keyframe (H3 Ref2VA, FastH3 Omni, H3 Singularity), over that target's own
    partner (target.json `continuous.first`). None when unset. ValueError for
    one that isn't a video target reading a first keyframe."""
    tid = ((series_cfg or {}).get("series") or {}).get("first_target")
    if tid in (None, ""):
        return None
    can = [t.id for t in list_targets("video") if "first" in continuous_modes(t)]
    if not isinstance(tid, str) or tid not in can:
        raise ValueError(f"series.json series.first_target: {tid!r} is not a video target that "
                         f"reads a first keyframe (known: {', '.join(can)})")
    return tid


# A keyframe with no model chosen: the first of these that is ready, else the refs target
DEFAULT_KEYFRAME_TARGETS = ("qwen_image_21", "flux2_klein_edit")
# An edit with no model chosen, when it is ready: a character on the first, anything else
# on the second, each falling back to the other (refs.image_defaults)
DEFAULT_PERSON_EDIT_TARGET = "flux3_klein"
DEFAULT_EDIT_TARGET = "qwen_image_21"


REFS_TARGET_KINDS = {"target": "image", "keyframe_target": "image", "edit_target": "image",
                     "turn_target": "image", "voice_target": "audio", "ambience_target": "ambience"}


def can_edit(t: "Target | None") -> bool:
    """An image target that edits a picture: it reads at least one reference
    image (target.json capabilities `mode: "edit"`, `max_refs` >= 1)."""
    c = t.capabilities() if t is not None else {}
    return c.get("mode") == "edit" and int(c.get("max_refs") or 0) >= 1


def renders_dub_track(t: "Target") -> bool:
    """A video target that renders a dub track (target.json `capabilities.dub_track`): the
    shot tiny, its voices cloned, kept for its sound (jobs.RenderRequest.dub_track)."""
    return t.kind == "video" and bool((t.spec.get("capabilities") or {}).get("dub_track"))


def voice_targets() -> list["Target"]:
    """What can voice a line, the one list the series config's `refs.voice_target` takes:
    the audio targets (a voice sample from a description) and the video targets that
    render a dub track. A voice sample is made on an audio one (audio_target), a dub track
    on a video one (dub_target): each falls back to its default when the series names the
    other kind."""
    return list_targets("audio") + [t for t in list_targets("video") if renders_dub_track(t)]


def voice_kind(tid: str) -> str | None:
    """"audio" or "video" for an id voice_targets has, else None."""
    for t in voice_targets():
        if t.id == tid:
            return t.kind
    return None


REFS_SIZES = ("view_size", "plate_size", "group_size", "object_size", "tour_size")
REFS_SIZE_RANGE = (256, 4096)


def refs_size(series_cfg: dict | None, key: str) -> tuple[int, int] | None:
    """The series config's `refs.<key>` (one of REFS_SIZES, "2048x2048") as
    (w, h), None when it says none. ValueError when it isn't a size."""
    raw = (series_cfg or {}).get("refs") or {}
    v = raw.get(key) if isinstance(raw, dict) else None
    if v in (None, ""):
        return None
    m = re.fullmatch(r"\s*(\d+)\s*[xX\u00d7]\s*(\d+)\s*", v) if isinstance(v, str) else None
    lo, hi = REFS_SIZE_RANGE
    if not m or not all(lo <= int(n) <= hi for n in m.groups()):
        raise ValueError(f"series.json refs.{key}: {v!r} is not a size: WIDTHxHEIGHT, {lo} to {hi} "
                         f"pixels a side, e.g. 2048x2048")
    return int(m.group(1)), int(m.group(2))


def refs_block(series_cfg: dict | None) -> dict:
    """The series config's `refs` block ({"target", "keyframe_target",
    "edit_target", "voice_target", "ambience_target"}), validated: the first
    two must name an image target, `edit_target` an image target that can edit
    a picture (can_edit), `voice_target` an audio one, `ambience_target` an
    ambience one (a place's bed). Its sizes (REFS_SIZES) are checked here and
    read by refs_size. ValueError otherwise."""
    raw = (series_cfg or {}).get("refs") or {}
    if not isinstance(raw, dict):
        raise ValueError("series.json `refs` must be an object: {\"target\": \"<image target>\", "
                         "\"keyframe_target\": \"<image target>\", "
                         "\"voice_target\": \"<audio target>\"}")
    out = {}
    for k, kind in REFS_TARGET_KINDS.items():
        v = raw.get(k)
        if v in (None, ""):
            continue
        if k == "voice_target":
            known = [t.id for t in voice_targets()]
            what = "an audio target or a video target that renders a dub track"
        elif k in ("edit_target", "turn_target"):
            known = [t.id for t in list_targets("image") if can_edit(t)]
            what = "an image target that can edit a picture (one that reads reference images)"
        else:
            known = [t.id for t in list_targets(kind)]
            what = f"an {kind} target"
        if not isinstance(v, str) or v not in known:
            raise ValueError(f"series.json refs.{k}: {v!r} is not {what} "
                             f"(known: {', '.join(known)})")
        out[k] = v
    for k in REFS_SIZES:
        refs_size(series_cfg, k)
    tour_steps(series_cfg)
    return out


TOUR_STEPS = (1, 50)


def tour_steps(series_cfg: dict | None) -> int | None:
    """The series config's `refs.tour_steps`: a tour's steps (seriesmith/tour.py;
    8 is the turbo LoRA the tour workflow carries, any other count renders the
    full model). None when it says none. ValueError when it isn't a count."""
    raw = (series_cfg or {}).get("refs") or {}
    v = raw.get("tour_steps") if isinstance(raw, dict) else None
    if v in (None, ""):
        return None
    lo, hi = TOUR_STEPS
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise ValueError(f"series.json refs.tour_steps: {v!r} is not a count of steps, {lo} to {hi}")
    return v


def image_target(series_cfg: dict | None = None) -> Target:
    """The image target that makes this series' refs: the series config's
    `refs.target`, else this machine's default (machine_default: krea2 unless
    another was found installed)."""
    return load_target(refs_block(series_cfg).get("target") or machine_default("image"),
                       "image")


def audio_target(series_cfg: dict | None = None) -> Target:
    """The audio target that makes this series' voice samples: the series
    config's `refs.voice_target` when it's an audio target, else ltx2_voice (a
    video voice model makes dub tracks, not samples: dub_target)."""
    v = refs_block(series_cfg).get("voice_target")
    return load_target(v if v and voice_kind(v) == "audio" else DEFAULT_AUDIO_TARGET, "audio")


def dub_target(series_cfg: dict | None = None, chosen: str | None = None) -> str:
    """The video target a dub track renders on: `chosen` (the editor's episode choice) or
    the series config's `refs.voice_target` when it renders one, else H3 Ref2VA."""
    for v in (chosen, refs_block(series_cfg).get("voice_target")):
        if v and voice_kind(v) == "video":
            return v
    return DEFAULT_DUB_TARGET


def default_keyframe_target(ready=None) -> Target | None:
    """The first of DEFAULT_KEYFRAME_TARGETS that `ready(target)` says can
    render here (None: assume it can); None when neither can."""
    for tid in DEFAULT_KEYFRAME_TARGETS:
        t = load_target(tid, "image")
        if ready is None or ready(t):
            return t
    return None


def keyframe_target(series_cfg: dict | None = None, ready=None) -> Target:
    """The image target that makes shot keyframes: the series config's
    `refs.keyframe_target`, else default_keyframe_target, else the refs target."""
    block = refs_block(series_cfg)
    if block.get("keyframe_target"):
        return load_target(block["keyframe_target"], "image")
    return default_keyframe_target(ready) or image_target(series_cfg)


def repo_workflow(name: str) -> str | None:
    """The repo copy of the workflow a binding knows by `name` (its name among
    ComfyUI's saved workflows), or None."""
    for t in list_targets():
        if t.binding.workflow_name == name and t.binding.workflow \
                and os.path.isfile(t.binding.workflow):
            return t.binding.workflow
    return None


def target_for_workflow(name: str) -> Target | None:
    for t in list_targets():
        if t.binding.workflow_name == name:
            return t
    return None


# ---------------------------------------------------------------------------
# profiles and target selection
# ---------------------------------------------------------------------------

REF_IMAGE_SHORT = (256, 2048)           # or the short side of a subject's picture, in pixels
REF_IMAGE_SIZES = ("match", "max")      # how large H3 reads each picture (Target.preset)

PROFILE_KEYS = ("target", "model", "loras", "steps", "attention", "sla", "look", "lens")


def normalize_loras(value, where: str) -> list[dict]:
    """A LoRA list from a profile: "name", "name:0.6", {"name", "strength"}, or
    "none" for no LoRA at all."""
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        raise ValueError(f"{where}: loras must be a list of LoRA names")
    out = []
    for lo in value:
        if isinstance(lo, dict) and isinstance(lo.get("name"), str) and lo["name"]:
            s = lo.get("strength", 1.0)
            if isinstance(s, bool) or not isinstance(s, (int, float)):
                raise ValueError(f"{where}: LoRA {lo['name']} strength must be a number")
            out.append({"name": lo["name"], "strength": float(s)})
        elif isinstance(lo, str) and lo.strip():
            spec = lo.strip()
            if spec.lower() in ("none", "off", "-"):
                continue
            name, _, strength = spec.rpartition(":")
            try:
                out.append({"name": name, "strength": float(strength)} if name
                           else {"name": spec, "strength": 1.0})
            except ValueError:
                out.append({"name": spec, "strength": 1.0})
        else:
            raise ValueError(f"{where}: each LoRA is a name or {{\"name\", \"strength\"}}")
    return out


def series_profiles(series_cfg: dict) -> dict[str, dict]:
    """The series config's `profiles`, validated: {name: {target?, model?,
    loras?, steps?}} with only the keys the profile sets. Keys starting with
    `_` are comments, as in `subjects`."""
    raw = series_cfg.get("profiles") or {}
    if not isinstance(raw, dict):
        raise ValueError("series.json `profiles` must be an object of named profiles")
    out = {}
    for name, p in raw.items():
        if name.startswith("_"):
            continue
        where = f"series.json profile '{name}'"
        if not isinstance(p, dict):
            raise ValueError(f"{where} must be an object ({', '.join(PROFILE_KEYS)})")
        unknown = [k for k in p if k not in PROFILE_KEYS and not k.startswith("_")]
        if unknown:
            raise ValueError(f"{where}: unknown key(s) {', '.join(unknown)} "
                             f"(one of {', '.join(PROFILE_KEYS)})")
        prof = {}
        for k in ("target", "model"):
            if p.get(k) is not None:
                if not isinstance(p[k], str) or not p[k].strip():
                    raise ValueError(f"{where}: {k} must be a name")
                prof[k] = p[k].strip()
        if p.get("steps") is not None:
            if isinstance(p["steps"], bool) or not isinstance(p["steps"], int) or p["steps"] < 1:
                raise ValueError(f"{where}: steps must be a whole number of 1 or more")
            prof["steps"] = p["steps"]
        if p.get("loras") is not None:
            prof["loras"] = normalize_loras(p["loras"], where)
        if p.get("sla") is not None and p["sla"] not in ir.SLA_WAS:
            raise ValueError(f"{where}: sla must be on or off")
        if p.get("attention") is not None and p["attention"] not in ir.ATTENTIONS:
            raise ValueError(f"{where}: attention must be one of {', '.join(ir.ATTENTIONS)}")
        if ir.attention_of(p):
            prof["attention"] = ir.attention_of(p)
        # look and lens reach the prompt, not the render (core.story, via
        # series_config.profile_styles, which checks them)
        out[name] = prof
    return out


def _profile(profiles: dict, name: str | None, where: str) -> dict:
    if not name:
        return {}
    if name not in profiles:
        raise ValueError(f"{where}: profile '{name}' is not in series.json's profiles "
                         f"({', '.join(sorted(profiles)) or 'there are none'})")
    return profiles[name]


def render_layers(series_cfg: dict, seq: dict, shot: dict,
                  profiles: dict | None = None) -> list[dict]:
    """A shot's render settings, most specific first: [shot lines, shot
    profile, sequence lines, sequence profile]. `seq` and `shot` are the
    parser's dicts (keys model / lora / steps / profile / target)."""
    profiles = series_profiles(series_cfg) if profiles is None else profiles
    return [shot, _profile(profiles, shot.get("profile"), f"shot {shot['id']}"),
            seq, _profile(profiles, seq.get("profile"), f"sequence {seq['id']}")]


def layered(layers: list[dict], key: str, default=None, present: bool = False):
    """The first layer's `key`: set means truthy, or merely present with
    `present` (how steps has always worked)."""
    for layer in layers:
        if (key in layer) if present else layer.get(key):
            return layer[key]
    return default


def _lora_names(v) -> list[str]:
    """The file names a `lora:` value names: one, or a chain separated by
    commas, each maybe with its strength (":0.6"); none for none/off/-."""
    if not isinstance(v, str):
        return []
    out = []
    for one in (x.strip() for x in v.split(",")):
        if one and one.lower() not in ("none", "off", "-"):
            out.append(one.rpartition(":")[0] if re.search(r":\d*\.?\d+$", one) else one)
    return out


def layered_lora(layers: list[dict]) -> tuple[str, object] | None:
    """("lora", "name") from a script line or ("loras", [..]) from a profile,
    whichever layer sets one first; None if none does."""
    for layer in layers:
        if layer.get("lora"):
            return "lora", layer["lora"]
        if "loras" in layer:
            return "loras", layer["loras"]
    return None


def continuous_modes(t: "Target") -> set[str]:
    """The `continuous:` modes a target renders (docs/CONTINUOUS.md): `first`
    when it reads a first keyframe, `multishot` when its target.json has a
    `multishot` form (docs/MULTISHOT.md), plus its `continuous.modes`."""
    modes = set((t.spec.get("continuous") or {}).get("modes") or ())
    if "first" in (t.recipe.get("keyframes") or ()):
        modes.add("first")
    if (t.spec.get("multishot") or {}).get("form"):
        modes.add("multishot")
    return modes


def shot_targets(story, series_cfg: dict) -> dict[str, str]:
    """{shot id: the video target it renders on}, in script order, after
    checking every `profile:` and `target:` the script names. Each shot layers
    like any render setting: the series config's `series.target` -> sequence
    profile -> sequence `target:` -> shot profile -> shot `target:`. A target
    no video target is called is an error naming the known ones.

    A continuous shot (`continuous:`, docs/CONTINUOUS.md) needs a target that
    renders its mode. `first` on one that reads no first keyframe (H3 Ref2VA)
    renders on that target's partner for it (its target.json `continuous.first`:
    H3 FL2VA), or the series config's `series.first_target` when it names one --
    unless the shot names its own target, which is then an error, as is a mode
    neither renders. `latent` renders on a target whose
    `continuous.modes` lists it (H3 Ref2VA)."""
    profiles = series_profiles(series_cfg)
    default = video_target(series_cfg)
    known = [x.id for x in list_targets("video")]
    first = first_target(series_cfg)
    out = {}
    for sq in story.sequences:
        seq = {"id": sq.id, "profile": sq.profile, "target": sq.target}
        head = None                  # the first shot of the multishot group being read
        for i, s in enumerate(sq.shots):
            shot = {"id": s.id, "profile": s.profile, "target": s.target}
            tid = layered(render_layers(series_cfg, seq, shot, profiles), "target",
                          default.id)
            if tid not in known:
                raise ValueError(f"shot {s.id}: target '{tid}' is not a video target "
                                 f"(known: {', '.join(known)})")
            mode = s.continues(sq) if hasattr(s, "continues") else None
            if mode == "multishot":
                if i == 0:
                    raise ValueError(
                        f"shot {s.id}: `continuous: multishot` on the first shot of # {sq.id}: "
                        f"a group is rendered with the shot before it in its sequence, and "
                        f"there is none. Write it on the shots after this one, or under the "
                        f"# header for every shot after the first")
                head = head or sq.shots[i - 1]
                out[s.id] = multishot_target(s, head, out[head.id], tid, known)
                continue
            head = None
            if mode:
                tid = continuous_target(s.id, mode, load_target(tid, "video"), bool(s.target),
                                        known, first)
            out[s.id] = tid
    return out


def multishot_target(s, head, head_tid: str, tid: str, known: list[str]) -> str:
    """The target a `continuous: multishot` shot renders on (shot_targets):
    its group's, which is its first shot's (docs/MULTISHOT.md) -- a group is
    one generation, so one target. A shot that names its own target or
    profile must name the same one; the group's target must have a multishot
    form."""
    if (s.target or s.profile) and tid != head_tid:
        raise ValueError(f"shot {s.id}: `continuous: multishot` renders in one generation with "
                         f"{head.id} on {head_tid}, but {s.id} names {tid}: a group is one "
                         f"target. Drop {s.id}'s own target, or break the group with "
                         f"`continuous: none`")
    if "multishot" not in continuous_modes(load_target(head_tid, "video")):
        can = [x.id for x in list_targets("video")
               if "multishot" in continuous_modes(x) and not x.draft]
        raise ValueError(f"shot {s.id}: `continuous: multishot` needs a target that renders "
                         f"more than one shot in a generation ({', '.join(can)}); {head_tid}, "
                         f"{head.id}'s, doesn't. Name one of those on {head.id}, or render the "
                         f"shots one by one with `continuous: none`")
    return head_tid


def subject_slots(t: "Target") -> int | None:
    """How many subjects one generation of `t` takes as pictures: its
    `capabilities.max_subjects`, else its slots; None when they are packed
    into one picture with no fixed limit, 0 when it takes none (words only)."""
    caps = t.spec.get("capabilities") or {}
    if caps.get("max_subjects") is not None:
        return int(caps["max_subjects"])
    if t.recipe.get("subject_slots"):
        return len(t.recipe["subject_slots"])
    if t.recipe.get("reference_sheet") or t.recipe.get("reference_image"):
        return None
    return 0


def multishot_check(story, series_cfg: dict) -> list[str]:
    """The warnings about the episode's `continuous: multishot` groups
    (docs/MULTISHOT.md); ValueError for a group its target can't render. A
    group is one generation, so its pictures are its shots' together: every
    subject once, the first picture named of each person (a wardrobe variant
    named in a later shot isn't sent), and one plate, the first shot's (its
    target's `multishot.plates`), the others' places in words."""
    from seriesmith.core.series_config import variant_of
    by_shot = shot_targets(story, series_cfg)
    variants = variant_of(series_cfg)
    book = series_cfg.get("subjects") or {}
    name = lambda sid: (book.get(sid) or {}).get("name", sid)  # noqa: E731
    out = []
    for sq in story.sequences:
        for group in sq.multishot_groups():
            head = group[0]
            ids = f"{head.id}-{group[-1].id}"
            t = load_target(by_shot[head.id], "video")
            sent, person_of, dropped = [], {}, []
            for sh in group:
                for sid in list(sh.cast) + [p for p in sh.props if p not in sh.cast]:
                    who = variants.get(sid, sid)
                    if who in person_of:
                        if person_of[who] != sid and (sh.id, sid) not in dropped:
                            dropped.append((sh.id, sid))
                        continue
                    person_of[who] = sid
                    sent.append(sid)
            slots = subject_slots(t)
            if slots and len(sent) > slots:
                raise ValueError(
                    f"shots {ids}: a `continuous: multishot` group sends every shot's subjects "
                    f"in one generation, {len(sent)} ({', '.join(name(x) for x in sent)}), and "
                    f"{t.id} takes {slots}. Split the group; or, for people in the "
                    f"background, make them one group subject (a character with `members`: one "
                    f"picture of them all, one slot, docs/AUTHORING.md \"A group: the same "
                    f"extras every shot\"); or describe some in the action instead of naming "
                    f"them in `who:` / `with:`")
            for sid_shot, sid in dropped:
                out.append(f"shots {ids}: {sid_shot} names {sid}, but the group already sends "
                           f"{person_of[variants.get(sid, sid)]} for {name(sid)}: one picture a "
                           f"person in a generation, so {sid}'s isn't sent (its `design` is "
                           f"still in {sid_shot}'s words)")
            # how many plates a generation takes: "all" sends every shot's (Seedance)
            plates = (t.spec.get("multishot") or {}).get("plates", 1)
            plates = 0 if plates == "all" else int(plates)
            first_plate = head.plate or sq.location
            if plates:
                for sh in group[1:]:
                    if (sh.plate or sq.location) != first_plate:
                        close = framing.canonical(sh.size) in ("ecu", "cu")
                        out.append(f"shots {ids}: {sh.id}'s plate, {sh.plate or sq.location}, isn't "
                                   f"sent as a picture: a {t.id} generation takes one plate, "
                                   f"{head.id}'s ({first_plate}); "
                                   + (f"{sh.id}, a close-up, is a blurred crop of it"
                                      if close else f"{sh.id}'s place is in its words"))
            if head.continues(sq) == "first":
                out.append(f"shots {ids}: the group opens on {head.id}'s first keyframe "
                           f"(`continuous: first`), so it renders on {t.id} from words and that "
                           f"frame, without its subjects' pictures")
    return out


def continuous_target(shot_id: str, mode: str, t: "Target", named: bool,
                      known: list[str], first: str | None = None) -> str:
    """The target a shot continuing by `mode` renders on (shot_targets).
    `first`: the series config's `series.first_target`, which a `first` shot
    goes to over the target's own partner. A target that reads the mode
    renders it itself, unless it names a partner for it (H3 Ref2VA, which can
    open on a first frame, still sends a `continuous: first` shot to FL2VA
    unless `first_target` says otherwise)."""
    partner = (t.spec.get("continuous") or {}).get(mode)
    partner = partner if isinstance(partner, str) else None    # `latent` holds settings
    reads = mode in continuous_modes(t)
    if mode == "first" and first and (partner or not reads):
        # the series config's first-frame model, over the partner (it may be t itself:
        # H3 Ref2VA opening on the frame, its pictures kept)
        partner = first
    if named and reads:
        return t.id                      # the shot asked for this target, and it can
    if partner == t.id or (reads and not partner):
        return t.id
    if partner and partner in known and not named:
        return partner
    if reads:
        return t.id
    # what a shot can name: a draft (not switched on yet) isn't offered
    can = [x.id for x in list_targets("video") if mode in continuous_modes(x) and not x.draft]
    if named:
        raise ValueError(f"shot {shot_id}: `continuous: {mode}` on {t.id}, which the shot names, "
                         f"but {t.id} can't render it: name one that can ({', '.join(can)}), or "
                         f"drop the shot's `target:`")
    raise ValueError(f"shot {shot_id}: `continuous: {mode}` needs a target that renders it "
                     f"({', '.join(can)}); {t.id} doesn't")


def episode_targets(story, series_cfg: dict) -> list[tuple[Target, set[str] | None]]:
    """How a build splits an episode: [(target, shot ids)], the series target
    first. The series target's ids are None when every shot is its own (the
    whole episode compiles as it always has, byte for byte); it is listed even
    when no shot uses it, because shotlist.json is always written."""
    by_shot = shot_targets(story, series_cfg)
    default = video_target(series_cfg)
    others: dict[str, set[str]] = {}
    for sid, tid in by_shot.items():
        if tid != default.id:
            others.setdefault(tid, set()).add(sid)
    if not others:
        return [(default, None)]
    mine = {sid for sid, tid in by_shot.items() if tid == default.id}
    return [(default, mine)] + [(load_target(t, "video"), ids)
                                for t, ids in sorted(others.items())]


def episode_target(story, series_cfg: dict) -> Target:
    """The series target, after checking every `profile:` and `target:` the
    script names (shot_targets). Shots on other targets are compiled into
    their own shotlists (episode_targets)."""
    shot_targets(story, series_cfg)
    return video_target(series_cfg)


# ---------------------------------------------------------------------------
# model families: is this file the model a target's param needs?
# ---------------------------------------------------------------------------

# (loader class, widget) -> the ComfyUI models folder its files come from
MODEL_FOLDERS: dict[tuple, str] = {
    ("UNETLoader", "unet_name"): "diffusion_models",
    ("UnetLoaderGGUF", "unet_name"): "diffusion_models",
    ("CheckpointLoaderSimple", "ckpt_name"): "checkpoints",
    ("AudioEncoderLoader", "audio_encoder_name"): "audio_encoders",
    ("LTXVAudioVAELoader", "ckpt_name"): "checkpoints",
    ("LTXAVTextEncoderLoader", "ckpt_name"): "checkpoints",
    ("LTXAVTextEncoderLoader", "text_encoder"): "text_encoders",
    ("CLIPLoader", "clip_name"): "text_encoders",
    ("DualCLIPLoader", "clip_name1"): "text_encoders",
    ("DualCLIPLoader", "clip_name2"): "text_encoders",
    ("VAELoader", "vae_name"): "vae",
    ("LatentUpscaleModelLoader", "model_name"): "latent_upscale_models",
    ("ModelPatchLoader", "name"): "model_patches",
    ("LoraLoaderModelOnly", "lora_name"): "loras",
    ("LoraLoader", "lora_name"): "loras",
}

MODEL_MATCHES = ("name", "fingerprint", "mismatch", "unknown", "unchecked")


def series_model_families(series_cfg: dict | None) -> dict[str, list[str]]:
    """The series config's `model_families`: {family: [globs]} that extend
    the targets' own name patterns (docs/AUTHORING.md). Keys starting with
    `_` are comments. ValueError on a malformed block."""
    raw = (series_cfg or {}).get("model_families")
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError("series.json `model_families` must be an object: "
                         "{\"<family>\": [\"<glob>\", ...]}")
    out = {}
    for fam, pats in raw.items():
        if fam.startswith("_"):
            continue
        if isinstance(pats, str):
            pats = [pats]
        if not isinstance(pats, list) or not all(isinstance(p, str) and p.strip() for p in pats):
            raise ValueError(f"series.json model_families.{fam} must be a list of file name "
                             f"patterns, e.g. [\"my_merge*\"]")
        out[fam] = [p.strip() for p in pats]
    return out


def family_names(extra: dict | None = None) -> dict[str, list[str]]:
    """{family: [globs]}: every target's declared patterns, plus `extra` (the
    series config's model_families). Used to tell variants apart by name."""
    out: dict[str, list[str]] = {}
    for t in list_targets():
        for m in t.models.values():
            have = out.setdefault(m["family"], [])
            have += [p for p in m["patterns"] if p not in have]
    for fam, pats in (extra or {}).items():
        have = out.setdefault(fam, [])
        have += [p for p in pats if p not in have]
    return out


def model_stem(name: str) -> str:
    """A model file's name without its folder and .safetensors."""
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    return base[:-len(".safetensors")] if base.lower().endswith(".safetensors") else base


def check_model(target: Target, param: str, filename: str, resolve=None,
                extra: dict | None = None, cache=None) -> dict | None:
    """Is `filename` a model of the family `target` wants for `param`?
    None when the target declares no family for it (or no file is set).

    `resolve(folder, name)` finds the file on disk (None: not found); with
    `resolve` None only the name is checked. `extra` is the series config's
    model_families; `cache` a modelid.ModelIdCache. The answer is
    {"param", "file", "family", "label", "patterns", "match", "found",
    "message", "block"}, `match` one of

      name         the name matches the family's patterns (nothing is read)
      fingerprint  it doesn't, but the header says it is that family (or a
                   parent family the header can't narrow; `message` says so)
      mismatch     the header says another family, or with no header to read
                   the name matches only other families' patterns: `block` is
                   true (queueing stops unless the request allows a model
                   mismatch)
      unknown      the header says nothing h3pipe can compare, or the file
                   isn't found
      unchecked    no models folder to read, and the name alone didn't match
    """
    spec = target.models.get(param)
    if not spec or not filename:
        return None
    fam, label = spec["family"], modelid.family_label(spec["family"])
    pats = list(spec["patterns"]) + [p for p in (extra or {}).get(fam, [])
                                     if p not in spec["patterns"]]
    out = {"param": param, "file": filename, "family": fam, "label": label, "patterns": pats,
           "match": "name", "found": None, "message": "", "block": False}
    if modelid.name_matches(filename, pats):
        return out
    who = f"{param} {model_stem(filename)}"
    path = resolve(spec["folder"], filename) if resolve is not None and spec["folder"] else None
    if not path:
        # no header to read (the standalone server has no models folder to look in): a
        # name that is plainly another family's is enough to refuse it (percival: an
        # Ideogram 4.6 file saved on a Krea 2 ref crashed its sampler on a shape mismatch)
        named = [f for f in modelid.name_family(filename, family_names(extra)) if f != fam]
        rels = {modelid.relation(f, fam) for f in named}
        if named and rels == {"different"}:
            other = modelid.family_label(named[0])
            out.update(match="mismatch", block=True, message=(
                f"{model_stem(filename)} is named like {other}, but this {target.short} "
                f"target's {param} must be {label}"))
            return out
    if resolve is None:
        out.update(match="unchecked", message=(
            f"{who} isn't named like {label} and wasn't fingerprinted (no ComfyUI models "
            f"folder to read: set COMFYUI_PATH)"))
        return out
    if not path:
        out.update(match="unknown", message=(
            f"{who} isn't named like {label} and isn't in ComfyUI's "
            f"{spec['folder'] or 'models'} folder, so it wasn't fingerprinted"))
        return out
    found = modelid.identify(path, family_names(extra), cache, filename=filename)
    out["found"] = found
    rel = modelid.relation(found.get("family"), fam)
    how = found.get("confidence")
    if found.get("base"):                                 # the header's family, the name's variant
        how = f"{found.get('base_confidence')} + name"
    if rel in ("same", "variant"):
        out.update(match="fingerprint", message=(
            f"{who} isn't named like {label}, but its header says {found['label']} ({how})"))
    elif rel == "ambiguous":
        out.update(match="fingerprint", message=(
            f"{who} isn't named like {label}; its header says {found['label']}, which can't "
            f"be told from {label} by its tensors, and the name doesn't say which it is"))
    elif rel == "different" and (found.get("confidence") in ("metadata", "tensors")
                                 or found.get("base")):
        out.update(match="mismatch", block=True, message=(
            f"{model_stem(filename)} is {found['label']} ({how}), but this {target.short} "
            f"target's {param} must be {label}"))
    elif found.get("family"):
        out.update(match="unknown", message=(
            f"{who} isn't named like {label}; it looks like {found['label']} ({how}), "
            f"which h3pipe can't verify against {fam}"))
    else:
        out.update(match="unknown", message=(
            f"{who} isn't named like {label} and its header matches no family h3pipe knows "
            f"({found.get('detail')})"))
    return out


# ---------------------------------------------------------------------------
# requirement tiers: which installed file each model param renders with
# ---------------------------------------------------------------------------
#
# A target's `models` params each have a tier (target.json `models.<param>.tier`):
#
#   required     the target can't render without it (the diffusion model, text
#                encoder, VAEs): its shots are blocked, naming the file and
#                where to get it (`downloads`)
#   accelerator  a turbo / distilled LoRA (or checkpoint): without it the pass
#                renders with its preset's `base` (more steps, real CFG, no LoRA)
#   optional     only a feature needs it (the LTX duration head: `dur: model`)
#
# Each wanted file resolves to an INSTALLED one (ComfyUI's list for the param's
# loader): the file itself, else the best installed file of the same family
# (resolve_file). Resolution never picks a file of another family.

PRECISION = re.compile(r"(?<![a-z0-9])(nvfp4|fp4|fp8|int8|int4|bf16|fp16|fp32)", re.I)


def precision(name: str) -> str | None:
    """The weight precision a file name says (fp8, int8, bf16, ...), or None."""
    m = PRECISION.search(model_stem(name).lower().replace("-", "_"))
    return m.group(1).lower() if m else None


def _captured(rx: str, name: str) -> str | None:
    m = re.search(rx, model_stem(name), re.I)
    if not m:
        return None
    return (m.group(1) if m.groups() else m.group(0)).lower()


def keeps(spec: dict, want: str, cand: str) -> bool:
    """A substitute `cand` keeps what `want` says in each of the spec's `keep`
    regexes (the same step count, noise stage, distilled vs dev): when the
    wanted name has a match, the candidate must match with the same word."""
    for rx in spec.get("keep") or []:
        w = _captured(rx, want)
        if w is not None and _captured(rx, cand) != w:
            return False
    return True


def _same_file(a: str, b: str) -> bool:
    """Two names of one file: equal, or equal once ComfyUI's subfolder is
    left off ("LTX-2.3\\x.safetensors" is "x.safetensors")."""
    def norm(s: str) -> str:
        return s.replace("\\", "/").rsplit("/", 1)[-1].lower()
    return a == b or norm(a) == norm(b)


def resolve_file(target: Target, param: str, want: str, installed: list[str],
                 resolve=None, extra: dict | None = None, cache=None,
                 spec: dict | None = None) -> dict | None:
    """The installed file a param renders with for `want`:
    {"using", "how": "exact" | "family", "match": "file" | "name" |
    "fingerprint", "detail"}, or None when nothing installed will do.

    1. `want` itself (also in a subfolder of the models folder);
    2. else the best installed file of the same family: a name match (the
       family's patterns, plus the series config's model_families `extra`)
       beats a fingerprint match (its header, read through `resolve(folder,
       name)`, says the family: only for families a header can tell); a tie
       goes to the file of the same precision as `want` (fp8 / int8 / bf16 /
       fp16), then the shortest name. A candidate must keep the spec's `keep`
       words and match none of its `exclude` globs. Never another family.

    A spec with `prefer` (globs, best first) ranks every installed file its
    patterns name, `want` among them, and the first match wins: Drama 3's
    quantisations, where `want` is the one the Features window downloads and a
    larger one downloaded beside it is what's used; H3's video VAEs, the MT
    fine-tune before the stock one. The series config's model_families patterns
    for the family rank before the target's, so a show chooses its own file."""
    spec = spec if spec is not None else target.models.get(param)
    if spec and spec.get("prefer"):
        own = list((extra or {}).get(spec["family"], []))
        prefer = own + list(spec["prefer"])
        named = [n for n in installed if modelid.name_matches(n, own + list(spec["patterns"]))
                 and not modelid.name_matches(n, spec.get("exclude") or [])]
        if named:
            ranks = [next((i for i, p in enumerate(prefer) if modelid.name_matches(n, [p])),
                          len(prefer)) for n in named]
            using = min(zip(ranks, range(len(named)), named))[2]
            if _same_file(using, want):
                return {"using": using, "how": "exact", "match": "file", "detail": ""}
            return {"using": using, "how": "family", "match": "name",
                    "detail": f"the preferred {modelid.family_label(spec['family'])} installed",
                    # `want` is there too: a choice between files, not a stand-in
                    "chosen": any(_same_file(n, want) for n in installed)}
    for name in installed:
        if _same_file(name, want):
            return {"using": name, "how": "exact", "match": "file", "detail": ""}
    if not spec or not spec.get("family"):
        return None
    fam = spec["family"]
    pats = list(spec["patterns"]) + [p for p in (extra or {}).get(fam, [])
                                     if p not in spec["patterns"]]
    cands = [n for n in installed if keeps(spec, want, n)
             and not modelid.name_matches(n, spec.get("exclude") or [])]
    want_p = precision(want)

    def best(names: list[str]) -> str:
        order = {n: i for i, n in enumerate(names)}
        return min(names, key=lambda n: (precision(n) != want_p, len(model_stem(n)), order[n]))

    named = [n for n in cands if modelid.name_matches(n, pats)]
    if named:
        using = best(named)
        return {"using": using, "how": "family", "match": "name",
                "detail": f"named like {modelid.family_label(fam)}"}
    if resolve is None or not spec.get("folder") or not modelid.has_signature(fam):
        return None
    names = family_names(extra)
    fp = []
    for n in cands:
        path = resolve(spec["folder"], n)
        if not path:
            continue
        found = modelid.identify(path, names, cache, filename=n)
        # the family or one of its variants; never a parent the header can't
        # narrow (that could be the wrong variant: H3 Ref2VA vs FL2VA)
        if modelid.relation(found.get("family"), fam) in ("same", "variant"):
            fp.append(n)
    if fp:
        using = best(fp)
        return {"using": using, "how": "family", "match": "fingerprint",
                "detail": f"its header says {modelid.family_label(fam)}"}
    return None


def lora_spec(target: Target, name: str, slot: bool = False) -> dict:
    """The models spec a LoRA file falls under: the target's `loras` entry
    when the name is of its family; else, for the LoRA in the pass's own
    slot (`slot`: the preset's or the series config's pass `lora`, which is
    the turbo LoRA where `loras` is an accelerator) that entry's tier with no
    family (only that file, else the base); else an anonymous required one
    (a style LoRA from a profile: only that exact file will do)."""
    m = target.models.get("loras")
    if m and modelid.name_matches(name, m["patterns"]):
        return m
    w = target.binding.specs("loras")
    ct = (m or {}).get("class_type") or (w[0].get("class_type") if w else "LoraLoaderModelOnly")
    fld = (m or {}).get("field") or (w[0].get("name") if w else "lora_name")
    return {"family": None, "patterns": [],
            "tier": m["tier"] if (m and slot) else "required", "feature": "",
            "folder": (m or {}).get("folder") or MODEL_FOLDERS.get((ct, fld), "loras"),
            "class_type": ct, "field": fld, "default": None, "keep": [], "exclude": []}


def wanted_files(target: Target, pass_: str, series_cfg: dict | None = None) -> dict:
    """What a pass loads with nothing but the target (and the series config's
    pass blocks) deciding: {param: file} for every model param, plus "loras"
    (a list of {"name", "strength"}; [] for none). For readiness; a job's own
    values come from jobs.model_values."""
    if series_cfg is not None and target.kind == "video":
        p = target.preset(pass_, series_cfg)
    else:
        p = target.presets[pass_]
    final = target.presets.get("final")
    out: dict = {}
    for param, m in target.models.items():
        if param == "loras":
            continue
        if param == "model":
            v = p.model or (final.model if final else None) or m["default"]
        else:
            v = p.extra.get(param) or (final.extra.get(param) if final else None) or m["default"]
        if isinstance(v, str) and v:
            out[param] = v
    lora = p.lora if isinstance(p.lora, str) else ""
    if lora.strip().lower() not in ("", "none", "off", "-"):
        out["loras"] = [{"name": lora, "strength": float(p.extra.get("lora_strength", 1.0))}]
    elif isinstance(p.extra.get("loras"), list):
        out["loras"] = [dict(lo) for lo in p.extra["loras"]]
    else:
        out["loras"] = []
    return out


def lora_slot(target: Target, pass_: str, series_cfg: dict | None = None,
              defaults: dict | None = None) -> set[str]:
    """The LoRA names in a pass's own `lora` slot: the target preset's, the
    series config's pass block's (through Target.preset), and a shotlist's
    `defaults` (its `lora`, or a preset's per-stage `loras`). Where the
    target's `loras` are an accelerator, these are its turbo LoRAs whatever
    they are called (lora_spec)."""
    out: set[str] = set()
    try:
        p = target.preset(pass_, series_cfg) if (series_cfg is not None
                                                and target.kind == "video") \
            else target.presets.get(pass_)
    except Exception:
        p = target.presets.get(pass_)
    layers = [dict(p.extra, lora=p.lora) if p is not None else {}, defaults or {}]
    for layer in layers:
        out.update(_lora_names(layer.get("lora")))
        for x in layer.get("loras") or [] if isinstance(layer.get("loras"), list) else []:
            if isinstance(x, dict) and x.get("name"):
                out.add(x["name"])
    return out


def download_for(target: Target, name: str, folder: str | None = None) -> dict:
    """{"folder", "url", "source"} of a file (target.json `downloads`, by
    name, ignoring a subfolder); url None when there is no record."""
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    d = target.downloads.get(base) or target.downloads.get(name) or {}
    return {"folder": d.get("folder") or folder, "url": d.get("url") or None,
            "source": d.get("source") or f"no download record: search for {base}"}


def _missing(target: Target, param: str, spec: dict, want: str, tier: str) -> dict:
    # an optional file always says what it switches on (features_off lists
    # the same words)
    feature = spec.get("feature") or (f"{param} {model_stem(want)}" if tier == "optional" else "")
    return {"param": param, "tier": tier, "want": want, "family": spec.get("family"),
            "label": modelid.family_label(spec.get("family")),
            **download_for(target, want, spec.get("folder")),
            **({"feature": feature} if feature else {})}


def missing_message(m: dict) -> str:
    """One missing file as a person reads it: the file, the folder, the URL."""
    where = f"models/{m['folder']}" if m.get("folder") else "ComfyUI's models folder"
    get = f"download {m['url']}" if m.get("url") else (m.get("source") or "no download record")
    return f"{m['param']} {m['want']} is not installed ({where}; {get})"


BASE_FILE_KEYS = ("model", "lora", "loras")


def resolve_models(target: Target, pass_: str, wanted: dict, listing, resolve=None,
                   extra: dict | None = None, cache=None, slot=()) -> dict:
    """Resolve every file of `wanted` ({param: file}, plus "loras": a list of
    {"name", "strength", ...} or None) against what is installed.

    `listing(spec)` gives the files ComfyUI offers for a models spec (its
    `folder` / `class_type` / `field`), or None when that can't be known (the
    param is then left alone, as before). `resolve`, `extra` and `cache` are
    resolve_file's. `slot` names the LoRAs in the pass's own `lora` slot
    (lora_spec: the turbo LoRA, whatever the series config calls it).
    Returns

      {"resolved": {param: {"want", "using", "how", "tier"}},
       "missing":  [{"param", "tier", "want", "family", "label", "folder",
                     "url", "source", "feature"?}],
       "blocked":  the missing entries that stop the pass (required files, and
                   an accelerator with no `base` to fall back to),
       "features_off": [feature, ...],
       "files":    {param: the file to load instead} (substitutes only),
       "loras":    the LoRA list to use (None: unchanged),
       "base":     the pass's `base` preset when an accelerator is missing,
       "values":   the base's settings beside its files (steps, cfg, ...),
       "notes":    [what a take's notes should say]}

    `how` is "exact", "family" (another installed file of the family),
    "base" (an accelerator's place taken by the base preset) or "off" (an
    optional file missing: its feature is off)."""
    out = {"resolved": {}, "missing": [], "blocked": [], "features_off": [], "files": {},
           "loras": None, "base": None, "values": {}, "notes": []}
    models = target.models
    accel: list[tuple[str, str]] = []                    # (param, file) not installed
    listed: dict = {}

    def one(param: str, spec: dict, want: str):
        """(resolve_file's answer or None, known): known is False when
        nothing lists the spec's folder."""
        key = (spec.get("folder"), spec.get("class_type"), spec.get("field"))
        if key not in listed:
            try:
                listed[key] = listing(spec)
            except Exception:
                listed[key] = None
        files = listed[key]
        if files is None:
            return None, False
        return resolve_file(target, param, want, list(files), resolve, extra, cache, spec), True

    def lost(param: str, spec: dict, want: str, tier: str) -> dict:
        m = _missing(target, param, spec, want, tier)
        out["missing"].append(m)
        if tier == "required":
            out["blocked"].append(m)
        return m

    for param, want in wanted.items():
        if param == "loras" or not isinstance(want, str) or not want:
            continue
        spec = models.get(param)
        if not spec:
            continue
        r, known = one(param, spec, want)
        if not known:
            continue
        if r:
            out["resolved"][param] = {"want": want, "using": r["using"], "how": r["how"],
                                      "tier": spec["tier"]}
            if r["using"] != want:
                out["files"][param] = r["using"]
            if r["how"] == "family" and not r.get("chosen"):
                out["notes"].append(f"{param} {model_stem(want)} isn't installed: rendered "
                                    f"with {model_stem(r['using'])} ({r['detail']})")
            continue
        miss = lost(param, spec, want, spec["tier"])
        if spec["tier"] == "optional":
            out["resolved"][param] = {"want": want, "using": None, "how": "off",
                                      "tier": "optional"}
            if miss["feature"] not in out["features_off"]:
                out["features_off"].append(miss["feature"])
        elif spec["tier"] == "accelerator":
            accel.append((param, want))

    loras = wanted.get("loras")
    lora_list = [dict(lo) for lo in loras or [] if isinstance(lo, dict) and lo.get("name")] \
        if isinstance(loras, list) else None
    accel_loras: list[str] = []
    if lora_list:
        new, how, tier_of, known_any = [], "exact", "required", False
        for lo in lora_list:
            spec = lora_spec(target, lo["name"], lo["name"] in slot)
            r, known = one("loras", spec, lo["name"])
            if not known:
                new.append(lo)
                continue
            known_any = True
            if spec["tier"] != "required":
                tier_of = spec["tier"]
            if r:
                new.append(dict(lo, name=r["using"]))
                if r["how"] == "family":
                    how = "family"
                    out["notes"].append(f"LoRA {model_stem(lo['name'])} isn't installed: "
                                        f"rendered with {model_stem(r['using'])} ({r['detail']})")
                continue
            miss = lost("loras", spec, lo["name"], spec["tier"])
            if spec["tier"] == "accelerator":
                accel_loras.append(lo["name"])
            elif spec["tier"] == "optional" and miss["feature"] not in out["features_off"]:
                out["features_off"].append(miss["feature"])
        if known_any:
            out["resolved"]["loras"] = {"want": [lo["name"] for lo in lora_list],
                                        "using": [lo["name"] for lo in new
                                                  if lo["name"] not in accel_loras],
                                        "how": how, "tier": tier_of}
            if [lo["name"] for lo in new] != [lo["name"] for lo in lora_list]:
                out["loras"] = new
            lora_list = new

    # the turbo turned off: `lora: none` where the pass's own LoRA slot holds an
    # accelerator. It renders the pass's base preset, as a turbo that isn't
    # installed does: the full model, at the base's steps and sampler.
    turned_off = (isinstance(loras, list) and not lora_list and not accel_loras and any(
        lora_spec(target, n, True)["tier"] == "accelerator" for n in slot))
    if not (accel or accel_loras or turned_off):
        return out
    preset = target.presets.get(pass_)
    base = copy.deepcopy(preset.base) if preset is not None and preset.base else None
    if turned_off and not (accel or accel_loras):
        if base is None:
            return out                     # no base to render: the LoRA is simply off
        out["base"] = base
        out["values"] = {k: v for k, v in base.items()
                         if k not in BASE_FILE_KEYS and k not in models}
        said = ", ".join(f"{k} {v}" for k, v in base.items()
                         if k not in ("loras", "lora") and not isinstance(v, (dict, list)))
        out["notes"].append(f"turbo off (lora: none): rendered with the {pass_} base preset "
                            f"({said}), the full model")
        return out
    if base is None:
        # nothing to fall back to: this pass can't do without its accelerator
        out["blocked"] += [m for m in out["missing"] if m["tier"] == "accelerator"]
        return out
    out["base"] = base
    out["values"] = {k: v for k, v in base.items()
                     if k not in BASE_FILE_KEYS and k not in models}
    # the base's own files are required: it is the fallback
    for param, want in accel:
        bwant = base.get(param)
        using = None
        if bwant:
            spec = dict(models[param], tier="required")
            r, known = one(param, spec, bwant)
            if known and not r:
                lost(param, spec, bwant, "required")
            using = r["using"] if r else bwant
            out["files"][param] = using
        out["resolved"][param] = {"want": want, "using": using, "how": "base",
                                  "tier": "accelerator"}
    base_loras = base.get("loras")
    if base_loras is not None or accel_loras:
        cur = lora_list or []
        fams = {lora_spec(target, lo["name"]).get("family") for lo in base_loras or []}
        fams.discard(None)

        def replaced(lo: dict) -> bool:
            s = lora_spec(target, lo["name"], lo["name"] in slot)
            return (lo["name"] in accel_loras or s["tier"] == "accelerator"
                    or s.get("family") in fams)
        kept = [lo for lo in cur if not replaced(lo)]
        added = []
        for lo in base_loras or []:
            spec = dict(lora_spec(target, lo["name"]), tier="required")
            r, known = one("loras", spec, lo["name"])
            if known and not r:
                lost("loras", spec, lo["name"], "required")
            added.append(dict(lo, name=r["using"] if r else lo["name"]))
        out["loras"] = kept + added
        prev = out["resolved"].get("loras") or {}
        out["resolved"]["loras"] = {
            "want": prev.get("want") or [lo["name"] for lo in cur],
            "using": [lo["name"] for lo in out["loras"]],
            "how": "base" if accel_loras else prev.get("how", "exact"),
            "tier": "accelerator" if accel_loras else prev.get("tier", "required")}
    said = ", ".join(f"{k} {v}" for k, v in base.items()
                     if k not in ("loras", "lora") and not isinstance(v, (dict, list)))
    gone = [f for _, f in accel] + accel_loras
    out["notes"].append(
        f"accelerator not installed ({', '.join(model_stem(f) for f in gone)}): rendered "
        f"with the {pass_} base preset ({said}"
        + (", no LoRA" if base.get("loras") == [] else "") + "), which is slower")
    return out
