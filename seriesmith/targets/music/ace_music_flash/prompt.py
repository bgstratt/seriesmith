"""
ace_music_flash: ACE Music V1 Flash, songs (target.json beside this file). The tempo is said
the same way in three places, because only that holds it (docs/SONG_MODELS.md "Measured"):
the caption (the cue's head with the tempo in words, "vocals", the script's music notes), the
plan both stages are given (YAML: the cue's bpm, the caption, its seconds, its key and its
meter's beats), and the score's Q: line, which the graph's second RegexReplace puts after the
L: line as YuE2's does (`tempo`). The lyrics are the sections that have them, under YuE2's
tags. A song with no lyrics is refused before it renders (cue.plan's `blocked`): with none it
would be instrumental.

Stdlib only.
"""
from __future__ import annotations

import json

from seriesmith.targets.music import common as C
from seriesmith.targets.music.yue2 import prompt as Y


def beats(cue: dict) -> str:
    """The meter's beats, as the plan's `timesignature` says them: "4" for 4/4, "6" for 6/8."""
    m = str(cue.get("meter") or "4/4")
    return (m.split("/")[0].strip() if "/" in m else m.strip()) or "4"


def plan(cue: dict, caption: str) -> str:
    """The plan both stages are given, as the YAML the model writes its own: the strings
    quoted (JSON's quoting is YAML's), the key left out when the cue has none."""
    lines = [f"bpm: {int(round(float(cue.get('bpm') or 120)))}",
             f"caption: {json.dumps(caption, ensure_ascii=False)}",
             f"duration: {round(float(cue['seconds']), 3):g}"]
    if cue.get("key"):
        lines.append(f"keyscale: {json.dumps(str(cue['key']), ensure_ascii=False)}")
    lines.append(f"timesignature: {beats(cue)}")
    return "\n".join(lines)


def cue_prompt(target, cue: dict) -> dict:
    head = C.head(cue, bpm_in_text=True).rstrip(".")
    caption = ", ".join(x for x in (head, "vocals", C.notes(cue)) if x) + "."
    values = {"lyrics": Y.lyrics(cue), "tempo": Y.tempo_line(cue), "plan": plan(cue, caption),
              "seconds": round(float(cue["seconds"]), 3)}
    return {"prompt": caption, "negative": None, "values": values}
