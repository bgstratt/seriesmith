"""
ace_step15: ACE-Step 1.5 XL (target.json beside this file). Its tags are the cue's head
without the tempo (the bpm is its own input) and the script's music: notes; its lyrics are
the sections as its own tags, each followed by one line per bar carrying the section's
words, which timed sections best and made the climax loudest (docs/SOUND.md "Measured: ACE-Step 1.5 XL Turbo"); a song's
lyrics, when a section has them, are its lines instead. In a song, a section without lyrics
(an intro, a break, an outro) is its tag alone: ACE-Step sings whatever lines a song's lyrics
hold, so the section's words went out as sung lyrics. A cue's theme is its timbre
reference (cue_graph).

Stdlib only.
"""
from __future__ import annotations

from seriesmith.targets.music import common as C

# the beats to a bar TextEncodeAceStepAudio1.5's time signature offers
TIMESIGS = (2, 3, 4, 6)

# the keys TextEncodeAceStepAudio1.5 offers (its `keyscale` combo): a note and major/minor
NOTES = ("C", "C#", "Db", "D", "D#", "Eb", "E", "F", "F#", "Gb", "G", "G#", "Ab", "A", "A#",
         "Bb", "B")


def keyscale(key: str) -> str | None:
    """The cue's key as the node's combo spells it ("D minor"), or None when it isn't one."""
    parts = (key or "").split()
    if len(parts) != 2:
        return None
    note = parts[0][0].upper() + parts[0][1:]
    mode = parts[1].lower()
    return f"{note} {mode}" if note in NOTES and mode in ("major", "minor") else None


def lyrics(cue: dict) -> str:
    out = []
    song = cue.get("kind") == "song"
    for s in cue.get("sections") or []:
        name = " ".join((s.get("name") or "section").split()).title()
        out.append(f"[{name}]")
        own = [ln.strip() for ln in (s.get("lyrics") or "").splitlines() if ln.strip()]
        if own:
            out += own
        elif not song:   # a song's words-only section would be sung: its tag alone
            out += [f"({C.section_words(s)})"] * max(1, int(s.get("bars") or 1))
    return "\n".join(out) or "[Instrumental]"


def cue_prompt(target, cue: dict) -> dict:
    meter = str(cue.get("meter") or "4/4")
    beats = int(meter.split("/")[0])
    # its time signature input takes 2, 3, 4 or 6 beats: another meter goes as the nearest, and
    # in its tags as written (head), where it may still be heard
    values = {"lyrics": lyrics(cue), "bpm": int(cue.get("bpm") or 120),
              "seconds": round(float(cue["seconds"]), 3),
              "timesignature": str(min(TIMESIGS, key=lambda t: (abs(t - beats), t)))}
    k = keyscale(cue.get("key") or "")
    if k:
        values["keyscale"] = k
    tags = ", ".join(x for x in (C.head(cue, bpm_in_text=False).rstrip("."), C.notes(cue)) if x)
    return {"prompt": tags, "negative": None, "values": values}


def cue_graph(target, g: dict, plan: dict, values: dict, audio) -> None:
    """A theme as the timbre reference (plan["theme"]["use"] "timbre"; `audio` its sound, as
    the backend uploads it): LoadAudio -> VAEEncodeAudio (the ACE VAE) -> ReferenceTimbreAudio
    on the prompt's conditioning, which the sampler's positive and the zeroed negative both
    take. ReferenceTimbreAudio is wired as its inputs say (no ComfyUI template uses it yet)."""
    if (plan.get("theme") or {}).get("use") != "timbre" or audio is None:
        return
    enc = [k for k, v in g.items() if v["class_type"] == "TextEncodeAceStepAudio1.5"]
    vae = [k for k, v in g.items() if v["class_type"] == "VAELoader"]
    if len(enc) != 1 or len(vae) != 1:
        return
    feeds = [(nid, k) for nid, node in g.items() for k, v in node["inputs"].items()
             if isinstance(v, list) and len(v) == 2 and v[0] == enc[0]]
    g["r1"] = {"class_type": "LoadAudio", "inputs": {"audio": audio}, "_meta": {"title": "Theme"}}
    g["r2"] = {"class_type": "VAEEncodeAudio", "inputs": {"audio": ["r1", 0], "vae": [vae[0], 0]},
               "_meta": {"title": "Theme encoded"}}
    g["r3"] = {"class_type": "ReferenceTimbreAudio", "inputs": {"conditioning": [enc[0], 0], "latent": ["r2", 0]},
               "_meta": {"title": "Theme as timbre"}}
    for nid, k in feeds:
        g[nid]["inputs"][k] = ["r3", 0]
