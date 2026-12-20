#!/usr/bin/env python3
"""
takes.py — the on-disk contract for takes, overrides and the cut.

Everything that reads or writes a take, `overrides.json` or `cut.json` goes
through here: render, assemble, seriesmith and (later) the ComfyUI routes. The
one exception is the H3SaveShot node, which runs inside ComfyUI where this file
is not importable; it follows the sidecar rules below by hand.

A take of shot `sh020` in pass `final` lives in <episode>/renders/sh020/:

    sh020_t03.json            sidecar: provenance + status (see SIDECAR below)
    sh020_t03.shotlist.json   frozen one-shot shotlist the loader read
    sh020_t03.mp4             the render
    sh020_t03.jpg             mid-frame thumbnail
    sh020_t03_strip.jpg       STRIP_FRAMES frames side by side, for hover scrub
    sh020_t03_h3.wav          H3's own mix (written by the node, as before)

Pass `proxy` uses renders_proxy/ instead. Takes made before sidecars existed
have only the mp4 (and wav); they list as status "ok" with no provenance.

A discarded take (discard_files) moves to <episode>/renders/_trash/sh020/ with
its file names kept: nothing lists it, and its number is not reused.

SIDECAR — JSON object. Written by the queuer at queue time with status
"queued"; creating it is what reserves the take number (exclusive create, so
two queuers can't get the same number). H3SaveShot then sets:

    status      "ok" | "failed"
    finished    ISO-8601 local time
    frames      int, frames written
    mp4, thumb, strip   file names (not paths) of what it wrote, or null
    save_notes  the node's status string
    save_ms     what the saver spent, milliseconds per step: frames (the PNG
                sequence, only with save_frames), audio (the wav, and Demucs
                for dub_keep_foley), mp4 (the ffmpeg encode), thumb, strip,
                and total. ComfyUI reports only the whole graph's time, so
                this is how a slow take is attributed.
    latent      file name of the take's latent (<stem>.latent.safetensors),
                when the render kept one (the queuer's save_latent: true)

and leaves every other field alone. Updates are atomic (write a temp file in
the same folder, then os.replace). A queued take whose ComfyUI job is gone
without reaching the saver is marked "failed" by whoever notices (see
`sweep_queued`).

Queuer fields: version, shot, take, pass, target, status, queued,
comfy_prompt_id, seed, seed_source, model, loras, steps, width, height,
length, shot_hash, overrides (names of the fields an override replaced),
parent_take, note, refs (list of {slot, path, sha1}).

Stdlib only.
"""
from __future__ import annotations

import contextlib
import contextvars
import datetime as _dt
import glob
import hashlib
import json
import os
import re
import threading
import time
from dataclasses import dataclass, field

from seriesmith.core.paths import show_file
from seriesmith import color as COL
from seriesmith.core import fileio as F
from seriesmith.core import paths as P

SIDECAR_VERSION = 1
DEFAULT_TARGET = "minimax_h3_ref2va"
PASSES = ("final", "proxy")
STATUSES = ("queued", "ok", "failed")
STRIP_FRAMES = 8


# ---------------------------------------------------------------------------
# names and paths
# ---------------------------------------------------------------------------

TRASH = "_trash"            # discarded takes: <renders>/_trash/<shot>/, refs/_takes/_trash/<key>/


class StillQueued(Exception):
    """Discard of a take that is still queued (cancel it first)."""
    http_status = 409               # api.handler answers it with this


def safe_id(shot_id: str) -> str:
    """The folder/file-safe form of a shot id. Same rule as the node and render."""
    return P.safe_id(shot_id, "shot")


def pass_subfolder(pass_: str) -> str:
    if pass_ not in PASSES:
        raise ValueError(f"pass must be one of {PASSES}, not {pass_!r}")
    return "renders_proxy" if pass_ == "proxy" else "renders"


def shot_dir(root: str, pass_: str, shot_id: str, folder: str | None = None) -> str:
    """`folder` overrides the pass's standard subfolder (render --subfolder)."""
    return os.path.join(root, folder or pass_subfolder(pass_), safe_id(shot_id))


def stem(shot_id: str, take: int) -> str:
    return f"{safe_id(shot_id)}_t{take:02d}"


@dataclass
class TakePaths:
    dir: str
    stem: str

    def _p(self, suffix: str) -> str:
        return os.path.join(self.dir, self.stem + suffix)

    @property
    def sidecar(self) -> str: return self._p(".json")
    @property
    def shotlist(self) -> str: return self._p(".shotlist.json")
    @property
    def mp4(self) -> str: return self._p(".mp4")
    @property
    def thumb(self) -> str: return self._p(".jpg")
    @property
    def strip(self) -> str: return self._p("_strip.jpg")
    @property
    def h3_wav(self) -> str: return self._p("_h3.wav")
    # Phase 13: the take's kept latent, and its upscale (a version of the take,
    # not a take: take_numbers doesn't match these names)
    @property
    def latent(self) -> str: return self._p(".latent.safetensors")
    @property
    def up_mp4(self) -> str: return self._p(".up.mp4")
    @property
    def up_sidecar(self) -> str: return self._p(".up.json")
    # the upscale's last frame at the size it was made (before the delivery
    # crop): what a continuity shot's upscale starts from (upscale)
    @property
    def up_last(self) -> str: return self._p(".up_last.png")
    # the upscale's re-sampled latent, kept when the next shot in the cut is
    # `continuous: latent`: that shot's upscale holds its tail (upscale)
    @property
    def up_latent(self) -> str: return self._p(".up.latent.safetensors")
    @property
    def up_shotlist(self) -> str: return self._p(".up.shotlist.json")
    # the post pass (post): a version of the upscale, made from its .up.mp4
    @property
    def post_mp4(self) -> str: return self._p(".post.mp4")
    @property
    def post_sidecar(self) -> str: return self._p(".post.json")
    # the take's voice stem (voices.py): its sound with the model's music and room tone split
    # off, for the mix's voices only, and what it was made from
    @property
    def voice(self) -> str: return self._p(".voice.wav")
    @property
    def voice_record(self) -> str: return self._p(".voice.json")


def take_paths(root: str, pass_: str, shot_id: str, take: int,
               folder: str | None = None) -> TakePaths:
    return TakePaths(shot_dir(root, pass_, shot_id, folder), stem(shot_id, take))


def trash_dir(root: str, pass_: str, shot_id: str, folder: str | None = None) -> str:
    """Where a shot's discarded takes go: <renders>/_trash/<shot>/."""
    return os.path.join(root, folder or pass_subfolder(pass_), TRASH, safe_id(shot_id))


def stem_files(d: str, stem_: str) -> list[str]:
    """Every file in `d` that belongs to the take `stem_` (sh020_t03.json,
    sh020_t03.mp4, sh020_t03_strip.jpg, ...; not sh020_t030.*), sorted."""
    try:
        names = os.listdir(d)
    except OSError:
        return []
    return sorted(os.path.join(d, n) for n in names
                  if n.startswith(stem_) and n[len(stem_):len(stem_) + 1] in (".", "_")
                  and os.path.isfile(os.path.join(d, n)))


def in_trash(d: str, stem_: str) -> bool:
    """True when `d` (a trash folder, or any folder under it) holds a file of
    the take `stem_`: its number stays used."""
    if not os.path.isdir(d):
        return False
    for dirpath, _dirs, _files in os.walk(d):
        if stem_files(dirpath, stem_):
            return True
    return False


def discard_files(files: list[str], trash: str) -> list[str]:
    """Move `files` into the folder `trash`, names kept. Nothing is deleted:
    when a name is already there (a take number used again by an explicit
    re-render), the whole set goes to a dated subfolder instead. Returns the
    new paths."""
    dst = trash
    if any(os.path.exists(os.path.join(dst, os.path.basename(f))) for f in files):
        stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        dst, n = os.path.join(trash, stamp), 1
        while os.path.exists(dst):
            n += 1
            dst = os.path.join(trash, f"{stamp}-{n}")
    os.makedirs(dst, exist_ok=True)
    out = []
    for f in files:
        to = os.path.join(dst, os.path.basename(f))
        F.replace(f, to)
        out.append(to)
    return out


# ---------------------------------------------------------------------------
# JSON files
# ---------------------------------------------------------------------------

# Writing and reading files safely lives in core/fileio; these are the names
# the rest of seriesmith has always used for it.
_shared = F.shared
read_json = F.read_json
read_json_kept = F.read_json_kept
read_json_copy = F.read_json_copy
forget_kept = F.forget_kept
write_json = F.write_json


# A record (a take's, a ref's, an upscale's, a post's, a finish's sidecar) as its
# job goes: the same three fields closing any of them as failed, and the prompt
# id once a backend has the job. Five modules each wrote their own.

def record_queued(path: str, prompt_id: str) -> dict:
    return update_sidecar(path, comfy_prompt_id=prompt_id)


def record_failed(path: str, why: str) -> dict:
    return update_sidecar(path, status="failed", finished=now(), save_notes=why)


def settings_hash(settings: dict) -> str:
    """A short hash of a recipe's settings (an upscale's, a post's), stored in
    its record to tell later whether the recipe changed. Never change it: every
    record made before would read as changed."""
    return hashlib.sha1(json.dumps(settings, sort_keys=True).encode()).hexdigest()[:12]


def now() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def content_hash(obj) -> str:
    """sha1 of a JSON value in canonical form (sorted keys, no whitespace)."""
    blob = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()


# path -> (size, mtime_ns, sha1). The episode status checks every take's refs
# against the sha1s its sidecar recorded: thousands of hashes of the same few
# hundred pictures per request, gigabytes read to learn nothing changed. A file
# whose size and mtime are unchanged is not read again -- unless it was written
# within the last RACY_S seconds, when a second write could share its mtime
# (Windows stamps writes at timer resolution); those are hashed every time.
_SHA1_CACHE: dict[str, tuple[int, int, str]] = {}
_SHA1_CACHE_MAX = 20000
RACY_S = F.RACY_S


# a file's sha1 looked up once while one answer is made (one_look)
_LOOK: contextvars.ContextVar[dict | None] = contextvars.ContextVar("one_look", default=None)


@contextlib.contextmanager
def one_look():
    """Within it, a file's sha1 is asked of the disk once: an episode's status
    checks every take's reference pictures, the same few files hundreds of
    times."""
    token = _LOOK.set({})
    try:
        yield
    finally:
        _LOOK.reset(token)


def once(key: tuple, work):
    """work(), done once for `key` within one_look() (every time outside it)."""
    memo = _LOOK.get()
    if memo is None:
        return work()
    if key not in memo:
        memo[key] = work()
    return memo[key]


def file_sha1(path: str) -> str | None:
    memo = _LOOK.get()
    if memo is None:
        return _file_sha1(path)
    if path not in memo:
        memo[path] = _file_sha1(path)
    return memo[path]


def _file_sha1(path: str) -> str | None:
    try:
        st = os.stat(path)
    except FileNotFoundError:
        return None
    key = os.path.normcase(os.path.abspath(path))
    hit = _SHA1_CACHE.get(key)
    if hit and hit[0] == st.st_size and hit[1] == st.st_mtime_ns:
        return hit[2]
    # ...and between server runs (diskcache: the settings folder's cache/)
    from seriesmith import diskcache as DC
    kept = DC.store("sha1")
    with DC.lock():
        hit = kept.get(key)
    if isinstance(hit, list) and len(hit) == 3 and hit[0] == st.st_size and hit[1] == st.st_mtime_ns:
        _SHA1_CACHE[key] = (st.st_size, st.st_mtime_ns, hit[2])
        return hit[2]
    try:
        sha = F.file_digest(path)
    except FileNotFoundError:
        return None
    if time.time() - st.st_mtime_ns / 1e9 > RACY_S:
        if len(_SHA1_CACHE) >= _SHA1_CACHE_MAX:
            _SHA1_CACHE.clear()
        _SHA1_CACHE[key] = (st.st_size, st.st_mtime_ns, sha)
        with DC.lock():
            kept[key] = [st.st_size, st.st_mtime_ns, sha]
        DC.touched("sha1")
    return sha


# ---------------------------------------------------------------------------
# takes
# ---------------------------------------------------------------------------

@dataclass
class Take:
    shot: str
    take: int
    pass_: str
    paths: TakePaths
    sidecar: dict | None = None
    # its folder's listing ({name: (size, mtime_ns)}, takefiles.listing) when it
    # was listed from one: what is there is read from it, not asked of the disk
    files: dict | None = field(default=None, repr=False, compare=False)
    # what its files say, when listed by takefiles ({"sidecar", "up", "post", "audio"})
    facts: dict | None = field(default=None, repr=False, compare=False)

    def exists(self, path: str) -> bool:
        """Whether one of the take's files is there (from its listing, if any)."""
        if self.files is not None and os.path.dirname(path) == self.paths.dir:
            return os.path.basename(path) in self.files
        return os.path.isfile(path)

    @property
    def status(self) -> str:
        if self.sidecar is not None:
            return self.sidecar.get("status", "queued")
        return "ok" if self.exists(self.paths.mp4) else "failed"

    @property
    def has_video(self) -> bool:
        return self.exists(self.paths.mp4)

    @property
    def usable(self) -> bool:
        """What assemble may cut in: finished and the mp4 is really there."""
        return self.status == "ok" and self.has_video


def take_numbers(root: str, pass_: str, shot_id: str, folder: str | None = None) -> list[int]:
    """Every take number with an mp4 or a sidecar, ascending."""
    d = shot_dir(root, pass_, shot_id, folder)
    s = re.escape(safe_id(shot_id))
    nums = set()
    for p in glob.glob(os.path.join(d, f"{safe_id(shot_id)}_t*")):
        m = re.fullmatch(rf"{s}_t(\d+)\.(?:json|mp4)", os.path.basename(p))
        if m:
            nums.add(int(m.group(1)))
    return sorted(nums)


def read_sidecar(path: str) -> dict | None:
    """A sidecar, or None if there is none. One caught mid-reservation (claimed
    but not yet written) or otherwise unparsable reads as queued."""
    try:
        data = read_json(path)
    except ValueError:
        return {"status": "queued", "unreadable": True}
    if data is not None and not isinstance(data, dict):
        return {"status": "queued", "unreadable": True}
    return data


def list_takes(root: str, pass_: str, shot_id: str, folder: str | None = None) -> list[Take]:
    out = []
    for n in take_numbers(root, pass_, shot_id, folder):
        tp = take_paths(root, pass_, shot_id, n, folder)
        out.append(Take(shot_id, n, pass_, tp, read_sidecar(tp.sidecar)))
    return out


def get_take(root: str, pass_: str, shot_id: str, take: int,
             folder: str | None = None) -> Take | None:
    tp = take_paths(root, pass_, shot_id, take, folder)
    if not (os.path.isfile(tp.sidecar) or os.path.isfile(tp.mp4)):
        return None
    return Take(shot_id, take, pass_, tp, read_sidecar(tp.sidecar))


def source_stamp(path: str) -> dict:
    """What an upscale records about the take it was made from, so it can tell
    later whether the take is still that one: size and mtime (cheap) and sha1."""
    st = os.stat(path)
    return {"source_size": st.st_size, "source_mtime_ns": st.st_mtime_ns,
            "source_sha1": file_sha1(path)}


def lost_job(path: str, data: dict) -> dict:
    """A queued record (an upscale, a post, a tour) whose job seriesmith's
    queue no longer has (the server restarted while it waited or ran) is
    failed, as sweep_queued fails such a take: otherwise it reads "on its way"
    forever, and a master waits for it. Left alone outside the server
    (MANAGED None)."""
    if (data.get("status") != "queued" or data.get("queue") != QUEUE or MANAGED is None
            or not data.get("comfy_prompt_id") or data["comfy_prompt_id"] in MANAGED()):
        return data
    fresh = read_sidecar(path)            # read again after the queue's answer (sweep_queued)
    if (fresh or {}).get("status") != "queued":
        return fresh or data
    return update_sidecar(path, status="failed", finished=now(),
                          error="seriesmith's queue no longer has its job (the server "
                                "restarted?): run it again")


def upscale_of(take: Take) -> dict | None:
    """The take's upscale record (<stem>.up.json) with `fresh` added: finished,
    its mp4 there, and made from the take's mp4 as it is now (size and mtime
    match, or failing that its sha1). None: the take has never been upscaled."""
    data = read_sidecar(take.paths.up_sidecar)
    if data is None:
        return None
    data = lost_job(take.paths.up_sidecar, data)
    fresh = False
    if data.get("status") == "ok" and os.path.isfile(take.paths.up_mp4) and take.has_video:
        st = os.stat(take.paths.mp4)
        same = (data.get("source_size") == st.st_size
                and data.get("source_mtime_ns") == st.st_mtime_ns)
        fresh = same or (data.get("source_sha1") is not None
                         and data.get("source_sha1") == file_sha1(take.paths.mp4))
    return {**data, "fresh": fresh}


def post_of(take: Take, up: dict | None = None) -> dict | None:
    """The take's post record (<stem>.post.json) with `fresh` added: finished,
    its mp4 there, made from the upscale as it is now (its stamp, as upscale_of
    checks the take's), and that upscale itself fresh. None: never post-processed."""
    data = read_sidecar(take.paths.post_sidecar)
    if data is None:
        return None
    data = lost_job(take.paths.post_sidecar, data)
    up = upscale_of(take) if up is None else up
    fresh = False
    if (data.get("status") == "ok" and os.path.isfile(take.paths.post_mp4)
            and up and up.get("fresh") and os.path.isfile(take.paths.up_mp4)):
        st = os.stat(take.paths.up_mp4)
        same = (data.get("source_size") == st.st_size
                and data.get("source_mtime_ns") == st.st_mtime_ns)
        fresh = same or (data.get("source_sha1") is not None
                         and data.get("source_sha1") == file_sha1(take.paths.up_mp4))
    return {**data, "fresh": fresh}


def latest_usable(takes: list[Take]) -> Take | None:
    ok = [t for t in takes if t.usable]
    return ok[-1] if ok else None


# ---------------------------------------------------------------------------
# a shot's sound: generate, clone, or dub a track (overrides.json `sound`)
# ---------------------------------------------------------------------------
#
# What a shot's next render does for its sound, set in the editor beside the
# script's own (`policy:`, audio.mode): {"mode": "generate" | "clone" | "dub",
# "dub": source, "keep_foley"?: false (a dub: the voice alone, no sound of
# the model's under it)} where a dub's source is
#
#   {"from": "track"}                      the shot's window of the recording
#   {"from": "take", "pass": p, "take": n} a take's sound (either pass), this shot's, or
#                                          with "shot" another's
#   {"from": "dub", "take": n}             a generated dub track
#   {"from": "line"}                       the shot's lines (lines.py), their picked takes
#
# One choice, for the next render and the cut alike: a shot on dub plays its dub in the cut, and
# generate and clone play the take's own (cut_dub_spec). A take rendered to the dub also has what
# the model gave back, the voice and whatever it made around that, in its mp4 and `_h3.wav`: heard
# in the take's preview, and in the cut if asked for that shot (dub_model_sound). A
# cut entry's `audio` (Adjust, another source, silence) is on purpose, and wins over this.
#
# Dub tracks are the shot rendered tiny on a voice model for its sound only
# (jobs.RenderRequest.dub_track), kept as takes of their own in
# <episode>/dub/<shot>/: never in the take list or the cut. It is a top-level
# map ({"sound": {"sh040": {...}}}), not in a shot's block, whose dicts are
# per-target overrides.

DUB_FOLDER = "dub"
SOUND_MODES = ("generate", "clone", "dub")
DUB_FROM = ("track", "take", "dub", "line")


def shot_sound(data: dict, shot_id: str) -> dict | None:
    """The shot's sound as overrides.json sets it, or None (the script's)."""
    s = (data.get("sound") or {}).get(shot_id)
    return dict(s) if isinstance(s, dict) and s.get("mode") in SOUND_MODES else None


def check_sound(sound) -> dict | None:
    """`sound` as set_shot_sound keeps it; ValueError for anything else."""
    if sound is None:
        return None
    if not isinstance(sound, dict) or sound.get("mode") not in SOUND_MODES:
        raise ValueError(f"sound.mode must be one of {', '.join(SOUND_MODES)}")
    out = {"mode": sound["mode"]}
    if sound["mode"] != "dub":
        return out
    src = sound.get("dub")
    if not isinstance(src, dict) or src.get("from") not in DUB_FROM:
        raise ValueError("a dub names its track: sound.dub.from is track, take, dub or line")
    d = {"from": src["from"]}
    if src["from"] in ("take", "dub"):
        n = src.get("take")
        if isinstance(n, bool) or not isinstance(n, int) or n < 1:
            raise ValueError("sound.dub.take must be a take number")
        d["take"] = n
    if src["from"] == "take":
        if src.get("pass") not in PASSES:
            raise ValueError(f"sound.dub.pass must be one of {', '.join(PASSES)}")
        d["pass"] = src["pass"]
        if src.get("shot") is not None:
            if not isinstance(src["shot"], str) or not src["shot"]:
                raise ValueError("sound.dub.shot must be a shot's id")
            d["shot"] = src["shot"]
    out["dub"] = d
    # the model's own sound laid under the voice (dub_keep_foley), or the voice
    # alone (dub); kept only when off, so the default stays as it was
    keep = sound.get("keep_foley", True)
    if not isinstance(keep, bool):
        raise ValueError("sound.keep_foley must be true or false")
    if not keep:
        out["keep_foley"] = False
    # a held picture's voice: how many frames after the cut it starts (hold.HOLD_LEAD when unset)
    lead = sound.get("lead")
    if lead is not None:
        if isinstance(lead, bool) or not isinstance(lead, int) or not 0 <= lead <= 240:
            raise ValueError("sound.lead must be a whole number of frames, 0 to 240")
        out["lead"] = lead
    return out


def set_shot_sound(data: dict, shot_id: str, sound: dict | None) -> dict:
    """Set a shot's sound (check_sound's form), or None: back to the script's."""
    sound = check_sound(sound)
    block = data.setdefault("sound", {})
    if sound:
        block[shot_id] = sound
    else:
        block.pop(shot_id, None)
        if not block:
            data.pop("sound", None)
    return data


def dub_tracks(root: str, shot_id: str) -> list[Take]:
    """A shot's generated dub tracks, oldest first."""
    return list_takes(root, PASSES[0], shot_id, DUB_FOLDER)


def take_sound(t: Take) -> str | None:
    """The file holding a take's sound: its _h3.wav, else its mp4 (when it
    has an audio stream), else None."""
    from seriesmith import peaks as PK           # imported on demand
    if os.path.isfile(t.paths.h3_wav):
        return t.paths.h3_wav
    return t.paths.mp4 if PK.has_audio(t.paths.mp4) else None


def dub_source(root: str, shot_id: str, src: dict) -> tuple[str | None, str]:
    """(the file a dub source plays, its label) for a take or a dub track; the
    file is None when the take isn't finished or has no sound. A `track`
    source is the shot's window of the recording, not a file: (None, "track")."""
    if src.get("from") == "track":
        return None, "the recorded track"
    if src.get("from") == "line":
        from seriesmith import lines as LN       # imported on demand
        return LN.shot_sound_file(root, shot_id), "its lines"
    if src.get("from") == "dub":
        t = get_take(root, PASSES[0], shot_id, int(src["take"]), DUB_FOLDER)
        label = f"dub track {int(src['take'])}"
    else:
        other = src.get("shot") or shot_id
        t = get_take(root, src["pass"], other, int(src["take"]))
        label = (f"{other} " if other != shot_id else "") + f"t{int(src['take']):02d}" + (
            "" if src["pass"] == PASSES[0] else f" ({src['pass']})")
    if t is None or not t.usable:
        return None, label
    return take_sound(t), label


def dub_offset(data: dict, shot_id: str) -> float:
    """How far a shot's dub is slid in the cut, in seconds, to line up with a take it wasn't rendered
    to (Line up with the take). Apart from `sound`: it changes no render, so nothing goes stale."""
    v = (data.get("dub_offset") or {}).get(shot_id)
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0.0


def set_dub_offset(data: dict, shot_id: str, seconds: float | None) -> dict:
    block = data.setdefault("dub_offset", {})
    if seconds:
        block[shot_id] = round(float(seconds), 3)
    else:
        block.pop(shot_id, None)
    if not block:
        data.pop("dub_offset", None)
    return data


def dub_model_sound(data: dict, shot_id: str) -> bool:
    """Whether the cut plays what the model gave back with a take rendered to the shot's dub (the voice,
    and the effects or music it made around that), not the dub. Changes no render."""
    return bool((data.get("dub_model_sound") or {}).get(shot_id))


def set_dub_model_sound(data: dict, shot_id: str, on: bool) -> dict:
    block = data.setdefault("dub_model_sound", {})
    if on:
        block[shot_id] = True
    else:
        block.pop(shot_id, None)
    if not block:
        data.pop("dub_model_sound", None)
    return data


def rendered_to_dub(root: str, sound: dict | None, shot_id: str, sidecar: dict | None) -> bool:
    """Whether a take was rendered to the shot's dub as it is now: its mouths follow it, and its own
    sound is that voice with the model's effects under it."""
    if not sound or sound.get("mode") != "dub":
        return False
    made = (sidecar or {}).get("sound") or {}
    if made.get("mode") != "dub" or made.get("dub") != sound.get("dub"):
        return False
    if sound["dub"].get("from") == "line":
        from seriesmith import lines as LN       # imported on demand
        return (sidecar or {}).get("dub_lines") == LN.shot_sound_id(root, shot_id)
    return True


def cut_dub_spec(root: str, shot_id: str, sound: dict | None, sidecar: dict | None, entry: dict | None,
                 offset: float = 0.0, take_wav: str | None = None, model_sound: bool = False) -> dict | None:
    """What the cut plays for a shot on dub, as a cut entry's `audio`: the dub, or with `model_sound`, and
    a take rendered to it, what the model gave back (`take_wav`, the take's `_h3.wav`). None: the take's
    own sound (not on dub, or the dub isn't there yet). `entry`: the shot's shotlist entry, with the
    shotlist's defaults as `_defaults`, for its window of the recording."""
    if not sound or sound.get("mode") != "dub":
        return None
    if model_sound and rendered_to_dub(root, sound, shot_id, sidecar):
        if take_wav and os.path.isfile(take_wav):
            return {"source": "file", "path": os.path.relpath(take_wav, root).replace(os.sep, "/")}
        return None
    src = sound["dub"]
    out: dict | None = None
    if src["from"] == "track":
        from seriesmith.targets import held_audio as HA
        rec = (entry or {}).get("audio_in") is not None and HA.dub_recording({"defaults": entry.get("_defaults") or {}}, entry)
        if rec:
            out = {"source": "file", "path": str(rec).replace(os.sep, "/"), "start": float(entry["audio_in"])}
    elif src["from"] == "take":
        out = {"source": "take", "shot": src.get("shot") or shot_id, "take": int(src["take"]), "pass": src["pass"]}
    else:
        f, _ = dub_source(root, shot_id, src)
        if f:
            out = {"source": "file", "path": os.path.relpath(f, root).replace(os.sep, "/")}
    if out and offset:
        out["offset"] = float(offset)
    return out


def reserve_take(root: str, pass_: str, shot_id: str, sidecar: dict,
                 take: int | None = None, folder: str | None = None) -> Take:
    """Create the sidecar for the next free take number (or `take`) and return it.

    Exclusive create, so concurrent queuers each get their own number. With an
    explicit `take` the sidecar is overwritten: that is `--take N`, a deliberate
    re-render into an existing number.
    """
    d = shot_dir(root, pass_, shot_id, folder)
    os.makedirs(d, exist_ok=True)
    if take is not None:
        tp = take_paths(root, pass_, shot_id, take, folder)
        data = dict(sidecar, version=SIDECAR_VERSION, shot=shot_id, take=take,
                    **{"pass": pass_})
        write_json(tp.sidecar, data)
        return Take(shot_id, take, pass_, tp, data)
    nums = take_numbers(root, pass_, shot_id, folder)
    n, data = claim_number(
        (nums[-1] + 1) if nums else 1,
        lambda k: take_paths(root, pass_, shot_id, k, folder).sidecar,
        lambda k: dict(sidecar, version=SIDECAR_VERSION, shot=shot_id, take=k,
                       **{"pass": pass_}),
        # a legacy take (mp4, no sidecar) owns its number, and so does a discarded one
        taken=lambda k: (os.path.isfile(take_paths(root, pass_, shot_id, k, folder).mp4)
                         or in_trash(trash_dir(root, pass_, shot_id, folder),
                                     stem(shot_id, k))))
    return Take(shot_id, n, pass_, take_paths(root, pass_, shot_id, n, folder), data)


def claim_number(first: int, sidecar_of, data_for, taken=None) -> tuple[int, dict]:
    """Reserve the first free number from `first` up by creating its sidecar.

    `sidecar_of(n)` is number n's sidecar path, `data_for(n)` its content, and
    `taken(n)` (optional) says a number is owned by something other than a
    sidecar. The claim is an exclusive create, so concurrent callers each get
    their own number; the content is then written atomically. Returns
    (number, content). Used for video takes and ref takes alike.
    """
    n = first
    while True:
        path = sidecar_of(n)
        if taken is not None and taken(n):
            n += 1
            continue
        try:
            open(path, "x").close()                # the claim
        except FileExistsError:
            n += 1
            continue
        data = data_for(n)
        write_json(path, data)                     # the content, atomically
        return n, data


_LOCKS: dict = {}
_LOCKS_LOCK = threading.Lock()


def _lock_for(path: str) -> threading.Lock:
    key = os.path.normcase(os.path.abspath(path))
    with _LOCKS_LOCK:
        return _LOCKS.setdefault(key, threading.Lock())


def recorded_inputs(sidecar: dict | None, root: str) -> dict:
    """A take's staged inputs ({role: name in ComfyUI's input folder}): its record's
    `inputs`, and the keyframes its `refs` name. Queued renders before 2026-11-06 never
    recorded `inputs` (they're staged after the record is written), so an upscale lost
    its keyframes and a continuity shot its source. A keyframe since replaced by another
    picture isn't this take's, unless the render cut it itself (`continuity`)."""
    sc = sidecar or {}
    out = dict(sc.get("inputs") or {})
    for r in sc.get("refs") or []:
        role, sha, path = r.get("role"), r.get("sha1"), r.get("path")
        if role not in ("first", "last") or role in out or not sha or not path:
            continue
        full = os.path.join(root, path)
        if not os.path.isfile(full):
            continue
        if file_sha1(full) != sha and not (role == "first" and sc.get("continuity")):
            continue
        out[role] = f"seriesmith/{str(sha)[:20]}{os.path.splitext(path)[1]}"
    return out


def update_sidecar(path: str, **fields) -> dict:
    """`fields` merged into the record at `path`: one read-modify-write at a
    time per file in this process (the queue's threads and the routes both
    update records), so neither loses the other's fields."""
    with _lock_for(path):
        data = read_json(path, {}) or {}
        data.update(fields)
        write_json(path, data)
        return data


def _parse_time(s) -> _dt.datetime | None:
    try:
        return _dt.datetime.fromisoformat(s)
    except (TypeError, ValueError):
        return None


# The ids of the jobs this process's queue still has, and its name (runner.Runner
# sets both): a queued take with a `backend` whose `queue` is this one is swept
# against these instead of ComfyUI's queue; another queue's is left alone (the
# server's, while the command line renders). None: no queue here.
MANAGED = None
QUEUE = None


def sweep_queued(takes: list[Take], alive: set[str], as_of: str | None = None,
                 grace_s: float = 120.0) -> list[Take]:
    """Mark queued takes whose ComfyUI job is no longer pending or running as failed.

    `alive` is every prompt id ComfyUI still has in /queue (pending or running),
    fetched at `as_of` (default: now, which is only right if it was just
    fetched). The saver runs inside the job, so a job that has left the queue
    has already written its sidecar if it ever will. Two cases are left alone,
    because the snapshot can't speak for them:

    - a take queued after the snapshot was taken;
    - a take with no prompt id yet that was reserved less than `grace_s` ago
      (the queuer reserves first and queues a moment later).

    Returns the takes it changed.
    """
    snap = _parse_time(as_of) or _dt.datetime.now().astimezone()
    changed = []
    managed = None
    for t in takes:
        sc = t.sidecar
        if sc is None or sc.get("status") != "queued":
            continue
        if sc.get("backend"):
            # a backend runs it, not this ComfyUI's queue: seriesmith's queue
            # says for the takes it owns (`queue`); one rendered from the
            # command line is that process's to finish
            if sc.get("queue") != QUEUE or MANAGED is None:
                continue
            if managed is None:
                managed = MANAGED()
            if sc.get("comfy_prompt_id") in managed:
                continue
            # read again, after the queue was asked: a job that finished between the
            # caller's read and that answer has closed its take (ok) and left the queue,
            # and failing it from the old read marked finished pictures failed
            fresh = read_sidecar(t.paths.sidecar)
            if (fresh or {}).get("status") != "queued":
                t.sidecar = fresh
                continue
            t.sidecar = update_sidecar(t.paths.sidecar, status="failed", finished=now(),
                                       save_notes="seriesmith's queue no longer has its job "
                                                  "(the server restarted?)")
            changed.append(t)
            continue
        if sc.get("comfy_prompt_id") in alive:
            continue
        queued = _parse_time(sc.get("queued"))
        if queued is not None and queued >= snap:
            continue
        if not sc.get("comfy_prompt_id") and (
                queued is None or (snap - queued).total_seconds() < grace_s):
            continue
        t.sidecar = update_sidecar(t.paths.sidecar, status="failed", finished=now(),
                                   save_notes="job left the ComfyUI queue without saving")
        changed.append(t)
    return changed


# ---------------------------------------------------------------------------
# overrides.json
# ---------------------------------------------------------------------------
#
# {"episode": "ep01",
#  "shots": {"sh020": {"minimax_h3_ref2va": {
#      "seed": null | int, "note": "",
#      "final": {"base_hash": "…", "prompt": null | "text" | ["section", …],
#                "model": null, "loras": null, "steps": null, "size": null},
#      "proxy": {…same…}}}}}
#
# null (or absent) means "use the built value". `loras` is a list of
# {"name": str, "strength": float}; an empty list means "no LoRA at all".
# `size` is "WxH": the pass renders the shot at that size instead of the
# shotlist's (a dialogue medium at 1344x768 in a 960x544 episode).
#
# The prompt is per pass because the built prompt is: a proxy that generates
# its audio has different audio sections from a final that clones voices. Each
# pass's `base_hash` records the build of the shot its override was written
# against. Seed and note are shared: both passes render the same seeds on
# purpose, so the proxy stays a preview of the final.
#
# A shot may also carry a `target` beside its per-target blocks
# ({"sh020": {"target": "ltx2", ...}}): its renders then use that video target
# (the shot's IR is recompiled for it at queue time), both passes. See
# shot_target / set_shot_target.

OVERRIDES_FILE = "overrides.json"
PASS_FIELDS = ("prompt", "model", "loras", "steps", "base_hash", "negative", "model_low",
               "size")
SHOT_FIELDS = ("seed", "note")


def load_overrides(root: str) -> dict:
    data = read_json_copy(os.path.join(root, OVERRIDES_FILE)) or {}
    data.setdefault("shots", {})
    return data


def save_overrides(root: str, data: dict) -> None:
    write_json(os.path.join(root, OVERRIDES_FILE), data)


def shot_override(data: dict, shot_id: str, pass_: str,
                  target: str = DEFAULT_TARGET) -> dict:
    """The effective override for one shot and pass: only the non-null fields."""
    block = data.get("shots", {}).get(shot_id, {}).get(target, {})
    out = {k: block[k] for k in SHOT_FIELDS if block.get(k) is not None}
    for k, v in (block.get(pass_) or {}).items():
        if k in PASS_FIELDS and v is not None:
            out[k] = v
    return out


def shot_target(data: dict, shot_id: str) -> str | None:
    """The video target overrides.json retargets a shot to (its shot-level
    `target`, shared by both passes), or None."""
    t = data.get("shots", {}).get(shot_id, {}).get("target")
    return t if isinstance(t, str) and t else None


def set_shot_target(data: dict, shot_id: str, target: str | None) -> dict:
    """Retarget a shot (None: back to the target the build compiled it for).
    It sits beside the per-target blocks: {"shots": {"sh020": {"target":
    "ltx2", "ltx2": {...}, "minimax_h3_ref2va": {...}}}}."""
    shots = data.setdefault("shots", {})
    if target:
        shots.setdefault(shot_id, {})["target"] = target
    elif shot_id in shots:
        shots[shot_id].pop("target", None)
        if not shots[shot_id]:
            del shots[shot_id]
    return data


def episode_target(data: dict) -> str | None:
    """The episode's video target set in the editor (overrides.json's
    top-level {"episode": {"target": "<id>"}}), or None. It is the default of
    every shot the script gives no target of its own (jobs.target_choice).
    An older file's "episode" is just the episode's name: no target."""
    ep = data.get("episode")
    t = ep.get("target") if isinstance(ep, dict) else None
    return t if isinstance(t, str) and t else None


def set_episode_target(data: dict, target: str | None, name: str = "") -> dict:
    """Set (or with None clear) the episode target. The "episode" key held
    the episode's name before; it is kept as "id" beside the target, and the
    plain name comes back when the target is cleared (and nothing else is
    set there)."""
    return set_episode_field(data, "target", target, name)


EPISODE_FIELDS = ("target", "refs_target", "keyframe_target", "edit_target", "turn_target",
                  "voice_target", "backend")


def shot_backend(data: dict, shot_id: str) -> str | None:
    """The backend overrides.json sends a shot to (its shot-level `backend`,
    beside `target`: {"shots": {"sh020": {"backend": "router"}}}), or None."""
    b = data.get("shots", {}).get(shot_id, {}).get("backend")
    return b if isinstance(b, str) and b else None


def set_shot_backend(data: dict, shot_id: str, backend: str | None) -> dict:
    """Send a shot to a backend (None: back to the episode's or series')."""
    shots = data.setdefault("shots", {})
    if backend:
        shots.setdefault(shot_id, {})["backend"] = backend
    elif shot_id in shots:
        shots[shot_id].pop("backend", None)
        if not shots[shot_id]:
            del shots[shot_id]
    return data


def episode_field(data: dict, key: str) -> str | None:
    """One of the editor's episode-level choices in overrides.json's
    "episode" object: `target` (the video target), `refs_target` /
    `keyframe_target` (the image targets of series refs and of keyframes),
    `edit_target` (the image target that edits a picture), `turn_target` (the one
    a character's view is turned on),
    `voice_target` (the audio target of voice refs).
    None when unset (or "episode" is only the episode's name)."""
    ep = data.get("episode")
    v = ep.get(key) if isinstance(ep, dict) else None
    return v if isinstance(v, str) and v else None


def set_episode_field(data: dict, key: str, value: str | None, name: str = "") -> dict:
    """Set (or with None clear) one episode-level choice (EPISODE_FIELDS),
    keeping the episode's name as "id"; with nothing left set, "episode" is
    the plain name again."""
    ep = data.get("episode")
    ident = (ep.get("id") if isinstance(ep, dict) else ep) or name or ""
    fields = {k: ep[k] for k in EPISODE_FIELDS
              if isinstance(ep, dict) and isinstance(ep.get(k), str) and ep[k]}
    if value:
        fields[key] = value
    else:
        fields.pop(key, None)
    if fields:
        data["episode"] = dict({"id": ident} if ident else {},
                               **{k: fields[k] for k in EPISODE_FIELDS if k in fields})
    elif ident:
        data["episode"] = ident
    else:
        data.pop("episode", None)
    return data


def set_override(data: dict, shot_id: str, pass_: str | None = None,
                 target: str = DEFAULT_TARGET, **fields) -> dict:
    """Set fields on one shot's override. Pass-level fields need `pass_`.

    A value of None clears that field; an override block left empty is removed.
    """
    shots = data.setdefault("shots", {})
    block = shots.setdefault(shot_id, {}).setdefault(target, {})
    for k, v in fields.items():
        if k in SHOT_FIELDS:
            dst = block
        elif k in PASS_FIELDS:
            if pass_ not in PASSES:
                raise ValueError(f"{k} is per pass: give pass_='final' or 'proxy'")
            dst = block.setdefault(pass_, {})
        else:
            raise ValueError(f"unknown override field {k!r}")
        if v is None:
            dst.pop(k, None)
        else:
            dst[k] = v
    for p in PASSES:
        # a base_hash alone describes nothing
        if p in block and set(block[p]) <= {"base_hash"}:
            del block[p]
    if not block:
        del shots[shot_id][target]
    if not shots[shot_id]:
        del shots[shot_id]
    return data


# ---------------------------------------------------------------------------
# cut.json
# ---------------------------------------------------------------------------
#
# {"episode": "ep01",
#  "final": [{"shot": "sh010", "take": 2},
#            {"shot": "sh020", "take": 3, "trim_in": 0, "trim_out": 0,
#             "locked": true, "note": ""},
#            {"shot": "sh030", "pass": "proxy", "take": 1}],
#  "proxy": []}
#
# An entry's `take` may be omitted or null: latest usable take. `pass` defaults
# to the list it is in; naming the other pass makes it a placeholder.
#
# An entry may also carry `audio` (Phase 9d): where the clip's sound comes
# from, absent or null meaning "this take's own" (peaks.clip_audio).
#
#   {"shot": "sh020", "take": 3,
#    "audio": {"source": "take", "shot": "sh020", "take": 1, "pass": "final",
#              "start": 0.0, "offset": 0.0, "gain": 1.0}}
#   {"shot": "sh030", "audio": {"source": "file", "path": "audio/line.wav"}}
#   {"shot": "sh040", "audio": {"source": "none"}}
#
# An entry may be `"out": true`: the shot is left out of the cut. It stays in
# the script and keeps its takes, its place and its pick, but assemble, Play
# all, the cut's upscales and Master skip it, and the timeline shows it as a
# stub (the editor's "Leave out of the cut", `seriesmith cut --out SH`; `--in SH`
# puts it back). Each pass's cut has its own.
#
# An entry may be `"flag": true`: a bookmark, "come back to this one" (to
# re-render it, or change its prompt). It changes nothing the cut plays or
# assembles; the timeline shows a badge (the editor's M key, `seriesmith cut --flag
# SH`; `--unflag SH`). A locked entry can be flagged. Each pass's cut has its
# own; resetting or copying the cut keeps a pass's flags as they are.
#
# An entry may say `"refine_faces": true` or `false`: the clip's own answer to
# the face pass (post.py `faces`, post.faces_of), set while watching the dailies,
# over the shot's own post.faces and the series' post.master.faces ("every
# shot"); absent, the clip follows those. Like a flag it changes nothing played;
# the timeline shows a badge (the editor's R key, `seriesmith cut --mark-faces SH`,
# `--unmark-faces SH`, `--clear-faces SH`), and the cut menu's Refine faces on
# marked clips posts the marked clips' takes, faces only. Kept as flags are.
#
# An entry may carry `color` (seriesmith/color.py): the clip's exposure,
# contrast, black point, saturation, warmth and tint, the ones that aren't 0. Assemble applies it;
# the take is untouched. A value out of range (a hand-edited file) is ignored.
#
#   {"shot": "sh040", "color": {"exposure": 0.3, "warmth": -0.2}}
#
# An entry may carry fades and a dissolve, in frames: `fade_in` from black at
# its head, `fade_out` to black at its tail (each its own: a scene can fade out
# and the next come in on a cut), and `dissolve`, how it comes in from the clip
# before it: the two overlap for that many frames (the cut is that much
# shorter). A join with a dissolve has no fades. Assemble makes them
# (check_join_frames says what's allowed; assemble whether they fit).
#
#   {"shot": "sh050", "dissolve": 12}, {"shot": "sh090", "fade_out": 24}
#
# `start` is seconds into the source, `offset` seconds the sound is shifted
# against the picture (positive = later), `gain` a linear multiplier. The
# audio is cut or padded with silence to the clip's length, so a clip's
# length never changes. See audio_spec (the shape), audio_source_file (which
# file it plays) and audio_label (the editor's badge).

CUT_FILE = "cut.json"
ENTRY_FIELDS = ("shot", "take", "pass", "trim_in", "trim_out", "locked", "note", "audio", "out",
                "flag", "refine_faces", "color", "fade_in", "fade_out", "dissolve")

JOIN_FIELDS = ("fade_in", "fade_out", "dissolve")
JOIN_MAX = 240                                    # frames: 10 s at 24 fps


def check_join_frames(key: str, raw) -> int:
    """A cut entry's fade_in / fade_out / dissolve: frames, 0 (or None) for
    none. ValueError says what's wrong."""
    if raw is None:
        return 0
    if isinstance(raw, bool) or not isinstance(raw, int) or not 0 <= raw <= JOIN_MAX:
        raise ValueError(f"{key} is a whole number of frames, 0 to {JOIN_MAX}, not {raw!r}")
    return raw

AUDIO_SOURCES = ("take", "file", "none")
AUDIO_FIELDS = ("source", "shot", "take", "pass", "path", "start", "offset", "gain")
GAIN_MAX = 4.0
# a sanity bound on `start` and |offset|, not a clamp to the clip: the editor
# keeps an offset inside the clip's own length, and a source that starts after
# the clip ends is simply silence
SECONDS_MAX = 86400.0


def _audio_num(v, what: str, lo: float | None = None, hi: float | None = None,
               default: float = 0.0) -> float:
    if v is None:
        return default
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError(f"audio {what} must be a number, not {v!r}")
    f = float(v)
    if f != f or f in (float("inf"), float("-inf")):
        raise ValueError(f"audio {what} must be a number, not {v!r}")
    if (lo is not None and f < lo) or (hi is not None and f > hi):
        span = f"{lo:g} or more" if hi is None else (
            f"between {lo:g} and {hi:g}" if lo is not None else f"{hi:g} or less")
        raise ValueError(f"audio {what} must be {span}, not {f:g}")
    return round(f, 6)


def audio_spec(raw, list_pass: str = PASSES[0]) -> dict | None:
    """A cut entry's `audio` in its stored form, or None for "its own sound".

    Checks the shape (nothing on disk): ValueError for an unknown key, an
    unknown source, a missing shot/take/path, a negative `start`, a `gain`
    outside 0..GAIN_MAX, and a `start` or `offset` past SECONDS_MAX (an
    offset may be negative: the sound is pulled earlier). Defaults are
    dropped, so what comes back is what cut.json holds. `list_pass` is the
    pass whose list the entry is in: the default of a take source's `pass`.
    """
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError("audio must be an object or null")
    unknown = set(raw) - set(AUDIO_FIELDS)
    if unknown:
        raise ValueError(f"unknown audio field(s) {', '.join(sorted(unknown))}: one of "
                         f"{', '.join(AUDIO_FIELDS)}")
    src = raw.get("source")
    if src not in AUDIO_SOURCES:
        raise ValueError(f"audio source must be one of {', '.join(AUDIO_SOURCES)}, "
                         f"not {src!r}")
    out: dict = {"source": src}
    if src == "none":
        for k in ("shot", "take", "pass", "path"):
            if raw.get(k) is not None:
                raise ValueError(f"silent audio (source \"none\") takes no {k}")
        return out
    if src == "take":
        shot = raw.get("shot")
        if not isinstance(shot, str) or not shot.strip():
            raise ValueError("audio from a take needs the shot it comes from")
        n = raw.get("take")
        if isinstance(n, bool) or not isinstance(n, int) or n < 1:
            raise ValueError(f"audio take must be a take number (1 or more), not {n!r}")
        p = raw.get("pass") or list_pass
        if p not in PASSES:
            raise ValueError(f"audio pass must be one of {', '.join(PASSES)}, "
                             f"not {raw.get('pass')!r}")
        if raw.get("path") is not None:
            raise ValueError("audio from a take takes no path")
        out.update({"shot": shot.strip(), "take": n, "pass": p})
    else:                                                  # file
        path = raw.get("path")
        if not isinstance(path, str) or not path.strip():
            raise ValueError("audio from a file needs its path, relative to the episode")
        for k in ("shot", "take", "pass"):
            if raw.get(k) is not None:
                raise ValueError(f"audio from a file takes no {k}")
        out["path"] = path.strip().replace("\\", "/")
    start = _audio_num(raw.get("start"), "start", lo=0.0, hi=SECONDS_MAX)
    offset = _audio_num(raw.get("offset"), "offset", lo=-SECONDS_MAX, hi=SECONDS_MAX)
    gain = _audio_num(raw.get("gain"), "gain", lo=0.0, hi=GAIN_MAX, default=1.0)
    if start:
        out["start"] = start
    if offset:
        out["offset"] = offset
    if gain != 1.0:
        out["gain"] = gain
    return out


def audio_source_file(root: str, spec: dict | None, list_pass: str = PASSES[0]) -> str | None:
    """The file a cut entry's audio source plays, absolute, or None: silence
    (`source: none`), no source at all, or a source that isn't there. A take's
    sound follows the peaks.clip_audio rule (its mp4, else its `_h3.wav`),
    from its pass's standard folder."""
    if not spec or spec.get("source") == "none":
        return None
    if spec.get("source") == "file":
        p = show_file(root, str(spec["path"]))
        return p if os.path.isfile(p) else None
    from seriesmith import peaks as PK           # imported on demand
    tp = take_paths(root, spec.get("pass") or list_pass, spec["shot"], spec["take"])
    return PK.clip_audio(tp.mp4, tp.h3_wav)


def audio_label(spec: dict | None, list_pass: str = PASSES[0]) -> str:
    """Short text for the editor's badge: "sh020 t01", "line_sh030.wav",
    "silent" (or "" for no source)."""
    if not spec:
        return ""
    if spec["source"] == "none":
        return "silent"
    if spec["source"] == "file":
        return os.path.basename(spec["path"]) or spec["path"]
    p = spec.get("pass") or list_pass
    return f"{spec['shot']} t{spec['take']:02d}" + ("" if p == list_pass else f" ({p})")


def load_cut(root: str) -> dict:
    data = read_json_copy(os.path.join(root, CUT_FILE)) or {}
    for p in PASSES:
        data.setdefault(p, [])
    return data


def save_cut(root: str, data: dict) -> None:
    write_json(os.path.join(root, CUT_FILE), data)


@dataclass
class CutEntry:
    shot: str
    pass_: str                      # the pass its take comes from
    take: int | None = None         # None: latest usable
    trim_in: int = 0                # frames
    trim_out: int = 0
    locked: bool = False
    note: str = ""
    audio: dict | None = None       # where the clip's sound comes from (audio_spec)
    out: bool = False               # left out of the cut (still in the script)
    flag: bool = False              # bookmarked: come back to it (changes nothing played)
    refine_faces: bool | None = None  # the clip's own face pass answer (None: the series'; changes nothing played)
    color: dict | None = None       # exposure, contrast, black, ... (seriesmith.color)
    fade_in: int = 0                # frames from black at its head
    fade_out: int = 0               # frames to black at its tail
    dissolve: int = 0               # frames it overlaps the clip before (a dissolve)
    in_cut_file: bool = True        # False: not listed, placed by script order
    orphan: bool = False            # listed, but no longer in the script
    placeholder: bool = False       # take comes from the other pass
    extra: dict = field(default_factory=dict)


def resolve_cut(data: dict, pass_: str, script_order: list[str]) -> list[CutEntry]:
    """The cut for one pass, reconciled with the script.

    Listed entries keep their order. A script shot that isn't listed is
    inserted right after the nearest earlier script shot that is present (or at
    the front). A listed shot that is no longer in the script stays where it is,
    flagged orphan; assemble skips orphans.
    """
    in_script = set(script_order)
    entries: list[CutEntry] = []
    seen: set[str] = set()
    for raw in data.get(pass_, []):
        sid = raw.get("shot")
        if not sid or sid in seen:
            continue
        seen.add(sid)
        src = raw.get("pass") or pass_
        try:
            audio = audio_spec(raw.get("audio"), pass_)
        except ValueError:
            audio = None                        # a hand-edited file: ignored, not kept
        try:
            color = COL.check(raw.get("color")) or None
        except ValueError:
            color = None                        # the same
        joins = {}
        for k in JOIN_FIELDS:
            try:
                joins[k] = check_join_frames(k, raw.get(k))
            except ValueError:
                joins[k] = 0                    # the same
        entries.append(CutEntry(
            shot=sid, pass_=src, take=raw.get("take"),
            trim_in=int(raw.get("trim_in") or 0), trim_out=int(raw.get("trim_out") or 0),
            locked=bool(raw.get("locked")), note=raw.get("note") or "", audio=audio,
            out=bool(raw.get("out")), flag=bool(raw.get("flag")),
            refine_faces=raw["refine_faces"] if isinstance(raw.get("refine_faces"), bool) else None,
            color=color,
            **joins,
            orphan=sid not in in_script, placeholder=src != pass_,
            extra={k: v for k, v in raw.items() if k not in ENTRY_FIELDS}))
    for i, sid in enumerate(script_order):
        if sid in seen:
            continue
        pos = 0
        for prev in reversed(script_order[:i]):
            idx = next((j for j, e in enumerate(entries) if e.shot == prev), None)
            if idx is not None:
                pos = idx + 1
                break
        entries.insert(pos, CutEntry(shot=sid, pass_=pass_, in_cut_file=False))
        seen.add(sid)
    return entries


def cut_entry_to_json(e: CutEntry, list_pass: str) -> dict:
    out: dict = {"shot": e.shot}
    if e.pass_ != list_pass:
        out["pass"] = e.pass_
    if e.take is not None:
        out["take"] = e.take
    if e.trim_in:
        out["trim_in"] = e.trim_in
    if e.trim_out:
        out["trim_out"] = e.trim_out
    if e.locked:
        out["locked"] = True
    if e.note:
        out["note"] = e.note
    if e.audio:
        out["audio"] = e.audio
    if e.out:
        out["out"] = True
    if e.flag:
        out["flag"] = True
    if e.refine_faces is not None:
        out["refine_faces"] = e.refine_faces
    if e.color:
        out["color"] = dict(e.color)
    for k in JOIN_FIELDS:
        if getattr(e, k):
            out[k] = getattr(e, k)
    out.update(e.extra)
    return out


def pick(data: dict, pass_: str, script_order: list[str], shot_id: str,
         take: int | None, from_pass: str | None = None) -> dict:
    """Choose the take a shot uses in a pass's cut (None: back to latest).

    Materialises the whole resolved order into the file the first time, so the
    list on disk always shows the full cut once anyone has picked anything.
    """
    entries = resolve_cut(data, pass_, script_order)
    for e in entries:
        if e.shot == shot_id:
            e.take = take
            e.pass_ = from_pass or pass_
            break
    else:
        raise KeyError(f"{shot_id} is not in the script or the cut")
    data[pass_] = [cut_entry_to_json(e, pass_) for e in entries]
    return data
