#!/usr/bin/env python3
"""
tour — a camera tour of a location on MiniMax H3, and its held frames as plates.

Start from a location's live plate, say where the camera goes and where it
stops, and H3's image-to-video model moves through the place keeping it the
same -- the same walls, signs and furniture -- which separately drawn plates
cannot. The video's held moments (helpers/stills.py: motion under a
threshold, the sharpest frame of each run) become takes of the location's
`tour` pseudo-view (refs.TOUR_VIEW), never picked into the plate; one is
copied into the location or an angle of it as a plate candidate
(refs.copy_take). Ported from h3sets' tour.py and stills.py.

    python tour.py EPISODE location:ambulance_bay_night "The camera turns slowly to the left ... and holds"
        [--seconds 6] [--count 1] [--backend NAME]

The graph (workflows/h3_tour.json) is h3sets' H3 FL2VA image-to-video graph:
the fl2va model, the 8-step turbo LoRA (the FL2VA target final's, res_multistep), the
first frame only, SaveVideo.
Frames soften as a clip runs, so keep the move early and short and the hold
right after it.

Stdlib only; the stills step runs h3_stills.py with the running Python (ComfyUI's
under the editor), which needs numpy and PIL, and ffmpeg on PATH.
"""
from __future__ import annotations

import argparse
import copy
import glob
import json
import os
import re
import sys
import zlib

from seriesmith import proc as PROC
from seriesmith import refs as R
from seriesmith import takes as T
from seriesmith import targets as TG

ROOT = os.path.dirname(os.path.abspath(__file__))
WORKFLOW = os.path.join(ROOT, "workflows", "h3_tour.json")
HELPER = os.path.join(ROOT, "helpers", "stills.py")
TOURS = "_tours"                    # refs/_takes/<key>/_tours/tour_tNN.{json,mp4}, holds/
SECONDS = (2.0, 10.0)
DEFAULT_SECONDS = 6.0
TURBO_STEPS = 8                     # the turbo LoRA the workflow carries
# what every tour adds to the move: nothing moves but the camera, and it holds still
TAIL = (" Nothing in the place moves except the camera: no people, no animals, no traffic. "
        "While it holds, the camera is completely motionless, locked off on a tripod, the image "
        "sharp.")


class TourError(ValueError):
    http_status = 400               # api.handler answers it with this


def tours_dir(ref: R.Ref) -> str:
    return os.path.join(R.takes_dir(ref), TOURS)


def _tour_file(ref: R.Ref, n: int, ext: str) -> str:
    return os.path.join(tours_dir(ref), f"tour_t{n:02d}{ext}")


def list_tours(ref: R.Ref) -> list[dict]:
    """Every tour of a location, oldest first: its sidecar."""
    out = []
    for p in sorted(glob.glob(os.path.join(tours_dir(ref), "tour_t*.json"))):
        d = T.read_json(p)
        if isinstance(d, dict):
            out.append(T.lost_job(p, d))      # a tour the server lost in a restart
    return sorted(out, key=lambda d: d.get("tour", 0))


def _next_number(ref: R.Ref) -> int:
    nums = [int(m.group(1)) for p in glob.glob(os.path.join(tours_dir(ref), "tour_t*.json"))
            if (m := re.search(r"tour_t(\d+)\.json$", p))]
    return max(nums, default=0) + 1


def tour_graph(base: dict, prompt: str, image: str, seconds: float, seed: int,
               prefix: str, size: tuple[int, int] | None = None,
               steps: int | None = None) -> dict:
    """The tour graph with this tour's frame, prompt, length and seed, found by
    node class (the graph's ids are a flattened subgraph's). `size` (the series
    config's refs.tour_size) renders it at exactly that size, the frame scaled
    and centre-cropped to it, so its holds come out as large as a plate; None,
    the graph's own (the frame scaled to a megapixel). `steps` (refs.tour_steps)
    other than the turbo LoRA's TURBO_STEPS renders the full model: the LoRA
    taken out, res_multistep, no CFG (H3's i2v template's full branch, as the
    FL2VA target's `base` preset)."""
    g = copy.deepcopy(base)
    if steps and steps != TURBO_STEPS:
        lora = [k for k, n in g.items() if n.get("class_type") == "LoraLoaderModelOnly"]
        for k in lora:
            src = g[k]["inputs"]["model"]
            for n in g.values():
                for name, val in n["inputs"].items():
                    if val == [k, 0]:
                        n["inputs"][name] = src
            del g[k]
        for n in g.values():
            if n.get("class_type") == "KSamplerSelect":
                n["inputs"]["sampler_name"] = "res_multistep"
    if steps:
        for n in g.values():
            if n.get("class_type") == "BasicScheduler":
                n["inputs"]["steps"] = int(steps)
    if size:
        scale = [n for n in g.values() if n.get("class_type") == "ImageScaleToTotalPixels"]
        if len(scale) != 1:
            raise TourError(f"{os.path.basename(WORKFLOW)} has no one ImageScaleToTotalPixels to size it by")
        w, h = size
        scale[0]["class_type"] = "ImageScale"
        scale[0]["inputs"] = {"image": scale[0]["inputs"]["image"], "upscale_method": "lanczos",
                              # H3 draws in 16-pixel cells: round down onto them
                              "width": w // 16 * 16, "height": h // 16 * 16, "crop": "center"}
    want = {"LoadImage": ("image", image), "MiniMaxH3ImageToVideo": ("prompt", prompt),
            "PrimitiveFloat": ("value", float(seconds)), "RandomNoise": ("noise_seed", seed),
            "SaveVideo": ("filename_prefix", prefix)}
    seen = set()
    for node in g.values():
        hit = want.get(node.get("class_type"))
        if hit:
            node["inputs"][hit[0]] = hit[1]
            seen.add(node["class_type"])
    missing = set(want) - seen
    if missing:
        raise TourError(f"{os.path.basename(WORKFLOW)} has no {', '.join(sorted(missing))}")
    return g


def tour_source(s: R.Series, ref: R.Ref) -> str | None:
    """The picture a tour of `ref` starts from: its own live plate, else -- an
    angle (`of:`) with no plate yet -- the place it's an angle of, so a tour
    is how its angle is found (the holds become its candidates). None when
    neither has one."""
    if ref.file and os.path.isfile(ref.file):
        return ref.file
    of = (ref.entry or {}).get("of")
    master = ((s.series_cfg.get("locations") or {}).get(of) or {}) if of else {}
    if master.get("plate"):
        p = R.ref_file(s.ep, master["plate"])
        if os.path.isfile(p):
            return p
    return None


def check_request(ref: R.Ref, move: str, seconds: float, count: int,
                  source: str | None = None) -> None:
    """`source` is what the tour starts from (tour_source); None: the ref's own plate."""
    if ref.kind != "location":
        raise TourError(f"{ref.id} is a {ref.kind}, not a location: a tour moves through a place")
    if source is None and ref.file and os.path.isfile(ref.file):
        source = ref.file
    if not source:
        raise TourError(f"{ref.id} has no live plate to start the tour from"
                        + (f" (nor has {(ref.entry or {}).get('of')}, the place it's an angle of)"
                           if (ref.entry or {}).get("of") else ""))
    if not isinstance(move, str) or not move.strip():
        raise TourError("a tour needs a move: where the camera goes and where it holds")
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) \
            or not SECONDS[0] <= seconds <= SECONDS[1]:
        raise TourError(f"seconds must be {SECONDS[0]:g} to {SECONDS[1]:g}")
    if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= 4:
        raise TourError("count must be 1 to 4")


def plan_tours(s: R.Series, ref: R.Ref, move: str, image, seconds: float = DEFAULT_SECONDS,
               count: int = 1, seed: int | None = None) -> list[tuple[dict, dict]]:
    """`count` tours of location `ref` from its live plate, each reserved (its
    sidecar written, status queued) with its graph: [(sidecar, graph)].
    `image` is what the graph's LoadImage reads (a name in ComfyUI's input
    folder, or a backends.File)."""
    source = tour_source(s, ref)
    check_request(ref, move, seconds, count, source)
    with open(WORKFLOW, encoding="utf-8") as fh:
        base = json.load(fh)
    prompt = move.strip().rstrip(".") + "." + TAIL
    size = TG.refs_size(s.series_cfg, "tour_size")
    steps = TG.tour_steps(s.series_cfg)
    os.makedirs(tours_dir(ref), exist_ok=True)
    out = []
    for c in range(count):
        n = _next_number(ref)
        sd = int(seed) if (c == 0 and seed is not None) else zlib.crc32(f"{ref.id}:tour:{n}".encode())
        side = {"tour": n, "ref": ref.id, "status": "queued", "queued": T.now(), "move": move.strip(),
                **({"size": list(size)} if size else {}), **({"steps": steps} if steps else {}),
                "prompt": prompt, "seconds": float(seconds), "seed": sd,
                "frame": R.ep_rel(s.ep, source), "frame_sha1": T.file_sha1(source),
                "comfy_prompt_id": None, "holds": [], "error": ""}
        T.write_json(_tour_file(ref, n, ".json"), side)
        g = tour_graph(base, prompt, image, seconds, sd, f"seriesmith/tours/{ref.key}_t{n:02d}", size, steps)
        out.append((side, g))
    return out


# ---- a hold upscaled --------------------------------------------------------------------
#
# A tour renders at H3's own size (1344x768: a whole tour at 2688x1536 doesn't fit a 32 GB
# card), and a plate is larger. A hold is taken there as a take is: H3's 2x latent upscaler,
# then the last steps of the model's schedule at the larger size (upscale.py's re-sample).
# Only the hold: one picture, as a short still clip, so it costs a minute and fits.

HOLD_SCALE = 2
HOLD_STEPS = 20                     # the full model's schedule (no turbo LoRA) ...
HOLD_START = 18                     # ... from this step: the last two draw the detail
HOLD_FRAMES = 22                    # the still clip's length, on H3's 17n+5 grid
HOLD_MAX = 2048                     # a hold this tall or taller is plate-sized already
LATENT_UPSCALER = "minimax_h3_latent_upscaler_3d_fp16.safetensors"


def hold_size(width: int, height: int) -> tuple[int, int]:
    """What a width x height hold is upscaled to, on H3's 32-pixel grid."""
    return width // 32 * 32 * HOLD_SCALE, height // 32 * 32 * HOLD_SCALE


def hold_graph(base: dict, prompt: str, image, width: int, height: int, seed: int,
               start: int = HOLD_START) -> dict:
    """The tour's graph made into the upscale of one of its holds (`image`, width x height)."""
    g = tour_graph(base, prompt, image, DEFAULT_SECONDS, seed, "", steps=HOLD_STEPS)

    def node(cls: str) -> str:
        found = [k for k, n in g.items() if n["class_type"] == cls]
        if len(found) != 1:
            raise TourError(f"{os.path.basename(WORKFLOW)} has no one {cls} to upscale a hold with")
        return found[0]
    load, i2v, sampler, decode = (node(c) for c in (
        "LoadImage", "MiniMaxH3ImageToVideo", "SamplerCustomAdvanced", "VAEDecode"))
    w, h = hold_size(width, height)
    vae, si = g[i2v]["inputs"]["vae"], g[sampler]["inputs"]
    g[i2v]["inputs"].update(width=w, height=h, length=HOLD_FRAMES)
    g[i2v]["inputs"].pop("first_frame")             # the latent is the picture: nothing to start from
    g.update({
        "hold_fit": {"class_type": "ImageScale", "inputs": {
            "image": [load, 0], "upscale_method": "lanczos", "width": w // HOLD_SCALE,
            "height": h // HOLD_SCALE, "crop": "center"}},
        "hold_clip": {"class_type": "RepeatImageBatch", "inputs": {
            "image": ["hold_fit", 0], "amount": HOLD_FRAMES}},
        "hold_encode": {"class_type": "VAEEncode", "inputs": {"pixels": ["hold_clip", 0], "vae": vae}},
        "hold_split": {"class_type": "LTXVSeparateAVLatent", "inputs": {"av_latent": [i2v, 1]}},
        "hold_model": {"class_type": "LatentUpscaleModelLoader", "inputs": {"model_name": LATENT_UPSCALER}},
        "hold_up": {"class_type": "MiniMaxH3LatentUpscaleWithModel", "inputs": {
            "model": ["hold_model", 0], "samples": ["hold_encode", 0], "width": w, "height": h}},
        "hold_join": {"class_type": "LTXVConcatAVLatent", "inputs": {
            "video_latent": ["hold_up", 0], "audio_latent": ["hold_split", 1]}},
        "hold_audio": {"class_type": "SeriesmithHoldAudio", "inputs": {"latent": ["hold_join", 0]}},
        "hold_sigmas": {"class_type": "SplitSigmas", "inputs": {"sigmas": si["sigmas"], "step": start}},
        "hold_frame": {"class_type": "ImageFromBatch", "inputs": {
            "image": [decode, 0], "batch_index": HOLD_FRAMES // 2, "length": 1}},
        "hold_save": {"class_type": "SaveImage", "inputs": {
            "images": ["hold_frame", 0], "filename_prefix": "seriesmith/tours/hold"}}})
    si.update(latent_image=["hold_audio", 0], sigmas=["hold_sigmas", 1])
    # what the picture needs, and no more: the tour's sound and video go
    keep, todo = set(), ["hold_save"]
    while todo:
        k = todo.pop()
        if k not in keep:
            keep.add(k)
            todo += [v[0] for v in g[k]["inputs"].values() if isinstance(v, list) and v and v[0] in g]
    return {k: n for k, n in g.items() if k in keep}


def plan_hold_upscale(s: R.Series, ref: R.Ref, take: int) -> tuple[R.RefTake, dict]:
    """Hold `take` of location `ref` upscaled: a new hold reserved beside it, and its graph
    (the picture as a backends.File, uploaded as it's queued)."""
    from seriesmith.backends import File
    t = R.get_take(ref, R.TOUR_VIEW, take)
    if not t.usable:
        raise TourError(f"{ref.id} hold t{take:02d} is {t.status}")
    size = R.image_size(t.paths.image)
    if not size or min(size) < 64:
        raise TourError(f"{ref.id} hold t{take:02d}: its picture can't be read")
    sc = t.sidecar or {}
    if sc.get("upscaled_from"):
        raise TourError(f"{ref.id} hold t{take:02d} is an upscale already: upscale t{sc['upscaled_from']:02d} again")
    if hold_size(*size)[1] > HOLD_MAX:
        raise TourError(f"{ref.id} hold t{take:02d} is {size[0]}x{size[1]} already: too large to upscale")
    with open(WORKFLOW, encoding="utf-8") as fh:
        base = json.load(fh)
    prompt = sc.get("prompt") or TAIL.strip()
    # a second upscale of the same hold is another try at it
    again = sum((x.sidecar or {}).get("upscaled_from") == take for x in R.list_takes(ref, R.TOUR_VIEW))
    seed = zlib.crc32(f"{ref.id}:hold:{take}:{again}".encode())
    g = hold_graph(base, prompt, File(t.paths.image), *size, seed)
    new = R.reserve_take(ref, R.TOUR_VIEW, {
        "status": "queued", "queued": T.now(), "ep": s.ep, "source": "tour",
        **{k: sc.get(k) for k in ("tour", "hold", "start", "end", "frame")},
        "prompt": prompt, "seed": seed, "upscaled_from": take,
        "upscale": {"method": "latent", "scale": HOLD_SCALE, "steps": HOLD_STEPS, "start_step": HOLD_START},
        "note": f"hold t{take:02d} upscaled {HOLD_SCALE}x on H3"})
    return new, g


def save_side(ref: R.Ref, side: dict) -> None:
    T.write_json(_tour_file(ref, side["tour"], ".json"), side)


def find_holds(video: str, out_dir: str, python: str | None = None, timeout: int = 600) -> dict:
    """Run h3_stills.py on `video`: its JSON (holds written into out_dir)."""
    # each tool as a command (a JSON list: ffprobe may be PyAV's stand-in)
    cmd = PROC.module(python, "helpers.stills", video, out_dir, json.dumps(R._ffmpeg("ffmpeg")),
                      json.dumps(R._ffmpeg("ffprobe")))
    r = PROC.run(cmd, capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise TourError((r.stderr or r.stdout or "finding the holds failed").strip()[-800:])
    return json.loads(r.stdout.strip().splitlines()[-1])


def grab_frame(s: R.Series, ref: R.Ref, tour: int, seconds: float) -> R.RefTake:
    """Any moment of a finished tour's video as a hold (a take of TOUR_VIEW):
    the views a camera passes through without stopping are as good as the ones
    it holds on. RefError / TourError when the tour or the time is wrong."""
    side = next((d for d in list_tours(ref) if d.get("tour") == tour), None)
    if side is None or side.get("status") != "ok" or not side.get("video"):
        raise TourError(f"{ref.id} has no finished tour t{tour:02d}")
    mp4 = R.ref_file(s.ep, side["video"])
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or seconds < 0:
        raise TourError("seconds must be a time in the video")
    fps = float(side.get("fps") or 24)
    count = R.video_frames(mp4)
    index = min(max(0, round(seconds * fps)), max(0, count - 1))
    out = os.path.join(tours_dir(ref), f"tour_t{tour:02d}_holds", f"grab_{index:05d}.png")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    R.extract_frame(mp4, index, out)
    take = R.reserve_take(ref, R.TOUR_VIEW, {
        "status": "queued", "queued": T.now(), "ep": s.ep, "source": "tour", "tour": tour,
        "hold": None, "start": round(index / fps, 2), "end": round(index / fps, 2),
        "frame": index, "prompt": side.get("prompt"), "seed": side.get("seed"),
        "note": f"tour t{tour:02d} frame at {index / fps:.2f}s (grabbed)"})
    with open(out, "rb") as fh:
        R.close_take(take, fh.read())
    side["holds"] = list(side.get("holds") or []) + [take.take]
    T.write_json(_tour_file(ref, tour, ".json"), side)
    return take


def keep_tour(s: R.Series, ref: R.Ref, side: dict, write, ext: str = ".mp4",
              on_hold=None) -> dict:
    """A finished tour's video kept (`write(path)` puts it there), its holds
    found and each added as a take of the location's TOUR_VIEW. Returns the
    sidecar (status ok or failed). `on_hold(take)` is called for each hold."""
    n = side["tour"]
    path = _tour_file(ref, n, ".json")
    try:
        mp4 = _tour_file(ref, n, (ext or ".mp4").lower())
        write(mp4)
        found = find_holds(mp4, os.path.join(tours_dir(ref), f"tour_t{n:02d}_holds"))
        takes = []
        for h in found["holds"]:
            take = R.reserve_take(ref, R.TOUR_VIEW, {
                "status": "queued", "queued": T.now(), "ep": s.ep, "source": "tour",
                "tour": n, "hold": h["hold"], "start": round(h["start"], 2),
                "end": round(h["end"], 2), "frame": h["frame"], "prompt": side["prompt"],
                "seed": side["seed"], "note": f"tour t{n:02d} hold {h['hold']} "
                                              f"({h['start']:.1f}-{h['end']:.1f}s)"})
            with open(h["path"], "rb") as fh:
                R.close_take(take, fh.read())
            takes.append(take.take)
            if on_hold:
                on_hold(take)
        side.update(status="ok", finished=T.now(), video=R.ep_rel(s.ep, mp4), holds=takes,
                    fps=found.get("fps"))
    except Exception as e:                      # noqa: BLE001 (any failure is the tour's)
        side.update(status="failed", finished=T.now(), error=str(e)[:800])
    T.write_json(path, side)
    return side


def run_tour(s: R.Series, ref: R.Ref, move: str, runner, seconds: float = DEFAULT_SECONDS,
             count: int = 1, seed: int | None = None, timeout: int = 1800,
             backend: str | None = None, log=print) -> list[dict]:
    """`count` tours queued on seriesmith's queue (`runner`, Runner.enqueue_tour,
    on `backend`, default local) and waited for. Returns their sidecars."""
    from seriesmith import runner as RN
    ids = []
    for side, g in plan_tours(s, ref, move, None, seconds, count, seed):
        n, qid = runner.enqueue_tour(s, ref, side, g, backend or "local")
        log(f"  .. {ref.id} tour t{n:02d} queued")
        ids.append((n, qid))
    RN.wait(runner.queue, [q for _, q in ids], timeout)
    done = []
    for n, _ in ids:
        side = next(d for d in list_tours(ref) if d.get("tour") == n)
        log(f"  .. tour t{n:02d}: {side['status']}"
            + (f", {len(side['holds'])} hold(s)" if side["status"] == "ok"
               else f": {side.get('error')}"))
        done.append(side)
    return done


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("episode")
    ap.add_argument("ref", help="the location, e.g. location:ambulance_bay_night")
    ap.add_argument("move", help="where the camera goes and where it holds")
    ap.add_argument("--seconds", type=float, default=DEFAULT_SECONDS)
    ap.add_argument("--count", type=int, default=1)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--backend", default=None,
                    help="where it runs (default local: this machine's ComfyUI, through "
                         "comfy-api-proxy)")
    ap.add_argument("--timeout", type=int, default=1800)
    a = ap.parse_args(argv)
    s = R.load_series(os.path.abspath(a.episode))
    try:
        ref = R.find_ref(s, a.ref if a.ref.startswith("location:") else f"location:{a.ref}")
        from seriesmith import runner as RN
        done = run_tour(s, ref, a.move, RN.cli_runner(a.backend), a.seconds, a.count, a.seed,
                        a.timeout, a.backend)
    except (TourError, R.RefError, R.UnknownRef, ValueError) as e:
        print(f"  !! {e}")
        return 1
    for side in done:
        for k in side.get("holds", []):
            t = R.get_take(ref, R.TOUR_VIEW, k)
            print(f"  <- {R.ep_rel(s.ep, t.paths.image)}")
    return 0 if all(d["status"] == "ok" for d in done) else 1


if __name__ == "__main__":
    sys.exit(main())
