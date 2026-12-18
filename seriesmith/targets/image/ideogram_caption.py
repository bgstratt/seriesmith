"""
ideogram_caption -- the `ideogram_json` writer (presets/prompt.json): every picture's prompt
as the JSON caption Ideogram 4.6 was trained on (docs/IDEOGRAM.md), written from what
seriesmith knows of it, so nothing is left for a prompt rewriter to invent.

Two shapes, Ideogram's (its docs/prompting.md):

- text to image, no references: `high_level_description`, then `compositional_deconstruction`
  with `background` and `elements` (one `obj` each). `style_description` is left out: it must
  split a look into aesthetics, lighting, medium and photo or art style, and a series' look is
  one sentence, said in the high-level description.
- an instruction caption, with references: `instruction_caption` holding
  `high_level_instruction`, `content_change_instructions`, `content_that_stay_the_same`,
  `style_change_instructions`, `style_that_stay_the_same`, each entry `{type, desc}`, every
  reference named by its number ("image 1"), as Ideogram numbers them.

Each function has the name and arguments of the prose one it stands in for (krea2/prompt.py,
image/common.py), so refs.py asks a target's writer first and falls back to the prose
(refs.prompt_fn). What a writer lacks stays prose: the hand-made sheet's description is read by
a person.

Stdlib only.
"""
from __future__ import annotations

import json

from seriesmith.core import framing as sizes
from seriesmith.core.series_config import members, members_are
from seriesmith.targets.image import common as C
from seriesmith.targets.image.krea2 import prompt as KP
from seriesmith.targets.prose import clause, sentence, join_and, article

WRITER = "ideogram_json"

# A reference picture's backdrop, said as a colour: "a plain flat neutral background" came back as a
# transparency checkerboard behind two of a character's four views (tried 2026-12-09).
BACKDROP = ("A solid, evenly lit pure white backdrop filling the whole frame, with no texture, "
            "no shadow and no vignette.")


def dumps(caption: dict) -> str:
    """A caption as Ideogram's pipeline writes one: compact, not ASCII-escaped."""
    return json.dumps(caption, separators=(",", ":"), ensure_ascii=False)


def image_caption(high: str, background: str, elements: list[str]) -> str:
    """A text-to-image caption: the summary, the background, one object per element."""
    return dumps({"high_level_description": high.strip(),
                  "compositional_deconstruction": {
                      "background": background.strip(),
                      "elements": [{"type": "obj", "desc": d.strip()} for d in elements if d.strip()]}})


def _entries(pairs) -> list[dict]:
    return [{"type": t, "desc": d.strip()} for t, d in pairs if d and d.strip()]


def instruction_caption(high: str, change=(), same=(), style_change=(), style_same=()) -> str:
    """An instruction caption: how the result relates to the references, then what changes and
    what stays, of content and of style, each as (type, desc) pairs."""
    return dumps({"instruction_caption": {
        "high_level_instruction": high.strip(),
        "content_change_instructions": _entries(change),
        "content_that_stay_the_same": _entries(same),
        "style_change_instructions": _entries(style_change),
        "style_that_stay_the_same": _entries(style_same)}})


def _img(i: int) -> str:
    return f"image {i}"


def _look_kept(look: str, i: int = 1) -> list[tuple[str, str]]:
    look = clause(look)
    return [("style_reference", f"The drawing style of {_img(i)}: {look}.")] if look else []


# ---------------------------------------------------------------------------
# series refs: plates, views, objects, groups (text to image)
# ---------------------------------------------------------------------------

def plate_prompt(look: str, description: str) -> str:
    """A location's background plate: the place alone, wide."""
    return image_caption(
        sentence(f"an empty establishing view of {clause(description)}, a background plate drawn "
                 f"as {clause(look)}, wide framing that shows the layout of the space"),
        sentence(clause(description)), [])


def view_prompt(view: str, design: str, look: str, w: int, h: int) -> str:
    """One view of a character sheet: the figure alone on a plain background."""
    caveat = KP.VIEW_KEEP[view][1].strip()
    return image_caption(
        sentence(f"a single character reference view drawn as {clause(look)}: "
                 f"{KP.VIEW_DESC[view]}, {KP.VIEW_FRAME[view]}"),
        BACKDROP,
        [sentence(KP.view_design(view, clause(design))) + (" " + caveat if caveat else "")])


def object_prompt(design: str, look: str) -> str:
    """A prop or vehicle on a plain background."""
    return image_caption(
        sentence(f"a single clean three-quarter view of one object, drawn as {clause(look)}"),
        BACKDROP,
        [sentence(clause(design))])


def group_prompt(design: str, look: str, n: int, w: int = 1344, h: int = 768,
                 what: str = "people") -> str:
    """A group's one picture: all of them side by side, whole and apart."""
    return image_caption(
        sentence(f"a reference picture of a group of {n} different {what} standing side by side "
                 f"in one row, every whole figure from head to feet inside the frame, a little space "
                 f"between each, nobody overlapping or hidden, all facing the viewer, drawn as "
                 f"{clause(look)}"),
        BACKDROP,
        [sentence(f"{clause(design)}; each of the {n} is a distinct individual")])


# ---------------------------------------------------------------------------
# edits of a picture seriesmith already has (instruction captions)
# ---------------------------------------------------------------------------

def view_edit_prompt(view: str, design: str, look: str, w: int, h: int,
                     base_name: str, word: str = "image") -> str:
    """A wardrobe variant's view, an edit of the same view of the character it varies: the
    design is the change, the view and what it settles stay."""
    keep, caveat = KP.VIEW_KEEP[view]
    return instruction_caption(
        f"{base_name} from {_img(1)} in the same view, changed only as the description changes",
        change=[("character_reference:character_modify",
                 f"{base_name} from {_img(1)}, keeping {keep} exactly as in {_img(1)}, now: "
                 f"{sentence(KP.view_design(view, clause(design)))}{caveat}")],
        same=[("layout_reference",
               f"The view, pose, scale and framing of {_img(1)}: {KP.VIEW_DESC[view]}, "
               f"{KP.VIEW_FRAME[view]}, on its plain backdrop.")],
        style_same=_look_kept(look))


def angle_prompt(look: str, description: str, master: str, master_description: str,
                 word: str = "image") -> str:
    """A location's angle, an edit of its master's plate: the camera moves, the place stays."""
    return instruction_caption(
        f"The same place as {_img(1)}, {master}, seen from another camera position",
        change=[("perspective_shift", f"Move the camera: {sentence(clause(description))}")],
        same=[("background_reference",
               f"The place from {_img(1)}, {clause(master_description)}: the same building, walls, "
               f"doors, windows, furniture and materials, colours, light and weather, empty of "
               f"people.")],
        style_same=_look_kept(look))


def relight_prompt(instruction: str, refs: list[dict], word: str = "image") -> str:
    """A relit plate: the light changes, the place and everything in it stay."""
    text = instruction.strip().rstrip(".")
    return instruction_caption(
        f"The same place as {_img(1)} under another light",
        same=[("background_reference",
               f"Everything in {_img(1)}: the place, its layout, the objects and the framing, "
               f"at the same size and composition.")],
        style_change=[("style_transfer", f"From the light of {_img(1)} to this: {text}.")])


def crop_prompt(instruction: str, refs: list[dict], word: str = "image") -> str:
    """A crop of a plate: the camera closer on one part of the same place."""
    text = instruction.strip().rstrip(".")
    return instruction_caption(
        f"A closer view of part of the same place as {_img(1)}",
        change=[("perspective_shift", f"{text}.")],
        style_same=[("style_reference", f"The light, colours and drawing style of {_img(1)}.")])


def edit_prompt(instruction: str, refs: list[dict], word: str = "image") -> str:
    """A free edit (refs.plan_edit): the person's words are the change, image 1 is the picture
    being edited, any after it what the change brings in. ValueError with no instruction."""
    text = instruction.strip()
    if not text:
        raise ValueError("an edit needs an instruction: what to change")
    change = [("general_edits", f"Edit {_img(1)}: {text.rstrip('.')}.")]
    for i, r in enumerate(refs[1:], 2):
        change.append(("general_edits", f"{C.ref_label(r)} from {_img(i)}, drawn exactly as it is "
                                        f"there, is what the change brings in."))
    return instruction_caption(
        f"{_img(1)} with one change: {text.rstrip('.')}",
        change=change,
        same=[("layout_reference",
               f"Everything the instruction doesn't change, exactly as in {_img(1)}: the people "
               f"and their faces and clothes, the objects, the layout and framing, at the same size "
               f"and composition.")],
        style_same=[("style_reference", f"The drawing style of {_img(1)}.")])


# ---------------------------------------------------------------------------
# a shot's keyframe
# ---------------------------------------------------------------------------

def _shot_facts(shot, seq, series_cfg: dict, which: str, refs: list[dict]) -> dict:
    """What a keyframe's caption is made of, read as common.keyframe_prompt reads it."""
    book = series_cfg.get("subjects", {})
    look = clause((series_cfg.get("style") or {}).get("look") or "")
    loc_key = shot.plate or (seq.location if seq is not None else "")
    env = clause((series_cfg.get("locations", {}).get(loc_key) or {}).get("description") or "")
    size = sizes.term(shot.size)
    family = sizes.family(shot.size)
    # a medium or close keyframe names its place by its first clause: the inventory of a long
    # description is drawn, which takes a wide (docs/KEYFRAME_FRAMING.md)
    place = env if family == "wide" else env.split(",")[0].strip()

    def name_of(s: str) -> str:
        return (book.get(s) or {}).get("name", s)

    on_screen = list(shot.cast) + [p for p in shot.props if p not in shot.cast]
    people = [name_of(s) for s in shot.cast
              if (book.get(s) or {}).get("kind", "character") == "character"]
    things = [name_of(s) for s in on_screen if name_of(s) not in people]
    frame = C.framing({"close": "close-up", "medium": "medium shot", "wide": "wide shot"}[family],
                      people, things)
    speakers = []
    for d in shot.dialogue:
        if d.mode == "on" and d.speaker in shot.cast and name_of(d.speaker) not in speakers:
            speakers.append(name_of(d.speaker))
    said = ""
    if speakers:
        verb = "is about to speak" if which == "first" else "has just spoken"
        said = sentence(f"{join_and(speakers)} "
                        f"{verb if len(speakers) == 1 else verb.replace('is', 'are').replace('has', 'have')}")

    def described(s: str) -> str:
        e = book.get(s) or {}
        design = clause(e.get("design") or "")
        n = members(e)
        if design and n:
            return sentence(f"{name_of(s)}, {n} different {members_are(e)}, each drawn once: {design}")
        return sentence(f"{name_of(s)}: {design}") if design else sentence(name_of(s))

    return {"look": look, "env": env, "place": place, "size": size, "frame": frame,
            "moment": C.moment(shot.action, which) if shot.action else "", "said": said,
            "on_screen": on_screen, "name_of": name_of, "described": described,
            "extras": clause(shot.extras or ""), "end": "first" if which == "first" else "last"}


def keyframe_prompt(shot, seq, series_cfg: dict, which: str,
                    refs: list[dict] | None = None, word: str = "image") -> str:
    """The still for `shot`'s `which` ("first" | "last") end. With no references, a text-to-image
    caption: the frame and moment, the place as the background, an element for each person and
    thing in frame. With references, an instruction caption: each one "from image N", posed and
    framed for this shot, the plate seen as this shot's framing."""
    f = _shot_facts(shot, seq, series_cfg, which, refs or [])
    look, size, end = f["look"], f["size"], f["end"]
    direction = " ".join(p for p in (f["frame"], f["moment"], f["said"]) if p)
    if not refs:
        high = sentence(f"the {end} frame of {article(size)}"
                        f"{' of ' + f['place'] if f['place'] else ''}, one still picture"
                        f"{' drawn as ' + look if look else ''}")
        elements = [f["described"](s) for s in f["on_screen"]]
        if f["extras"]:
            elements.append(sentence(f"{f['extras']}, unnamed background figures"))
        return image_caption(f"{high} {direction}".strip(),
                             sentence(f["place"] or f["env"]) or "The setting of the scene.", elements)

    change: list[tuple[str, str]] = []
    pictured: set[str] = set()
    names: list[str] = []
    for i, r in enumerate(refs, 1):
        n = _img(i)
        if r.get("role") == "composite":
            parts = r.get("parts") or []
            for p in parts:
                if p.get("role") != "plate":
                    pictured.add(p.get("subject") or "")
            change.append(("general_edits", C.composite_intro(r, n)))
            names.append(f"the reference collage of {n}")
        elif r.get("role") == "plate":
            change.append(("perspective_shift",
                           f"The place from {n}, with its setting, layout, colours and light, seen as "
                           f"{article(size)}{' of ' + f['place'] if f['place'] else ''}."))
            names.append(f"the place from {n}")
        else:
            pictured.add(r.get("subject") or "")
            label = C.ref_label(r)
            if r.get("members"):
                kind, keep = "character_reference:character_move", (
                    f"a group of {r['members']} different {r.get('members_are') or 'people'}, each "
                    f"drawn once with the same "
                    f"{'markings, build' if r.get('animal') else 'face, body, clothes'} and colours as in {n}")
            elif r.get("animal"):
                kind, keep = "character_reference:character_move", (
                    f"the same markings, build and colours as in {n}")
            elif r.get("kind", "character") == "character":
                kind, keep = "character_reference:character_move", (
                    f"the same face, body, clothes and colours as in {n}")
            else:
                kind, keep = "object_reference:object_move", f"the same shape and colours as in {n}"
            change.append((kind, f"{label} from {n}, with {keep}, posed and framed for this shot."))
            names.append(f"{label} from {n}")
    for s in f["on_screen"]:
        if s not in pictured:
            change.append(("character_add" if s in shot.cast else "object_add", f["described"](s)))
    if f["extras"]:
        change.append(("character_add", sentence(f"{f['extras']}, unnamed background figures")))
    if direction:
        change.append(("general_edits", direction))
    high = (f"The {end} frame of {article(size)}, one still picture, with {join_and(names)}"
            if names else f"The {end} frame of {article(size)}, one still picture")
    return instruction_caption(
        high,
        change=change,
        style_same=([("style_reference", f"Drawn as {look}, as the references are.")] if look else []))
