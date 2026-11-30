"""
number -- a picked song take as a musical number: an episode of its own beside the songbook, the take
its recording, a held stand-in per section to cut from (docs/MUSICAL_NUMBERS.md, "Made from a take").

    make(songbook, cue, take, name, singer, place, title=None) -> {"ep", "shots", "sections", ...}

The number gets:

- `audio/song.wav` (the take as it came, stretched to the cue's tempo) and `audio/song_full.wav`
  (the same, kept whole for the act to lay its band intro under: MUSICAL_NUMBERS.md piece 5);
- a series config of its own, the songbook's with `audio` made a music video's: the song as the
  recording (`source_track`), every sung shot a dub of it (`default_policy: dub`, `retention:
  fully_copy`), dubbed from its vocal stem (`dub_from: vocals`: so a model mouths the singing, not the
  band), and `keep_whole` (align starts the first shot at the song's start and ends the last at its
  end, so the picture runs the whole song the mix plays);
- a script with one sequence in `place` and a held stand-in (`target: hold`) per section of the cue,
  named in a `// section:` comment, each with its share of the take by its bars as its `audio:`
  window (so it builds before align has run: a dub needs one) and its lyrics as `singer`'s sung
  lines, its picture a grey card (as a storyboard stand-in's); built once it's written;
- a mix with the whole song on the Music track at 0 dB, no ducking, the Dialogue track (the
  stem's windows) muted: Play all and the export hear the song with its band.

Align (from the vocal stem) then gives every shot its window on the song, and the shots are split
where the picture should change (docs/SPLITTING.md). Nothing here renders.
"""
from __future__ import annotations

import copy
import json
import os
import re

from seriesmith import cue as CU
from seriesmith import jobs as J
from seriesmith import source as H
from seriesmith.core import fileio as F

SONG = "audio/song.wav"
SONG_FULL = "audio/song_full.wav"
MUSIC_VIDEO_AUDIO = {"mode": "source_track", "track": SONG, "default_policy": "dub",
                     "retention": "fully_copy", "dub_from": "vocals",
                     # the picture runs the whole song: align starts the first shot at its start and
                     # ends the last at its end, as the mix plays it from its start (song_mix)
                     "keep_whole": True}
MIN_SECONDS = 1.0


class NumberError(ValueError):
    """A number that can't be made (400), said as it is."""
    http_status = 400


def _secs(v: float) -> str:
    return f"{round(v, 2):g}"


def section_times(sections: list[dict], sc: dict, seconds: float) -> list[tuple[float, float]]:
    """Each section's (start, end) in the take, seconds. From its first bar line (the take's measured
    downbeat, else its plan's pre-roll), each section gets its share of the rest by its bars: a take
    seldom keeps the plan's length (a song model sings its own phrasing), so the plan's bar length
    alone runs off the end; align puts them on the song itself. Sections without bars share the
    take evenly; the first runs from the take's start."""
    plan = sc.get("plan") or {}
    if not sections:
        return [(0.0, seconds)]
    bars = [s.get("bars") if isinstance(s.get("bars"), int) and s.get("bars") > 0 else None for s in sections]
    if None in bars:
        step = seconds / len(sections)
        return [(i * step, (i + 1) * step) for i in range(len(sections))]
    first = (sc.get("measured") or {}).get("downbeat")
    if not isinstance(first, (int, float)):
        first = float(plan.get("preroll") or 0)
    first = min(max(0.0, float(first)), seconds * 0.5)
    per = (seconds - first) / sum(bars)
    out, t = [], first
    for i, n in enumerate(bars):
        a = 0.0 if i == 0 else t
        t += n * per
        out.append((a, seconds if i == len(bars) - 1 else t))
    return out


def _speaker(sid: str) -> str:
    return re.sub(r"[^A-Z0-9_]", "_", sid.upper())


def script(name: str, title: str, label: str, cid: str, take: int, place: str, singer: str | None,
           sections: list[dict], times: list[tuple[float, float]]) -> str:
    """The number's first script: a held stand-in per section."""
    out = [f"= {name}  {title}",
           f"// A number: {label}, the songbook's cue {cid} take t{take:02d} as the recording ({SONG}).",
           "// A held stand-in per section to start. Align (the Recording window, from the vocal stem) puts",
           "// each shot on the song; then split them where the picture should change and give each its",
           "// cast and action (docs/SPLITTING.md). Until align runs, each shot's window is its section's",
           "// share of the take by its bars.",
           "", f"# sq01  {place}", ""]
    for i, (sec, (a, b)) in enumerate(zip(sections, times)):
        lines = [ln.strip() for ln in (sec.get("lyrics") or "").splitlines() if ln.strip()]
        sname = " ".join(str(sec.get("name") or f"section {i + 1}").split())
        out.append(f"// section: {sname}")
        out.append(f"## sh{(i + 1) * 10:03d}")
        out.append("target: hold")
        if lines and singer:
            out.append(f"who: {singer}")
        # its place in the take as its window to start, so the number builds before align has run
        # (a dub needs one); align writes the real ones over them
        out.append(f"audio: {a:.3f}-{max(b, a + MIN_SECONDS):.3f}")
        out.append(f"Stand-in: the {sname}.")
        if singer:
            out += [f"{_speaker(singer)} (singing): {ln}" for ln in lines]
        out.append("")
    return "\n".join(out).rstrip("\n") + "\n"


def song_mix() -> dict:
    """A number's mix (MUSIC_VIDEO.md "Export with the song unbroken"): the whole song on the Music
    track from the first shot, at 0 dB with no ducking, and the Dialogue track (each shot's window of
    the vocal stem it dubs from) muted, so Play all and the export play the song with its band."""
    return {"tracks": {"dialogue": {"mute": True}, "music": {"gain_db": 0, "duck_db": 0}},
            "items": [{"id": "song", "track": "music", "path": SONG, "in": {"shot": "sh010", "frame": 0}}]}


def _song_mix(ep: str) -> None:
    from seriesmith import mix as MX
    for p in MX.PASSES:
        MX.write(ep, p, song_mix())


def make(songbook: str, cid: str, take: int, name: str, singer: str | None, place: str,
         title: str | None = None) -> dict:
    """`cid`'s take `take` (in the episode `songbook`) as a new number `<songbook's show>/<name>/`."""
    try:
        spec = CU.load_spec(songbook, cid)
    except (OSError, ValueError) as e:
        raise NumberError(f"no cue {cid} here: {e}") from None
    paths = CU.take_paths(songbook, cid, take)
    sc = F.read_json_or(paths["sidecar"], None, want=dict)
    if not sc or sc.get("status") != "ok" or not os.path.isfile(paths["wav"]):
        raise NumberError(f"{cid} t{take:02d} isn't a finished take")
    series = J.series_config(songbook)
    if not isinstance(series, dict):
        raise NumberError("the songbook has no series config to start the number's from")
    subjects = series.get("subjects") or {}
    locations = series.get("locations") or {}
    if not isinstance(locations.get(place), dict):
        raise NumberError(f"{place!r} isn't a location in the series config")
    sections = list(spec.get("sections") or [])
    sung = any((s.get("lyrics") or "").strip() for s in sections)
    if sung and not singer:
        raise NumberError("who sings it: pick a character for its lines")
    if singer and not (isinstance(subjects.get(singer), dict)
                       and subjects[singer].get("kind", "character") == "character"):
        raise NumberError(f"{singer!r} isn't a character in the series config")
    # the cue's sections as its plan fills them (their bars), when the songbook's cut still holds it
    try:
        planned = CU.plan(songbook, sc.get("pass") or "final", spec, series)["sections"]
        if len(planned) == len(sections) or not sections:
            sections = [{**(sections[i] if i < len(sections) else {}), **{"name": p.get("name"), "bars": p.get("bars")}}
                        for i, p in enumerate(planned)]
    except (CU.CueError, OSError, ValueError, KeyError):
        pass
    seconds = CU.take_seconds(songbook, sc) or float((sc.get("plan") or {}).get("seconds") or 0) or 60.0
    times = section_times(sections, sc, seconds)
    label = spec.get("label") or cid
    raw = copy.deepcopy(series)
    raw["audio"] = {**(raw.get("audio") or {}), **MUSIC_VIDEO_AUDIO}
    text = script(H.check_name(name), title or label, label, cid, take, place, singer, sections or [{}], times)
    made = H.new_episode(os.path.dirname(os.path.abspath(songbook)), name, title=title or label,
                         series=json.dumps(raw), script=text)
    ep = made["ep"]
    try:
        os.makedirs(os.path.join(ep, "audio"), exist_ok=True)
        F.copy(paths["wav"], os.path.join(ep, *SONG.split("/")))
        F.copy(paths["wav"], os.path.join(ep, *SONG_FULL.split("/")))
    except OSError as e:
        raise NumberError(f"the number is made, but its recording couldn't be copied in: {e}") from None
    # each held shot's picture: a grey card, as the storyboard's stand-ins have, so nothing waits
    # for a picture to be made (it goes when the shot is put on a video model: jobs._drop_gray_card)
    from seriesmith.core import board as BD
    from seriesmith import splitshot as SS
    for i in range(len(times)):
        card = SS.held_picture(ep, f"sh{(i + 1) * 10:03d}")
        os.makedirs(os.path.dirname(card), exist_ok=True)
        F.write_bytes(card, BD.gray_card())
    from seriesmith import edit as E
    build = E.build_episode(ep)                       # so it opens built, its shotlists there
    _song_mix(ep)
    return {"ep": ep, "name": os.path.basename(ep), "shots": len(times), "build": build, "sections":
            [{"name": s.get("name"), "start": round(a, 2), "seconds": round(b - a, 2)}
             for s, (a, b) in zip(sections or [{}], times)],
            "recording": SONG, "seconds": round(seconds, 2), "check": made.get("check")}
