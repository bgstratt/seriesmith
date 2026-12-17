#!/usr/bin/env python3
"""
figtrim.py — a character's picture without the empty backdrop at its sides (PIL, numpy).

    python figtrim.py IN.png OUT.png

A standing figure is about a third of a square picture's width, and a model that takes a
picture by its short side draws the figure smaller for the empty wall beside it
(docs/CHARACTER_VIEWS.md). This finds the figure against the backdrop and cuts the sides to
it, a margin kept: never the top or the bottom, and never into the figure. Where the
backdrop isn't plain, or the figure nearly fills the width, the picture is copied as it is.

Prints one line of JSON: {"trimmed": bool, "box": [left, right], "size": [w, h]}.
"""
from __future__ import annotations

import json
import os
import shutil
import sys

PAD = 0.035          # kept beside the figure, a fraction of the picture's height
FILLS = 0.92         # a figure (and its margin) this wide leaves nothing worth cutting
ROUGH = 14.0         # how far a side's own colours may stray before it isn't a plain backdrop


def figure_box(im) -> tuple[int, int] | None:
    """(left, right) of the figure in `im`'s pixels, or None where the sides aren't a plain
    backdrop. Each row is compared with its own two ends, so a lit or shaded backdrop, its
    grain and a soft shadow on the floor aren't taken for the figure; a colour, a strong
    difference in light, or a hard edge is."""
    import numpy as np
    from PIL import Image, ImageFilter
    w0, h0 = im.size
    s = 512 / max(w0, h0)
    size = (max(16, round(w0 * s)), max(16, round(h0 * s)))
    soft = im.convert("RGB").filter(ImageFilter.GaussianBlur(max(w0, h0) / 400)).resize(size, Image.BOX)
    a = np.asarray(soft).astype(float)
    h, w = a.shape[:2]
    e = max(4, w // 40)
    left, right = a[:, :e], a[:, -e:]
    if max(float(np.median(left.std(axis=1))), float(np.median(right.std(axis=1)))) > ROUGH \
            or float(np.abs(np.median(left, (0, 1)) - np.median(right, (0, 1))).max()) > 60:
        return None
    t = np.linspace(0, 1, w)[None, :, None]
    d = a - (left.mean(1, keepdims=True) * (1 - t) + right.mean(1, keepdims=True) * t)
    lum = d.mean(2)
    chroma = np.abs(d - lum[..., None]).max(2)
    gy, gx = np.gradient(np.asarray(im.convert("L").resize(size, Image.BOX)).astype(float))
    m = (chroma > 9) | (np.abs(lum) > 42) | (np.hypot(gx, gy) > 14)
    m[:, :2] = m[:, -2:] = False
    cols = np.where(m.sum(0) >= max(3, h * 0.008))[0]
    if not len(cols):
        return None
    return int(cols[0] / s), int((cols[-1] + 1) / s)


def trim(src: str, out: str) -> dict:
    from PIL import Image
    with Image.open(src) as z:
        im = z.convert("RGB")
    w, h = im.size
    box = figure_box(im)
    if box:
        pad = round(h * PAD)
        x0, x1 = max(0, box[0] - pad), min(w, box[1] + pad)
        if 0 < x1 - x0 < w * FILLS:
            im.crop((x0, 0, x1, h)).save(out)
            return {"trimmed": True, "box": [x0, x1], "size": [x1 - x0, h]}
    if os.path.abspath(src) != os.path.abspath(out):
        shutil.copyfile(src, out)
    return {"trimmed": False, "box": [0, w], "size": [w, h]}


if __name__ == "__main__":
    print(json.dumps(trim(sys.argv[1], sys.argv[2])))
