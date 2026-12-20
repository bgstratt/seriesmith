"""
hold — what the `hold` target renders: a shot's first keyframe held still for
its length (targets/video/hold/target.json). A card ("Two hours later"), a
title, a still, or a freeze frame (`continuous: first`, or a take's frame as
its first keyframe). No ComfyUI and no model: ffmpeg on this machine, on the
queue's local lane (runner.enqueue_hold), in a moment.

    encode(picture, dst, frames, fps, size, audio=None)
    render(job, take, report) -> "ok"            the take's mp4, thumbnail, strip, record

The picture is scaled to fit the pass's size and letterboxed in black,
BT.709, at the cut's frame rate, x264 CRF 12 (master quality, as an import).
Silent, unless the shot dubs a track (its sound set to dub): that track is
laid under it as it is, from the cut, cut or padded to the shot's length (a
voice made for it, a dub track or its lines' takes, too: docs/HOLD_VOICES.md).
Where it sits is the cut's to adjust (the clip's audio: offset, start, gain).

The shot's `camera:` line can move it (move_of): "push in" or "zoom in" closes in on the
picture's centre across the hold, "pull out" or "zoom out" opens from it, "slow" and
"fast" saying how far (a frozen frame held dead still reads as a player buffering). Any
other camera line holds it still. The picture is enlarged before it moves, so a slow move
doesn't step a pixel at a time.

ffmpeg through seriesmith.ff.
"""
from __future__ import annotations

import json
import os
import re

from seriesmith import proc as PROC
from seriesmith import ff as FF
from seriesmith import finish as F
from seriesmith import takes as T
from seriesmith.core import fileio
from seriesmith.core.paths import show_file

TIMEOUT = 3600


class HoldError(RuntimeError):
    """A picture that couldn't be held (said as the take's error)."""


def is_hold(target) -> bool:
    """Whether `target` is rendered here, by hold (its target.json's
    `local_render`), not on a backend."""
    return (getattr(target, "spec", None) or {}).get("local_render") == "hold"


# how far a move goes across the hold (the picture's size at its end, against its start)
MOVES = {"slow": 1.08, "": 1.15, "fast": 1.3}
# the picture enlarged this much before it moves: zoompan places it to the whole pixel
FINE = 4
_IN = re.compile(r"\b(push(?:es|ing)?[\s-]*in|zoom(?:s|ing)?[\s-]*in|dolly[\s-]*in|creep(?:s|ing)?[\s-]*in)\b", re.I)
_OUT = re.compile(r"\b(pull(?:s|ing)?[\s-]*(?:out|back)|zoom(?:s|ing)?[\s-]*out|dolly[\s-]*out)\b", re.I)


def move_of(camera: str) -> tuple[float, float] | None:
    """(its size at the first frame, at the last) for a held picture's `camera:` line, or
    None to hold it still: in closes in on the centre, out opens from it; "slow" or "fast"
    in the line says how far."""
    text = camera or ""
    way = "in" if _IN.search(text) else "out" if _OUT.search(text) else None
    if not way:
        return None
    pace = "slow" if re.search(r"\bslow(ly)?\b|\bgentl[ey]\b|\bsubtle\b", text, re.I) else \
        "fast" if re.search(r"\bfast\b|\bquick(ly)?\b|\bsnap\b|\bcrash\b", text, re.I) else ""
    end = MOVES[pace]
    return (1.0, end) if way == "in" else (end, 1.0)


def camera_of(root: str, shot: str) -> str:
    """The shot's script `camera:` line, from the story IR (shotlist/shots.json): "" for none."""
    try:
        with open(os.path.join(root, "shotlist", "shots.json"), encoding="utf-8") as fh:
            story = json.load(fh)
    except (OSError, ValueError):
        return ""
    for sq in story.get("sequences") or []:
        for sh in sq.get("shots") or []:
            if isinstance(sh, dict) and sh.get("id") == shot:
                return str(sh.get("camera") or "")
    return ""


def picture_filter(w: int, h: int, frames: int, fps: float, move: tuple[float, float] | None) -> str:
    """The filter that makes the held picture: scaled to fit `w`x`h` and letterboxed, then,
    with a move, enlarged FINE times and zoomed from its first size to its last about the
    centre, a size a frame, back at `w`x`h`."""
    fit = (f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
           f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:black,setsar=1")
    if move:
        z0, z1 = move
        step = (z1 - z0) / max(1, frames - 1)
        fit += (f",scale={w * FINE}:{h * FINE}:flags=lanczos,"
                f"zoompan=z='{z0:g}+{step:.8f}*on':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2'"
                f":d=1:s={w}x{h}:fps={fps:g},setsar=1")
    return fit + ",scale=out_color_matrix=bt709:out_range=tv"


def encode(picture: str, dst: str, frames: int, fps: float, size: tuple[int, int],
           audio: str | None = None, move: tuple[float, float] | None = None) -> None:
    """`picture` held for `frames` frames at `fps` as an H.264 mp4 of `size`
    (scaled to fit, letterboxed in black), still or, with `move` (move_of), closing in
    or opening out. `audio`, a sound file, is laid under it (AAC, cut or padded to the
    picture); else no sound."""
    w, h = (int(v) - int(v) % 2 for v in size)
    if frames < 1 or w < 2 or h < 2 or fps <= 0:
        raise HoldError(f"can't hold a picture for {frames} frames at {fps:g} fps, {w}x{h}")
    tmp = fileio.temp_beside(dst, ".mp4")
    cmd = [*FF.tool("ffmpeg"), "-y", "-v", "error", "-loop", "1", "-framerate", f"{fps:g}",
           "-i", picture]
    if audio:
        cmd += ["-i", audio]
    cmd += ["-frames:v", str(frames),
            "-vf", picture_filter(w, h, frames, fps, move),
            "-c:v", "libx264", "-preset", "slow", "-crf", "12", "-pix_fmt", "yuv420p",
            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
            "-r", f"{fps:g}"]
    if audio:
        cmd += ["-map", "0:v:0", "-map", "1:a:0", "-af", "apad", "-t", f"{frames / fps:.6f}",
                "-c:a", "aac", "-b:a", "192k"]
    else:
        cmd += ["-an"]
    cmd += ["-movflags", "+faststart", tmp]
    try:
        PROC.run(cmd, check=True, capture_output=True, timeout=TIMEOUT)
    except PROC.CalledProcessError as e:
        _drop(tmp)
        raise HoldError("ffmpeg couldn't hold it: "
                        + (e.stderr or b"").decode("utf-8", "replace")[-300:]) from None
    except BaseException:
        _drop(tmp)
        raise
    fileio.replace(tmp, dst)


def _drop(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def picture_of(job) -> str:
    """The picture a held shot holds: its first keyframe, on disk now (a
    continuity frame is cut into place when the job starts). HoldError when
    there's none."""
    rel = ((job.recompiled or job.shot).get("keyframes") or {}).get("first")
    if not rel:
        raise HoldError(f"{job.id} has no first keyframe to hold")
    path = show_file(job.root, rel)
    if not os.path.isfile(path):
        raise HoldError(f"{job.id}'s first keyframe isn't there: {rel}")
    return path


def dub_audio(job) -> str | None:
    """A dub shot's sound to lay under the picture, as H3's and LTX's dubs
    hold it (held_audio.stage_dub): the recording's window of the shot, or
    the file it dubs. None for a shot that isn't a dub, or whose recording
    isn't there (the take says so)."""
    from seriesmith import audiocut as AC
    from seriesmith.targets import held_audio as HA
    entry = job.recompiled or job.shot
    if entry.get("audio_policy") not in HA.DUB:
        return None
    (slot,) = HA.recording_slot(job.doc, entry)
    track = slot["path"] and show_file(job.root, slot["path"])
    if not track or not os.path.isfile(track):
        job.notes.append(f"dub without its recording ({slot['path'] or 'audio.track unset'}): "
                         "held silent")
        return None
    if "audio_in" in entry and not entry.get("audio_file"):
        return AC.window(track, float(entry["audio_in"]), float(entry["audio_out"]))
    return track


def render(job, take: T.Take, report, audio: str | None = None) -> str:
    """Hold `job`'s first keyframe into `take` (its mp4, thumbnail and strip;
    its record finished ok). `audio`: a track to lay under it (a dub), as it is,
    from the cut; one longer than the hold is cut at its end, and the take says so."""
    picture = picture_of(job)
    frames = int(job.frames)
    notes: list[str] = []
    if audio:
        from seriesmith import peaks as PK
        over = (PK.media_info(audio).get("duration") or 0.0) - frames / job.fps
        if over > 0.02 and getattr(job, "sound", None):
            notes.append(f"its dub runs {over:.2f} s past the hold's end, and is cut there")
    move = move_of(camera_of(job.root, job.id))
    if move:
        notes.append(f"{'pushes in' if move[1] > move[0] else 'pulls out'} "
                     f"{max(move) / min(move):.2f}x across the hold")
    report(line=f"holding {os.path.relpath(picture, job.root)} for {frames} frames "
                f"at {job.fps:g} fps, {job.width}x{job.height}"
                + (", its dub under it" if audio else "")
                + (", moving" if move else ""))
    encode(picture, take.paths.mp4, frames, job.fps, (job.width, job.height), audio, move)
    for n in notes:
        report(line=n)
    info = F.probe(take.paths.mp4)
    thumb, strip = None, None
    try:
        F.thumb(take.paths.mp4, take.paths.thumb, info["frames"])
        thumb = os.path.basename(take.paths.thumb)
        F.strip(take.paths.mp4, take.paths.strip, info["frames"])
        strip = os.path.basename(take.paths.strip)
    except F.FinishError as e:
        notes.append(f"thumbnails failed: {e}")
    take.sidecar = T.update_sidecar(
        take.paths.sidecar, status="ok", finished=T.now(), frames=info["frames"],
        fps=info["fps"], width=info["width"], height=info["height"],
        mp4=os.path.basename(take.paths.mp4), thumb=thumb, strip=strip,
        save_notes="; ".join([f"{take.paths.stem}: held {frames} frames", *notes]))
    return "ok"
