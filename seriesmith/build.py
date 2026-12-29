"""
seriesmith build — script.md + series.json  ->  shots.json (story IR) + shotlist.json

You write a screenplay-flavoured script and the series config (series.json);
this produces each target's shotlist, a list of any reference assets you still
need to make, and a timing report.

    seriesmith build series.json script.md -o <project_root>
    seriesmith build series.json script.md -o <project_root> --proxy
    seriesmith check series.json script.md

It runs in three steps: parse the script into the model-free story IR
(seriesmith.core.story, written to shotlist/shots.json), pick each shot's video target
(targets.episode_targets: the series config's `series.target`, then every
`target:` and `profile:` the script names), and compile each target's shots
with it (`target.compile_episode`). The series target's shots go to
shotlist.json (always written); another target's to shotlist.<target>.json
(`_proxy` likewise), and refs_todo merges what they all need. Everything
model-specific -- the frame grid, reference slots, the prompt format, audio
policy, presets -- is the target's (targets/video/<id>/). This file only
parses, reports and writes.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from typing import Callable

from seriesmith import targets as TG
from seriesmith.core import extras as extras_mod, framing, ir, wording  # noqa: F401
from seriesmith.core.series_config import (character_ids, load_series_config, profile_styles,
                                           series_info, subject_ids, variant_of)
# Model-neutral pieces, re-exported under their old names: the aligner and
# others import them from here.
from seriesmith.core.ir import stable_seed  # noqa: F401
from seriesmith.core.speech import (GAP_SAME, GAP_SPEAKER, HEAD_AIR, RATE_CEILING,  # noqa: F401
                                    SPEECH_RATE, TAIL_AIR, forced_rate, pacing,
                                    speech_seconds, syllables)
from seriesmith.core.story import (META_KEYS, OS_TOKENS, SIZES, VO_TOKENS,  # noqa: F401
                                   ScriptError, parse_script, parse_story,
                                   split_parenthetical)

# ---------------------------------------------------------------------------
# Compatibility: the H3 names h3pipe's build used to define, now the default
# video target's. The aligner snaps with snap_up and the tests read RETENTIONS
# and legacy_episode; new code should go through a Target instead.
# ---------------------------------------------------------------------------

from seriesmith.targets.video.minimax_h3_ref2va import compile as _h3  # noqa: E402
from seriesmith.core import fileio as F
from seriesmith.core import recipes as RC

# Checks for the series config's stage recipes, by block name ("upscale",
# "post"): each takes the block's `master` and returns warnings. In core, so the
# script-writing skill's copy of the build checks them as `seriesmith check` does.
RECIPE_CHECKS: dict[str, Callable[[object], list[str]]] = {
    "upscale": RC.check_upscale, "post": RC.check_post}

DEFAULT_TARGET = TG.load_target(TG.DEFAULT_VIDEO_TARGET, "video")
snap_up = DEFAULT_TARGET.template.snap
GRID_STEP, GRID_BASE, GRID_MAX = (DEFAULT_TARGET.template.step, DEFAULT_TARGET.template.base,
                                  DEFAULT_TARGET.template.max)
RETENTIONS = _h3.RETENTIONS
RETENTION_DEFAULT = _h3.RETENTION_DEFAULT
RETENTION_OF = _h3.RETENTION_OF
legacy_episode = _h3.legacy_episode
build_prompt = _h3.build_prompt
FINAL_MODEL = DEFAULT_TARGET.presets["final"].model
FINAL_LORA = DEFAULT_TARGET.presets["final"].lora
FINAL_STEPS = DEFAULT_TARGET.presets["final"].steps
PROXY_LORA = DEFAULT_TARGET.presets["proxy"].lora
PROXY_STEPS = DEFAULT_TARGET.presets["proxy"].steps
SIZE_HINT = dict(_h3.RECIPE["size_hints"])


def compile_episode(ep: dict, series_cfg: dict, proxy: bool) -> tuple[dict, dict]:
    """The parser-shaped episode compiled for the default target (the old
    signature; build itself compiles the IR through the episode's target)."""
    return _h3.compile_legacy(DEFAULT_TARGET, ep, series_cfg, "proxy" if proxy else "final")


def compile_groups(story: ir.Episode, series_cfg: dict, pass_: str,
                   groups=None) -> list[tuple[TG.Target, dict, dict]]:
    """[(target, shotlist doc, report)] for one pass: each target the episode
    uses compiles its own shots (TG.episode_targets), the series target first.
    What a build writes and what --check reports (and the editor's check).

    Story warnings -- the ones that are about the script rather than any
    model -- are added to the first report, which is the one `--check` prints
    and the editor reads (source.check_text)."""
    groups = TG.episode_targets(story, series_cfg) if groups is None else groups
    check_story(story, series_cfg)
    multishot = TG.multishot_check(story, series_cfg)     # raises for a group no target renders
    built = [(t, *t.compile_episode(story, series_cfg, pass_, only=ids)) for t, ids in groups]
    for _, doc, _ in built:
        with_dub_track(doc, series_cfg)
    if built:
        built[0][2]["warnings"] = (list(built[0][2].get("warnings") or [])
                                   + story_warnings(story, series_cfg) + multishot)
    return built


def with_dub_track(doc: dict, series_cfg: dict) -> None:
    """`audio.dub_from: "vocals"`: the shotlist's `defaults.dub_track`, the recording's vocal
    stem (vocals.py: `<recording>.vocals.wav`), which every dub shot's window is then cut
    from (held_audio.dub_recording); `master_track` stays the recording, the episode's
    sound. Nothing is added otherwise, so a shotlist is what it was."""
    if (series_cfg.get("audio") or {}).get("dub_from") != "vocals":
        return
    d = doc.get("defaults")
    if isinstance(d, dict) and d.get("master_track"):
        d["dub_track"] = d["master_track"] + ".vocals.wav"


def check_story(story: ir.Episode, series_cfg: dict) -> None:
    """ValueError for what the script asks of the series config and doesn't get.

    A subject with no `design` is legal -- a character who is only ever a voice
    needs none -- but putting one on screen leaves every prompt writer with
    nothing to say about them, so it is caught here by name rather than deep in
    one as a KeyError."""
    book = series_cfg.get("subjects") or {}
    for sq in story.sequences:
        for sh in sq.shots:
            for sid in list(sh.cast) + list(sh.props):
                e = book.get(sid) or {}
                if not str(e.get("design") or "").strip():
                    raise ValueError(
                        f"shot {sh.id}: '{sid}' is on screen but has no `design` in "
                        f"series.json, so nothing can describe them. Give them one, or "
                        f"keep them off screen: a voice-only character speaks with "
                        f"(V.O.) or (O.S.) and never appears in `who:` or `with:`.")


def story_warnings(story: ir.Episode, series_cfg: dict | None = None) -> list[str]:
    """What the script says that no target can fix.

    One plate is one picture. Two people who each get their own shot in a
    sequence, both built on the same plate, are drawn against the same
    background from the same view: the cut then reads as one camera with
    people appearing and disappearing in it, rather than as a reverse angle.
    Nothing in a prompt undoes that, because the plate is a picture and the
    prompt is words -- it wants an angle per speaker in the series config
    (docs/AUTHORING.md, "A location is one angle, not one place")."""
    # a wardrobe variant is the same person: Dana in a towel and Dana in an
    # afghan taking turns on one plate is one character changing clothes, not
    # two people talking
    variants = variant_of(series_cfg or {})
    book = (series_cfg or {}).get("subjects") or {}

    def person(sid: str) -> str:
        return variants.get(sid, sid)

    def name(sid: str) -> str:
        return (book.get(sid) or {}).get("name", sid)

    out = []
    for sq in story.sequences:
        by_plate: dict[str, list[str]] = {}
        for sh in sq.shots:
            if len(sh.cast) == 1:
                by_plate.setdefault(sh.plate or sq.location, []).append(person(sh.cast[0]))
        for plate, cast in by_plate.items():
            who = sorted(set(cast))
            if len(who) < 2:
                continue
            names = [name(w) for w in who]
            listed = (" and ".join(names) if len(names) == 2
                      else ", ".join(names[:-1]) + " and " + names[-1])
            out.append(
                f"sequence {sq.id}: {listed} each get their own shot on the same plate "
                f"({plate}), so they are drawn against one background from one view and "
                f"the cut reads as a single camera rather than a reverse angle. Give the "
                f"location an angle per speaker and name it with `plate:`.")
    out += jump_cuts(story, person, name)
    out += appearing_cuts(story, person, name)
    out += same_action(story)
    out += recurring_extras(story)
    out += uncropped_warnings(story, series_cfg or {})
    out += undescribed_warnings(story, series_cfg or {})
    out += no_eyeline(story, person)
    out += wording_warnings(story, series_cfg or {}, person)
    # the old forms of `continuous:` (docs/CONTINUOUS.md), read as the new ones
    for sq in story.sequences:
        out += list(getattr(sq, "legacy", None) or [])
        for sh in sq.shots:
            out += list(getattr(sh, "legacy", None) or [])
    mode = ((series_cfg or {}).get("upscale") or {}).get("save_latents")
    if mode is not None and mode not in ("final", "always", "never"):
        out.append(f"series.json upscale.save_latents is {mode!r}: it takes \"final\" (the "
                   f"default), \"always\" or \"never\", so renders use \"final\".")
    for block, check in RECIPE_CHECKS.items():
        if "master" in ((series_cfg or {}).get(block) or {}):
            out += check(series_cfg[block]["master"])
    out += look_light_sources(series_cfg or {})
    return out


# Things that give off light. A look that names them asks every shot to show
# them: a close-up widens its frame to fit the candles in, or invents them
# behind a face (2026-10-25, H3 Omni on one seed: "practical light from the
# windows and candles" kept an extreme close-up a close-up until it went).
LIGHT_SOURCES = re.compile(
    r"\b(windows?|candles?|candlelight|candlesticks?|candelabras?|chandeliers?|lamps?|"
    r"lamplight|lanterns?|sconces?|fireplaces?|firelight|torch(?:es)?|torchlight|"
    r"streetlights?|street lamps?|neon signs?|light ?bulbs?|bulbs?)\b", re.I)


def look_light_sources(series_cfg: dict) -> list[str]:
    """A look (the series' `style.look`, or a profile's `look`) that names
    the things the light comes from: the look opens every shot's prompt it
    covers, so they turn up in every one of them. The light's quality belongs
    in the look; its sources in each location's description (docs/AUTHORING.md,
    "Writing the `look` line")."""
    looks = [("style.look", ((series_cfg.get("style") or {}).get("look") or ""))]
    looks += [(f"profile '{pid}' look", (p or {}).get("look") or "")
              for pid, p in (series_cfg.get("profiles") or {}).items() if isinstance(p, dict)]
    out = []
    for where, look in looks:
        found = sorted({m.group(0).lower() for m in LIGHT_SOURCES.finditer(look)})
        if found:
            out.append(
                f"series.json {where} names light sources ({', '.join(found)}): the look opens "
                f"every shot's prompt, so each one is asked to show them, and a close-up widens "
                f"to fit them in or invents them behind a face. Say the light's quality in the "
                f"look (\"low-key practical light, pools of light and deep soft shadow\") and "
                f"where it comes from in each location's description.")
    return out


def jump_cuts(story: ir.Episode, person, name) -> list[str]:
    """Consecutive shots of a sequence that would cut as a jump cut: the same
    people, on the same plate, at sizes less than two steps apart. Each shot is
    generated on its own, so the second re-poses everyone in place rather than
    continuing the first, and the cut reads as people jerking or appearing.
    A continuous sequence chains its shots on purpose, and a shot opening on
    the previous one's last frame (`first: continuity`) continues it, so
    neither is a jump cut. A cut inside a `continuous: multishot` group still
    is one: the model draws it, as the script asks. A warning, not an error:
    the action may still carry the cut (a cut on movement), which the script
    fields can't show (docs/AUTHORING.md, "Cutting within a location")."""
    out = []
    for sq in story.sequences:
        if sq.continuous in ir.CHAINS:
            continue
        for a, b in zip(sq.shots, sq.shots[1:]):
            # continuing the shot before is no cut at all: `continuous: first | latent`
            # (or the old `first: continuity`)
            if (b.continues(sq) in ir.CHAINS
                    or (b.keyframe("first", sq) or "").strip().lower() == "continuity"):
                continue
            who_a = {person(s) for s in a.cast}
            if not who_a or who_a != {person(s) for s in b.cast}:
                continue
            plate = a.plate or sq.location
            if plate != (b.plate or sq.location):
                continue
            apart = framing.steps_apart(a.size, b.size)
            if apart is None or apart >= 2:
                continue
            names = sorted(name(w) for w in who_a)
            listed = (names[0] if len(names) == 1 else
                      " and ".join(names) if len(names) == 2 else
                      ", ".join(names[:-1]) + " and " + names[-1])
            sizes = (f"two {framing.term(a.size)}s" if apart == 0 else
                     f"a {framing.term(a.size)} and a {framing.term(b.size)}")
            out.append(
                f"sequence {sq.id}: {a.id} -> {b.id} cuts between {sizes} of {listed} on the "
                f"same plate ({plate}): a jump cut, everyone re-posed in place. Change the size "
                f"by two or more steps, give {b.id} another `plate:`, or put a cutaway between "
                f"them (docs/AUTHORING.md, \"Cutting within a location\").")
    return out


# an action that brings someone into the frame: a person who walks in is no jump cut, one
# who is simply there is ("Barnaby shuffles in from the left" against "Fanny stands at the
# anvil")
COMES_IN = re.compile(
    r"\b(up behind|up beside|over to)\b"
    r"|\bfrom (the )?(left|right|behind|off)\b|\benters?\b|\binto (the )?(frame|shot|view)\b"
    r"|\b(walks?|steps?|shuffles?|runs?|hurries|bursts?|comes?|trots?|marches|strides?|"
    r"wanders?|stumbles?|tumbles?|scurries|scrambles?|creeps?|slips?|dashes|races?|rushes|"
    r"skids?|crawls?|charges?|swoops?|climbs?|arrives?|appears?|rides?|drives?|pops?)\b"
    r"[^.]{0,30}\b(in|into|onto|up|over|through|past|across|down|out of)\b", re.I)


# an action that takes someone out of the frame (eyelines, "off to frame left", don't count)
GOES_OUT = re.compile(
    r"\bout of (the )?(frame|shot|view|sight)\b|\bexits?\b|\bleaves?\b|\boff ?screen\b"
    r"|\b(walks?|steps?|shuffles?|runs?|hurries|bursts?|trots?|marches|strides?|wanders?|"
    r"stumbles?|tumbles?|scurries|scrambles?|creeps?|slips?|dashes|races?|rushes|skids?|"
    r"crawls?|charges?|swoops?|climbs?|rides?|drives?|flies|fly|flew|disappears?|vanish(es)?|"
    r"backs?|ducks?|dives?|jumps?|hops?|gallops?|pulls?|sweeps?)\b[^.]{0,30}\b(off|out|away)\b"
    r"(?! to frame)", re.I)


def appearing_cuts(story: ir.Episode, person, name) -> list[str]:
    """Consecutive shots on the same plate at sizes less than two steps apart where the
    people change: someone appears without coming into frame in that shot, or disappears
    without going out of frame in the shot before (the rule: on one plate, nobody pops in or
    out). jump_cuts covers the same people; this is the rest. An insert either side (an
    extreme close-up, or a close shot of a prop with nobody in it) is a cutaway, the fix for
    a jump, and two singles are the same-plate singles warning's: neither is said. One of these opened One Horse Open Sleigh: the empty den, then Barnaby in it from
    the same view (2026-11-15). A warning: the check reads the action's words, not the
    picture (docs/AUTHORING.md, "Cutting within a location")."""
    out = []
    for sq in story.sequences:
        if sq.continuous in ir.CHAINS:
            continue
        for a, b in zip(sq.shots, sq.shots[1:]):
            if (b.continues(sq) in ir.CHAINS
                    or (b.keyframe("first", sq) or "").strip().lower() == "continuity"):
                continue
            who_a, who_b = {person(s) for s in a.cast}, {person(s) for s in b.cast}
            if who_a == who_b:
                continue
            if len(who_a) == 1 and len(who_b) == 1:
                continue                    # two singles: the same-plate singles warning's
            plate = a.plate or sq.location
            if plate != (b.plate or sq.location):
                continue
            apart = framing.steps_apart(a.size, b.size)
            if apart is None or apart >= 2 or "ecu" in (framing.canonical(a.size),
                                                       framing.canonical(b.size)):
                continue
            # an insert of a thing (nobody in it, a prop close): what the other shot looks at
            if any(not s.cast and s.props and framing.canonical(s.size) in ("ecu", "cu", "mcu")
                   for s in (a, b)):
                continue
            came, went = sorted(who_b - who_a), sorted(who_a - who_b)
            # each change shown: who appears comes in, in the shot they appear in; who
            # disappears goes out, in the shot before
            if came and COMES_IN.search(b.action or ""):
                came = []
            if went and GOES_OUT.search(a.action or ""):
                went = []
            if not came and not went:
                continue
            listed = lambda ws: ", ".join(name(w) for w in ws)             # noqa: E731
            what = "; ".join(x for x in (f"{listed(came)} in it without coming in" if came else "",
                                         f"{listed(went)} gone without going out" if went else "") if x)
            out.append(
                f"sequence {sq.id}: {a.id} -> {b.id} keeps the view ({plate}, "
                f"{framing.term(a.size)} to {framing.term(b.size)}) and {what}: a jump cut, "
                f"unless the action has them come in or go. Continue it (`continuous: latent`: "
                f"{b.id} opens on {a.id}'s last frames, and whoever comes in walks in), change the "
                f"size by two or more steps, give {b.id} another `plate:`, or put an insert between "
                f"them (docs/AUTHORING.md, \"Cutting within a location\").")
    return out


def recurring_extras(story: ir.Episode) -> list[str]:
    """The same people named in the `extras:` of two shots or more at one location
    (core/extras.recurring): each shot invents extras afresh, so they change face, size and
    colour from cut to cut, however alike their words. A character on a sheet (one person) or a
    group subject (several, or the ones a crowd shows clearly) keeps them the same. People who
    always appear together are one warning."""
    def place(sq, sh) -> str:
        # an angle on a location (`plate: diner_on_luis`) is still the location
        return sq.location
    shots = [(sh.id, sh.extras, place(sq, sh)) for sq in story.sequences for sh in sq.shots]
    together: dict[tuple, list[str]] = {}
    for group in extras_mod.recurring(shots):
        together.setdefault(tuple(sid for sid, _ in group), []).append(group[0][1])
    out = []
    for ids, described in together.items():
        whos, total = [], 0
        for part in described:
            n = (extras_mod.parts(part) or [(None, "")])[0][0]
            total = None if n is None or total is None else total + n
            whos.append(extras_mod.who_phrase(part))
        listed = ", ".join(ids[:6]) + (f" and {len(ids) - 6} more" if len(ids) > 6 else "")
        if total == 1:
            make = "a character with a sheet"
        elif total:
            make = f"a group subject (`members: {total}`) with one picture of them all"
        else:
            make = ("a group subject of the ones the camera sees clearly (`members`: as many as "
                    "that), with one picture of them all, and leave only far-off, blurred people "
                    "in `extras:`")
        said = "; ".join(f'"{w}"' for w in whos)
        out.append(
            f"{listed} name the same extras ({said}): drawn afresh in each shot, they change "
            f"from cut to cut, however alike the words. Make them {make}, and cast them with "
            f"`with:` in those shots (docs/AUTHORING.md, \"A group: the same extras every shot\").")
    return out


# Words that say where someone is looking: "off to frame left", "her eyes
# down", "looks up at", "watches", "not at the camera".
EYELINE = re.compile(
    r"\b(off (?:to )?frame|frame (?:left|right)|eyes?|look(?:s|ing|ed)?|gaz(?:e|es|ing)|"
    r"glanc(?:e|es|ing)|watch(?:es|ing)?|star(?:e|es|ing)|camera)\b", re.I)


def no_eyeline(story: ir.Episode, person) -> list[str]:
    """Singles where the one person in frame speaks and the action never says
    where they look: without it a model does what it was trained to do and
    talks to the camera (docs/AUTHORING.md, "Keep them on one side of the
    line"). One warning naming every such shot."""
    bare = []
    for sq in story.sequences:
        for sh in sq.shots:
            if len(sh.cast) != 1 or sh.size == "pov":
                continue
            speaks = any(ln.mode == "on" and person(ln.speaker) == person(sh.cast[0])
                         for ln in sh.dialogue)
            if speaks and not EYELINE.search(sh.action or ""):
                bare.append(sh.id)
    if not bare:
        return []
    return [f"{', '.join(bare)}: one person speaks on screen and the action doesn't say where "
            f"they look, so the model has them talk to the camera. Say it in the action "
            f"(\"his eyes down and off to frame left\") "
            f"(docs/AUTHORING.md, \"Keep them on one side of the line\")."]


# the shot's words that reach a model's prompt (`text:` is lettering on screen,
# `music:` a music model's, and neither is read as a scene)
SHOT_WORDS = ("action", "camera", "extras", "sound")


# the sizes a whole plate is too wide for (docs/AUTHORING.md, "Medium and close shots get a crop
# of the plate"): not an ecu (an insert fills the frame), not the wides, not the angles
CROPPED_SIZES = ("cu", "mcu", "ms", "cowboy", "mws")


def uncropped(story: ir.Episode, series_cfg: dict) -> dict[str, list[tuple[str, str]]]:
    """{location id: [(shot, size)]}: the medium and close shots that play on a location's whole
    plate, where its plate is wide: a location with a plate, not a crop, not marked `framing:
    medium` or `close`. A video model takes the plate as what the place is, so such a shot
    comes out as wide as the plate (docs/PLATE_VARIANTS.md)."""
    from seriesmith.core import framing as FR
    locs = (series_cfg or {}).get("locations") or {}
    out: dict[str, list[tuple[str, str]]] = {}
    for sq in story.sequences:
        for sh in sq.shots:
            size = FR.canonical(sh.size)
            if size not in CROPPED_SIZES:
                continue
            lid = sh.plate or sq.location
            e = locs.get(lid) or {}
            if not e.get("plate") or e.get("crop") is not None or e.get("framing") in ("medium", "close"):
                continue
            out.setdefault(lid, []).append((sh.id, size))
    return out


def same_action(story: ir.Episode) -> list[str]:
    """Two shots in a row with the same action word for word: a split's copy not yet given its
    own (docs/SPLITTING.md), which renders the same shot twice, a jump cut."""
    out = []
    for sq in story.sequences:
        for a, b in zip(sq.shots, sq.shots[1:]):
            if a.action.strip() and " ".join(a.action.split()) == " ".join(b.action.split()):
                out.append(f"{a.id} and {b.id} have the same action, so they render as the same "
                           f"shot twice and cut as a jump: give {b.id} its own.")
    return out


def uncropped_warnings(story: ir.Episode, series_cfg: dict) -> list[str]:
    out = []
    for lid, shots in uncropped(story, series_cfg).items():
        listed = ", ".join(f"{s} ({z})" for s, z in shots[:6]) + (f" and {len(shots) - 6} more" if len(shots) > 6 else "")
        out.append(f"location '{lid}': {listed} play on its whole plate, and come out as wide as "
                   f"it. Give them a crop of the part they play in (a location with `of`, `crop`, "
                   f"`zoom`, named by their `plate:`), or mark '{lid}' `framing: medium` (or "
                   f"`close`) if its plate is already that close (docs/AUTHORING.md, \"Medium and "
                   f"close shots get a crop of the plate\").")
    return out


def undescribed(story: ir.Episode, series_cfg: dict) -> dict[str, list[tuple[str, str]]]:
    """{crop id: [(shot, size)]}: the close shots with no one named in them (an insert, or an
    extra's close-up) that play on a crop with no `description` of its own. Such a shot names
    its place by the description's first clause, and a crop without one speaks with its
    master's: the room, where the shot is of a thing in it (docs/AUTHORING.md, rule 7)."""
    from seriesmith.core import framing as FR
    locs = (series_cfg or {}).get("locations") or {}
    out: dict[str, list[tuple[str, str]]] = {}
    for sq in story.sequences:
        for sh in sq.shots:
            size = FR.canonical(sh.size)
            if FR.family(sh.size) != "close" or sh.cast:
                continue
            lid = sh.plate or sq.location
            e = locs.get(lid) or {}
            # its own, or its master's (series_config fills a crop's in from its master)
            own = (e.get("description") or "").strip()
            if e.get("crop") is None or (own and own != ((locs.get(e.get("of")) or {}).get("description") or "").strip()):
                continue
            out.setdefault(lid, []).append((sh.id, size))
    return out


def undescribed_warnings(story: ir.Episode, series_cfg: dict) -> list[str]:
    locs = (series_cfg or {}).get("locations") or {}
    out = []
    for lid, shots in undescribed(story, series_cfg).items():
        listed = ", ".join(f"{s} ({z})" for s, z in shots[:6]) + (f" and {len(shots) - 6} more" if len(shots) > 6 else "")
        master = (locs.get(lid) or {}).get("of", "")
        out.append(f"location '{lid}': {listed} hold on a detail of it with no one named, and it "
                   f"has no `description` of its own, so they name it by '{master}''s first "
                   f"clause: the room, not the thing. Give '{lid}' a short description that starts "
                   f"with the thing itself (\"close on the cracked dashboard of an old pickup "
                   f"truck, ...\"; docs/AUTHORING.md, \"Medium and close shots get a crop of the "
                   f"plate\", rule 7).")
    return out


def wording_warnings(story: ir.Episode, series_cfg: dict, person) -> list[str]:
    """What the words ask of the model that the writer didn't mean (core/wording.py):
    a thing named to forbid it, in a shot or in the series config's descriptions
    and looks; a person the action names who isn't in the shot's `who:`; words
    said in quotation marks in the action, which belong in a dialogue line."""
    out = []
    say = ("names what it forbids: the model attends to every word and has no negative "
           "prompt, so it tends to show it. Say what is there instead (\"bare plaster "
           "walls\", \"his eyes down and off to frame left\") (docs/AUTHORING.md, \"Say "
           "what is there\").")

    def quoted(phrases: list[str]) -> str:
        return ", ".join(f"\"{p}\"" for p in phrases)

    book = series_cfg.get("subjects") or {}
    people = {s["name"]: person(sid) for sid, s in book.items()
              if isinstance(s, dict) and s.get("name") and s.get("kind", "character") == "character"}
    for sq in story.sequences:
        for sh in sq.shots:
            for f in SHOT_WORDS:
                found = wording.negations(getattr(sh, f, None) or "")
                if found:
                    out.append(f"{sh.id} {f}: {quoted(found)} {say}")
            # `with:` is cast too (filed among the props): a group, a character beside the
            # principals
            here = {person(c) for c in list(sh.cast) + list(sh.props)}
            absent = wording.named_absent(sh.action or "", people, here)
            if absent:
                names = " and ".join(absent)
                out.append(f"{sh.id}: the action names {names}, not in its `who:` or `with:`, so they "
                           f"are drawn from the words alone, without their picture. Add "
                           f"{'them' if len(absent) > 1 else 'the name'} to `who:` if "
                           f"{'they are' if len(absent) > 1 else 'that person is'} in the "
                           f"shot; if not, leave the name out of the action.")
            said = wording.quoted_speech(sh.action or "")
            if said:
                out.append(f"{sh.id}: the action has {quoted(said)} said in quotation marks: "
                           f"write it as a dialogue line, so the model voices it and the cut "
                           f"times it.")
    # a subject's design reaches a prompt only when they're in a shot, their voice
    # when they're in one or speak (a narrator who is never seen is described freely)
    shown = {c for sq in story.sequences for sh in sq.shots for c in sh.cast}
    heard = shown | {ln.speaker for sq in story.sequences for sh in sq.shots for ln in sh.dialogue}
    fields = [(f"subjects.{sid}.{f}", s.get(f)) for sid, s in book.items() if isinstance(s, dict)
              for f, used in (("design", shown), ("voice", heard)) if sid in used]
    fields += [(f"locations.{lid}.description", (lo or {}).get("description"))
               for lid, lo in (series_cfg.get("locations") or {}).items() if isinstance(lo, dict)]
    fields += [("style.look", (series_cfg.get("style") or {}).get("look"))]
    fields += [(f"profiles.{pid}.look", (p or {}).get("look"))
               for pid, p in (series_cfg.get("profiles") or {}).items() if isinstance(p, dict)]
    for where, text in fields:
        found = wording.negations(text if isinstance(text, str) else "")
        if found:
            out.append(f"series.json {where}: {quoted(found)} {say}")
    return out


# ---------------------------------------------------------------------------

def mmss(sec: float) -> str:
    m, s = divmod(sec, 60)
    return f"{int(m)}:{s:05.2f}"


def render_todo(report: dict, root: str) -> str:
    """The asset work order.

    Every prompt here is built from the series config, so the wording that describes a
    character in their sheet prompt is the exact wording that goes into all of
    their shot prompts. Generating from a paraphrase is how a character ends up
    subtly wrong in every shot.
    """
    need = report["needed"]
    # the size each kind of ref should be made at: the target recipe's
    hints = report.get("size_hints", SIZE_HINT)
    missing = [(p, v) for p, v in need.items()
               if not os.path.isfile(os.path.join(root, p))]
    have = len(need) - len(missing)
    blocked = report.get("blocked_shots", {})

    lines = [f"# Asset work order — {report['episode']} {report['title']}", "",
             f"{have}/{len(need)} on disk. Generate each missing asset, save it to the "
             f"path shown, then re-run seriesmith build.", ""]
    if not missing:
        lines += ["Everything the episode needs is already on disk.", ""]
        return "\n".join(lines)

    lines += ["| # | Path | Kind | Size hint | Shots blocked |",
              "|---|---|---|---|---|"]
    for i, (path, v) in enumerate(missing, start=1):
        lines.append(f"| {i} | `{path}` | {v['kind']} | "
                     f"{hints.get(v['kind'], '—')} | {len(blocked.get(path, []))} |")
    lines += ["", "---", ""]

    for i, (path, v) in enumerate(missing, start=1):
        sh = blocked.get(path, [])
        lines += [f"## {i}. `{path}`",
                  f"**{v['kind']}** · size hint {hints.get(v['kind'], 'see prompt')}"
                  + (f" · blocks {len(sh)} shot(s): {', '.join(sh[:8])}"
                     f"{' …' if len(sh) > 8 else ''}" if sh else ""), "",
                  "```", v["prompt"].strip(), "```", ""]
    return "\n".join(lines)


def with_beds(report: dict, story: ir.Episode, series_cfg: dict) -> dict:
    """The report with each place's ambience bed its shots play over (docs/SOUND.md
    phase 3: a location's `ambience` words, core.series_config.ambience_bed_of) in its
    work order, kind "ambience bed", the shots under it as its "blocked" shots (they
    render without it; the mix lays it under them). A bed with no words (a file you
    supply) is listed with a prompt saying so. Unchanged when there's none."""
    from seriesmith.core.series_config import ambience_bed_of
    from seriesmith.targets.ambience.common import bed_words
    beds: dict[str, tuple[dict, list[str]]] = {}
    for sq in story.sequences:
        b = ambience_bed_of(series_cfg, sq.location)
        if b is None:
            continue
        beds.setdefault(b["path"], (b, []))[1].extend(sh.id for sh in sq.shots)
    if not beds:
        return report
    out = dict(report, needed=dict(report["needed"]),
               blocked_shots={k: list(v) for k, v in report.get("blocked_shots", {}).items()},
               size_hints=dict(report.get("size_hints", SIZE_HINT)))
    for path, (b, shots) in beds.items():
        out["needed"].setdefault(path, {
            "kind": "ambience bed",
            "prompt": bed_words(b["words"]) if b["words"] else
            f"A recording of {b['name']}'s room tone or air (series.json names the file; "
            f"no `ambience` words to make one from)."})
        out["blocked_shots"].setdefault(path, shots)
    out["size_hints"].setdefault("ambience bed", "a loopable wav, 5-30 s")
    return out


def with_crop_masters(report: dict, series_cfg: dict) -> dict:
    """The report with each needed crop's master plate in its work order too
    (docs/PLATE_VARIANTS.md): a crop's picture is cut from its master's, so a shot on a crop
    needs the master's plate even when no shot names the master. The master is listed as a
    plate of its own (its kind, its prompt from the image target, as any plate's), the crop's
    shots as its blocked shots. Unchanged when no needed plate is a crop."""
    locs = (series_cfg or {}).get("locations") or {}
    by_plate = {e.get("plate"): (lid, e) for lid, e in locs.items()
                if isinstance(e, dict) and e.get("crop") is not None and e.get("plate")}
    adds: list[tuple[str, str, dict, str]] = []
    for path, v in report["needed"].items():
        hit = by_plate.get(path)
        if hit is None:
            continue
        master_id = hit[1].get("of")
        master = locs.get(master_id) or {}
        mp = master.get("plate")
        if isinstance(mp, str) and mp:
            adds.append((mp, master_id, master, path))
    if not adds:
        return report
    out = dict(report, needed=dict(report["needed"]),
               blocked_shots={k: list(v) for k, v in report.get("blocked_shots", {}).items()})
    image = TG.image_target(series_cfg)
    for mp, master_id, master, crop_path in adds:
        kind = report["needed"][crop_path]["kind"]
        if mp not in out["needed"]:
            req = TG.RefRequest(mp, kind, "plate", location=master_id, entry=master)
            out["needed"][mp] = {"kind": kind, "prompt": image.ref_prompt(req, series_cfg)}
        have = out["blocked_shots"].setdefault(mp, [])
        have += [s for s in report.get("blocked_shots", {}).get(crop_path, []) if s not in have]
    return out


RENDER_SIZE_HINT = re.compile(r"^\d+x\d+(?= \(the render resolution\))")


def with_render_size(report: dict, size: str) -> dict:
    """The report with a size hint that says "(the render resolution)" given the series'
    final render size (`size`, e.g. 768x1344: a plate is made once, for both passes), not the
    landscape one a target's `size_hints` were written with. Unchanged when no hint says so
    or it already matches."""
    hints = report.get("size_hints", SIZE_HINT)
    if not re.fullmatch(r"\d+x\d+", size or ""):
        return report
    fixed = {k: RENDER_SIZE_HINT.sub(size, v) if isinstance(v, str) else v
             for k, v in hints.items()}
    return report if fixed == hints else dict(report, size_hints=fixed)


def print_report(r: dict, root: str) -> None:
    print(f"\n  {r['episode']}  {r['title']}   [{r['mode']}]  "
          f"{r['resolution']}  {r['steps']} steps")
    print(f"  model        {r.get('model', '')}")
    print(f"  lora         {r.get('lora', '')}")
    print(f"  {'-' * 60}")
    print(f"  {r['sequences']} sequences, {r['shots']} shots")
    print(f"  runtime      {mmss(r['delivered_s'])}  "
          f"(scripted {mmss(r['target_s'])}, +{r['pad_frames']}f grid pad)")
    print(f"  audio        " + ", ".join(f"{n}x {p}" for p, n in r["policies"].items()))
    missing = [p for p in r["needed"] if not os.path.isfile(os.path.join(root, p))]
    have = len(r["needed"]) - len(missing)
    print(f"  references   {have}/{len(r['needed'])} on disk"
          + (f", {len(missing)} to make" if missing else ""))
    for w in r["warnings"]:
        print(f"    ! {w}")
    print()


def shot_pacing(shot, default_pace: str, snap, fps: float = 24.0) -> dict | None:
    """One dialogue shot measured against the rate it forces on the delivery,
    in the window its target renders (`snap`: its frame grid): {"held",
    "syllables", "rate", "fits", "verdict" (ok | tight | CRAMMED), "pace"}, or
    None for a shot without dialogue. The `--pace` report and the shot form's
    meter."""
    dialogue = [{"who": d.speaker, "line": d.line} for d in shot.dialogue]
    if not dialogue:
        return None
    pace = shot.pace or default_pace
    t = shot.timing or {}
    if "audio_in" in t:
        dur = t["audio_out"] - t["audio_in"]
    elif t.get("auto") or t.get("model"):
        # `dur: model`: the build's estimate is the dialogue's length
        dur = speech_seconds(dialogue, pace)
    else:
        dur = t.get("seconds", 0.0)
    held = snap(max(1, round(dur * fps))) / fps
    syl, _ = pacing(dialogue)
    rate = forced_rate(dialogue, held)
    fits = snap(max(1, round(speech_seconds(dialogue, pace) * fps))) / fps
    if rate > RATE_CEILING:
        verdict = "CRAMMED"
    elif rate > SPEECH_RATE[pace] + 0.15:
        verdict = "tight"
    else:
        verdict = "ok"
    return {"held": held, "syllables": syl, "rate": rate, "fits": fits, "verdict": verdict,
            "pace": pace, "pace_rate": SPEECH_RATE[pace], "ceiling": RATE_CEILING}


def print_pacing(story: ir.Episode, series_cfg: dict, fps: float = 24.0,
                 template: TG.Template | None = None,
                 templates: dict[str, TG.Template] | None = None) -> int:
    """Every dialogue shot measured against the rate it forces on the delivery,
    in the window the target will actually render (`template`, or per shot
    `templates` in an episode that mixes targets)."""
    default_snap = (template or DEFAULT_TARGET.template).snap
    default = series_cfg.get("speech", {}).get("pace", "normal")
    rows, crammed, tight, gain = [], 0, 0, 0.0
    for seq in story.sequences:
        for shot in seq.shots:
            snap = (templates[shot.id].snap if templates and shot.id in templates
                    else default_snap)
            p = shot_pacing(shot, default, snap, fps)
            if p is None:
                continue
            held, syl, rate, fits, verdict = (p["held"], p["syllables"], p["rate"], p["fits"],
                                              p["verdict"])
            if verdict == "CRAMMED":
                mark = "!!"
                crammed += 1
                gain += fits - held
            elif verdict == "tight":
                mark = " !"
                tight += 1
                gain += max(0.0, fits - held)
            else:
                mark = "  "
            rows.append((mark, shot.id, held, syl, rate, fits, verdict))

    if not rows:
        print("\n  no dialogue in this episode.\n")
        return 0
    print(f"\n  {'shot':10} {'held':>6} {'syl':>4} {'forced':>7} {'fits':>6}  verdict")
    print("  " + "-" * 52)
    for mark, sid, held, syl, rate, fits, verdict in rows:
        print(f"{mark}{sid:10} {held:6.2f} {syl:4} {rate:7.1f} {fits:6.2f}  {verdict}")
    print(f"\n  {crammed} crammed, {tight} tight, {len(rows) - crammed - tight} ok "
          f"of {len(rows)} dialogue shots")
    print(f"  pace '{default}' = {SPEECH_RATE[default]} syl/s, ceiling {RATE_CEILING}")
    if gain > 0:
        print(f"  giving every one of them room adds {gain:.2f}s of runtime")
    print("\n  Fix by lengthening (`dur:` or `dur: auto`), cutting syllables, or\n"
          "  splitting the shot. `pace: fast` marks a rush that is deliberate.\n")
    return 0


def main(argv: list[str] | None = None, prog: str | None = None) -> int:
    ap = argparse.ArgumentParser(prog=prog, description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("series", help="the series config, e.g. series.json")
    ap.add_argument("script", help="the episode script, e.g. ep01.md")
    ap.add_argument("-o", "--out", default=".", help="project root (where shotlist/ lives)")
    ap.add_argument("--proxy", action="store_true", help="emit the low-res animatic pass")
    ap.add_argument("--check", action="store_true", help="validate and report, write nothing")
    ap.add_argument("--pace", action="store_true",
                    help="report dialogue pacing per shot and write nothing")
    args = ap.parse_args(argv)
    # a show's own targets (<show>/targets/<id>/target.json) count for this
    # build: `target:` lines and profiles may name them (Phase 12)
    TG.add_thread_root(args.out)

    try:
        # the series config first, and on its own, so a problem in it is
        # reported against series.json rather than against the script
        try:
            series_cfg = load_series_config(args.series)
        except ValueError as exc:
            print(f"\n  error in {os.path.basename(args.series)}: {exc}\n", file=sys.stderr)
            return 1
        with open(args.script, encoding="utf-8") as fh:
            # parse -> story IR
            story = parse_story(fh.read(), subject_ids(series_cfg), character_ids(series_cfg),
                                series_info(series_cfg), variant_of(series_cfg),
                                profile_styles(series_cfg))
        # -> the video target each shot renders on (profiles and target:
        # lines checked here) -> each target compiles its own shots
        groups = TG.episode_targets(story, series_cfg)
        target = groups[0][0]
        if args.pace:
            per_shot = {sid: t.template for t, ids in groups[1:] for sid in ids}
            return print_pacing(story, series_cfg, template=target.template,
                                templates=per_shot)
        built = compile_groups(story, series_cfg, "proxy" if args.proxy else "final", groups)
        _, doc, report = built[0]
    except (ScriptError, ValueError, KeyError) as exc:
        print(f"\n  error in {os.path.basename(args.script)}: {exc}\n", file=sys.stderr)
        return 1
    except FileNotFoundError as exc:
        print(f"\n  {exc}\n", file=sys.stderr)
        return 1

    final = built[0][0].preset("final", series_cfg)
    render_size = f"{final.width}x{final.height}"
    report = with_render_size(with_crop_masters(with_beds(report, story, series_cfg), series_cfg),
                              render_size)
    print_report(report, args.out)
    for t, _, rep in built[1:]:
        print(f"  target {t.id} ({t.short}): {rep['shots']} shot(s) of this episode")
        print_report(rep, args.out)
    if len(built) > 1:
        # one work order for the episode: every target's refs, the series
        # target's first (a later target only adds what it alone needs)
        report = dict(report, needed=dict(report["needed"]),
                      blocked_shots={k: list(v) for k, v in report["blocked_shots"].items()},
                      size_hints=dict(report.get("size_hints", SIZE_HINT)))
        for _, _, rep in built[1:]:
            for p, v in rep["needed"].items():
                report["needed"].setdefault(p, v)
            for p, ids in rep.get("blocked_shots", {}).items():
                have = report["blocked_shots"].setdefault(p, [])
                have += [i for i in ids if i not in have]
            for k, v in (rep.get("size_hints") or {}).items():
                report["size_hints"].setdefault(k, v)
    report = with_render_size(with_crop_masters(report, series_cfg), render_size)
    if args.check:
        return 0

    os.makedirs(os.path.join(args.out, "shotlist"), exist_ok=True)

    # One shotlist per pass for the series target, and one per other target
    # that some shot renders on (shotlist.<target>[_proxy].json).
    sfx = "_proxy" if args.proxy else ""
    sl = os.path.join(args.out, "shotlist", f"shotlist{sfx}.json")
    written = [sl]
    F.write_json(sl, doc, end="")
    for t, tdoc, _ in built[1:]:
        p = os.path.join(args.out, "shotlist", f"shotlist.{t.id}{sfx}.json")
        F.write_json(p, tdoc, end="")
        written.append(p)
    # a target no shot uses any more leaves no stale file behind
    keep = {os.path.basename(p) for p in written}
    for n in os.listdir(os.path.join(args.out, "shotlist")):
        if (n.startswith("shotlist.") and n.endswith(f"{sfx}.json") and n not in keep
                and (args.proxy or not n.endswith("_proxy.json"))):
            os.remove(os.path.join(args.out, "shotlist", n))
    # The story IR: model-free and pass-free, so both passes write the same file.
    ir_path = os.path.join(args.out, "shotlist", "shots.json")
    F.write_json(ir_path, story.to_json(), end="")
    # Suffix the proxy's work order the way the shotlist is suffixed. A proxy
    # pass can legitimately need fewer assets (generated voices need no
    # samples), and letting it overwrite the canonical list would quietly drop
    # items the final pass still requires.
    sfx = "_proxy" if args.proxy else ""
    todo = os.path.join(args.out, f"refs_todo{sfx}.md")
    F.write_text(todo, render_todo(report, args.out))

    # machine-readable twin, for driving a batch image run
    todo_json = os.path.join(args.out, f"refs_todo{sfx}.json")
    F.write_json(todo_json, [
            {"path": p, "kind": v["kind"], "prompt": v["prompt"],
             "size_hint": report.get("size_hints", SIZE_HINT).get(v["kind"], ""),
             "exists": os.path.isfile(os.path.join(args.out, p)),
             "blocks_shots": report.get("blocked_shots", {}).get(p, [])}
            for p, v in report["needed"].items()
        ], end="")

    for p in written:
        print(f"  -> {p}")
    print(f"  -> {ir_path}")
    print(f"  -> {todo}")
    print(f"  -> {todo_json}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
