"""
core.series_config — loading series.json, the series config.

Keys starting with `_` in `subjects` and `locations` are comments/disabled
entries and are dropped, as are non-object values. Everything else is returned
as the raw dict: targets read the parts they understand.

A subject with `of: <another subject>` is a **variant** — the same character or
object in a different wardrobe or state, with its own reference sheet.
Loading resolves it into a complete ordinary subject
entry, so nothing downstream has to know variants exist: a target compiling a
shot whose cast names `gina_towel` reads the same shape of entry it reads for
`gina`, and gets the towel's sheet and the towel's words.

What a variant inherits, and what it must not:

    everything the base has     the variant's own keys win, so `voice`,
                                `voice_sample` and `kind` come
                                across and one character keeps one voice
    `design`                    REQUIRED on the variant: inheriting it would
                                describe the old wardrobe while every check
                                passed
    `sheet`                     NEVER inherited: derived from the base's path
                                with the base id swapped for the variant's
                                (refs/gina/gina_sheet_4panel.png ->
                                refs/gina/gina_towel_sheet_4panel.png), or
                                stated by the variant. Inheriting it would
                                render the base's clothes.

    `views`                     NEVER inherited, as `sheet`: they show the base's clothes

`of` is kept on the resolved entry: `variant_of()` reads it, the parser uses it
to bind a base's dialogue to the variant on screen (core.story), and the refs
listing uses it to give a variant its own sheet but no voice of its own
(refs.series_refs).

A character with `members: N` (2 or more) is a **group**: N distinct people in
one reference picture -- the ladies at the edge of the ballroom, the same four
every scene, instead of extras who change from shot to shot. It is cast like
any character (`who:`/`with:`) and costs one reference slot however many people
it holds. Its picture is one whole image, never a model sheet, so loading gives
it `sheet_panels: 1` (`members()` reads the count).

A character with `animal: true` is an **animal**: a horse, a lion cub, a goat, or a
group of them (`members`). It is cast, pictured and voiced as a character is, but
prompts never count it among the people in frame nor give it a face and clothes to
keep: counted as a person, a rider's horse had H3 add two men to a one-man shot
(`is_animal()` reads it; a variant inherits it).

A location with `of: <another location>` is an **angle** of it: the same place
from another camera (the bay from the drive, from inside the SUV). Nothing is
inherited -- an angle has its own `description` and `plate`, and a shot still
names it with `plate:` -- but an edit target generates its plate from the
master's, so every angle is visibly the same place (refs.angle_reference_images),
and the editor lists the angles under their master.

A location with `of:` and `relight: <preset id or instruction>` is a **relit**
version of it: the same view under another light (the porch at dusk). An edit
target generates its plate as an edit of the source's plate with that relight
(refs.built_prompt); a sequence relight writes them (seriesmith.relight). A
relit location may be of an angle; nothing is of a relit one.

A location may say what is **heard** there (docs/SOUND.md phase 3): `ambience`, the words
an ambience bed is made from ("Room tone of a small roadside diner at night: a
refrigerator hum, ..."), and `ambience_bed`, the bed's file (a path like `plate`; by
default `_amb/<id>.wav` in the refs folder its place's plate is in: `../refs/_amb/diner.wav`
beside `../refs/_bg/diner.png`, else `refs/_amb/<id>.wav`). A bed belongs to the **place**,
the location an angle or a relit version is `of` (location_master), so every view of the
place shares one; a variant with its own `ambience` (a golden-hour hall with evening
birds) has its own bed. Nothing is automatic: a place with neither has no bed
(ambience_bed_of).
"""

from __future__ import annotations

import json


def load_series_config(path: str) -> dict:
    """Read and filter a series config. Raises FileNotFoundError, or ValueError (bad JSON,
    no subjects)."""
    with open(path, encoding="utf-8") as fh:
        series_cfg = json.load(fh)
    return series_config_from(series_cfg)


def series_config_from(series_cfg: dict) -> dict:
    """`load_series_config` for a series config already parsed (it is changed in
    place and returned). ValueError as there."""
    if not isinstance(series_cfg, dict):
        raise ValueError("series.json must be a JSON object")
    # a series of no people (a landscape clip) has an empty block; no block at
    # all is a config that isn't one
    has_subjects = isinstance(series_cfg.get("subjects"), dict)
    series_cfg["subjects"] = {k: v for k, v in series_cfg.get("subjects", {}).items()
                         if not k.startswith("_") and isinstance(v, dict)}
    series_cfg["locations"] = {k: v for k, v in series_cfg.get("locations", {}).items()
                          if not k.startswith("_") and isinstance(v, dict)}
    if not has_subjects:
        raise ValueError("series.json has no `subjects` block")
    _read_views(series_cfg["subjects"])
    series_cfg["subjects"] = _resolve_variants(series_cfg["subjects"])
    _check_angles(series_cfg["locations"])
    _crop_defaults(series_cfg["locations"])     # a crop's description, before it's required
    _check_required(series_cfg)
    _check_groups(series_cfg["subjects"])
    _check_animals(series_cfg["subjects"])
    _check_ambience(series_cfg["locations"])
    profile_styles(series_cfg)                 # a profile's look and lens, checked
    _check_continuous(series_cfg)
    return series_cfg


def _check_continuous(cfg: dict) -> None:
    """The top-level `continuous` block (docs/CONTINUOUS.md): {"overlap": N},
    the frames of the previous clip a `continuous: latent` shot holds by
    default (a shot's `overlap:` beats it)."""
    c = cfg.get("continuous")
    if c is None:
        return
    if not isinstance(c, dict):
        raise ValueError('series.json `continuous` must be an object, e.g. {"overlap": 39}')
    bad = set(k for k in c if not k.startswith("_")) - {"overlap"}
    if bad:
        raise ValueError(f"series.json `continuous` takes overlap, not {', '.join(sorted(bad))}")
    ov = c.get("overlap")
    if ov is not None and (isinstance(ov, bool) or not isinstance(ov, int) or not 1 <= ov <= 360):
        raise ValueError(f"series.json `continuous.overlap` {ov!r}: a whole number of frames, "
                         f"1 to 360")


def _check_angles(locations: dict) -> None:
    """A location's `of` names another location, which is not itself an angle
    (a relit one's may be an angle, but not another relit one)."""
    for lid, e in locations.items():
        fr = e.get("framing")
        if fr is not None and fr not in FRAMINGS:
            raise ValueError(f"location '{lid}' has `framing: {fr!r}`: how close its plate "
                             f"already is, one of {', '.join(FRAMINGS)}")
        of = e.get("of")
        relight = e.get("relight")
        if relight is not None and (not isinstance(relight, str) or not relight.strip()):
            raise ValueError(f"location '{lid}' has `relight: {relight!r}`: a relight preset "
                             f"id or the instruction, as text")
        if relight is not None and of is None:
            raise ValueError(f"location '{lid}' has `relight` but no `of`: `of` names the "
                             f"location it is a relit version of")
        if of is None:
            continue
        if not isinstance(of, str) or not of:
            raise ValueError(f"location '{lid}' has `of: {of!r}`: `of` names the location "
                             f"this one is an angle of")
        if of == lid:
            raise ValueError(f"location '{lid}' has `of: {lid}`: `of` names the location this "
                             f"one is an angle OF, not itself")
        master = locations.get(of)
        if master is None:
            raise ValueError(f"location '{lid}' has `of: {of}`, which is not a location in "
                             f"series.json")
        if e.get("crop") is not None:
            _check_crop(lid, e, master, of)
            continue
        if master.get("relight"):
            raise ValueError(f"location '{lid}' is of '{of}', which is itself relit "
                             f"(of '{master['of']}'): name '{master['of']}'")
        if master.get("of") and not relight:
            raise ValueError(f"location '{lid}' is an angle of '{of}', which is itself an angle "
                             f"(of '{master['of']}'): name the master, '{master['of']}'")


# a crop (docs/PLATE_VARIANTS.md): which part of its master's plate, and how much closer
CROPS = ("center", "left", "right", "top", "bottom", "top-left", "top-right", "bottom-left",
         "bottom-right")
ZOOM = 1.6                  # about the middle 60% of the plate: what Porchlights sh1115 was tested at
ZOOM_RANGE = (1.2, 3.0)
# a location's `framing`: how close its plate already is. "wide" (the default) is a whole place,
# which a medium or close shot wants a crop of; "medium" or "close", a plate already that close
# (a door filling the frame, a counter seen from a stool), whose shots play on it as it is
FRAMINGS = ("wide", "medium", "close")


def _check_crop(lid: str, e: dict, master: dict, of: str) -> None:
    """A crop: `crop` one of CROPS, `zoom` in ZOOM_RANGE, of a location that isn't a crop
    itself, and not also relit (relight the master, and crop that)."""
    if e["crop"] not in CROPS:
        raise ValueError(f"location '{lid}' has `crop: {e['crop']!r}`: one of {', '.join(CROPS)}")
    z = e.get("zoom")
    if z is not None and (isinstance(z, bool) or not isinstance(z, (int, float))
                          or not ZOOM_RANGE[0] <= z <= ZOOM_RANGE[1]):
        raise ValueError(f"location '{lid}' has `zoom: {z!r}`: how much closer, "
                         f"{ZOOM_RANGE[0]} to {ZOOM_RANGE[1]}")
    if e.get("relight"):
        raise ValueError(f"location '{lid}' has both `crop` and `relight`: relight '{of}' "
                         f"first, and crop the relit one")
    if master.get("crop") is not None:
        raise ValueError(f"location '{lid}' is a crop of '{of}', which is itself a crop (of "
                         f"'{master.get('of')}'): crop '{master.get('of')}' with a larger zoom")


def _crop_defaults(locations: dict) -> None:
    """A crop's description is its master's, and its plate `<id>` beside the master's, when it
    doesn't give its own."""
    for lid, e in locations.items():
        if e.get("crop") is None:
            continue
        master = locations.get(e.get("of")) or {}
        if not e.get("description") and master.get("description"):
            e["description"] = master["description"]
        mp = master.get("plate")
        if not e.get("plate") and isinstance(mp, str) and mp:
            folder = mp[:max(mp.rfind("/"), mp.rfind("\\")) + 1]
            ext = mp[mp.rfind("."):] if "." in mp[len(folder):] else ".png"
            e["plate"] = f"{folder}{lid}{ext}"


def crop_box(width: int, height: int, where: str, zoom: float = ZOOM) -> tuple[int, int, int, int]:
    """(left, top, right, bottom) of `where`'s part of a `width` x `height` picture, `zoom` times
    closer: the same shape as the picture, against its edges or centred between them."""
    w, h = round(width / zoom), round(height / zoom)
    x = {"left": 0, "right": width - w}
    y = {"top": 0, "bottom": height - h}
    parts = where.split("-")
    left = next((x[p] for p in parts if p in x), (width - w) // 2)
    top = next((y[p] for p in parts if p in y), (height - h) // 2)
    return left, top, left + w, top + h


def profile_styles(series_cfg: dict) -> dict[str, dict]:
    """{profile: {"look"?, "lens"?}}: what each of the series config's
    `profiles` adds to its shots' prompts (core.story.parse_story's
    `styles`). `look` is words added to the series look for those shots (a
    flashback's "faded, desaturated, soft halation"); `lens` a `lens:` value.
    ValueError for a lens that isn't one (core.framing.LENSES); the rest of a
    profile is checked where it renders (targets.series_profiles)."""
    from . import framing
    out = {}
    for name, p in (series_cfg.get("profiles") or {}).items():
        if name.startswith("_") or not isinstance(p, dict):
            continue
        st = {}
        if p.get("look") is not None:
            if not isinstance(p["look"], str):
                raise ValueError(f"series.json profile '{name}': look must be text")
            if p["look"].strip():
                st["look"] = p["look"].strip()
        if p.get("lens") is not None:
            lens = framing.lens(p["lens"]) if isinstance(p["lens"], str) else None
            if lens is None:
                raise ValueError(f"series.json profile '{name}': lens {p['lens']!r} must be one "
                                 f"of {', '.join(framing.LENSES)}")
            st["lens"] = lens
        if st:
            out[name] = st
    return out


def location_master(series_cfg: dict, lid: str) -> str:
    """The location an angle is of (`of`), or the location itself; a relit
    angle's is its angle's."""
    locs = series_cfg.get("locations") or {}
    for _ in range(3):                         # a crop of a relit angle is three deep
        of = (locs.get(lid) or {}).get("of")
        if not of:
            break
        lid = of
    return lid


AMBIENCE_DIR = "_amb"              # a bed's folder in the refs folder of its place's plate


def _check_ambience(locations: dict) -> None:
    """A location's `ambience` is words and its `ambience_bed` a relative or absolute path."""
    for lid, e in locations.items():
        for k in ("ambience", "ambience_bed"):
            v = e.get(k)
            if v is not None and (not isinstance(v, str) or not v.strip()):
                raise ValueError(f"location '{lid}' has `{k}: {v!r}`: "
                                 + ("what is heard there, as words (a room tone, the air)"
                                    if k == "ambience" else
                                    "the bed's file, a path like `plate`'s"))


def _has_ambience(e: dict) -> bool:
    return bool(str(e.get("ambience") or "").strip() or str(e.get("ambience_bed") or "").strip())


def default_bed_path(series_cfg: dict, bed: str) -> str:
    """Where a bed with no `ambience_bed` goes: `_amb/<bed>.wav` in the refs folder its
    place's plate is in (`../refs/_bg/x.png` -> `../refs/_amb/<bed>.wav`), else
    `refs/_amb/<bed>.wav` (relative to the series config's folder, as a plate is)."""
    loc = (series_cfg.get("locations") or {}).get(bed) or {}
    plate = str(loc.get("plate") or "").replace("\\", "/")
    if not plate:
        master = (series_cfg.get("locations") or {}).get(location_master(series_cfg, bed)) or {}
        plate = str(master.get("plate") or "").replace("\\", "/")
    head = ""
    if plate.startswith("refs/"):
        head = "refs/"
    elif "/refs/" in plate:
        head = plate[:plate.index("/refs/") + len("/refs/")]
    return f"{head or 'refs/'}{AMBIENCE_DIR}/{bed}.wav"


def ambience_bed_of(series_cfg: dict, lid: str) -> dict | None:
    """The bed a location's shots play over: {"id" (the location whose bed it is: its
    own when it says `ambience` or `ambience_bed`, else its place's, location_master),
    "name", "words" ("" when only a file is named), "path" (as the series config's other
    paths, relative to its folder)}; None when neither the location nor its place has
    one (nothing is automatic)."""
    locs = series_cfg.get("locations") or {}
    e = locs.get(lid)
    if not isinstance(e, dict) or lid.startswith("_"):
        return None
    bed = lid if _has_ambience(e) else location_master(series_cfg, lid)
    be = locs.get(bed)
    if not isinstance(be, dict) or not _has_ambience(be):
        return None
    return {"id": bed, "name": str(be.get("name") or bed),
            "words": " ".join(str(be.get("ambience") or "").split()),
            "path": str(be.get("ambience_bed") or "").strip().replace("\\", "/")
            or default_bed_path(series_cfg, bed)}


def ambience_beds(series_cfg: dict) -> dict[str, dict]:
    """Every bed of the series config, {bed id: ambience_bed_of's dict plus "locations":
    the locations whose shots play over it}, in the series config's order."""
    out: dict[str, dict] = {}
    for lid in series_cfg.get("locations") or {}:
        b = ambience_bed_of(series_cfg, lid)
        if b is not None:
            out.setdefault(b["id"], dict(b, locations=[]))["locations"].append(lid)
    return out


MAX_MEMBERS = 12            # past this it is a crowd: write it as `extras:` or put it in the plate


def members(entry: dict) -> int:
    """How many people a group subject's picture holds (`members:`); 0 for
    anyone else. Safe on an entry that hasn't been through the loader."""
    n = entry.get("members") if isinstance(entry, dict) else None
    return n if isinstance(n, int) and not isinstance(n, bool) and n >= 2 else 0


def members_are(entry: dict) -> str:
    """What a group's members are, as a plural noun (`members_are`: "horses", "geese"): what
    every prompt calls them. "people" when left out ("animals" for a group of animals)."""
    v = entry.get("members_are") if isinstance(entry, dict) else None
    if isinstance(v, str) and v.strip():
        return " ".join(v.split())
    return "animals" if is_animal(entry) else "people"


def is_animal(entry: dict) -> bool:
    """A character that is an animal (`animal: true`): cast and pictured as a character,
    never counted or kept as a person. Safe on an entry that hasn't been through the loader."""
    return (isinstance(entry, dict) and entry.get("animal") is True
            and entry.get("kind", "character") == "character")


def is_person(entry: dict) -> bool:
    """A character that is a person: what the prompts count in frame and keep a face and
    clothes for. Neither a prop, a vehicle nor an animal."""
    return (isinstance(entry, dict) and entry.get("kind", "character") == "character"
            and not is_animal(entry))


def _read_views(subjects: dict) -> None:
    """A character's `views` ({"full" | "medium" | "close" | "side" | "back": a picture}, each one whole
    picture, the shot's framing choosing between them: docs/CHARACTER_VIEWS.md), checked. With
    no `sheet` beside them the widest stands in for it, whole, for what reads one picture."""
    from . import framing
    for sid, e in subjects.items():
        if "views" not in e:
            continue
        views = e["views"]
        if not isinstance(views, dict) or not views:
            raise ValueError(f"subject '{sid}' has `views`: it is an object naming a picture for "
                             f"any of {', '.join(framing.VIEWS)}")
        for k, path in views.items():
            if k not in framing.VIEWS:
                raise ValueError(f"subject '{sid}' has a view '{k}': the views are "
                                 f"{', '.join(framing.VIEWS)}")
            if not isinstance(path, str) or not path.strip():
                raise ValueError(f"subject '{sid}', view '{k}': it names a picture's path")
        if e.get("kind", "character") != "character":
            raise ValueError(f"subject '{sid}' is a {e['kind']} with `views`: only a character "
                             f"has them")
        if not str(e.get("sheet") or "").strip():
            e["sheet"] = views[next(v for v in framing.VIEW_ELSE["full"] if v in views)]
            e["sheet_panels"] = 1


def _check_animals(subjects: dict) -> None:
    """`animal` is true or false, and only on a character: a prop or a vehicle is
    never counted as a person anyway."""
    for sid, e in subjects.items():
        if "animal" not in e:
            continue
        if not isinstance(e["animal"], bool):
            raise ValueError(f"subject '{sid}' has `animal: {e['animal']!r}`: it is true or false")
        if e["animal"] and e.get("kind", "character") != "character":
            raise ValueError(f"subject '{sid}' is a {e['kind']} with `animal: true`: an animal "
                             f"is a character (its sheet and voice are a character's), only "
                             f"never counted as a person")


def _check_groups(subjects: dict) -> None:
    """A group (`members: N`) is a character whose picture is one whole image
    of N people: give it `sheet_panels: 1`, and refuse what can't be one."""
    for sid, e in subjects.items():
        if "members_are" in e and (not isinstance(e["members_are"], str) or not e["members_are"].strip()
                                   or "members" not in e):
            raise ValueError(f"subject '{sid}' has `members_are`: it says what a group's members "
                             f"are (\"horses\"), as words, beside `members`")
        if "members" not in e:
            continue
        n = e["members"]
        if not members(e) or n > MAX_MEMBERS:
            raise ValueError(f"subject '{sid}' has `members: {n!r}`: a group is 2 to "
                             f"{MAX_MEMBERS} people, given as a whole number. A bigger crowd "
                             f"belongs in `extras:` or in the plate")
        if e.get("kind", "character") != "character":
            raise ValueError(f"subject '{sid}' is a {e['kind']} with `members`: only a "
                             f"character can be a group (of people, or of animals with "
                             f"`animal: true`)")
        if int(e.get("sheet_panels") or 1) != 1:
            raise ValueError(f"subject '{sid}' is a group (`members: {n}`) with "
                             f"`sheet_panels: {e['sheet_panels']}`: a group's picture is one "
                             f"whole image of all {n}, never a model sheet")
        e["sheet_panels"] = 1


def _check_required(cfg: dict) -> None:
    """What every target reads out of a series config, checked here so a
    missing one is a sentence about series.json rather than a KeyError raised
    deep in a prompt writer and reported against the script."""
    if not isinstance(cfg.get("series"), dict):
        raise ValueError(
            'series.json needs a `series` block: at least an id and a title, and '
            'optionally fps, width, height and the video target — '
            '"series": {"id": "my_show", "title": "My Show"}')
    if not str(((cfg.get("style") or {}).get("look") or "")).strip():
        raise ValueError(
            'series.json needs `style.look`: one sentence describing how the show is '
            'drawn, which goes into every prompt — '
            '"style": {"look": "a 2D hand-drawn cartoon with flat colors"}')
    for sid, e in cfg["subjects"].items():
        if not str(e.get("name") or "").strip():
            raise ValueError(f"subject '{sid}' needs a `name`: what every prompt calls "
                             f"them, e.g. \"name\": \"Ada\"")
        # a character who is only ever a voice (V.O./O.S.) is never drawn and
        # needs no description -- see "Voices without bodies" in the README
        if not str(e.get("design") or "").strip() and not str(e.get("voice") or "").strip():
            raise ValueError(f"subject '{sid}' needs a `design`: the sentence their "
                             f"reference sheet is drawn from, and the one every prompt "
                             f"that shows them repeats. A character who is only ever a "
                             f"voice needs a `voice` line instead")
    for lid, e in cfg["locations"].items():
        if not str(e.get("description") or "").strip():
            raise ValueError(f"location '{lid}' needs a `description`: the sentence its "
                             f"background plate is drawn from, including the light")


def _split_name(path: str) -> tuple[str, str]:
    """(everything up to and including the last separator, the last segment).
    Both separators whatever the platform: series config paths are written with
    '/' and read on Windows."""
    cut = max(path.rfind("/"), path.rfind("\\"))
    return path[:cut + 1], path[cut + 1:]


def _variant_sheet(vid: str, base_id: str, base_sheet: str) -> str:
    """A variant's own sheet path, from the base's: the base id in the file
    name swapped for the variant's, the folder left alone (one character's
    sheets stay together). ValueError when the name doesn't carry the id."""
    head, name = _split_name(base_sheet)
    if base_id not in name:
        raise ValueError(
            f"subject '{vid}' is a variant of '{base_id}', whose `sheet` "
            f"('{base_sheet}') doesn't have '{base_id}' in its file name, so the "
            f"variant's own path can't be derived from it: give '{vid}' a `sheet`")
    return head + name.replace(base_id, vid, 1)


def _resolve_variants(subjects: dict) -> dict:
    """Materialize every `of:` variant into a complete subject entry (see the
    module docstring). A new dict in the same order; entries without `of` are
    passed through untouched. ValueError names the subject at fault."""
    if not any(v.get("of") for v in subjects.values()):
        return subjects                     # the usual series: nothing to resolve
    out = {}
    for vid, entry in subjects.items():
        base_id = entry.get("of")
        if not base_id:
            out[vid] = entry
            continue
        if base_id == vid:
            raise ValueError(f"subject '{vid}' has `of: {vid}`: `of` names the subject this "
                             f"one is a variant OF, not itself")
        base = subjects.get(base_id)
        if base is None:
            raise ValueError(f"subject '{vid}' has `of: {base_id}`, which is not a subject in "
                             f"series.json ({', '.join(sorted(subjects))})")
        if base.get("of"):
            raise ValueError(f"subject '{vid}' is a variant of '{base_id}', which is itself a "
                             f"variant (of '{base['of']}'): a variant is always a variant of "
                             f"the original subject")
        if not str(entry.get("design") or "").strip():
            raise ValueError(f"subject '{vid}' is a variant of '{base_id}' and needs its own "
                             f"`design`: the wardrobe or state that makes it a variant is "
                             f"exactly what the description has to say")
        kind = entry.get("kind", base.get("kind", "character"))
        if kind != base.get("kind", "character"):
            raise ValueError(f"subject '{vid}' is a {kind} but '{base_id}', the subject it is "
                             f"a variant of, is a {base.get('kind', 'character')}: a variant "
                             f"is the same thing in a different state")
        merged = dict(base)
        merged.pop("sheet", None)           # never inherited: see the module docstring
        if merged.pop("views", None) and entry.get("sheet"):
            merged.pop("sheet_panels", None)    # the base's was about its own pictures
        merged.update(entry)
        merged["kind"] = kind
        if not str(merged.get("sheet") or "").strip():
            base_sheet = str(base.get("sheet") or "").strip()
            if not base_sheet:
                raise ValueError(f"subject '{vid}' is a variant of '{base_id}', which has no "
                                 f"`sheet` to derive one from: give '{vid}' a `sheet`")
            merged["sheet"] = _variant_sheet(vid, base_id, base_sheet)
        out[vid] = merged
    return out


def variant_of(series_cfg: dict) -> dict:
    """{variant id: the id it is a variant of}; empty for a series with none.

    Safe on a series config that hasn't been through the loader (align reads
    the raw JSON, which still has its `_note` strings), so it never assumes an
    entry is an object."""
    return {k: v["of"] for k, v in series_cfg.get("subjects", {}).items()
            if isinstance(v, dict) and v.get("of")}


def subject_ids(series_cfg: dict) -> set[str]:
    return set(series_cfg["subjects"])


def character_ids(series_cfg: dict) -> set[str]:
    """Subjects that can speak (kind defaults to character)."""
    return {k for k, v in series_cfg["subjects"].items()
            if v.get("kind", "character") == "character"}


def _num(value, default, kind):
    """value as `kind`, or the raw value if it doesn't convert (never raises:
    the target validates the series config and reports it in its own words)."""
    if value is None:
        value = default
    try:
        n = kind(value)
    except (TypeError, ValueError):
        return value
    if isinstance(n, float) and n.is_integer():
        return int(n)
    return n


def series_info(series_cfg: dict) -> dict:
    """The episode-level picture format: {fps, width, height} (final pass)."""
    s = series_cfg.get("series", {})
    return {"fps": _num(s.get("fps"), 24, float),
            "width": _num(s.get("width"), 1344, int),
            "height": _num(s.get("height"), 768, int)}
