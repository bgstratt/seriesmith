"""
MiniMax H3 Ref2VA: the story IR compiled into the shotlist H3ShotListLoader
reads (shotlist/shotlist.json, shotlist_proxy.json).

Everything H3-specific about a build is here or in target.json beside it: the
17k+5 frame grid and the /32 size rule (template), reference slots, panels and
the plate as Picture 4 (recipe), the 3-voice clone limit, audio policy and
retention, the turbo-LoRA presets and their step-count check, and the Ref2VA
prompt (prompt.py). The core hands over the parsed story (core.ir) and the
series config; seeds still come from core.ir.stable_seed.

    compile_episode(target, story, series_cfg, pass_) -> (doc, report)
    compile_shot(target, shot_ir, series_cfg, preset, ctx) -> one entry
    compile_without(target, story, series_cfg, pass_, entry, missing) -> entry
    compile_panels(target, story, series_cfg, pass_, entry, mode) -> entry
    required_refs(target, shot_ir, series_cfg, ctx) -> [RefRequest]
    ref_slots(target, doc, shot) -> [{slot, kind, path, subject?}]

The compile works on the parser's dict shape (legacy_episode rebuilds it from
the IR), which is what the prompt writer was written against.

Stdlib only.
"""
from __future__ import annotations

import json
import re

from seriesmith import targets as TG
from seriesmith.core import framing, ir
from seriesmith.core.ir import stable_seed
from seriesmith.core.series_config import members, variant_of
from seriesmith.core.speech import RATE_CEILING, SPEECH_RATE, forced_rate, pacing, speech_seconds
from seriesmith.targets import held_audio as HA

from . import first_frame as FF
from .prompt import build_multishot_prompt, build_prompt

ID = "minimax_h3_ref2va"
TARGET = TG.load_target(ID, "video")
RECIPE = TARGET.recipe

# How a recorded-dialogue (dub) shot treats its audio slice. H3's retention
# markers: fully_copy makes the slice the shot's ENTIRE audio track (lips follow
# it, no foley is added); partially_copy copies the voice and lets H3 add the
# ambience and action sounds around it; reference only borrows timbre and
# timing (the old behaviour -- mouths drift into gibberish). clone and generate
# shots have no recording to copy, so they are always `reference` / none.
RETENTIONS = tuple(RECIPE["retention"]["values"])
RETENTION_DEFAULT = dict(RECIPE["retention"]["default"])
# The IR's neutral `preserve` -> H3's retention marker.
RETENTION_OF = dict(RECIPE["retention"]["from_preserve"])
SUBJECT_SLOTS = list(RECIPE["subject_slots"])
PLATE_SLOT = RECIPE["plate_slot"]
VOICE_SLOTS = list(RECIPE["voice_slots"])
GENERATE_MODES = ("generate", "generated", "generated_audio")
# a render's --panel-mode: (panels the prompt names, the one panel's view, or
# None to keep the shot's own); the loader keeps the same panels (shotplan.panels_for)
PANEL_VIEWS = {"face": "close", "body": "full"}     # the same, of a character's `views`
PANEL_MODES = {"full": (4, None), "pair": (2, None), "face": (1, "face"), "body": (1, "body")}


def slots(target) -> tuple[list[str], str, list[str]]:
    """A target's (subject slots, plate slot, voice slots). The H3 family's are
    eight subjects round <Picture 4> (1-3, then 5-9), so on Ref2VA a shot of three
    or fewer sends what it always did."""
    r = target.recipe
    return list(r["subject_slots"]), r["plate_slot"], list(r["voice_slots"])


# ---------------------------------------------------------------------------
# Story IR -> the episode dict the compile code reads
#
# This is the parser's original dict shape (core.story.parse_script), rebuilt
# from the IR so that compile only ever sees what the IR carries. Values the
# parser could not interpret (`unparsed`) go back in verbatim, so compile
# rejects them with the same message it always has.
# ---------------------------------------------------------------------------

def _put_overrides(d: dict, o: dict, unparsed: dict) -> None:
    for k in ("model", "lora"):
        if o.get(k):
            d[k] = o[k]
    if o.get("steps") is not None:
        d["steps"] = o["steps"]
    elif "steps" in unparsed:
        d["steps"] = unparsed["steps"]


def _put_choice(d: dict, node) -> None:
    """`profile:` and `target:`, when the script sets them."""
    for k in ("profile", "target"):
        if getattr(node, k, None):
            d[k] = getattr(node, k)


def legacy_sequence(sq: ir.Sequence) -> dict:
    seq = {"id": sq.id, "location_key": sq.location, "continuous": sq.continuous,
           "shots": []}
    _put_overrides(seq, sq.overrides, sq.unparsed)
    _put_choice(seq, sq)
    return seq


def legacy_shot(s: ir.Shot) -> dict:
    sh = {"id": s.id, "cast": list(s.cast), "props": list(s.props), "size": s.size,
          "dialogue": [{"who": d.speaker, "mode": "" if d.mode == "on" else d.mode,
                        "delivery": d.delivery, "line": d.line}
                       for d in s.dialogue],
          "action": s.action, "plate": s.plate}
    t = s.timing or {}
    if "audio_in" in t:
        sh["audio_in"], sh["audio_out"] = t["audio_in"], t["audio_out"]
    elif t.get("model"):
        sh["duration_model"] = {k: t[k] for k in ("min", "max") if k in t}
    elif t.get("auto"):
        sh["duration_auto"] = True
    elif "seconds" in t:
        sh["duration"] = t["seconds"]
    if s.pace:
        sh["pace"] = s.pace
    for k in ("camera", "sound", "music", "extras", "text"):
        if getattr(s, k):
            sh[k] = getattr(s, k)
    if s.audio:
        sh["policy"] = s.audio
    if s.preserve:
        sh["retention"] = RETENTION_OF[s.preserve]
    elif "preserve" in s.unparsed:
        sh["retention"] = s.unparsed["preserve"]
    if s.views:
        sh["views"] = dict(s.views)
    _put_overrides(sh, s.overrides, s.unparsed)
    _put_choice(sh, s)
    return sh


def legacy_shots(sq: ir.Sequence) -> list[dict]:
    """The sequence's shots, parser-shaped. A `continuous: latent` shot (its
    own line or its sequence's, docs/CONTINUOUS.md) carries `_latent`: the
    overlap the script gives it (its own, else its sequence's; None: the
    series config's, else the target's default). Every shot of a
    `continuous: multishot` group (docs/MULTISHOT.md) carries `_group`, its
    first shot's id."""
    out = []
    group_of = {s.id: g[0].id for g in sq.multishot_groups() for s in g}
    for s in sq.shots:
        sh = legacy_shot(s)
        if s.continues(sq) == "latent":
            sh["_latent"] = s.overlap if s.overlap is not None else sq.overlap
        if s.id in group_of:
            sh["_group"] = group_of[s.id]
        out.append(sh)
    return out


def legacy_episode(story: ir.Episode, only: set[str] | None = None) -> dict:
    """With `only`, a sequence with none of those shots comes without its shots
    (compile_legacy skips it): a retarget compiles one shot of hundreds."""
    ep = {"id": story.id, "title": story.title, "sequences": []}
    for sq in story.sequences:
        seq = legacy_sequence(sq)
        if only is None or any(s.id in only for s in sq.shots):
            seq["shots"] = legacy_shots(sq)
        ep["sequences"].append(seq)
    return ep


def hold_frames(target, series_cfg: dict, overlap: int | None) -> int:
    """The frames a `continuous: latent` shot holds of the previous take: its
    overlap (the script's, else the series config's `continuous.overlap`, else
    the target's `continuous.latent.overlap`), rounded up onto the frame grid
    (H3 holds 17j+5 frames: 22, 39, 56, ...)."""
    if overlap is None:
        overlap = (series_cfg.get("continuous") or {}).get("overlap")
    if overlap is None:
        overlap = ((target.spec.get("continuous") or {}).get("latent") or {}).get("overlap", 39)
    return target.template.snap(int(overlap))


# ---------------------------------------------------------------------------
# One episode's compile state
# ---------------------------------------------------------------------------

class Ctx:
    """What every shot of one pass shares: the preset, the audio policy, and
    what the compile collects (warnings, needed refs, blocked shots, totals).

    `absent` names references to compile WITHOUT (render anyway, see
    compile_shot): subject ids and/or "plate". `panel_mode` (full, pair,
    face, body) writes every shot for that many of each sheet's panels
    instead of the recipe's one (compile_panels)."""

    def __init__(self, target, ep_id: str, series_cfg: dict, pass_: str,
                 absent: set[str] | None = None, panel_mode: str | None = None):
        self.target, self.ep_id, self.series_cfg, self.pass_ = target, ep_id, series_cfg, pass_
        self.proxy = pass_ == "proxy"
        s = series_cfg["series"]
        self.fps = float(s.get("fps", 24))
        self.preset = target.preset(pass_, series_cfg)
        target.template.validate_size(self.preset.width, self.preset.height)
        self.book = series_cfg["subjects"]
        audio_cfg = series_cfg.get("audio", {})
        mode = TG.audio_mode(audio_cfg)
        track = audio_cfg.get("track", "")
        # The recorded dialogue still times the picture when the proxy lets H3
        # invent the voices, and assemble lays it under the cut to check sync.
        self.recording = track

        # The proxy may run a different audio mode. The animatic exists to judge
        # staging, framing and pacing, and waiting on voice samples to see any of
        # that is a bad trade — so `proxy.audio_mode: generate` lets H3 invent the
        # voices for the cheap pass while the final still clones from your samples.
        # Seeds, lengths and subjects are unaffected, so the passes stay comparable.
        if self.proxy:
            pm = series_cfg.get("proxy", {}).get("audio_mode")
            if pm:
                mode = pm
                if pm in GENERATE_MODES:
                    track = ""
        if mode == "source_track":
            speaking_policy = "dub_keep_foley"
        elif mode in GENERATE_MODES:
            # No reference of any kind: H3 speaks the written lines in a voice of
            # its own choosing, guided only by each character's `voice` line in the
            # prompt. Needs no recordings and no voice samples. Expect the voice to
            # drift between shots — fine for a pilot, not for a long series.
            speaking_policy = "generate"
        else:
            speaking_policy = "clone"
        self.speaking_policy = series_cfg.get("audio", {}).get("default_policy",
                                                               speaking_policy)
        self.warnings: list[str] = []
        self.needed: dict[str, dict] = {}
        self.blocked: dict[str, list[str]] = {}
        self.total_req = self.total_raw = 0
        self.image = TG.image_target(series_cfg)
        self.profiles = TG.series_profiles(series_cfg)
        self.absent = set(absent or ())
        if panel_mode is not None and panel_mode not in PANEL_MODES:
            raise ValueError(f"panel mode {panel_mode!r} is not one of {', '.join(PANEL_MODES)}")
        self.panel_mode = panel_mode
        self.subject_slots, self.plate_slot, self.voice_slots = slots(target)

    # -- refs --------------------------------------------------------------

    def need(self, path, kind, prompt, shot_id=None):
        if path:
            self.needed.setdefault(path, {"kind": kind, "prompt": prompt})
            if shot_id and shot_id not in self.blocked.setdefault(path, []):
                self.blocked[path].append(shot_id)

    def wording(self, req: TG.RefRequest) -> str:
        """A ref request's prompt: the image target words pictures; a voice
        sample is a note for whoever records it."""
        if req.shape == "voice":
            e = req.entry
            return TG.voice_prompt(e['name'], e.get('voice', 'as written in series.json'))
        return self.image.ref_prompt(req, self.series_cfg)

    def resolve_plate(self, key: str, where: str, shot_id: str | None = None) -> dict:
        """A location entry, validated, registered as a needed asset."""
        series_cfg = self.series_cfg
        if key not in series_cfg["locations"]:
            raise ValueError(
                f"{where}: location '{key}' is not in series.json "
                f"({', '.join(series_cfg['locations'])})")
        entry = series_cfg["locations"][key]
        if not entry.get("plate") and entry.get("description"):
            # a place described in words only (no picture yet): its shots say
            # it in words and <Picture 4> is grey (the loader's blank). The
            # place won't look the same from shot to shot; a plate fixes that
            return entry
        if not entry.get("plate"):
            raise ValueError(
                f"location '{key}': needs a `plate` path. The background "
                f"plate is <{self.plate_slot}> in every shot there.")
        req = plate_request(key, entry, self.plate_slot)
        self.need(req.path, req.kind, self.wording(req), shot_id)
        return entry

    def register_sequence(self, seq: dict) -> dict:
        """Validate and register the sequence's plate, then each shot's own
        angle (`plate:`), before any shot compiles. Returns the sequence's
        location entry."""
        seq_loc = self.resolve_plate(seq["location_key"], f"sequence {seq['id']}")
        # A sequence is a scene; a shot may name its own angle on that scene
        # with `plate:`. Cutting between angles of one room is the normal case,
        # so this lives on the shot rather than forcing a sequence break —
        # which would also re-seed every shot in it.
        for _sh in seq["shots"]:
            _loc = (self.resolve_plate(_sh["plate"], f"shot {_sh['id']}", _sh["id"])
                    if _sh.get("plate") else seq_loc)
            if not _loc.get("plate"):
                continue
            if _sh["id"] not in self.blocked.setdefault(_loc["plate"], []):
                self.blocked[_loc["plate"]].append(_sh["id"])
        return seq_loc

    def policy(self, shot: dict) -> str:
        return shot.get("policy") or (self.speaking_policy if shot["dialogue"] else "generate")


# ---------------------------------------------------------------------------
# ref requests: the SHAPE of each ref this target reads (the wording is the
# image target's)
# ---------------------------------------------------------------------------

def _refs(key: str) -> dict:
    return RECIPE["refs"][key]


def _hint(kind: str) -> str:
    return RECIPE["size_hints"].get(kind, "")


def plate_request(key: str, entry: dict, slot: str = PLATE_SLOT) -> TG.RefRequest:
    r = _refs("location")
    return TG.RefRequest(entry.get("plate") or "", r["kind"], r["shape"], location=key,
                         slot=slot, entry=entry, size_hint=_hint(r["kind"]))


def subject_request(sid: str, entry: dict, slot: str | None = None) -> TG.RefRequest:
    kind = entry.get("kind", "character")
    if kind == "character" and members(entry):
        # a group: one whole picture of all of them (krea2's group_prompt)
        r = _refs("character")
        label, views = "group picture", 1
    elif kind == "character":
        r = _refs("character")
        label, views = r["kind"], int(r.get("views", 1))
    else:
        r = _refs("object")
        label, views = r["kind"].format(kind=entry.get("kind", "prop")), 1
    return TG.RefRequest(entry.get("sheet") or "", label, r["shape"], subject=sid,
                         views=views, slot=slot, entry=entry, size_hint=_hint(label))


def view_wanted(sid: str, shot: dict, panel_mode: str | None = None) -> str:
    """Which of a character's pictures a shot asks for: a render's --panel-mode, the script's
    `view:`, else the framing's (framing.view)."""
    said = shot.get("views") or {}
    return (PANEL_VIEWS.get(panel_mode or "") or said.get(sid) or said.get("*")
            or framing.view(shot.get("size")))


def view_picture(entry: dict, want: str) -> dict | None:
    """{"path", "view"}: the one of a character's `views` sent for `want`, the nearest there
    is. None when their `sheet` is sent: no views, or a full length asked of a character whose
    strip has one and whose views don't."""
    views = entry.get("views") or {}
    if not views:
        return None
    strip = entry.get("sheet") and int(entry.get("sheet_panels") or 0) != 1
    if strip and want in ("full", *framing.TURNED) and not (views.get(want) or views.get("full")):
        return None
    v = next(v for v in framing.VIEW_ELSE[want] if views.get(v))
    return {"path": views[v], "view": v}


def shot_pictures(book: dict, subjects: list[str], shot: dict,
                  panel_mode: str | None = None) -> dict:
    """{subject id: view_picture} for the subjects a shot sends a view of."""
    out = {}
    for s in subjects:
        e = book[s]
        if panel_mode in ("pair", "full") and int(e.get("sheet_panels") or 0) != 1:
            continue                         # several panels of the strip, asked for by name
        picture = view_picture(e, view_wanted(s, shot, panel_mode))
        if picture:
            out[s] = picture
    return out


def picture_request(sid: str, entry: dict, picture: dict | None,
                    slot: str | None = None) -> TG.RefRequest:
    """The subject's request: their `sheet`'s, or the view the shot sends."""
    if picture:
        entry = {**entry, "sheet": picture["path"], "sheet_panels": 1}
    return subject_request(sid, entry, slot)


def voice_request(sid: str, entry: dict, slot: str | None = None) -> TG.RefRequest:
    r = _refs("voice")
    return TG.RefRequest(entry.get("voice_sample") or "", r["kind"], r["shape"], subject=sid,
                         slot=slot, entry=entry, size_hint=_hint(r["kind"]))


# ---------------------------------------------------------------------------
# Compile
# ---------------------------------------------------------------------------

def _subjects(shot: dict) -> list[str]:
    # Characters first, then props/vehicles, in the subject slots; the slot
    # after them is always the location plate.
    return shot["cast"] + [p for p in shot["props"] if p not in shot["cast"]]


def _voices(shot: dict) -> list[str]:
    # Speakers can be off screen, so the voice sample a `clone` shot
    # needs is not necessarily one of the visible subjects.
    voices: list[str] = []
    for d in shot["dialogue"]:
        if d["who"] not in voices:
            voices.append(d["who"])
    return voices


def _compile_shot(ctx: Ctx, seq: dict, i: int, shot: dict, seq_loc: dict) -> dict:
    series_cfg, book, fps = ctx.series_cfg, ctx.book, ctx.fps
    template = ctx.target.template
    warnings, need = ctx.warnings, ctx.need
    loc = (series_cfg["locations"][shot["plate"]] if shot.get("plate") else seq_loc)
    subjects = _subjects(shot)
    # A shot may legitimately have no visible subjects: an establishing
    # plate with voiceover over it. The location plate then fills all
    # four slots and becomes <Subject 1>. Only an empty shot is an error.
    if not subjects and not shot["dialogue"] and not shot["action"]:
        raise ValueError(
            f"shot {shot['id']}: nothing in it. Add `who:`, `with:`, action "
            f"text, or dialogue.")
    n_slots = len(ctx.subject_slots)
    if len(subjects) > n_slots:
        over = len(subjects) - n_slots
        raise ValueError(
            f"shot {shot['id']}: {len(subjects)} subjects ({', '.join(subjects)}) but "
            f"{ctx.target.short} takes {n_slots} and the plate. Drop {over} from "
            f"`with:`, or describe {over} in the action text instead of referencing "
            f"{'them' if over > 1 else 'it'}.")
    if ctx.absent:
        # render anyway: a subject whose picture is missing is written in
        # words instead of taking a slot
        shot["_unreferenced"] = [s for s in subjects if s in ctx.absent]
        subjects = [s for s in subjects if s not in ctx.absent]
        shot["_no_plate"] = "plate" in ctx.absent
    if not loc.get("plate"):
        shot["_no_plate"] = True                       # a place described in words
    # someone (or something) with no picture at all, no `sheet`: written in
    # words from their design, taking no Picture slot
    words = [s for s in subjects if not book.get(s, {}).get("sheet")]
    if words:
        shot["_unreferenced"] = list(dict.fromkeys(list(shot.get("_unreferenced") or []) + words))
        subjects = [s for s in subjects if s not in words]
    shot["_subjects"] = subjects

    # duration
    pace = shot.get("pace") or series_cfg.get("speech", {}).get("pace", "normal")
    if pace not in SPEECH_RATE:
        raise ValueError(
            f"series.json speech.pace '{pace}' must be one of {sorted(SPEECH_RATE)}")
    need_sec = speech_seconds(shot["dialogue"], pace)

    if "audio_in" in shot:
        dur = shot["audio_out"] - shot["audio_in"]
        if not ctx.recording:
            raise ValueError(
                f"shot {shot['id']}: uses an `audio:` window but series.json has no "
                f"audio.track set.")
    elif shot.get("duration_model") is not None:
        # H3 can't predict a length: the estimate renders, and the build says so
        dur, _, note = TG.duration_estimate(ctx.target, {"model": True, **shot["duration_model"]},
                                            ctx.preset, need_sec if shot["dialogue"] else None)
        warnings.append(f"{shot['id']}: {note}")
    elif shot.get("duration_auto"):
        if not shot["dialogue"]:
            raise ValueError(
                f"shot {shot['id']}: `dur: auto` needs dialogue to measure. "
                f"Give a silent shot an explicit `dur:`.")
        dur = need_sec
    elif "duration" in shot:
        dur = shot["duration"]
    else:
        raise ValueError(
            f"shot {shot['id']}: needs `audio: 3.10-7.40`, `dur: 3.04`, or `dur: auto`")
    req = max(1, round(dur * fps))
    raw = template.snap(req)
    hold = 0
    if "_latent" in shot:
        # continuous: latent. The render is `hold` frames longer, the previous
        # take's last ones held at its head; they're trimmed off after
        # decoding and the take keeps the end of the render, so its tail is
        # its latent's (a shot after it holds that). The render is on the
        # grid, so the take is `raw`: up to 16 frames over what was asked.
        hold = hold_frames(ctx.target, series_cfg, shot["_latent"])
        asked = shot["_latent"] if shot["_latent"] is not None else \
            (series_cfg.get("continuous") or {}).get("overlap")
        if asked is not None and asked != hold:
            warnings.append(f"{shot['id']}: overlap {asked} holds {hold} frames "
                            f"({ctx.target.short} holds 17j+5: 22, 39, 56, 73, ...)")
        raw = template.snap(req + hold) - hold

    # Does the dialogue actually fit the window H3 will render?
    if shot["dialogue"]:
        held = raw / fps
        rate = forced_rate(shot["dialogue"], held)
        syl, gaps = pacing(shot["dialogue"])
        fits = template.snap(max(1, round(need_sec * fps))) / fps
        # what this window actually holds at a followable rate
        holds = max(0, int(SPEECH_RATE[pace] * max(0.0, held - gaps)))
        if rate > RATE_CEILING:
            warnings.append(
                f"{shot['id']}: CRAMMED — {syl} syllables in {held:.2f}s forces "
                f"{rate:.1f} syl/s (ceiling {RATE_CEILING}). This window holds about "
                f"{holds}. Either `dur: {fits:.2f}` (+{fits - held:.2f}s), cut "
                f"~{max(1, syl - holds)} syllables, or split the shot.")
        elif rate > SPEECH_RATE[pace] + 0.15:
            fix = (f"`dur: {fits:.2f}` gives it room"
                   if fits > held else "trim a few syllables")
            alt = ("" if pace == "fast"
                   else ", or add `pace: fast` if the rush is the joke")
            warnings.append(
                f"{shot['id']}: tight — {syl} syllables in {held:.2f}s forces "
                f"{rate:.1f} syl/s against a {pace} pace of {SPEECH_RATE[pace]}. "
                f"{fix}{alt}.")
    ctx.total_req += req
    ctx.total_raw += raw

    policy = ctx.policy(shot)
    voices = _voices(shot)
    for v in voices:
        if book[v].get("kind", "character") != "character":
            raise ValueError(
                f"shot {shot['id']}: '{v}' speaks but is not kind=character.")
    shot["_policy"] = policy
    shot["_audio_ref"] = policy != "generate"
    ret_req = (shot.get("retention") or "").strip().lower()
    if ret_req and ret_req not in RETENTIONS:
        raise ValueError(f"shot {shot['id']}: retention '{ret_req}' must be one of "
                         f"{', '.join(RETENTIONS)}")
    if policy in RETENTION_DEFAULT:
        retention = (ret_req or series_cfg.get("audio", {}).get("retention", "").lower()
                     or RETENTION_DEFAULT[policy])
        if retention not in RETENTIONS:
            raise ValueError(f"series.json audio.retention '{retention}' must be one of "
                             f"{', '.join(RETENTIONS)}")
        if "audio_in" not in shot:
            raise ValueError(
                f"shot {shot['id']}: policy {policy} needs an `audio: in-out` window "
                f"on the recorded track (`seriesmith align` writes these).")
        if retention == "fully_copy" and shot.get("sound") and policy == "dub_keep_foley":
            warnings.append(
                f"{shot['id']}: fully_copy makes the recording the whole soundtrack, so "
                f"H3 adds no foley and dub_keep_foley's foley bed will be near-empty. "
                f"Use `retention: partially_copy` to keep foley.")
    else:
        if ret_req and ret_req != "reference":
            raise ValueError(
                f"shot {shot['id']}: retention {ret_req} needs recorded dialogue "
                f"(policy dub or dub_keep_foley); a {policy} shot has nothing to copy.")
        retention = "reference" if shot["_audio_ref"] else ""
    if "audio" in ctx.absent and policy != "generate":
        # render anyway with a voice sample or the recording missing: no audio
        # reference at all, the written lines voiced from each `voice` line
        policy, retention = "generate", ""
        shot["_policy"], shot["_audio_ref"] = policy, False
    shot["_retention"] = retention

    # One panel, unless the render asks for more (compile_panels). A 2- or
    # 4-panel strip is a multi-figure image,
    # and H3 renders it as multiple people -- worst on wides. The face
    # panel carries identity where it matters; the three-quarter body
    # panel carries wardrobe and proportion everywhere else.
    recipe = ctx.target.recipe
    panels = int(recipe["panels"])
    panel_view = ("face" if (len(subjects) == 1
                  and book[subjects[0]].get("kind", "character") == "character"
                  and framing.in_sizes(shot["size"], recipe["face_sizes"])) else "body")
    if ctx.panel_mode:
        # a render that asks for more of the sheet (seriesmith render
        # --panel-mode): the prompt says what the loader sends
        panels, view = PANEL_MODES[ctx.panel_mode]
        panel_view = view or panel_view

    pictures = shot_pictures(book, subjects, shot, ctx.panel_mode)
    if panel_view == "face" and subjects[0] not in pictures \
            and view_wanted(subjects[0], shot, ctx.panel_mode) in ("full", *framing.TURNED):
        panel_view = "body"
    for s in subjects:
        want = view_wanted(s, shot, ctx.panel_mode)
        if book[s].get("kind", "character") == "character" and want in framing.TURNED \
                and (pictures.get(s) or {}).get("view") != want:
            warnings.append(f"{shot['id']}: `view: {want}`, and {s} has no {want} view in the series "
                            f"config's `views`: they are sent from the front")
    for s in subjects:
        r = picture_request(s, book[s], pictures.get(s))
        need(r.path, r.kind, ctx.wording(r), shot["id"])

    pad = raw - req
    if ("audio_in" not in shot and not shot.get("duration_auto")
            and shot.get("duration_model") is None and pad / raw > 0.15):
        warnings.append(
            f"{shot['id']}: dur {dur:.2f}s snaps up to {raw / fps:.2f}s, wasting "
            f"{pad} frames. Writing it as {raw / fps:.2f}s costs the same render.")

    # H3 accepts at most 3 standalone audio references, and clone mode
    # spends one per speaker.
    if policy == "clone" and len(voices) > len(ctx.voice_slots):
        raise ValueError(
            f"shot {shot['id']}: {len(voices)} speakers ({', '.join(voices)}) but "
            f"clone mode feeds one voice sample each and {ctx.target.short} takes at most "
            f"{len(ctx.voice_slots)}. Split the shot, or move a line to a neighbouring shot.")

    voice_refs = []
    if policy == "clone":
        for v in voices:
            e = book[v]
            r = voice_request(v, e)
            need(r.path, r.kind, ctx.wording(r), shot["id"])
            voice_refs.append({"subject": v, "sample": e.get("voice_sample", "")})

    layers = TG.render_layers(series_cfg, seq, shot, ctx.profiles)
    entry = {
        "id": shot["id"],
        "sequence": seq["id"],
        "subjects": subjects,
        "background": "" if shot.get("_no_plate") else loc["plate"],
        # a place in words: no plate to wait for, the loader's grey in its slot
        **({"text_place": True, "missing_refs": "blank"} if not loc.get("plate") else {}),
        "size": shot["size"],
        "panels": panels,
        "panel_view": panel_view,
        **({"pictures": pictures} if pictures else {}),
        **({"panel_mode": ctx.panel_mode} if ctx.panel_mode else {}),
        "length": raw,
        **({"hold": hold} if hold else {}),
        "seed": stable_seed(ctx.ep_id, seq["id"], shot["id"]),
        # the shot beats its profile beats the sequence beats its profile
        # beats the pass
        "steps": int(TG.layered(layers, "steps", ctx.preset.steps, present=True)),
        "audio_policy": policy,
        "audio_retention": retention,
        "voices": voices,
        "voice_subject": voices[0] if voices else "",
        "voice_refs": voice_refs,
        "prompt": build_prompt(shot, seq, series_cfg, panels, panel_view,
                               plate_slot=ctx.plate_slot,
                               view_of={s: p["view"] for s, p in pictures.items()}),
    }
    model = TG.layered(layers, "model")
    if model:
        entry["model"] = model
    lora = TG.layered_lora(layers)
    if lora:
        entry[lora[0]] = lora[1]
    profile = shot.get("profile") or seq.get("profile")
    if profile:
        entry["profile"] = profile
    if "audio_in" in shot:
        entry["audio_in"], entry["audio_out"] = shot["audio_in"], shot["audio_out"]
    else:
        entry["duration"] = round(dur, 3)
    if shot.get("duration_model") is not None:
        entry["length_estimated"] = True
    return entry


def _compile_group(ctx: Ctx, seq: dict, i: int, seq_loc: dict) -> dict:
    """One shotlist entry for the `continuous: multishot` group that starts at
    the sequence's shot `i` (docs/MULTISHOT.md): one generation of its shots
    end to end. Each shot compiles as itself first (its length, pacing,
    pictures and policy, and their checks), then they are joined: the group's
    subjects (each person once, the first picture named of them), the first
    shot's plate, its seed and render settings, one length on the grid, and
    the timed `[Shot N]` prompt. `multishot` lists the shots and the frame
    each starts on, for the cut and the take."""
    gid = seq["shots"][i]["id"]
    idx = [j for j, sh in enumerate(seq["shots"]) if sh.get("_group") == gid]
    shots = [seq["shots"][j] for j in idx]
    before_raw = ctx.total_raw
    entries = [_compile_shot(ctx, seq, j, seq["shots"][j], seq_loc) for j in idx]
    ids = f"{gid}-{shots[-1]['id']}"
    for sh, e in zip(shots, entries):
        if e["audio_policy"] != "generate":
            raise ValueError(f"shots {ids}: a multishot group generates its sound, and {sh['id']} "
                             f"is {e['audio_policy']}: dubbed and cloned voices are one shot "
                             f"at a time for now. Give it `policy: generate`, or break the "
                             f"group with `continuous: none`")
    fps, book = ctx.fps, ctx.book
    variants = variant_of(ctx.series_cfg)
    sent, sent_of, by_person = [], {}, {}
    for e in entries:
        for sid in e["subjects"]:
            who = variants.get(sid, sid)
            if who not in by_person:
                by_person[who] = sid
                sent.append(sid)
            sent_of[sid] = by_person[who]
    for sh in shots:                     # speakers named by their variant too
        for d in sh["dialogue"]:
            who = variants.get(d["who"], d["who"])
            if who in by_person:
                sent_of.setdefault(d["who"], by_person[who])
    if len(sent) > len(ctx.subject_slots):
        raise ValueError(f"shots {ids}: {len(sent)} subjects in one generation "
                         f"({', '.join(sent)}) and {ctx.target.short} takes "
                         f"{len(ctx.subject_slots)}")
    unref = list(dict.fromkeys(sent_of.get(u, u) for sh in shots
                               for u in (sh.get("_unreferenced") or [])))
    frames = [max(1, round((e["duration"] if "duration" in e else e["audio_out"] - e["audio_in"])
                           * fps)) for e in entries]
    hold = entries[0].get("hold", 0)
    want = sum(frames)
    raw = ctx.target.template.snap(want + hold) - hold
    frames[-1] += raw - want             # the grid's padding goes to the last shot
    starts, at = [], 0
    for f in frames:
        starts.append(at)
        at += f
    ctx.total_raw = before_raw + raw     # the group renders once, not shot by shot
    head = shots[0]
    group = {"_subjects": sent, "_unreferenced": unref, "_sent_of": sent_of,
             "_no_plate": bool(head.get("_no_plate")), "plate": head.get("plate")}
    # one picture of each for the whole generation: the widest any of its shots asks for
    pictures = {}
    for sid in sent:
        wants = {view_wanted(s, sh) for sh, e in zip(shots, entries) for s in e["subjects"]
                 if sent_of[s] == sid}
        want = (next(iter(wants)) if len(wants) == 1 else "full" if wants & set(framing.TURNED)
                else next((v for v in ("full", "medium", "close") if v in wants), "full"))
        picture = view_picture(book[sid], want)
        if picture:
            pictures[sid] = picture
    group["_views"] = {s: p["view"] for s, p in pictures.items()}
    entry = dict(entries[0])
    for k in ("audio_in", "audio_out", "voice_refs", "pictures"):
        entry.pop(k, None)
    voices = list(dict.fromkeys(sent_of.get(v, v) for e in entries for v in e["voices"]))
    entry.update({
        "subjects": sent,
        "panel_view": "body",
        **({"pictures": pictures} if pictures else {}),
        "length": raw,
        "voices": voices,
        "voice_subject": voices[0] if voices else "",
        "voice_refs": [],
        "duration": round(raw / fps, 3),
        "multishot": [{"id": sh["id"], "start": st, "frames": f, "size": sh["size"]}
                      for sh, st, f in zip(shots, starts, frames)],
        "prompt": build_multishot_prompt(group, shots, seq, ctx.series_cfg,
                                         int(ctx.target.recipe["panels"]),
                                         [(st + hold) / fps for st in starts],
                                         plate_slot=ctx.plate_slot),
    })
    if any(e.get("length_estimated") for e in entries):
        entry["length_estimated"] = True
    return entry


def _lora_list(loras: list[dict]) -> str:
    return ", ".join(f"{lo['name']}@{lo.get('strength', 1.0):g}" for lo in loras) or "none"


def compile_legacy(target, ep: dict, series_cfg: dict, pass_: str,
                   only: set[str] | None = None) -> tuple[dict, dict]:
    """The parser-shaped episode -> (shotlist doc, report). With `only`, just
    those shots (the rest of an episode that mixes targets is another
    target's); each keeps its place in its sequence, so it compiles exactly as
    in a full build."""
    ctx = Ctx(target, ep["id"], series_cfg, pass_)
    preset = ctx.preset
    width, height, steps, model, lora = (preset.width, preset.height, preset.steps,
                                         preset.model, preset.lora)
    shots_out = []
    for seq in ep["sequences"]:
        if only is not None:
            mine = [sh for sh in seq["shots"] if sh["id"] in only]
            if not mine:
                continue
            seq_loc = ctx.register_sequence(dict(seq, shots=mine))
        else:
            seq_loc = ctx.register_sequence(seq)
        for i, shot in enumerate(seq["shots"]):
            if only is not None and shot["id"] not in only:
                continue
            if shot.get("_group"):
                # a multishot group compiles once, at its first shot
                if shot["_group"] == shot["id"]:
                    shots_out.append(_compile_group(ctx, seq, i, seq_loc))
                continue
            shots_out.append(_compile_shot(ctx, seq, i, shot, seq_loc))

    book, warnings = ctx.book, ctx.warnings
    doc = {
        # assemble names the review cut from these
        "episode": ep["id"],
        "title": ep.get("title", ""),
        # whose shotlist this is: a shotlist without one is the default
        # target's (jobs.shotlist_target), so only another target says
        **({"target": target.id} if target.id != TG.DEFAULT_VIDEO_TARGET else {}),
        "prompt_prefix": "",
        "defaults": {
            "width": width, "height": height, "steps": steps,
            "model": model, "lora": lora, "sheet_panels": int(target.recipe["sheet_panels"]),
            # the pictures before the plate when it isn't <Picture 4>
            # (comfy_nodes/shotplan.py: a target of the user's own)
            **({"subject_slots": len(ctx.subject_slots)} if ctx.plate_slot != "Picture 4" else {}),
            # How big H3 encodes each reference: `match` puts it on the render's
            # own latent grid, `max` scales it toward 2048 on the short side.
            # It is a per-pass cost, measured 2026-09-22: at 1344x768 the two
            # are the same (~1,325 tokens a reference, the cap binds), but at
            # 864x480 `max` costs ~1,825 against `match`'s ~522 — the video
            # shrinks with the pass and `max` does not. So the proxy says
            # `match` and the final says `max` (presets), and neither depends
            # on what a saved canvas happens to hold.
            "ref_image_size": preset.extra.get("ref_image_size", "max"),
            # the subjects' pictures at a short side of the show's own (a number there)
            **({"ref_image_short": preset.extra["ref_image_short"]}
               if preset.extra.get("ref_image_short") else {}),
            "audio_policy": "generate", "master_track": ctx.recording,
        },
        "subjects": {
            s: {"kind": e.get("kind", "character"),
                "sheet": e.get("sheet", ""),
                "voice_sample": e.get("voice_sample", ""),
                # a supplied single picture (`sheet_panels: 1`): the loader
                # sends it whole instead of cutting a panel out of a strip
                **({"sheet_panels": int(e["sheet_panels"])} if e.get("sheet_panels") else {}),
                **({"views": dict(e["views"])} if e.get("views") else {})}
            for s, e in book.items()
        },
        "shots": shots_out,
    }

    for _o in sorted({f"{sh['id']} overrides {k}: {sh[k]}"
                      for sh in shots_out for k in ("model", "lora") if k in sh}
                     | {f"{sh['id']} overrides loras: {_lora_list(sh['loras'])}"
                        for sh in shots_out if "loras" in sh}
                     | {f"{sh['id']} overrides steps: {sh['steps']}"
                        for sh in shots_out if sh["steps"] != steps}):
        warnings.append(_o)

    # A distilled turbo LoRA is trained for one step count.
    m = re.search(r"(\d+)step", lora or "")
    if m and int(m.group(1)) != steps:
        warnings.append(f"{'proxy' if ctx.proxy else 'series'}.steps is {steps} but the LoRA "
                        f"{lora} is distilled for {m.group(1)} steps — set steps: {m.group(1)} "
                        f"or pick a matching lora")

    fps = ctx.fps
    report = {
        "episode": ep["id"], "title": ep["title"],
        "mode": "proxy" if ctx.proxy else "final",
        "resolution": f"{width}x{height}", "steps": steps,
        "model": model, "lora": lora, "fps": fps,
        "shots": len(shots_out),
        "sequences": (len(ep["sequences"]) if only is None else
                      len({sh["sequence"] for sh in shots_out})),
        "target_s": ctx.total_req / fps, "delivered_s": ctx.total_raw / fps,
        "pad_frames": ctx.total_raw - ctx.total_req,
        "policies": {p: sum(1 for s in shots_out if s["audio_policy"] == p)
                     for p in sorted({s["audio_policy"] for s in shots_out})},
        "needed": ctx.needed, "blocked_shots": ctx.blocked, "warnings": warnings,
        "target": target.id, "size_hints": dict(target.recipe["size_hints"]),
    }
    return doc, report


def compile_episode(target, story: ir.Episode, series_cfg: dict,
                    pass_: str, only: set[str] | None = None) -> tuple[dict, dict]:
    doc, report = compile_legacy(target, legacy_episode(story, only), series_cfg, pass_, only)
    # a target that reads a first frame when a shot asks (first_frame.py)
    if target.recipe.get("keyframes_when_asked"):
        FF.with_keyframes(target, story, doc)
    return doc, report


def _find(story: ir.Episode, shot_id: str) -> tuple[ir.Sequence, int]:
    for sq in story.sequences:
        for i, s in enumerate(sq.shots):
            if s.id == shot_id:
                return sq, i
    raise KeyError(f"{shot_id} is not in episode {story.id}")


def compile_shot(target, shot_ir: ir.Shot, series_cfg: dict, preset, ctx=None) -> dict:
    """One shot's shotlist entry, as compile_episode would build it.

    `preset` is the pass ("final" / "proxy"; a Preset's name is used).
    `ctx` is {"episode": ir.Episode (required: the shot's sequence and place
    in it matter), "absent": [subject ids and/or "plate"], "panel_mode": a
    PANEL_MODES name}. Warnings and refs
    are collected on a fresh context and dropped."""
    ctx = dict(ctx or {})
    story = ctx.get("episode")
    if story is None:
        raise ValueError("compile_shot needs ctx['episode'], the shot's ir.Episode")
    pass_ = preset if isinstance(preset, str) else preset.name
    sq, i = _find(story, shot_ir.id)
    c = Ctx(target, story.id, series_cfg, pass_, ctx.get("absent"), ctx.get("panel_mode"))
    seq = legacy_sequence(sq)
    seq["shots"] = legacy_shots(sq)
    seq_loc = c.register_sequence(seq)
    entry = _compile_shot(c, seq, i, seq["shots"][i], seq_loc)
    if target.recipe.get("keyframes_when_asked"):
        FF.keyframe_entry(target, shot_ir, sq, entry)
    return entry


def compile_without(target, story: ir.Episode, series_cfg: dict, pass_: str,
                    entry: dict, missing: list[dict]) -> dict:
    """`entry` (a built shot) compiled again as if the `missing` refs (jobs
    ref_slots dicts) didn't exist, for rendering anyway: a missing subject
    drops out of the Picture slots and is described in words, a missing plate
    leaves <Picture 4> unmentioned (the loader still feeds grey there), and a
    missing voice sample or recording makes the shot `generate`.

    Raises ValueError when the story or series config no longer builds this
    exact entry (the build is out of date), so the caller can fall back to
    grey stand-ins rather than render a shot the build doesn't describe."""
    shot_ir = _current_ir(target, story, series_cfg, pass_, entry)
    pm = entry.get("panel_mode")
    subject_slots, plate_slot, _ = slots(target)
    by_slot = dict(zip(subject_slots, entry.get("subjects") or []))
    absent = set()
    for r in missing:
        if r.get("kind") == "audio":
            absent.add("audio")
        elif r.get("slot") == plate_slot:
            absent.add("plate")
        elif r.get("slot") in by_slot:
            absent.add(by_slot[r["slot"]])
    return compile_shot(target, shot_ir, series_cfg, pass_,
                        {"episode": story, "absent": absent, "panel_mode": pm})


def _current_ir(target, story: ir.Episode, series_cfg: dict, pass_: str, entry: dict) -> ir.Shot:
    """The shot's IR, when the story and series config still build exactly
    `entry` (its own panel mode kept); ValueError when the build is out of date."""
    shot_ir = next((s for s in story.shots() if s.id == entry["id"]), None)
    if shot_ir is None:
        raise ValueError(f"{entry['id']} is not in shots.json")
    ctx = {"episode": story, "panel_mode": entry.get("panel_mode")}
    if compile_shot(target, shot_ir, series_cfg, pass_, ctx) != entry:
        raise ValueError(f"{entry['id']}: the build is out of date (rebuild the episode)")
    return shot_ir


def compile_panels(target, story: ir.Episode, series_cfg: dict, pass_: str,
                   entry: dict, mode: str) -> dict:
    """`entry` (a built shot) compiled again for `mode` of each character's
    sheet (seriesmith render --panel-mode): `panels`, `panel_view` and the
    subject_definitions' picture clause say what the loader will send, where
    the loader's panel_mode alone sent four panels under a prompt that called
    each one "a single reference image". The entry records `panel_mode`.
    ValueError when the build is out of date, or for a multishot group (its
    prompt is written for the recipe's panels)."""
    if entry.get("multishot"):
        raise ValueError(f"{entry['id']} is a multishot group: its prompt is written for "
                         f"the recipe's panels")
    shot_ir = _current_ir(target, story, series_cfg, pass_, entry)
    return compile_shot(target, shot_ir, series_cfg, pass_,
                        {"episode": story, "panel_mode": mode})


def required_refs(target, shot_ir: ir.Shot, series_cfg: dict, ctx=None) -> list[TG.RefRequest]:
    """The refs a shot reads, in slot order: subjects, the plate, then voice
    samples when the shot clones. `ctx` may give {"pass": "proxy"} (the proxy
    can run another audio mode) and {"sequence": ir.Sequence}."""
    ctx = dict(ctx or {})
    c = Ctx(target, "", series_cfg, ctx.get("pass", "final"))
    shot = legacy_shot(shot_ir)
    book = series_cfg["subjects"]
    subject_slots, plate_slot, voice_slots = slots(target)
    pictures = shot_pictures(book, [s for s in _subjects(shot) if s in book], shot)
    out = [picture_request(s, book[s], pictures.get(s), slot)
           for s, slot in zip(_subjects(shot), subject_slots)]
    key = shot_ir.plate or (ctx["sequence"].location if ctx.get("sequence") else "")
    if key in series_cfg["locations"] and series_cfg["locations"][key].get("plate"):
        out.append(plate_request(key, series_cfg["locations"][key], plate_slot))
    if c.policy(shot) == "clone":
        out += [voice_request(v, book[v], slot)
                for v, slot in zip(_voices(shot), voice_slots)]
    return out


# a dub of a file (a take's sound, a dub track: jobs.apply_sound): the shot's own
# recording (`audio_file`), which the Shot Loader reads whole
DUB_BY_FILE = True


def ref_slots(target, doc: dict, shot: dict) -> list[dict]:
    """Every reference the loader will read for `shot`: {slot, kind ("image" |
    "audio"), path, subject?}. Paths as the shotlist writes them (relative to
    the episode unless absolute); an empty path means the series config names none."""
    book = doc.get("subjects", {})
    subject_slots, plate_slot, voice_slots = slots(target)
    out = []
    pictures = shot.get("pictures") or {}
    for slot, sid in zip(subject_slots, shot.get("subjects") or []):
        out.append({"slot": slot, "kind": "image", "subject": sid,
                    "path": (pictures.get(sid) or book.get(sid, {})).get(
                        "path" if sid in pictures else "sheet", "")})
    if not shot.get("text_place"):
        out.append({"slot": plate_slot, "kind": "image", "path": shot.get("background", "")})
    policy = shot.get("audio_policy", "")
    if policy == "clone":
        for slot, r in zip(voice_slots, shot.get("voice_refs") or []):
            out.append({"slot": slot, "kind": "audio",
                        "subject": r.get("subject", ""), "path": r.get("sample", "")})
    elif policy in ("dub", "dub_keep_foley"):
        out.append({"slot": voice_slots[0], "kind": "audio",
                    "path": HA.dub_recording(doc, shot)})
    return out + FF.keyframe_slots(shot)


# the Shot Loader's picture outputs (comfy_nodes/shot.py): subjects 1-8, the plate
SUBJECT_OUTPUTS = (2, 3, 4, 17, 18, 19, 20, 21)
PLATE_OUTPUT = 5


def wire_pictures(g: dict) -> None:
    """Every picture socket from the loader, in the order the prompt numbers them.
    A workflow saved in ComfyUI wins over the repo's and may be older than it: one
    with four sockets dropped subjects 4-8 while the prompt still named them. A
    shotlist saying `defaults.subject_slots` (FastH3 Omni's before 2026-11-05) has
    that many pictures before the plate."""
    # (a job's graph has the binding's name for it until jobs.make_portable)
    loaders = [k for k, v in g.items()
               if v["class_type"] in ("H3ShotListLoader", "SeriesmithShotLoader")]
    refs = [k for k, v in g.items() if v["class_type"] == "MiniMaxH3ReferenceToVideo"]
    if len(loaders) != 1 or len(refs) != 1:
        return
    try:
        doc = json.loads(g[loaders[0]]["inputs"].get("shotlist") or "{}")
    except (TypeError, ValueError):
        doc = {}
    before = int((doc.get("defaults") or {}).get("subject_slots") or 3)
    outs = [*SUBJECT_OUTPUTS[:before], PLATE_OUTPUT, *SUBJECT_OUTPUTS[before:]]
    for i, out in enumerate(outs):
        g[refs[0]]["inputs"][f"ref_images.ref_image_{i}"] = [loaders[0], out]


def patch_graph(target, g: dict, job, inputs: dict) -> None:
    """The pictures' sockets (wire_pictures); a first frame, when the shot has one
    (first_frame.patch_first)."""
    wire_pictures(g)
    FF.patch_first(g, inputs)
