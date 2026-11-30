"""
splitshot -- a shot split in two at a frame, two shots merged into one, and each undone
(docs/SPLITTING.md): the script (core/board.split_shot, merge_shots), the picked takes cut as a
razor cuts them, cut.json and mix.json kept where they were.

    split(root, pass_, shot, frame, base_hash)   -> {"made", "lines", "takes", "note", "undo"}
    merge(root, pass_, shot, base_hash)          -> {"merged", "gone", "takes", "dropped", "undo"}
    undo(root, token) / redo(root, token)
    words(root, pass_)                           -> the recording's words, anchored in the cut

`frame` is a frame of the shot's take at the cut's rate, counted from its first (an anchor's
frame, mix.py): where a split falls in the shot. A split's snapshot (the script, cut.json and
mix.json as they were) is kept in `<ep>/_cache/undo/`, named by its token, so the timeline's
Ctrl+Z can put it back.
"""
from __future__ import annotations

import json
import os
import re
import time

from seriesmith import edit as E
from seriesmith import jobs as J
from seriesmith import mix as MX
from seriesmith import source as H
from seriesmith import takeimport as TI
from seriesmith import takes as T
from seriesmith.core import board as BD
from seriesmith.core import fileio as F

UNDO_DIR = os.path.join("_cache", "undo")
UNDO_KEEP = 50


class SplitError(ValueError):
    """A split or a merge that can't be made (400), said as it is."""
    http_status = 400


# ---------------------------------------------------------------------------
# what the episode knows of a shot
# ---------------------------------------------------------------------------

def _built(root: str, pass_: str, sid: str) -> dict:
    for d, i in J.episode_shots(root, pass_):
        if d["shots"][i]["id"] == sid:
            return d["shots"][i]
    raise SplitError(f"{sid} isn't in the built {pass_} shotlist: build the episode first")


def _seconds(root: str, pass_: str, shot: dict, fps: float) -> float:
    """How long the cut plays the shot: its window on the recording, else its duration."""
    if "audio_in" in shot and "audio_out" in shot:
        return float(shot["audio_out"]) - float(shot["audio_in"])
    if shot.get("duration"):
        return float(shot["duration"])
    if shot.get("length"):
        return float(shot["length"]) / fps
    raise SplitError(f"{shot['id']} has no length to split")


def _picked(root: str, pass_: str, sid: str) -> T.Take | None:
    """The take pass `pass_`'s cut plays for `sid` (its own pass's, finished), or None."""
    e = next((e for e in E.cut_entries(root, pass_) if e.shot == sid), None)
    if e is None or e.placeholder:
        return None
    t, _, ok = E.cut_take(root, e)
    return t if ok and t is not None and os.path.isfile(t.paths.mp4) else None


# ---------------------------------------------------------------------------
# the recording's words
# ---------------------------------------------------------------------------

def _recording_words(root: str) -> list[dict]:
    """The words of the recording the shots dub from (its vocal stem's when the series dubs from
    it, or when only the stem has been heard), each {"word", "start", "end"}; [] without."""
    from seriesmith import vocals as VOC
    from seriesmith.core.paths import show_file
    info = E.episode_track(root)
    if not info or not info.get("exists"):
        return []
    full = show_file(root, info["path"]) if not os.path.isabs(info["path"]) else info["path"]
    stem = VOC.fresh(full)
    order = [stem, full] if info.get("dub_from") == "vocals" else [full, stem]
    for p in order:
        if p and E.has_words(p):
            got = F.read_json_or(E.words_cache(p), None, want=list) or []
            return [w for w in got if isinstance(w, dict) and isinstance(w.get("start"), (int, float))]
    return []


_WORD = re.compile(r"[\w']+")


def _said(line: str) -> tuple[str, str]:
    """A dialogue line as (its speaker part, what's said)."""
    who, _, said = line.partition(":")
    return who, said.strip()


def script_words(lines: list[str], seconds: float, pace: str = "normal") -> list[dict]:
    """A shot's lines as words laid over its `seconds` the way core/speech times them: air
    before the first word, each word as long as its syllables at the pace, a beat between lines
    (longer at a change of speaker); squeezed to fit a shot too short for them. Each {"word",
    "start", "end"}: where the script says the words fall, until a take is heard."""
    from seriesmith.core import speech as SP
    said = []
    for ln in lines:
        who, text = _said(ln)
        text = re.sub(r"\([^)]*\)", " ", text)            # a (beat) inside the line isn't said
        words = text.split()
        if words:
            said.append((re.sub(r"\s*\(.*$", "", who).strip(), words))
    if not said or seconds <= 0:
        return []
    rate = SP.SPEECH_RATE.get(pace, SP.SPEECH_RATE["normal"])
    plan, t, prev = [], SP.HEAD_AIR, None
    for who, words in said:
        if prev is not None:
            t += SP.GAP_SPEAKER if who != prev else SP.GAP_SAME
        prev = who
        for w in words:
            d = max(1, SP.syllables(w)) / rate
            plan.append((w, t, t + d))
            t += d
    need = t + SP.TAIL_AIR
    k = min(1.0, seconds / need)
    return [{"word": w, "start": round(a * k, 3), "end": round(b * k, 3)} for w, a, b in plan]


def _pace(root: str, block_lines: list[str]) -> str:
    """The pace a shot's lines are said at: its `pace:`, else the series config's."""
    for ln in block_lines:
        key, val = BD._key(ln)
        if key == "pace" and val in ("slow", "normal", "fast"):
            return val
    cfg = J.series_config(root) or {}
    p = (cfg.get("speech") or {}).get("pace") if isinstance(cfg.get("speech"), dict) else None
    return p if p in ("slow", "normal", "fast") else "normal"


def divide_lines(lines: list[str], words: list[dict], start: float, end: float, at: float) -> tuple[list, int]:
    """Where each of a shot's `lines` goes when it's split at `at` (seconds on the recording), from
    the recording's `words` heard in its window `start`-`end`: matched to the lines in order, a
    word of the lines to its share of the words heard. "left", "right", or (left text, right text)
    for a line with more than one word on each side. And how many lines moved right."""
    heard = [w for w in words if start - 0.05 <= float(w["start"]) < end]
    said = [_WORD.findall(_said(ln)[1]) for ln in lines]
    total = sum(len(s) for s in said)
    if not heard or not total:
        return ["left"] * len(lines), 0
    out, k, moved = [], 0, 0
    for ln, ws in zip(lines, said):
        n = len(ws)
        # the heard word each of this line's words falls on
        times = [float(heard[min(len(heard) - 1, (k + j) * len(heard) // total)]["start"]) for j in range(n)]
        k += n
        before = sum(1 for t in times if t < at)
        if n == 0 or before == n:
            out.append("left")
        elif before == 0:
            out.append("right")
            moved += 1
        elif before >= 2 and n - before >= 2:
            who, text = _said(ln)
            cut = _nth_word_end(text, before)
            out.append((f"{who}: {text[:cut].strip()}", f"{who}: {text[cut:].strip()}"))
            moved += 1
        elif before * 2 >= n:
            out.append("left")
        else:
            out.append("right")
            moved += 1
    return out, moved


def _nth_word_end(text: str, n: int) -> int:
    """Where `text`'s n-th word (and what's stuck to it: a comma) ends."""
    ms = list(_WORD.finditer(text))
    end = ms[n - 1].end()
    while end < len(text) and not text[end].isspace():
        end += 1
    return end


def take_words(t: T.Take | None) -> list[dict]:
    """The words heard in a take's own sound, each {"word", "start", "end"} in seconds from its
    first frame: what the take checks' Whisper kept beside it (`<sound>.words.json`, takecheck.py),
    when it's as new as the sound. [] when the take hasn't been heard."""
    if t is None:
        return []
    sound = T.take_sound(t)
    if not sound or not E.has_words(sound):
        return []
    got = F.read_json_or(E.words_cache(sound), None, want=list) or []
    return [w for w in got if isinstance(w, dict) and isinstance(w.get("start"), (int, float))]


def _word(w: dict, shot: str, t0: float, t1: float, fps: float, script: bool = False) -> dict:
    return {"word": str(w.get("word") or "").strip(),
            "at": {"shot": shot, "frame": round(t0 * fps)},
            "end": {"shot": shot, "frame": max(round(t0 * fps), round(t1 * fps))},
            **({"script": True} if script else {})}


def words(root: str, pass_: str) -> list[dict]:
    """The words as the cut plays them: each {"word", "at": {shot, frame}, "end": {shot, frame}},
    at the cut's rate. A shot with a window on the recording has the recording's words inside it
    (a word in the shot it starts in); any other has its take's own, as the take checks heard them
    (a clip playing another's sound has none). A shot with lines and nothing heard has its
    script's, laid out by script_words and marked `"script": true`."""
    heard = _recording_words(root)
    fps = E.pass_fps(root, pass_)
    shots = {d["shots"][i]["id"]: d["shots"][i] for d, i in J.episode_shots(root, pass_)}
    try:
        doc = BD.read(H.read_source(root, "script").text)
    except (OSError, ValueError, H.SourceError):
        doc = {"blocks": []}
    blocks = {b["shot"]["id"]: b for b in doc["blocks"] if b["kind"] == "shot"}
    out = []
    for e in E.cut_entries(root, pass_):
        s = shots.get(e.shot)
        if e.orphan or not s:
            continue
        got = []
        if "audio_in" in s:
            a, b = float(s["audio_in"]), float(s["audio_out"])
            for w in heard:
                t0 = float(w["start"])
                if a <= t0 < b:
                    got.append(_word(w, e.shot, t0 - a, min(float(w.get("end") or t0), b) - a, fps))
        elif not e.audio and not e.placeholder:
            t, _, ok = E.cut_take(root, e)
            for w in take_words(t if ok else None):
                t0 = float(w["start"])
                got.append(_word(w, e.shot, t0, float(w.get("end") or t0), fps))
        blk = blocks.get(e.shot)
        if not got and blk is not None and not e.audio:
            lines = BD.dialogue_of(doc, doc["blocks"].index(blk))
            try:
                secs = _seconds(root, pass_, s, fps)
            except SplitError:
                secs = 0.0
            for w in script_words(lines, secs, _pace(root, blk["lines"])):
                got.append(_word(w, e.shot, w["start"], w["end"], fps, script=True))
        out += got
    return out


# ---------------------------------------------------------------------------
# the takes: a razor through the picked one, two joined
# ---------------------------------------------------------------------------

def _cut_from(root: str, pass_: str, shot: str, src: T.Take, first: int, frames: int, note: str) -> T.Take:
    """`shot`'s next take in `pass_`: frames first..first+frames of `src`, with its sound."""
    fps = E.take_fps(src) or E.pass_fps(root, pass_)
    origin = {"cut_from": {"shot": src.shot, "take": src.take, "pass": pass_,
                           "first": first, "frames": frames}}
    sound = (src.sidecar or {}).get("sound")

    def fill(mp4):
        TI.encode_span(src.paths.mp4, mp4, first, frames, fps)
        return [note]
    return TI.import_made(root, pass_, shot, fill, note, origin, **({"sound": sound} if sound else {}))


def _joined(root: str, pass_: str, shot: str, a: tuple[T.Take, int, int], b: tuple[T.Take, int, int]) -> T.Take:
    """`shot`'s next take in `pass_`: span a then span b, each (take, first, frames)."""
    fps = E.take_fps(a[0]) or E.pass_fps(root, pass_)
    origin = {"joined_from": [{"shot": t.shot, "take": t.take, "pass": pass_, "first": f, "frames": n}
                              for t, f, n in (a, b)]}

    def fill(mp4):
        parts = []
        try:
            for t, f, n in (a, b):
                p = F.temp_beside(mp4, ".mp4")
                parts.append(p)
                TI.encode_span(t.paths.mp4, p, f, n, E.take_fps(t) or fps)
            _concat(parts, mp4)
        finally:
            for p in parts:
                try:
                    os.remove(p)
                except OSError:
                    pass
        return [f"{a[0].shot} t{a[0].take:02d} and {b[0].shot} t{b[0].take:02d} joined"]
    return TI.import_made(root, pass_, shot, fill, "two shots merged", origin)


def _concat(parts: list[str], dst: str) -> None:
    from seriesmith import ff as FF
    from seriesmith import proc as PROC
    args = []
    for p in parts:
        args += ["-i", p]
    n = len(parts)
    graph = "".join(f"[{i}:v:0][{i}:a:0]" for i in range(n)) + f"concat=n={n}:v=1:a=1[v][a]"
    tmp = F.temp_beside(dst, ".mp4")
    try:
        PROC.run([*FF.tool("ffmpeg"), "-y", "-v", "error", *args, "-filter_complex", graph,
                  "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "slow", "-crf", "12",
                  "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", tmp],
                 check=True, capture_output=True, timeout=TI.ENCODE_TIMEOUT)
    except PROC.CalledProcessError as e:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise TI.TakeImportError("ffmpeg couldn't join the two takes: "
                                 + (e.stderr or b"").decode("utf-8", "replace")[-300:]) from None
    F.replace(tmp, dst)


def _has_audio(t: T.Take) -> bool:
    from seriesmith import finish as FI
    try:
        return bool(FI.probe(t.paths.mp4).get("audio"))
    except Exception:                                   # a take ffprobe can't read: no join
        return False


# ---------------------------------------------------------------------------
# cut.json and mix.json
# ---------------------------------------------------------------------------

CARRY = ("locked", "color", "flag", "refine_faces", "audio")


def _cut_after_split(cut: dict, left: str, new: str, takes: dict[str, tuple[int, int]]) -> dict:
    """Each pass's list with `new` straight after `left`, carrying the left's lock, colour and
    flag; each side's picked take the razor's (`takes`: pass -> (left's, new's)); the left's
    tail trim goes to the new shot."""
    out = dict(cut)
    for p in T.PASSES:
        rows = [dict(r) for r in cut.get(p) or []]
        i = next((k for k, r in enumerate(rows) if r.get("shot") == left), None)
        if i is None:
            continue
        row = rows[i]
        new_row = {"shot": new, **{k: row[k] for k in CARRY if k in row}}
        if p in takes:
            row["take"], new_row["take"] = takes[p]
            row.pop("pass", None)
        if row.get("trim_out"):
            new_row["trim_out"] = row.pop("trim_out")
        if row.get("fade_out"):
            new_row["fade_out"] = row.pop("fade_out")
        rows.insert(i + 1, new_row)
        out[p] = rows
    return out


def _cut_after_merge(cut: dict, keep: str, gone: str, takes: dict[str, int]) -> dict:
    out = dict(cut)
    for p in T.PASSES:
        rows = [dict(r) for r in cut.get(p) or []]
        a = next((r for r in rows if r.get("shot") == keep), None)
        b = next((r for r in rows if r.get("shot") == gone), None)
        if a is not None and b is not None:
            for k in ("trim_out", "fade_out"):
                a.pop(k, None)
                if b.get(k):
                    a[k] = b[k]
        if a is not None and p in takes:
            a["take"] = takes[p]
            a.pop("pass", None)
        out[p] = [r for r in rows if r.get("shot") != gone]
    return out


def _walk_anchors(node, fn) -> None:
    if isinstance(node, dict):
        if set(node) == {"shot", "frame"} and isinstance(node.get("frame"), int):
            fn(node)
            return
        for v in node.values():
            _walk_anchors(v, fn)
    elif isinstance(node, list):
        for v in node:
            _walk_anchors(v, fn)


def _mix_after_split(mix: dict, left: str, new: str, frames: dict[str, int]) -> dict:
    """Each pass's mix with whatever is anchored in `left` at or past the split (`frames`: pass
    -> the split's frame at that pass's rate) anchored in `new` at the same place."""
    out = json.loads(json.dumps(mix))
    for p, f in frames.items():
        def move(a, f=f):
            if a["shot"] == left and a["frame"] >= f:
                a["shot"], a["frame"] = new, a["frame"] - f
        for k, v in (out.get(p) or {}).items():
            if k not in ("fx",):
                _walk_anchors(v, move)
        voices = (out.get(p) or {}).get("voices")
        if isinstance(voices, dict) and left in voices:
            voices[new] = dict(voices[left])
    return out


def _mix_after_merge(mix: dict, keep: str, gone: str, frames: dict[str, int]) -> dict:
    out = json.loads(json.dumps(mix))
    for p, f in frames.items():
        def move(a, f=f):
            if a["shot"] == gone:
                a["shot"], a["frame"] = keep, a["frame"] + f
        for v in (out.get(p) or {}).values():
            _walk_anchors(v, move)
    return out


def held_picture(root: str, sid: str) -> str:
    """Where a held shot's picture is when its script names none: its first keyframe's place
    (refs/shots/<shot>/first.png; a storyboard stand-in's or a number's grey card goes there)."""
    return os.path.join(root, "refs", "shots", T.safe_id(sid), "first.png")


def _share_held_picture(root: str, sid: str, new: str) -> None:
    """A held shot split in two: the new half holds the same picture, so it doesn't wait for one."""
    src, dst = held_picture(root, sid), held_picture(root, new)
    if os.path.isfile(src) and not os.path.isfile(dst):
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        F.copy(src, dst)


def _keep(root: str, name: str) -> None:
    """The file as it is now into _history, as the timeline's own edits keep it."""
    path = os.path.join(root, name)
    if os.path.isfile(path):
        with open(path, "rb") as fh:
            H.save_history_bytes(root, name, fh.read())


def _write_cut(root: str, cut: dict) -> None:
    if cut != T.load_cut(root):
        _keep(root, T.CUT_FILE)
        T.save_cut(root, cut)


def _write_mix(root: str, mix: dict) -> None:
    if mix != MX.load(root):
        _keep(root, MX.MIX_FILE)
        MX.save(root, mix)


def _read_raw(path: str) -> str | None:
    try:
        with open(path, "rb") as fh:
            return fh.read().decode("utf-8")
    except OSError:
        return None


# ---------------------------------------------------------------------------
# the snapshot an undo puts back
# ---------------------------------------------------------------------------

def _undo_path(root: str, token: str) -> str:
    if not re.fullmatch(r"[0-9a-z-]{6,40}", token or ""):
        raise SplitError("that isn't an undo token")
    return os.path.join(root, UNDO_DIR, token + ".json")


def _snapshot(root: str, op: dict, before: dict, after_hash: str) -> str:
    token = time.strftime("%Y%m%d-%H%M%S") + f"-{int(time.time() * 1000) % 1000:03d}-{os.getpid() % 1000}"
    d = os.path.join(root, UNDO_DIR)
    F.write_json(os.path.join(d, token + ".json"), {"op": op, "before": before, "after_hash": after_hash})
    try:
        old = sorted(n for n in os.listdir(d) if n.endswith(".json"))
        for n in old[:-UNDO_KEEP]:
            os.remove(os.path.join(d, n))
    except OSError:
        pass
    return token


def _before(root: str, src: H.Source) -> dict:
    return {"script": src.text,
            "cut": _read_raw(os.path.join(root, T.CUT_FILE)),
            "mix": _read_raw(os.path.join(root, MX.MIX_FILE))}


def _put_back(root: str, path: str, text: str | None) -> None:
    if text is None:
        try:
            os.remove(path)
        except OSError:
            pass
    else:
        F.write_bytes(path, text.encode("utf-8"))


def undo(root: str, token: str) -> dict:
    """The script, cut.json and mix.json as they were before the split or merge `token` made;
    Conflict (409) when the script has changed since. The takes it cut stay."""
    snap = F.read_json_or(_undo_path(root, token), None, want=dict)
    if not snap:
        raise SplitError("that edit can't be undone now: its record is gone")
    src = H.read_source(root, "script")
    if src.hash != snap["after_hash"]:
        raise H.Conflict(src)
    b = snap["before"]
    _save_script(root, b["script"], src.hash, "undo")
    _put_back(root, os.path.join(root, T.CUT_FILE), b.get("cut"))
    _put_back(root, os.path.join(root, MX.MIX_FILE), b.get("mix"))
    return {"undone": snap["op"]["op"], "op": snap["op"]}


def redo(root: str, token: str) -> dict:
    """The split or merge `token` made, made again (a new token)."""
    snap = F.read_json_or(_undo_path(root, token), None, want=dict)
    if not snap:
        raise SplitError("that edit can't be redone now: its record is gone")
    op = snap["op"]
    base = H.read_source(root, "script").hash
    if op["op"] == "split":
        return split(root, op["pass"], op["shot"], op["frame"], base)
    return merge(root, op["pass"], op["shot"], base)


def _save_script(root: str, text: str, base_hash: str, why: str) -> str:
    saved = H.save_source(root, "script", text, base_hash)
    build = E.build_episode(root)
    if not build.get("ok"):
        errs = "; ".join(f"{p}: {v.get('error')}" for p, v in (build.get("passes") or {}).items()
                         if isinstance(v, dict) and v.get("error")) or build.get("error") or "the build failed"
        raise SplitError(f"the script after the {why} didn't build ({errs}); it's saved, "
                         "the old one is in _history")
    return saved["hash"]


# ---------------------------------------------------------------------------
# split and merge
# ---------------------------------------------------------------------------

def split(root: str, pass_: str, sid: str, frame: int, base_hash: str) -> dict:
    """Shot `sid` in two at `frame` (docs/SPLITTING.md)."""
    T.pass_subfolder(pass_)
    src = H.read_source(root, "script")
    if base_hash != src.hash:
        raise H.Conflict(src)
    if not isinstance(frame, int) or isinstance(frame, bool):
        raise SplitError("frame is a whole number: a frame of the shot's take")
    fps = E.pass_fps(root, pass_)
    shot = _built(root, pass_, sid)
    total = _seconds(root, pass_, shot, fps)
    seconds = frame / fps
    if not (1 <= frame and seconds < total - 0.5 / fps):
        raise SplitError(f"a split is inside {sid}: frame 1 to {max(1, round(total * fps) - 1)}")
    entry = next((e for e in E.cut_entries(root, pass_) if e.shot == sid), None)
    if entry is not None and entry.locked:
        raise SplitError(f"{sid} is locked in the {pass_} cut: unlock it first")

    doc = BD.read(src.text)
    try:
        block = BD.shot_block(doc, sid)
    except BD.BoardError as e:
        raise SplitError(str(e)) from None
    lines = BD.dialogue_of(doc, block)
    way, moved, note = None, 0, ""
    if lines:
        if "audio_in" in shot:
            heard, a, z = _recording_words(root), float(shot["audio_in"]), float(shot["audio_out"])
        else:                                       # its take's own sound, as the checks heard it
            heard, a, z = take_words(_picked(root, pass_, sid)), 0.0, total
        if not heard and "audio_in" not in shot:      # nothing heard: where the script puts them
            heard = script_words(lines, total, _pace(root, doc["blocks"][block]["lines"]))
            if heard:
                note = (f"{sid}'s lines were placed by the script's timing (nothing heard in it yet): "
                        "check them in Edit shot once it's rendered.")
        if heard:
            way, moved = divide_lines(lines, heard, a, z, a + seconds)
        else:
            note = (f"{sid}'s lines stay on it: there are no words heard to place them by (its "
                    "take's are heard by the take checks). Move any that come after the split in "
                    "Edit shot.")
    try:
        new = BD.split_shot(doc, block, seconds, total, way)
    except BD.BoardError as e:
        raise SplitError(str(e)) from None

    # the razor, in each pass that has a take of it (before anything is written: an encode can fail)
    razor: dict[str, tuple[int, int]] = {}
    made: dict[str, dict] = {}
    for p in T.PASSES:
        t = _picked(root, p, sid)
        n = E.take_frames(t)
        if not t or not n:
            continue
        tf = E.take_fps(t) or E.pass_fps(root, p)
        f = round(seconds * tf)
        if not (0 < f < n):
            continue
        lt = _cut_from(root, p, sid, t, 0, f, f"{sid} t{t.take:02d} up to the split")
        rt = _cut_from(root, p, new, t, f, n - f, f"{sid} t{t.take:02d} from the split")
        razor[p] = (lt.take, rt.take)
        made[p] = {"from": t.take, "left": lt.take, "right": rt.take}

    held = doc["blocks"][block]["shot"]["target"] == "hold"
    before = _before(root, src)
    if held:
        _share_held_picture(root, sid, new)
    after = _save_script(root, BD.text_of(doc), src.hash, "split")
    cut = T.load_cut(root)
    _write_cut(root, _cut_after_split(cut, sid, new, razor))
    split_frames = {p: round(seconds * E.pass_fps(root, p)) for p in T.PASSES}
    _write_mix(root, _mix_after_split(MX.load(root), sid, new, split_frames))
    op = {"op": "split", "pass": pass_, "shot": sid, "frame": frame}
    token = _snapshot(root, op, before, after)
    return {"made": new, "lines": len(lines), "lines_moved": moved, "takes": made,
            "note": note, "undo": token, "hash": after}


def merge(root: str, pass_: str, sid: str, base_hash: str, expect: str | None = None) -> dict:
    """Shot `sid` and the one after it in the script as one, `sid`'s (docs/SPLITTING.md); with
    `expect`, only when that's the shot after it (the cut can be in another order)."""
    T.pass_subfolder(pass_)
    src = H.read_source(root, "script")
    if base_hash != src.hash:
        raise H.Conflict(src)
    doc = BD.read(src.text)
    try:
        block = BD.shot_block(doc, sid)
        nxt = BD.next_shot(doc, block)
    except BD.BoardError as e:
        raise SplitError(str(e)) from None
    gone = doc["blocks"][nxt]["shot"]["id"]
    if expect and expect != gone:
        raise SplitError(f"the shot after {sid} in the script is {gone}, not {expect}: the cut is in "
                         "another order. Merge shots that follow each other in the script")
    entries = {e.shot: e for e in E.cut_entries(root, pass_)}
    for s in (sid, gone):
        if entries.get(s) and entries[s].locked:
            raise SplitError(f"{s} is locked in the {pass_} cut: unlock it first")
    fps = E.pass_fps(root, pass_)
    a_shot, b_shot = _built(root, pass_, sid), _built(root, pass_, gone)
    a_secs, b_secs = _seconds(root, pass_, a_shot, fps), _seconds(root, pass_, b_shot, fps)
    dropped = BD.own_action(doc, nxt)
    try:
        BD.merge_shots(doc, block, a_secs + b_secs)
    except BD.BoardError as e:
        raise SplitError(str(e)) from None

    joined: dict[str, int] = {}
    made: dict[str, dict] = {}
    for p in T.PASSES:
        ta, tb = _picked(root, p, sid), _picked(root, p, gone)
        na, nb = E.take_frames(ta), E.take_frames(tb)
        if not (ta and tb and na and nb) or not (_has_audio(ta) and _has_audio(tb)):
            continue
        fa = E.take_fps(ta) or E.pass_fps(root, p)
        fb = E.take_fps(tb) or E.pass_fps(root, p)
        if abs(fa - fb) > 1e-3:
            continue
        # each as the cut plays it: up to its length in the cut
        ka, kb = min(na, round(a_secs * fa)), min(nb, round(b_secs * fb))
        t = _joined(root, p, sid, (ta, 0, ka), (tb, 0, kb))
        joined[p] = t.take
        made[p] = {"take": t.take, "from": [ta.take, tb.take]}

    before = _before(root, src)
    after = _save_script(root, BD.text_of(doc), src.hash, "merge")
    _write_cut(root, _cut_after_merge(T.load_cut(root), sid, gone, joined))
    frames = {p: round(a_secs * E.pass_fps(root, p)) for p in T.PASSES}
    _write_mix(root, _mix_after_merge(MX.load(root), sid, gone, frames))
    op = {"op": "merge", "pass": pass_, "shot": sid}
    token = _snapshot(root, op, before, after)
    return {"merged": sid, "gone": gone, "takes": made, "dropped": dropped, "undo": token, "hash": after}
