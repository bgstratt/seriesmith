"""
The MiniMax H3 Ref2VA prompt: the six-section format from the H3 prompt-writing
spec (subject_definitions, summary, retention_analysis, detailed_description,
overall_soundscape, non_diegetic_music).

This is code on purpose (prompt formats are code, everything else
about a target is data). It reads the parser-shaped shot dict compile.py
prepares, with these compile-set keys:

    _subjects      the shot's subjects in slot order (<= the target's subject slots)
    _policy        generate | dub | dub_keep_foley | clone
    _audio_ref     True unless the policy is generate
    _retention     fully_copy | partially_copy | reference | ""

and two that only a render-anyway recompile sets (compile.compile_without),
for a shot whose reference files are missing:

    _unreferenced  on-screen subjects with no picture: named and described in
                   words, never given a <Subject N> / <Picture N>
    _no_plate      the plate is missing: the location is described in words,
                   and nothing mentions the plate's <Picture N>

Neither is set by a build, so built prompts are exactly what they always were.

Stdlib only.
"""
from __future__ import annotations

from seriesmith.core import framing
from seriesmith.core.series_config import is_animal, is_person, members, members_are
from seriesmith.targets.prose import clause, delivery_phrase, join_and as _and  # noqa: F401


COUNT_WORDS = {2: "two", 3: "three", 4: "four", 5: "five", 6: "six"}


def _count(n: int) -> str:
    return COUNT_WORDS.get(n, str(n))


class Speakers:
    """The speakers of one generation: their (Sx) ids, by the order of the
    actual vocal events (off-screen voices too: they speak, so they need one),
    and how each is named where they speak. A multishot group shares one
    register across its shots (docs/MULTISHOT.md), so a person keeps one id."""

    def __init__(self, shots: list[dict], book: dict, subj: dict, unref: list[str]):
        self.book, self.subj, self.unref = book, subj, unref
        self.spoken: list[str] = []
        for shot in shots:
            for d in shot["dialogue"]:
                if d["who"] not in self.spoken:
                    self.spoken.append(d["who"])
        self.spk = {c: f"(S{i + 1})" for i, c in enumerate(self.spoken)}
        self.introduced: set[str] = set()

    def label(self, who: str) -> str:
        """<Subject N> for anyone on screen; a voice description otherwise.

        H3's spec asks that a speaker's vocal identity — timbre, pitch, rate —
        be established the first time they speak. That matters most when no
        audio reference is fed at all: without it the model picks a voice with
        nothing to go on, and picks a different one next shot. So the series config's
        `voice` line rides along on each speaker's FIRST line in a shot and is
        dropped after, which keeps later lines from getting noisy.

        A speaker with no visual reference is identified by a voice description
        followed by (Sx), never by an invented Subject.
        """
        book, subj, unref, spk = self.book, self.subj, self.unref, self.spk
        first = who not in self.introduced
        self.introduced.add(who)
        voice = (book[who].get("voice") or "").strip()
        if who in subj:
            if first and voice:
                return f"{subj[who]}, with a voice that is {voice}, {spk[who]}"
            return f"{subj[who]} {spk[who]}"
        if who in unref:
            name = book[who].get("name", who)
            if first and voice:
                return f"{name}, with a voice that is {voice}, {spk[who]}"
            return f"{name} {spk[who]}"
        if first and voice:
            return f"An off-screen voice that is {voice} {spk[who]}"
        return f"The same off-screen voice {spk[who]}"


# what each of a character's `views` shows (docs/CHARACTER_VIEWS.md)
VIEW_WORDS = {"full": "a three-quarter view of the whole body",
              "medium": "a view from the waist up",
              "close": "a head-and-shoulders facial close-up",
              "side": "a side view of the whole body, in profile",
              "back": "a view of the whole body from behind"}


def subject_defs(book: dict, subjects: list[str], subj: dict, pic: dict, unref: list[str],
                 extras: str, panels: int, panel_view: str, scope: str = "shot",
                 view_of: dict | None = None) -> list[str]:
    """subject_definitions' lines for the subjects (after its header line):
    each one's picture and styling, those with no picture in words, then who
    is in frame, counted once. `scope` is what the count is about: "shot", or
    "video" for a multishot group (docs/MULTISHOT.md). `view_of` is {subject: which of
    their `views` is sent}."""
    # A reference image containing more than one figure gets drawn as more than
    # one person. One panel = one figure = one character on screen.
    #
    # The count of people in the SHOT is a separate statement, made once, at
    # the end of subject_definitions. It used to ride along on this clause, so every
    # character in a two-hander was defined with the sentence "Exactly one
    # person appears in this shot" — one contradiction per subject, in exactly
    # the shots where H3 resolves a contradiction by duplicating a referenced
    # character.
    if panels == 1:
        vname = ("a head-and-shoulders facial close-up" if panel_view == "face"
                 else "a three-quarter view of the whole body")
        ref_clause = (f"a single reference image of ONE character, {vname}. "
                      f"Exactly one character appears in that image.")
    else:
        views = ("four views (three-quarter body, side profile, back view, and a facial "
                 "close-up)" if panels == 4 else
                 "two views (three-quarter body and a facial close-up)")
        ref_clause = (f"a character model sheet showing the SAME single character in "
                      f"{views}.")

    # ---- subject_definitions ------------------------------------------------
    defs: list[str] = []
    # a character whose picture is one whole image (`sheet_panels: 1`, a
    # supplied portrait rather than a model sheet) is sent uncropped
    whole = ("a single reference image of ONE character, the whole picture of them. "
             "Exactly one character appears in that image.")
    # A group (`members: N`) is the one subject whose picture SHOULD hold more
    # than one figure. Said outright -- N different people, each once -- the
    # model reads the extra figures as the group rather than as duplicates.
    group = {s: members(book[s]) for s in subjects if members(book[s])}

    def scale(s: str) -> str:
        # how big they are beside the others (`scale`, the variant's or its subject's): a sheet
        # fills its frame whatever the character's size, so a squirrel's came out person-sized
        e = book[s]
        said = str(e.get("scale") or (book.get(e.get("of") or "") or {}).get("scale") or "").strip().rstrip(".")
        return f" Beside the others, {e['name']} is {said}." if said else ""

    def identity(s: str) -> str:
        # what the picture alone doesn't hold against the model's own idea of
        # such a character (`identity`, the variant's or its subject's): a
        # green-skinned witch's sheet came out glamour-faced, tattoo gone, and
        # on four panels with no words pale-skinned (Ballroom ep02 sh060). The
        # rest of the design stays out (above): only this line goes in.
        e = book[s]
        said = str(e.get("identity") or (book.get(e.get("of") or "") or {}).get("identity")
                   or "").strip()
        return f" Preserve the exact reference styling: {clause(said)}." if said else ""

    for s in subjects:
        e = book[s]
        if s in group:
            n = _count(group[s])
            defs.append(
                f"{subj[s]} is {e['name']}, defined by {pic[s]} — a single reference image of "
                f"a GROUP of {n} different {members_are(e)}, the whole picture of them. Exactly {n} "
                f"{members_are(e)} appear in that image, each a distinct individual, and none of them "
                f"is ever drawn twice. Preserve the exact reference styling: "
                f"{clause(e['design'])}.{scale(s)}")
        elif e.get("kind", "character") == "character":
            # The picture is the character: their design in words as well had H3
            # draw what it lists whether the framing has room or not (a close-up
            # on a gurney grew a second pair of legs in the jeans and bracelet the
            # design named), and leaving it out lost nothing the sheet shows.
            picture = whole if int(e.get("sheet_panels") or 0) == 1 else ref_clause
            if (view_of or {}).get(s):
                picture = (f"a single reference image of ONE character, {VIEW_WORDS[view_of[s]]}. "
                           f"Exactly one character appears in that image.")
            if is_animal(e):
                # an animal's picture is one animal, never a character with a face and clothes
                # to keep: counted as one, a rider's horse grew two men into the shot
                picture = (picture.replace("a character model sheet", "an animal model sheet")
                           .replace("character", "animal"))
            defs.append(f"{subj[s]} is {e['name']}, defined by {pic[s]} — {picture}"
                        f"{identity(s)}{scale(s)}")
        else:
            # A prop's picture fills its frame too: a dish pan came out half the fridge's height in a
            # wide shot, and inches in its design didn't shrink it. Its `scale` says its size apart
            # from the picture.
            size = scale(s)
            if size:
                size = " The picture shows how it looks, not how big it is:" + size.replace(" Beside", " beside", 1)
            defs.append(
                f"{subj[s]} is {e['name']}, defined by {pic[s]} — a single reference image "
                f"of the object on a plain background. Preserve its exact design, colors "
                f"and proportions: {clause(e['design'])}.{size}")
    for s in unref:
        e = book[s]
        defs.append(f"{e['name']} has no reference image and is drawn from this "
                    f"description: {clause(e['design'])}.")
    # Who is in frame, counted once and by name. "Character", not "person":
    # this pipeline's casts include a talking terrier and a raccoon, and the
    # reference clause above already calls a subject ONE character. A reference image containing
    # more than one figure gets drawn as more than one person, and a prompt
    # that names two subjects while insisting on one person in frame is the
    # same failure from the other end: H3 settles it by duplicating somebody.
    # `extras:` drops the count — a crowd has no number — and keeps the part
    # that matters, that the named people appear once each and the rest look
    # nothing like them.
    people = [subj[s] for s in subjects if is_person(book[s])]
    people += [book[s].get("name", s) for s in unref if is_person(book[s])]
    # Animals are counted apart from the people (`animal: true`): "exactly two characters,
    # each with their own face and clothes" for Percival and his warhorse had H3 add two
    # riders to a one-man shot (The First Oath ep02 sh3390).
    beasts = [s for s in subjects if is_animal(book[s])]
    beasts_unref = [s for s in unref if is_animal(book[s])]
    group = {s: n for s, n in group.items() if not is_animal(book[s])}
    if group:
        # each group counted as its members, so the total is the number of
        # people actually in frame (extras aside)
        parts = [f"the {_count(group[s])} members of {subj[s]}" if s in group else subj[s]
                 for s in subjects if is_person(book[s])]
        parts += [book[s].get("name", s) for s in unref if is_person(book[s])]
        total = sum(group.get(s, 1) for s in subjects if is_person(book[s]))
        total += sum(1 for s in unref if is_person(book[s]))
        if extras:
            defs.append(f"{_and(parts)} each appear exactly once in this {scope}. The other "
                        f"people in frame are {extras}: unnamed background figures, strangers "
                        f"each with their own face, build and clothes.")
        else:
            defs.append(f"Exactly {_count(total)} characters appear in this {scope}: "
                        f"{_and(parts)}. Each appears exactly once, each with their own face "
                        f"and clothes.")
    elif people and extras:
        defs.append(f"{_and(people)} {'appears' if len(people) == 1 else 'each appear'} "
                    f"exactly once in this {scope}. The other people in frame are {extras}: "
                    f"unnamed background figures, strangers each with their own face, build "
                    f"and clothes.")
    elif len(people) == 1:
        defs.append(f"Exactly one character appears in this {scope}: {people[0]}.")
    elif people:
        defs.append(f"Exactly {_count(len(people))} characters appear in this {scope}: "
                    f"{_and(people)}. They are different characters, each with their own "
                    f"face and clothes.")
    elif extras:
        # no one named, only props or vehicles: the extras are the only people,
        # and with no count to replace they were left out altogether
        defs.append(f"The people in frame are {extras}: unnamed background figures.")
    if beasts or beasts_unref:
        herd = {s: members(book[s]) for s in beasts if members(book[s])}
        parts = [f"the {_count(herd[s])} {members_are(book[s])} of {subj[s]}" if s in herd
                 else subj[s] for s in beasts]
        parts += [book[s].get("name", s) for s in beasts_unref]
        n = sum(herd.get(s, 1) for s in beasts) + len(beasts_unref)
        defs.append(f"{'Exactly one animal appears' if n == 1 else f'Exactly {_count(n)} animals appear'}"
                    f" in this {scope}: {_and(parts)}."
                    f"{'' if n == 1 else ' Each appears exactly once.'}")
    return defs


def framing_sentence(shot: dict, subjects: list[str], subj: dict, unref: list[str], book: dict,
                     bg_subj: str, env: str, no_plate: bool) -> tuple[str, str]:
    """(who is in frame, the sentence that opens the shot's description): its
    framing in words, and only as much of the place as that framing shows."""
    close = framing.family(shot["size"]) == "close"
    frame = framing.article(framing.term(shot["size"]))
    ext = framing.extent(shot["size"])
    held = "" if not ext else (f" {ext}" if ext.startswith("from") else f", {ext}")
    who = _and([subj[s] for s in subjects] + [book[s].get("name", s) for s in unref])
    place = env if no_plate else f"{bg_subj}, {env}"
    # the place by its plate and the description's first clause: what a medium names it by,
    # and an insert's detail -- the room's whole inventory there is drawn, a wide behind the detail
    named = env if no_plate else f"{bg_subj}, {env.split(',')[0].strip()}"
    wide = framing.family(shot["size"]) == "wide"
    if close:
        fill = "" if ext and not ext.startswith("from") else ", filling most of the frame"
        # A close-up's or an extreme close-up's background is the plate cropped tight and out of
        # focus, not a place to draw: the room's whole description would ask for the room, so
        # with a plate it is named by its picture and the description's first clause, as a
        # medium names it. Its colours and light are the plate's: told only "soft bokeh", an
        # insert of a prop or a part of someone took the sheet's plain backdrop instead (2026-11-17).
        if framing.canonical(shot["size"]) in ("ecu", "cu"):
            soft = (f"a tightly cropped portion of {env if no_plate else named}, softly out of focus, "
                    f"its colors and light as they are in the plate")
        else:
            soft = f"a magnified, softly focused part of {place}, recognizably the same place"
        where = (f"{frame} frames {who}{held}{fill}. Behind them, the frame "
                 f"is filled by {soft}; the rest of the space lies "
                 f"outside the frame." if who else
                 f"{frame} holds on a detail of {named}; the rest of the space lies outside "
                 f"the frame.")
    elif wide:
        where = (f"{frame} takes in {place}, with {who} in it{held}." if who else
                 f"{frame} takes in {place}.")
    else:
        # A medium names the place by its plate alone: its definition already describes it, and
        # the description's inventory said again here ("two machines, a water fountain and a
        # trash can") is drawn, which takes a wide (docs/KEYFRAME_FRAMING.md, 2026-11-12).
        where = (f"{frame} frames {who}{held} in {named}, showing the part of the space directly "
                 f"behind them." if who else f"{frame} frames {place}.")
    return who, where


def dialogue_lines(shot: dict, speaker_label, subj: dict, copying: bool) -> list[str]:
    """The shot's lines, each `<label>, <how it's said>, says, <d>[English] ...</d>`. "says" is
    the last thing before the words: told after it, how a line is said gets read aloud as part
    of it (a V.O. "on the truck radio"), or an off-screen line goes to whoever is on screen.
    The line's note comes last of how, as its delivery: said first, "a booming movie-trailer
    voice" read as who the voice is, and the sample's own delivery won."""
    desc: list[str] = []
    for d in shot["dialogue"]:
        mode = d.get("mode", "")
        how = []
        if mode == "vo":
            how.append("in an off-screen voiceover")
        elif mode == "os":
            how.append("from off-screen, outside the frame")
        if copying:
            how.append("in the recorded voice from <Audio 1>")
        if d["delivery"]:
            how.append(delivery_phrase(d["delivery"]))
        label = speaker_label(d["who"])
        lead = f"{label}, {', '.join(how)}," if how else label
        line = f"{lead} says{':' if mode else ','} <d>[English] {d['line']}</d>"
        # only when the speaker is visible: it stops H3 animating an on-screen mouth over narration
        if mode == "vo" and d["who"] in subj:
            line += " while their lips remain completely closed."
        desc.append(line)
    return desc


def object_moves(e: dict, people: bool) -> str:
    """How an object's retention line says it moves. "Handled" only where someone in the shot
    can handle it: said of a bicycle or a truck in a shot with nobody in it, it drew an
    animator's hand into the frame, moving a model on a miniature set."""
    if e.get("kind") == "vehicle":
        return "while it moves naturally"
    return "while it is handled and moved naturally" if people else "while it moves as the action describes"


def animal_retention(subject: str, e: dict, pic: str, where: str) -> str:
    """An animal's retention line (`animal: true`): its coat, markings and build kept, and
    nothing a person keeps (facial identity, hairstyle, wardrobe), which drew riders onto a horse."""
    n = members(e)
    if n:
        return (f"{subject} (appears in {where}): fully_preserved - each of the {_count(n)} "
                f"{members_are(e)} keeps the coat, markings, build and colors it has in {pic}, "
                f"and the group stays exactly {_count(n)} {members_are(e)}, while allowing "
                f"natural movement and positions.")
    return (f"{subject} (appears in {where}): fully_preserved - the animal's coat, markings, "
            f"build, colors and any tack are retained from {pic} while allowing natural movement.")


def subject_pictures(subjects: list[str], plate_slot: str) -> dict[str, str]:
    """Each subject's <Picture N>, in order, past the plate's number: with the
    plate <Picture 4>, the fourth subject is <Picture 5>."""
    plate = int(plate_slot.split()[-1])
    return {s: f"<Picture {i + 1 if i + 1 < plate else i + 2}>" for i, s in enumerate(subjects)}


def build_prompt(shot: dict, seq: dict, series_cfg: dict, panels: int,
                 panel_view: str = "body", plate_slot: str = "Picture 4",
                 view_of: dict | None = None) -> list[str]:
    """Ref2VA six-section prompt.

    The subject slots (1-3 and 5-9) carry the shot's subjects -- characters
    first, then props and vehicles, in script order. `plate_slot` (4) always
    carries the location plate. The
    background is written as a proper <Subject> sourced from that <Picture>,
    because H3's spec lists scenes and environments as Subject content; a bare
    <Picture N> means "use this exact frame as a keyframe", which is not what a
    location plate is for.
    """
    book = series_cfg["subjects"]
    look = clause(series_cfg["style"]["look"])
    loc = series_cfg["locations"][shot.get("plate") or seq["location_key"]]
    env = clause(loc["description"])

    subjects = shot["_subjects"]                      # ordered, <= the subject slots
    subj = {s: f"<Subject {i + 1}>" for i, s in enumerate(subjects)}
    pic = subject_pictures(subjects, plate_slot)
    bg_subj = f"<Subject {len(subjects) + 1}>"
    unref = list(shot.get("_unreferenced") or [])     # render anyway only
    no_plate = bool(shot.get("_no_plate"))            # render anyway only

    speakers = Speakers([shot], book, subj, unref)
    spoken, spk, speaker_label = speakers.spoken, speakers.spk, speakers.label

    extras = (shot.get("extras") or "").strip()
    group = {s: members(book[s]) for s in subjects if members(book[s])}
    defs = ["subject_definitions:"] + subject_defs(book, subjects, subj, pic, unref, extras,
                                                     panels, panel_view, view_of=view_of)
    if not no_plate and framing.canonical(shot["size"]) in ("ecu", "cu"):
        # A close-up's background is the plate out of focus: the location's
        # description (its fireplace, its stairs) and "the layout ... of the
        # space" were drawn as a sharp room behind the face, so neither is said.
        # It is still the background, its colours, light and shapes: "only soft
        # color and light" lost to a sheet's plain backdrop (2026-11-17).
        defs.append(
            f"{bg_subj} is the background, defined by <{plate_slot}> — a tightly cropped, "
            f"magnified portion of the location directly behind the subject, softly out of "
            f"focus. It is the background in every frame: its colors, light and soft shapes, blurred.")
    elif not no_plate:
        defs.append(
            f"{bg_subj} is the location, defined by <{plate_slot}> — a background plate of {env}. "
            f"It establishes the layout, color palette, lighting direction and depth of the "
            f"space, not a fixed camera framing.")
    # Audio references. dub/dub_keep_foley feed ONE clip -- the slice of the
    # recorded mix, which already contains every voice in the shot. clone feeds
    # one timbre sample PER SPEAKER, because there is no mix to slice and each
    # character's voice has to come from their own sample. Getting this wrong
    # voices the second speaker from the first speaker's sample.
    retention = shot.get("_retention", "")
    copying = retention in ("fully_copy", "partially_copy")

    def voice_owner(who: str) -> str:
        if who in subj:
            return f"{subj[who]} {spk[who]}"
        if who in unref:
            return f"{book[who].get('name', who)} {spk[who]}"
        v = (book[who].get("voice") or book[who].get("name", "a speaker")).strip()
        return f"an off-screen voice that is {v} {spk[who]}"

    if shot["_policy"] in ("dub", "dub_keep_foley"):
        if copying:
            owners = ", ".join(voice_owner(w) for w in spoken)
            defs.append(
                f"<Audio 1> is the recorded dialogue for this shot, spoken by {owners}; "
                f"its exact words, voices and timing are reused.")
        else:
            defs.append(
                "<Audio 1> is the voice and timing reference for the spoken lines below.")
    elif shot["_policy"] == "clone":
        for i, who in enumerate(spoken, start=1):
            defs.append(
                f"<Audio {i}> is the voice-timbre reference for {speaker_label(who)}.")

    # ---- summary ------------------------------------------------------------
    tasks = ["reference generation"] + (
        (["audio reuse"] if copying else ["audio reference"]) if shot.get("_audio_ref") else [])
    # the action's first sentence, as a multishot's beats are: cut at a length
    # it ended mid-word
    summary = f"summary:\n[{' + '.join(tasks)}] {_beat(shot)}"

    # ---- retention_analysis -------------------------------------------------
    ret = ["retention_analysis:"]
    people = any(is_person(book[s]) for s in subjects) or any(is_person(book[s]) for s in unref)
    for s in subjects:
        e = book[s]
        if is_animal(e):
            ret.append(animal_retention(subj[s], e, pic[s], "[Shot 1]"))
        elif s in group:
            ret.append(
                f"{subj[s]} (appears in [Shot 1]): fully_preserved - each of the "
                f"{_count(group[s])} {members_are(e)} keeps the facial identity, hairstyle, body "
                f"proportions, wardrobe and colors they have in {pic[s]}, and the group stays "
                f"exactly {_count(group[s])} {members_are(e)}, while allowing natural poses, positions "
                f"and expressions.")
        elif e.get("kind", "character") == "character":
            ret.append(
                f"{subj[s]} (appears in [Shot 1]): fully_preserved - facial identity, "
                f"hairstyle, body proportions, wardrobe and colors are retained from "
                f"{pic[s]} while allowing natural poses and expressions.")
        else:
            ret.append(
                f"{subj[s]} (appears in [Shot 1]): fully_preserved - the object's design, "
                f"colors, materials and proportions are retained from {pic[s]} "
                f"{object_moves(e, people)}.")
    # The environment marker scales with framing. Declaring partially_preserved
    # on a close-up over-weights a plate that occupies a small fraction of the
    # frame, and the plate then competes with the subject sheets for influence
    # in exactly the shots where identity matters most — the symptom being the
    # whole location rendered behind a face that should fill frame.
    #
    # But a close-up told to keep only the plate's colour loses to the sheet:
    # the sheet's plain studio backdrop becomes the background, the room
    # dissolves, and the sheet's pose comes with it. So a close-up keeps the
    # plate as a magnified crop -- the part of the room right behind the
    # subject, at close range -- and says the sheet's backdrop is not it.
    # A close-up or an extreme close-up keeps that crop too, but blurred into
    # bokeh, its objects no longer to be drawn (the description says the same).
    close = framing.family(shot["size"]) == "close"
    if no_plate:
        pass
    elif framing.canonical(shot["size"]) in ("ecu", "cu"):
        ret.append(
            f"{bg_subj} (appears in [Shot 1]): partially_preserved - the background is a "
            f"tightly cropped, zoomed-in part of the location directly behind the subject: its "
            f"color palette, lighting and soft shapes are retained at close range, softly out "
            f"of focus, while the rest of the space falls outside the frame.")
    elif close:
        ret.append(
            f"{bg_subj} (appears in [Shot 1]): partially_preserved - the background is a "
            f"zoomed-in crop of the location: the surfaces, objects, color palette and "
            f"lighting direction directly behind the subject are retained at close range, "
            f"while the rest of the space falls outside the frame.")
    else:
        ret.append(
            f"{bg_subj} (appears in [Shot 1]): partially_preserved - the layout, color palette "
            f"and lighting direction of the location are retained while the camera framing and "
            f"visible portion of the space differ from the plate.")
    if shot.get("_audio_ref"):
        # Only claim the reference drives mouth movement when someone visible is
        # actually speaking on screen. On a pure-voiceover shot that phrasing
        # invites H3 to lip-sync a character who is not talking.
        on_screen_speech = any(not d.get("mode") and d["who"] in subj
                               for d in shot["dialogue"])
        sync = ""
        if on_screen_speech:
            movers = [subj[d["who"]] for d in shot["dialogue"]
                      if not d.get("mode") and d["who"] in subj]
            movers = list(dict.fromkeys(movers))
            others = any(d.get("mode") or d["who"] not in subj for d in shot["dialogue"])
            sync = (f", and the mouth movement of {' and '.join(movers)} is synchronized "
                    + ("only to their own lines in it" if others or len(movers) > 1
                       else "to its speech"))
        if retention == "fully_copy":
            ret.append(f"<Audio 1>: fully_copy - <Audio 1> is reused 1:1 as the target "
                       f"video's complete final audio track{sync}.")
        elif retention == "partially_copy":
            ret.append(f"<Audio 1>: partially_copy - the dialogue of <Audio 1> is copied "
                       f"exactly in words, voices and timing{sync}; the ambience and action "
                       f"sounds described below are added around it.")
        elif shot["_policy"] == "clone":
            for i, who in enumerate(spoken, start=1):
                # a line with a note: its delivery is the line's, the sample's only its timbre
                noted = any(d["who"] == who and d.get("delivery") for d in shot["dialogue"])
                ret.append(
                    f"<Audio {i}>: reference - {spk[who]} follows its voice timbre without "
                    f"copying the original signal, and speaks each line with the delivery the "
                    f"dialogue gives it." if noted else
                    f"<Audio {i}>: reference - {spk[who]} follows its voice timbre and "
                    f"delivery without copying the original signal.")
        else:
            ret.append(
                "<Audio 1>: reference - its vocal delivery, phrasing and timing guide the "
                + ("performance and mouth movement " if on_screen_speech
                   else "delivery and timing of the spoken lines ")
                + "without copying the original signal.")

    # ---- detailed_description ----------------------------------------------
    # The shot opens on its framing, in words: H3 gets framing no other way
    # (`size` otherwise only picks the plate marker and the sheet panels), and
    # camera movement doesn't imply it. Then only as much of the location as
    # that framing shows: the space around the subjects on a wide, the part
    # behind them on a medium, and on a close-up a magnified, soft slice of
    # it -- never the sheet's studio backdrop (see the marker above).
    desc = ["detailed_description:", f"The target video is {look}."]
    # The in-between sizes add what the frame holds ("from the chest up"), so
    # a framing H3's guide doesn't name (cowboy, full, extreme wide) still
    # reads; close-up, medium shot and wide shot say it with the name alone.
    who, where = framing_sentence(shot, subjects, subj, unref, book, bg_subj, env, no_plate)
    body = f"[Shot 1] {where} {shot['action']}"
    cam = framing.orbit(shot.get("camera", "").strip(), who)
    body += f" The camera {cam}." if cam else " The camera holds a static shot with fixed composition."
    desc.append(body)
    desc += dialogue_lines(shot, speaker_label, subj, copying)
    if shot.get("text"):
        desc.append(f'Visible on-screen text reads "{shot["text"]}".')

    sound = shot.get("sound", "").strip() or (
        "Continuous room tone and environmental ambience with synchronized physical action sounds")
    if retention == "fully_copy":
        sound = ("the only audio is the copied dialogue track from <Audio 1>; no ambience, "
                 "effects or music are added")
    elif retention == "partially_copy":
        sound = f"{sound[0].lower() + sound[1:]}, laid under the copied dialogue from <Audio 1>"
    music = shot.get("music", "").strip() or "N/A"

    return ["\n".join(defs), summary, "\n".join(ret), "\n".join(desc),
            f"overall_soundscape: {sound[0].upper() + sound[1:]}.",
            f"non_diegetic_music: {music}"]


def _beat(shot: dict) -> str:
    """A shot's action for the summary: its first sentence after the words its
    action opens with (a profile's look, then the `lens:` sentence, story.py)."""
    action = shot["action"] or "A held moment."
    for name in framing.LENSES:
        lead = framing.lens_sentence(name)
        at = action.find(lead)
        if at != -1:
            action = action[at + len(lead):].lstrip()
            break
    # a time of day the action opens with ("Night.") isn't the beat: it runs
    # on into the sentence after it
    sentences = action.split(". ")
    first, rest = sentences[0], sentences[1:]
    while rest and len(first.split()) < 4:
        first += ". " + rest.pop(0)
    first = first.rstrip(".")
    return f"{first}." if first else "A held moment."


def timecode(seconds: float) -> str:
    """H3's cut time, MM:SS.mmm."""
    return f"{int(seconds // 60):02d}:{seconds % 60:06.3f}"


def build_multishot_prompt(group: dict, shots: list[dict], seq: dict, series_cfg: dict,
                           panels: int, starts: list[float],
                           plate_slot: str = "Picture 4") -> list[str]:
    """The six sections for a `continuous: multishot` group (docs/MULTISHOT.md):
    one generation, its description a `[Shot N]` section per shot of the group,
    each after the first opened by its cut time (`starts`, seconds), as H3's
    spec writes a multi-shot video.

    `group` carries what the compile settled for the whole generation:
    `_subjects` (every shot's subjects, each person once, in slot order),
    `_unreferenced`, `_no_plate`, `plate` (the first shot's) and `_sent_of`
    ({subject id named in a shot: the subject sent for that person}, so a
    wardrobe variant named in a later shot is drawn from the picture sent).
    The shots are the parser-shaped dicts of the group's shots, in order."""
    book = series_cfg["subjects"]
    look = clause(series_cfg["style"]["look"])
    head_key = group.get("plate") or seq["location_key"]
    env = clause(series_cfg["locations"][head_key]["description"])
    subjects = group["_subjects"]
    sent_of = group.get("_sent_of") or {}
    subj = {s: f"<Subject {i + 1}>" for i, s in enumerate(subjects)}
    pic = subject_pictures(subjects, plate_slot)
    bg_subj = f"<Subject {len(subjects) + 1}>"
    unref = list(group.get("_unreferenced") or [])
    no_plate = bool(group.get("_no_plate"))
    # each shot's people and lines under the ids the generation knows them by
    shots = [dict(sh, cast=[sent_of.get(c, c) for c in sh["cast"]],
                  props=[sent_of.get(p, p) for p in sh["props"]],
                  dialogue=[dict(d, who=sent_of.get(d["who"], d["who"])) for d in sh["dialogue"]])
             for sh in shots]
    speakers = Speakers(shots, book, subj, unref)
    n = len(shots)

    extras = "; ".join(dict.fromkeys((sh.get("extras") or "").strip() for sh in shots
                                     if (sh.get("extras") or "").strip()))
    defs = ["subject_definitions:"] + subject_defs(book, subjects, subj, pic, unref, extras,
                                                     panels, "body", scope="video",
                                                     view_of=group.get("_views"))
    if not no_plate:
        defs.append(
            f"{bg_subj} is the location, defined by <{plate_slot}> — a background plate of {env}. "
            f"It establishes the layout, color palette, lighting direction and depth of the "
            f"space, not a fixed camera framing.")

    beats = " ".join(f"[Shot {i + 1}] {_beat(sh)}" for i, sh in enumerate(shots))
    summary = f"summary:\n[reference generation] A scene in {_count(n)} shots. {beats}"

    def where_in(s: str) -> str:
        return ", ".join(f"[Shot {i + 1}]" for i, sh in enumerate(shots)
                         if s in sh["cast"] or s in sh["props"])

    ret = ["retention_analysis:"]
    for s in subjects:
        e = book[s]
        # anyone in a shot it's in, to handle it
        people = any(sh["cast"] for sh in shots if s in sh["props"])
        if is_animal(e):
            ret.append(animal_retention(subj[s], e, pic[s], where_in(s)))
        elif e.get("kind", "character") == "character":
            ret.append(f"{subj[s]} (appears in {where_in(s)}): fully_preserved - facial identity, "
                       f"hairstyle, body proportions, wardrobe and colors are retained from "
                       f"{pic[s]} while allowing natural poses and expressions.")
        else:
            ret.append(f"{subj[s]} (appears in {where_in(s)}): fully_preserved - the object's "
                       f"design, colors, materials and proportions are retained from {pic[s]} "
                       f"{object_moves(e, people)}.")
    on_plate = [i for i, sh in enumerate(shots)
                if (sh.get("plate") or seq["location_key"]) == head_key
                or framing.canonical(sh["size"]) in ("ecu", "cu")]
    if not no_plate:
        ret.append(f"{bg_subj} (appears in {', '.join(f'[Shot {i + 1}]' for i in on_plate)}): "
                   f"partially_preserved - the layout, color palette and lighting direction of the "
                   f"location are retained while the camera framing and visible portion of the "
                   f"space change from shot to shot.")

    desc = ["detailed_description:", f"The target video is {look}."]
    for i, sh in enumerate(shots):
        own = [s for s in subjects if s in sh["cast"] or s in sh["props"]]
        key = sh.get("plate") or seq["location_key"]
        if key == head_key or framing.canonical(sh["size"]) in ("ecu", "cu"):
            # a close-up on another plate is a blurred crop of the plate sent:
            # the room behind a face, as on a single close-up
            _, where = framing_sentence(sh, own, subj, [], book, bg_subj, env, no_plate)
        else:
            # a wider shot of another place than the plate sent: in words
            other = clause(series_cfg["locations"][key]["description"])
            _, where = framing_sentence(sh, own, subj, [], book, bg_subj, other, True)
        lead = "[Shot 1]" if i == 0 else f"[Shot {i + 1}] At {timecode(starts[i])}, the shot cuts."
        body = f"{lead} {where} {sh['action']}"
        cam = framing.orbit((sh.get("camera") or "").strip(), _and([subj[s] for s in own]))
        body += f" The camera {cam}." if cam else " The camera holds a static shot with fixed composition."
        desc.append(body)
        desc += dialogue_lines(sh, speakers.label, subj, False)
        if sh.get("text"):
            desc.append(f'Visible on-screen text reads "{sh["text"]}".')

    sounds = list(dict.fromkeys((sh.get("sound") or "").strip().rstrip(".") for sh in shots
                                if (sh.get("sound") or "").strip()))
    sound = "; then ".join(sounds) or (
        "Continuous room tone and environmental ambience with synchronized physical action sounds")
    music = next(((sh.get("music") or "").strip() for sh in shots if (sh.get("music") or "").strip()),
                 "N/A")
    return ["\n".join(defs), summary, "\n".join(ret), "\n".join(desc),
            f"overall_soundscape: {sound[0].upper() + sound[1:]}.",
            f"non_diegetic_music: {music}"]
