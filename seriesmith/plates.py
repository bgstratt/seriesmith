"""
plates.py — a crop's plate made from its master's (docs/PLATE_VARIANTS.md).

A crop is a location of its own with `of`, `crop` (which part: core/series_config.CROPS) and
`zoom` (how much closer). Its picture is its master's plate cut to that part and enlarged back
to the plate's size, with no model. A record beside it (`<plate>.crop.json`) says what it was
made from:

    {"of", "crop", "zoom", "master_sha1", "sha1"}

so it's made again when the master's plate, the crop or the zoom changes, and a picture that
isn't the one made here (its sha1 isn't the record's, or there's no record) is yours: kept,
never replaced.

    make_crops(ep, only=None) -> [{"id", "status", "path", "why"?}]
        status: made | current | yours | waiting (the master has no plate yet)

Run before a render or a ref generation needs a plate, and at the end of a build. Pillow.
"""
from __future__ import annotations

import io
import os

from seriesmith.core import fileio as F
from seriesmith.core.series_config import ZOOM, crop_box


def record_path(plate: str) -> str:
    return os.path.splitext(plate)[0] + ".crop.json"


def _crop(master: str, where: str, zoom: float) -> bytes:
    from PIL import Image
    with Image.open(master) as im:
        im.load()
        size = im.size
        part = im.crop(crop_box(size[0], size[1], where, zoom)).resize(size, Image.LANCZOS)
    buf = io.BytesIO()
    part.save(buf, format="PNG")
    return buf.getvalue()


def make_crops(ep: str, only: list[str] | None = None) -> list[dict]:
    """Each crop's plate, made when it's missing or out of date (see the module). Never raises
    for one crop: its entry says why."""
    from seriesmith.core import paths as P
    with P.one_resolve():                     # the show folder's links resolved once, not per crop
        return _make_crops(ep, only)


def _make_crops(ep: str, only: list[str] | None) -> list[dict]:
    from seriesmith import refs as R
    s = R.load_series(ep)
    locs = s.series_cfg.get("locations") or {}
    out = []
    for lid, e in locs.items():
        if e.get("crop") is None or (only and lid not in only):
            continue
        master = locs.get(e["of"]) or {}
        if not e.get("plate") or not master.get("plate"):
            out.append({"id": lid, "status": "waiting", "path": None,
                        "why": f"'{e['of']}' has no plate yet"})
            continue
        path = R.ref_file(s.ep, e["plate"])
        src = R.ref_file(s.ep, master["plate"])
        item = {"id": lid, "path": path}
        if not os.path.isfile(src):
            out.append(dict(item, status="waiting", why=f"'{e['of']}' has no plate yet"))
            continue
        want = {"of": e["of"], "crop": e["crop"], "zoom": float(e.get("zoom") or ZOOM),
                "master_sha1": F.file_digest_kept(src)}
        rec = F.read_json_or(record_path(path), None, want=dict)
        if os.path.isfile(path):
            if rec is None or rec.get("sha1") != F.file_digest_kept(path):
                out.append(dict(item, status="yours"))      # not the picture made here: kept
                continue
            if all(rec.get(k) == v for k, v in want.items()):
                out.append(dict(item, status="current", upscaled=rec.get("upscaled") or None))
                continue
        try:
            data = _crop(src, e["crop"], want["zoom"])
        except (OSError, ValueError) as err:
            out.append(dict(item, status="waiting", why=f"the master's plate can't be read: {err}"))
            continue
        F.write_bytes(path, data)
        F.write_json(record_path(path), dict(want, sha1=F.file_digest_kept(path)))
        out.append(dict(item, status="made"))
    return out


# -- upscaled: the part through an upscale model instead of stretched --------------------------
#
# A crop is an enlargement, so its picture is soft. Upscaling it, queued from the crop as any
# variant's picture is: the part cut from the master's plate (no enlargement), through Kandinsky
# ImageSR 2.0 on this machine's ComfyUI, at the plate's size. Its creativity is 0 unless the job
# asks for more, up to 8 (0 adds the least of its own: a plate is what the video model copies,
# so what an upscaler invents is drawn into the place). Without it the crop stays stretched and
# the job says what to install; an upscale model (models/upscale_models) runs only when it's
# asked for by name. The record says which model ("upscaled") and creativity; when the master's
# plate changes the crop is stretched again at once (a render never uses a crop of the old
# picture) and can be upscaled again. The master is never
# touched. The comparison: docs/PLATE_VARIANTS.md.

# Kandinsky Lab's own 16-bit file (MIT), kept under a name that says what it is; its VAE is
# FLUX.1's (Apache 2.0). The sha256s are the repos' LFS records (checked 2026-12-21).
KANDINSKY = "kandinsky_imagesr_2.0_bf16.safetensors"
KANDINSKY_URL = ("https://huggingface.co/kandinskylab/Kandinsky-ImageSR-2.0/resolve/main/"
                 "transformer/diffusion_pytorch_model.safetensors")
KANDINSKY_SHA256 = "ec04f8d456b197bb0281d0ea7bb263f096d4ba3899233fa5c2ff8aceea8796af"
KANDINSKY_VAE = "ae.safetensors"
KANDINSKY_VAE_URL = ("https://huggingface.co/Comfy-Org/Lumina_Image_2.0_Repackaged/resolve/main/"
                     "split_files/vae/ae.safetensors")
KANDINSKY_NODE = "KandinskyImageSRScheduler"
MAX_CREATIVITY = 8
TILE, OVERLAP = 1024, 256              # as the node asks: tiles of 1024, a quarter overlapped


def _named(listed: list[str] | None, name: str) -> str | None:
    """`name` as the backend lists it (in a subfolder too); `name` itself when it can't say;
    None when it hasn't got it."""
    if listed is None:
        return name
    return next((x for x in listed if x.replace("\\", "/").rsplit("/", 1)[-1] == name), None)


def pick(backend, wanted: str | None = None) -> dict:
    """What upscales a crop on `backend`: {"model", "file", "vae"} for Kandinsky ImageSR (the
    default), {"model"} for an upscale model `wanted` by name. ValueError when the backend
    hasn't got it: what's missing, and where to get it."""
    if wanted and wanted != KANDINSKY:
        listed = _listed(backend, "UpscaleModelLoader", "model_name")
        if listed is not None and wanted not in listed:
            raise ValueError(f"this ComfyUI has no upscale model {wanted!r}")
        return {"model": wanted}
    if _has_node(backend, KANDINSKY_NODE) is False:
        raise ValueError("this ComfyUI doesn't have Kandinsky ImageSR's nodes, which upscale a "
                         "crop: update ComfyUI (they came after 0.49.0; the crop stays stretched)")
    file = _named(_listed(backend, "UNETLoader", "unet_name"), KANDINSKY)
    vae = _named(_listed(backend, "VAELoader", "vae_name"), KANDINSKY_VAE)
    missing = [w for w, got in ((f"{KANDINSKY} in models/diffusion_models", file),
                                (f"{KANDINSKY_VAE} in models/vae", vae)) if not got]
    if missing:
        raise ValueError(f"upscaling a crop needs {' and '.join(missing)}: get Kandinsky ImageSR "
                         f"in the Features window, under Upscaling (the crop stays stretched)")
    return {"model": KANDINSKY, "file": file, "vae": vae}


def crop_of(ep: str, cid: str) -> dict:
    """What upscaling crop `cid` works from: {"id", "path" (its picture), "master" (the master's
    plate), "want" (the record's keys), "size" (the plate's size)}. ValueError when `cid` isn't a
    crop or its master has no plate yet."""
    from PIL import Image

    from seriesmith import refs as R
    s = R.load_series(ep)
    locs = s.series_cfg.get("locations") or {}
    e = locs.get(cid)
    if not e or e.get("crop") is None:
        raise ValueError(f"{cid!r} isn't a crop (a location with `of` and `crop`)")
    master = locs.get(e["of"]) or {}
    src = R.ref_file(s.ep, master["plate"]) if master.get("plate") else None
    if not src or not os.path.isfile(src):
        raise ValueError(f"'{e['of']}' has no plate yet")
    with Image.open(src) as im:
        size = im.size
    return {"id": cid, "path": R.ref_file(s.ep, e["plate"]), "master": src, "size": size,
            "want": {"of": e["of"], "crop": e["crop"], "zoom": float(e.get("zoom") or ZOOM),
                     "master_sha1": F.file_digest_kept(src)}}


def stage_part(c: dict) -> str:
    """The crop's part of the master's plate, cut and not enlarged, as a temporary PNG (the
    job's input; the caller removes it)."""
    import tempfile

    from PIL import Image
    w = c["want"]
    with Image.open(c["master"]) as im:
        im.load()
        part = im.crop(crop_box(im.size[0], im.size[1], w["crop"], w["zoom"])).convert("RGB")
    fd, path = tempfile.mkstemp(prefix="seriesmith-crop-", suffix=".png")
    os.close(fd)
    part.save(path, format="PNG")
    return path


def job_graph(part: str, with_: dict, c: dict, creativity: float = 0) -> dict:
    """Crop `c`'s job (crop_of) on what `pick` answered (`creativity`: Kandinsky's only)."""
    if with_.get("file"):
        return kandinsky_graph(part, with_["file"], with_["vae"], *c["size"], c["want"]["zoom"],
                               creativity)
    return upscale_graph(part, with_["model"], *c["size"])


def kandinsky_graph(part: str, model: str, vae: str, width: int, height: int, zoom: float,
                    creativity: float = 0) -> dict:
    """The job on Kandinsky ImageSR: the part stretched (bicubic, as it was
    trained) to the plate's size, redrawn in overlapping tiles in one step, merged, saved. Sides
    are rounded up to 16, which the VAE works in; collect_upscale fits the picture back."""
    from seriesmith.backends import File
    w, h = (-(-int(x) // 16) * 16 for x in (width, height))
    return {
        "load": {"class_type": "LoadImage", "inputs": {"image": File(part)},
                 "_meta": {"title": "The crop's part of the plate"}},
        "size": {"class_type": "ImageScale",
                 "inputs": {"image": ["load", 0], "upscale_method": "bicubic", "width": w,
                            "height": h, "crop": "disabled"}},
        "tiles": {"class_type": "SplitImageToTileList",
                  "inputs": {"image": ["size", 0], "tile_width": TILE, "tile_height": TILE,
                             "overlap": OVERLAP}},
        "vae": {"class_type": "VAELoader", "inputs": {"vae_name": vae}},
        "encode": {"class_type": "VAEEncode", "inputs": {"pixels": ["tiles", 0], "vae": ["vae", 0]}},
        "model": {"class_type": "UNETLoader",
                  "inputs": {"unet_name": model, "weight_dtype": "default"}},
        "empty": {"class_type": "ConditioningEmpty", "inputs": {}},
        "guider": {"class_type": "BasicGuider",
                   "inputs": {"model": ["model", 0], "conditioning": ["empty", 0]}},
        "sigmas": {"class_type": KANDINSKY_NODE,
                   "inputs": {"scale": round(min(max(float(zoom), 1.0), 4.0), 2), 
                              "creativity": float(creativity)}},
        "sampler": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler"}},
        "noise": {"class_type": "DisableNoise", "inputs": {}},
        "up": {"class_type": "SamplerCustomAdvanced",
               "inputs": {"noise": ["noise", 0], "guider": ["guider", 0], "sampler": ["sampler", 0],
                          "sigmas": ["sigmas", 0], "latent_image": ["encode", 0]}},
        "decode": {"class_type": "VAEDecode", "inputs": {"samples": ["up", 0], "vae": ["vae", 0]}},
        "merge": {"class_type": "ImageMergeTileList",
                  "inputs": {"image_list": ["decode", 0], "final_width": w, "final_height": h,
                             "overlap": OVERLAP}},
        "save": {"class_type": "SaveImage",
                 "inputs": {"images": ["merge", 0], "filename_prefix": "seriesmith/crop"},
                 "_meta": {"title": "The crop, upscaled"}},
    }


def upscale_graph(part: str, model: str, width: int, height: int) -> dict:
    """The job on an upscale model asked for by name: the part loaded (uploaded by the backend),
    through `model`, scaled to the plate's size, saved."""
    from seriesmith.backends import File
    return {
        "load": {"class_type": "LoadImage", "inputs": {"image": File(part)},
                 "_meta": {"title": "The crop's part of the plate"}},
        "model": {"class_type": "UpscaleModelLoader", "inputs": {"model_name": model}},
        "up": {"class_type": "ImageUpscaleWithModel",
               "inputs": {"upscale_model": ["model", 0], "image": ["load", 0]}},
        "fit": {"class_type": "ImageScale",
                "inputs": {"image": ["up", 0], "upscale_method": "lanczos", "width": int(width),
                           "height": int(height), "crop": "disabled"}},
        "save": {"class_type": "SaveImage",
                 "inputs": {"images": ["fit", 0], "filename_prefix": "seriesmith/crop"},
                 "_meta": {"title": "The crop, upscaled"}},
    }


def collect_upscale(ep: str, c: dict, model: str, run, status: str,
                    creativity: float | None = None) -> str:
    """The run, ended with `status`: its picture written as the crop's, with its record
    (`upscaled`: the model; `creativity`, Kandinsky's). Kept only while the crop is still what
    was upscaled (the same master's plate, part and zoom). Returns the path; RuntimeError otherwise."""
    import tempfile
    if status != "succeeded":
        raise RuntimeError(getattr(run, "error", None) or f"the job ended {status}")
    outs = [o for o in run.outputs() if o.type in ("image", "file")]
    if not outs:
        raise RuntimeError("the job finished but returned no picture")
    now = crop_of(ep, c["id"])
    if now["want"] != c["want"] or now["path"] != c["path"]:
        raise RuntimeError("the crop changed while it was upscaled (its master's plate, part or "
                           "zoom): upscale it again")
    rec = F.read_json_or(record_path(c["path"]), None, want=dict)
    if os.path.isfile(c["path"]) and (rec is None or rec.get("sha1") != F.file_digest_kept(c["path"])):
        raise RuntimeError("the crop's picture is one of yours now: kept, not replaced")
    fd, raw = tempfile.mkstemp(suffix=os.path.splitext(outs[0].name)[1] or ".png")
    os.close(fd)
    try:
        outs[0].save(raw)
        from PIL import Image
        with Image.open(raw) as im:
            im.load()
            if im.size != tuple(c["size"]):
                im = im.resize(tuple(c["size"]), Image.LANCZOS)
            buf = io.BytesIO()
            im.convert("RGB").save(buf, format="PNG")
    finally:
        os.remove(raw)
    F.write_bytes(c["path"], buf.getvalue())
    F.write_json(record_path(c["path"]), dict(c["want"], sha1=F.file_digest_kept(c["path"]),
                                              upscaled=model,
                                              **({"creativity": creativity} if model == KANDINSKY else {})))
    return c["path"]


def upscaled(path: str) -> str | None:
    """The upscale model crop picture `path` was made with, when it's the one seriesmith made
    and it was upscaled; None when stretched (or not seriesmith's)."""
    return (upscale_record(path) or {}).get("upscaled")


def upscale_record(path: str) -> dict | None:
    """Crop picture `path`'s record when seriesmith upscaled it and it's still that picture."""
    rec = F.read_json_or(record_path(path), None, want=dict)
    if not rec or not rec.get("upscaled"):
        return None                        # stretched: no need to read the picture
    from seriesmith import takes as T
    # its sha1 kept while the file is unchanged: a Refs listing asks for every crop
    sha = T.file_sha1(path)
    return rec if sha and rec.get("sha1") == sha else None


def upscale(backend, ep: str, cid: str, model: str | None = None, progress=None,
            creativity: float = 0) -> str:
    """Crop `cid` upscaled now on `backend` (submitted and watched here): its path."""
    make_crops(ep, [cid])
    c = crop_of(ep, cid)
    m = pick(backend, model)
    part = stage_part(c)
    try:
        run = backend.submit(job_graph(part, m, c, creativity))
        status = run.watch(on_progress=progress)
        return collect_upscale(ep, c, m["model"], run, status, creativity)
    finally:
        os.remove(part)


def _listed(backend, ctype: str, field: str) -> list[str] | None:
    """The files `backend`'s ComfyUI lists in a loader's combo, None when it can't say."""
    try:
        ask = getattr(backend, "choices", None)
        if ask is not None:
            return ask(ctype, field)
        info = getattr(backend, "object_info", None)
        if info is None:
            return None
        from seriesmith.jobs import choices_in
        return choices_in(info(), ctype, field)
    except Exception:                                    # noqa: BLE001  it can't say: the job will
        return None


def _has_node(backend, ctype: str) -> bool | None:
    """Whether `backend`'s ComfyUI has node class `ctype`, None when it can't say."""
    try:
        info = backend.object_info()
        return ctype in info if info else None
    except Exception:                                    # noqa: BLE001  it can't say: the job will
        return None


def ensure(ep: str) -> list[dict]:
    """make_crops, never raising (a render or a build goes on without it): [] when the episode's
    series config can't be read."""
    try:
        return make_crops(ep)
    except (OSError, ValueError, FileNotFoundError):
        return []


__all__ = ["ensure", "make_crops", "record_path"]
