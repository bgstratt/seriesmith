#!/usr/bin/env python3
"""
edit.py — look at and steer an episode's takes: list them, pick one for the
cut, set per-shot overrides. The command-line face of what the editor does;
`episode_status` is what its routes will serve.

    seriesmith takes    Shows\\ep05 [--proxy] [--only sh020,sh030] [--no-sweep]
    seriesmith pick     Shows\\ep05 sh020 3 [--proxy] [--from proxy]
    seriesmith pick     Shows\\ep05 sh020 latest [--proxy]
    seriesmith override Shows\\ep05 sh020 --show [--proxy]
    seriesmith override Shows\\ep05 sh020 --seed 1234 --steps 10 [--proxy | --both]
    seriesmith override Shows\\ep05 sh020 --lora a.safetensors --lora b.safetensors:0.6
    seriesmith override Shows\\ep05 sh020 --prompt-file sh020.txt
    seriesmith override Shows\\ep05 sh020 --dump-prompt > sh020.txt
    seriesmith override Shows\\ep05 sh020 --clear prompt seed
    seriesmith override Shows\\ep05 sh020 --clear
    seriesmith override Shows\\ep05 sh020 --target ltx2      # retarget (--target none: undo)
    seriesmith override Shows\\ep05 --episode-target ltx2    # the episode's target (built: undo)
    seriesmith keyframe Shows\\ep05 sh020 [--from-prev | --from sh010[:3]] [--first | --last]
                                          [--frame N] [--proxy] [--pick | --no-pick]
    seriesmith discard  Shows\\ep05 sh020 3 [--proxy]          # move a take to the trash
    seriesmith cut      Shows\\ep05 [--proxy] [--show]         # the cut: order, trims, locks
    seriesmith cut      Shows\\ep05 --move sh050 --before sh020
    seriesmith cut      Shows\\ep05 --order sh010,sh030,sh020  # these first, the rest after
    seriesmith cut      Shows\\ep05 --trim sh020 4 2           # frames off the head / tail
    seriesmith cut      Shows\\ep05 --lock sh020 | --unlock sh020
    seriesmith cut      Shows\\ep05 --out sh040 | --in sh040   # leave a shot out of the cut
    seriesmith cut      Shows\\ep05 --flag sh020 | --unflag sh020 # come back to it
    seriesmith cut      Shows\\ep05 --reset order|trims|audio|all
    seriesmith cut      Shows\\ep05 --proxy --copy-from final [order|trims|audio|all]
    seriesmith cut      Shows\\ep05 --audio sh020 take sh020:1 --at 0.2 --gain 1.5
    seriesmith cut      Shows\\ep05 --audio sh030 file audio/line.wav | none | own
    seriesmith targets  [Shows\\ep05] [--json]               # readiness of every target

`takes` shows every take with its status, why it is stale (script / ref /
preset / target / chain), and which take the cut uses. `pick` writes cut.json; `latest` puts a
shot back on its newest usable take. `override` writes overrides.json: the
next render or redo of that shot uses it (see render.py). Prompt, model,
LoRAs and steps are per pass (final unless --proxy; --both sets both); seed
and note apply to both passes. They are written to the block of the target
the shot renders on now, so a retargeted shot's settings are its new
target's. `--target` retargets the shot (both passes): its IR is compiled for
that target at queue time, and a prompt override is ignored while it is.
`--target built` puts it back on its build's target: that clears the
retarget, or, while an episode target is set, pins the shot there.
`--episode-target` sets the default target of every shot the script gives
none (overrides.json's episode.target; series.json is never written).
`targets` shows which targets the running ComfyUI can render (readiness) and
what to download for the others.
`discard` moves a take's files to renders[_proxy]/_trash/<shot>/ (nothing is
deleted, and nothing lists the trash); a cut entry that picked it goes back
to the latest usable take. A queued take must be cancelled first.
`cut` edits a pass's cut.json (the old one goes to _history/): reorder, trims
(in the cut's frames; at least one frame of the take stays), locks (a locked
shot refuses picks, moves, trims and audio sources without --force), reset to
script order, no trims or no audio sources, and copying the other pass's
order/trims/audio (trims converted when the passes' frame rates differ).
`--audio` says where one clip's sound comes from: another shot's take, a file
in the episode, or silence (`none`); `own` puts it back on its own take's
sound. `--from` starts that many seconds into the source, `--at` shifts it
against the picture and `--gain` scales it. The sound is cut or padded to the
clip, whose length never changes.
`keyframe` cuts a frame out of another shot's take and adds it as the shot's
first (or last) keyframe: by default the previous shot's last frame, from the
take that shot's cut entry uses (continuity). It is picked when the shot has no
keyframe yet (refs.keyframe_from_take).

Stdlib only.
"""
from __future__ import annotations

import argparse
import contextlib
import contextvars
import copy
import os
import re
import sys

from seriesmith import proc as PROC
from seriesmith import color as COL
from seriesmith import hold as HO
from seriesmith import jobs as J
from seriesmith import peaks as PK
from seriesmith import takecheck as TC
from seriesmith import takefiles as TF
from seriesmith import takes as T
from seriesmith import upscale as U
from seriesmith.core import paths as P  # noqa: E402


# ---------------------------------------------------------------------------
# status: what the editor's shot bin shows
# ---------------------------------------------------------------------------

# where an episode's files are (core/paths), under the names the editor uses
SCRIPT_SKIP = P.SCRIPT_SKIP
episode_script = P.episode_script
episode_series_config = P.series_config_path


def find_episodes(roots: list[str], depth: int = 2) -> list[dict]:
    """Every folder under `roots` (to `depth` levels) with a series config and a script.

    The config may be the folder's own or, as episode_series_config allows, the
    one in its parent (a series folder shared by every episode under it). In
    that case the script has to be named after the folder, so a folder of loose
    notes beside the episodes isn't taken for one."""
    out, seen = [], set()

    def visit(d: str, level: int):
        if level > depth or not os.path.isdir(d):
            return
        try:
            names = sorted(os.listdir(d))
        except OSError:
            return
        if "series.json" in names:
            script = episode_script(d)
        else:
            named = f"{os.path.basename(os.path.normpath(d))}.md".lower()
            script = next((os.path.join(d, n) for n in names if n.lower() == named), None)
            if script and not episode_series_config(d):
                script = None
        if script and os.path.normcase(d) not in seen:
            seen.add(os.path.normcase(d))
            out.append(episode_summary(d, script))
        for n in names:
            if n.startswith((".", "_")) or n in ("refs", "renders", "renders_proxy",
                                                 "shotlist", "views", "audio"):
                continue
            p = os.path.join(d, n)
            if os.path.isdir(p):
                visit(p, level + 1)

    for r in roots:
        visit(os.path.abspath(r), 0)
    return out


BROWSE_LIMIT = 1000
BROWSE_EXTS = {"image": (".png", ".jpg", ".jpeg", ".webp"),
               "audio": (".wav", ".mp3", ".flac", ".ogg", ".m4a", ".aac", ".opus"),
               "video": (".mp4", ".mov", ".webm", ".mkv", ".m4v", ".avi")}


def browse(path: str | None, files: str | None = None) -> dict:
    """Folders for a folder picker: the subfolders of `path`, each flagged when
    it is an episode (a series config and a script) or holds a series config. No `path`: the
    starting points (drives on Windows, and the home folder)."""
    if not path:
        places = []
        if os.name == "nt":
            import string
            places += [f"{d}:\\" for d in string.ascii_uppercase if os.path.isdir(f"{d}:\\")]
        else:
            places.append("/")
        home = os.path.expanduser("~")
        return {"path": "", "parent": None,
                "dirs": [{"name": p, "path": p, "episode": False, "series_config": False}
                         for p in [home] + places]}
    path = os.path.abspath(path)
    if not os.path.isdir(path):
        raise FileNotFoundError(f"{path} is not a folder")
    if files is not None and files not in BROWSE_EXTS:
        raise ValueError(f"files must be one of {', '.join(BROWSE_EXTS)}")
    dirs, found = [], []
    try:
        names = sorted(os.listdir(path), key=str.lower)
    except PermissionError as e:
        raise PermissionError(f"can't read {path}: {e}") from None
    for n in names:
        if n.startswith((".", "$")) or n in ("System Volume Information", "__pycache__",
                                              "node_modules"):
            continue
        p = os.path.join(path, n)
        if not os.path.isdir(p):
            if files and n.lower().endswith(BROWSE_EXTS[files]) and len(found) < BROWSE_LIMIT:
                try:
                    found.append({"name": n, "path": p, "size": os.path.getsize(p)})
                except OSError:
                    pass
            continue
        has_series_cfg = os.path.isfile(os.path.join(p, "series.json"))
        episode = False
        if has_series_cfg:
            try:
                episode = episode_script(p) is not None
            except OSError:
                pass
        dirs.append({"name": n, "path": p, "episode": episode, "series_config": has_series_cfg})
        if len(dirs) >= BROWSE_LIMIT:
            break
    parent = os.path.dirname(path)
    return {"path": path, "parent": parent if parent != path else "",
            "episode": os.path.isfile(os.path.join(path, "series.json"))
            and episode_script(path) is not None,
            "dirs": dirs, "truncated": len(dirs) >= BROWSE_LIMIT,
            **({"files": found} if files else {})}


def episode_summary(root: str, script: str | None = None) -> dict:
    from seriesmith import clips as CL
    title = series = ""
    b: dict = {}
    series_cfg = episode_series_config(root)
    if series_cfg:
        b = T.read_json(series_cfg) or {}
        series = (b.get("series") or {}).get("title", "")
    built = {p: os.path.isfile(os.path.join(root, J.shotlist_rel(p))) for p in T.PASSES}
    shots = 0
    for p in T.PASSES:
        if built[p]:
            docs = J.load_shotlists(root, p)
            title = docs[0].get("title", "")
            shots = sum(len(d.get("shots", [])) for d in docs)
            break
    return {"ep": os.path.abspath(root), "name": os.path.basename(os.path.normpath(root)),
            "series": series, "title": title, "built": built, "shots": shots,
            "script": os.path.basename(script or episode_script(root) or ""),
            # one of Simple mode's projects (clips.is_simple): its project picker lists it
            "simple": CL.is_simple(root, b)}


def episode_fps(root: str) -> float:
    series_cfg = episode_series_config(root)
    b = (T.read_json(series_cfg) or {}) if series_cfg else {}
    return float((b.get("series") or {}).get("fps", 24))


def rel(root: str, path: str) -> str | None:
    """`path` relative to the episode, with forward slashes (URL-ready), or
    None if there is no such file."""
    if not os.path.isfile(path):
        return None
    return os.path.relpath(path, root).replace(os.sep, "/")


def prompt_text(prompt) -> str:
    """A shotlist prompt (list of sections, or one string) as the loader joins it."""
    return "\n\n".join(prompt) if isinstance(prompt, list) else (prompt or "")


def take_stale(root: str, pass_: str, doc: dict, shot: dict, sidecar: dict | None,
               target: str, cache: dict, sound: dict | None = None) -> list[str]:
    """Why a take is stale (jobs.stale_reasons), judged against the entry its
    own target would render now: the built entry, or the shot retargeted to
    that target. `target` is what the shot's next render uses; a take made on
    another target is also stale `target`; one made with another sound than
    the shot's now (`sound`: takes.shot_sound) is stale `sound`."""
    if not sidecar:
        return ["unknown"]
    built_target = J.shotlist_target(doc).id
    tt = sidecar.get("target") or built_target
    cur = J.current_entry(root, pass_, doc, shot, tt, cache)
    out = J.stale_reasons(root, cur[0], cur[1], sidecar) if cur else []
    if tt != target:
        out.append("target")
    if (sidecar.get("sound") or None) != (sound or None) or (
            sound and sound.get("mode") == "dub" and not T.rendered_to_dub(root, sound, shot.get("id"), sidecar)):
        out.append("sound")
    if sidecar.get("continued_from") and chain_changed(root, pass_, shot["id"],
                                                       sidecar["continued_from"], cache):
        out.append("chain")
    return out


def shot_lines(root: str, shot_id: str) -> list[dict]:
    """A shot's lines as the build read them: [{"who" (the speaker's name), "line"}]."""
    from seriesmith import refs as R
    sh, _ = R.shot_ir(root, shot_id)
    if sh is None:
        return []
    book = (J.series_config(root) or {}).get("subjects") or {}
    return [{"who": (book.get(d.speaker) or {}).get("name") or d.speaker, "line": d.line}
            for d in sh.dialogue]


def sound_view(root: str, shot_id: str, sound: dict) -> dict:
    """A shot's sound for the editor: the setting, its dub source's label, and
    the file that source plays (relative; null for the track, or a source
    that isn't there)."""
    out = dict(sound)
    if sound.get("mode") == "dub":
        f, label = T.dub_source(root, shot_id, sound["dub"])
        out["label"] = label
        out["file"] = rel(root, f) if f else None
    return out


def dub_sources(root: str, shot_id: str) -> dict:
    """What a shot can be dubbed to (GET /seriesmith/dubs): the recorded
    track (when the shot has a window on one), its generated dub tracks, and
    every finished take with sound in either pass."""
    track = None
    for ps in T.PASSES:
        try:
            doc, i = J.find_shot(root, ps, shot_id)
        except (KeyError, FileNotFoundError, ValueError):
            continue
        s = doc["shots"][i]
        from seriesmith.targets import held_audio as HA
        rec = HA.dub_recording(doc, s)
        if "audio_in" in s and rec:
            track = {"file": rec, "in": s["audio_in"], "out": s["audio_out"]}
        break

    def one(t: T.Take, **extra) -> dict:
        f = T.take_sound(t) if t.usable else None
        sc = t.sidecar or {}
        return {"take": t.take, "status": t.status, "file": rel(root, f) if f else None,
                "target": sc.get("target"), "seed": sc.get("seed"), "note": sc.get("note", ""),
                "finished": sc.get("finished"), "save_notes": sc.get("save_notes", ""),
                "seconds": (round(take_frames(t) / take_fps(t), 2)
                            if take_frames(t) and take_fps(t) else None),
                **extra}

    dubs = [one(t) for t in T.dub_tracks(root, shot_id)]
    takes = [one(t, **{"pass": ps}) for ps in T.PASSES for t in T.list_takes(root, ps, shot_id)
             if t.usable and T.take_sound(t)]
    ov = T.load_overrides(root)
    sound = T.shot_sound(ov, shot_id)
    from seriesmith import lines as LN
    try:
        lines = LN.shot_lines(root, shot_id)
    except (OSError, ValueError):
        lines = []
    return {"shot": shot_id, "sound": sound, "track": track, "dubs": dubs, "takes": takes, "lines": lines,
            "offset": T.dub_offset(ov, shot_id), "model_sound": T.dub_model_sound(ov, shot_id),
            # which of this shot's takes have mouths that follow its dub
            "lips": [t.take for ps in T.PASSES for t in T.list_takes(root, ps, shot_id)
                     if T.rendered_to_dub(root, sound, shot_id, t.sidecar)]}


def set_sound(root: str, shots: list[str], sound: dict | None) -> dict:
    """Set the shots' sound in overrides.json (takes.check_sound's form; None:
    back to the script's). A dub of a take or a dub track is one shot's."""
    sound = T.check_sound(sound)
    if sound and sound["mode"] == "dub" and sound["dub"]["from"] != "track" and len(shots) != 1:
        raise ValueError("a dub of a take or a dub track is one shot's: ask for one shot")
    ov = T.load_overrides(root)
    for s in shots:
        T.set_shot_sound(ov, s, sound)
    T.save_overrides(root, ov)
    return {"shots": shots, "sound": sound}


def take_origin(sidecar: dict | None) -> dict:
    """An imported take's `source`, `original_name` (or the file's name) and
    `copied_from`; nothing for a rendered one."""
    sc = sidecar or {}
    if sc.get("source") != "imported":
        return {}
    name = sc.get("original_name") or (os.path.basename(sc["source_path"])
                                       if sc.get("source_path") else None)
    return {"source": "imported", "original_name": name,
            "copied_from": sc.get("copied_from")}


def chain_changed(root: str, pass_: str, shot_id: str, held: dict, cache: dict) -> bool:
    """Whether a `continuous: latent` take (its sidecar's `continued_from`)
    continued something other than what the cut puts before it now: another
    shot (the cut moved), another take of it (a pick, a newer take), that
    take rendered again since, or its out point moved (its trim)."""
    key = ("cut entries", pass_)
    if key not in cache:
        cache[key] = [e for e in cut_entries(root, pass_) if not e.orphan]
    entries = cache[key]
    idx = next((i for i, e in enumerate(entries) if e.shot == shot_id), None)
    if idx is None:
        return False                                    # not in this cut: nothing to compare
    prev = next((e for e in reversed(entries[:idx]) if not e.out), None)
    if prev is None or prev.shot != held.get("shot"):
        return True
    t, n, ok = cut_take(root, prev)
    if not ok or n != held.get("take") or prev.pass_ != held.get("pass", prev.pass_):
        return True
    if bool(held.get("sha1")) and T.file_sha1(t.paths.mp4) != held["sha1"]:
        return True
    # held up to where the cut ended that take: a trim moved since (none recorded: its end)
    return cut_bounds(root, pass_, prev, t)[1] != int(held.get("tail") or 0)


def cut_take(root: str, e: T.CutEntry,
             takes: list[T.Take] | None = None) -> tuple[T.Take | None, int | None, bool]:
    """The take a cut entry uses: (take or None, its number or None, usable).
    A picked take (from the entry's pass: the other one for a placeholder), else
    the latest usable take. `takes` are the entry's shot's takes in the cut's
    own pass, when already listed."""
    if e.placeholder or takes is None:
        src = T.list_takes(root, e.pass_, e.shot)
    else:
        src = takes
    if e.take is not None:
        chosen = next((t for t in src if t.take == e.take), None)
        return chosen, e.take, bool(chosen and chosen.usable)
    chosen = T.latest_usable(src)
    return chosen, (chosen.take if chosen else None), chosen is not None


# a pass's cut resolved once while one answer is made (cut_memo)
_CUT_MEMO: contextvars.ContextVar[dict | None] = contextvars.ContextVar("cut_memo", default=None)


@contextlib.contextmanager
def cut_memo():
    """Within it, a pass's cut is read and resolved once, not once per ask:
    episode_status asks for each take's neighbour in the cut (an upscale's
    `continuous: latent` chain), 350 resolutions of one cut on a long
    episode. Only for reading: nothing in it writes the cut."""
    token = _CUT_MEMO.set({})
    try:
        yield
    finally:
        _CUT_MEMO.reset(token)


def cut_entries(root: str, pass_: str) -> list[T.CutEntry]:
    """One pass's cut, reconciled with the script (every target's shots)."""
    memo = _CUT_MEMO.get()
    key = (os.path.normcase(os.path.abspath(root)), pass_)
    if memo is not None and key in memo:
        return list(memo[key])
    order = [d["shots"][i]["id"] for d, i in J.episode_shots(root, pass_)]
    entries = T.resolve_cut(T.load_cut(root), pass_, order)
    if memo is not None:
        memo[key] = entries
        return list(entries)
    return entries


def cut_neighbour(root: str, pass_: str, shot_id: str, step: int) -> T.CutEntry | None:
    """The shot `step` places from `shot_id` in the pass's cut (-1: the one
    before it, 1: the one after), skipping orphans and shots left out, as
    assemble does. None at
    either end; KeyError if the shot isn't in the cut."""
    entries = [e for e in cut_entries(root, pass_)
               if not e.orphan and (not e.out or e.shot == shot_id)]
    idx = next((i for i, e in enumerate(entries) if e.shot == shot_id), None)
    if idx is None:
        raise KeyError(f"{shot_id} is not in the {pass_} cut")
    j = idx + step
    return entries[j] if 0 <= j < len(entries) else None


def take_frames(t: T.Take | None) -> int | None:
    """A take's real frame count: what the saver wrote in its sidecar
    (`frames`), else None (not rendered, or a saver from before it)."""
    n = ((t.sidecar or {}) if t else {}).get("frames")
    return int(n) if isinstance(n, (int, float)) and not isinstance(n, bool) and n > 0 else None


def take_fps(t: T.Take | None) -> float | None:
    """The frame rate a take was rendered at (its sidecar's `fps`: a Wan 14B
    take is 16 fps in a 24 fps episode), else None (a take from before
    sidecars recorded it: the episode's)."""
    n = ((t.sidecar or {}) if t else {}).get("fps")
    return float(n) if isinstance(n, (int, float)) and not isinstance(n, bool) and n > 0 else None


def shot_fps(doc: dict, shot: dict | None, fallback: float) -> float:
    """The frame rate a shot's build renders at (its target's)."""
    v = (shot or {}).get("fps", doc.get("defaults", {}).get("fps"))
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 \
        else fallback


_ACTIONS: dict = {}                       # episode -> (script and config stamps, its script_read)
ACTION_CHARS = 160


def script_actions(root: str) -> dict[str, str]:
    """{shot id: the first sentence of what happens in it}, from the script as
    it is now (a sentence past ACTION_CHARS is cut at a word). Read again when
    the script or the series config changes; {} when it can't be read."""
    return script_read(root).get("actions", {})


def script_continuous(root: str) -> dict[str, str]:
    """{shot id: how it carries on from the shot before it in the cut} (first |
    latent | multishot, docs/CONTINUOUS.md), from the script as it is now: the
    shot's own `continuous:`, else its sequence's (ir.Shot.continues), and the
    old `first: continuity` as `first`. Shots that don't continue are left out."""
    return script_read(root).get("continuous", {})


def script_read(root: str) -> dict:
    """What the episode status reads from the script itself, read once while
    the script and the series config are unchanged: {"actions": script_actions',
    "continuous": script_continuous'}; {} when it can't be read."""
    import json as _json
    from seriesmith import build as BLD
    from seriesmith.core.series_config import variant_of
    try:
        script, cfg_p = episode_script(root), episode_series_config(root)
    except OSError:
        return {}
    if not script or not cfg_p:
        return {}

    def stamp(p):
        try:
            st = os.stat(p)
            return (st.st_mtime_ns, st.st_size)
        except OSError:
            return None
    key = os.path.normcase(os.path.abspath(root))
    sig = (stamp(script), stamp(cfg_p))
    hit = _ACTIONS.get(key)
    if hit and hit[0] == sig:
        return hit[1]
    try:
        with open(cfg_p, encoding="utf-8") as fh:
            cfg = _json.load(fh)
        with open(script, encoding="utf-8") as fh:
            text = fh.read()
        book = {k: v for k, v in (cfg.get("subjects") or {}).items() if not k.startswith("_") and isinstance(v, dict)}
        chars = {k for k, v in book.items() if v.get("kind", "character") == "character"}
        epi = BLD.parse_script(text, set(book), chars, variant_of(cfg))
    except Exception:                     # a script that won't parse: no lines, not an error
        return {}
    actions, cont = {}, {}
    for seq in epi.get("sequences") or []:
        for sh in seq.get("shots") or []:
            a = " ".join(str(sh.get("action") or "").split())
            if not a:
                continue
            m = re.search(r"[.!?](\s|$)", a)
            first = a[:m.end()].strip() if m else a
            if len(first) > ACTION_CHARS:
                first = first[:ACTION_CHARS].rsplit(" ", 1)[0] + "…"
            actions[sh.get("id")] = first
        # ir.Shot.continues' rule: its own line (`none` breaks the chain), else
        # the sequence's for every shot after its first (the parser has read
        # the old `first: continuity` as `first`)
        for i, sh in enumerate(seq.get("shots") or []):
            mode = sh.get("continuous") or (seq.get("continuous") if i else None)
            if mode and mode != "none":
                cont[sh.get("id")] = mode
    out = {"actions": actions, "continuous": cont}
    if len(_ACTIONS) > 64:
        _ACTIONS.clear()
    _ACTIONS[key] = (sig, out)
    return out


def episode_status(root: str, pass_: str, folder: str | None = None,
                   listed: dict | None = None) -> dict:
    """Every shot in cut order with its takes, the take the cut uses, and its
    override. Plain data, ready to serve as JSON. Shots come from every
    target's shotlist; each says the target its next render uses (`target`:
    overrides.json may retarget it) and the one the build compiled it for
    (`built_target`). One load (targets.one_load): the targets and the series
    config are read once for it, not once per shot. `listed` {shot: its takes}
    is a listing just made (sweep_takes'), used rather than made again."""
    from seriesmith import diskcache as DC
    with J.TG.one_load(), cut_memo(), T.one_look():
        out = _episode_status(root, pass_, folder, listed or {})
    DC.save()                          # what it learned is kept for the next run
    return out


def _episode_status(root: str, pass_: str, folder: str | None, listed: dict) -> dict:
    docs = J.load_shotlists(root, pass_)
    doc0 = docs[0]
    fps = episode_fps(root)
    entries = J.episode_shots(root, pass_, docs)
    shots = {d["shots"][i]["id"]: (d, d["shots"][i]) for d, i in entries}
    ov = T.load_overrides(root)
    cut = T.load_cut(root)
    from seriesmith import post as P
    face_series, face_own = P.master_recipe(root), P.shot_recipes(root)
    cache: dict = {}
    out = []
    script_idx = {sid: i for i, sid in enumerate(shots)}
    actions = script_actions(root)
    continuous = script_continuous(root)
    resolved = T.resolve_cut(cut, pass_, list(shots))
    prev_in_cut = None                  # the shot a continuous one carries on from (cut_neighbour's)
    moved = out_of_order([script_idx.get(e.shot) for e in resolved])
    looks: dict = {}                    # sequence -> {shot: (look, its colour in the cut)}
    name, kept = TF.store(root, pass_)
    for order, e in enumerate(resolved):
        doc, shot = shots.get(e.shot, (doc0, None))
        built_target = J.shotlist_target(doc).id
        target, target_source = J.target_choice(ov, e.shot, built_target, root=root)
        takes = (listed[e.shot] if e.shot in listed
                 else TF.list_takes(root, pass_, e.shot, folder, kept, name)) if shot else []
        chosen, chosen_take, chosen_ok = cut_take(root, e, takes)
        # its recorded look (color.look), for the colour check below
        if chosen_ok and chosen is not None and shot and not e.out and not e.orphan:
            lk = COL.look_of(chosen.sidecar, chosen.paths.mp4)
            if lk is not None:
                looks.setdefault(shot.get("sequence"), {})[e.shot] = (lk, e.color)
        o = T.shot_override(ov, e.shot, pass_, target)
        # what the next render reads: the retargeted entry when retargeted
        cur = J.current_entry(root, pass_, doc, shot, target, cache) if shot else None
        rdoc, rshot = cur if cur else (doc, shot)
        sfps = shot_fps(doc, shot, fps)
        out.append({
            "shot": e.shot,
            "orphan": e.orphan,
            "target": target,
            # request | override | script | episode | series | default
            "target_source": target_source,
            "built_target": built_target,
            "profile": shot.get("profile") if shot else None,
            "sequence": shot.get("sequence") if shot else None,
            "length": shot.get("length") if shot else None,
            # `dur: model`: the length is the build's estimate (the UI marks it ≈)
            **({"length_estimated": True} if shot and shot.get("length_estimated") else {}),
            # at the shot's own frame rate (its target's; the episode's for
            # every target that renders at it)
            "seconds": round(shot["length"] / sfps, 3) if shot else None,
            "size": shot.get("size") if shot else None,
            "subjects": shot.get("subjects", []) if shot else [],
            # a `continuous: multishot` group (docs/MULTISHOT.md): its script shots,
            # the frame each starts on in the take, its frames and size
            **({"multishot": shot["multishot"]} if shot and shot.get("multishot") else {}),
            # how it carries on from the shot before it in the cut (docs/CONTINUOUS.md):
            # the script's mode, that shot, and the frames a latent shot holds of it
            **({"continuous": {"mode": continuous[e.shot], "from": prev_in_cut,
                               **({"hold": int(rshot["hold"])} if rshot and rshot.get("hold") else {})}}
               if shot and e.shot in continuous else {}),
            # the first sentence of what happens, as the script says it (the board)
            **({"action": actions[e.shot]} if actions.get(e.shot) else {}),
            "audio_policy": shot.get("audio_policy") if shot else None,
            # how closely a dub copies its recording, as built (the script's
            # `retention:`, else the series' audio.retention, else the model's for the policy)
            **({"audio_retention": shot["audio_retention"]} if shot and shot.get("audio_retention") else {}),
            # the dub tracks it has (the Refs tab lists the shots with one), and
            # for those its lines, to read beside them
            **({"dub_tracks": n} if (n := len(T.take_numbers(root, T.PASSES[0], e.shot,
                                                              T.DUB_FOLDER))) else {}),
            **({"lines": ln} if (n or (T.shot_sound(ov, e.shot) or {}).get("mode") == "dub")
               and (ln := shot_lines(root, e.shot)) else {}),
            # the sound overrides.json sets (generate, clone, or a dub of a
            # track: its label), else null: the script's (audio_policy)
            **({"sound": sound_view(root, e.shot, T.shot_sound(ov, e.shot))}
               if T.shot_sound(ov, e.shot) else {}),
            "missing_refs": [{k: r.get(k) for k in ("slot", "kind", "path", "subject",
                                                    "anyway", "why")
                              if r.get(k) is not None}
                             for r in J.missing_refs(root, rdoc, rshot)] if shot else [],
            **({"retarget_error": f"can't compile {e.shot} for {target} "
                                  f"(rebuild the episode)"}
               if shot and cur is None else {}),
            "cut": {"take": chosen_take, "picked": e.take is not None, "pass": e.pass_,
                    "placeholder": e.placeholder, "usable": chosen_ok,
                    "trim_in": e.trim_in, "trim_out": e.trim_out, "locked": e.locked,
                    "note": e.note, "in_cut_file": e.in_cut_file,
                    # left out of the cut: assemble, Play all and Master skip it
                    "out": e.out,
                    # bookmarked to come back to (re-render, a new prompt)
                    "flag": e.flag,
                    # its mark for the face pass (R in the dailies): true, false
                    # (kept out), null: as faces_default
                    "refine_faces": e.refine_faces,
                    # the face pass it gets without a mark: its own post.faces, the
                    # series' "every shot"
                    "faces_default": P.faces_of(root, pass_, e.shot, {}, face_series,
                                                face_own)[0] is not None,
                    # its colour (seriesmith.color), applied by assemble; null: as shot
                    "color": e.color,
                    # frames from / to black, and of a dissolve from the clip before
                    "fade_in": e.fade_in, "fade_out": e.fade_out, "dissolve": e.dissolve,
                    # the cut take's real length (its sidecar's saved frame
                    # count; a `dur: model` take's is the model's), or None
                    "frames": take_frames(chosen) if chosen_ok else None,
                    # the frame rate of those frames (the take's, else the
                    # shot's build): Wan 14B takes are 16 fps in a 24 fps cut
                    "fps": (take_fps(chosen) if chosen_ok else None) or sfps,
                    # its place in this pass's cut, and in the script (None:
                    # an orphan); out of order when a move took it off the
                    # script's order
                    "order": order, "script_index": script_idx.get(e.shot),
                    "out_of_order": moved[order],
                    # where this clip's sound comes from (Phase 9d): the
                    # stored source, the file that will play, the badge
                    **effective_cut_audio(root, e, pass_, T.shot_sound(ov, e.shot), chosen.sidecar if chosen_ok else None,
                                          {**rshot, "_defaults": doc0.get("defaults", {})} if rshot else None,
                                          T.dub_offset(ov, e.shot), chosen.paths.h3_wav if chosen_ok else None,
                                          T.dub_model_sound(ov, e.shot))},
            # the shot's dialogue window on the recording (`track`), seconds
            **({"audio_in": shot["audio_in"], "audio_out": shot["audio_out"]}
               if shot and "audio_in" in shot and "audio_out" in shot else {}),
            "override": {"fields": sorted([k for k in o if k != "base_hash"]
                                          + (["target"] if T.shot_target(ov, e.shot) else [])),
                         "stale": bool(o.get("base_hash"))
                         and bool(rshot) and o["base_hash"] != J.story_hash(rshot)},
            "takes": [{
                "take": t.take, "status": t.status, "has_video": t.has_video,
                "seed": (t.sidecar or {}).get("seed"),
                "frames": take_frames(t),
                "fps": take_fps(t),
                # its size (the Upscale dialog works out what each scale makes)
                "width": (t.sidecar or {}).get("width"),
                "height": (t.sidecar or {}).get("height"),
                "seed_source": (t.sidecar or {}).get("seed_source"),
                "target": (t.sidecar or {}).get("target"),
                "note": (t.sidecar or {}).get("note", ""),
                "overrides": (t.sidecar or {}).get("overrides", []),
                # a Seedance draft (its final can be made from it), or a final made from one
                "draft": J.draft_of(t.sidecar),
                "from_draft": (t.sidecar or {}).get("from_draft"),
                # a voice take (rendered for its sound; never in the cut), or a
                # take dubbed to one: only when so
                # rendered with a sound overrides.json set (a dub's source)
                **({"sound": (t.sidecar or {})["sound"]} if (t.sidecar or {}).get("sound") else {}),
                # where a take seriesmith didn't render came from (takeimport)
                **take_origin(t.sidecar),
                "stale": take_stale(root, pass_, doc, shot, t.sidecar, target, cache,
                                    T.shot_sound(ov, e.shot))
                if shot else [],
                "thumb": take_rel(root, t, t.paths.thumb),
                "strip": take_rel(root, t, t.paths.strip),
                "mp4": take_rel(root, t, t.paths.mp4),
                # whose sound the cut plays for it (assemble's --audio auto)
                "audio": take_audio(root, t),
                "queued": (t.sidecar or {}).get("queued"),
                "finished": (t.sidecar or {}).get("finished"),
                **live_fields(t.status, t.sidecar or {}),
                # Phase 13: its upscale (null: never upscaled)
                "upscale": upscale_summary(root, t, cache),
                # its post (post; null: never post-processed)
                "post": post_summary(root, t),
                # what its checks ask to look at (takecheck; null: not checked)
                "checks": TC.summary(t.sidecar, t.paths.mp4, _listed_size(t, t.paths.mp4)),
            } for t in takes],
        })
        if not e.orphan and not e.out:
            prev_in_cut = e.shot
    # a clip out of line with the rest of its sequence (exposure, contrast, a cast,
    # saturation; its colour in the cut counted): the timeline's badge
    off = {}
    for clips in looks.values():
        off.update(COL.out_of_line(clips))
    for s in out:
        s["cut"]["look_off"] = off.get(s["shot"])
    d = doc0.get("defaults", {})
    track = episode_track(root)
    if track is not None:
        # how many shots the build gave a dialogue window (align's work)
        track["aligned"] = sum(1 for s in out if "audio_in" in s)
    return {"episode": doc0.get("episode", os.path.basename(root)),
            "title": doc0.get("title", ""), "pass": pass_,
            **episode_target_info(root, ov, J.shotlist_target(doc0).id),
            "fps": fps, "width": d.get("width"),
            "height": d.get("height"), "folder": folder or T.pass_subfolder(pass_),
            "track": track,
            "shots": out}


def effective_cut_audio(root: str, e: T.CutEntry, pass_: str, sound: dict | None, sidecar: dict | None,
                        entry: dict | None, offset: float, take_wav: str | None = None, model_sound: bool = False) -> dict:
    """What a cut entry's clip plays: its own `audio` if it has one (on purpose), else a dub the take
    wasn't rendered to (takes.cut_dub_spec, `audio_dub` true), else the take's own sound."""
    if e.audio:
        return {"audio": e.audio, **cut_audio(root, e, pass_)}
    spec = T.cut_dub_spec(root, e.shot, sound, sidecar, entry, offset, take_wav, model_sound)
    if not spec:
        return {"audio": None, **cut_audio(root, e, pass_)}
    f = T.audio_source_file(root, spec, pass_)
    return {"audio": spec, "audio_dub": True, "audio_file": rel(root, f) if f else None,
            "audio_why": ("the model's sound" if model_sound and T.rendered_to_dub(root, sound, e.shot, sidecar)
                          else f"dub: {T.audio_label(spec, pass_)}") + ("" if f else " (missing)")}


def cut_audio(root: str, e: T.CutEntry, pass_: str) -> dict:
    """{"audio_file", "audio_why"} for one cut entry: the file its audio
    source will actually play (relative to the episode; null for `none`, for
    no source, and for a source that isn't there) and the badge's text
    (takes.audio_label, with " (missing)" when the file is gone)."""
    if not e.audio:
        return {"audio_file": None, "audio_why": None}
    f = T.audio_source_file(root, e.audio, pass_)
    why = T.audio_label(e.audio, pass_)
    if f is None and e.audio["source"] != "none":
        why += " (missing)"
    return {"audio_file": rel(root, f) if f else None, "audio_why": why}


def take_audio(root: str, t: T.Take) -> str | None:
    """The file whose sound the cut plays for a take, relative to the
    episode: its mp4 if that has an audio stream, else its _h3.wav, else None
    (peaks.clip_audio, the rule of assemble's --audio auto)."""
    if t.facts is not None:
        which = t.facts["audio"]
        p = t.paths.mp4 if which == "mp4" else t.paths.h3_wav if which == "h3" else None
        return os.path.relpath(p, root).replace(os.sep, "/") if p else None
    p = PK.clip_audio(t.paths.mp4, t.paths.h3_wav)
    return rel(root, p) if p else None


def take_rel(root: str, t: T.Take, path: str) -> str | None:
    """rel() for one of a take's files, asked of its listing when it has one."""
    if not t.exists(path):
        return None
    if os.path.dirname(path) == t.paths.dir:
        return _dir_rel(root, t.paths.dir) + "/" + os.path.basename(path)
    return os.path.relpath(path, root).replace(os.sep, "/")


_DIR_REL: dict = {}


def _dir_rel(root: str, d: str) -> str:
    """A shot folder relative to its episode (forward slashes), worked out once."""
    key = (root, d)
    if key not in _DIR_REL:
        if len(_DIR_REL) > 20000:
            _DIR_REL.clear()
        _DIR_REL[key] = os.path.relpath(d, root).replace(os.sep, "/")
    return _DIR_REL[key]


def words_cache(recording: str) -> str:
    """Where align caches a recording's word timings."""
    return recording + ".words.json"


def has_words(recording: str) -> bool:
    """Whether a usable transcript sits beside the recording (align's rule:
    the cache is newer than the recording, else it transcribes again)."""
    cache = words_cache(recording)
    try:
        return os.path.getmtime(cache) >= os.path.getmtime(recording)
    except OSError:
        return False


def episode_track(root: str) -> dict | None:
    """The series config's recorded dialogue (`audio.track`, relative to the
    episode) as {"path" (relative to the episode, forward slashes; absolute
    when it is on another drive), "duration" (seconds), "rate" (Hz), "exists",
    "words" (a cached transcript sits beside it), "vocals" (its vocal stem
    sits beside it, fresh: vocals.py), "vocals_words" (the stem's transcript),
    "dub_from" (the series config's audio.dub_from: "recording" or "vocals")},
    or None when the series config names none. `aligned` (how many shots carry
    a window) is added by episode_status, which knows the shots."""
    from seriesmith import vocals as VOC
    cfg = episode_series_config(root)
    try:
        b = (T.read_json(cfg) or {}) if cfg else {}
    except ValueError:
        return None
    audio = b.get("audio") if isinstance(b, dict) else None
    track = audio.get("track") if isinstance(audio, dict) else None
    if not isinstance(track, str) or not track.strip():
        return None
    from seriesmith.core.paths import show_file
    full = show_file(root, track)
    try:
        path = os.path.relpath(full, root).replace(os.sep, "/")
    except ValueError:                                    # another drive
        path = full
    dub_from = VOC.dub_from(b)
    if not os.path.isfile(full):
        return {"path": path, "duration": None, "rate": None, "exists": False,
                "words": False, "vocals": False, "vocals_words": False, "dub_from": dub_from}
    info = PK.media_info(full)
    dur = info["duration"]
    stem = VOC.fresh(full)
    return {"path": path, "duration": round(dur, 6) if dur is not None else None,
            "rate": info["rate"], "exists": True, "words": has_words(full),
            "vocals": bool(stem), "vocals_words": bool(stem) and has_words(stem),
            "dub_from": dub_from}


def track_info(root: str, pass_: str = "proxy") -> dict | None:
    """episode_track with `aligned` (how many of the pass's shots carry a
    dialogue window), for the routes that change the recording without asking
    for the whole episode status."""
    track = episode_track(root)
    if track is not None:
        track["aligned"] = len(dialogue_windows(root, pass_, pass_fps(root, pass_)))
    return track


def episode_target_info(root: str, ov: dict | None = None, built: str | None = None) -> dict:
    """The episode's default video target now in force: {"target",
    "target_source": "editor" (overrides.json's episode target) | "series"
    (the series config's series.target) | "default", "series_target" (the
    series config's series.target, or None)}. `built` is the series
    target's shotlist's, when the series config names none."""
    ov = T.load_overrides(root) if ov is None else ov
    series = J.series_target(root)
    ep = T.episode_target(ov)
    if ep:
        return {"target": ep, "target_source": "editor", "series_target": series}
    if series:
        return {"target": series, "target_source": "series", "series_target": series}
    return {"target": J.TG.machine_default("video") if built is None else built,
            "target_source": "default", "series_target": None}


def set_episode_target(root: str, target: str | None) -> dict:
    """Set (or with None clear) the episode's video target in overrides.json;
    returns episode_target_info. ValueError (TargetError) for an id that
    isn't a video target. series.json is never written."""
    if target:
        J.check_video_target(target)
    ov = T.load_overrides(root)
    name = ""
    for ps in T.PASSES:
        if os.path.isfile(os.path.join(root, J.shotlist_rel(ps))):
            name = J.load_shotlist(root, ps).get("episode", "")
            break
    T.set_episode_target(ov, target or None, name or os.path.basename(os.path.normpath(root)))
    T.save_overrides(root, ov)
    return episode_target_info(root, ov)


def keeps_shot_target(ov: dict, want: str | None, built_target: str) -> str | None:
    """What a shot override's `target` should store for a request of `want`:
    None clears it. Without an episode target, the built target clears it
    too (the shot renders on it anyway). With one, the built target is kept
    as an explicit pin: the shot stays on its build's target while the rest
    of the episode follows the episode target."""
    if not want:
        return None
    if want == built_target and not T.episode_target(ov):
        return None
    return want


def _ep_path(root: str, p: str) -> tuple[str, str]:
    """(a ref path as the episode serves it: relative, forward slashes, maybe
    ../ beside a parent-folder series config; the file on disk)."""
    full = p if os.path.isabs(p) else os.path.join(root, p)
    try:
        r = os.path.relpath(full, root).replace(os.sep, "/")
    except ValueError:                                  # another drive
        r = full.replace(os.sep, "/")
    return r, full


def refs_used(root: str, job: J.Job) -> list[dict]:
    """The refs a shot's next render reads (its current target's ref slots),
    for the inspector: [{"id", "kind", "role", "path", "exists", "need",
    "thumb"}]. `role` is "subject", "plate", "first", "last", "voice",
    "recording" (a dub's dialogue track) or "reference_sheet" (the sheet or
    VACE reference a target composes at queue time: `path` is the latest
    take's kept copy, or null); `need` "required" or "optional"; `thumb` the
    file to show, relative to the episode (null when it isn't on disk)."""
    try:
        slots = J.ref_slots(job.doc, job.shot)
    except Exception:
        return []
    which = _ref_namer(root, job.id)
    out = []
    for r in slots:
        p = r.get("path") or ""
        rel_, full = _ep_path(root, p) if p else (None, "")
        exists = bool(p) and os.path.isfile(full)
        role, rid = which(r, full)
        need = "optional" if r.get("optional") else "required"
        out.append({"id": rid, "kind": r.get("kind", "image"), "role": role, "path": rel_,
                    "exists": exists, "need": need, "thumb": rel_ if exists else None,
                    "slot": r.get("slot")})
    t = J.job_target(job)
    rec = t.recipe
    if rec.get("reference_sheet") or rec.get("reference_image"):
        suffix = ((rec.get("reference_sheet") or {}).get("take_suffix")
                  or (rec.get("reference_image") or {}).get("take_suffix") or "")
        latest = None
        for tk in reversed(T.list_takes(root, job.pass_, job.id, job.folder)):
            f = os.path.join(tk.paths.dir, tk.paths.stem + suffix) if suffix else ""
            if f and os.path.isfile(f):
                latest = f
                break
        rel_ = _ep_path(root, latest)[0] if latest else None
        out.append({"id": None, "kind": "image", "role": "reference_sheet", "path": rel_,
                    "exists": bool(latest), "need": "required", "thumb": rel_,
                    "slot": "reference sheet" if rec.get("reference_sheet") else "reference image"})
    return out


def _ref_namer(root: str, shot_id: str):
    """A function naming the ref a shot's ref slot (or a take's sidecar `refs`
    entry) is: (role, ref id or None), given the slot and its file on disk."""
    cfg = J.series_config(root) or {}
    # a variant (`of:`) shares the subject's voice, and so its voice ref: there
    # is no voice:<variant> to point at (refs.series_refs)
    from seriesmith.core.series_config import variant_of
    variants = variant_of(cfg)
    plates = {}
    for lid, loc in (cfg.get("locations") or {}).items():
        if isinstance(loc, dict) and loc.get("plate"):
            # the episode's path, as the shot's slot names its file
            plates[os.path.normcase(os.path.normpath(os.path.join(root, loc["plate"])))] = lid

    def which(r: dict, full: str) -> tuple[str | None, str | None]:
        if r.get("role") in ("first", "last"):
            return r["role"], f"shot:{shot_id}:{r['role']}"
        if r.get("kind") == "audio":
            return (("voice", f"voice:{variants.get(r['subject'], r['subject'])}")
                    if r.get("subject") else ("recording", None))
        if r.get("subject"):
            return "subject", f"subject:{r['subject']}"
        if r.get("location"):
            return "plate", f"location:{r['location']}"
        lid = plates.get(os.path.normcase(os.path.normpath(full))) if full else None
        return "plate", (f"location:{lid}" if lid else None)
    return which


def take_detail(root: str, pass_: str, shot_id: str, take: int,
                folder: str | None = None) -> dict:
    """What one take was made with, for the gallery: its sidecar, the prompt its
    loader read (the take's frozen shotlist, not the shot's prompt now), and the
    pictures it was sent, each named by its ref, with the sha1 it had then (the
    page compares it with the ref's now). Two of the take's own files are read
    and nothing is planned, so opening one take costs one take."""
    t = T.get_take(root, pass_, shot_id, take, folder)
    if t is None:
        raise KeyError(f"{shot_id} has no take {take} in the {pass_} pass")
    sc = t.sidecar or {}
    frozen = T.read_json(t.paths.shotlist) if os.path.isfile(t.paths.shotlist) else None
    entry = next((x for x in (frozen or {}).get("shots") or [] if x.get("id") == shot_id), None)
    which = _ref_namer(root, shot_id)
    sent = []
    for r in sc.get("refs") or []:
        p = r.get("path") or ""
        rel_, full = _ep_path(root, p) if p else (None, "")
        role, rid = which(r, full)
        sent.append({"id": rid, "kind": r.get("kind", "image"), "role": r.get("role") or role,
                     "slot": r.get("slot"), "path": rel_, "sha1": r.get("sha1"),
                     "exists": bool(p) and os.path.isfile(full)})
    return {
        "shot": shot_id, "pass": pass_, "take": take, "status": t.status, "has_video": t.has_video,
        "sidecar": sc,
        "prompt": prompt_text(entry.get("prompt")) if entry else None,
        "refs": sent,
        "reference_image": reference_image(root, sc),
        "files": {k: rel(root, getattr(t.paths, k))
                  for k in ("mp4", "thumb", "strip", "shotlist", "h3_wav")
                  if os.path.isfile(getattr(t.paths, k))},
    }


def reference_image(root: str, sidecar: dict | None) -> str | None:
    """The reference sheet (ltx2_ingredients) or reference image (wan22_vace)
    a take rendered with, kept beside it: its path relative to the episode,
    or None."""
    for r in (sidecar or {}).get("refs") or []:
        if r.get("role") in ("sheet", "reference") and r.get("path"):
            rel_, full = _ep_path(root, r["path"])
            return rel_ if os.path.isfile(full) else None
    return None


def _job_view(job) -> dict:
    """A planned job as the inspector reads it. One shape for `effective` and
    `built_values`, so the two can always be compared field by field."""
    return {"prompt": prompt_text(job.prompt), "seed": job.seed,
            "seed_source": job.seed_source, "model": job.model,
            "loras": job.loras, "steps": job.steps, "target": job.target,
            "width": job.width, "height": job.height, "length": job.frames,
            # request | override | negative.txt | series | preset | none
            "negative": (None if job.negative_source == "none"
                         else J.job_values(job).get("negative") or ""),
            "negative_source": job.negative_source,
            **({"model_low": J.job_values(job).get("model_low")}
               if J.job_target(job).binding.specs("model_low") else {}),
            **({"error": job.error} if job.error else {}),
            **({"notes": list(job.notes)} if job.notes else {})}


def shot_detail(root: str, pass_: str, shot_id: str, folder: str | None = None,
                target: str | None = None) -> dict:
    """Everything the inspector shows for one shot in one pass: the built entry,
    the prompt it builds to, the override and the prompt a render would use now,
    and each take's full sidecar. `target` is what the next render uses,
    `built_target` what the build compiled it for; `effective` is that
    render's settings (a retargeted shot's are its new target's).

    `target` (P9) sizes the answer for a ONE-OFF run on that target instead of
    the shot's own, the way a render request's would: the frame grid is the
    target's, so `effective.length` and the size are what that run would really
    produce, not the preset's. Nothing is saved.

    `built_values` is the same shape as `effective` with every override
    dropped -- what the build compiled, on `built_target`. It comes from the
    same planner as `effective`, so the pair can't drift; it is absent when no
    override applies to the run being described, because it would then only
    repeat `effective`. That includes a one-off `target`: an override belongs to
    a target, so on another one none of them is in force."""
    try:
        doc, idx = J.find_shot(root, pass_, shot_id)
    except KeyError:
        raise KeyError(f"{shot_id} is not in {J.shotlist_rel(pass_)}") from None
    shot = doc["shots"][idx]
    ov = T.load_overrides(root)
    job = J.plan_job(root, pass_, doc, idx, J.RenderRequest(shot_id, target=target), ov, folder)
    eff = T.shot_override(ov, shot_id, pass_, job.target)
    cache: dict = {}
    takes = []
    for t in T.list_takes(root, pass_, shot_id, folder):
        takes.append({"take": t.take, "status": t.status, "has_video": t.has_video,
                      "stale": take_stale(root, pass_, doc, shot, t.sidecar, job.target, cache,
                                          T.shot_sound(ov, shot_id)),
                      "sidecar": t.sidecar,
                      # the reference sheet / VACE reference it rendered with, if kept
                      "reference_image": reference_image(root, t.sidecar),
                      "files": {k: rel(root, getattr(t.paths, k))
                                for k in ("mp4", "thumb", "strip", "shotlist", "h3_wav")
                                if os.path.isfile(getattr(t.paths, k))}})
    view = {k: v for k, v in eff.items() if k != "base_hash"}
    if T.shot_target(ov, shot_id):
        view["target"] = T.shot_target(ov, shot_id)
    return {
        "shot": shot_id, "pass": pass_, "index": idx, "target": job.target,
        "target_source": job.target_source,
        "built_target": job.built_target,
        "profile": shot.get("profile"), "built": shot,
        "built_prompt": prompt_text(shot.get("prompt")),
        # what the build compiled, for the inspector to show an override against
        # (the raw `built` entry above omits the series config's defaults)
        **({"built_values": _job_view(
                J.plan_job(root, pass_, doc, idx, J.RenderRequest(shot_id), {}, folder))}
           if view else {}),
        "override": view,
        "override_stale": bool(eff.get("base_hash")) and eff["base_hash"] != J.story_hash(job.shot),
        "effective": _job_view(job),
        "refs_used": refs_used(root, job),
        "takes": takes,
    }


def sweep(root: str, pass_: str, comfy_url: str, folder: str | None = None) -> int:
    as_of = T.now()
    try:
        alive = J.Comfy(comfy_url).alive()
    except Exception:
        return -1
    return sum(len(T.sweep_queued(T.list_takes(root, pass_, d["shots"][i]["id"], folder),
                                  alive, as_of=as_of))
               for d, i in J.episode_shots(root, pass_))
# ---------------------------------------------------------------------------
# editor operations: shared by the commands below and the ComfyUI routes
# ---------------------------------------------------------------------------

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL_ENV = {"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
HUB_TOKENS = ("HF_TOKEN", "HUGGING_FACE_HUB_TOKEN", "HUGGINGFACE_HUB_TOKEN")


def tool_env() -> dict[str, str]:
    """The environment a pipeline tool runs in: this one, less the keys it never needs (the
    Comfy API key, a provider's SERIESMITH_KEY_*: proc.clean_env), with TOOL_ENV. The
    Hugging Face token stays: align is seriesmith's own code and may fetch Whisper's models
    with it; ffmpeg and every other program get none."""
    hub = {k: v for k, v in os.environ.items() if k.upper() in HUB_TOKENS}
    return PROC.clean_env({**hub, **TOOL_ENV})


class NotUsable(Exception):
    """A pick of a take the cut can't use (queued, failed, or no mp4)."""
    http_status = 409               # api.handler answers it with this

    def __init__(self, take: T.Take):
        super().__init__(f"{take.shot} t{take.take:02d} is {take.status}"
                         + ("" if take.has_video else " with no mp4"))
        self.take = take


class NotQueued(Exception):
    """Cancel of a take that isn't queued any more."""
    http_status = 409               # api.handler answers it with this


class Locked(Exception):
    """A pick (or a CLI move or trim) of a shot whose cut entry is locked."""
    http_status = 409               # api.handler answers it with this


class CutError(ValueError):
    """A cut edit that can't be made: a bad trim, an unknown shot (400)."""
    http_status = 400               # api.handler answers it with this


def pick_take(root: str, pass_: str, shot_id: str, take: int | None,
              from_pass: str | None = None, force: bool = False) -> dict:
    """Point `pass_`'s cut at take `take` of `shot_id` (None: latest usable),
    from `from_pass` (default the same pass; the other one makes a placeholder).
    Writes cut.json and returns it. Raises KeyError for a shot in neither the
    script nor the cut, LookupError for a take that doesn't exist, NotUsable
    for a take that can't be cut in and Locked for a shot whose cut entry is
    locked (unless `force`, for either)."""
    src = from_pass or pass_
    doc = J.load_shotlist(root, pass_)
    order = [d["shots"][i]["id"] for d, i in J.episode_shots(root, pass_)]
    if not force:
        e = next((e for e in T.resolve_cut(T.load_cut(root), pass_, order)
                  if e.shot == shot_id), None)
        if e is not None and e.locked:
            raise Locked(f"{shot_id} is locked in the {pass_} cut")
    if take is not None:
        t = T.get_take(root, src, shot_id, take)
        if t is None:
            raise LookupError(f"{shot_id} has no take {take} in {src}")
        if not t.usable and not force:
            raise NotUsable(t)
    cut = T.pick(T.load_cut(root), pass_, order, shot_id, take, from_pass=src)
    cut.setdefault("episode", doc.get("episode", ""))
    T.save_cut(root, cut)
    return cut


def replace_cut(root: str, pass_: str, entries: list[dict]) -> dict:
    """Replace one pass's list in cut.json (reorder, trims, locks, audio
    sources). Entries are cut.json entries; shots not in the script are allowed
    (they become orphans). CutError for trims that aren't whole frames >= 0, or
    that leave less than one frame of the take the entry uses (when its frame
    count is known), and for an audio source that can't be played (check_audio).
    The old cut.json goes to _history/ (write_cut)."""
    T.pass_subfolder(pass_)                               # validates the pass
    entries = [dict(e) for e in entries]
    check_trims(root, pass_, entries)
    check_audio(root, pass_, entries)
    return write_cut(root, pass_, entries)


# ---------------------------------------------------------------------------
# cut edits (Phase 9b): the timeline's reorder, trims, locks, reset and copy
# ---------------------------------------------------------------------------

def write_cut(root: str, pass_: str, entries: list[dict]) -> dict:
    """Write `entries` as pass `pass_`'s list in cut.json and return the cut.
    The file as it was goes to <ep>/_history/cut.json.<stamp> first (the
    newest source.HISTORY_KEEP are kept); an edit that changes nothing
    writes nothing."""
    from seriesmith import source as SRC                        # it imports this module: not at the top
    cut = T.load_cut(root)
    new = copy.deepcopy(cut)
    new[pass_] = [dict(e) for e in entries]
    if "episode" not in new:
        try:
            new["episode"] = J.load_shotlist(root, pass_).get("episode", "")
        except FileNotFoundError:
            new["episode"] = os.path.basename(os.path.normpath(root))
    if new == cut:
        return cut
    path = os.path.join(root, T.CUT_FILE)
    if os.path.isfile(path):
        with open(path, "rb") as fh:
            SRC.save_history_bytes(root, T.CUT_FILE, fh.read())
    T.save_cut(root, new)
    return new


def pass_fps(root: str, pass_: str) -> float:
    """The frame rate a pass's cut (and its trims) counts in: assemble's (the
    series config's `series.fps`, else that pass's shotlist's, else 24)."""
    from seriesmith import assemble as ASM
    try:
        doc = J.load_shotlist(root, pass_)
    except FileNotFoundError:
        doc = {}
    return ASM.episode_fps(root, doc)


def script_order(root: str, pass_: str) -> list[str]:
    """Every shot of the pass's build in script order (every target's)."""
    return [d["shots"][i]["id"] for d, i in J.episode_shots(root, pass_)]


def take_span(root: str, e: T.CutEntry, fps: float) -> int | None:
    """How many of the cut's frames (at `fps`) the take a cut entry uses has,
    when its frame count is known (its sidecar's `frames`), else None. A take
    at another rate (Wan 14B's 16 fps) is counted by its duration."""
    try:
        chosen, _, ok = cut_take(root, e)
    except ValueError:                                    # an unknown pass
        return None
    n = take_frames(chosen) if ok else None
    if n is None:
        return None
    tf = take_fps(chosen) or fps
    return n if abs(tf - fps) < 1e-3 else max(1, round(n * fps / tf))


def cut_bounds(root: str, pass_: str, e: T.CutEntry, t: T.Take | None = None) -> tuple[int, int]:
    """(head, tail): how many of the take's own frames the cut skips before its in point and
    after its out point, as assemble plays the entry: the dialogue window kept from the head,
    then trim_in and trim_out, at the cut's rate (a take at another rate counted by duration).
    What continuity carries on from (its last frame shown) and leads into (its first): (0, 0)
    for an untrimmed take with no window, or one whose frame count isn't known."""
    if t is None:
        t, _, ok = cut_take(root, e)
        if not ok:
            t = None
    n = take_frames(t) if t is not None else None
    if not n:
        return 0, 0
    fps = pass_fps(root, pass_)
    tf = take_fps(t) or fps
    span = n if abs(tf - fps) < 1e-3 else max(1, round(n * fps / tf))     # at the cut's rate
    keep = dialogue_windows(root, pass_, fps).get(e.shot)
    end = min(keep, span) if keep else span
    head = max(0, e.trim_in)
    tail = span - end + max(0, e.trim_out)
    if head + tail >= span:
        return 0, 0                                       # trims that leave nothing: the take as is
    if abs(tf - fps) >= 1e-3:
        head, tail = round(head * tf / fps), round(tail * tf / fps)
    return min(head, n - 1), min(tail, n - 1 - min(head, n - 1))


def dialogue_windows(root: str, pass_: str, fps: float) -> dict[str, int]:
    """Shot id -> the frames its dialogue window keeps, rounded against the
    earliest window exactly as assemble does (shots without one left out)."""
    try:
        shots = [d["shots"][i] for d, i in J.episode_shots(root, pass_)]
    except FileNotFoundError:
        return {}
    wins = [s for s in shots if "audio_in" in s and "audio_out" in s]
    if not wins:
        return {}
    base = min(s["audio_in"] for s in wins)
    return {s["id"]: round((s["audio_out"] - base) * fps) - round((s["audio_in"] - base) * fps)
            for s in wins}


def _trim(v, what: str) -> int:
    if v is None:
        return 0
    if isinstance(v, bool) or not isinstance(v, int) or v < 0:
        raise CutError(f"{what} must be a whole number of frames >= 0, not {v!r}")
    return v


def check_trims(root: str, pass_: str, entries: list[dict]) -> None:
    """CutError for a trim that isn't a whole number >= 0, or trims that
    leave less than one frame of the take an entry uses (when its frame count
    is known; a take not rendered yet can be trimmed ahead). A shot with a
    dialogue window counts from the window's frames, as assemble cuts the
    clip to its window before the trims."""
    fps, windows = None, None
    for raw in entries:
        sid = raw.get("shot")
        ti = _trim(raw.get("trim_in"), f"{sid}: trim_in")
        to = _trim(raw.get("trim_out"), f"{sid}: trim_out")
        if not (ti or to):
            continue
        fps = fps or pass_fps(root, pass_)
        if windows is None:
            windows = dialogue_windows(root, pass_, fps)
        src = raw.get("pass") or pass_
        e = T.CutEntry(shot=sid, pass_=src, take=raw.get("take"), placeholder=src != pass_)
        span = take_span(root, e, fps)
        keep = windows.get(sid)
        if keep:
            span = keep if span is None else min(keep, span)
        if span is not None and span - ti - to < 1:
            which = f"t{e.take:02d}" if isinstance(e.take, int) else "its take"
            raise CutError(f"{sid}: trim_in {ti} + trim_out {to} leave nothing of "
                           f"{which} ({span} frames): at least one frame must stay")


def _inside(path: str, root: str) -> bool:
    try:
        return os.path.commonpath([os.path.normcase(os.path.realpath(path)),
                                   os.path.normcase(os.path.realpath(root))]) \
            == os.path.normcase(os.path.realpath(root))
    except ValueError:                                    # another drive
        return False


def episode_file(root: str, path: str) -> str:
    """A media file an audio source names, as a full path. It must be relative
    to the episode and stay inside it — or inside the folder of a
    parent-folder series config, where the series' own audio lives (the rule
    /seriesmith/file and /seriesmith/peaks follow). CutError otherwise, and for a file
    that isn't there."""
    parts = [p for p in str(path).replace("\\", "/").split("/") if p not in ("", ".")]
    if (str(path).startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", str(path))
            or "\x00" in str(path) or not parts):
        raise CutError(f"{path!r}: an audio path is relative to the episode")
    full = os.path.normpath(os.path.join(root, *parts))
    cfg = episode_series_config(root)
    home = os.path.dirname(os.path.abspath(cfg)) if cfg else root
    if not (_inside(full, root) or _inside(full, home)):
        raise CutError(f"{path}: an audio path must stay inside the episode")
    if not os.path.isfile(full):
        raise CutError(f"no audio file {path} in the episode")
    return full


def check_audio(root: str, pass_: str, entries: list[dict]) -> None:
    """Check each entry's `audio` and rewrite it in its stored form (in
    place). CutError for a bad shape (takes.audio_spec: an unknown key, a
    negative `start`, a gain outside 0..4), a take that doesn't exist or has
    no sound, or a file outside the episode, missing, or with no audio
    stream."""
    for raw in entries:
        if "audio" not in raw:
            continue
        sid = raw.get("shot")
        try:
            spec = T.audio_spec(raw.get("audio"), pass_)
        except ValueError as e:
            raise CutError(f"{sid}: {e}")
        if spec is None:
            raw.pop("audio", None)
            continue
        if spec["source"] == "take":
            label = T.audio_label(spec, pass_)
            t = T.get_take(root, spec["pass"], spec["shot"], spec["take"])
            if t is None:
                raise CutError(f"{sid}: audio from {label}: there is no such take "
                               f"in the {spec['pass']} pass")
            if PK.clip_audio(t.paths.mp4, t.paths.h3_wav) is None:
                raise CutError(f"{sid}: audio from {label}: that take has no sound")
        elif spec["source"] == "file":
            try:
                full = episode_file(root, spec["path"])
            except CutError as e:
                raise CutError(f"{sid}: {e}")
            if not PK.has_audio(full):
                raise CutError(f"{sid}: {spec['path']} has no audio stream")
        raw["audio"] = spec


def out_of_order(script_index: list[int | None]) -> list[bool]:
    """Which cut entries aren't where script order would put them: those
    outside the longest run that is in script order (so moving one shot flags
    that shot). None (an orphan) is never flagged."""
    import bisect
    items = [(i, v) for i, v in enumerate(script_index) if v is not None]
    tails_v: list[int] = []
    tails_k: list[int] = []
    prev: dict[int, int | None] = {}
    for k, (_, v) in enumerate(items):
        j = bisect.bisect_left(tails_v, v)
        prev[k] = tails_k[j - 1] if j > 0 else None
        if j == len(tails_v):
            tails_v.append(v)
            tails_k.append(k)
        else:
            tails_v[j], tails_k[j] = v, k
    keep = set()
    k = tails_k[-1] if tails_k else None
    while k is not None:
        keep.add(items[k][0])
        k = prev[k]
    return [v is not None and i not in keep for i, v in enumerate(script_index)]


def _entries_json(entries: list[T.CutEntry], pass_: str) -> list[dict]:
    return [T.cut_entry_to_json(e, pass_) for e in entries]


CUT_WHAT = ("order", "trims", "audio", "all")


def _what(what) -> tuple[bool, bool, bool]:
    if what not in CUT_WHAT:
        raise CutError(f"what must be one of {', '.join(CUT_WHAT)}, not {what!r}")
    return what in ("order", "all"), what in ("trims", "all"), what in ("audio", "all")


def reset_cut(root: str, pass_: str, what: str) -> dict:
    """Put a pass's cut back in script order (`order`; picks, locks and notes
    kept, orphans after the script's shots), clear its trims (`trims`) and/or
    its audio sources (`audio`) — a locked entry keeps both — or all of it
    (`all`). Returns the cut."""
    T.pass_subfolder(pass_)
    order, trims, audio = _what(what)
    idx = {sid: i for i, sid in enumerate(script_order(root, pass_))}
    entries = T.resolve_cut(T.load_cut(root), pass_, list(idx))
    if order:
        entries = (sorted((e for e in entries if not e.orphan), key=lambda e: idx[e.shot])
                   + [e for e in entries if e.orphan])
    for e in entries:
        if e.locked:
            continue
        if trims:
            e.trim_in = e.trim_out = 0
        if audio:
            e.audio = None
    return write_cut(root, pass_, _entries_json(entries, pass_))


def copy_cut(root: str, src: str, dst: str, what: str) -> dict:
    """Copy pass `src`'s order, trims and/or audio sources onto pass `dst`'s
    cut. Picks, locks and notes stay `dst`'s own. A shot only `dst` has stays
    after the shot it follows now. Trims are converted when the passes' frame
    rates differ (rounded to whole frames), and cut down (trim_out first) so
    that at least one frame of the take stays; audio sources are copied as
    they stand (a take source keeps the pass it names). A locked entry keeps
    its trims and its audio. Returns the cut."""
    T.pass_subfolder(src)
    T.pass_subfolder(dst)
    if src == dst:
        raise CutError("copy from the other pass: from and to are the same")
    order, trims, audio = _what(what)
    a = cut_entries(root, src)
    b = cut_entries(root, dst)
    if order:
        # the order includes what the other pass left out (a locked entry keeps its own)
        left = {e.shot: e.out for e in a}
        for e in b:
            if e.shot in left and not e.locked:
                e.out = left[e.shot]
        pos = {e.shot: i for i, e in enumerate(a)}
        out = sorted((e for e in b if e.shot in pos), key=lambda e: pos[e.shot])
        for i, e in enumerate(b):
            if e.shot in pos:
                continue
            at = 0
            if i > 0:
                at = next(j for j, x in enumerate(out) if x.shot == b[i - 1].shot) + 1
            out.insert(at, e)
        b = out
    if trims:
        fa, fb = pass_fps(root, src), pass_fps(root, dst)
        by = {e.shot: e for e in a}
        for e in b:
            s = by.get(e.shot)
            if s is None or e.locked:
                continue
            if abs(fa - fb) < 1e-3:
                ti, to = s.trim_in, s.trim_out
            else:
                ti, to = round(s.trim_in * fb / fa), round(s.trim_out * fb / fa)
            span = take_span(root, e, fb)
            if span is not None:
                over = ti + to - (span - 1)
                if over > 0:
                    less = min(to, over)
                    to, over = to - less, over - less
                    ti = max(0, ti - over)
            e.trim_in, e.trim_out = ti, to
    if audio:
        by = {e.shot: e for e in a}
        for e in b:
            s = by.get(e.shot)
            if s is None or e.locked:
                continue
            e.audio = copy.deepcopy(s.audio)
    return write_cut(root, dst, _entries_json(b, dst))


def _find(entries: list[T.CutEntry], shot_id: str, pass_: str) -> int:
    i = next((i for i, e in enumerate(entries) if e.shot == shot_id), None)
    if i is None:
        raise KeyError(f"{shot_id} is not in the {pass_} cut")
    return i


def move_shot(root: str, pass_: str, shot_id: str, anchor: str, after: bool,
              force: bool = False) -> dict:
    """Move `shot_id` just before (after) `anchor` in the pass's cut. Locked
    when the moved shot is locked (unless `force`); KeyError for a shot not
    in the cut."""
    if anchor == shot_id:
        raise CutError("move a shot before or after another shot, not itself")
    entries = cut_entries(root, pass_)
    e = entries.pop(_find(entries, shot_id, pass_))
    if e.locked and not force:
        raise Locked(f"{shot_id} is locked in the {pass_} cut: unlock it first")
    j = _find(entries, anchor, pass_)
    entries.insert(j + 1 if after else j, e)
    return write_cut(root, pass_, _entries_json(entries, pass_))


def reorder_cut(root: str, pass_: str, shots: list[str]) -> dict:
    """The listed shots first, in that order; every other entry after them in
    its current order."""
    entries = cut_entries(root, pass_)
    if len(set(shots)) != len(shots):
        raise CutError("a shot is listed twice")
    head = [entries[_find(entries, s, pass_)] for s in shots]
    rest = [e for e in entries if e.shot not in set(shots)]
    return write_cut(root, pass_, _entries_json(head + rest, pass_))


def check_takes(root: str, pass_: str, only: set[str] | None = None, redo: bool = False,
                say=None) -> dict:
    """Check (takecheck.record) every finished take of the pass that has no checks yet, or
    every one with `redo`: takes made before checks were. {"checked", "had"}."""
    checked = had = 0
    for sid in J.script_order(root):
        if only and sid not in only:
            continue
        for t in T.list_takes(root, pass_, sid):
            if t.status != "ok":
                continue
            if not redo and TC.checks_of(t.sidecar, t.paths.mp4) is not None:
                had += 1
                continue
            c = TC.record(root, t)
            if c is not None:
                checked += 1
                if say:
                    say(f"  {sid} t{t.take:02d}  {check_line(TC.summary(t.sidecar)) or 'ok'}")
    return {"checked": checked, "had": had}


def check_line(summary: dict | None) -> str:
    """A take's checks as `seriesmith takes` prints them: what to look at, or ""."""
    if not summary or not summary.get("flags"):
        return ""
    out = []
    if "cut" in summary["flags"]:
        out.append("CUT at " + ", ".join(f"{x:.2f}s" for x in summary["cuts"] if x is not None))
    if "words" in summary["flags"]:
        out.append(f"WORDS {summary['match']:.2f}: heard \"{summary.get('heard') or ''}\"")
    return "check: " + "; ".join(out)


def _listed_size(t: T.Take, path: str) -> int | None:
    """A take's file's size from its folder's listing, when it was listed from one (no stat)."""
    got = (t.files or {}).get(os.path.basename(path)) if t.files is not None else None
    return got[0] if got else None


def measure_looks(root: str, pass_: str) -> dict:
    """Record the look (color.record_look) of every take the pass's cut uses
    that has none yet: a take made before looks were recorded. {"measured":
    [shots], "had": n}. A take made now records its own when it finishes."""
    measured, had = [], 0
    for e in cut_entries(root, pass_):
        if e.orphan or e.out:
            continue
        t, _, ok = cut_take(root, e)
        if not ok or t is None:
            continue
        if COL.look_of(t.sidecar, t.paths.mp4) is not None:
            had += 1
        elif COL.record_look(t) is not None:
            measured.append(e.shot)
    return {"measured": measured, "had": had}


def match_colors(root: str, pass_: str, base: str, shots: list[str] | None = None,
                 by: str = "frame") -> dict:
    """The colour that brings each of `shots` in line with clip `base` in the
    pass's cut (seriesmith.color.match: the base as the cut colours it, each
    other clip's own colour replaced), worked out, not written: the editor
    sets them as one cut edit, so one undo takes them back. `shots` None: the
    rest of the base's sequence in the cut. `by`: what's compared
    (color.MATCH_BY: the whole frame, its skin, its brightness). Each clip is
    looked at over what the cut uses of its take (its trims). {"base", "colors": {shot: colour},
    "skipped": [{"shot", "why"}]}. CutError for a base that can't be matched to."""
    entries = cut_entries(root, pass_)
    entry = {e.shot: e for e in entries}
    seq = {d["shots"][i]["id"]: d["shots"][i].get("sequence")
           for d, i in J.episode_shots(root, pass_)}
    if base not in entry:
        raise CutError(f"{base} isn't in the {pass_} cut")

    def clip(e: T.CutEntry) -> dict:
        t, _, ok = cut_take(root, e)
        if not ok or t is None or not os.path.isfile(t.paths.mp4):
            raise CutError("it has no finished take in the cut")
        n = take_frames(t) or 0
        last = (n - 1 - e.trim_out) if n else e.trim_in
        return {"path": t.paths.mp4, "frames": COL.sample_frames(e.trim_in, last),
                **({"color": e.color} if e.color else {})}

    b = entry[base]
    try:
        base_clip = clip(b)
    except CutError as ex:
        raise CutError(f"{base}: {ex}") from None
    if shots is None:
        shots = [e.shot for e in entries
                 if e.shot != base and not e.orphan and not e.out
                 and seq.get(e.shot) == seq.get(base)]
    skipped, todo = [], []
    for sid in shots:
        e = entry.get(sid)
        why = ("it's the base" if sid == base else "it isn't in the cut" if e is None
               else "it's locked" if e.locked else "it's left out of the cut" if e.out else None)
        if why is None:
            try:
                todo.append((sid, clip(e)))
                continue
            except CutError as ex:
                why = str(ex)
        skipped.append({"shot": sid, "why": why})
    colors = {}
    if todo:
        for (sid, _), got in zip(todo, COL.match(base_clip, [c for _, c in todo], by)):
            if "error" in got:
                skipped.append({"shot": sid, "why": got["error"]})
            else:
                colors[sid] = got
    return {"base": base, "colors": colors, "skipped": skipped}


def set_cut_entry(root: str, pass_: str, shot_id: str, force: bool = False,
                  **fields) -> dict:
    """Change one entry's trim_in / trim_out / locked / note / audio / out /
    flag / refine_faces / color (a flag or a face mark is allowed on a locked
    entry: it changes nothing played). Trims, audio sources, colour and leaving it out on a locked entry
    are Locked unless `force`; trims and audio are checked as PUT
    /seriesmith/cut checks them, colour by seriesmith.color.check."""
    entries = cut_entries(root, pass_)
    e = entries[_find(entries, shot_id, pass_)]
    if ({"trim_in", "trim_out", "audio", "out", "color", *T.JOIN_FIELDS} & set(fields))             and e.locked and not force:
        raise Locked(f"{shot_id} is locked in the {pass_} cut: unlock it first")
    if "color" in fields:
        try:
            fields["color"] = COL.check(fields["color"]) or None
        except ValueError as ex:
            raise CutError(f"{shot_id}: {ex}") from None
    for k in T.JOIN_FIELDS:
        if k in fields:
            try:
                fields[k] = T.check_join_frames(k, fields[k])
            except ValueError as ex:
                raise CutError(f"{shot_id}: {ex}") from None
    for k, v in fields.items():
        setattr(e, k, v)
    out = _entries_json(entries, pass_)
    mine = [x for x in out if x["shot"] == shot_id]       # the same dicts as in `out`
    check_trims(root, pass_, mine)
    check_audio(root, pass_, mine)                        # rewrites `audio` in place
    return write_cut(root, pass_, out)


def pass_builds(root: str, shot_id: str,
                have: dict[str, dict] | None = None) -> dict[str, dict]:
    """{pass: the shot as that pass builds it now}, for each pass that has it.
    `have` maps passes to shotlists already loaded."""
    built = {}
    for ps in T.PASSES:
        try:
            d = (have or {}).get(ps)
            s = next((s for s in d["shots"] if s["id"] == shot_id), None) if d else None
            if s is None:
                fd, fi = J.find_shot(root, ps, shot_id)
                s = fd["shots"][fi]
        except (FileNotFoundError, KeyError):
            continue
        built[ps] = s
    return built


def pass_entries(root: str, shot_id: str, target: str | None = None) -> dict[str, dict]:
    """{pass: the entry a render of the shot on `target` uses now} (the built
    entry, or the shot retargeted), for each pass that builds it. Override
    base_hashes are stamped against these."""
    out = {}
    for ps in T.PASSES:
        try:
            d, i = J.find_shot(root, ps, shot_id)
        except (FileNotFoundError, KeyError):
            continue
        cur = J.current_entry(root, ps, d, d["shots"][i], target)
        if cur is not None:
            out[ps] = cur[1]
    return out


def shot_built_target(root: str, shot_id: str) -> str | None:
    """The target the build compiled a shot for (None: in no build)."""
    for ps in T.PASSES:
        try:
            return J.shotlist_target(J.find_shot(root, ps, shot_id)[0]).id
        except (FileNotFoundError, KeyError):
            continue
    return None


def set_shot_override(ov: dict, shot_id: str, built: dict[str, dict], passes,
                      shot_fields: dict | None = None,
                      pass_fields: dict | None = None,
                      target: str = T.DEFAULT_TARGET) -> None:
    """Change one shot's override in `ov` (not saved). `shot_fields` (seed,
    note) are shared; `pass_fields` (prompt, model, loras, steps) go to each
    pass in `passes`, stamped with that pass's `base_hash` (the story hash of
    `built[pass]`) whenever a value is set. None clears a field."""
    if shot_fields:
        T.set_override(ov, shot_id, target=target, **shot_fields)
    if pass_fields:
        stamp = any(v is not None for v in pass_fields.values())
        for ps in passes:
            # written against the shot as this pass builds it now
            extra = {"base_hash": J.story_hash(built[ps])} if stamp else {}
            T.set_override(ov, shot_id, ps, target, **extra, **pass_fields)


def clear_shot_override(ov: dict, shot_id: str, pass_: str | None = None,
                        target: str = T.DEFAULT_TARGET) -> None:
    """Drop one pass's fields (prompt, model, loras, steps), or with no pass
    the shot's whole override: both passes, seed and note."""
    if pass_ is None:
        T.set_override(ov, shot_id, target=target, **{f: None for f in T.SHOT_FIELDS})
    for ps in (T.PASSES if pass_ is None else [pass_]):
        T.set_override(ov, shot_id, ps, target, **{f: None for f in T.PASS_FIELDS})


def override_view(ov: dict, shot_id: str, built: dict[str, dict],
                  target: str = T.DEFAULT_TARGET) -> dict:
    """{pass: effective override without base_hash, plus `stale`}, both passes.
    A retargeted shot's `target` (shared by both passes) is in each pass's
    view. `built` is what each pass renders now (pass_entries)."""
    out = {}
    for ps in T.PASSES:
        eff = T.shot_override(ov, shot_id, ps, target)
        view = {k: v for k, v in eff.items() if k != "base_hash"}
        if T.shot_target(ov, shot_id):
            view["target"] = T.shot_target(ov, shot_id)
        view["stale"] = (bool(eff.get("base_hash")) and ps in built
                         and eff["base_hash"] != J.story_hash(built[ps]))
        out[ps] = view
    return out


def sweep_takes(root: str, pass_: str, comfy, folder: str | None = None,
                listed: dict | None = None) -> list[T.Take]:
    """Close every queued take whose ComfyUI job is gone; return the takes changed.

    `comfy` is a jobs.Comfy (anything with alive() and history()). The
    snapshot time is taken before the queue is read, as sweep_queued needs. A
    take whose job has left the queue is looked up in /history: an execution
    error marks it failed with the exception message; a job that finished is
    closed from what is on disk (finish_job, for a saver that didn't); anything
    else goes to sweep_queued. A take whose job is still pending or running is
    left alone. With ComfyUI away only the takes seriesmith's queue ran are
    swept (whether their job is still there doesn't need ComfyUI). `listed`,
    when given, gets {shot: its takes} as listed here (for episode_status,
    which then needn't list them again unless this changed any).
    """
    listed = {} if listed is None else listed
    name, kept = TF.store(root, pass_)

    def takes_of(sid):
        listed[sid] = TF.list_takes(root, pass_, sid, folder, kept, name)
        return listed[sid]

    as_of = T.now()
    try:
        alive = comfy.alive()
    except Exception:                     # noqa: BLE001  ComfyUI away: the queue's own only
        return T.sweep_queued([t for d, i in J.episode_shots(root, pass_)
                               for t in takes_of(d["shots"][i]["id"])
                               if (t.sidecar or {}).get("backend")], set(), as_of=as_of)
    changed = []
    for d, i in J.episode_shots(root, pass_):
        s = d["shots"][i]
        rest = []
        for t in takes_of(s["id"]):
            sc = t.sidecar or {}
            pid = sc.get("comfy_prompt_id")
            if sc.get("status") != "queued" or not pid or pid in alive:
                rest.append(t)
                continue
            try:
                entry = comfy.history(pid)
            except Exception:
                entry = None
            err = J.execution_error(entry)
            if err is not None:
                J.mark_failed(t, err)
                changed.append(t)
            elif J.execution_done(entry):
                J.finish_job(t)
                changed.append(t)
            else:
                rest.append(t)
        changed += T.sweep_queued(rest, alive, as_of=as_of)
    return changed


def cancel_take(root: str, pass_: str, shot_id: str, take: int, comfy,
                folder: str | None = None) -> T.Take:
    """Cancel a queued take: delete its job from ComfyUI's queue if pending,
    interrupt it if running, and mark the take failed ("cancelled"). Raises
    LookupError for no such take, NotQueued if it isn't queued."""
    t = T.get_take(root, pass_, shot_id, take, folder)
    if t is None:
        raise LookupError(f"{shot_id} has no take {take} in {pass_}")
    if t.status != "queued":
        raise NotQueued(f"{shot_id} t{take:02d} is {t.status}, not queued")
    pid = (t.sidecar or {}).get("comfy_prompt_id")
    if pid:
        running, pending = comfy.queue_ids()
        if pid in pending:
            comfy.delete_queued([pid])
        elif pid in running:
            comfy.interrupt(pid)
    J.mark_failed(t, "cancelled")
    return t


def take_files(root: str, t: T.Take) -> list[str]:
    """Every file of a take in its shot folder: the sidecar and whatever
    shares its stem (mp4, thumbnail, strip, frozen shotlist, H3 wav, kept
    reference sheet), plus any file the sidecar names there."""
    files = set(T.stem_files(t.paths.dir, t.paths.stem))
    sc = t.sidecar or {}
    named = [sc.get(k) for k in ("mp4", "thumb", "strip")]
    named += [r.get("path") for r in (sc.get("refs") or [])
              if isinstance(r, dict) and r.get("role") in ("sheet", "reference")]
    here = os.path.normcase(os.path.abspath(t.paths.dir))
    for n in named:
        if not isinstance(n, str) or not n:
            continue
        if os.path.isabs(n):
            full = n
        elif os.path.basename(n) == n:                    # a file name: beside the sidecar
            full = os.path.join(t.paths.dir, n)
        else:                                            # relative to the episode
            full = os.path.join(root, n)
        full = os.path.abspath(full)
        if os.path.normcase(os.path.dirname(full)) == here and os.path.isfile(full):
            files.add(full)
    return sorted(files)


def discard_take(root: str, pass_: str, shot_id: str, take: int,
                 folder: str | None = None) -> dict:
    """Move a take (its sidecar and every output: take_files) to
    <renders>/_trash/<shot>/, names kept, so nothing lists it and it can be
    put back by hand; its number is not given out again. A cut entry that
    picks it (in either pass's list, when its take comes from `pass_`) goes
    back to the latest usable take. Returns {"shot", "take", "pass", "moved":
    [the new paths, relative to the episode], "cut_changed"}. Raises
    LookupError for no such take, T.StillQueued for a queued one (cancel it
    first)."""
    t = T.get_take(root, pass_, shot_id, take, folder)
    if t is None:
        raise LookupError(f"{shot_id} has no take {take} in {pass_}")
    if t.status == "queued":
        raise T.StillQueued(f"{shot_id} {pass_} t{take:02d} is queued: cancel it first")
    moved = T.discard_files(take_files(root, t), T.trash_dir(root, pass_, shot_id, folder))
    cut = T.load_cut(root)
    changed = False
    for list_pass in T.PASSES:
        for e in cut.get(list_pass) or []:
            if (isinstance(e, dict) and e.get("shot") == shot_id and e.get("take") == take
                    and (e.get("pass") or list_pass) == pass_):
                del e["take"]
                changed = True
    if changed:
        T.save_cut(root, cut)
    return {"shot": shot_id, "take": take, "pass": pass_,
            "moved": [os.path.relpath(m, root).replace(os.sep, "/") for m in moved],
            "cut_changed": changed}


def queue_shots(root: str, pass_: str, shot_ids: list[str] | None,
                template: J.RenderRequest, comfy, base,
                folder: str | None = None, model_resolve=J.DEFAULT,
                model_cache=J.DEFAULT, model_list=None,
                review_copy: bool = False, save_frames: bool | None = None,
                runner=None, backend: str | None = None) -> dict:
    """Plan and queue a take for each shot (every shot when `shot_ids` is
    None), as render does, without waiting for any of them.

    `base` is the workflow: one API graph for every shot (a single-target
    episode), or a function (target id -> API graph) for episodes whose shots
    render on different targets. A job's input images (keyframes) are
    uploaded to ComfyUI first (jobs.stage_inputs). Its model files are
    resolved to installed ones first (jobs.resolve_models: ComfyUI's
    lists, from `model_list(folder, class_type, field)` or `comfy`'s
    /object_info): a missing required file skips the shot, with
    `missing_files` saying what to download; a missing accelerator renders
    the base preset. Then they are checked (jobs.check_models, with
    `model_resolve` and `model_cache`): a file of another family skips the
    shot, with `model_mismatch` listing the checks, unless the template
    allows it.

    `review_copy` keeps the workflow's own SaveVideo branch, so ComfyUI writes a
    second copy of the video into its output folder (only a target with
    `review_nodes` has one; off by default, since the take is already saved).
    `save_frames` (None: whatever the workflow says) also writes the take's
    frames as a PNG sequence in `<take>/frames/`, for retouching a shot that is
    right but for a frame or two. It costs ~2.5 s a shot and ~16-50 GB an
    episode, so it is asked for per render.

    Each take goes on seriesmith's queue (`runner`, runner.Runner), rendered
    on the backend jobs.backend_choice gives it (`backend` asks for one); its
    prompt_id is the queue's job id and `backend` says where. `comfy` (this
    machine's ComfyUI, or None) is only asked: its model lists, and whether
    the duration head is installed.

    Returns {"queued": [{shot, take, prompt_id, seed, seed_source, target}],
    "skipped": [{shot, take, reason}], "errors": [{shot, error, take?}]}. A
    shot that fails to queue has its take marked failed; the others still queue.
    A held picture with lines and no sound set isn't queued: it's in
    "voice_first", for the caller to voice and then hold (api._voice_hold).
    """
    docs = J.load_shotlists(root, pass_)
    ov = T.load_overrides(root)
    index = {d["shots"][i]["id"]: (d, i) for d, i in J.episode_shots(root, pass_, docs)}
    if runner is None:
        raise ValueError("queue_shots needs seriesmith's queue (runner.Runner)")
    out = {"queued": [], "skipped": [], "errors": []}
    listing = J.model_lister(comfy, model_list)
    clouds: dict = {}

    def cloud_listing(job, ov):
        """The model files Comfy Cloud has, for a job that renders there (a
        missing accelerator LoRA renders the base preset); None otherwise."""
        try:
            name = J.backend_choice(ov, job.id, J.job_target(job), backend, root)[0]
        except ValueError:
            return None
        b = runner.backends.get(name)
        if b is None or not b.own_models:
            return None
        if name not in clouds:
            clouds[name] = J.model_lister(b)
        return clouds[name]
    queued_ids: dict[str, str] = {}          # runner: shot -> its queue job, for `after`
    cut_order = None
    spoken = None                            # the script's shots with lines, read when a hold asks
    for sid in (shot_ids if shot_ids is not None else list(index)):
        if sid not in index:
            out["errors"].append({"shot": sid, "error": f"{sid} is not in "
                                  + J.shotlist_rel(pass_).replace(os.sep, "/")})
            continue
        req = copy.copy(template)
        req.shot_id = sid
        doc, i = index[sid]
        job = J.plan_job(root, pass_, doc, i, req, ov, folder)
        if job.action == "busy":
            out["skipped"].append({"shot": sid, "take": job.take,
                                   "reason": f"t{job.take:02d} is still queued"})
            continue
        if job.action == "skip":
            out["skipped"].append({"shot": sid, "take": job.take,
                                   "reason": "has a usable take (pass redo: true)"})
            continue
        if job.action == "blocked":
            out["skipped"].append({"shot": sid, "reason": job.blocked_reason(),
                                   "missing_refs": job.missing})
            continue
        if job.action == "error":
            out["errors"].append({"shot": sid, "error": job.error})
            continue
        if HO.is_hold(J.job_target(job)) and not template.dub_track and job.sound is None:
            # a held picture with lines and no sound set voices them first (docs/HOLD_VOICES.md):
            # the caller queues the voice, then the hold over it (api._voice_hold)
            if spoken is None:
                from seriesmith import lines as LN
                spoken = {s["id"] for s in LN.script_shots(root) if s["lines"]}
            if sid in spoken:
                out.setdefault("voice_first", []).append(sid)
                continue
        if HO.is_hold(J.job_target(job)):
            # a held picture: no model, no backend; ffmpeg on the local lane
            try:
                take, qid = runner.enqueue_hold(job, continuity=job.continuity,
                                                after=queued_ids.get((job.continuity or {})
                                                                     .get("after")))
            except Exception as e:
                out["errors"].append({"shot": sid, "error": str(e)[:800]})
                continue
            queued_ids[sid] = qid
            out["queued"].append({"shot": sid, "take": take.take, "prompt_id": qid,
                                  "seed": job.seed, "seed_source": job.seed_source,
                                  "target": job.target, "backend": "this machine"})
            continue
        J.resolve_models(job, cloud_listing(job, ov) or listing, model_resolve, model_cache)
        if job.action == "missing_files":
            out["skipped"].append({"shot": sid, "target": job.target,
                                   "reason": "model files not installed: "
                                             + job.missing_files_note(),
                                   "missing_files": [
                                       {k: m.get(k) for k in ("param", "tier", "want", "family",
                                                              "folder", "url", "source")}
                                       for m in job.missing_files]})
            continue
        J.check_models(job, model_resolve, model_cache)
        if job.action == "mismatch":
            out["skipped"].append({"shot": sid, "reason": "model mismatch: " + job.mismatch_note()
                                   + " (pass allow_model_mismatch: true to render anyway)",
                                   "model_mismatch": [c for c in job.model_checks if c["block"]]})
            continue
        # the take reserved now, staged and rendered on its backend when its
        # job starts (runner.Runner), the queue's job id as its prompt id. A
        # shot continuing another (a live continuity first frame, or
        # `continuous: latent`) waits for the job of the shot before it in the
        # cut, when that is in this batch.
        try:
            t = J.job_target(job)
            graph = None if J.TG.is_hosted(t.spec) else (
                base(job.target) if callable(base) else base)
            name, _src, note = J.backend_choice(ov, sid, t, backend, root)
            if note:
                job.notes.append(note)
            live = job.continuity
            before = (live or {}).get("after") if live else None
            if before is None and (job.recompiled or job.shot).get("hold"):
                if cut_order is None:
                    cut_order = [e.shot for e in cut_entries(root, pass_)]
                k = cut_order.index(sid) if sid in cut_order else 0
                before = cut_order[k - 1] if k > 0 else None
            take, qid = runner.enqueue_render(job, graph, name, probe=comfy,
                                              continuity=live,
                                              after=queued_ids.get(before),
                                              save_frames=save_frames,
                                              review_copy=review_copy)
            queued_ids[sid] = qid
        except Exception as e:
            out["errors"].append({"shot": sid, "error": str(e)[:800]})
            continue
        out["queued"].append({"shot": sid, "take": take.take, "prompt_id": qid,
                              "seed": job.seed, "seed_source": job.seed_source,
                              "target": job.target, "backend": name})
    return out


# ---------------------------------------------------------------------------
# readiness: can this ComfyUI render each target, and what is missing?
# ---------------------------------------------------------------------------

READY_STATUSES = ("ready", "degraded", "not_ready", "unknown")
_NODES: dict = {}


def _graph_key(graph: dict | None) -> str:
    """A short digest of a graph's shape, for the node check's cache key. "" for
    no graph (the repo's copy, which only changes when the repo does)."""
    if not graph:
        return ""
    import hashlib
    import json as _json
    blob = _json.dumps(J.graph_fingerprint(graph), sort_keys=True, default=str)
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()[:16]


def live_fields(status: str, rec: dict) -> dict:
    """A take's (or its upscale's, its post's) ComfyUI prompt id while it's queued (the
    progress events name it) and its save notes when it failed (the error shown):
    the rest of the time they are the take's detail (GET /seriesmith/take), not the
    episode's list, which carries them for every take."""
    return {"comfy_prompt_id": rec.get("comfy_prompt_id") if status == "queued" else None,
            "save_notes": rec.get("save_notes", "") if status == "failed" else ""}


def upscale_summary(root: str, t: T.Take, cache: dict | None = None) -> dict | None:
    """A take's upscale for the editor (None: it has none): status, whether
    it is fresh (made from the take as it is now), its size and file, Keep,
    and how it stands against the series' master recipe (Phase 13e)."""
    if t.facts is not None:
        if t.facts["up"] is None:
            return None
        up = t.facts["up"]
    elif not os.path.isfile(t.paths.up_sidecar):
        return None
    else:
        up = T.upscale_of(t) or {}
    cache = {} if cache is None else cache
    if "master_recipe" not in cache:
        cache["master_recipe"] = U.master_recipe(root)
        cache["shot_recipes"] = U.shot_recipes(root) if cache["master_recipe"] else {}
    match = (U.recipe_status(root, t, cache["master_recipe"], cache["shot_recipes"], up)
             if up.get("status") == "ok" and cache["master_recipe"] else None)
    return {"status": up.get("status", "queued"), "fresh": bool(up.get("fresh")),
            "width": up.get("width"), "height": up.get("height"),
            "route": up.get("route"), "start_step": up.get("start_step"),
            "method": up.get("method", "latent"), "pixel_model": up.get("pixel_model"),
            "seedvr2_model": up.get("seedvr2_model"), "ltx_lora": up.get("ltx_lora"),
            "steppe_model": up.get("steppe_model"),
            "then_pixel": up.get("then_pixel"),
            "deliver": up.get("deliver"),
            "keep": bool(up.get("keep")),
            # same | different | unknown (before upscales recorded it) | null (no recipe)
            "recipe_match": match,
            "on_upscale": up.get("on_upscale"),
            "encoder": up.get("encoder"), "precision": up.get("precision"),
            "finish": up.get("finish"),
            "mp4": take_rel(root, t, t.paths.up_mp4),
            **live_fields(up.get("status", "queued"), up)}


def post_summary(root: str, t: T.Take) -> dict | None:
    """A take's post for the editor (None: it has none): status, whether it is
    fresh (made from its upscale as it is now), what it did, its size and file."""
    if t.facts is not None:
        if t.facts["post"] is None:
            return None
        po = t.facts["post"]
    elif not os.path.isfile(t.paths.post_sidecar):
        return None
    else:
        po = T.post_of(t) or {}
    return {"status": po.get("status", "queued"), "fresh": bool(po.get("fresh")),
            "recipe": po.get("recipe"), "width": po.get("width"), "height": po.get("height"),
            "mp4": take_rel(root, t, t.paths.post_mp4),
            **live_fields(po.get("status", "queued"), po)}


def target_nodes(t, graph: dict | None = None, where: str = "") -> dict[str, dict]:
    """{node class: {"tier", "feature"}} a target's renders need: its
    workflow's classes as a job's graph keeps them (the saver in place, then
    pruned to what the saver needs), its loader and saver, and target.json's
    `nodes`. A class the binding can bypass is optional.

    `graph` is the workflow a render would use now (jobs.target_graph_source,
    which the routes and the CLI pass: a graph saved in the running ComfyUI
    wins over the repo's copy, so readiness must judge that one). Without it,
    the repo's copy.

    Cached per target and per graph: the key carries the graph's own shape, not
    just where it came from, because a workflow saved in ComfyUI keeps its name
    when it is edited — keying on the name alone would answer for the graph as
    it was when this ComfyUI started."""
    key = (t.id, where, _graph_key(graph))
    if key in _NODES:
        return _NODES[key]
    b = t.binding
    need: dict[str, dict] = {}
    try:
        g = copy.deepcopy(graph) if graph is not None else (
            J.load_graph(b.workflow) if b.workflow and os.path.isfile(b.workflow) else {})
        if g and b.saver.get("replace"):
            J.prepare_saver(g, b)
        # a job patches a value into every widget the binding names, cutting
        # whatever fed it (the LTX prompt enhancer): do the same before pruning
        for name in b.params:
            for spec in b.specs(name):
                if not (spec.get("class_type") and spec.get("field")):
                    continue
                try:
                    ids = J.select_nodes(g, spec)
                except ValueError:
                    continue
                for nid in ids:
                    if isinstance(g[nid]["inputs"].get(spec["field"]), list):
                        g[nid]["inputs"][spec["field"]] = ""
        if g and b.prune and b.saver_class:
            J.prune(g, J.node_of(g, b.saver_class))
        classes = {v["class_type"] for v in g.values()}
    except Exception:
        classes = set()
    if b.saver.get("replaces"):                          # krea2: the saver takes SaveImage's place
        classes.discard(b.saver["replaces"])
    # h3pipe's loader, saver and chain nodes are sent as seriesmith's own; an
    # image or voice saver as the SaveImage / SaveAudio it took the place of
    kept = (b.saver.get("replace") or {}).get("class_type") or b.saver.get("replaces")

    def sent(c):
        return kept if c in J.KEPT_SAVE and kept else J.SENT_AS.get(c, c)
    for c in sorted({sent(x) for x in
                     classes | {x for x in (b.loader_class, b.saver_class) if x}}):
        need[c] = {"tier": "required", "feature": ""}
    # a node the job can do without (binding `bypass_if_missing`): spliced out
    # where it isn't installed (backends/native.py), so only a feature is lost
    for c in b.bypass:
        if c in need:
            need[c] = {"tier": "optional", "feature": f"{c} (rendered without it)"}
    need.update(t.nodes)
    _NODES[key] = need
    return need


PACK_FEATURE = ("seriesmith's node pack (without it: no latent continuity, kept latents, "
                "upscales or posts; shots render through ComfyUI's own nodes)")


def readiness(targets, object_info: dict | None, resolve=None, cache=None,
              extra: dict | None = None, series_cfg: dict | None = None,
              error: str = "", graph_of=None, hub_has=None) -> dict[str, dict]:
    """{target id: readiness} for each target (docs/API.md "Readiness"):

      {"status": "ready" | "degraded" | "not_ready" | "unknown",
       "missing": [{"param", "tier", "want", "family", "label", "folder", "url",
                    "source", "feature"?, "passes"}],
       "resolved": {param: {"want", "using", "how", "tier"}}  (the final pass),
       "by_pass": {pass: resolved},
       "features_off": [...], "nodes_missing": [...]}

    `graph_of(target) -> (graph, where)` is the workflow each target would
    render with now (the routes and the CLI pass one built from
    jobs.target_graph_source, so a graph saved in the running ComfyUI is what
    the node check judges); None means the repo's copy, as before.

    `object_info` is ComfyUI's /object_info (None: it didn't answer, so
    every target is "unknown", with `error`). Each pass's files (the
    target's presets, the series config's pass blocks over them when
    `series_cfg` is given) resolve against the loaders' choices
    (targets.resolve_models); a missing accelerator is judged through the
    pass's `base`. not_ready: a required file or node is missing;
    degraded: only accelerators or optional files (or optional nodes).

    `hub_has(item) -> bool | None` says whether what a target's node pack
    would fetch by itself (target.json `fetches`: features.fetch_items) is
    here (hubcache.present, for a ComfyUI on this machine): one that isn't is
    a required file missing (param "fetches", its repo as `want`, the
    Features window's Install fetches it), so the job never goes to fetch it
    silently. None (a ComfyUI elsewhere, the tests): not asked."""
    out = {}
    for t in targets:
        if HO.is_hold(t):
            # held here by ffmpeg: nothing of ComfyUI's, nothing to install
            out[t.id] = {"status": "ready", "missing": [], "resolved": {},
                         "by_pass": {p: {} for p in J.TG.PASSES}, "features_off": [],
                         "nodes_missing": []}
            continue
        if J.TG.is_hosted(t.spec):
            # one call to its provider: no files, no nodes, whatever ComfyUI says
            out[t.id] = {"status": "ready", "missing": [], "resolved": {},
                         "by_pass": {p: {} for p in t.presets}, "features_off": [],
                         "nodes_missing": []}
            continue
        if object_info is None:
            out[t.id] = {"status": "unknown", "missing": [], "resolved": {}, "by_pass": {},
                         "features_off": [], "nodes_missing": [],
                         "error": error or "ComfyUI didn't answer"}
            continue

        def listing(spec, info=object_info):
            ct, fld = spec.get("class_type"), spec.get("field")
            return J.choices_in(info, ct, fld, strict=True) if ct and fld else None

        missing: dict[tuple, dict] = {}
        blocked = False
        features_off: list[str] = []
        by_pass = {}
        for pass_ in t.presets:
            try:
                wanted = J.TG.wanted_files(t, pass_, series_cfg)
            except Exception:                           # a series config the preset can't read
                wanted = J.TG.wanted_files(t, pass_, None)
            r = J.TG.resolve_models(t, pass_, wanted, listing, resolve, extra, cache,
                                    J.TG.lora_slot(t, pass_, series_cfg))
            by_pass[pass_] = r["resolved"]
            blocked = blocked or bool(r["blocked"])
            for m in r["missing"]:
                key = (m["param"], m["want"])
                if key in missing:
                    missing[key]["passes"].append(pass_)
                else:
                    missing[key] = dict(m, passes=[pass_])
            for f in r["features_off"]:
                if f not in features_off:
                    features_off.append(f)
        if hub_has is not None:
            from seriesmith import features as FT
            from seriesmith import hubcache as HC
            for item in FT.fetch_items(t):
                if hub_has(item) is False:
                    blocked = True
                    missing[("fetches", item.name)] = {
                        "param": "fetches", "tier": "required", "want": item.name,
                        "family": None, "label": item.label or item.name,
                        "folder": (f"{item.folder}/{HC.in_folder(item)}" if item.folder not in HC.PLACES
                                   else None),
                        "url": item.url,
                        "source": f"{HC.where_text(item)}: download it in the Features window "
                                  f"({FT.feature_label_of(item)}), never by the node pack itself",
                        "passes": list(t.presets)}
        nodes_missing = []
        for cls, spec in target_nodes(t, *(graph_of(t) if graph_of else (None, ""))).items():
            if cls in object_info:
                continue
            if cls in (J.PORTABLE_LOADER, J.PORTABLE_SAVER):
                # without seriesmith's node pack the shot is lowered to ComfyUI's
                # own nodes (cloud.without_pack): it renders, with less kept
                spec = {"tier": "optional", "feature": PACK_FEATURE}
            nodes_missing.append(cls)
            if spec["tier"] == "optional":
                if spec["feature"] and spec["feature"] not in features_off:
                    features_off.append(spec["feature"])
            else:
                blocked = True
        status = ("not_ready" if blocked
                  else "degraded" if missing or nodes_missing else "ready")
        out[t.id] = {"status": status, "missing": list(missing.values()),
                     "resolved": by_pass.get("final") or next(iter(by_pass.values()), {}),
                     "by_pass": by_pass, "features_off": features_off,
                     "nodes_missing": nodes_missing}
        # Phase 13: whether its takes can be upscaled here (never affects `status`)
        up = U.upscale_readiness(t, object_info)
        if up is not None:
            out[t.id]["upscale"] = up
    return out


def detect_defaults(ready: dict[str, dict], candidates: dict[str, list]) -> dict[str, str]:
    """{kind: target id} the default model for each kind on this machine,
    from readiness (`ready`, {target id: readiness}) and each kind's
    candidates in the order they're preferred (targets.default_candidates):
    the first that is ready, else the first that renders degraded (an
    accelerator or an optional node missing). A kind with none installed is
    left out: the built-in default stays, and What's missing says what to get."""
    out = {}
    for kind, ts in candidates.items():
        ids = [getattr(t, "id", t) for t in ts]
        for want in ("ready", "degraded"):
            hit = next((i for i in ids if (ready.get(i) or {}).get("status") == want), None)
            if hit:
                out[kind] = hit
                break
    return out


def ready_line(tid: str, r: dict) -> str:
    """One target's readiness, one line: status and what's missing."""
    n = len(r["missing"]) + len(r["nodes_missing"])
    what = []
    for tier in ("required", "accelerator", "optional"):
        k = sum(1 for m in r["missing"] if m["tier"] == tier)
        if k:
            what.append(f"{k} {tier}")
    if r["nodes_missing"]:
        what.append(f"{len(r['nodes_missing'])} node(s)")
    return f"  {tid:<20} {r['status']:<10}" + (f" missing {', '.join(what)}" if n else "")


# ---------------------------------------------------------------------------
# the workflow in force (Phase 11)
# ---------------------------------------------------------------------------

GRAPH_LABELS = {"env": "$ENV", "comfy": "saved in ComfyUI", "saved": "$COMFYUI_PATH",
                "repo": "repo copy", "none": "none found"}


def target_graphs(targets, comfy_url: str | None = None) -> dict[str, dict]:
    """{target id: which graph its next render uses} (jobs.target_graph_source
    with the graph itself, for the node check). ComfyUI's saved workflows are
    listed once, so a machine that has saved none is one request, not one per
    target. A target whose workflow can't be read anywhere is reported, not
    raised."""
    saved = None
    if comfy_url:
        try:
            saved = set(J.Comfy(comfy_url).list_userdata("workflows"))
        except OSError:
            # ComfyUI isn't there: none of its workflows can be read, so none is
            # asked for (one per target took ~2 s each to fail on Windows)
            saved = set()
        except Exception:
            saved = None                                  # ask per target instead
    out = {}
    for t in targets:
        try:
            out[t.id] = J.target_graph_source(t, comfy_url, with_graph=True, saved_names=saved)
        except Exception as e:                            # pragma: no cover - defensive
            out[t.id] = {"name": t.binding.workflow_name, "source": "none", "where": "",
                         "env": t.binding.env or "SERIESMITH_MINIMAX_H3_REF2VA_WORKFLOW", "env_set": False,
                         "installed": False, "differs": False, "repo": "",
                         "error": str(e), "graph": None}
    return out


def graph_lookup(graphs: dict[str, dict]):
    """graph_of(target) -> (graph, where) for readiness, from target_graphs."""
    def graph_of(t):
        g = graphs.get(t.id) or {}
        return g.get("graph"), g.get("where") or ""
    return graph_of


def graph_line(tid: str, g: dict) -> str:
    """One target's graph, one line: the workflow name and where it comes from."""
    label = GRAPH_LABELS.get(g.get("source") or "none", g.get("source"))
    extra = []
    if g.get("source") == "env":
        extra.append(f"${g.get('env')}")
    if g.get("differs"):
        extra.append("edited here")
    if g.get("installed") and g.get("source") != "comfy":
        extra.append("a saved copy exists but doesn't win")
    return (f"      graph       {g.get('name')}  [{label}]"
            + (f"  ({', '.join(extra)})" if extra else "")
            + (f"\n                  !! {g['error']}" if g.get("error") else ""))


def workflow_target(target_id: str):
    """The target one of the workflow commands names, any kind."""
    return J.TG.load_target(target_id)


def install_workflow(t, comfy, name: str | None = None, overwrite: bool = False) -> dict:
    """Copy a target's repo workflow into the running ComfyUI's saved workflows,
    so it can be opened and edited on the canvas. The file is written verbatim
    (a canvas save keeps its layout), under `name`, which defaults to the name
    the binding looks up — the only name a render picks up. Returns
    {"name", "wrote", "renders"}: `renders` is False for a name the binding
    doesn't look up (a scratch copy). RuntimeError naming 409 when the file is
    there and `overwrite` is False."""
    b = t.binding
    if not (b.workflow and os.path.isfile(b.workflow)):
        raise FileNotFoundError(f"{t.id} ships no workflow.json to copy")
    name = (name or b.workflow_name or "").strip().replace("\\", "/").lstrip("/")
    if not name.endswith(".json") or ".." in name.split("/"):
        raise ValueError(f"{name!r} is not a workflow file name (it must end in .json)")
    with open(b.workflow, "rb") as fh:
        raw = fh.read()
    wrote = comfy.put_userdata(f"workflows/{name}", raw, overwrite=overwrite)
    return {"name": name, "wrote": wrote, "renders": name == b.workflow_name}


def revert_workflow(t, comfy, name: str | None = None) -> dict:
    """Delete the target's workflow from the running ComfyUI's saved workflows,
    so its renders go back to the repo's copy. Returns {"name", "deleted"}
    (deleted False: there was none). $ENV is never touched."""
    b = t.binding
    name = (name or b.workflow_name or "").strip().replace("\\", "/").lstrip("/")
    if not name.endswith(".json") or ".." in name.split("/"):
        raise ValueError(f"{name!r} is not a workflow file name (it must end in .json)")
    return {"name": name, "deleted": bool(comfy.delete_userdata(f"workflows/{name}"))}


def cmd_targets(root: str | None, argv: list[str]) -> int:
    """seriesmith targets [<episode>] [--json] [--comfy URL]: each target's
    readiness on the running ComfyUI, the graph each one renders with, and
    --install-workflow / --revert-workflow to hand a graph to ComfyUI and take
    it back."""
    import json as _json
    ap = argparse.ArgumentParser(prog="seriesmith targets",
                                 description="Which targets this ComfyUI can render, and what "
                                             "to download for the rest.")
    ap.add_argument("--json", action="store_true", help="print the readiness as JSON")
    ap.add_argument("--comfy", default="http://127.0.0.1:8188")
    ap.add_argument("--kind", choices=J.TG.KINDS)
    wf = ap.add_mutually_exclusive_group()
    wf.add_argument("--install-workflow", metavar="TARGET",
                    help="copy this target's workflow into ComfyUI's saved workflows, to edit "
                         "on the canvas (its renders then use that copy)")
    wf.add_argument("--revert-workflow", metavar="TARGET",
                    help="delete that saved copy: the target renders the repo's workflow again")
    ap.add_argument("--name", help="save under another name (a scratch copy: no render uses it)")
    ap.add_argument("--force", action="store_true",
                    help="overwrite a saved workflow of that name")
    args = ap.parse_args(argv)
    if args.install_workflow or args.revert_workflow:
        return _workflow_action(args)
    series_cfg, extra, marks = None, {}, {}
    if root:
        J.TG.add_thread_root(root)                        # the show's own targets (Phase 12)
        series_cfg = J.series_config(root)
        try:
            extra = J.series_model_families(root)
        except ValueError as e:
            print(f"  ! series.json model_families ignored: {e}")
        info = episode_target_info(root)
        marks[info["target"]] = f"episode target ({info['target_source']})"
    comfy = J.Comfy(args.comfy)
    try:
        object_info, error = comfy.object_info(), ""
    except Exception as e:
        object_info, error = None, f"ComfyUI at {args.comfy} didn't answer: {e}"
    targets = J.TG.list_targets(args.kind)
    graphs = target_graphs(targets, args.comfy if object_info is not None else None)
    ready = readiness(targets, object_info, J.model_resolver(), J.TG.modelid.temp_cache(),
                      extra, series_cfg, error, graph_lookup(graphs))
    if args.json:
        sys.stdout.write(_json.dumps(
            {"comfy": args.comfy, "targets": ready,
             "graphs": {k: {x: y for x, y in v.items() if x != "graph"}
                        for k, v in graphs.items()}}, indent=2) + "\n")
        return 0 if object_info is not None else 1
    print(f"\n  targets on {args.comfy}" + (f"  ·  {os.path.basename(root)}" if root else ""))
    if object_info is None:
        print(f"  !! {error}")
    for t in targets:
        r = ready[t.id]
        print(ready_line(t.id, r) + (f"   <- {marks[t.id]}" if t.id in marks else ""))
        print(graph_line(t.id, graphs.get(t.id) or {}))
        for m in r["missing"]:
            passes = "" if len(m["passes"]) == len(t.presets) else f" ({'/'.join(m['passes'])})"
            what = f"feature off: {m['feature']}" if m["tier"] == "optional" and m.get("feature") \
                else ("falls back to the base preset" if m["tier"] == "accelerator" else "")
            print(f"      {m['tier']:<11} {m['param']:<13} {m['want']}{passes}"
                  + (f"  [{what}]" if what else ""))
            print(f"                  -> models/{m['folder']}/   "
                  + (m["url"] if m.get("url") else f"no URL: {m['source']}"))
        for c in r["nodes_missing"]:
            print(f"      node        {c}  (update ComfyUI, or install the node pack)")
        for param, v in sorted(r["resolved"].items()):
            if v["how"] == "family":
                print(f"      using       {param}: {v['using']} for {v['want']}")
        up = r.get("upscale")
        if up and up["status"] != "unknown":
            print(f"      upscale     {'ready' if up['status'] == 'ready' else 'not ready'}")
            for m in up["missing"]:
                print(f"                  missing {m}")
    print()
    return 0 if object_info is not None else 1


def cmd_target_from_workflow(argv: list[str]) -> int:
    """seriesmith target-from-workflow <workflow> [<episode>] [--save] ...: propose
    the target.json for one of ComfyUI's saved workflows (inspector), print what
    it could not work out, and with --save write it into the show's own
    targets (with --every-show, beside the settings: every show's)."""
    import json as _json
    from seriesmith import inspector as IN
    ap = argparse.ArgumentParser(prog="seriesmith target-from-workflow",
                                 description="Turn a ComfyUI workflow into a target.")
    ap.add_argument("workflow", help="a name among ComfyUI's saved workflows, or a .json path")
    ap.add_argument("episode", nargs="?", help="the show to save it in (with --save)")
    ap.add_argument("--id", help="the target id (default: from the workflow's name)")
    ap.add_argument("--label", help="how the editor names it")
    ap.add_argument("--save", action="store_true", help="write it into <show>/targets/<id>/")
    ap.add_argument("--every-show", action="store_true",
                    help="with --save: keep it for every show (targets/ beside the settings) "
                         "rather than one show's; no episode needed")
    ap.add_argument("--json", action="store_true", help="print the whole answer as JSON")
    ap.add_argument("--comfy", default="http://127.0.0.1:8188")
    args = ap.parse_args(argv)
    comfy = J.Comfy(args.comfy)
    name = args.workflow
    if os.path.isfile(name):
        data, name = J.load_json(name) if hasattr(J, "load_json") else (
            _json.load(open(name, encoding="utf-8")), os.path.basename(name))
    else:
        try:
            data = comfy.userdata(f"workflows/{name}")
        except Exception as e:
            print(f"  !! can't reach ComfyUI at {args.comfy}: {e}")
            return 1
        if data is None:
            print(f"  !! ComfyUI has no saved workflow called {name}")
            return 1
    try:
        info = comfy.object_info()
    except Exception as e:
        print(f"  !! ComfyUI didn't answer /object_info: {e}")
        return 1
    root = os.path.abspath(args.episode) if args.episode else None
    extra = {}
    if root:
        J.TG.add_thread_root(root)
        try:
            extra = J.series_model_families(root)
        except ValueError:
            extra = {}
    folders: dict = {}

    def model_list(folder, class_type, field):
        """The files in one models folder, from the running ComfyUI (asked once
        per folder), else the loader's own choices."""
        if folder:
            if folder not in folders:
                folders[folder] = comfy.model_files(folder)
            return folders[folder]
        return comfy.choices(class_type, field) if class_type and field else []

    try:
        r = IN.inspect_graph(data, info, model_list, target_id=args.id or "",
                             label=args.label or "", workflow_name=name,
                             extra=extra, series_cfg=J.series_config(root) if root else None)
    except (IN.InspectError, ValueError) as e:
        print(f"  !! {e}")
        return 1
    if args.json:
        sys.stdout.write(_json.dumps(r, indent=2, ensure_ascii=False) + "\n")
    else:
        prop = r["proposal"]
        print(f"\n  {name} -> target {prop['id']} ({prop['label']})")
        caps = prop.get("capabilities") or {}
        # an image model has no sound: its mode (text to image, or edit) instead
        what = (f"audio {caps['audio']}" if "audio" in caps
                else f"an image model ({caps.get('mode', 't2i')})")
        print(f"      {what}, "
              f"{len(prop['binding']['params'])} widgets bound, "
              f"{len(prop['models'])} model file(s)")
        for param, how in sorted(r["matched"].items()):
            print(f"      {param:<14} {how}")
        for a in r["ambiguous"]:
            print(f"  ?? {a['ask']}")
        for w in r["warnings"]:
            print(f"   ! {w}")
        for p in r["problems"]:
            print(f"  !! {p}")
    if not args.save:
        if not args.json:
            print("\n  nothing written (pass --save with an episode, or --save --every-show, "
                  "to keep it)\n")
        return 0 if not r["problems"] else 1
    if not root and not args.every_show:
        print("  !! --save needs the episode (or series) folder to save into, or --every-show")
        return 1
    problems = IN.validate_spec(r["proposal"], J.graph_from(data, name), info)
    if problems:
        for p in problems:
            print(f"  !! {p}")
        return 1
    path = IN.save_spec(root or ".", r["proposal"],
                        base=J.TG.user_folder() if args.every_show else None)
    print(f"\n  wrote {path}{'  (every show)' if args.every_show else ''}")
    print(f"      it is a draft: render one shot on it "
          f"(render <episode> --target {r['proposal']['id']}) before the editor offers it\n")
    return 0


def _workflow_action(args) -> int:
    """seriesmith targets --install-workflow / --revert-workflow."""
    tid = args.install_workflow or args.revert_workflow
    try:
        t = workflow_target(tid)
    except J.TG.TargetError as e:
        print(f"  !! {e}")
        return 1
    comfy = J.Comfy(args.comfy)
    try:
        comfy.ping()
    except Exception as e:
        print(f"  !! can't reach ComfyUI at {args.comfy}: {e}")
        return 1
    try:
        if args.install_workflow:
            r = install_workflow(t, comfy, args.name, overwrite=args.force)
            print(f"  {t.id}: wrote user workflows/{r['name']}")
            print("      open it in ComfyUI, edit and save: renders use it from then on"
                  if r["renders"] else
                  f"      a scratch copy: renders keep using {t.binding.workflow_name}")
        else:
            r = revert_workflow(t, comfy, args.name)
            print(f"  {t.id}: " + (f"deleted user workflows/{r['name']}; renders use the repo's "
                                   f"workflow again" if r["deleted"] else
                                   f"there was no saved workflows/{r['name']}"))
    except (FileNotFoundError, ValueError) as e:
        print(f"  !! {e}")
        return 1
    except RuntimeError as e:
        if "ComfyUI 409" in str(e):
            print(f"  !! workflows/{args.name or t.binding.workflow_name} is already saved in "
                  f"ComfyUI — pass --force to overwrite it")
        else:
            print(f"  !! {e}")
        return 1
    print(graph_line(t.id, J.target_graph_source(t, args.comfy)))
    print()
    return 0


# The pipeline's tools run as seriesmith's own modules through _run.py, which puts the
# package on sys.path itself (ComfyUI's embedded Python ignores PYTHONPATH and `-m` finds
# nothing there).
RUNNER = os.path.join(HERE, "_run.py")

# h3pipe's script names, as callers still pass them -> seriesmith's modules
TOOLS = {"build.py": "seriesmith.build", "assemble.py": "seriesmith.assemble",
         "publish.py": "seriesmith.publish", "align.py": "seriesmith.align",
         "kreagen.py": "seriesmith.kreagen", "mksheet.py": "seriesmith.mksheet"}


def tool_cmd(script: str, args: list[str], python: str | None = None) -> list[str]:
    """The command that runs a pipeline tool: one of TOOLS, or another module of the package,
    named or by the path of the package's own file, run by _run.py. ValueError for anything
    else: only seriesmith's own code runs."""
    py = python or sys.executable
    name = os.path.basename(script)
    ours = not os.path.isabs(script) or os.path.dirname(os.path.abspath(script)) == HERE
    if ours and name in TOOLS:
        return [py, RUNNER, TOOLS[name], *args]
    if ours and name.endswith(".py") and os.path.isfile(os.path.join(HERE, name)):
        return [py, RUNNER, "seriesmith." + name[:-3], *args]
    raise ValueError(f"{script} isn't one of seriesmith's own tools")


# A progress line a script prints for whoever runs it: `##<tool> {json}`
# (assemble, publish; align has its own reader in track).
PROGRESS_LINE = re.compile(r"^##(\w+) (\{.*\})\s*$")


def progress_line(prefix: str, event: dict) -> None:
    """Print one progress line (`prefix` is "##assemble " and the like)."""
    import json
    print(prefix + json.dumps(event), flush=True)


def run_tool(script: str, args: list[str], cwd: str, timeout: int,
             progress=None, stop=None) -> tuple[int, str, str]:
    """Run a pipeline script beside this file with this Python: (exit code,
    stdout, stderr). With `progress`, stdout is read as it comes and every
    progress line (PROGRESS_LINE) goes to progress(tool, event) instead of
    into stdout. `stop(kill)` is handed what kills the run once it has started
    (a queue job's cancel: Queue.arm_cancel)."""
    env = tool_env()
    if progress is not None or stop is not None:
        return _stream_tool(tool_cmd(script, args), script, cwd, env, timeout,
                            progress or (lambda tool, ev: None), stop)
    try:
        r = PROC.run(tool_cmd(script, args), capture_output=True, cwd=cwd, env=env,
                           timeout=timeout)
    except PROC.TimeoutExpired:
        return 1, "", f"{script} took longer than {timeout}s and was stopped"
    out, err = (b.decode("utf-8", "replace").replace("\r\n", "\n")
                for b in (r.stdout, r.stderr))
    return r.returncode, out, err


def _stream_tool(cmd: list[str], script: str, cwd: str, env: dict, timeout: int,
                 progress, stop=None) -> tuple[int, str, str]:
    """run_tool with stdout read line by line (stderr drained beside it, so
    neither pipe fills and stalls the script)."""
    import json
    import threading
    p = PROC.popen(cmd, cwd=cwd, env=env, stdout=PROC.PIPE, stderr=PROC.PIPE)
    err_chunks: list[bytes] = []
    drain = threading.Thread(target=lambda: err_chunks.append(p.stderr.read()), daemon=True)
    drain.start()
    stopped: list[bool] = []

    def kill():
        stopped.append(True)
        p.kill()

    killer = threading.Timer(timeout, kill)
    killer.start()
    if stop is not None:
        stop(p.kill)
    lines: list[str] = []
    try:
        for raw in p.stdout:
            line = raw.decode("utf-8", "replace").rstrip("\r\n")
            m = PROGRESS_LINE.match(line)
            if m:
                try:
                    ev = json.loads(m.group(2))
                except ValueError:
                    ev = None
                if isinstance(ev, dict):
                    try:
                        progress(m.group(1), ev)
                    except Exception:
                        pass                    # a listener's trouble isn't the script's
                    continue
            lines.append(line)
    finally:
        p.stdout.close()
        rc = p.wait()
        killer.cancel()
        drain.join(5)
    err = b"".join(err_chunks).decode("utf-8", "replace").replace("\r\n", "\n")
    if stopped:
        return 1, "\n".join(lines), f"{script} took longer than {timeout}s and was stopped"
    return rc, "\n".join(lines) + ("\n" if lines else ""), err


def build_episode(root: str, timeout: int = 600) -> dict:
    """build for the final pass, then the proxy pass, as `seriesmith build` runs
    it. A script error is a result (ok: false, the message in the pass's
    `error`), not an exception."""
    series_cfg, script = episode_series_config(root), episode_script(root)
    if not series_cfg or not script:
        why = ("no series.json here or in the parent folder" if not series_cfg
               else "can't tell which .md in the folder is the script")
        return {"ok": False, "error": why, "passes": {}}
    passes = {}
    for ps in T.PASSES:
        rc, out, err = run_tool("build.py", [series_cfg, script, "-o", root]
                                + (["--proxy"] if ps == "proxy" else []), root, timeout)
        passes[ps] = {"ok": rc == 0, "report": out, "error": err.strip() if rc else ""}
    # the crops' plates (plates.py: Pillow, which the build itself can't use)
    from seriesmith import plates as PL
    return {"ok": all(p["ok"] for p in passes.values()), "passes": passes,
            "crops": PL.ensure(root)}


def assemble_episode(root: str, pass_: str, partial: bool = True,
                     timeout: int = 3600, upscaled: bool = False,
                     size: str | None = None, xml: bool = False, audio: str | None = None) -> dict:
    """assemble for one pass, as `seriesmith assemble` runs it. `audio`: its --audio. `output` is the
    cut's path relative to the episode (forward slashes), or None. `upscaled`
    (either pass): each clip from its fresh upscale, as <cut>_up.mp4; `size`
    ("1920x1080"): the cut's size; `xml`: the cut as an FCP7 XML timeline
    (<cut>.xml), nothing encoded."""
    args = ["-o", root]
    if pass_ == "proxy":
        args += ["--shotlist", "shotlist/shotlist_proxy.json", "--subfolder", "renders_proxy"]
    if partial:
        args.append("--partial")
    if upscaled:
        args.append("--upscaled")
    if size:
        args += ["--size", size]
    if xml:
        args.append("--xml")
    if audio:
        args += ["--audio", audio]
    rc, out, err = run_tool("assemble.py", args, root, timeout)
    output = None
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("-> ") and line.lower().endswith(".xml" if xml else ".mp4"):
            output = rel(root, line[3:].strip())
    ok = rc == 0 and output is not None
    # the loudness check and the picture's checks assemble wrote beside the cut
    # (mix.loudness_check, checks.check), for the editor
    loud = checks = None
    if ok and not xml:
        from seriesmith.core import fileio as FIO
        stem = os.path.splitext(os.path.join(root, *output.split("/")))[0]
        loud = FIO.read_json_or(stem + "_loudness.json", None)
        checks = FIO.read_json_or(stem + "_checks.json", None)
    if ok:
        # the whole log beside the pass's takes, for the editor's Export ▸ Last export's report
        # after the toast has gone (and after a reload): the last one only
        from seriesmith.core import fileio as FIO
        try:
            FIO.write_text(os.path.join(root, T.pass_subfolder(pass_), LAST_EXPORT),
                           f"{T.now()}  {output}\n\n{out}")
        except OSError:
            pass
    return {"ok": ok, "output": output, "report": out, "loudness": loud if isinstance(loud, dict) else None,
            "checks": checks if isinstance(checks, dict) else None,
            "error": "" if ok else (err.strip() or "assemble wrote no cut")}


LAST_EXPORT = "last_export.txt"


def publish_episode(root: str, cut: str, timeout: int = 3600) -> dict:
    """publish on `cut` (relative to the episode): the series intro and outro
    around it, the episode's title drawn on, into <episode>/publish/. `output`
    as assemble_episode's; a failure's reason is in `error`."""
    rc, out, err = run_tool("publish.py", [root, "--input", os.path.join(root, cut)],
                            root, timeout)
    output = None
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("-> ") and line.lower().endswith(".mp4"):
            output = rel(root, line[3:].strip())
    ok = rc == 0 and output is not None
    why = next((ln.strip()[3:] for ln in out.splitlines() if ln.strip().startswith("!! ")), "")
    return {"ok": ok, "output": output, "report": out,
            "error": "" if ok else (why or err.strip() or "publish wrote nothing")}


# ---------------------------------------------------------------------------
# commands
# ---------------------------------------------------------------------------

def _pass(args) -> str:
    return "proxy" if args.proxy else "final"


def cmd_takes(root: str, argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="seriesmith takes")
    ap.add_argument("--proxy", action="store_true")
    ap.add_argument("--only", help="comma-separated shot ids")
    ap.add_argument("--no-sweep", action="store_true",
                    help="don't ask ComfyUI which queued takes are still running")
    ap.add_argument("--comfy", default="http://127.0.0.1:8188")
    ap.add_argument("--check", action="store_true",
                    help="check the takes that haven't been (a cut, their words): takes made before checks were")
    ap.add_argument("--recheck", action="store_true", help="check every take again")
    args = ap.parse_args(argv)
    pass_ = _pass(args)
    if args.check or args.recheck:
        only = {s.strip() for s in args.only.split(",")} if args.only else None
        got = check_takes(root, pass_, only, redo=args.recheck, say=print)
        print(f"  checked {got['checked']} take(s), {got['had']} had been")
    if not args.no_sweep:
        n = sweep(root, pass_, args.comfy)
        if n > 0:
            print(f"  marked {n} take(s) failed: queued, but ComfyUI no longer has the job")
    st = episode_status(root, pass_)
    only = {s.strip() for s in args.only.split(",")} if args.only else None
    picks = sum(1 for s in st["shots"] if s["cut"]["picked"])
    print(f"\n  {st['episode']}  ·  {pass_}  ·  {len(st['shots'])} shots"
          + (f", {picks} picked in cut.json" if picks else ""))
    counts = {"none": 0, "stale": 0}
    for s in st["shots"]:
        if only and s["shot"] not in only:
            continue
        head = s["shot"] + ("  (orphan: not in the script)" if s["orphan"] else "")
        ovf = s["override"]["fields"]
        if ovf:
            head += f"   override: {', '.join(ovf)}" + ("  (STALE)" if s["override"]["stale"] else "")
        print(f"\n  {head}")
        c = s["cut"]
        if not s["takes"] and not c["placeholder"]:
            counts["none"] += 1
            print("      (no takes)")
        for t in s["takes"]:
            mark = ""
            if not c["placeholder"] and t["take"] == c["take"]:
                mark = "<- cut" + (" (picked)" if c["picked"] else "")
            stale = [r for r in t["stale"] if r != "unknown"]
            if stale and t["status"] == "ok":
                counts["stale"] += 1
            seed = (f"seed {t['seed']} {t['seed_source'] or ''}".rstrip()
                    if t["seed"] is not None else "no sidecar")
            bits = [f"t{t['take']:02d}", f"{t['status']:<7}", f"{seed:<30}",
                    ("stale: " + ",".join(stale)) if stale else "", mark,
                    check_line(t.get("checks")), t["note"]]
            print("      " + "  ".join(b for b in bits if b))
        if c["placeholder"]:
            print(f"      <- cut uses {c['pass']} t{c['take']:02d} as a placeholder"
                  if c["take"] else f"      <- cut wants a {c['pass']} placeholder, none usable")
        elif c["picked"] and not c["usable"]:
            print(f"      ! cut.json picks t{c['take']:02d}, which is not usable")
    print(f"\n  {counts['none']} shot(s) with no takes, {counts['stale']} stale take(s)\n")
    return 0


def cmd_pick(root: str, argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="seriesmith pick")
    ap.add_argument("shot")
    ap.add_argument("take", help="take number, or 'latest' to follow the newest usable take")
    ap.add_argument("--proxy", action="store_true", help="edit the proxy cut")
    ap.add_argument("--from", dest="src", choices=T.PASSES,
                    help="take comes from this pass (a placeholder)")
    ap.add_argument("--force", action="store_true", help="pick a take that isn't usable yet")
    args = ap.parse_args(argv)
    pass_ = _pass(args)
    src = args.src or pass_
    J.load_shotlist(root, pass_)            # no build: fail before parsing the take
    if args.take == "latest":
        take = None
    else:
        try:
            take = int(args.take.lstrip("tT"))
        except ValueError:
            print(f"  !! take must be a number or 'latest', not {args.take!r}")
            return 2
    try:
        pick_take(root, pass_, args.shot, take, from_pass=src, force=args.force)
    except (NotUsable, Locked) as e:
        print(f"  !! {e}; --force to pick it anyway")
        return 1
    except KeyError as e:
        print(f"  !! {e.args[0]}")
        return 1
    except LookupError as e:
        print(f"  !! {e}")
        return 1
    print(f"  {pass_} cut: {args.shot} -> "
          + (f"{src} t{take:02d}" if take is not None else "latest usable take"))
    return 0


def print_cut(root: str, pass_: str) -> None:
    st = episode_status(root, pass_)
    fps = pass_fps(root, pass_)
    print(f"\n  {st['episode']}  ·  {pass_} cut  ·  {len(st['shots'])} shots  ·  {fps:g} fps")
    for s in st["shots"]:
        c = s["cut"]
        take = f"{'t%02d' % c['take'] if c['take'] else '--':4}"
        trim = f"{c['trim_in']}/{c['trim_out']}" if c["trim_in"] or c["trim_out"] else "-"
        flags = [f for f, on in (("FLAGGED", c.get("flag")),
                                 ("REFINE FACES", c.get("refine_faces") is True),
                                 ("NO FACES", c.get("refine_faces") is False),
                                 ("LEFT OUT", c.get("out")), ("locked", c["locked"]),
                                 ("picked", c["picked"]),
                                 (f"placeholder({c['pass']})", c["placeholder"]),
                                 (f"audio: {c['audio_why']}", bool(c["audio_why"])),
                                 ("OUT OF ORDER", c["out_of_order"]),
                                 ("orphan", s["orphan"])) if on]
        print(f"  {c['order']:3}  {s['shot']:10} {take}  trim {trim:9}"
              + (f"  frames {c['frames']:<4}" if c["frames"] else "  frames --  ")
              + (f"  [{', '.join(flags)}]" if flags else "")
              + (f"  {c['note']}" if c["note"] else ""))
    print()


def audio_from_args(ap, words: list[str], pass_: str, at: float | None,
                    start: float | None, gain: float | None) -> dict | None:
    """`--audio SH take SHOT:TAKE[:PASS] | file PATH | none | own` (plus --at,
    --from and --gain) as an audio source, or None for `own`. Usage errors go
    through `ap` (exit 2)."""
    if len(words) < 2:
        ap.error("--audio takes a shot and then take SHOT:TAKE[:PASS], file PATH, "
                 "none or own")
    kind = words[1]
    knobs = {"offset": at, "start": start, "gain": gain}
    knobs = {k: v for k, v in knobs.items() if v is not None}
    if kind == "own":
        if len(words) > 2 or knobs:
            ap.error("--audio SH own clears the source: it takes nothing else")
        return None
    if kind == "none":
        if len(words) > 2:
            ap.error("--audio SH none takes nothing else")
        return {"source": "none"}
    if len(words) != 3:
        ap.error(f"--audio SH {kind} takes exactly one "
                 + ("SHOT:TAKE[:PASS]" if kind == "take" else "path"))
    if kind == "file":
        return dict(knobs, source="file", path=words[2])
    if kind != "take":
        ap.error(f"--audio: the source is take, file, none or own, not {kind!r}")
    bits = words[2].split(":")
    if len(bits) not in (2, 3) or not bits[0]:
        ap.error(f"--audio SH take: give SHOT:TAKE[:PASS], not {words[2]!r}")
    try:
        n = int(bits[1].lstrip("tT"))
    except ValueError:
        ap.error(f"--audio SH take: the take is a number, not {bits[1]!r}")
    if len(bits) == 3 and bits[2] not in T.PASSES:
        ap.error(f"--audio SH take: the pass is final or proxy, not {bits[2]!r}")
    return dict(knobs, source="take", shot=bits[0], take=n,
                **{"pass": bits[2] if len(bits) == 3 else pass_})


def cmd_cut(root: str, argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        prog="seriesmith cut",
        description="Show or edit a pass's cut (cut.json): order, trims, locks. Each edit "
                    "keeps a copy of the old cut.json in _history/.")
    ap.add_argument("--proxy", action="store_true", help="the proxy cut")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--show", action="store_true", help="list the cut (the default)")
    g.add_argument("--order", metavar="SH,SH,...",
                   help="these shots first, in this order; the rest follow in their "
                        "current order")
    g.add_argument("--move", metavar="SH", help="move a shot (with --before or --after)")
    g.add_argument("--trim", nargs=3, metavar=("SH", "IN", "OUT"),
                   help="trim frames from the head and tail of a shot's take")
    g.add_argument("--out", metavar="SH",
                   help="leave a shot out of the cut (it stays in the script, with its takes)")
    g.add_argument("--in", dest="in_", metavar="SH", help="put a shot left out back in the cut")
    g.add_argument("--flag", metavar="SH",
                   help="flag a shot to come back to (re-render it, change its prompt)")
    g.add_argument("--unflag", metavar="SH")
    g.add_argument("--mark-faces", metavar="SH",
                   help="mark a shot for the face pass once it's upscaled (seriesmith post --faces)")
    g.add_argument("--unmark-faces", metavar="SH",
                   help="keep a shot out of the face pass, even when the series refines every shot")
    g.add_argument("--clear-faces", metavar="SH",
                   help="a shot's face pass as the series and its overrides say (no mark either way)")
    g.add_argument("--lock", metavar="SH", help="lock a shot (picks, moves and trims refuse)")
    g.add_argument("--unlock", metavar="SH")
    g.add_argument("--reset", choices=CUT_WHAT,
                   help="script order (picks, locks, notes kept), no trims and/or no "
                        "audio sources")
    g.add_argument("--copy-from", nargs="+", metavar=("PASS", "WHAT"),
                   help="copy the other pass's order, trims and/or audio sources "
                        "(default all); picks stay this pass's own")
    g.add_argument("--audio", nargs="+", metavar=("SH", "SOURCE"),
                   help="where a clip's sound comes from: 'SH take SHOT:TAKE[:PASS]', "
                        "'SH file PATH', 'SH none' (silence) or 'SH own' (its own take's "
                        "sound again)")
    ap.add_argument("--at", type=float, metavar="SECONDS", default=None,
                    help="--audio: shift the sound against the picture (positive = later)")
    ap.add_argument("--from", dest="from_s", type=float, metavar="SECONDS", default=None,
                    help="--audio: start this many seconds into the source")
    ap.add_argument("--gain", type=float, metavar="G", default=None,
                    help=f"--audio: a linear multiplier, 0 to {T.GAIN_MAX:g} (1 unchanged)")
    where = ap.add_mutually_exclusive_group()
    where.add_argument("--before", metavar="SH")
    where.add_argument("--after", metavar="SH")
    ap.add_argument("--force", action="store_true",
                    help="move, trim or re-sound a locked shot")
    args = ap.parse_args(argv)
    pass_ = _pass(args)
    J.load_shotlist(root, pass_)                     # no build: say so
    if (args.before or args.after) and not args.move:
        ap.error("--before / --after go with --move")
    try:
        if args.order:
            reorder_cut(root, pass_, [s.strip() for s in args.order.split(",") if s.strip()])
        elif args.move:
            if not (args.before or args.after):
                ap.error("--move needs --before SH or --after SH")
            move_shot(root, pass_, args.move, args.after or args.before, bool(args.after),
                      force=args.force)
        elif args.trim:
            sh, a, b = args.trim
            try:
                ti, to = int(a), int(b)
            except ValueError:
                raise CutError(f"trims are whole numbers of frames, not {a!r} {b!r}")
            set_cut_entry(root, pass_, sh, force=args.force, trim_in=ti, trim_out=to)
        elif args.audio:
            spec = audio_from_args(ap, args.audio, pass_, args.at, args.from_s, args.gain)
            set_cut_entry(root, pass_, args.audio[0], force=args.force, audio=spec)
        elif args.out or args.in_:
            set_cut_entry(root, pass_, args.out or args.in_, force=args.force, out=bool(args.out))
        elif args.flag or args.unflag:
            set_cut_entry(root, pass_, args.flag or args.unflag, flag=bool(args.flag))
        elif args.mark_faces or args.unmark_faces:
            set_cut_entry(root, pass_, args.mark_faces or args.unmark_faces,
                          refine_faces=bool(args.mark_faces))
        elif args.clear_faces:
            set_cut_entry(root, pass_, args.clear_faces, refine_faces=None)
        elif args.lock or args.unlock:
            set_cut_entry(root, pass_, args.lock or args.unlock, locked=bool(args.lock))
        elif args.reset:
            reset_cut(root, pass_, args.reset)
        elif args.copy_from:
            if len(args.copy_from) > 2:
                ap.error("--copy-from takes a pass and, optionally, order|trims|all")
            src = args.copy_from[0]
            if src not in T.PASSES:
                ap.error(f"--copy-from: the pass is final or proxy, not {src!r}")
            copy_cut(root, src, pass_, args.copy_from[1] if len(args.copy_from) > 1 else "all")
    except (CutError, Locked) as e:
        print(f"  !! {e}")
        return 1
    except KeyError as e:
        print(f"  !! {e.args[0]}")
        return 1
    print_cut(root, pass_)
    return 0


def cmd_discard(root: str, argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        prog="seriesmith discard",
        description="Move a take to renders[_proxy]/_trash/<shot>/ (nothing is deleted); "
                    "a cut entry that picked it goes back to the latest usable take.")
    ap.add_argument("shot")
    ap.add_argument("take", help="take number (3 or t03)")
    ap.add_argument("--proxy", action="store_true", help="a proxy take")
    args = ap.parse_args(argv)
    pass_ = _pass(args)
    try:
        take = int(args.take.lstrip("tT"))
    except ValueError:
        print(f"  !! take must be a number, not {args.take!r}")
        return 2
    try:
        res = discard_take(root, pass_, args.shot, take)
    except (LookupError, T.StillQueued) as e:
        print(f"  !! {e}")
        return 1
    where = os.path.dirname(res["moved"][0]) if res["moved"] else "the trash"
    print(f"  {args.shot} {pass_} t{take:02d}: moved {len(res['moved'])} file(s) to {where}"
          + ("; the cut no longer picks it (latest usable take)" if res["cut_changed"] else ""))
    return 0


def cmd_override(root: str, argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="seriesmith override")
    ap.add_argument("shot", nargs="?", help="the shot (not needed with only --episode-target)")
    ap.add_argument("--episode-target", metavar="TARGET",
                    help="the episode's video target: every shot the script gives no target "
                         "renders on it ('built' clears it: back to the series config's)")
    p = ap.add_mutually_exclusive_group()
    p.add_argument("--proxy", action="store_true", help="model/LoRA/steps for the proxy pass")
    p.add_argument("--both", action="store_true", help="model/LoRA/steps for both passes")
    ap.add_argument("--seed", type=int)
    ap.add_argument("--steps", type=int)
    ap.add_argument("--size", metavar="WxH",
                    help="render this pass at this size (e.g. 1344x768); --clear size undoes it")
    ap.add_argument("--model")
    ap.add_argument("--lora", action="append", metavar="NAME[:STRENGTH]",
                    help="repeat to stack; 'none' for no LoRA")
    ap.add_argument("--prompt-file", help="text file whose contents become the prompt")
    ap.add_argument("--note")
    ap.add_argument("--target", metavar="TARGET",
                    help="render this shot on another video target (both passes); "
                         "'built' goes back to the one the build chose")
    ap.add_argument("--clear", nargs="*", metavar="FIELD",
                    help="remove these fields (all of this shot's override if none named)")
    ap.add_argument("--show", action="store_true", help="print the effective override")
    ap.add_argument("--dump-prompt", action="store_true",
                    help="print the prompt the next render would use, for editing")
    args = ap.parse_args(argv)
    pass_ = _pass(args)
    if args.episode_target is not None:
        want = None if args.episode_target in ("built", "none", "series", "") \
            else args.episode_target
        try:
            info = set_episode_target(root, want)
        except Exception as e:
            print(f"  !! {e}")
            return 2
        print(f"  episode target: {info['target']} ({info['target_source']})"
              + (f"; the series config says {info['series_target']}"
                 if info["series_target"] and info["series_target"] != info["target"] else ""))
        if info["target_source"] == "editor":
            print(f"  shots the script gives no target render on {info['target']}; to make it "
                  f"permanent, put \"target\": \"{info['target']}\" in series.json's \"series\"")
        if not args.shot:
            return 0
    if not args.shot:
        ap.error("give a shot, or --episode-target")
    try:
        doc, idx = J.find_shot(root, pass_, args.shot)
    except KeyError:
        print(f"  !! {args.shot} is not in {J.shotlist_rel(pass_)}")
        return 1
    ov = T.load_overrides(root)
    built_target = J.shotlist_target(doc).id

    if args.target is not None:
        want = None if args.target in ("none", "") else args.target
        if want == "built":
            # with an episode target, 'built' pins the shot to its build's
            # target; without one it clears the retarget
            want = built_target
        if want:
            try:
                J.check_video_target(want)
            except Exception as e:
                print(f"  !! {e}")
                return 2
        T.set_shot_target(ov, args.shot, keeps_shot_target(ov, want, built_target))

    if args.dump_prompt:
        job = J.plan_job(root, pass_, doc, idx, J.RenderRequest(args.shot), ov)
        if job.error:
            print(f"  !! {job.error}")
            return 1
        pr = job.prompt
        sys.stdout.write(("\n\n".join(pr) if isinstance(pr, list) else pr) + "\n")
        return 0

    # the target the shot renders on now: its override block is the one written
    target = J.effective_target(ov, args.shot, built_target, root=root)
    # each pass's entry for that target: overrides are stamped against it
    built = pass_entries(root, args.shot, target)

    passes = list(T.PASSES) if args.both else [pass_]
    missing = [ps for ps in passes if ps not in built]
    if missing:
        print(f"  !! {args.shot} has no {'/'.join(missing)} build"
              + (f" that compiles for {target}" if target != built_target else "")
              + " — run seriesmith build first")
        return 1
    user_fields = [f for f in T.SHOT_FIELDS + T.PASS_FIELDS if f != "base_hash"] + ["target"]
    changed = args.target is not None
    if args.clear is not None:
        # bare --clear drops the whole override (both passes unless --proxy);
        # named pass fields follow the usual pass flags
        fields = args.clear or user_fields
        clear_passes = T.PASSES if (not args.clear and not args.proxy) else passes
        for f in fields:
            if f == "target":
                T.set_shot_target(ov, args.shot, None)
            elif f in T.SHOT_FIELDS:
                T.set_override(ov, args.shot, target=target, **{f: None})
            elif f in user_fields:
                for ps in clear_passes:
                    T.set_override(ov, args.shot, ps, target, **{f: None})
            else:
                print(f"  !! unknown field {f!r}: one of {', '.join(user_fields)}")
                return 2
        changed = True
    shot_fields = {}
    if args.seed is not None:
        shot_fields["seed"] = args.seed
    if args.note is not None:
        shot_fields["note"] = args.note
    pass_fields = {}
    if args.prompt_file:
        with open(args.prompt_file, encoding="utf-8") as fh:
            pass_fields["prompt"] = fh.read().strip()
    if args.steps is not None:
        pass_fields["steps"] = args.steps
    if args.size:
        try:
            w, h = J.parse_size(args.size)
        except ValueError as e:
            print(f"  !! --size {e}")
            return 2
        pass_fields["size"] = f"{w}x{h}"
    if args.model:
        pass_fields["model"] = args.model
    if args.lora:
        pass_fields["loras"] = [l for spec in args.lora for l in J.parse_lora(spec)]
    if shot_fields or pass_fields:
        set_shot_override(ov, args.shot, built, passes, shot_fields, pass_fields, target)
        changed = True
    if changed:
        ov.setdefault("episode", doc.get("episode", ""))
        T.save_overrides(root, ov)

    target = J.effective_target(ov, args.shot, built_target, root=root)
    if target != built_target:
        print(f"  {args.shot} renders on {target} (built for {built_target}); "
              f"a prompt override is ignored while it is retargeted")
    for ps in T.PASSES:
        eff = T.shot_override(ov, args.shot, ps, target)
        if not {k for k in eff if k not in T.SHOT_FIELDS} and ps != pass_:
            continue
        stale = (eff.get("base_hash") and ps in built
                 and eff["base_hash"] != J.story_hash(built[ps]))
        print(f"  {args.shot} [{ps}]" + ("  (written against an older build: STALE)"
                                          if stale else ""))
        if not {k for k in eff if k != "base_hash"}:
            print("      no override")
        for k in ("seed", "steps", "size", "model", "loras", "note", "prompt"):
            if k not in eff:
                continue
            v = eff[k]
            if k == "loras":
                v = ", ".join(f"{l['name']}@{l.get('strength', 1):g}" for l in v) or "none"
            elif k == "prompt" and not args.show:
                text = "\n\n".join(v) if isinstance(v, list) else v
                v = f"{len(text)} chars (--show to print)"
            elif k == "prompt":
                v = "\n" + ("\n\n".join(v) if isinstance(v, list) else v)
            print(f"      {k:<6} {v}")
    return 0


def _frame_arg(v: str):
    v = v.strip().lower()
    if v in ("first", "last"):
        return v
    try:
        return int(v)
    except ValueError:
        raise argparse.ArgumentTypeError(f"a frame number, first or last, not {v!r}") from None


def cmd_keyframe(root: str, argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        prog="seriesmith keyframe",
        description="Make a shot's first (or last) keyframe from a frame of another "
                    "shot's take: by default the previous shot's last frame, from the "
                    "take the cut uses.")
    ap.add_argument("shot", nargs="?", help="the shot (not needed with --missing)")
    act = ap.add_mutually_exclusive_group()
    act.add_argument("--clear", action="store_true",
                     help="unpick the keyframe: its file goes (the takes stay), the shot "
                          "renders without one, and nothing re-picks it until you pick")
    act.add_argument("--generate", action="store_true",
                     help="make a still from the shot's description with the keyframe image "
                          "target (an edit target also gets the picked character views and "
                          "the plate)")
    act.add_argument("--missing", action="store_true",
                     help="fill every keyframe the episode needs (required ones, and optional "
                          "ones the script asks for) by its method: continuity, else generate")
    ap.add_argument("--target", metavar="IMAGE_TARGET",
                    help="with --generate/--missing: the image target (default: the ref's "
                         "override, the episode's, the series config's refs block, else "
                         "qwen_image_21 or flux2_klein_edit when installed)")
    ap.add_argument("--dry-run", action="store_true",
                    help="with --generate/--missing: say what would be done, and the prompt")
    ap.add_argument("--comfy", default="http://127.0.0.1:8188")
    ap.add_argument("--timeout", type=int, default=900, help="seconds to wait per image")
    src = ap.add_mutually_exclusive_group()
    src.add_argument("--from-prev", action="store_true",
                     help="the neighbouring shot in cut order (the default): the previous "
                          "shot for --first, the next one for --last")
    src.add_argument("--from", dest="src", metavar="SHOT[:TAKE]",
                     help="this shot's take (default: the one its cut entry uses)")
    end = ap.add_mutually_exclusive_group()
    end.add_argument("--first", action="store_true", help="write the first keyframe (default)")
    end.add_argument("--last", action="store_true", help="write the last keyframe")
    ap.add_argument("--frame", type=_frame_arg, metavar="N",
                    help="frame number in the source take (0 = first, -1 = last; "
                         "default: last for --first, first for --last)")
    ap.add_argument("--proxy", action="store_true", help="the proxy cut and takes")
    pk = ap.add_mutually_exclusive_group()
    pk.add_argument("--pick", action="store_true",
                    help="make it the live keyframe even if one exists")
    pk.add_argument("--no-pick", action="store_true", help="only add it as a take")
    ap.add_argument("--note", default="")
    args = ap.parse_args(argv)
    from seriesmith import refs as R                                   # refs imports this module
    pass_ = _pass(args)
    which = "last" if args.last else "first"
    if not args.shot and not args.missing:
        ap.error("give a shot (or --missing)")
    if args.clear or args.generate or args.missing:
        return _keyframe_action(R, root, args, pass_, which)
    source_shot = source_take = None
    if args.src:
        source_shot, _, tk = args.src.partition(":")
        if tk:
            try:
                source_take = int(tk.lstrip("tT"))
            except ValueError:
                print(f"  !! --from takes SHOT or SHOT:TAKE, not {args.src!r}")
                return 2
    try:
        s = R.load_series(root)
        res = R.keyframe_from_take(s, args.shot, which, source_shot, source_take,
                                   args.frame, pass_,
                                   pick=True if args.pick else (False if args.no_pick else None),
                                   note=args.note)
    except (R.RefError, R.UnknownRef, R.NotUsable, R.FfmpegMissing,
            FileNotFoundError) as e:
        print(f"  !! {e}")
        return 1
    src_ = res.source
    print(f"  {res.ref.id} t{res.take.take:02d}: frame {src_['frame']} of {src_['frames']} "
          f"of {src_['shot']} {src_['pass']} t{src_['take']:02d}")
    print(f"      {R.ep_rel(root, res.take.paths.image)}")
    if res.picked:
        print(f"      picked: {R.ep_rel(root, res.ref.file)}")
    else:
        print(f"      not picked ({R.ep_rel(root, res.ref.file)} already exists; "
              f"--pick to replace it)")
    return 0


def _keyframe_action(R, root: str, args, pass_: str, which: str) -> int:
    """seriesmith keyframe --clear / --generate / --missing."""
    try:
        s = R.load_series(root)
    except (FileNotFoundError, ValueError) as e:
        print(f"  !! {e}")
        return 1
    if args.clear:
        try:
            res = R.clear_pick(s, R.find_ref(s, f"shot:{args.shot}:{which}"))
        except (R.RefError, R.UnknownRef) as e:
            print(f"  !! {e}")
            return 1
        print(f"  {res.ref.id}: cleared"
              + (f" (was t{res.was:02d})" if res.was else "")
              + (f"; removed {R.ep_rel(root, res.removed[0])}" if res.removed else
                 "; there was no live file")
              + ". The takes stay; nothing re-picks it until you pick one.")
        need = R.keyframe_needs(root).get((args.shot, which))
        if need and need["need"] == "required":
            print(f"      {need['target']} needs it: {args.shot} is blocked until a "
                  f"{which} keyframe is picked")
        return 0
    comfy = J.Comfy(args.comfy, client_id="h3keyframe")
    listing = J.model_lister(comfy)                    # read-only: /object_info
    base = None
    if not args.dry_run:
        try:
            comfy.ping()
        except Exception as e:
            print(f"  !! can't reach ComfyUI at {args.comfy}: {e}")
            return 1
        try:
            base, _ = R.resolve_workflow(args.comfy)
        except Exception:
            base = None
    common = dict(comfy=comfy, pass_=pass_, base=base, listing=listing,
                  resolve=J.model_resolver(), cache=J.TG.modelid.temp_cache(),
                  dry_run=args.dry_run, target=args.target, timeout=args.timeout)
    if args.generate:
        todo = [(args.shot, which)]
    else:
        todo = [(sh, w) for sh, w, _n in R.missing_keyframes(s)]
        if args.shot:
            todo = [t for t in todo if t[0] == args.shot]
        if not todo:
            print("  no keyframe is missing (required, or asked for by the script)")
            return 0
    failed = 0
    for sh, w in todo:
        try:
            if args.generate:
                req = R.GenRequest(f"shot:{sh}:{w}", target=args.target, pass_=pass_)
                if args.dry_run:
                    (job,) = R.plan_generate(s, req, ready=R.target_ready(listing))
                    refs = R.references_text(job.references)
                    print(f"  shot:{sh}:{w}: {job.target.id} at {job.width}x{job.height}"
                          f" (renders {job.render_size[0]}x{job.render_size[1]} on "
                          f"{job.video_target}), seed {job.seed}"
                          + (f"\n      references: {refs}" if refs else "")
                          + f"\n      negative ({job.negative_source}): {job.negative!r}"
                          + f"\n{job.prompt}\n")
                    continue
                R.generate_and_wait(s, req, comfy, base, args.timeout, listing,
                                    common["resolve"], common["cache"],
                                    pick=True if args.pick else (False if args.no_pick else None))
                continue
            res = R.fill_keyframe(s, sh, w, **common)
            print(f"  shot:{sh}:{w}: {res.method}: {res.detail}")
        except (R.RefError, R.UnknownRef, R.NotUsable, R.FfmpegMissing, RuntimeError,
                ValueError) as e:
            print(f"  !! shot:{sh}:{w}: {e}")
            failed += 1
    return 1 if failed else 0


COMMANDS = {"takes": cmd_takes, "pick": cmd_pick, "override": cmd_override,
            "keyframe": cmd_keyframe, "discard": cmd_discard, "cut": cmd_cut}
