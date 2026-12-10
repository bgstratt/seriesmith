"""
ideogram_46: Ideogram 4.6 dev as an image target (target.json beside this file, docs/IDEOGRAM.md)
-- text to image and edit from reference images in one graph, its prompts the JSON captions the
`ideogram_json` writer makes (targets/image/ideogram_caption.py).

The references reach the model as FLUX.3 Klein's do, through a `ReferenceMultiLatent`, so the
wiring is flux3_klein's: one LoadImage per picture, and with none the node and its LoadImage
cut out and the graph text to image.

`Ideogram46Snapback` pastes image 1 back over what the edit didn't change. That is right only
where the result lines up with image 1 pixel for pixel: a free edit (refs.plan_edit) and a
relight. Every other job (a keyframe, an angle, a crop, a view) is a new composition, so the
node is cut out and the decoded picture saved as it is.

Stdlib only.
"""
from __future__ import annotations

from seriesmith.targets.image.common import keyframe_prompt, ref_prompt  # noqa: F401
from seriesmith.targets.image.flux3_klein import target as _klein

SNAPBACK = "Ideogram46Snapback"


def snaps_back(job, names: list) -> bool:
    """Whether the job's result lines up with its first reference: a free edit or a relight."""
    if not names:
        return False
    if getattr(job, "edit", None):
        return True
    ref = getattr(job, "ref", None)
    return bool(ref is not None and getattr(ref, "kind", "") == "location"
                and (getattr(ref, "entry", None) or {}).get("relight"))


def patch_graph(target, g: dict, job, inputs: dict) -> None:
    """The references wired as flux3_klein wires them; the Snapback kept only for a free edit or
    a relight, else whatever read it reads the decoded picture."""
    snap = next((k for k, v in g.items() if v.get("class_type") == SNAPBACK), None)
    names = list(inputs.get("references") or [])
    if snap is not None and not snaps_back(job, names):
        decoded = g[snap]["inputs"]["image"]
        for v in g.values():
            for name, val in (v.get("inputs") or {}).items():
                if isinstance(val, list) and len(val) == 2 and val[0] == snap:
                    v["inputs"][name] = list(decoded)
        g.pop(snap)
    _klein.patch_graph(target, g, job, inputs)
