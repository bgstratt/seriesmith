"""
minimax_music3: MiniMax Music 3 (target.json beside this file). Its caption is three parts,
as ComfyUI's audio_minimax_music_3 template writes them: Global Metadata (the cue's head with
the tempo in words, and the script's music: notes as its mood), Vocal Details (a song's
singers are the ones its style names), and Arrangement (a line per section, under the tag its
lyrics carry, so each section's direction lands on that section: told as one run-on story, a
song's bridge kept no direction of its own). Its lyrics are the sections as its own tags (the
only thing it follows as structure, its template says), a song's sections with their lines.
A score cue's lyrics are the tags alone: empty lyrics end a take early and leak a voice, the
tags alone reach the length asked (docs/SOUND.md "Measured: MiniMax Music 3 and
Magenta RealTime 2").

Stdlib only.
"""
from __future__ import annotations

from seriesmith.targets.music import common as C

NO_VOICE = ("None. Purely instrumental throughout: no vocals, no singing, no humming, no choir, "
            "no spoken words.")
VOICE = ("Every word sung clearly, by the voices the style above names; where it names more "
         "than one, they trade the lines as the arrangement says.")


def lyrics(cue: dict) -> str:
    out = []
    for s in cue.get("sections") or []:
        out.append(f"[{_tag(s)}]")
        if cue.get("kind") == "song":
            out += [ln.strip() for ln in (s.get("lyrics") or "").splitlines() if ln.strip()]
    return "\n".join(out) or "[intro]\n[outro]"


def _tag(s: dict) -> str:
    return " ".join((s.get("name") or "section").split()).lower()


def arrangement(cue: dict) -> str:
    """The sections in order, a line each under its lyrics tag, with its energy:
    "[bridge] quiet, building to moderate: the band pulls back to piano"."""
    out = []
    for s in cue.get("sections") or []:
        a, b = C.level(s.get("from", 3)), C.level(s.get("to", s.get("from", 3)))
        lv = lambda x: C.LEVELS[x].split(",")[0]
        how = lv(a) if a == b else f"{lv(a)}, {'building' if b > a else 'falling'} to {lv(b)}"
        words = " ".join((s.get("words") or "").split()).strip(" ,.")
        out.append(f"[{_tag(s)}] {how}" + (f": {words}." if words else "."))
    return "\n".join(out)


def cue_prompt(target, cue: dict) -> dict:
    mood = C.notes(cue)
    meta = " ".join(x for x in (C.head(cue, bpm_in_text=True), f"Mood: {mood}." if mood else "") if x)
    story = arrangement(cue) or "One steady section."
    voice = VOICE if cue.get("kind") == "song" else NO_VOICE
    caption = f"Global Metadata: {meta}\n\nVocal Details: {voice}\n\nArrangement:\n{story}"
    return {"prompt": caption, "negative": None,
            "values": {"lyrics": lyrics(cue), "seconds": round(float(cue["seconds"]), 3)}}
