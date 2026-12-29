#!/usr/bin/env python3
"""
assemble.py — stitch the rendered shots into one cut.

Reads a shotlist and the episode's cut.json, picks a take for each shot and
concatenates them in cut order.

    python3 assemble.py -o .                              # the final cut
    python3 assemble.py -o . --shotlist shotlist/shotlist_proxy.json
    python3 assemble.py -o . --partial                    # assemble what exists
    python3 assemble.py -o . --check                      # report, write nothing

The pass comes from the shotlist's name (`_proxy` in it means proxy, anything
else final); `--pass` overrides it. Takes are read from the pass's folder
(renders/ or renders_proxy/, or `--subfolder`).

cut.json (next to shotlist/) holds one ordered list per pass:

    {"final": [{"shot": "sh010", "take": 2},
               {"shot": "sh030"},
               {"shot": "sh020", "trim_in": 4, "trim_out": 2},
               {"shot": "sh040", "pass": "proxy", "take": 1}],
     "proxy": []}

- Order is the list's order. A script shot the list doesn't name goes after
  its script predecessor; with no cut.json at all that is plain script order.
- `take: N` uses exactly take N; if that take is queued, failed or has no mp4
  the shot counts as missing. No take means the latest usable take: sidecar
  status `ok` and the mp4 is there (takes from before sidecars count as ok).
  `--take N` forces N for every shot and beats the cut.
- An entry whose shot is no longer in the script is an orphan: skipped, noted.
- An entry marked `out` (left out of the cut) is skipped, noted.
- `pass` naming the other pass makes a placeholder, e.g. a proxy take standing
  in for a final that isn't rendered yet. It is scaled to this cut's size.
- `color` (seriesmith/color.py: exposure, contrast, black, saturation, warmth, tint) is applied to
  the clip as it's re-encoded; `--no-color` leaves every clip as shot.
- `fade_in` / `fade_out` (frames) fade a clip from / to black at its head / tail, each its
  own; `dissolve` (frames) overlaps a clip with the one before it (xfade, acrossfade; the cut
  is that much shorter), and a join with one has no fades. One that doesn't fit (after the
  trims, beside the others) is left out, said so; `--no-transitions` leaves them all out. A
  cut with any is re-encoded whole.
- `trim_in`/`trim_out` drop frames from the head/tail, after the dialogue-window
  trim below.
- `audio` lays another take's sound, a file's, or silence under the clip
  (Phase 9d; see takes). It is cut or padded to the clip, so the clip's
  length never changes. `--audio master` overrides it (and says so);
  `--audio none` silences it; `--audio auto`/`mp4`/`h3` apply to the clips
  that have no source of their own.

Shots timed against recorded dialogue (`audio_in`/`audio_out` in the
shotlist, written by align) are trimmed to their exact window, because H3
renders them rounded up to its frame grid. The trimmed cut lines up with the
recording end to end; `--audio master` lays the recording under it to check
sync. A trimmed clip is re-encoded (x264, CRF 16; CRF 12 at --quality
master), and so are cut.json trims, placeholders and clips at another rate or
size. The other clips are copied as they are when they are all encoded alike
and a re-encoded clip comes out with their H.264 headers (a master's upscales
do); otherwise every clip is re-encoded, so the concat demuxer sees one set of
stream parameters (`--reencode-all` asks for that).

This is a review cut, not a conform. It exists so you can watch the episode as
one file the moment enough shots exist — the real edit happens in an NLE against
the dialogue track, where you can trim the grid padding and slip cuts.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import wave

# Sibling modules: ComfyUI's embedded Python (a ._pth install) doesn't put a
# script's own folder on sys.path, so do it here.
from seriesmith import proc as PROC
from seriesmith import checks as CK  # noqa: E402
from seriesmith import color as COL  # noqa: E402
from seriesmith import jobs as J  # noqa: E402
from seriesmith import mix as MX  # noqa: E402
from seriesmith import peaks as PK  # noqa: E402
from seriesmith import takes as T  # noqa: E402
from seriesmith import takeimport as TI  # noqa: E402
from seriesmith import ff as FF  # noqa: E402
from seriesmith.core import paths as P  # noqa: E402

NOT_RENDERED = "not rendered"
# --progress: one line per step for whoever runs this (master, through
# edit.run_tool): `##assemble {"stage", "done", "total", "text"}`. Stages:
# probe (reading each clip), clips (writing each), join, prores, verify.
PROGRESS = "##assemble "


def run(cmd: list[str], timeout: int = 900) -> PROC.CompletedProcess:
    return PROC.run(cmd, capture_output=True, timeout=timeout)


def say(on: bool, stage: str, done: int | None = None, total: int | None = None,
        text: str = "") -> None:
    """A progress line, when --progress asked for them."""
    if on:
        print(PROGRESS + json.dumps({"stage": stage, "done": done, "total": total,
                                     "text": text}), flush=True)


def have(tool: str) -> bool:
    return FF.have(tool)


SIG_KEYS = ("codec_name", "profile", "level", "pix_fmt", "width", "height",
            "r_frame_rate", "time_base", "sample_aspect_ratio")

# Everything assemble reads of a file, asked of ffprobe in one run per file
# (it was one run per field: 34 for a 5-shot cut, a third of its time), kept
# while the file's size and mtime hold: a file this run writes again has a new
# mtime, and ffmpeg can't rewrite one at the same size within a clock tick.
PROBE_ENTRIES = ("stream=" + ",".join(dict.fromkeys(
    ("codec_type", "nb_frames", "color_space", "start_time", "duration", "sample_rate",
     "channels", "extradata") + SIG_KEYS)) + ":format=start_time")
_PROBES: dict = {}
_PROBES_MAX = 512


def probe(path: str) -> dict:
    """ffprobe's streams and format start of `path` ({"streams": [...],
    "format": {...}}), or {} when it can't be read (that isn't kept)."""
    try:
        st = os.stat(path)
    except OSError:
        return {}
    key = (os.path.normcase(os.path.abspath(path)), st.st_size, st.st_mtime_ns)
    if key in _PROBES:
        return _PROBES[key]
    try:
        d = FF.probe_json(path, "-show_data", "-show_entries", PROBE_ENTRIES)
    except FF.FFError:
        return {}
    if not d.get("streams"):
        return {}
    if len(_PROBES) >= _PROBES_MAX:
        _PROBES.clear()
    _PROBES[key] = d
    return d


def _stream(path: str, kind: str) -> dict:
    """The first stream of `kind` ("video", "audio") in probe(path), or {}."""
    return next((s for s in probe(path).get("streams") or [] if s.get("codec_type") == kind), {})


def frame_count(path: str) -> int:
    """The clip's video frames. An mp4 header records its sample count, which is
    read without decoding anything; `-count_frames` decodes the whole stream
    (minutes on a master) and is only the fallback, for a file whose header
    has no count."""
    try:
        n = int(_stream(path, "video").get("nb_frames"))
        if n > 0:
            return n
    except (TypeError, ValueError):
        pass
    r = run([*FF.tool("ffprobe"), "-v", "error", "-select_streams", "v:0", "-count_frames",
             "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", path],
            timeout=300)
    try:
        return int(r.stdout.decode().strip())
    except (ValueError, AttributeError):
        return -1


def frame_rate(path: str) -> float | None:
    """The clip's frame rate (ffprobe's r_frame_rate), or None."""
    try:
        num, _, den = str(_stream(path, "video").get("r_frame_rate") or "").partition("/")
        v = float(num) / float(den or 1)
        return v if v > 0 else None
    except (ValueError, ZeroDivisionError, AttributeError):
        return None


def episode_fps(root: str, doc: dict) -> float:
    """The cut's frame rate: the series config's `series.fps` (the episode's
    folder, then its parent, as edit finds it), else the shotlist's, else 24.
    Every clip is converted to it."""
    p = P.series_config_path(root)
    if p:
        try:
            with open(p, encoding="utf-8") as fh:
                v = (json.load(fh).get("series") or {}).get("fps")
            if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0:
                return float(v)
        except (OSError, ValueError, AttributeError):
            pass
    v = doc.get("defaults", {}).get("fps")
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 else 24.0


def stream_sig(path: str) -> tuple[tuple | None, tuple[int, int] | None, float]:
    """(the first video stream's parameters and H.264 headers, the first audio
    stream's (sample rate, channels), how many seconds the sound runs past the
    picture), the first two None when absent. Clips the concat demuxer copies
    side by side must agree on the first: an MP4 track keeps one set of headers
    for every clip in it. The third must be nothing: the demuxer starts the next
    clip where the longer stream ends, so sound that overruns leaves a hole in
    the picture's timing (sh1360's upscale, 2026-10-04: 22 ms)."""
    video = audio = None
    vdur = adur = None
    for f in probe(path).get("streams") or []:
        if f.get("codec_type") == "video" and video is None:
            video = tuple(None if f.get(k) is None else str(f[k]) for k in SIG_KEYS) \
                + (str(f.get("extradata") or "").strip(),)
            vdur = _float(f.get("duration"))
        elif f.get("codec_type") == "audio" and audio is None:
            try:
                audio = (int(f["sample_rate"]), int(f["channels"]))
            except (KeyError, ValueError):
                pass
            adur = _float(f.get("duration"))
    over = adur - vdur if vdur is not None and adur is not None else 0.0
    return video, audio, over


def _float(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


# sound running past the picture by more than this is cut to it (an AAC
# frame's rounding is a third of a millisecond)
OVERRUN_S = 0.001


def video_duration(path: str) -> float | None:
    """The first video stream's duration from the file's header."""
    return _float(_stream(path, "video").get("duration"))


def standard_sig(p: dict, fps: float, quality: str) -> tuple | None:
    """The video signature conform gives a clip of this cut: a few frames of
    `p` (a clip at the cut's size and rate) written the way every re-encoded
    clip is. None if that can't be made."""
    with tempfile.TemporaryDirectory(prefix="h3std_") as d:
        trial = os.path.join(d, "standard.mp4")
        try:
            conform(p["path"], trial, None, fps, max(1, min(12, p["used"])), quality=quality)
        except RuntimeError:
            return None
        return stream_sig(trial)[0]


JOIN_FRAMES = 6


def picture_offset(path: str) -> float:
    """Where the picture starts, counted as ffmpeg's input `-ss` counts: from
    the file's start, which is its earliest stream's. A concat's picture starts
    a little after its sound (the B-frame delay), and a file of picture alone
    starts with it: seeking by the picture's own start time, or by none, lands a
    frame off in one case or the other."""
    v = _stream(path, "video")
    if not v:
        return 0.0
    try:
        return (float(v.get("start_time") or 0)
                - float(probe(path).get("format", {}).get("start_time") or 0))
    except (TypeError, ValueError):
        return 0.0


def frame_md5s(path: str, first: int, count: int, fps: float) -> list[str]:
    """framemd5 of `count` decoded frames from frame `first` on, or [] when they
    don't decode cleanly."""
    try:
        return FF.frame_md5s(path, picture_offset(path) + (first - 0.5) / fps, count)
    except FF.FFError:
        return []


def joins_ok(out: str, clips: list[tuple[str, int]], around: set[int],
             fps: float) -> str | None:
    """None when the frames either side of each join next to a clip in `around`
    (indexes into `clips`, (path, frames) as concatenated) decode in `out` to the
    frames that went in; else which join doesn't."""
    starts, at = [], 0
    for _, n in clips:
        starts.append(at)
        at += n
    joins = sorted({j for i in around for j in (i, i + 1) if 0 < j < len(clips)})
    for j in joins:
        (a, na), (b, nb) = clips[j - 1], clips[j]
        k = min(JOIN_FRAMES, na, nb)
        expect = frame_md5s(a, na - k, k, fps) + frame_md5s(b, 0, k, fps)
        seen = frame_md5s(out, starts[j] - k, 2 * k, fps)
        if len(expect) != 2 * k or seen != expect:
            return f"the join at frame {starts[j]} doesn't decode to the frames that went in"
    return None


def timing_gap(out: str, frames: int, fps: float) -> str | None:
    """None when the joined picture lasts exactly its frames (within half a
    frame); else how much longer it runs: a hole in its timing, every frame after
    it late (a clip's sound overran its picture)."""
    d = video_duration(out)
    if d is None or abs(d - frames / fps) <= 0.5 / fps:
        return None
    return (f"the picture runs {d - frames / fps:+.3f}s from its {frames} frames: "
            f"a gap in its timing")


def video_size(path: str) -> tuple[int, int] | None:
    v = _stream(path, "video")
    try:
        return int(v["width"]), int(v["height"])
    except (KeyError, TypeError, ValueError):
        return None


def audio_format(path: str) -> tuple[int, int] | None:
    """(sample rate, channels) of a file's first audio stream, or None."""
    a = _stream(path, "audio")
    try:
        rate, ch = int(a["sample_rate"]), int(a["channels"])
        return (rate, ch) if rate > 0 and ch > 0 else None
    except (KeyError, TypeError, ValueError):
        return None


def silence_wav(path: str, seconds: float, rate: int, channels: int) -> None:
    """A PCM wav of exactly `seconds` of silence, in the cut's own sample rate
    and channel layout, so the clips the concat demuxer copies and the ones it
    doesn't still carry the same audio parameters."""
    with wave.open(path, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\0" * (max(0, round(seconds * rate)) * 2 * channels))


def clip_track(src: str | None, dst: str, spec: dict, seconds: float,
               rate: int, channels: int) -> None:
    """Write one clip's audio source (cut.json's `audio`) as a wav of exactly
    `seconds`: the source from `start`, shifted by `offset` (negative shifts
    it earlier, which eats into the source), at `gain`, then cut or padded
    with silence. The clip's length never changes, whatever the source does.
    `src` None (silence, or a source that isn't there) writes silence."""
    if not src:
        silence_wav(dst, seconds, rate, channels)
        return
    offset = float(spec.get("offset") or 0.0)
    start = float(spec.get("start") or 0.0) + max(0.0, -offset)
    gain = float(spec.get("gain", 1.0))
    af = []
    if start > 0:
        af += [f"atrim=start={start:.6f}", "asetpts=PTS-STARTPTS"]
    if abs(gain - 1.0) > 1e-9:
        af.append(f"volume={gain:g}")
    if offset > 0:
        af.append(f"adelay={round(offset * 1000)}:all=1")
    # apad is bounded by -t, never by -shortest (see normalise)
    af.append("apad")
    r = run([*FF.tool("ffmpeg"), "-y", "-v", "error", "-i", src, "-vn", "-map", "0:a:0",
             "-af", ",".join(af), "-t", f"{seconds:.6f}",
             "-ar", str(rate), "-ac", str(channels), "-c:a", "pcm_s16le", dst])
    if r.returncode != 0:
        raise RuntimeError(f"audio source {os.path.basename(src)} could not be read: "
                           f"{r.stderr.decode('utf-8', 'replace')[-300:]}")


def rejoin_sound(out: str, clips: list[tuple[str, int]], fps: float, tmp: str) -> str | None:
    """The joined cut's sound made again from its clips, each decoded alone and cut or padded
    to exactly its frames, then laid under the cut's picture (copied). The concat demuxer
    copies each clip's AAC with its encoder priming, which nothing then skips: every join
    put the sound a few dozen milliseconds later, a second over 20 clips (DeanStories ep16,
    2026-11-10: sh186's line over sh183). None when done, else why it wasn't (the cut keeps
    its joined sound)."""
    if not clips or audio_format(out) is None:
        return None
    rate, ch = audio_format(out)
    parts = []
    for k, (path, frames) in enumerate(clips):
        wav = os.path.join(tmp, f"rejoin_{k:04d}.wav")
        secs = frames / fps
        if audio_format(path) is None:
            silence_wav(wav, secs, rate, ch)
        else:
            r = run([*FF.tool("ffmpeg"), "-y", "-v", "error", "-i", path, "-vn", "-map", "0:a:0",
                     "-af", f"atrim=end={secs:.6f},apad", "-t", f"{secs:.6f}",
                     "-ar", str(rate), "-ac", str(ch), "-c:a", "pcm_s16le", wav])
            if r.returncode != 0:
                return f"{os.path.basename(path)}'s sound: {r.stderr.decode('utf-8', 'replace')[-200:]}"
        parts.append(wav)
    joined = os.path.join(tmp, "rejoin.wav")
    listing = os.path.join(tmp, "rejoin.txt")
    with open(listing, "w", encoding="utf-8") as fh:
        fh.writelines(FF.concat_line(p) for p in parts)
    r = run([*FF.tool("ffmpeg"), "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", listing,
             "-c:a", "pcm_s16le", joined])
    if r.returncode != 0:
        return "joining the clips' sound: " + r.stderr.decode("utf-8", "replace")[-200:]
    total = sum(f for _, f in clips) / fps
    tmp_out = os.path.join(tmp, "rejoined.mp4")
    r = run([*FF.tool("ffmpeg"), "-y", "-v", "error", "-i", out, "-i", joined,
             "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
             "-t", f"{total:.6f}", tmp_out], timeout=1800)
    if r.returncode != 0:
        return "laying it under the picture: " + r.stderr.decode("utf-8", "replace")[-200:]
    shutil.move(tmp_out, out)
    return None


def normalise(src: str, dst: str, audio_wav: str | None, fps: float,
              frames: int = 0, layout: tuple[int, int] | None = None) -> None:
    """Give every clip an audio track so the concat demuxer can copy streams.

    The concat demuxer refuses a mixed set where some inputs have audio and
    some do not — and `dub` shots (and clone takes saved before 2026-10-03)
    write a deliberately mute mp4, so a real episode is always mixed. Muxing
    in the shot's own `_h3.wav`, or silence, makes the set uniform without
    re-encoding the video.

    `layout` is (sample rate, channels) of the clips that keep their own sound
    and are copied whole: the made-up track is written to match, so the set
    the concat demuxer sees is uniform. None (nothing is copied) keeps
    ffmpeg's own choice, which is then the same for every clip anyway.

    The silence is bounded with `-t`. `anullsrc` is an infinite source and
    ffmpeg has no reason to stop reading it, so without a duration this hangs
    forever instead of writing a file. `-shortest` would also stop it, but that
    is the flag that silently drops the last video frame when H3's audio runs a
    few milliseconds short, so it is not welcome anywhere in this pipeline.
    """
    rate, ch = layout or (44100, 1)
    cmd = [*FF.tool("ffmpeg"), "-y", "-v", "error", "-i", src]
    if audio_wav and os.path.isfile(audio_wav):
        cmd += ["-i", audio_wav]
    else:
        if frames <= 0:
            frames = frame_count(src)
        cmd += ["-f", "lavfi", "-t", f"{max(1, frames) / fps:.6f}",
                "-i", f"anullsrc=channel_layout={'stereo' if ch == 2 else 'mono'}"
                      f":sample_rate={rate}"]
    cmd += ["-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k"]
    if frames > 0:
        # never past the picture: the next clip would start late (stream_sig)
        cmd += ["-af", f"atrim=end={frames / fps:.6f}"]
    if layout:
        cmd += ["-ar", str(rate), "-ac", str(ch)]
    cmd += ["-fps_mode", "passthrough", dst]
    r = run(cmd)
    if r.returncode != 0:
        raise RuntimeError(f"normalise failed for {os.path.basename(src)}: "
                           f"{r.stderr.decode('utf-8', 'replace')[-300:]}")


# Every re-encoded clip comes out BT.709, tagged so (all four colour fields),
# which is what YouTube, browsers and HD players assume. Takes and upscales
# saved before 2026-10-05 are BT.601 and untagged (ffmpeg's default RGB
# conversion), and are converted here; a clip tagged BT.709 (a take saved
# since, a ComfyUI SaveVideo clip) is only retagged. The tags also go into
# the H.264 headers, so an untagged clip never matches the standard and is
# never copied unconverted beside converted ones.
BT709_TAGS = "setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709"
BT601_TO_709 = "scale=in_color_matrix=bt601:out_color_matrix=bt709:in_range=tv:out_range=tv"


def color_matrix(path: str) -> str:
    """The first video stream's colour matrix tag ("bt709", "unknown", ...)."""
    return str(_stream(path, "video").get("color_space") or "unknown")


def to_bt709(matrix: str) -> list[str]:
    """The filters that make a clip with colour matrix `matrix` BT.709: an
    untagged or BT.601 clip is converted, a BT.709 one only tagged."""
    conv = [] if matrix == "bt709" else [BT601_TO_709]
    return conv + ["format=yuv420p", BT709_TAGS]


# how a re-encoded clip is written: review, or master (Phase 13e3: for delivery)
QUALITY_ARGS = {"review": ["-crf", "16", "-preset", "medium"],
                "master": ["-crf", "12", "-preset", "slow", "-profile:v", "high"]}


def prores_from(src: str, mov: str) -> str | None:
    """A ProRes 422 HQ .mov of `src` (24-bit PCM sound). None, or why it failed."""
    p = run([*FF.tool("ffmpeg"), "-y", "-v", "error", "-i", src, "-map", "0:v:0", "-map", "0:a?",
             "-c:v", "prores_ks", "-profile:v", "3", "-vendor", "apl0",
             "-pix_fmt", "yuv422p10le", "-c:a", "pcm_s24le", mov], timeout=3600)
    return None if p.returncode == 0 else p.stderr.decode("utf-8", "replace")[-300:]


def conform(src: str, dst: str, audio: str | None, fps: float, frames: int,
            start: int = 0, size: tuple[int, int] | None = None,
            src_fps: float | None = None, ready: bool = False,
            quality: str = "review", layout: tuple[int, int] | None = None,
            color: dict | None = None, fade_in: int = 0, fade_out: int = 0) -> None:
    """Re-encode one clip to exactly `frames` frames with a matching audio track.

    `audio` is the clip itself (use its own sound), a wav path, or None for
    silence. Every clip in a trimmed cut goes through here so the concat
    demuxer sees identical stream parameters.

    `start` drops that many leading frames (a cut entry's `trim_in`); the
    clip's own sound or wav is cut by the same amount so it stays in sync.
    `size` scales the picture to (width, height), letterboxing if the aspect
    differs: a placeholder from the other pass has the other pass's size, and
    the concat demuxer needs one size for the whole cut. `-frames:v` and the
    bounded, padded audio keep the exact-frame-count guarantee either way.

    `ready` says `audio` is already the finished clip's sound — a cut entry's
    audio source (clip_track), cut and padded to exactly this many frames —
    so the head trim must not cut it again. It lines up with the picture the
    same way whatever the clip is, because both are counted in the cut's
    frames: a placeholder and a clip converted from another rate included.

    `src_fps`, when it isn't `fps` (a Wan 14B take is 16 fps in a 24 fps cut),
    converts the clip first with ffmpeg's `fps` filter: frames are repeated
    or dropped on the clip's own clock, so nothing speeds up or slows down;
    the last frame is held if the conversion comes up a frame short. `start`
    and `frames` then count frames at `fps`.

    `layout` (sample rate, channels) writes the sound to match clips that are
    copied beside this one (see `selective`); None is 44.1 kHz stereo.

    `color` (a cut entry's: seriesmith.color) is applied to the picture once
    it's in BT.709 (COL.filters).

    `fade_in` / `fade_out`: frames at the head / tail faded from / to black,
    the sound with them (a cut entry's fade_in / fade_out).
    """
    rate, ch = layout or (44100, 2)
    dur = f"{frames / fps:.6f}"
    cmd = [*FF.tool("ffmpeg"), "-y", "-v", "error", "-i", src]
    silent = False
    if audio == src:
        amap = "0:a:0"
    elif audio and os.path.isfile(audio):
        cmd += ["-i", audio]
        amap = "1:a:0"
    else:
        cmd += ["-f", "lavfi", "-t", dur, "-i", "anullsrc=channel_layout=mono:sample_rate=44100"]
        amap = "1:a:0"
        silent = True
    vf: list[str] = []
    if src_fps and abs(src_fps - fps) > 1e-3:
        vf += [f"fps={fps:g}", "tpad=stop_mode=clone:stop_duration=1"]
    af = ["apad"]
    if start > 0:
        # Frame-exact head trim: `trim` counts decoded frames (seeking with -ss
        # lands on timestamps, not frames), and `setpts` restarts the clock at
        # zero so the concat sees a clip that begins at 0. The sound is cut by
        # the same duration.
        vf += [f"trim=start_frame={start}:end_frame={start + frames}",
               "setpts=PTS-STARTPTS"]
        if not silent and not ready:
            af = [f"atrim=start={start / fps:.6f}", "asetpts=PTS-STARTPTS", "apad"]
    if size:
        w, h = size
        vf += [f"scale={w}:{h}:force_original_aspect_ratio=decrease",
               f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2"]
    # every clip written alike: BT.709 (to_bt709), and pixels untagged (square)
    # as a render saves its takes, so a scaled clip's H.264 headers are a plain
    # one's (`standard`)
    vf += to_bt709(color_matrix(src))
    vf += COL.filters(color or {})
    if fade_in:
        vf.append(f"fade=t=in:st=0:d={fade_in / fps:.6f}")
        af.append(f"afade=t=in:st=0:d={fade_in / fps:.6f}")
    if fade_out:
        at = (frames - fade_out) / fps
        vf.append(f"fade=t=out:st={at:.6f}:d={fade_out / fps:.6f}")
        af.append(f"afade=t=out:st={at:.6f}:d={fade_out / fps:.6f}")
    vf.append("setsar=0")
    cmd += ["-map", "0:v:0", "-map", amap]
    if vf:
        cmd += ["-vf", ",".join(vf)]
    cmd += ["-frames:v", str(frames),
            "-c:v", "libx264", *QUALITY_ARGS[quality], "-pix_fmt", "yuv420p",
            "-r", f"{fps:g}", "-c:a", "aac", "-b:a", "192k", "-ar", str(rate), "-ac", str(ch),
            "-af", ",".join(af), "-t", dur, dst]
    r = run(cmd)
    if r.returncode != 0:
        raise RuntimeError(f"trim failed for {os.path.basename(src)}: "
                           f"{r.stderr.decode('utf-8', 'replace')[-300:]}")


def held_take(sc: dict) -> bool:
    """Whether a take's sidecar says it was rendered by `hold` (a picture held still)."""
    try:
        from seriesmith import hold as H
        from seriesmith import targets as TG
        return H.is_hold(TG.load_target(sc.get("target") or ""))
    except Exception:                                    # noqa: BLE001  no target, or gone
        return False


def check_clips(plan: list[dict], fps: float) -> list[dict]:
    """The plan's clips where they lie in the cut, for checks.check: {"id", "a", "b"
    (seconds), "fade_in", "fade_out" (seconds, as laid), "held"}."""
    return [{"id": p["id"], "a": p["cut_in"] / fps, "b": (p["cut_in"] + p["used"]) / fps,
             "fade_in": p["fade_in"] / fps, "fade_out": p["fade_out"] / fps, "held": p.get("held", False)}
            for p in plan]


def lay_transitions(plan: list[dict]) -> dict:
    """Each plan item's fades and dissolve (`asked`: its cut entry's) fitted to
    the clips. A dissolve of n frames takes the clip before's last n (`tail`)
    and this one's first n (`head`, `dissolve_in`), and the fades at that join
    go (it replaces them). A fade takes frames of the clip's own (`fade_in`,
    `fade_out`). Each clip keeps at least a frame of its own, its fades inside
    it; what doesn't fit, or a dissolve into the first clip, is left out.
    {"count", "said": ["sh050 dissolve 12f"], "dropped": [why]}."""
    count, said, dropped = 0, [], []
    for k, p in enumerate(plan):
        n = (p.get("asked") or {}).get("dissolve") or 0
        if not n:
            continue
        if k == 0:
            dropped.append(f"{p['id']}'s dissolve is at the start of the cut")
            continue
        a = plan[k - 1]
        if a["used"] - a["head"] - n < 1 or p["used"] - n < 1:
            dropped.append(f"{p['id']}'s {n}-frame dissolve doesn't fit "
                           f"({a['id']} {a['used']}f, {p['id']} {p['used']}f)")
            continue
        a["tail"], p["head"], p["dissolve_in"] = n, n, n
        count += 1
        said.append(f"{p['id']} dissolve {n}f")
    for k, p in enumerate(plan):
        asked = p.get("asked") or {}
        body = p["used"] - p["head"] - p["tail"]
        for end, key in (("in", "fade_in"), ("out", "fade_out")):
            n = asked.get(key) or 0
            if not n:
                continue
            if (end == "in" and p["head"]) or (end == "out" and p["tail"]):
                dropped.append(f"{p['id']}'s fade {end} is where a dissolve is")
                continue
            if n > body - (p["fade_in"] if end == "out" else 0):
                dropped.append(f"{p['id']}'s {n}-frame fade {end} is longer than "
                               f"its {body}f")
                continue
            p[key] = n
            count += 1
            said.append(f"{p['id']} fade {end} {n}f")
    return {"count": count, "said": said, "dropped": dropped}


def dissolve(a: str, b: str, frames: int, fps: float, dst: str, quality: str) -> None:
    """`a` dissolved into `b` (two clips of `frames` frames, conformed alike):
    xfade for the picture, acrossfade for the sound, written as conform writes
    a clip (QUALITY_ARGS, 44.1 kHz stereo) so the concat demuxer joins it. The
    path."""
    d = f"{frames / fps:.6f}"
    r = run([*FF.tool("ffmpeg"), "-y", "-v", "error", "-i", a, "-i", b, "-filter_complex",
             f"[0:v][1:v]xfade=transition=fade:duration={d}:offset=0,format=yuv420p[v];"
             f"[0:a][1:a]acrossfade=d={d}[a]",
             "-map", "[v]", "-map", "[a]", "-frames:v", str(frames),
             "-c:v", "libx264", *QUALITY_ARGS[quality], "-pix_fmt", "yuv420p",
             "-r", f"{fps:g}", "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
             "-t", d, dst])
    if r.returncode != 0:
        raise RuntimeError(f"the dissolve into {os.path.basename(b)} failed: "
                           f"{r.stderr.decode('utf-8', 'replace')[-300:]}")
    return dst


def tc(seconds: float) -> str:
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h):02d}:{int(m):02d}:{s:06.3f}"


def why_unusable(t: T.Take | None, n: int) -> str:
    if t is None:
        return f"t{n:02d} does not exist"
    if t.status == "queued":
        return f"t{n:02d} is still queued"
    if t.status == "failed":
        return f"t{n:02d} failed"
    if not t.has_video:
        return f"t{n:02d} has no mp4"
    return f"t{n:02d} is {t.status}"


def choose_take(root: str, e: T.CutEntry, folder: str | None,
                forced: int | None) -> tuple[T.Take | None, str | None]:
    """The take a cut entry uses, or (None, why not)."""
    n = forced if forced is not None else e.take
    if n is None:
        takes = T.list_takes(root, e.pass_, e.shot, folder)
        t = T.latest_usable(takes)
        if t is not None:
            return t, None
        if not takes:
            return None, NOT_RENDERED
        return None, "no usable take (" + ", ".join(
            why_unusable(x, x.take) for x in takes) + ")"
    try:
        n = int(n)
    except (TypeError, ValueError):
        return None, f"take {n!r} in cut.json is not a number"
    t = T.get_take(root, e.pass_, e.shot, n, folder)
    if t is not None and t.usable:
        return t, None
    src = "--take" if forced is not None else "cut.json"
    return None, f"{why_unusable(t, n)} (picked by {src})"


def sound_info(path: str, fps: float) -> tuple[int, int]:
    """(channels, length in the cut's frames) of a file's first audio stream."""
    a = _stream(path, "audio")
    try:
        channels = int(a.get("channels") or 0)
    except (TypeError, ValueError):
        channels = 0
    secs = _float(a.get("duration")) or video_duration(path) or 0.0
    return channels, round(secs * fps)


def write_xml(xml_path: str, root: str, doc: dict, by_id: dict, plan: list[dict],
              fps: float, size: tuple[int, int] | None, pass_: str, base_in: float,
              args, sound: dict | None = None, beds: list[dict] | None = None,
              fx: list[dict] | None = None, voices: dict | None = None) -> int:
    """The plan as an FCP7 XML timeline (nle_xml), nothing encoded: each clip its
    file, its sound as the mp4 export lays it (--audio none: none; with the mix's voices
    only, its take's voice stem's wav where it has a fresh one: voices.for_plan), the
    recorded dialogue, when the shotlist has one, under it on A3/A4, and the
    episode's mix (`sound`, mix.py) on its own tracks after them."""
    from seriesmith import nle_xml as NX
    from seriesmith.core import fileio as FIO
    clips, last_seq = [], None
    for p in plan:
        n = p["frames"] if p["frames"] > 0 else p["trim_in"] + p["used"]
        frames = round(n / p["src_fps"] * fps) if p["convert"] else n
        audio = None
        if args.audio != "none":
            if p["audio_spec"]:
                spec, snd = p["audio_spec"], p["audio_src"]
                at = round((float(spec.get("offset") or 0.0)
                            - float(spec.get("start") or 0.0)) * fps)
                gain = float(spec.get("gain", 1.0))
            else:
                snd = p["wav"] if args.audio == "h3" else PK.clip_audio(p["path"], p["wav"])
                v = (voices or {}).get(p["id"]) or {}
                if v.get("plays") in ("voice", "silence"):
                    snd = v["path"]                         # voices only: the stem's wav, or none
                at, gain = -p["trim_in"], 1.0
            if snd:
                channels, length = sound_info(snd, fps)
                if channels:
                    audio = {"path": snd, "channels": channels, "frames": length,
                             "at": at, "gain": gain}
        seq = by_id[p["id"]].get("sequence")
        clips.append({"name": f"{p['id']} t{p['take']:02d}", "path": p["path"],
                      "frames": frames, "fps": p["src_fps"], "size": p["size"],
                      "in": p["trim_in"], "used": p["used"], "dissolve_in": p["dissolve_in"],
                      "fade_in": p["fade_in"], "fade_out": p["fade_out"],
                      "marker": seq if seq and seq != last_seq else None, "audio": audio})
        last_seq = seq or last_seq
    recording = None
    track = doc.get("defaults", {}).get("master_track", "")
    if track:
        track = P.show_file(root, track)
        if os.path.isfile(track):
            start = plan[0]["audio_in"] if plan[0]["audio_in"] is not None else base_in
            start += plan[0]["trim_in"] / fps
            channels, length = sound_info(track, fps)
            if channels:
                recording = {"path": track, "channels": channels, "frames": length,
                             "at": -round(start * fps)}
    lanes, hits = None, None
    if sound is not None:
        # the mix's tracks (mix.py), each item its own file; the ducking is computed,
        # so it stays in seriesmith's own render
        origins = MX.shot_origins(plan)
        total = sum(p["used"] - p["dissolve_in"] for p in plan)
        placed, dropped = MX.placed(sound, origins, total, fps, root,
                                    length=lambda f: sound_info(f, fps)[1], beds=beds, fx=fx)
        lanes = {}
        for track, items in placed.items():
            for it in items:
                it["channels"] = sound_info(it["path"], fps)[0]
            lanes[track] = [it for it in items if it["channels"]]
        hits = [{"name": h.get("name") or h["id"], "at": MX.place(h["at"], origins)}
                for h in sound.get("hits") or [] if MX.place(h["at"], origins) is not None]
        for why in dropped:
            print(f"  ! sound: {why}; left out")
        if lanes.get("dialogue"):
            print(f"  ! sound: {len(lanes['dialogue'])} item(s) on the dialogue track aren't "
                  f"carried (the clips' own sound is)")
        n = sum(len(v) for k, v in lanes.items() if k != "dialogue")
        print(f"  the mix: {n} item(s) on their own tracks"
              + (f", {len(hits)} hit(s) as markers" if hits else "")
              + "; ducking and loudness are seriesmith's render only")
    name = f"{doc.get('episode', 'cut')} ({pass_}{', 2x' if args.upscaled else ''})"
    FIO.write_text(xml_path, NX.write(name, fps, size, clips, recording, lanes, hits))
    colored = [p["id"] for p in plan if p["color"]]
    if colored:
        print(f"  ! colour isn't carried (grade it in the editor): {', '.join(colored[:8])}"
              + (" ..." if len(colored) > 8 else ""))
    if recording:
        print(f"  the recorded dialogue on A3/A4: {os.path.relpath(track, root)}")
    print(f"\n  {len(clips)} clip(s), each its take's own file; open it in Premiere "
          f"(File > Import) or Resolve (File > Import > Timeline)")
    print(f"\n  -> {xml_path}\n")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="seriesmith assemble", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-o", "--out", default=".", help="project root")
    ap.add_argument("--shotlist", default="shotlist/shotlist.json",
                    help="shotlist to follow (default %(default)s)")
    ap.add_argument("--pass", dest="pass_", choices=T.PASSES, default=None,
                    help="which pass's cut and takes to use (default: proxy if the "
                         "shotlist's name contains _proxy, else final)")
    ap.add_argument("--subfolder", default=None,
                    help="render folder to read this pass's takes from "
                         "(default renders/ or renders_proxy/ by pass)")
    ap.add_argument("--name", default=None, help="output filename (default from shotlist)")
    ap.add_argument("--take", type=int, default=None,
                    help="force a specific take number for every shot (beats cut.json)")
    ap.add_argument("--audio", choices=["auto", "mp4", "h3", "none", "master", "recording"], default="auto",
                    help="auto: the mp4's own audio, falling back to the shot's "
                         "_h3.wav when the mp4 is mute. master: the recorded dialogue "
                         "track from the shotlist, laid under the whole cut, alone, to check "
                         "sync. recording: the same as the dialogue track of the episode's "
                         "mix, with its effects, ambience and music. A clip with its own "
                         "audio source in cut.json keeps it, except under none, master and "
                         "recording")
    ap.add_argument("--no-trim", action="store_true",
                    help="keep the grid padding on shots that have an audio window")
    ap.add_argument("--partial", action="store_true",
                    help="assemble the shots that exist instead of refusing")
    ap.add_argument("--check", action="store_true", help="report only")
    ap.add_argument("--progress", action="store_true",
                    help="print a ##assemble progress line per step (for master)")
    ap.add_argument("--upscaled", action="store_true",
                    help="each clip from its fresh upscale (upscale), the "
                         "cut at the upscale size; clips without one are scaled up")
    ap.add_argument("--post", action="store_true",
                    help="with --upscaled: a clip's fresh post (post) in place of its "
                         "upscale where it has one")
    ap.add_argument("--post-shots", metavar="SH,SH",
                    help="with --post: only these shots' posts (master without Post-process "
                         "plays the posts of the clips marked for faces, and nothing else's)")
    ap.add_argument("--quality", choices=sorted(QUALITY_ARGS), default="review",
                    help="how clips that must be re-encoded are written: review (x264 CRF 16) or "
                         "master (CRF 12, slow); clips that needn't be are copied either way")
    ap.add_argument("--no-transitions", action="store_true",
                    help="no cut entry's fades or dissolves: every join a cut")
    ap.add_argument("--no-color", action="store_true",
                    help="leave every clip as shot: no cut entry's colour")
    ap.add_argument("--reencode-all", action="store_true",
                    help="when any clip needs re-encoding, re-encode every clip (by default "
                         "only those clips are, the rest copied, when their encodings agree)")
    ap.add_argument("--intermediate", choices=["prores"], default=None,
                    help="also write the cut as a ProRes 422 HQ .mov (10-bit, PCM audio) beside "
                         "it, for an editor downstream")
    ap.add_argument("--xml", action="store_true",
                    help="write the cut as an FCP7 XML timeline (<cut>.xml, for Premiere, Resolve "
                         "and the like) instead of an mp4: each clip its take's own file, in and "
                         "out where the cut uses it; nothing encoded, missing shots skipped")
    ap.add_argument("--no-subtitles", action="store_true",
                    help="don't write the lines as subtitles (<cut>.srt, <cut>.vtt) beside the cut")
    ap.add_argument("--no-mix", action="store_true",
                    help="leave the episode's mix (mix.json: effects, ambience, music, levels) "
                         "out: each clip's own sound, as it always was")
    ap.add_argument("--size", default=None, metavar="WxH",
                    help="the cut's size (every clip scaled, letterboxed if its aspect "
                         "differs), e.g. 1920x1080")
    ap.add_argument("--no-checks", action="store_true",
                    help="don't check the export's picture for black and frozen runs and "
                         "flashes (<cut>_checks.json; they never change the cut)")
    args = ap.parse_args(argv)

    pass_ = args.pass_ or ("proxy" if "_proxy" in os.path.basename(args.shotlist)
                           else "final")
    other = "final" if pass_ == "proxy" else "proxy"
    want_size = None
    if args.size:
        try:
            w_, h_ = (int(x) for x in args.size.lower().split("x"))
            if w_ <= 0 or h_ <= 0 or w_ % 2 or h_ % 2:
                raise ValueError
        except ValueError:
            ap.error(f"--size wants WxH with even sides, e.g. 1920x1080, not {args.size!r}")
        want_size = (w_, h_)
    sub = args.subfolder or T.pass_subfolder(pass_)

    def folder_for(src_pass: str) -> str | None:
        # An explicit --subfolder is this pass's folder. A placeholder's take
        # lives in the other pass's standard folder.
        return args.subfolder if src_pass == pass_ else None

    root = os.path.abspath(args.out)
    sl = os.path.join(root, args.shotlist)
    if not os.path.isfile(sl):
        print(f"error: no shotlist at {sl}", file=sys.stderr)
        return 1
    sl = os.path.abspath(sl)

    # A shotlist lives at <project>/shotlist/<name>.json, and renders at
    # <project>/renders/. Pointing --shotlist deep into a project while leaving
    # -o at a parent directory finds the shotlist and then looks for renders in
    # the wrong place — which reports every shot missing rather than saying the
    # root is wrong. Trust the shotlist's own location when it disagrees.
    implied = os.path.dirname(os.path.dirname(sl))
    if implied != root and os.path.isdir(os.path.join(implied, sub)) \
            and not os.path.isdir(os.path.join(root, sub)):
        print(f"\n  note: --shotlist points into {implied}\n"
              f"        but -o is {root}, which has no {sub}/ .\n"
              f"        Using the shotlist's own project root.")
        root = implied
    with open(sl, encoding="utf-8") as fh:
        doc = json.load(fh)
    shots = doc.get("shots", [])
    if os.path.normcase(os.path.abspath(sl)) == os.path.normcase(
            os.path.abspath(os.path.join(root, J.shotlist_rel(pass_)))):
        # an episode that mixes targets: the other targets' shots are in
        # shotlist.<target>[_proxy].json; the cut follows script order
        shots = [d["shots"][i] for d, i in J.episode_shots(root, pass_)]
    by_id = {s["id"]: s for s in shots}
    # the cut's frame rate; a take at another (Wan 14B's 16 fps) is converted
    fps = episode_fps(root, doc)
    width = doc.get("defaults", {}).get("width")
    height = doc.get("defaults", {}).get("height")

    for tool in ("ffmpeg", "ffprobe"):
        if not have(tool):
            print(f"error: {tool} not found (on PATH, imageio-ffmpeg or PyAV)", file=sys.stderr)
            return 1

    cut_data = T.load_cut(root)
    has_cut = bool(cut_data.get(pass_))
    entries = T.resolve_cut(cut_data, pass_, [s["id"] for s in shots])

    # ---- resolve each cut entry to a file -------------------------------
    windows = [s["audio_in"] for s in shots if "audio_in" in s]
    base_in = min(windows) if windows else 0.0
    plan, missing, orphans, bad, left_out = [], [], [], [], []
    rows = []              # (kind, entry, plan item or reason), in cut order
    # clips at another frame rate are measured in seconds; the cut's clock
    # (acc_s, the exact running time; acc_f, the frames laid so far) rounds
    # each one so the total never drifts more than half a frame
    acc_s, acc_f = 0.0, 0
    for i, e in enumerate(entries):
        say(args.progress, "probe", i, len(entries), e.shot)
        if e.orphan:
            orphans.append(e.shot)
            rows.append(("orphan", e, None))
            continue
        if e.out:
            left_out.append(e.shot)
            rows.append(("out", e, None))
            continue
        s = by_id[e.shot]
        if e.pass_ not in T.PASSES:
            t, why = None, f"unknown pass {e.pass_!r} in cut.json"
        else:
            t, why = choose_take(root, e, folder_for(e.pass_), args.take)
        if t is None:
            missing.append((e.shot, why))
            rows.append(("missing", e, why))
            continue
        keep = 0
        if "audio_in" in s and not args.no_trim:
            keep = (round((s["audio_out"] - base_in) * fps)
                    - round((s["audio_in"] - base_in) * fps))
        trim_in, trim_out = max(0, e.trim_in), max(0, e.trim_out)

        # Both passes share lengths, so a placeholder is checked against the
        # same shot's length.
        # --upscaled: the take's fresh upscale plays in its place (same frames,
        # same audio stream, twice the size)
        up = T.upscale_of(t) if args.upscaled else None
        clip = t.paths.up_mp4 if up and up["fresh"] else t.paths.mp4
        # --post: its fresh post (made from that upscale) in the upscale's place
        po = (T.post_of(t, up) if args.post and up and up["fresh"]
              and (not args.post_shots or e.shot in args.post_shots.split(",")) else None)
        if po and po["fresh"]:
            clip = t.paths.post_mp4
        # a take that is a proxy of an original (an edit's import with proxies) is cut
        # from the original, as it is (re-encoded at master quality: it never plays as is)
        played = clip
        master = TI.master_file(t) if clip == t.paths.mp4 else None
        if (t.sidecar or {}).get("master") and clip == t.paths.mp4 and not master:
            print(f"  ! {e.shot} t{t.take:02d}: its original "
                  f"({(t.sidecar['master'] or {}).get('path')}) isn't there as it was: "
                  f"cut from its proxy")
        clip = master or clip
        n = frame_count(clip)
        # a take rendered on another target (retargeted) has that target's
        # length, which its sidecar records
        sc = t.sidecar or {}
        want = int(sc.get("length") or s["length"])
        if sc.get("length_source") == "predicted":
            # the model chose the length (`dur: model`): the saver's count is it
            want = int(sc.get("frames") or n or want)
        if n > 0 and n != want:
            bad.append(f"{e.shot}: {n} frames on disk, shotlist says {want}")
        # the take's own frame rate: its sidecar's, else the file's
        src_fps = sc.get("fps") if isinstance(sc.get("fps"), (int, float)) else None
        src_fps = float(src_fps or frame_rate(clip) or fps)
        convert = abs(src_fps - fps) > 1e-3
        if convert:
            # judged by duration: its frames are src_fps frames
            clip_s = (n if n > 0 else want) / src_fps
            on_disk = round((acc_s + clip_s) * fps) - round(acc_s * fps)
        else:
            on_disk = n if n > 0 else want
        if keep and keep > on_disk:
            bad.append(f"{e.shot}: window needs {keep} frames but the clip has {on_disk}")
            keep = on_disk
        span = keep or on_disk
        used = span - trim_in - trim_out
        if convert and not keep:
            # the exact running time decides this clip's frames at the cut's rate
            used = round((acc_s + clip_s - (trim_in + trim_out) / fps) * fps) - acc_f
        if used < 1:
            why = (f"trim_in {trim_in} + trim_out {trim_out} leave nothing of "
                   f"t{t.take:02d}'s {span} frames")
            missing.append((e.shot, why))
            rows.append(("missing", e, why))
            continue
        # where this clip's sound comes from (cut.json's `audio`; else a dub its take wasn't
        # rendered to: takes.cut_dub_spec): the file it plays, or None when there is nothing
        # to play (it goes silent)
        ov_sound = T.load_overrides(root)
        audio_spec = e.audio or T.cut_dub_spec(root, e.shot, T.shot_sound(ov_sound, e.shot), sc,
                                               {**s, "_defaults": doc.get("defaults", {})}, T.dub_offset(ov_sound, e.shot),
                                               t.paths.h3_wav, T.dub_model_sound(ov_sound, e.shot))
        audio_src = T.audio_source_file(root, audio_spec, pass_)
        if audio_src and not PK.has_audio(audio_src):
            audio_src = None
        p = {"id": e.shot, "take": t.take, "src": e.pass_, "path": clip, "base": t.paths.mp4,
             "upscaled": played != t.paths.mp4, "posted": played == t.paths.post_mp4,
             "mastered": bool(master),
             "placeholder": e.pass_ != pass_, "listed": e.in_cut_file,
             "keep": keep, "trim_in": trim_in, "trim_out": trim_out,
             "frames": n, "used": used, "audio_in": s.get("audio_in"),
             # this clip's audio source (cut.json's `audio`), and the file it
             # plays: None for silence, or for a source that isn't there
             "audio_spec": audio_spec, "audio_src": audio_src,
             # a still on purpose (the `hold` target): the export's checks don't call it frozen
             "held": held_take(sc),
             "wav": t.paths.h3_wav if os.path.isfile(t.paths.h3_wav) else None,
             "expected": s["length"], "policy": s.get("audio_policy", "?"),
             "src_fps": src_fps, "convert": convert,
             "color": None if args.no_color else e.color,
             "asked": ({} if args.no_transitions else
                       {"fade_in": e.fade_in, "fade_out": e.fade_out, "dissolve": e.dissolve}),
             "head": 0, "tail": 0, "fade_in": 0, "fade_out": 0, "dissolve_in": 0,
             "size": video_size(clip)}
        if convert and not keep:
            acc_s += clip_s - (trim_in + trim_out) / fps
        else:
            acc_s += used / fps
        acc_f += used
        plan.append(p)
        rows.append(("ok", e, p))

    ups = [p for p in plan if p["upscaled"]]
    if want_size:
        width, height = want_size
    elif ups:
        sizes = [p["size"] for p in ups if p["size"]]
        if sizes:
            width, height = max(set(sizes), key=sizes.count)
    print(f"\n  {width}x{height}   {pass_} pass   "
          f"{len(plan)}/{len(shots)} shots rendered"
          f"{'   (cut.json)' if has_cut else ''}")

    if args.upscaled:
        plain = [p["id"] for p in plan if not p["upscaled"]]
        posted = sum(1 for p in plan if p.get("posted"))
        if args.post:
            print(f"  {posted} clip(s) from their posts")
        print(f"  {len(ups)} clip(s) from their upscales"
              + (f"; {len(plain)} without a fresh one, scaled up: "
                 + ", ".join(plain[:10]) + (" ..." if len(plain) > 10 else "")
                 if plain else ""))
    if orphans:
        print(f"  orphaned in cut.json, not in the script, skipped ({len(orphans)}): "
              f"{', '.join(orphans)}")
    if left_out:
        print(f"  left out of the cut ({len(left_out)}): {', '.join(left_out)}")
    if missing:
        ids = [m[0] for m in missing]
        print(f"  missing ({len(missing)}): "
              f"{', '.join(ids[:10])}{' …' if len(ids) > 10 else ''}")
        for sid, why in missing:
            if why != NOT_RENDERED:
                print(f"    {sid}: {why}")
        if not args.partial and not args.check and not args.xml:
            print("\n  refusing to assemble an incomplete cut. Re-run with --partial "
                  "to stitch what exists.\n", file=sys.stderr)
            return 1
    if not plan:
        print(f"\n  nothing rendered yet — looked for "
              f"{os.path.join(root, sub, '<shot_id>', '<shot_id>_t*.mp4')}\n"
              f"  If your renders are elsewhere, point -o at the project root "
              f"(the folder that holds {sub}/ and shotlist/).\n")
        return 1

    # ---- fades and dissolves: each fitted to its clips, or left out -------
    joined = lay_transitions(plan)
    for why in joined["dropped"]:
        print(f"  ! {why}: left out")

    # ---- timings, frame-count report -------------------------------------
    total = 0
    print()
    for p in plan:
        # a dissolve overlaps the clip before: the shot starts at its middle
        d = p["dissolve_in"]
        total -= d
        p["start"] = (total + d / 2) / fps
        p["cut_in"] = total                  # its first frame in the cut
        total += p["used"]
    windowed = [p for p in plan if p["keep"]]
    trimmed = [p for p in plan if p["trim_in"] or p["trim_out"]]
    placeholders = [p for p in plan if p["placeholder"]]
    colored = [p for p in plan if p["color"]]
    if joined["count"]:
        print(f"  {joined['count']} transition(s): {', '.join(joined['said'][:8])}"
              + (" ..." if len(joined["said"]) > 8 else ""))
        if args.audio in ("master", "recording") and any(p["dissolve_in"] for p in plan):
            print(f"  ! --audio {args.audio} with dissolves: the recording runs ahead of the picture "
                  "after each one (a dissolve shortens the cut)")
    if windowed:
        print(f"  trimming {len(windowed)} shot(s) to their dialogue "
              f"windows ({sum(p['frames'] - p['keep'] for p in windowed if p['frames'] > 0)} "
              f"padding frames dropped)")
    if trimmed:
        print(f"  trimming {len(trimmed)} shot(s) per cut.json "
              f"({sum(p['trim_in'] + p['trim_out'] for p in trimmed)} frames dropped)")
    if colored:
        print(f"  colour on {len(colored)} shot(s): " + ", ".join(p["id"] for p in colored[:8])
              + (" ..." if len(colored) > 8 else ""))
    if placeholders:
        print(f"  {len(placeholders)} placeholder(s) from the {other} pass, "
              f"scaled to {width}x{height}")
    converted = [p for p in plan if p["convert"]]
    if converted:
        rates = sorted({f"{p['src_fps']:g}" for p in converted})
        print(f"  converting {len(converted)} clip(s) from {'/'.join(rates)} fps to "
              f"{fps:g} fps (frames repeated, no speed change)")
    cut_size = (int(width), int(height)) if width and height else None
    resized = [p for p in plan if not p["placeholder"] and cut_size and p["size"]
               and p["size"] != cut_size]
    if resized:
        print(f"  {len(resized)} clip(s) at another size, scaled to {width}x{height}: "
              + ", ".join(f"{p['id']} {p['size'][0]}x{p['size'][1]}" for p in resized[:8]))
    sourced = [p for p in plan if p["audio_spec"]]
    if sourced and args.audio not in ("none", "master", "recording"):
        print(f"  {len(sourced)} clip(s) take their sound from elsewhere: "
              + ", ".join(f"{p['id']} <- {T.audio_label(p['audio_spec'], pass_)}"
                          for p in sourced[:8]))
        gone = [p for p in sourced
                if p["audio_src"] is None and p["audio_spec"]["source"] != "none"]
        for p in gone:
            print(f"    ! {p['id']}: {T.audio_label(p['audio_spec'], pass_)} "
                  f"is not there or has no sound; the clip is silent")
    if bad:
        print("  frame-count mismatches (the edit will drift):")
        for b in bad:
            print(f"    ! {b}")
        print()
    if args.audio in ("master", "recording"):
        if sourced:
            print(f"  ! --audio {args.audio}: the recorded track overrides the audio source on "
                  f"{', '.join(p['id'] for p in sourced)}")
        drift = [p["id"] for p in trimmed if p["audio_in"] is not None]
        if drift:
            print(f"  ! --audio {args.audio}: {', '.join(drift)} have a dialogue window and a "
                  f"cut.json trim; the master track will drift from there on")
        order = [p["id"] for p in plan]
        if order != [s["id"] for s in shots if s["id"] in set(order)]:
            print(f"  ! --audio {args.audio}: the cut is not in script order; the master "
                  "track only lines up with script order")

    # the episode's mix (mix.json, docs/SOUND.md); none, or one that changes nothing,
    # leaves the cut's sound as it always was
    sound, beds, fx, voices = None, [], [], {}
    if not args.no_mix:
        series_cfg = J.series_config(root)
        try:
            sound = MX.for_pass(root, pass_, series_cfg)
        except ValueError as e:
            print(f"  ! {MX.MIX_FILE}: {e}; the cut keeps its own sound")
        if sound is not None:
            # the places' ambience beds under their shots (ambience.py): a bed that's
            # there and not muted makes a mix of its own
            from seriesmith import ambience as AMB
            beds = AMB.laid(root, plan, series_cfg, sound)
            # a bed with takes but no file takes its newest (refs.auto_pick), marked so
            # this says it until one is chosen
            auto = AMB.pick_missing(root, beds)
            if auto:
                beds = AMB.laid(root, plan, series_cfg, sound)
            # the shots' picked effects at their clips (fx.py): one that's heard makes a
            # mix of its own too
            from seriesmith import fx as FXM
            fx = FXM.laid(root, pass_, plan, sound)
        heard = [b for b in beds if b["exists"] and not b["mute"]]
        heard_fx = [f for f in fx if f["heard"]]
        for f in fx:
            if f["stale"] and not f["keep_stale"] and not f["mute"]:
                print(f"  ! sound: {f['shot']}'s effects t{f['take']:02d} are stale "
                      f"({f['stale']}); left out (seriesmith fx makes them again)")
        if sound is not None and not MX.active(sound) and not heard and not heard_fx:
            sound, beds, fx = None, [], []
        if sound is not None and args.audio in ("none", "master"):
            print(f"  ! --audio {args.audio}: the mix in {MX.MIX_FILE} is left out")
            sound, beds, fx = None, [], []
        if sound is not None and MX.voices_any(sound) and args.audio != "recording":
            # voices only (voices.py): each clip's take's voice stem in place of its whole
            # sound, where it's there and fresh; the rest play whole and are named
            from seriesmith import voices as VO
            voices = VO.for_plan(root, pass_, plan, sound)
            for line in VO.said(voices):
                print(line)
        if sound is not None:
            n = len(sound.get("items") or [])
            muted = sum(1 for i in sound.get("items") or [] if i.get("mute"))
            print(f"  sound: the mix in {MX.MIX_FILE}, {n} item(s) over the cut's own sound"
                  + (f" ({muted} muted)" if muted else "")
                  + (f", {len(heard)} ambience bed run(s) ({', '.join(sorted({b['place'] for b in heard}))})"
                     if heard else "")
                  + (f", effects under {len(heard_fx)} shot(s)" if heard_fx else ""))
            told = set()
            for b in beds:
                if b["place"] in told:
                    continue
                if not b["exists"]:
                    print(f"  ! sound: {b['place']}'s ambience bed {b['rel']} isn't there "
                          f"(seriesmith refs makes it); its shots have none")
                else:
                    n = AMB.auto_picked(root, b["place"])
                    if n is not None:
                        print(f"  ! sound: {b['place']}'s ambience bed is t{n:02d}, picked "
                              f"automatically: listen and pick one (it stays until you do)")
                told.add(b["place"])

    print(f"  assembled runtime {tc(total / fps)}  ({total} frames)")
    if args.check:
        print()
        print(f"    {'in':>12}  {'shot':10} {'take':4}  {'pass':5}  {'used/disk':>10}  "
              f"{'trim in/out':11}  policy / flags")
        for kind, e, p in rows:
            if kind == "orphan":
                print(f"    {'--':>12}  {e.shot:10} {'--':4}  {'--':5}  {'--':>10}  "
                      f"{'--':11}  orphan: in cut.json, not in the script (skipped)")
                continue
            if kind == "out":
                print(f"    {'--':>12}  {e.shot:10} {'--':4}  {'--':5}  {'--':>10}  "
                      f"{'--':11}  left out of the cut (skipped)")
                continue
            if kind == "missing":
                n = args.take if args.take is not None else e.take
                take = f"t{n:02d}" if isinstance(n, int) else "--"
                print(f"    {'--':>12}  {e.shot:10} {take:4}  {e.pass_:5}  {'--':>10}  "
                      f"{'--':11}  MISSING: {p}")
                continue
            flags = []
            if p["placeholder"]:
                flags.append(f"placeholder({p['src']})")
            if p["convert"]:
                flags.append(f"{p['src_fps']:g}fps->{fps:g}")
            if has_cut and not p["listed"]:
                flags.append("not in cut.json")
            if p["audio_spec"]:
                flags.append("audio " + T.audio_label(p["audio_spec"], pass_)
                             + ("" if p["audio_src"] or
                                p["audio_spec"]["source"] == "none" else " MISSING"))
            if not p["wav"]:
                flags.append("no _h3.wav")
            trim = f"{p['trim_in']}/{p['trim_out']}" if (p["trim_in"] or p["trim_out"]) else "-"
            disk = p["frames"] if p["frames"] > 0 else "?"
            print(f"    {tc(p['start']):>12}  {p['id']:10} {'t%02d' % p['take']:4}  {p['src']:5}  "
                  f"{str(p['used']) + '/' + str(disk):>10}  {trim:11}  {p['policy']}"
                  + (f"   [{', '.join(flags)}]" if flags else ""))
        print()
        return 0

    # ---- normalise + concat ---------------------------------------------
    base = args.name or (os.path.splitext(os.path.basename(sl))[0]
                         .replace("shotlist", doc.get("episode", "cut")) + ".mp4")
    if not base.endswith(".mp4"):
        base += ".mp4"
    if args.upscaled and not args.name:
        base = base[:-4] + "_up.mp4"
    out_path = os.path.join(root, sub, base)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    if args.xml:
        return write_xml(os.path.splitext(out_path)[0] + ".xml", root, doc, by_id, plan,
                         fps, (int(width), int(height)) if width and height else None,
                         pass_, base_in, args, sound, beds, fx, voices)

    # Dialogue windows, cut.json trims and placeholders all need a re-encode;
    # so do clips at another frame rate or size (a mixed-target cut), and clips
    # not encoded the way the cut is (an NVENC upscale beside x264 ones, a
    # derived take's pixel-aspect tag), found by their headers below. The rest
    # are copied beside them when that is safe (`selective`), else every clip is
    # re-encoded, so the concat demuxer sees one set of stream parameters.
    reencode = bool(windowed or trimmed or placeholders or converted or resized or colored
                    or joined["count"] or any(p.get("mastered") for p in plan))
    size = None
    if placeholders or resized:
        if width and height:
            size = (int(width), int(height))
        else:
            native = next((p for p in plan if not p["placeholder"]), None)
            size = video_size(native["path"]) if native else None
            if size is None:
                print("  ! no width/height in the shotlist to scale placeholders to")

    # what each clip's sound is, before anything is written: a cut entry's
    # audio source (Phase 9d) beats --audio auto/mp4/h3, and `none`/`master`
    # beat everything.
    for p in plan:
        if args.audio in ("none", "master", "recording"):
            p["sound"], p["sourced"] = None, False
        elif p["audio_spec"]:
            p["sound"], p["sourced"] = p["audio_src"], True
        elif args.audio == "h3":
            p["sound"], p["sourced"] = p["wav"], False
        else:                                       # auto, mp4
            # the mp4's own sound, else its _h3.wav, else silence
            # (peaks.clip_audio: the editor's take `audio` is the same rule)
            p["sound"], p["sourced"] = PK.clip_audio(p["path"], p["wav"]), False
        if not p["sourced"] and p["id"] in voices and args.audio != "none":
            # voices only: its take's voice stem (sample 0 the take's first, as a _h3.wav),
            # silence for a shot with no lines, its whole sound when its stem can't play
            v = voices[p["id"]]
            if v["plays"] != "whole":
                p["sound"] = v["path"]
    # Only the clips that need it are re-encoded, the rest copied, when the
    # copies agree on their encoding and the re-encoded clips come out with the
    # same headers (conform at the quality the copies were saved with: a master's
    # upscales are x264 CRF 12 slow, as conform's `master` is). Checked twice:
    # the first re-encoded clip's headers before the rest are written, and the
    # frames either side of each join after the concat; either failing re-encodes
    # every clip, as a cut always was before (--reencode-all asks for that).
    # a clip cut from an original its take is a proxy of: never copied as it is
    mastered = [p for p in plan if p.get("mastered")]
    if mastered:
        print(f"  {len(mastered)} clip(s) cut from their originals (their takes are proxies), "
              f"at master quality: " + ", ".join(p["id"] for p in mastered[:8])
              + (" ..." if len(mastered) > 8 else ""))
    needs = {id(p) for p in windowed + trimmed + placeholders + converted + resized + colored
             + mastered}
    sigs: dict[int, tuple] = {}
    selective = None                    # the cut's standard: its video signature
    if joined["count"]:
        needs = {id(p) for p in plan}
    if len(needs) < len(plan):
        say(args.progress, "probe", text="comparing the clips' encodings")
        for p in plan:
            if id(p) not in needs:
                sigs[id(p)] = stream_sig(p["path"])
        kinds = {sig[0] for sig in sigs.values()}
        if needs or len(kinds) > 1 or None in kinds:
            # Something is re-encoded, or the copies don't agree: the standard is
            # how conform writes a clip of this cut (its size, rate and quality),
            # and a clip already written that way is copied, every other one
            # conformed to it. Nothing copied matches: every clip is re-encoded.
            reencode = True
            ref = None if args.reencode_all else standard_sig(
                next(p for p in plan if id(p) not in needs), fps, args.quality)
            odd = [p for p in plan if id(p) in sigs and sigs[id(p)][0] != ref]
            if ref is not None and odd and len(odd) < len(sigs):
                print(f"  {len(odd)} clip(s) not encoded the way this cut is, conformed: "
                      + ", ".join(p["id"] for p in odd[:8]) + (" ..." if len(odd) > 8 else ""))
            needs |= {id(p) for p in odd}
            if ref is not None and len(needs) < len(plan):
                selective = ref
            elif not args.reencode_all:
                print("  re-encoding every clip: none is encoded the way this cut is")

    # the clips that keep their own sound are copied whole; a track made up
    # for any other clip is written in their sample rate and channel layout,
    # so the concat demuxer still sees one set of stream parameters
    def copies(sel) -> bool:
        return not reencode or sel is not None

    def pick_layout(sel):
        copied = next((p for p in plan if copies(sel) and id(p) not in (needs if reencode else ())
                       and p["sound"] == p["path"]), None)
        if not copied:
            # nothing copied keeps its sound: one layout for the re-encoded and
            # the remuxed clips alike (conform's own, 44.1 kHz stereo); with voices
            # only, the stems (44.1 kHz stereo) and the silent clips' made-up track
            # too, or the concat sees two layouts and drops the sound after the first
            # change (Ballroom ep02: every clip a stem or silence)
            return (44100, 2) if (reencode and sel is not None) or voices else None
        return sigs[id(copied)][1] if id(copied) in sigs else audio_format(copied["path"])

    def make(i: int, p: dict, sel, layout, tmp: str) -> str:
        src, sound = p["path"], p["sound"]
        lay = layout or (44100, 1)
        if p["sourced"]:
            # cut or padded to the clip, so its length never changes
            sound = os.path.join(tmp, f"{i:04d}.wav")
            clip_track(p["audio_src"], sound, p["audio_spec"], p["used"] / fps, *lay)
        norm = os.path.join(tmp, f"{i:04d}.mp4")
        if reencode and (sel is None or id(p) in needs):
            conform(src, norm, sound,
                    fps, p["used"], start=p["trim_in"],
                    size=size if (p["placeholder"] or p in resized) else None,
                    src_fps=p["src_fps"], ready=p["sourced"],
                    quality="master" if p.get("mastered") else args.quality,
                    layout=layout if sel is not None else None, color=p["color"])
        elif sound != src:
            normalise(src, norm, sound, fps, p.get("frames", 0), layout=layout)
        elif id(p) in sigs and (sigs[id(p)][1] != layout or sigs[id(p)][2] > OVERRUN_S):
            # its own sound, in another rate or layout than the copies', or
            # running past the picture: remuxed, the picture still copied
            normalise(src, norm, src, fps, p["used"], layout=layout)
        else:
            shutil.copy(src, norm)
        return norm

    def write(sel, tmp: str, made: dict[int, str]) -> tuple[PROC.CompletedProcess, list]:
        layout = pick_layout(sel)
        listing = os.path.join(tmp, "concat.txt")
        clips = []
        norms: list[str] = []

        def piece(i: int, src: str, start: int, frames: int, fi: int = 0, fo: int = 0) -> str:
            out = os.path.join(tmp, f"{i:04d}_{start}_{frames}.mp4")
            conform(src, out, src, fps, frames, start=start, quality=args.quality,
                    fade_in=fi, fade_out=fo)
            return out

        with open(listing, "w", encoding="utf-8") as fh:
            say(args.progress, "clips", 0, len(plan))
            for i, p in enumerate(plan):
                norm = made.pop(i, None) or make(i, p, sel, layout, tmp)
                norms.append(norm)
                parts = []
                n = p["dissolve_in"]
                if n:
                    # the clip before's last n frames into this one's first n
                    a = piece(i - 1, norms[i - 1], plan[i - 1]["used"] - n, n)
                    b = piece(i, norm, 0, n)
                    parts.append((dissolve(a, b, n, fps, os.path.join(tmp, f"{i:04d}_x.mp4"),
                                           args.quality), n))
                body = p["used"] - p["head"] - p["tail"]
                if p["head"] or p["tail"] or p["fade_in"] or p["fade_out"]:
                    parts.append((piece(i, norm, p["head"], body, p["fade_in"], p["fade_out"]),
                                  body))
                else:
                    parts.append((norm, p["used"]))
                for path, frames in parts:
                    clips.append((path, frames))
                    fh.write(FF.concat_line(path))
                say(args.progress, "clips", i + 1, len(plan), p["id"])
        say(args.progress, "join", text=os.path.basename(out_path))
        return run([*FF.tool("ffmpeg"), "-y", "-v", "error", "-f", "concat", "-safe", "0",
                    "-i", listing, "-c", "copy", out_path], timeout=1800), clips

    with tempfile.TemporaryDirectory(prefix="h3asm_") as tmp:
        r, clips = write(selective, tmp, {})
        if r.returncode == 0 and selective is not None:
            say(args.progress, "verify", text="checking the joins")
            redone = [i for i, p in enumerate(plan) if id(p) in needs]
            off = next((plan[i]["id"] for i in redone
                        if stream_sig(clips[i][0])[0] != selective), None)
            why = ((f"{off} doesn't come out with the cut's H.264 headers" if off else None)
                   or timing_gap(out_path, total, fps)
                   or joins_ok(out_path, clips, set(redone), fps))
            if why:
                print(f"  re-encoding every clip: {why}")
                selective = None
                r, clips = write(None, tmp, {})
        if r.returncode == 0 and not reencode:
            gap = timing_gap(out_path, total, fps)
            if gap:
                print(f"  ! {gap}")
        if reencode:
            n = len(needs) if selective is not None else len(plan)
            print(f"  re-encoded {n} clip(s)"
                  + (f", copied {len(plan) - n}" if selective is not None else ""))
        if r.returncode == 0 and args.audio not in ("none", "master", "recording"):
            # each clip's sound at its own frames: the concat's copy lets them slip (rejoin_sound)
            say(args.progress, "sound", text="laying the sound at each clip's frames")
            why = rejoin_sound(out_path, clips, fps, tmp)
            if why:
                print(f"  ! the sound kept as joined ({why}): it may run late by the end")
        if r.returncode == 0 and args.audio in ("master", "recording"):
            # under `recording` the mix below then takes this as its dialogue track
            track = doc.get("defaults", {}).get("master_track", "")
            track = track and P.show_file(root, track)
            if not track or not os.path.isfile(track):
                print(f"  ! --audio {args.audio}: no recorded track at {track or '<unset>'}; "
                      f"cut left silent")
            else:
                if missing:
                    print(f"  ! --audio {args.audio} with missing shots: the recording will run "
                          "out of sync after the first gap")
                start = plan[0]["audio_in"] if plan[0]["audio_in"] is not None else base_in
                start += plan[0]["trim_in"] / fps
                tmp_out = os.path.join(tmp, "master.mp4")
                r = run([*FF.tool("ffmpeg"), "-y", "-v", "error", "-i", out_path,
                         "-ss", f"{start:.6f}", "-t", f"{total / fps:.6f}", "-i", track,
                         "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
                         "-c:a", "aac", "-b:a", "192k", "-af", "apad",
                         "-t", f"{total / fps:.6f}", tmp_out], timeout=1800)
                if r.returncode == 0:
                    shutil.move(tmp_out, out_path)
        if r.returncode == 0 and sound is not None:
            # the episode's mix (mix.py): the joined sound is its dialogue track
            say(args.progress, "sound", text="mixing the sound tracks")
            stems = os.path.splitext(out_path)[0] + "_stems"
            try:
                wav = MX.render(sound, MX.shot_origins(plan), total, fps, root, out_path,
                                stems, log=print, beds=beds, fx=fx)
                MX.mux(out_path, wav, total, fps)
                print(f"  sound: stems in {os.path.relpath(stems, root)}")
            except RuntimeError as e:
                print(f"\n  the mix failed: {e}\n", file=sys.stderr)
                return 1
        if r.returncode == 0 and not args.no_subtitles:
            # the lines as subtitles, timed by the words heard in each clip's sound (subtitles.py)
            from seriesmith import subtitles as SUB
            try:
                cs = SUB.cues(root, plan, MX.shot_origins(plan), fps)
                made = SUB.write(os.path.splitext(out_path)[0], cs)
                if made:
                    timed = sum(1 for c in cs if c["timed"])
                    print(f"  subtitles: {len(cs)} lines, {timed} timed by their words "
                          f"({', '.join(os.path.basename(m) for m in made)})")
            except Exception as e:                       # noqa: BLE001  the cut stands without them
                print(f"  ! subtitles: {str(e)[:200]}; none written")
        if r.returncode == 0 and args.intermediate == "prores":
            mov = os.path.splitext(out_path)[0] + ".mov"
            say(args.progress, "prores", text=os.path.basename(mov))
            why = prores_from(out_path, mov)
            print(f"  ProRes 422 HQ: {os.path.relpath(mov, root)}" if not why else
                  f"  ! the ProRes export failed: {why}")
        if r.returncode != 0:
            print(f"\n  concat failed: "
                  f"{r.stderr.decode('utf-8', 'replace')[-400:]}\n", file=sys.stderr)
            return 1

    # the loudness check (docs/SOUND.md phase 5): the export measured against the mix's
    # target and reported, beside it and here; the sound is never changed by it
    side = os.path.splitext(out_path)[0] + MX.LOUDNESS_SUFFIX
    if args.audio == "none":
        if os.path.isfile(side):
            os.remove(side)
    else:
        from seriesmith.core import fileio as FIO
        say(args.progress, "loudness", text="measuring the loudness")
        target = MX.loudness_target(sound, J.series_config(root))
        lc = MX.loudness_check(out_path, target, mixed=sound is not None)
        if lc is None:
            print("  loudness: no sound to measure")
            if os.path.isfile(side):
                os.remove(side)
        else:
            FIO.write_json(side, lc)
            print(f"  {'' if lc['on_target'] and not lc['over_peak'] else '! '}loudness: "
                  f"{lc['verdict']}"
                  + ("" if lc["mixed"] or lc["on_target"] else
                     "; the cut's own sound, as it came (no mix brings it to the target)"))

    # the picture's checks (checks.py): black and frozen runs and flashes, reported beside
    # the cut and here; the cut is never changed by them
    side = os.path.splitext(out_path)[0] + CK.SUFFIX
    if args.no_checks:
        if os.path.isfile(side):
            os.remove(side)
    else:
        from seriesmith.core import fileio as FIO
        say(args.progress, "checks", text="checking the picture")
        try:
            ck = CK.check(out_path, check_clips(plan, fps), fps, total / fps)
        except (RuntimeError, OSError, PROC.TimeoutExpired) as e:
            print(f"  ! checks: the picture couldn't be read ({str(e).strip()[-200:]})")
            if os.path.isfile(side):
                os.remove(side)
        else:
            FIO.write_json(side, ck)
            print(f"  {'' if ck['ok'] else '! '}checks: {ck['verdict']}")
            for kind in ("black", "frozen", "flashes"):
                for r in ck[kind]:
                    print(f"    {kind:8} {tc(r['start'])}-{tc(r['end'])}  {r['seconds']:.2f} s  "
                          f"{', '.join(r['shots'])}"
                          + (f"  ({r['flashes']} flashes in a second)" if kind == "flashes" else ""))

    # ---- shot boundary list, for finding things in the timeline ----------
    edl = os.path.splitext(out_path)[0] + "_shots.txt"
    with open(edl, "w", encoding="utf-8") as fh:
        fh.write(f"# {base}   {len(plan)} shots   {tc(total / fps)}   {pass_} pass\n")
        fh.write(f"# {'in':>12}  {'shot':10} {'take':>4} {'frames':>7}  policy\n")
        for p in plan:
            fh.write(f"{tc(p['start']):>14}  {p['id']:10} {p['take']:>4} "
                     f"{p['used']:>7}  {p['policy']}"
                     + (f"  rec {p['audio_in']:.3f}" if p["audio_in"] is not None else "")
                     + (f"  placeholder({p['src']})" if p["placeholder"] else "")
                     + (f"  from {p['src_fps']:g}fps" if p["convert"] else "")
                     + (f"  trim {p['trim_in']}/{p['trim_out']}"
                        if p["trim_in"] or p["trim_out"] else "")
                     + (f"  audio {T.audio_label(p['audio_spec'], pass_)}"
                        if p["audio_spec"] else "")
                     + "\n")

    say(args.progress, "verify", text="counting the output's frames")
    got = frame_count(out_path)
    print(f"\n  -> {out_path}")
    print(f"  -> {edl}")
    print(f"  output holds {got} frames"
          f"{'' if got == total else f' — expected {total}, check the mismatches above'}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
