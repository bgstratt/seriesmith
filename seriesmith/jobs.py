#!/usr/bin/env python3
"""
jobs.py — turn "render this shot" into a queued ComfyUI job with a take record.

Shared by render (the CLI) and, later, the ComfyUI routes behind the editor.
The flow for one shot:

    doc  = load_shotlist(root, pass_)                  # the built shotlist
    job  = plan_job(root, pass_, doc, index, request, overrides)
    take = start_job(job)          # reserve the take, write its frozen shotlist + sidecar
    graph = graph_for(base, job, take)                 # patch the workflow
    pid  = comfy.queue(graph);  mark_queued(take, pid)
    ... wait ...;  finish_job(take)                    # only if the saver didn't

What a job renders is decided here, in this order (later wins):

    built shotlist entry  ->  overrides.json  ->  the request (CLI flags / redo dialog)

Seeds: a shot's first take uses the built seed (`stable_seed`, from the ids).
A redo gets a NEW seed unless asked for the same one, and so does a take asked
for while another of the shot's is still queued (it has the built seed already). A seed pinned in
overrides.json, or typed in the request, beats both. The seed actually used is
recorded in the sidecar with where it came from (`seed_source`).

Which workflow, loader, saver and widgets a job uses is the shot's target's
`binding` (targets/<kind>/<id>/target.json). A built shotlist belongs to one
video target (`shotlist_target`): shotlist.json is the series target's, and an
episode that mixes targets has shotlist.<target>.json beside it
(`load_shotlists`, `find_shot`, `episode_shots` find a shot in whichever holds
it). A shot can render on another target than its build's: overrides.json's
`target` or the request's (`retarget` compiles its IR from shots.json for that
target at queue time). The frozen shotlist and the sidecar record the target.

A target with no loader node (ltx2) gets every value patched into the
workflow's widgets (`graph_for`: prompt, size, length, fps, seeds, ...), its
saver put in place of the workflow's own (`prepare_saver`), its own graph code
run (`patch_graph`: keyframes) and the graph pruned to what the saver needs.
Images it conditions on are uploaded to ComfyUI's input folder first
(`stage_inputs`). Canvas saves are converted here, subgraphs included
(`ui_to_api`); `check_graph` validates a graph against /object_info.

LoRAs are a list of {"name", "strength"}. The first goes into the workflow's
LoRA loader (the binding's `loras` class, LoraLoaderModelOnly for H3); the rest
are chained after it by adding nodes to the API graph, so no workflow needs a
fixed number of LoRA slots. An empty list keeps the loader wired at strength 0,
which renders on the base model. The shotlist's `loras` (a profile's list) or
single `lora` (the turbo LoRA; "none" means no LoRA) is the default list.

Rendering anyway (a shot whose reference files are missing, allowed by the
request): a target that can (`compile_without`, H3 does) recompiles the shot
from shotlist/shots.json and the series config as if those refs didn't exist,
so the prompt never names them; the frozen shotlist carries that entry. Any
other target, or a build that is out of date, falls back to the loader's grey
stand-ins with the built prompt. The sidecar's `missing_mode` says which.

Model files (`check_models`, before the take is reserved): each file a job
loads for a param its target declares a family for (target.json `models`) is
checked by name, then by its safetensors header (targets/modelid.py). A file
of another family stops the job (action "mismatch") unless the request says
`allow_model_mismatch`; a fingerprint-only match or an unknown file renders
with a note in the sidecar.

Stdlib only.
"""
from __future__ import annotations

import copy
import json
import os
import random
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass, field, replace as _replace

from seriesmith import proc as PROC
from seriesmith import takes as T
from seriesmith import targets as TG
from seriesmith.core import fileio as F
from seriesmith.core import paths as P
from seriesmith.targets import prompt_template as TP
from seriesmith.targets.graph import abs_path as _abs, consumers as _consumers  # noqa: F401

# The default video target's binding, under the names render and the routes
# have always imported. Job code reads the job's own target instead.
_DEFAULT = TG.load_target(TG.DEFAULT_VIDEO_TARGET, "video").binding
LOADER = _DEFAULT.loader_class
# H3ShotListLoader's `info` output (its RETURN_NAMES, 0-based)
LOADER_INFO_OUTPUT = 15
SAVER = _DEFAULT.saver_class
LORA = _DEFAULT.param("loras")["class_type"]
UNET = _DEFAULT.param("model")["class_type"]
WORKFLOW_NAME = _DEFAULT.workflow_name
SKIP_UI = {"MarkdownNote", "Note", "H3ShotInfo", "Reroute"}
PRIMITIVES = {"PrimitiveInt", "PrimitiveFloat", "PrimitiveString",
              "PrimitiveBoolean", "PrimitiveNode", "PrimitiveStringMultiline"}
CONTROL_WORDS = {"fixed", "increment", "decrement", "randomize"}
LORA_OFF = {"none", "off", "-", ""}

# New seeds stay below 2**53 so a browser can hold them as a plain number.
# (Built seeds from stable_seed use 63 bits; the editor must treat those as
# strings.)
NEW_SEED_BITS = 53


# ---------------------------------------------------------------------------
# workflow loading
# ---------------------------------------------------------------------------

def find_workflow(explicit: str | None, name: str = WORKFLOW_NAME) -> str:
    if explicit:
        return explicit
    here = os.path.dirname(os.path.abspath(__file__))
    # $SERIESMITH_MINIMAX_H3_REF2VA_WORKFLOW wins, then the target's copy, then beside this file, then
    # $COMFYUI_PATH's workflows folder
    cands = [os.environ.get("SERIESMITH_MINIMAX_H3_REF2VA_WORKFLOW", ""), TG.repo_workflow(name) or "",
             os.path.join(here, "workflows", name),
             os.path.join(here, name),
             os.path.join(here, "..", name)]
    comfy = os.environ.get("COMFYUI_PATH", "")
    if comfy:
        cands.append(os.path.join(comfy, "user", "default", "workflows", name))
    for cand in cands:
        if cand and os.path.isfile(cand):
            return os.path.normpath(cand)
    raise FileNotFoundError(f"{name} not found — pass --workflow, or set "
                            f"SERIESMITH_MINIMAX_H3_REF2VA_WORKFLOW to its path")


class WorkflowError(ValueError):
    """A workflow the converter can't turn into an API graph faithfully. The
    fallback is an API export (Workflow > Export (API)) as the workflow file."""


SUBGRAPH_IN, SUBGRAPH_OUT = -10, -20      # a subgraph's own input / output node ids
_MISSING = object()

# Frontend-only primitives: they hold a value for a widget and never reach the
# server. The rest of PRIMITIVES (PrimitiveInt, ...) are real server nodes.
FRONTEND_PRIMITIVES = {"PrimitiveNode"}


def _link_tuple(l) -> tuple:
    """(id, origin, origin_slot, target, target_slot, type) from a top-level
    link (a list) or a subgraph link (a dict)."""
    if isinstance(l, dict):
        return (l["id"], l["origin_id"], l["origin_slot"], l["target_id"], l["target_slot"],
                l.get("type"))
    l = list(l)
    return tuple(l[:6]) if len(l) >= 6 else tuple(l) + (None,) * (6 - len(l))


def flatten_subgraphs(ui: dict) -> dict:
    """A canvas save with every subgraph instance replaced by the nodes inside
    it, so the rest of the converter sees one flat graph.

    A subgraph is a node whose `type` is the id of an entry in
    `definitions.subgraphs`. Its inner nodes get ids "<instance>:<inner>" (as
    ComfyUI names them), inner links "<instance>:<link>". Each subgraph input
    is wired to whatever feeds the instance's input of the same name. An input
    nothing feeds takes the value the instance shows for it: a promoted widget
    saved in the instance's own `widgets_values`, else (`properties.proxyWidgets`,
    where the instance shows the inner widget itself) the inner node's widget
    value. Each subgraph output becomes the inner node that feeds it. Nested
    subgraphs expand the same way; a muted instance drops out with everything
    it fed. A bypassed instance is refused (WorkflowError)."""
    defs = {sg["id"]: sg for sg in ((ui.get("definitions") or {}).get("subgraphs") or [])}
    if not defs or not any(n.get("type") in defs for n in ui["nodes"]):
        return ui
    nodes = [dict(n) for n in ui["nodes"]]
    links = {}
    for l in ui["links"]:
        t = _link_tuple(l)
        links[t[0]] = list(t)
    guard = 0
    while True:
        inst = next((n for n in nodes if n.get("type") in defs), None)
        if inst is None:
            break
        guard += 1
        if guard > 1000:
            raise WorkflowError("subgraphs nest too deeply (or contain themselves)")
        nodes.remove(inst)
        nodes += _expand_subgraph(inst, defs[inst["type"]], links)
    out = {k: v for k, v in ui.items() if k not in ("nodes", "links", "definitions")}
    out["nodes"] = nodes
    out["links"] = list(links.values())
    return out


def _expand_subgraph(inst: dict, sg: dict, links: dict) -> list[dict]:
    """The inner nodes of one subgraph instance, rewired; `links` is updated in place."""
    x = inst["id"]
    name = sg.get("name") or sg["id"]
    mode = inst.get("mode", 0)
    if mode == 4:
        raise WorkflowError(f"subgraph node {x} ({name}) is bypassed; the converter can't "
                            f"tell what passes through it. Unbypass it, or export the "
                            f"workflow as API")
    if mode == 2:                      # muted: nothing inside runs, nothing comes out
        for k in [k for k, l in links.items() if l[1] == x]:
            del links[k]
        return []
    inner_links = {}
    for l in sg.get("links") or []:
        t = _link_tuple(l)
        inner_links[t[0]] = t
    sg_inputs = sg.get("inputs") or []
    by_name = {i.get("name"): i for i in inst.get("inputs") or []}
    # promoted widget values the instance saved, in the order of its widget inputs
    wv = inst.get("widgets_values")
    shown = {}
    if isinstance(wv, list) and wv:
        widget_inputs = [i for i in inst.get("inputs") or [] if "widget" in i]
        if len(widget_inputs) != len(wv):
            raise WorkflowError(
                f"subgraph node {x} ({name}) saves {len(wv)} widget values for "
                f"{len(widget_inputs)} promoted widgets; re-save it, or export as API")
        shown = {i["name"]: v for i, v in zip(widget_inputs, wv)}

    inner_by_id = {n["id"]: n for n in sg.get("nodes") or []}

    def inner_widget(slot: int):
        """The value an unfed subgraph input shows when the instance keeps no
        value of its own (proxyWidgets): the widget of the first inner widget
        input it feeds. The frontend sends that value to every input it feeds,
        sockets included."""
        for lid, o, os_, t, ts, typ in inner_links.values():
            if o != SUBGRAPH_IN or os_ != slot or t not in inner_by_id:
                continue
            node = inner_by_id[t]
            ins = node.get("inputs") or []
            if ts is not None and ts < len(ins) and "widget" in ins[ts]:
                wv = widget_values(node)
                if ins[ts]["name"] in wv:
                    return wv[ins[ts]["name"]]
        return _MISSING

    def outer_of(slot: int):
        """(outer link id or None, shown value or _MISSING) for subgraph input `slot`."""
        if slot is None or slot >= len(sg_inputs):
            raise WorkflowError(f"subgraph {name}: a link uses input {slot}, which it "
                                f"doesn't have")
        nm = sg_inputs[slot].get("name")
        ii = by_name.get(nm) or {}
        if ii.get("link") is not None:
            return ii["link"], _MISSING
        if nm in shown:
            return None, shown[nm]
        return None, inner_widget(slot)

    out_src = {}                       # subgraph output slot -> (inner origin, slot)
    for lid, o, os_, t, ts, typ in inner_links.values():
        if t == SUBGRAPH_OUT:
            out_src[ts] = (o, os_)
        elif o != SUBGRAPH_IN:
            links[f"{x}:{lid}"] = [f"{x}:{lid}", f"{x}:{o}", os_, f"{x}:{t}", ts, typ]

    inner = []
    for n in sg.get("nodes") or []:
        nn = copy.deepcopy(n)
        nn["id"] = f"{x}:{n['id']}"
        for inp in nn.get("inputs") or []:
            lid = inp.get("link")
            if lid is None:
                continue
            l = inner_links.get(lid)
            if l is None:
                inp["link"] = None
            elif l[1] == SUBGRAPH_IN:
                outer, value = outer_of(l[2])
                inp["link"] = outer
                if outer is None and value is not _MISSING:
                    inp["_value"] = value
            else:
                inp["link"] = f"{x}:{lid}"
        inner.append(nn)

    # what the instance's outputs fed now comes from inside it
    for k, l in list(links.items()):
        if l[1] != x:
            continue
        src = out_src.get(l[2])
        if src is None:
            del links[k]
            continue
        o, os_ = src
        if o == SUBGRAPH_IN:           # an input passed straight through
            outer, _ = outer_of(os_)
            if outer is None or outer not in links:
                del links[k]
                continue
            l[1], l[2] = links[outer][1], links[outer][2]
        else:
            l[1], l[2] = f"{x}:{o}", os_
    return inner


def widget_values(node: dict) -> dict:
    """{input name: saved widget value} of a canvas node, read positionally
    from `widgets_values` (skipping the hidden control_after_generate value
    after seed-style INTs) and overridden by a subgraph's `_value`."""
    raw = node.get("widgets_values")
    if isinstance(raw, dict):
        return dict(raw)
    vals, out, vi = list(raw or []), {}, 0
    for inp in node.get("inputs") or []:
        if "widget" in inp and vi < len(vals):
            val = vals[vi]
            vi += 1
            if (vi < len(vals) and isinstance(val, (int, float)) and not isinstance(val, bool)
                    and isinstance(vals[vi], str) and vals[vi] in CONTROL_WORDS):
                vi += 1
            out[inp["name"]] = val
        if "_value" in inp:
            out[inp["name"]] = inp["_value"]
    return out


def _types_match(a, b) -> bool:
    if not a or not b:
        return False
    if a == "*" or b == "*":
        return True
    return bool(set(str(a).split(",")) & set(str(b).split(",")))


def ui_to_api(ui: dict) -> dict:
    """Convert a ComfyUI canvas save into the /prompt API graph.

    Handles: subgraphs (flattened first, see flatten_subgraphs); linked inputs;
    widget values, including the hidden control_after_generate value after
    seed-style INTs; primitives -- the frontend PrimitiveNode, and the server's
    PrimitiveInt / PrimitiveFloat / PrimitiveBoolean / PrimitiveString[Multiline]:
    feeding a widget, their value is written into it; feeding a socket (a math
    node's input, a switch's on_false) the node is kept; Reroute and bypassed
    nodes are passed through (a bypassed node's output takes its first input of
    the same type); muted and note/readout nodes are dropped, with every input
    they fed. A node it can't convert faithfully raises WorkflowError, whose
    message says why. Nodes keep ComfyUI's ids ("398:384" inside a subgraph).
    """
    ui = flatten_subgraphs(ui)
    nodes = {n["id"]: n for n in ui["nodes"]}
    links = {}
    for l in ui["links"]:
        t = _link_tuple(l)
        links[t[0]] = (t[1], t[2], t[5])            # id -> (from_node, from_slot, type)

    def out_type(node, slot):
        outs = node.get("outputs") or []
        return outs[slot].get("type") if slot is not None and slot < len(outs) else None

    def resolve(link_id, seen=()):
        """What a link carries: ("link", node, slot) | ("value", v) | None."""
        if link_id is None or link_id not in links or link_id in seen:
            return None
        src_id, slot, typ = links[link_id]
        src = nodes.get(src_id)
        if src is None:
            return None
        seen = seen + (link_id,)
        mode = src.get("mode", 0)
        ctype = src["type"]
        if mode == 2:
            return None
        if ctype == "Reroute" or mode == 4:
            want = out_type(src, slot) or typ
            ins = [i for i in src.get("inputs") or [] if "widget" not in i]
            cand = ins if ctype == "Reroute" else [
                i for i in ins if _types_match(i.get("type"), want)]
            if not cand:
                if ctype == "Reroute":
                    return None
                raise WorkflowError(
                    f"node {src_id} ({ctype}) is bypassed and has no {want} input to pass "
                    f"through; unbypass or remove it, or export the workflow as API")
            return resolve(cand[0].get("link"), seen)
        if ctype in SKIP_UI:
            return None
        if ctype in FRONTEND_PRIMITIVES:
            vals = src.get("widgets_values") or []
            return ("value", vals[0] if vals else None)
        return ("link", src_id, slot)

    def is_prim(nid) -> bool:
        return nodes[nid]["type"] in PRIMITIVES and nodes[nid]["type"] not in FRONTEND_PRIMITIVES

    def primitive_value(node, seen=()):
        """A server primitive's value: what feeds its `value` input, else its widget."""
        for inp in node.get("inputs") or []:
            if inp.get("name") != "value":
                continue
            if inp.get("link") is not None and inp["link"] not in seen:
                r = resolve(inp["link"])
                if r is not None:
                    if r[0] == "link" and is_prim(r[1]):
                        return primitive_value(nodes[r[1]], seen + (inp["link"],))
                    return r
            if "_value" in inp:
                return ("value", inp["_value"])
        vals = node.get("widgets_values") or []
        return ("value", vals[0] if isinstance(vals, list) and vals else None)

    def emitted(n) -> bool:
        return (n.get("mode", 0) not in (2, 4) and n["type"] not in SKIP_UI
                and n["type"] not in FRONTEND_PRIMITIVES and n["type"] != "Reroute")

    # A server primitive is kept only when something reads it through a socket.
    keep = set()
    for nid, n in nodes.items():
        if not emitted(n) or n["type"] in PRIMITIVES:
            continue
        for inp in n.get("inputs") or []:
            if "widget" in inp:
                continue
            r = resolve(inp.get("link"))
            if r and r[0] == "link" and is_prim(r[1]):
                keep.add(r[1])

    def value_in(r):
        """An API input value for a resolved source."""
        if r[0] == "value":
            return r[1]
        if is_prim(r[1]) and r[1] not in keep:
            pv = primitive_value(nodes[r[1]])
            return pv[1] if pv[0] == "value" else [str(pv[1]), pv[2]]
        return [str(r[1]), r[2]]

    api = {}
    for nid, n in nodes.items():
        ctype = n["type"]
        if not emitted(n) or (ctype in PRIMITIVES and nid not in keep):
            continue
        inputs = {}
        wv = widget_values(n)
        if isinstance(n.get("widgets_values"), dict):   # some nodes save a dict
            inputs.update(n["widgets_values"])
        for inp in n.get("inputs", []):
            name = inp["name"]
            is_widget = "widget" in inp
            val = wv.get(name)
            link = inp.get("link")
            if link is not None and link in links:
                r = resolve(link)
                if r is not None:
                    inputs[name] = value_in(r)
                elif is_widget and "_value" in inp:
                    inputs[name] = val
            elif is_widget or "_value" in inp:
                inputs[name] = val
        if ctype in PRIMITIVES:                       # a kept server primitive
            inputs = {"value": value_in(primitive_value(n))}
        api[str(nid)] = {"class_type": ctype, "inputs": inputs,
                         "_meta": {"title": n.get("title", ctype)}}
    return api


def check_graph(api: dict, object_info: dict | None = None) -> list[str]:
    """Problems with an API graph (empty: well-formed). Every link must name a
    node in the graph. With ComfyUI's /object_info (or a trimmed copy, {class:
    {"input": {"required": {...}}, "output": [...]}}), every class must be
    known, every linked slot must exist, and every required input must be set
    (a dynamic input like ComfyMathExpression's `values` is set by `values.a`;
    one that grows from none, an autogrow with `min` 0, may be left out: Drama 3
    Generate's `voices` with no voice to clone)."""
    out = []
    for nid, node in api.items():
        ctype = node.get("class_type")
        info = (object_info or {}).get(ctype)
        if object_info is not None and info is None:
            out.append(f"{nid}: unknown node class {ctype}")
        have = node.get("inputs") or {}
        for name, v in have.items():
            if (isinstance(v, list) and len(v) == 2 and isinstance(v[0], str)
                    and isinstance(v[1], int) and not isinstance(v[1], bool)):
                src = api.get(v[0])
                if src is None:
                    out.append(f"{nid} ({ctype}).{name}: links to missing node {v[0]}")
                    continue
                sinfo = (object_info or {}).get(src.get("class_type"))
                if sinfo is not None and v[1] >= len(sinfo.get("output") or []):
                    out.append(f"{nid} ({ctype}).{name}: {src['class_type']} has no "
                               f"output {v[1]}")
        if info is not None:
            for req, spec in ((info.get("input") or {}).get("required") or {}).items():
                if req not in have and not any(k.startswith(req + ".") for k in have):
                    grows = spec[1] if isinstance(spec, list) and len(spec) > 1 and isinstance(spec[1], dict) else {}
                    if spec and spec[0] == "COMFY_AUTOGROW_V3" and not grows.get("min"):
                        continue
                    out.append(f"{nid} ({ctype}): required input {req!r} is not set")
    return out


def load_graph(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    return graph_from(data, path)


def graph_from(data: dict, where: str = "workflow") -> dict:
    """A UI save or an API export, as an API graph. A workflow saved with
    seriesmith's own loader, saver or chain nodes reads as the h3pipe names
    the bindings look up (SENT_AS): a job sends seriesmith's either way."""
    if "nodes" in data and "links" in data:
        g = ui_to_api(data)
    elif all(isinstance(v, dict) and "class_type" in v for v in data.values()):
        g = data
    else:
        raise ValueError(f"{where} is neither a ComfyUI workflow save nor an API export")
    bound = {v: k for k, v in SENT_AS.items()}
    for v in g.values():
        if v.get("class_type") in bound:
            v["class_type"] = bound[v["class_type"]]
    return g


def workflow_candidates(explicit: str | None, name: str = WORKFLOW_NAME,
                        comfy_url: str | None = None, env: str = "SERIESMITH_MINIMAX_H3_REF2VA_WORKFLOW",
                        prefer_repo: bool = False) -> list[tuple[str, str, object]]:
    """Every place the workflow called `name` may come from, in the order
    resolve_workflow takes them: (source, where, load), where `load()` is the
    API graph or None when that place has nothing. `source` is one of
    "explicit", "env", "comfy" (the running ComfyUI's saved workflows),
    "saved" ($COMFYUI_PATH's workflows folder) or "repo"."""
    out: list[tuple[str, str, object]] = []
    if explicit:
        return [("explicit", explicit, lambda p=explicit: load_graph(p))]
    envp = os.environ.get(env, "")
    if envp:
        out.append(("env", envp,
                    lambda p=envp: load_graph(p) if os.path.isfile(p) else None))
    if comfy_url:
        where = f"{comfy_url.rstrip('/')} (user workflows/{name})"

        def from_comfy(url=comfy_url, where=where, name=name):
            try:
                data = Comfy(url).userdata(f"workflows/{name}")
            except Exception:
                return None
            return graph_from(data, where) if data is not None else None

        out.append(("comfy", where, from_comfy))
    here = os.path.dirname(os.path.abspath(__file__))
    comfy = os.environ.get("COMFYUI_PATH", "")
    saved = [os.path.join(comfy, "user", "default", "workflows", name)] if comfy else []
    repo = [os.path.join(here, "workflows", name), os.path.join(here, name),
            os.path.join(here, "..", name)]
    mine = TG.repo_workflow(name)
    if mine:
        repo.insert(0, mine)
    files = ([("repo", p) for p in repo] + [("saved", p) for p in saved]) if prefer_repo \
        else ([("saved", p) for p in saved] + [("repo", p) for p in repo])
    for source, cand in files:
        out.append((source, os.path.normpath(cand),
                    lambda p=cand: load_graph(os.path.normpath(p))
                    if os.path.isfile(p) else None))
    return out


def resolve_workflow(explicit: str | None, name: str = WORKFLOW_NAME,
                     comfy_url: str | None = None, env: str = "SERIESMITH_MINIMAX_H3_REF2VA_WORKFLOW",
                     required: bool = True,
                     prefer_repo: bool = False) -> tuple[dict | None, str]:
    """(API graph, where it came from) for the workflow called `name`.

    In order (workflow_candidates): an explicit path; $`env`; the workflow as
    saved in the RUNNING ComfyUI at `comfy_url` (its user workflows, fetched
    over the API, so it always matches that ComfyUI's node versions; skipped
    when comfy_url is None); $COMFYUI_PATH's workflows folder; the copy in
    this repo (the target's workflow.json whose binding names `name`, else
    workflows/ or beside it). `prefer_repo` puts the repo copy ahead of
    $COMFYUI_PATH, for callers whose saved canvas holds experiments that must
    not leak in (a style LoRA on the reference-image graph). With
    `required=False`, finding nothing returns (None, "") instead of raising.
    """
    for _source, where, load in workflow_candidates(explicit, name, comfy_url, env,
                                                    prefer_repo):
        g = load()
        if g is not None:
            return g, where
    if not required:
        return None, ""
    raise FileNotFoundError(f"{name} not found in ComfyUI's saved workflows or beside "
                            f"this script — pass --workflow, or set {env}")


def is_link(v) -> bool:
    """True when a node input is a link ([node id, output slot]) rather than a
    widget value."""
    return (isinstance(v, list) and len(v) == 2 and isinstance(v[0], str)
            and isinstance(v[1], int) and not isinstance(v[1], bool))


def neutral_graph(g: dict, binding) -> dict:
    """A copy of `g` with every widget a job patches at queue time blanked: the
    params the binding names (model, LoRAs, prompt, size, sampler, the model
    files, ...) and the loader's and saver's own inputs (project_root, the
    frozen shotlist, take, sidecar, fps, ...). What is left is the part of the
    graph the author chose, which is what graph_fingerprint should compare —
    otherwise a canvas that once rendered an episode looks "edited" because it
    still holds that episode's project_root."""
    g = copy.deepcopy(g or {})
    for name in getattr(binding, "params", ()) or ():
        for spec in binding.specs(name):
            if not (spec.get("class_type") and spec.get("field")):
                continue
            for v in g.values():
                if v.get("class_type") == spec["class_type"] \
                        and spec["field"] in (v.get("inputs") or {}) \
                        and not is_link(v["inputs"][spec["field"]]):
                    v["inputs"][spec["field"]] = ""
    for cls in (getattr(binding, "loader_class", None), getattr(binding, "saver_class", None)):
        if not cls:
            continue
        for v in g.values():
            if v.get("class_type") == cls:
                v["inputs"] = {k: x for k, x in (v.get("inputs") or {}).items() if is_link(x)}
    return g


def graph_fingerprint(g: dict) -> list:
    """A graph's shape, ignoring node ids and canvas layout: every node's class
    with its widget values (the inputs that aren't links), sorted. Two graphs
    with the same fingerprint render the same thing."""
    out = []
    for v in (g or {}).values():
        widgets = sorted((k, json.dumps(x, sort_keys=True, default=str))
                         for k, x in (v.get("inputs") or {}).items() if not is_link(x))
        out.append((v.get("class_type") or "", widgets))
    return sorted(out)


def prefers_repo(target: "TG.Target") -> bool:
    """Whether this target's workflow is taken from the repo before
    $COMFYUI_PATH's workflows folder (refs.resolve_workflow passes
    prefer_repo for audio targets). A workflow saved in the RUNNING ComfyUI
    still wins over both, for every target."""
    return target.kind == "audio"


def target_graph_source(target: "TG.Target", comfy_url: str | None = None,
                        with_graph: bool = False,
                        saved_names: "set[str] | None" = None) -> dict:
    """Which graph a render of `target` would use now, and how it compares with
    the repo's copy:

      {"name": the workflow name the binding looks up,
       "source": "env" | "comfy" | "saved" | "repo" | "none",
       "where": the path or the saved-workflow name it came from,
       "env": the environment variable that would win, and whether it is set,
       "installed": a copy is saved in the running ComfyUI under `name`,
       "differs": the graph in force is not the repo's copy (widget values and
                  node classes compared, layout and node ids ignored),
       "repo": the repo copy's path, "" when the target ships none,
       "error": why a candidate couldn't be read (the rest still apply)}

    With `with_graph`, the graph in force is under "graph" (for readiness,
    which needs its node classes). One request to ComfyUI at most — none when
    `saved_names` (one listing of its saved workflows, for a caller asking
    about every target) says it hasn't got this one."""
    b = target.binding
    name = b.workflow_name
    env = b.env or "SERIESMITH_MINIMAX_H3_REF2VA_WORKFLOW"
    out = {"name": name, "source": "none", "where": "", "env": env,
           "env_set": bool(os.environ.get(env, "")), "installed": False, "differs": False,
           "repo": b.workflow if b.workflow and os.path.isfile(b.workflow) else "",
           "error": ""}
    repo_graph, in_force, errors, seen_comfy = None, None, [], comfy_url is None
    if out["repo"]:
        try:
            repo_graph = load_graph(out["repo"])
        except Exception as e:
            errors.append(f"the repo copy can't be read: {e}")
    for source, where, load in workflow_candidates(None, name, comfy_url, env,
                                                   prefers_repo(target)):
        if in_force is not None and seen_comfy:
            break                                     # nothing later can change the answer
        if source == "comfy" and saved_names is not None and name not in saved_names:
            seen_comfy = True                         # one listing already said it isn't there
            continue
        try:
            g = load()
        except Exception as e:
            errors.append(f"{where}: {e}")
            if source == "comfy":
                seen_comfy = True
            continue
        if source == "comfy":
            seen_comfy = True
            out["installed"] = g is not None
        if g is None:
            continue
        if in_force is None:
            out["source"], out["where"], in_force = source, where, g
    if in_force is not None and repo_graph is not None:
        out["differs"] = (graph_fingerprint(neutral_graph(in_force, b))
                          != graph_fingerprint(neutral_graph(repo_graph, b)))
    out["error"] = "; ".join(errors)
    if with_graph:
        out["graph"] = in_force
    return out


def target_workflow(target: "TG.Target", explicit: str | None = None,
                    comfy_url: str | None = None, required: bool = True,
                    prefer_repo: bool = False) -> tuple[dict | None, str]:
    """resolve_workflow for a target's binding (its saved name and env var)."""
    b = target.binding
    return resolve_workflow(explicit, b.workflow_name, comfy_url, env=b.env or "SERIESMITH_MINIMAX_H3_REF2VA_WORKFLOW",
                            required=required, prefer_repo=prefer_repo)


def node_of(graph: dict, ctype: str) -> str:
    ids = [k for k, v in graph.items() if v["class_type"] == ctype]
    if len(ids) != 1:
        raise ValueError(f"workflow must contain exactly one {ctype} node (found {len(ids)})")
    return ids[0]


# ---------------------------------------------------------------------------
# ComfyUI client
# ---------------------------------------------------------------------------

class Comfy:
    def __init__(self, base: str, client_id: str = "render"):
        self.base = base.rstrip("/")
        self.client_id = client_id

    def _open(self, path: str, data=None, method: str | None = None,
              timeout: int = 60) -> bytes:
        """The bytes of one request. An HTTP error is a RuntimeError naming the
        status, so a caller can tell 404 / 409 from the message."""
        req = urllib.request.Request(f"{self.base}{path}", data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            raise RuntimeError(f"ComfyUI {e.code} on {path}: {body[:1500]}") from None

    def _json(self, path: str, payload=None, timeout=60):
        data = json.dumps(payload).encode() if payload is not None else None
        return json.loads(self._open(path, data, timeout=timeout) or b"{}")

    def ping(self):
        self._json("/system_stats", timeout=10)

    def userdata(self, path: str) -> dict | None:
        """A JSON file from ComfyUI's user folder (e.g. workflows/x.json), or None."""
        from urllib.parse import quote
        try:
            return self._json(f"/api/userdata/{quote(path, safe='')}", timeout=10)
        except RuntimeError as e:
            if "ComfyUI 404" in str(e):
                return None
            raise

    def list_userdata(self, folder: str = "workflows") -> list[str]:
        """The files in one folder of ComfyUI's user folder, as paths relative
        to it ("H3_Ref2VA_Shotlist_v1.json", "old/x.json"). Empty when the
        folder isn't there."""
        from urllib.parse import urlencode
        q = urlencode({"dir": folder, "recurse": "true"})
        try:
            got = self._json(f"/api/userdata?{q}", timeout=15)
        except RuntimeError as e:
            if "ComfyUI 404" in str(e):
                return []
            raise
        return sorted(x for x in (got or []) if isinstance(x, str))

    def put_userdata(self, path: str, data, overwrite: bool = True) -> str:
        """Write a JSON file into ComfyUI's user folder (e.g.
        workflows/x.json), returning its path relative to that folder. The
        body is the file itself, as ComfyUI's POST /userdata/<file> takes it;
        with overwrite=False an existing file is a RuntimeError naming 409."""
        from urllib.parse import quote, urlencode
        body = (bytes(data) if isinstance(data, (bytes, bytearray))
                else json.dumps(data, indent=2).encode())
        q = urlencode({"overwrite": "true" if overwrite else "false"})
        got = self._open(f"/api/userdata/{quote(path, safe='')}?{q}", body, "POST", timeout=30)
        try:
            return json.loads(got or b'""')
        except ValueError:
            return got.decode("utf-8", "replace")

    def delete_userdata(self, path: str) -> bool:
        """Delete a file from ComfyUI's user folder. False when it wasn't
        there (ComfyUI answers 404)."""
        from urllib.parse import quote
        try:
            self._open(f"/api/userdata/{quote(path, safe='')}", method="DELETE", timeout=15)
        except RuntimeError as e:
            if "ComfyUI 404" in str(e):
                return False
            raise
        return True

    def queue(self, graph: dict) -> str:
        r = self._json("/prompt", {"prompt": graph, "client_id": self.client_id})
        if r.get("node_errors"):
            raise RuntimeError(json.dumps(r["node_errors"])[:1500])
        return r["prompt_id"]

    def queue_ids(self) -> tuple[set[str], set[str]]:
        """(running, pending) prompt ids, from one /queue snapshot."""
        q = self._json("/queue", timeout=10)
        return tuple({item[1] for item in q.get(key, []) if len(item) > 1}
                     for key in ("queue_running", "queue_pending"))

    def alive(self) -> set[str]:
        """Prompt ids ComfyUI still has pending or running."""
        running, pending = self.queue_ids()
        return running | pending

    def history(self, pid: str) -> dict | None:
        """ComfyUI's history entry for one prompt, or None if it has none (yet)."""
        return self._json(f"/history/{pid}", timeout=10).get(pid)

    def has_node(self, ctype: str) -> bool:
        """True if the running ComfyUI knows the node class `ctype`."""
        from urllib.parse import quote
        return ctype in (self._json(f"/object_info/{quote(ctype, safe='')}", timeout=30) or {})

    def choices(self, ctype: str, field_name: str, strict: bool = False) -> list[str] | None:
        """The values a combo widget offers in the running ComfyUI (e.g. the
        files ModelPatchLoader can load), or None when the node isn't known."""
        from urllib.parse import quote
        info = self._json(f"/object_info/{quote(ctype, safe='')}", timeout=30) or {}
        return choices_in(info, ctype, field_name, strict)

    def view(self, img: dict) -> bytes:
        """The bytes of an output image, as /history lists it ({filename,
        subfolder, type})."""
        from urllib.parse import urlencode
        q = urlencode({"filename": img["filename"], "subfolder": img.get("subfolder", ""),
                       "type": img.get("type", "output")})
        with urllib.request.urlopen(f"{self.base}/view?{q}", timeout=120) as r:
            return r.read()

    def upload_input(self, path: str, name: str) -> str:
        """Copy a local image into ComfyUI's input folder as `name` (e.g.
        "seriesmith/<sha1>.png"), overwriting; returns the name LoadImage reads.
        POST /upload/image, so it works however ComfyUI was installed, and
        from the routes as well as the CLI.

        Every name a caller gives is the file's content (input_name,
        native.upload_name), so a file already at `name`, the same size, is
        this file, and isn't sent again: on Windows ComfyUI can still hold the
        last copy open (a latent a job read), and overwriting an open file
        fails as a bare 500 ("Server got itself in trouble"; a master's second
        upscale of a take, 2026-10-26)."""
        import uuid
        sub, _, fname = name.rpartition("/")
        q = urllib.parse.urlencode({"filename": fname, "subfolder": sub, "type": "input"})
        try:
            head = urllib.request.Request(f"{self.base}/view?{q}", method="HEAD")
            with urllib.request.urlopen(head, timeout=30) as r:
                if r.status == 200 and int(r.headers.get("Content-Length") or -1) == os.path.getsize(path):
                    return name
        except (urllib.error.URLError, OSError, ValueError):
            pass                             # not there (404), or it can't be asked: send it
        boundary = f"----h3pipe{uuid.uuid4().hex}"
        with open(path, "rb") as fh:
            data = fh.read()
        parts = []
        for k, v in (("subfolder", sub), ("type", "input"), ("overwrite", "true")):
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n'
                         f'{v}\r\n'.encode())
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="image"; '
                     f'filename="{fname}"\r\nContent-Type: application/octet-stream\r\n\r\n'
                     .encode() + data + b"\r\n")
        parts.append(f"--{boundary}--\r\n".encode())
        req = urllib.request.Request(
            f"{self.base}/upload/image", data=b"".join(parts),
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                got = json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"ComfyUI {e.code} on /upload/image: "
                               f"{e.read().decode('utf-8', 'replace')[:400]}") from None
        return "/".join(x for x in (got.get("subfolder") or sub, got.get("name") or fname) if x)

    def model_files(self, folder: str) -> list:
        """The files ComfyUI lists in one models folder (GET /models/<folder>),
        [] when it hasn't got that folder. For a caller outside ComfyUI, which
        can't ask folder_paths."""
        from urllib.parse import quote
        try:
            got = self._json(f"/models/{quote(folder, safe='')}", timeout=30)
        except RuntimeError:
            return []
        return [str(x) for x in (got or [])] if isinstance(got, list) else []

    def object_info(self) -> dict:
        """/object_info: every node class the running ComfyUI knows."""
        return self._json("/object_info", timeout=120)

    def node_info(self, ctype: str) -> dict:
        """/object_info/<ctype>: {ctype: its info}, or {} when ComfyUI hasn't that class."""
        from urllib.parse import quote
        return self._json(f"/object_info/{quote(ctype, safe='')}", timeout=30) or {}

    def delete_queued(self, pids) -> None:
        """Drop pending prompts from the queue (a running one is not affected)."""
        self._json("/queue", {"delete": list(pids)}, timeout=10)

    def wait(self, pid: str, timeout: int) -> dict:
        t0 = time.time()
        while time.time() - t0 < timeout:
            hist = self._json(f"/history/{pid}")
            if pid in hist:
                st = hist[pid].get("status", {})
                if st.get("status_str") == "error":
                    msgs = [m for m in st.get("messages", []) if m and m[0] == "execution_error"]
                    detail = msgs[-1][1].get("exception_message", "") if msgs else json.dumps(st)
                    raise RuntimeError(detail[:800])
                if st.get("completed", True):
                    return hist[pid].get("outputs", {})
            time.sleep(3)
        raise TimeoutError(f"no result after {timeout}s")

    def interrupt(self, prompt_id: str | None = None):
        """Stop the running job (only if it is `prompt_id`, when given)."""
        try:
            self._json("/interrupt", {"prompt_id": prompt_id} if prompt_id else {})
        except Exception:
            pass


class ComfyAskFailed(RuntimeError):
    """NodeInfo couldn't ask ComfyUI about a node class (it stopped answering)."""


class NodeInfo(dict):
    """/object_info as a mapping that asks ComfyUI for a node class the first time it's
    looked up (`fetch(ctype)`: /object_info/<ctype>'s answer), never for the whole list.
    The whole list is one request that runs every node's INPUT_TYPES in ComfyUI's own
    loop: with a node pack that walks the output folder for its menu it took 17 s, and
    ComfyUI answered no other node question meanwhile. For what looks classes up by
    name (readiness); something that walks every class gets the whole list (`full()`)."""

    def __init__(self, fetch, full, known: dict | None = None):
        super().__init__()
        self._fetch, self._full, self._asked, self._whole = fetch, full, set(), False
        for ctype, answer in (known or {}).items():     # {ctype: fetch(ctype)} already asked
            self._asked.add(ctype)
            if (answer or {}).get(ctype) is not None:
                dict.__setitem__(self, ctype, answer[ctype])

    def _ask(self, ctype) -> None:
        if self._whole or ctype in self._asked or not isinstance(ctype, str):
            return
        try:
            got = (self._fetch(ctype) or {}).get(ctype)
        except Exception as e:                            # noqa: BLE001  said as one kind
            raise ComfyAskFailed(f"/object_info/{ctype}: {e}") from e
        self._asked.add(ctype)
        if got is not None:
            dict.__setitem__(self, ctype, got)

    def _all(self) -> None:
        if not self._whole:
            dict.update(self, self._full())
            self._whole = True

    def __contains__(self, ctype) -> bool:
        self._ask(ctype)
        return dict.__contains__(self, ctype)

    def __getitem__(self, ctype):
        self._ask(ctype)
        return dict.__getitem__(self, ctype)

    def get(self, ctype, default=None):
        self._ask(ctype)
        return dict.get(self, ctype, default)

    def __iter__(self):
        self._all()
        return dict.__iter__(self)

    def __len__(self) -> int:
        self._all()
        return dict.__len__(self)

    def __bool__(self) -> bool:
        return True

    def keys(self):
        self._all()
        return dict.keys(self)

    def values(self):
        self._all()
        return dict.values(self)

    def items(self):
        self._all()
        return dict.items(self)


def choices_in(object_info: dict, ctype: str, field_name: str,
               strict: bool = False) -> list[str] | None:
    """The values a combo widget offers, from /object_info (all of it, or
    /object_info/<ctype>'s answer); None when the node class isn't there
    (`strict`: or has no such input, so nothing can be said about it)."""
    info = (object_info or {}).get(ctype)
    if info is None:
        return None
    inputs = info.get("input") or {}
    spec = (inputs.get("required") or {}).get(field_name) \
        or (inputs.get("optional") or {}).get(field_name) or []
    if not spec and strict:
        return None
    if spec and isinstance(spec[0], list):             # [[choices], {...}]
        return [str(c) for c in spec[0]]
    if len(spec) > 1 and isinstance(spec[1], dict):    # ["COMBO", {"options": [...]}]
        return [str(c) for c in spec[1].get("options") or []]
    return []


def choice_missing(object_info: dict, node: dict) -> str | None:
    """The method a graph's node asks for that this ComfyUI's version of the node
    doesn't offer (a dynamic combo, e.g. BlockSparseAttention's `selection:
    spark-attn` before ComfyUI 0.48), or None: offered, or nothing to say."""
    inputs = ((object_info or {}).get(node.get("class_type")) or {}).get("input") or {}
    for name, spec in {**(inputs.get("optional") or {}), **(inputs.get("required") or {})}.items():
        want = (node.get("inputs") or {}).get(name)
        if not (isinstance(want, str) and len(spec) > 1 and spec[0] == "COMFY_DYNAMICCOMBO_V3"):
            continue
        keys = [o.get("key") for o in spec[1].get("options") or [] if isinstance(o, dict)]
        if keys and want not in keys:
            return want
    return None


def execution_error(entry: dict | None) -> str | None:
    """The exception message of a failed job's /history entry; None if it didn't fail."""
    st = (entry or {}).get("status") or {}
    if st.get("status_str") != "error":
        return None
    msgs = [m for m in st.get("messages", []) if m and m[0] == "execution_error"]
    detail = (msgs[-1][1].get("exception_message", "") if msgs else "") or json.dumps(st)
    return detail.strip()[:800]


def execution_done(entry: dict | None) -> bool:
    """True if a /history entry says the job finished without an error."""
    st = (entry or {}).get("status") or {}
    return st.get("status_str") == "success" and st.get("completed", True)


# ---------------------------------------------------------------------------
# planning
# ---------------------------------------------------------------------------

def shotlist_rel(pass_: str, target: str | None = None) -> str:
    """The shotlist of a pass: shotlist.json / shotlist_proxy.json for the
    series target (target None), shotlist.<target>.json /
    shotlist.<target>_proxy.json for the shots of an episode that render on
    another target."""
    sfx = "_proxy" if pass_ == "proxy" else ""
    if target:
        return os.path.join("shotlist", f"shotlist.{target}{sfx}.json")
    return os.path.join("shotlist", f"shotlist{sfx}.json")


def shotlist_target(doc: dict) -> "TG.Target":
    """The video target a built shotlist is for. Today's shotlists carry no
    `target` (the goldens predate targets), so that means the default one."""
    return TG.load_target(doc.get("target") or TG.DEFAULT_VIDEO_TARGET, "video")


def load_shotlist(root: str, pass_: str, target: str | None = None) -> dict:
    """A built shotlist: the series target's (shotlist.json), or with `target`
    that target's own file in an episode that mixes targets. Parsed once while
    the file is unchanged (takes.read_json_kept): the doc is shared by every
    caller, so read it, never change it (frozen_shotlist copies)."""
    path = os.path.join(root, shotlist_rel(pass_, target))
    try:
        return T.read_json_kept(path)
    except FileNotFoundError:
        raise FileNotFoundError(f"{path} not found — run build first"
                                + (" with --proxy" if pass_ == "proxy" else "")) from None


def extra_shotlist_targets(root: str, pass_: str) -> list[str]:
    """The targets with their own shotlist.<target>[_proxy].json for this pass."""
    d = os.path.join(root, "shotlist")
    try:
        names = sorted(os.listdir(d))
    except OSError:
        return []
    out = []
    for n in names:
        if not (n.startswith("shotlist.") and n.endswith(".json")):
            continue
        t = n[len("shotlist."):-len(".json")]
        if not t:                                         # shotlist.json itself
            continue
        if pass_ == "proxy":
            if t.endswith("_proxy") and t[:-len("_proxy")]:
                out.append(t[:-len("_proxy")])
        elif not t.endswith("_proxy"):
            out.append(t)
    return out


def load_shotlists(root: str, pass_: str) -> list[dict]:
    """Every shotlist of a pass: the series target's first (FileNotFoundError
    if there is none: the episode isn't built), then each other target's."""
    docs = [load_shotlist(root, pass_)]
    for t in extra_shotlist_targets(root, pass_):
        docs.append(load_shotlist(root, pass_, t))
    return docs


def script_order(root: str) -> list[str]:
    """Shot ids in script order, from shotlist/shots.json ([] if it isn't there)."""
    try:
        ep = T.read_json_kept(os.path.join(root, "shotlist", "shots.json"))
    except (OSError, ValueError):
        return []
    return [s["id"] for sq in ep.get("sequences", []) for s in sq.get("shots", [])]


def built_order(root: str, pass_: str) -> list[str]:
    """The ids a pass's build renders, in script order: every shot, but a
    `continuous: multishot` group once, under its first shot (docs/MULTISHOT.md).
    What the cut holds (edit.cut_entries); script_order is the script's own."""
    return [d["shots"][i]["id"] for d, i in episode_shots(root, pass_)]


def episode_shots(root: str, pass_: str,
                  docs: list[dict] | None = None) -> list[tuple[dict, int]]:
    """(shotlist doc, index) of every built shot of a pass, whichever target's
    file holds it, in script order (shots.json; a shot it doesn't list goes
    last, in file order)."""
    docs = load_shotlists(root, pass_) if docs is None else docs
    found = [(d, i) for d in docs for i in range(len(d.get("shots", [])))]
    order = {sid: n for n, sid in enumerate(script_order(root))}
    return sorted(found, key=lambda di: order.get(di[0]["shots"][di[1]]["id"], len(order)))


def find_shot(root: str, pass_: str, shot_id: str,
              docs: list[dict] | None = None) -> tuple[dict, int]:
    """(shotlist doc, index) of `shot_id` in whichever file of the pass holds
    it. KeyError if none does."""
    for d in (load_shotlists(root, pass_) if docs is None else docs):
        for i, s in enumerate(d.get("shots", [])):
            if s["id"] == shot_id:
                return d, i
    raise KeyError(f"{shot_id} is not in {shotlist_rel(pass_).replace(os.sep, '/')}")


# What a shot IS (story, framing, timing, refs, prompt) versus how it is
# rendered (model, LoRA, steps, size). Splitting them lets a take say WHY it is
# stale, and keeps a series-wide steps change from flagging every prompt
# override.
PRESET_KEYS = ("model", "lora", "steps")
PRESET_DEFAULTS = ("model", "lora", "steps", "width", "height")
# Render settings a shot entry carries only when a profile set them. They join
# the preset hash only when present, so the hash of every shot without them is
# what it always was.
PRESET_EXTRA = ("loras", "profile")


def story_hash(shot: dict) -> str:
    return T.content_hash({k: v for k, v in shot.items()
                           if k not in PRESET_KEYS and k not in PRESET_EXTRA})


# Preset defaults of a two-stage target (Wan 2.2 14B): the second model and
# the per-stage LoRA list. In the hash only when the shotlist has them.
PRESET_DEFAULTS_EXTRA = ("model_low", "loras")


def preset_hash(doc: dict, shot: dict) -> str:
    d = doc.get("defaults", {})
    part = {k: shot.get(k) for k in PRESET_KEYS}
    part.update({k: shot[k] for k in PRESET_EXTRA if k in shot})
    dd = {k: d.get(k) for k in PRESET_DEFAULTS}
    dd.update({k: d[k] for k in PRESET_DEFAULTS_EXTRA if k in d})
    return T.content_hash({"defaults": dd, "shot": part})


def bare_hash(shot: dict) -> str:
    """story_hash without the prompt: whether a shot changed other than in how it's worded."""
    return story_hash({k: v for k, v in shot.items() if k != "prompt"})


def place_free_hash(shot: dict) -> str:
    """story_hash without where its window sits in the recording: whether a shot changed other than
    by moving along it."""
    return story_hash({k: v for k, v in shot.items() if k not in ("audio_in", "audio_out")})


def laid_fields(root: str, shot: dict) -> dict:
    """What a take remembers of a shot whose sound is lines laid into the recording (lines.py): which
    takes of its lines it spoke, and the shot apart from where it sits. {} for any other shot."""
    if "audio_in" not in shot:
        return {}
    from seriesmith import lines as LN
    sound = LN.laid_sound(root, shot.get("id"))
    return {"lines_sound": sound, "place_free_hash": place_free_hash(shot)} if sound else {}


def only_moved(root: str, doc: dict, shot: dict, sidecar: dict) -> bool:
    """Whether a take's shot has the same lines at the same length as when it was made, and has only
    moved along the recording, because a line before it was redone. Its take still fits: the cut plays
    the shot's window of the recording wherever that is now."""
    said = sidecar.get("lines_sound")
    if not said or sidecar.get("place_free_hash") != place_free_hash(shot):
        return False
    from seriesmith import lines as LN
    if said != LN.laid_sound(root, shot.get("id")):
        return False
    # and it's still that recording the shot would hear (a silent shot hears none of it)
    return said == LN.SILENT or any(LN.is_recording(r.get("path")) for r in ref_slots(doc, shot))


def mapping_changed(root: str, doc: dict, sidecar: dict) -> bool:
    """Whether the model's prompt is written otherwise than when the take was made."""
    tid = sidecar.get("target") or doc.get("target")
    if not tid:
        return False
    try:
        now = TP.signature(TG.load_target(tid, "video", root=root))
    except (TG.TargetError, OSError, ValueError):
        return False
    return (sidecar.get("mapping_hash") or "") != now


def stale_reasons(root: str, doc: dict, shot: dict, sidecar: dict | None) -> list[str]:
    """Why a take no longer matches what rendering this shot now would use:
    'script' (the shot changed), 'ref' (a reference file changed), 'preset'
    (model/LoRA/steps/size defaults changed), 'mapping' (the model's prompt template changed).
    Empty: current. A take with no sidecar has no provenance and is reported as ['unknown'].
    A prompt that differs only because its template did is 'mapping', not 'script'; a take made
    before it had a template can't say what else changed, and is 'mapping' alone."""
    if not sidecar:
        return ["unknown"]
    out = []
    mapping = mapping_changed(root, doc, sidecar)
    moved = only_moved(root, doc, shot, sidecar)
    if sidecar.get("shot_hash") and sidecar["shot_hash"] != story_hash(shot) and not moved:
        bare = sidecar.get("shot_bare_hash")
        if not mapping or (bare and bare != bare_hash(shot)):
            out.append("script")
    for r in sidecar.get("refs") or []:
        p = r.get("path")
        if not p or not (r.get("sha1") or r.get("optional")):
            continue
        if moved and r.get("kind") == "audio":
            continue                                # the recording changed elsewhere, not in this shot
        now = T.file_sha1(p if os.path.isabs(p) else os.path.join(root, p))
        # a file that changed; or an optional one (an LTX keyframe) the take
        # rendered without that exists now: a render would use it
        if (r.get("sha1") and now != r["sha1"]) or (r.get("optional") and not r.get("sha1")
                                                    and now):
            out.append("ref")
            break
    if sidecar.get("preset_hash") and sidecar["preset_hash"] != preset_hash(doc, shot):
        out.append("preset")
    if mapping:
        out.append("mapping")
    return out


def parse_lora(spec: str) -> list[dict]:
    """`name`, `name:0.7`, a chain of them separated by commas (`a:0.6,
    b`: applied in that order), or none/off/- (no LoRA) -> a LoRA list."""
    spec = spec.strip()
    if spec.lower() in LORA_OFF:
        return []
    out = []
    for one in (x.strip() for x in spec.split(",")):
        if not one or one.lower() in LORA_OFF:
            continue
        name, _, strength = one.rpartition(":")
        if name and _is_float(strength):
            out.append({"name": name, "strength": float(strength)})
        else:
            out.append({"name": one, "strength": 1.0})
    return out


def _is_float(s: str) -> bool:
    try:
        float(s)
        return True
    except ValueError:
        return False


@dataclass
class RenderRequest:
    """What the caller asks for, on top of the shotlist and overrides.json."""
    shot_id: str
    take: int | None = None            # force this number (overwrites it)
    redo: bool = False                 # render again even if a usable take exists
    seed: int | None = None            # typed seed
    seed_mode: str = "auto"            # auto | new | same
    model: str | None = None
    loras: list[dict] | None = None
    steps: int | None = None
    prompt: str | list | None = None
    parent_take: int | None = None
    note: str = ""
    allow_missing_refs: bool = False   # render anyway: blank images / no audio ref
    size: str | None = None            # "WxH": render at this size, this run only
    # {shot: {"after", "pass"}}: continuity shots whose first frame is cut as the
    # render starts (refs.refresh_continuity's `live`; H3ContinuityFrame)
    continuity: dict | None = None
    # {shot: {"task", "take", "pass"}}: a final made from that shot's Seedance
    # draft (its BytePlus task id: the provider renders it at 1080p, as drawn)
    from_draft: dict | None = None
    target: str | None = None          # render on this video target, this run only
    allow_model_mismatch: bool = False  # render even if a model file is another family
    negative: str | None = None        # the negative prompt, this run only (negative_for)
    save_latent: bool | None = None    # keep the take's latent; None: latent_default
    # a dub track: the shot rendered for its sound only (VOICE_TARGET at
    # VOICE_SIZE unless asked otherwise; its voices cloned), its prompt asking
    # for the dialogue alone, kept in <episode>/dub/<shot>/ (takes.DUB_FOLDER)
    dub_track: bool = False
    # how a dub track's voices are made: "clone" (each speaker's voice_sample, as Ref2VA
    # does best) or "generate" (the model makes each voice from its `voice` line: a voice
    # sample made on the video model, cut from the dub track: docs/EDITOR.md)
    dub_voice: str = "clone"
    dub_line: str | None = None        # a dub track's words in place of the shot's (a voice sample's own line)
    dub_line_by: str | None = None     # ...the character who says them (its name, as the prompt has it)
    # frames of one take made again, the rest of its latent and its sound held
    # (range_latent): {"take": n, "first": frame, "last": frame}, and `prompt`
    # when those frames should ask something else than the take did. A take with
    # no latent on this model (another model's, an import) is encoded from its
    # video; `via: "frames"` asks for that anyway. The new take keeps the source's
    # frame count and sound
    redo_range: dict | None = None
    # how much of each character's sheet the loader sends (full, pair, face, body;
    # None or "auto": the shot's own), the prompt written to match (compile_panels)
    panel_mode: str | None = None


@dataclass
class Job:
    root: str
    pass_: str
    index: int
    shot: dict                         # the entry it renders (built, or retargeted)
    doc: dict                          # its shotlist (built, or the retarget's)
    folder: str | None
    action: str                        # render | redo | retry | overwrite | skip | busy | blocked | error | mismatch | missing_files
    take: int                          # predicted; reserve_take has the final say
    seed: int
    seed_source: str                   # stable | new | same | override | typed
    model: str                         # "" leaves the workflow's model alone
    loras: list[dict] | None           # None leaves the workflow's LoRA alone
    steps: int
    prompt: str | list
    overridden: list[str] = field(default_factory=list)
    override_stale: bool = False
    shot_hash: str = ""
    parent_take: int | None = None
    note: str = ""
    forced: bool = False               # take number given explicitly
    missing: list[dict] = field(default_factory=list)   # refs not on disk
    allow_missing: bool = False
    target: str = T.DEFAULT_TARGET                      # the video target's id
    recompiled: dict | None = None     # render anyway: the shot compiled without them
    missing_mode: str = ""             # render anyway: "recompiled" | "blank"
    missing_why: str = ""              # why it fell back to "blank"
    built_target: str = ""             # the target the build compiled it for
    notes: list[str] = field(default_factory=list)      # said in the sidecar
    inputs: dict = field(default_factory=dict)          # role -> name ComfyUI loads
    error: str = ""                    # action "error": why it can't be planned
    # files a target made for this take at stage_inputs (the ingredients
    # reference sheet), waiting for start_job to move them into the take:
    # [{"tmp", "suffix", "slot", "kind", "role"}]
    staged: list = field(default_factory=list)
    # a portable render's inputs (stage_portable): the name each file would
    # have had in ComfyUI's input folder -> the local file, which make_portable
    # turns into an upload
    input_files: dict = field(default_factory=dict)
    # a portable `continuous: latent` render: the take it continues, found when
    # its job starts (refs.chain_source: {"from", "latent", "video"}); its files
    # go up to SeriesmithChainLatent (make_portable)
    chain_from: dict | None = None
    # how the take's length is decided: "script" (the shotlist's), "estimate"
    # (`dur: model` rendered at the build's estimate) or "predicted" (the
    # model's duration head, `duration_head` the file ModelPatchLoader loads)
    length_source: str = "script"
    duration_head: str = ""
    duration_note: str = ""            # plan_duration's note (replaced on a re-plan)
    # check_models: each model param's check (targets.check_model), and
    # whether the request lets a mismatch render anyway
    allow_model_mismatch: bool = False
    model_checks: list = field(default_factory=list)
    model_notes: list = field(default_factory=list)     # check_models' notes (replaced on a re-check)
    mismatch_from: str = ""            # the action a "mismatch" job had before the check
    # resolve_models: the installed file each model param renders with
    # ({param: {"want", "using", "how", "tier"}}; {} when not resolved),
    # the required files that aren't installed (action "missing_files"),
    # and values that replace the shotlist's in the graph (a substitute text
    # encoder, the base preset's cfg / sampler)
    resolved: dict = field(default_factory=dict)
    missing_files: list = field(default_factory=list)
    values: dict = field(default_factory=dict)
    based: bool = False                # an accelerator is missing: the base preset renders
    steps_set: bool = False            # steps came from the request or overrides.json
    # (width, height) from the request or overrides.json, when not the shotlist's
    size: tuple | None = None
    # {"after", "pass"}: a continuity shot's first frame is cut when it starts
    continuity: dict | None = None
    # {"task", "take", "pass"}: this take is the 1080p final of that draft
    from_draft: dict | None = None
    target_source: str = ""            # request | override | script | episode | series | default
    # where the negative prompt comes from (negative_for): request | override |
    # negative.txt | series | preset, or "none" for a target without one
    negative_source: str = "none"
    # keep the take's latent beside it (<stem>.latent.safetensors) for an upscale
    # later: the request's choice, else latent_default; always False on a target
    # whose binding names no latent source (`saver.latent`)
    save_latent: bool = False
    dub_track: bool = False            # a dub track (RenderRequest.dub_track)
    # RenderRequest.redo_range with the take's kept latent as `latent`
    redo_range: dict | None = None
    # the shot's sound as overrides.json sets it (takes.shot_sound), rendered
    # with; a dub's source as its label says it
    sound: dict | None = None
    dub_label: str = ""

    @property
    def id(self) -> str:
        return self.shot["id"]

    @property
    def frames(self) -> int:
        return int(self.shot.get("length", 0))

    @property
    def runs(self) -> bool:
        return self.action not in ("skip", "busy", "blocked", "error", "mismatch",
                                   "missing_files")

    def missing_files_note(self) -> str:
        """Why resolve_models stopped the job ("" if it didn't)."""
        return "; ".join(TG.missing_message(m) for m in self.missing_files)

    @property
    def retargeted(self) -> bool:
        return bool(self.built_target) and self.built_target != self.target

    @property
    def width(self) -> int:
        if self.size:
            return int(self.size[0])
        return int(self.shot.get("width", self.doc.get("defaults", {}).get("width", 0)))

    @property
    def height(self) -> int:
        if self.size:
            return int(self.size[1])
        return int(self.shot.get("height", self.doc.get("defaults", {}).get("height", 0)))

    @property
    def fps(self) -> float:
        return float(self.shot.get("fps", self.doc.get("defaults", {}).get("fps", 24)))

    def missing_note(self) -> str:
        return ", ".join(f"{r['slot']} {r['path'] or '(none named)'}" for r in self.missing)

    def mismatch_note(self) -> str:
        """Why check_models stopped the job ("" if it didn't)."""
        return "; ".join(c["message"] for c in self.model_checks if c.get("block"))

    @property
    def no_anyway(self) -> list[dict]:
        """Missing refs the target can't render without, even when asked to
        render anyway (a ref slot with `anyway: false`: Wan 14B I2V's first
        frame). Their `why` says what to do instead."""
        return [r for r in self.missing if r.get("anyway") is False]

    def blocked_reason(self) -> str:
        """Why a blocked job isn't queued, as the CLI and routes say it."""
        hard = self.no_anyway
        if hard:
            return "; ".join(dict.fromkeys(r.get("why") or f"needs {r['slot']}" for r in hard))
        return ("missing refs: " + self.missing_note()
                + " (pass allow_missing_refs: true to render anyway)")


def check_video_target(target_id: str, root: str | None = None) -> str:
    """`target_id` if it names a video target, else TargetError naming the known
    ones. `root` is a show whose own targets count (Phase 12)."""
    TG.load_target(target_id, "video", root=root)
    return target_id


def effective_target(overrides: dict | None, shot_id: str, built: str,
                     requested: str | None = None, root: str | None = None) -> str:
    """The video target a shot's next render uses (target_choice)."""
    return target_choice(overrides, shot_id, built, requested, root)[0]


def target_choice(overrides: dict | None, shot_id: str, built: str,
                  requested: str | None = None, root: str | None = None) -> tuple[str, str]:
    """(the video target a shot's next render uses, where it comes from).

    Precedence: the request ("request") -> the shot's `target` in
    overrides.json ("override") -> the script's `target:` line or a profile's
    target, on the shot or its sequence ("script") -> the episode target in
    overrides.json ("episode") -> the series config's `series.target`
    ("series"), else the default ("default"). A shot on neither of the last
    two renders what its build compiled. Without `root` (the episode folder)
    the episode target and the sources past "override" aren't known: the
    build's target, source ""."""
    if requested:
        return requested, "request"
    t = T.shot_target(overrides or {}, shot_id)
    if t:
        return t, "override"
    if root is None:
        return built, ""
    series = series_target(root)
    script = script_targets(root)
    if script is not None and shot_id in script:
        st = script[shot_id]
    else:
        # no current shots.json to ask: a build target other than the series
        # config's can only have come from the script
        st = built if built != (series or TG.machine_default("video")) else None
    if st:
        return st, "script"
    ep = T.episode_target(overrides or {})
    if ep:
        return ep, "episode"
    return built, ("series" if series else "default")


def series_config(root: str) -> dict | None:
    """The series config beside the episode (or in its parent), parsed
    (None: none, or unreadable). Read once per load (targets.one_load: an
    episode's status asks for it for every shot); not to be changed."""
    return TG._scoped(("jobs.series_config", root), lambda: _series_config(root))


def _series_config(root: str) -> dict | None:
    p = P.series_config_path(root)
    if not p:
        return None
    cfg = T.read_json(p)
    return cfg if isinstance(cfg, dict) else None


LATENT_MODES = ("final", "always", "never")


def latent_default(root: str, pass_: str) -> bool:
    """Whether a render keeps its take's latent when the request doesn't say:
    the series config's `upscale.save_latents` ("final", the default: only the
    final pass is ever upscaled; "always"; "never")."""
    mode = ((series_config(root) or {}).get("upscale") or {}).get("save_latents", "final")
    if mode not in LATENT_MODES:
        mode = "final"
    return mode == "always" or (mode == "final" and pass_ == "final")


def series_target(root: str) -> str | None:
    """The series config's `series.target` (None: it sets none)."""
    t = ((series_config(root) or {}).get("series") or {}).get("target")
    return t if isinstance(t, str) and t else None


def series_backend(root: str) -> str | None:
    """The series config's `series.backend` (None: it sets none)."""
    b = ((series_config(root) or {}).get("series") or {}).get("backend")
    return b if isinstance(b, str) and b else None


def backend_kind(name: str) -> str:
    """"deployment:wan22_i2v" -> "deployment"; "local" -> "local"."""
    return name.split(":", 1)[0]


def backend_choice(overrides: dict | None, shot_id: str, target: "TG.Target",
                   requested: str | None = None, root: str | None = None
                   ) -> tuple[str, str, str]:
    """(the backend a shot's next render runs on, where that comes from, a
    note when a default didn't suit its target).

    Precedence, as for targets: the request ("request") -> the shot's
    `backend` in overrides.json ("override") -> the episode's
    (overrides.json "episode".backend: "episode") -> the series config's
    `series.backend` ("series") -> the target's first backend ("target").
    A bare "deployment" means this target's deployment ("deployment:<id>").
    Asked for by name (request, override) on a target that can't run there:
    ValueError. As a default (episode, series): the target's own first
    backend, with a note -- a series on local still renders its Router shots
    on Router."""
    ov = overrides or {}
    for name, source in ((requested, "request"), (T.shot_backend(ov, shot_id), "override"),
                         (T.episode_field(ov, "backend"), "episode"),
                         (series_backend(root) if root else None, "series")):
        if not name:
            continue
        if name == "deployment":
            name = f"deployment:{target.id}"
        if name == "api":
            name = own_backend(target)
        if backend_kind(name) in target.backends and (backend_kind(name) != "api"
                                                      or name == own_backend(target)):
            return name, source, ""
        if source in ("request", "override"):
            raise ValueError(f"{target.short} can't render on {name}: it runs on "
                             f"{', '.join(target.backends)}")
        own = own_backend(target)
        return own, "target", (f"{target.short} doesn't run on {name} (the {source}'s "
                               f"backend), so it renders on {own}")
    return own_backend(target), "target", ""


def own_backend(target: "TG.Target") -> str:
    """The name of the backend a target runs on when nothing says otherwise."""
    own = target.backends[0]
    if own == "deployment":
        return f"deployment:{target.id}"
    return f"api:{TG.service_of(target.spec)}" if own == "api" else own


_SCRIPT_TARGETS: dict = {}
_SCRIPT_ATTENTION: dict = {}


def script_attention(root: str) -> dict[str, str | None]:
    """{shot id: "spark" | "full" | ... | None}: a shot's `attention:`
    (ir.ATTENTIONS), from its line, its profile, its sequence's line or profile,
    else the series config's `series.attention`. {} when the story can't be read.
    Cached per file version, as script_targets."""
    sj = os.path.join(root, "shotlist", "shots.json")
    cfg_path = P.series_config_path(root)
    try:
        key = (os.path.normcase(os.path.abspath(root)), os.stat(sj).st_mtime_ns,
               os.stat(cfg_path).st_mtime_ns if cfg_path else None)
    except OSError:
        return {}
    if key in _SCRIPT_ATTENTION:
        return _SCRIPT_ATTENTION[key]
    out: dict = {}
    try:
        from seriesmith.core import ir
        with open(sj, encoding="utf-8") as fh:
            story = ir.Episode.loads(fh.read())
        cfg = (T.read_json(cfg_path) or {}) if cfg_path else {}
        profiles = TG.series_profiles(cfg)
        default = ir.attention_of(cfg.get("series") or {})
        for sq in story.sequences:
            seq = {"id": sq.id, "profile": sq.profile, "attention": sq.attention}
            for s in sq.shots:
                shot = {"id": s.id, "profile": s.profile, "attention": s.attention}
                out[s.id] = TG.layered(TG.render_layers(cfg, seq, shot, profiles), "attention", default)
    except Exception:
        out = {}
    _SCRIPT_ATTENTION.clear()
    _SCRIPT_ATTENTION[key] = out
    return out


def shot_attention(job: "Job") -> str | None:
    """The job's shot's `attention:` (script_attention), or None: the target's own."""
    return script_attention(job.root).get(job.id)



def script_targets(root: str) -> dict[str, str | None] | None:
    """{shot id: the target the script gives it (a `target:` line or a
    profile's target, on the shot or its sequence), or None} from
    shotlist/shots.json and the series config's profiles; None when they
    can't be read. Cached per file version."""
    sj = os.path.join(root, "shotlist", "shots.json")
    try:
        key = (os.path.normcase(os.path.abspath(root)), os.stat(sj).st_mtime_ns)
    except OSError:
        return None
    cfg_path = P.series_config_path(root)
    try:
        key += (os.stat(cfg_path).st_mtime_ns,) if cfg_path else (None,)
    except OSError:
        key += (None,)
    if key in _SCRIPT_TARGETS:
        return _SCRIPT_TARGETS[key]
    out = None
    try:
        from seriesmith.core import ir
        with open(sj, encoding="utf-8") as fh:
            story = ir.Episode.loads(fh.read())
        cfg = (T.read_json(cfg_path) or {}) if cfg_path else {}
        profiles = TG.series_profiles(cfg)
        out = {}
        for sq in story.sequences:
            seq = {"id": sq.id, "profile": sq.profile, "target": sq.target}
            for s in sq.shots:
                shot = {"id": s.id, "profile": s.profile, "target": s.target}
                out[s.id] = TG.layered(TG.render_layers(cfg, seq, shot, profiles), "target")
        # a continuous shot the build moved to its target's partner (`continuous:
        # first` on Ref2VA, FastH3 Omni or Singularity goes to their FL2VA): the
        # script's target, as the build reads it
        try:
            routed = TG.shot_targets(story, cfg)
        except ValueError:
            routed = {}
        for sid, st in out.items():
            if st and routed.get(sid) and routed[sid] != st:
                out[sid] = routed[sid]
    except Exception:
        out = None
    _SCRIPT_TARGETS.clear()                      # one episode's worth is enough
    _SCRIPT_TARGETS[key] = out
    return out


def built_values(shot: dict, dflt: dict) -> tuple[str, list[dict] | None, int]:
    """(model, LoRA list, steps) a shotlist entry renders with before any
    override: the entry's, else its shotlist's `defaults`. The LoRA list is
    None when neither names one (the workflow's LoRA is left alone)."""
    model = shot.get("model") or dflt.get("model", "")
    if "loras" in shot:                                # a profile's list
        loras = [dict(lo) for lo in shot["loras"]]
    else:
        built_lora = shot.get("lora") or dflt.get("lora", "")
        loras = parse_lora(built_lora) if built_lora else None
        if loras is None and isinstance(dflt.get("loras"), list):
            # a preset that names a LoRA per stage (Wan 2.2 14B's turbo pair)
            loras = [dict(lo) for lo in dflt["loras"]]
    return model, loras, int(shot.get("steps", dflt.get("steps", 4)))


def _held_dub_length(built_target, target, built: dict, shot: dict, notes: list) -> dict:
    """A held picture's dub track, no longer than the hold. A model's grid rounds a length up
    (H3: 17k+5 frames, so a 96-frame hold asks for 107) and the model paces the line to fill it,
    so it would run past the hold's end: here it's rounded down onto the grid instead."""
    from seriesmith import hold as H
    if not H.is_hold(built_target):
        return shot
    want, have = int(built.get("length") or 0), int(shot.get("length") or 0)
    tmpl = target.template
    if not want or have <= want or want < tmpl.base:
        return shot
    fit = tmpl.step * ((want - tmpl.base) // tmpl.step) + tmpl.base
    secs = float(built.get("duration") or 0) * fit / want     # the hold's seconds per frame
    notes.append(f"the dub track is {fit} frames, inside the hold's {want} "
                 f"({target.short} renders {tmpl.step}k+{tmpl.base})")
    return {**shot, "length": fit, **({"duration": round(secs, 3)} if secs else {})}


def _drop_gray_card(root: str, sid: str, target) -> None:
    """A storyboard stand-in's gray card (core/board.gray_card) is only ever for the hold target.
    On any other model it would be a first frame nobody chose, so the shot goes back to having
    none, whichever way its model was changed."""
    from seriesmith import hold as H
    from seriesmith.core import board as BD
    if H.is_hold(target):
        return
    path = os.path.join(root, "refs", "shots", T.safe_id(sid), "first.png")
    card = BD.gray_card()
    try:
        if os.path.getsize(path) != len(card):
            return
        with open(path, "rb") as fh:
            if fh.read() != card:
                return
        os.remove(path)
    except OSError:
        pass


def plan_job(root: str, pass_: str, doc: dict, index: int, req: RenderRequest,
             overrides: dict | None = None, folder: str | None = None,
             rng: random.Random | None = None) -> Job:
    if req.dub_track:
        # a dub track: on the voice model at a size too small to matter, always
        # a new one, in the shot's dub folder
        req = _replace(req, target=req.target or dub_target(root), size=req.size or VOICE_SIZE,
                       redo=True)
        folder = T.DUB_FOLDER
    built = doc["shots"][index]
    sid = built["id"]
    built_target = shotlist_target(doc)
    target_id, target_source = target_choice(overrides, sid, built_target.id, req.target, root)
    shot, sdoc, notes, error = built, doc, [], ""
    if target_id != built_target.id:
        # retarget: this shot's IR compiled for the other target, now
        try:
            sdoc, shot = retarget(root, pass_, doc, built, target_id)
            if BEHIND in sdoc:
                notes.append(sdoc[BEHIND])
                sdoc = {k: v for k, v in sdoc.items() if k != BEHIND}
        except Exception as e:
            error = f"can't render {sid} on {target_id}: {e}"
    dflt = sdoc.get("defaults", {})
    target = TG.load_target(target_id, "video", root=root) if not error else built_target
    ov = T.shot_override(overrides or {}, sid, pass_, target.id)
    shot_hash = story_hash(shot)
    if req.panel_mode and req.panel_mode != "auto" and not error:
        shot = with_panels(root, pass_, target, shot, req.panel_mode, notes)

    takes = T.list_takes(root, pass_, sid, folder)
    # a take made on another target doesn't count as done: retargeting a shot
    # renders it anew (its number still follows the last take)
    here = [t for t in takes
            if ((t.sidecar or {}).get("target") or built_target.id) == target.id]
    usable = [t for t in here if t.usable]
    queued = [t for t in takes if t.status == "queued"]
    last = takes[-1].take if takes else 0
    if req.take:
        take, action = req.take, ("overwrite" if any(t.take == req.take for t in takes)
                                  else "render")
    elif queued and not req.redo:
        take, action = queued[-1].take, "busy"
    elif usable and not req.redo:
        take, action = usable[-1].take, "skip"
    else:
        take = last + 1
        action = "redo" if usable else ("retry" if here else "render")

    overridden, explicit = [], set()

    def pick(name, built_value, from_req):
        """request beats override beats built"""
        if from_req is not None:
            explicit.add(name)
            return from_req
        if name in ov:
            overridden.append(name)
            explicit.add(name)
            return ov[name]
        return built_value

    if target.id != built_target.id and (
            "prompt" in ov
            or "prompt" in T.shot_override(overrides or {}, sid, pass_, built_target.id)):
        # a prompt written for one model isn't a prompt for another: the
        # retargeted shot renders its new target's own prompt
        ov = {k: v for k, v in ov.items() if k != "prompt"}
        notes.append(f"the prompt override was ignored: {sid} is retargeted from "
                     f"{built_target.id} to {target.id}")

    # A shot missing a reference fails in the loader. Unless the caller says to
    # render anyway, don't queue it at all; rendering anyway, let the target
    # write the shot without those refs when it can.
    _drop_gray_card(root, sid, target)
    missing = missing_refs(root, sdoc, shot)
    if (req.continuity or {}).get(sid):
        # its first frame is cut from the shot before as its render starts
        # (refs.refresh_continuity's `live`, runner.enqueue_render): not there yet
        # is not missing (a held end shot after a shot rendering in this run)
        missing = [r for r in missing if r.get("role") != "first"]
    sound = None if req.dub_track else T.shot_sound(overrides or {}, sid)
    if sound and sound["mode"] == "dub" and sound["dub"]["from"] != "track":
        # dubbed to a take's or a dub track's sound: the speakers' samples
        # (a clone's) and the recording aren't heard
        missing = [r for r in missing if r.get("kind") != "audio"]
    # a ref the target can't do without (`anyway: false`) blocks even then
    anyway = req.allow_missing_refs and not any(r.get("anyway") is False for r in missing)
    recompiled, missing_mode, missing_why = None, "", ""
    if missing and anyway and action not in ("skip", "busy"):
        recompiled, missing_why = recompile_without(root, pass_, sdoc, shot, missing)
        missing_mode = "recompiled" if recompiled is not None else "blank"
    source = recompiled or shot

    built_model, built_loras, built_steps = built_values(shot, dflt)
    model = pick("model", built_model, req.model)
    loras = pick("loras", built_loras, req.loras)
    steps = int(pick("steps", built_steps, req.steps))
    if steps != built_steps and not target.binding.specs("steps"):
        notes.append(f"steps {steps} is recorded but not used: {target.short} has no steps "
                     f"setting (its sampling schedule is fixed in the workflow)")
    prompt = pick("prompt", source.get("prompt", ""), req.prompt)
    size = None
    want_size = pick("size", None, req.size)
    if want_size:
        try:
            size = run_size(target, want_size, notes)
        except ValueError as e:
            error = error or f"size {want_size}: {e}"
        built_size = (int(source.get("width", dflt.get("width", 0))),
                      int(source.get("height", dflt.get("height", 0))))
        if size == built_size:
            size = None
    values: dict = {}
    negative_source = "none"
    if target.binding.specs("negative"):
        # request -> shot override -> negative.txt -> series config -> preset
        preset_neg = source.get("negative", dflt.get("negative"))
        neg, negative_source = negative_for(root, preset_neg, ov.get("negative"), req.negative)
        if negative_source == "override":
            overridden.append("negative")
        if negative_source != "preset":
            values["negative"] = neg
    if ov.get("model_low") and target.binding.specs("model_low"):
        # the low noise model of a two-stage target, like `model`
        values["model_low"] = ov["model_low"]
        overridden.append("model_low")
    if shot.get("audio_note"):
        notes.append(shot["audio_note"])
    length_source = "estimate" if shot.get("length_estimated") else "script"
    if shot.get("length_estimated") and not shot.get("duration_predict"):
        notes.append(f"`dur: model` rendered at the estimate, {estimate_seconds(sdoc, shot)} s: "
                     f"{target.short} can't predict a shot's length")

    # seed: typed > pinned in overrides > (same | new | first take: built)
    built_seed = int(shot.get("seed", 0))
    # a take queued while another of this shot's waits or runs: that one has the
    # built seed, so this one gets its own (else the two render the same)
    pending = any(t.status == "queued" for t in here)
    if req.seed is not None:
        seed, source = int(req.seed), "typed"
    elif "seed" in ov and req.seed_mode != "new":
        seed, source = int(ov["seed"]), "override"
        overridden.append("seed")
    elif req.seed_mode == "same":
        seed, source = built_seed, "same"
    elif req.seed_mode == "new" or (req.seed_mode == "auto" and (action == "redo" or pending)):
        seed, source = (rng or random.SystemRandom()).getrandbits(NEW_SEED_BITS), "new"
    else:
        seed, source = built_seed, "stable"

    save_latent = (req.save_latent if req.save_latent is not None
                   else latent_default(root, pass_))
    if save_latent and not target.binding.saver.get("latent"):
        if req.save_latent:
            notes.append(f"no latent is kept: {target.short} doesn't say where its latent comes from")
        save_latent = False

    base_hash = ov.get("base_hash")
    if missing and not anyway and action not in ("skip", "busy"):
        action = "blocked"
    if error and action not in ("skip", "busy"):
        action = "error"
    job = Job(root=root, pass_=pass_, index=index, shot=shot, doc=sdoc, folder=folder,
               action=action, take=take, seed=seed, seed_source=source, model=model,
               loras=None if loras is None else [dict(l) for l in loras],
               steps=steps, prompt=prompt, forced=bool(req.take),
               overridden=sorted(set(overridden)),
               override_stale=bool(base_hash) and base_hash != shot_hash,
               shot_hash=shot_hash, parent_take=req.parent_take, note=req.note,
               missing=missing, allow_missing=req.allow_missing_refs, target=target.id,
               recompiled=recompiled, missing_mode=missing_mode, missing_why=missing_why,
               built_target=built_target.id, notes=notes, error=error,
               length_source=length_source, allow_model_mismatch=req.allow_model_mismatch,
               steps_set="steps" in explicit, target_source=target_source,
               values=values, negative_source=negative_source, save_latent=save_latent,
               size=size, continuity=(req.continuity or {}).get(sid),
               from_draft=(req.from_draft or {}).get(sid), dub_track=req.dub_track)
    if req.redo_range and job.runs:
        plan_range(job, req.redo_range, takes)
    if req.dub_track and job.runs:
        apply_sound(job, {"mode": "generate" if req.dub_voice == "generate" else "clone"})
        job.shot = _held_dub_length(built_target, target, built, job.shot, job.notes)
        if job.recompiled:
            job.recompiled = _held_dub_length(built_target, target, built, job.recompiled, [])
        job.prompt = voice_only_prompt(job.prompt)
        if req.dub_line:
            said_instead(job, target, req.dub_line, req.dub_line_by)
        job.notes.append(f"a dub track: the shot rendered for its sound only, at "
                         f"{job.width}x{job.height}, kept apart from its takes")
    elif sound and job.runs:
        apply_sound(job, sound)
    return job


# A dub track: the shot rendered on H3 Ref2VA (its voices cloned from their
# samples, as Ref2VA does best) at a size too small to see, for its sound.
# Measured live 2026-10-28 (Dean ep01 sh025, one seed): 1344x768 down to 32x32
# all said the line word for word (Whisper) in the speaker's voice; 64x64 the
# loudest without clipping; about 15 s a take once H3 is loaded.
VOICE_TARGET = TG.DEFAULT_DUB_TARGET
VOICE_SIZE = "64x64"


def dub_target(root: str) -> str:
    """The model a dub track renders on when the request names none: the voice model
    (the editor's episode choice, else the series config's refs.voice_target) when it's
    a video target that renders one, else VOICE_TARGET (TG.dub_target)."""
    try:
        chosen = T.episode_field(T.load_overrides(root), "voice_target")
        return TG.dub_target(series_config(root) or {}, chosen)
    except (ValueError, OSError):
        return VOICE_TARGET
VOICE_SOUND = ("Only the spoken dialogue, recorded close and dry: no room tone, ambience, "
               "effects or music.")


def voice_only_prompt(prompt):
    """An H3 prompt's sound fields (in one text, or a section each in a list)
    made to ask for the dialogue alone (a dub track); any other prompt as it is."""
    if isinstance(prompt, list):
        return [voice_only_prompt(x) for x in prompt]
    if not isinstance(prompt, str):
        return prompt
    out = re.sub(r"(?m)^(overall_soundscape:).*$", lambda m: f"{m.group(1)} {VOICE_SOUND}", prompt)
    return re.sub(r"(?m)^(non_diegetic_music:).*$", lambda m: f"{m.group(1)} N/A", out)


DIALOGUE = re.compile(r"<d>(\[[^\]<]*\]\s*)?(.*?)</d>", re.S)
# a speaker's tag and its delivery before "says" ("(S1), gasping, says, <d>"): a voice sample's is plain
DELIVERY = re.compile(r"(\(S\d+\))(?:,[^<]*?)?(\s*says,\s*<d>)")
PLAIN = ", in a calm, natural, everyday speaking voice,"


def said_instead(job: Job, target, words: str, name: str | None = None) -> None:
    """A dub track saying `words` in place of the shot's lines (a voice sample): the prompt's
    first spoken line has them, said plainly (its delivery note "in a calm, natural, everyday
    speaking voice", whatever the shot's was: a sample is the character's ordinary voice, each
    shot's note colours it when the shot clones it), any other line is dropped, and the track is
    as long as they take to say (a second's air, on the model's grid). `name`: the character whose
    line it is (its <Subject N> in the prompt), else the first who speaks."""
    from seriesmith.targets.audio.common import spoken_seconds
    words = " ".join(words.split())
    seen = []
    flat = json.dumps(job.prompt)
    m = re.search(r"<Subject (\d+)> is " + re.escape(name) + r"\b", flat) if name else None
    who = f"<Subject {m.group(1)}>" if m else None

    def line(text: str) -> str | None:
        """A text line with a spoken line in it: the character's first said plainly with `words`,
        every other gone."""
        if "<d>" not in text:
            return text
        if seen or (who and not text.lstrip().startswith(who)):
            return None
        seen.append(1)
        text = DIALOGUE.sub(lambda m: f"<d>{m.group(1) or ''}{words}</d>", text, count=1)
        return DELIVERY.sub(lambda m: m.group(1) + PLAIN + m.group(2), text, count=1)

    def walk(p):
        if isinstance(p, list):
            return [walk(x) for x in p]
        if not isinstance(p, str):
            return p
        return "\n".join(x for x in (line(t) for t in p.split("\n")) if x is not None)
    job.prompt = walk(job.prompt)
    if not seen:
        raise ValueError(f"{job.id}'s prompt has no spoken line to say {words!r} in its place")
    fps = job.fps or 24.0
    frames = target.template.snap(max(1, round((spoken_seconds(words) + 1.0) * fps)))
    for k in ("shot", "recompiled"):              # rendering anyway, the recompile is what's read
        if getattr(job, k):
            setattr(job, k, {**getattr(job, k), "length": frames, "duration": round(frames / fps, 3)})
    job.notes.append(f"says {words!r} in place of its lines, {frames} frames")


def parse_size(v) -> tuple[int, int]:
    """(width, height) from "1344x768" or [1344, 768]; ValueError otherwise."""
    if isinstance(v, (list, tuple)) and len(v) == 2:
        w, h = v
    else:
        m = re.fullmatch(r"\s*(\d+)\s*[xX×]\s*(\d+)\s*", str(v or ""))
        if not m:
            raise ValueError(f"{v!r} is not a size like 1344x768")
        w, h = m.groups()
    w, h = int(w), int(h)
    # 32: H3's own floor (its nodes take 32 to 16384 in steps of 32); a
    # target's template still decides what it renders (run_size)
    if not (32 <= w <= 8192 and 32 <= h <= 8192):
        raise ValueError(f"{w}x{h}: each side 32 to 8192")
    return w, h


def run_size(target, v, notes: list | None = None) -> tuple[int, int]:
    """A requested render size made legal for `target` (its template's grid and
    maximum): a target that snaps says so in `notes`; one that doesn't raises
    ValueError naming the nearest legal size."""
    w, h = parse_size(v)
    fw, fh = target.template.fit_size(w, h)
    if (fw, fh) != (w, h) and notes is not None:
        notes.append(f"size {w}x{h} snapped to {fw}x{fh} for {target.short}")
    return fw, fh


# ---------------------------------------------------------------------------
# negatives: request -> shot override -> negative.txt -> series config -> preset
# ---------------------------------------------------------------------------

NEGATIVE_FILE = "negative.txt"
NEGATIVE_SOURCES = ("request", "override", "negative.txt", "series", "preset", "none")


def episode_negative(root: str) -> str | None:
    """The episode's negative.txt (stripped), or None without one (or empty)."""
    try:
        with open(os.path.join(root, NEGATIVE_FILE), encoding="utf-8-sig") as fh:
            text = fh.read().strip()
    except OSError:
        return None
    return text or None


def negative_for(root: str, preset_value, override=None, requested=None,
                 series_cfg: dict | None = None) -> tuple[str, str]:
    """(the negative prompt, where it comes from) for a target that takes one:
    the request's ("request"), else the shot's override ("override"), else
    the episode's negative.txt ("negative.txt"), else the series config's
    `negative` ("series"), else the target preset's ("preset"). A value of
    None is unset; "" is an explicit empty negative."""
    if requested is not None:
        return str(requested), "request"
    if override is not None:
        return str(override), "override"
    ep = episode_negative(root)
    if ep is not None:
        return ep, "negative.txt"
    cfg = series_cfg if series_cfg is not None else series_config(root)
    sv = (cfg or {}).get("negative")
    if isinstance(sv, str) and sv.strip():
        return sv.strip(), "series"
    return ("" if preset_value is None else str(preset_value)), "preset"


def negative_note(cfg, source: str) -> str:
    """The take note for a negative set above the preset that can't bite: at
    cfg <= 1 there is no unconditioned branch to push away from ("" when
    cfg > 1, or the negative is the preset's)."""
    try:
        c = float(cfg)
    except (TypeError, ValueError):
        return ""
    if source == "preset" or c > 1.0:
        return ""
    return (f"the negative prompt (from the {source}) has no effect at cfg {c:g}: "
            f"a turbo / distilled model samples without guidance")


def estimate_seconds(doc: dict, shot: dict) -> str:
    """A shot's built length in seconds, as notes print it ("5.04")."""
    fps = float(shot.get("fps", doc.get("defaults", {}).get("fps", 24)) or 24)
    return f"{int(shot.get('length', 0)) / fps:.2f}"


def episode_story(root: str):
    """(the story IR from shotlist/shots.json, the series config) of a built
    episode. The series config is looked up as edit does: the episode
    folder, then its parent."""
    from seriesmith.core import ir
    from seriesmith.core.series_config import load_series_config
    with open(os.path.join(root, "shotlist", "shots.json"), encoding="utf-8") as fh:
        story = ir.Episode.loads(fh.read())
    p = P.series_config_path(root)
    if p:
        return story, load_series_config(p)
    raise FileNotFoundError(f"no series.json in {root} or its parent folder")


BEHIND = "_build_behind"                # retarget's note, taken off the doc by plan_job


def retarget(root: str, pass_: str, doc: dict, shot: dict, target_id: str,
             cache: dict | None = None) -> tuple[dict, dict]:
    """(shotlist doc, entry) of `shot` compiled for `target_id` from
    shotlist/shots.json and the series config, as a build that put the shot on
    that target would write it. When the shot's own target, compiling the same
    IR, no longer gives exactly the built entry (the series config or
    seriesmith changed since the build; the script's IR is the build's own),
    it still compiles, and the doc says so (`BEHIND`: a note for the take).
    `cache` (a dict) keeps the result per (pass, shot, target) for callers
    that ask about many shots."""
    key = (pass_, shot["id"], target_id)
    if cache is not None and key in cache:
        hit = cache[key]
        if isinstance(hit, Exception):
            raise hit
        return hit
    try:
        new = TG.load_target(target_id, "video", root=root)
        # read once for all the shots asked about: an episode's status asks for each
        read = ("episode_story", root)
        if cache is None or read not in cache:
            got = episode_story(root)
            if cache is not None:
                cache[read] = got
        else:
            got = cache[read]
        story, series_cfg = got
        if not any(s.id == shot["id"] for s in story.shots()):
            raise ValueError(f"{shot['id']} is not in shots.json (rebuild the episode)")
        now, _ = shotlist_target(doc).compile_episode(story, series_cfg, pass_,
                                                      only={shot["id"]})
        rdoc, _ = new.compile_episode(story, series_cfg, pass_, only={shot["id"]})
        if [shot] != now["shots"]:
            # it used to refuse ("rebuild the episode"): an update to a target's
            # compile made every shot built before it refuse to retarget,
            # though its script hadn't changed (a voice take, 2026-10-28)
            rdoc[BEHIND] = (f"{shot['id']}'s build is older than the series config or "
                            f"seriesmith: compiled for {target_id} as they are now "
                            f"(rebuild to make them agree)")
        out = (rdoc, rdoc["shots"][0])
    except Exception as e:
        if cache is not None:
            cache[key] = e
        raise
    if cache is not None:
        cache[key] = out
    return out


def current_entry(root: str, pass_: str, doc: dict, shot: dict, target_id: str | None,
                  cache: dict | None = None) -> tuple[dict, dict] | None:
    """(doc, entry) a render on `target_id` would use now: the built one on
    its own target, else the retarget (None if it can't be compiled)."""
    if not target_id or target_id == shotlist_target(doc).id:
        return doc, shot
    try:
        return retarget(root, pass_, doc, shot, target_id, cache)
    except Exception:
        return None


def with_panels(root: str, pass_: str, target, shot: dict, mode: str,
                notes: list[str]) -> dict:
    """`shot` written for `mode` of each sheet (RenderRequest.panel_mode) when
    its target can write it so; else `shot` as it is, with a note: the loader
    still sends those panels, under the prompt the shot was built with."""
    if shot.get("panel_mode") == mode:
        return shot
    if not target.supports("compile_panels"):
        notes.append(f"panel mode {mode}: {target.id} doesn't write its prompt for it; "
                     f"the loader sends those panels under the built prompt")
        return shot
    try:
        story, series_cfg = episode_story(root)
        return target.compile_panels(story, series_cfg, pass_, shot, mode)
    except Exception as e:
        notes.append(f"panel mode {mode}: the prompt stays as built ({e})"[:400])
        return shot


def recompile_without(root: str, pass_: str, doc: dict, shot: dict,
                      missing: list[dict]) -> tuple[dict | None, str]:
    """(the shot recompiled without the `missing` refs, "") when the shot's
    target can write it that way and the build is current; else (None, why)."""
    t = shotlist_target(doc)
    if not t.supports("compile_without"):
        return None, f"{t.id} can't write a shot without its references"
    try:
        story, series_cfg = episode_story(root)
        return t.compile_without(story, series_cfg, pass_, shot, missing), ""
    except Exception as e:                                # fall back to grey stand-ins
        return None, f"{e.__class__.__name__}: {e}"[:400]


def plan_episode(root: str, pass_: str, reqs: dict[str, RenderRequest] | None = None,
                 default: RenderRequest | None = None, folder: str | None = None,
                 only: set[str] | None = None) -> list[Job]:
    """A Job per shot (or per shot in `only`), in script order, whichever
    target's shotlist holds it."""
    ov = T.load_overrides(root)
    jobs = []
    for doc, i in episode_shots(root, pass_):
        s = doc["shots"][i]
        if only and s["id"] not in only:
            continue
        req = (reqs or {}).get(s["id"]) or copy.copy(default or RenderRequest(s["id"]))
        req.shot_id = s["id"]
        jobs.append(plan_job(root, pass_, doc, i, req, ov, folder))
    return jobs
# ---------------------------------------------------------------------------
# starting and finishing
# ---------------------------------------------------------------------------

def frozen_shotlist(job: Job) -> dict:
    """A complete one-shot shotlist: what the loader reads for this take."""
    # rendering anyway, the target's recompile of the shot without the refs
    shot = copy.deepcopy(job.recompiled or job.shot)
    shot["seed"] = job.seed
    shot["steps"] = job.steps
    shot["prompt"] = copy.deepcopy(job.prompt)
    if job.size:
        shot["width"], shot["height"] = job.size
    if job.model:
        shot["model"] = job.model
    if job.loras is not None:
        shot["loras"] = copy.deepcopy(job.loras)
        shot.pop("lora", None)
    # a substitute file, or the base preset's settings (resolve_models)
    shot.update(copy.deepcopy(job.values))
    if job.missing and job.allow_missing:
        # the loader substitutes a blank image for a missing picture and drops
        # a missing audio reference, instead of failing
        shot["missing_refs"] = "blank"
    doc = {k: copy.deepcopy(v) for k, v in job.doc.items() if k != "shots"}
    doc["target"] = job.target
    doc["shots"] = [shot]
    return doc


def ref_slots(doc: dict, shot: dict) -> list[dict]:
    """Every reference the loader will read for `shot`: {slot, kind ("image" |
    "audio"), path, subject?}. Paths as the shotlist writes them (relative to
    the episode unless absolute); an empty path means the series config names none.
    The slots are the target's recipe (H3: Picture 1-3 subjects, Picture 4 the
    plate, Audio 1-3)."""
    return shotlist_target(doc).ref_slots(doc, shot)


def missing_refs(root: str, doc: dict, shot: dict) -> list[dict]:
    """The references `shot` needs that aren't on disk (see ref_slots). An
    `optional` one (an LTX keyframe) is never missing: without it the shot
    renders without that conditioning."""
    return [r for r in ref_slots(doc, shot) if not r.get("optional")
            and (not r["path"] or not os.path.isfile(_abs(root, r["path"])))]


def ref_files(job: Job) -> list[dict]:
    """Every reference file the loader will read, with its sha1."""
    out = ref_slots(job.doc, job.shot)
    for r in out:
        p = r["path"]
        r["sha1"] = T.file_sha1(_abs(job.root, p)) if p else None
    return out


def _dub_lines_field(job: Job) -> dict:
    """Which takes of its lines a take dubbed to its lines was rendered to."""
    if ((job.sound or {}).get("dub") or {}).get("from") != "line":
        return {}
    from seriesmith import lines as LN
    return {"dub_lines": LN.shot_sound_id(job.root, job.id)}


def _mapping_fields(job: Job) -> dict:
    """What a take remembers of its prompt's template, when the model has one of its own."""
    now = TP.signature(job_target(job))
    return {"mapping_hash": now, "shot_bare_hash": bare_hash(job.shot)} if now else {}


def sidecar_for(job: Job) -> dict:
    d = job.doc.get("defaults", {})
    notes = list(job.notes)
    if job.negative_source not in ("none", "preset"):
        cfg = job.values.get("cfg", (job.recompiled or job.shot).get("cfg", d.get("cfg")))
        n = negative_note(cfg, job.negative_source)
        if n and n not in notes:
            notes.append(n)
    return {
        "target": job.target, "status": "queued", "queued": T.now(),
        "comfy_prompt_id": None,
        "seed": job.seed, "seed_source": job.seed_source,
        "model": job.model, "loras": job.loras, "steps": job.steps,
        "width": job.width,
        "height": job.height,
        "length": job.frames,
        # the frame rate the take is rendered and saved at (the target's: Wan
        # 14B renders 16 fps in a 24 fps episode; assemble converts)
        "fps": job.fps,
        # predicted: `length` is the build's estimate, the saver's `frames` the truth
        "length_source": job.length_source,
        "shot_hash": job.shot_hash,
        "preset_hash": preset_hash(job.doc, job.shot),
        **laid_fields(job.root, job.shot),
        "overrides": job.overridden, "override_stale": job.override_stale,
        "parent_take": job.parent_take, "note": job.note,
        "refs": ref_files(job),
        "missing_refs": [r["slot"] for r in job.missing] if job.allow_missing else [],
        # only when rendering anyway, so every other sidecar is as it was
        **({"missing_mode": job.missing_mode} if job.missing_mode else {}),
        **({"missing_note": job.missing_why} if job.missing_why else {}),
        # only when there is something to say, likewise
        **({"built_target": job.built_target} if job.retargeted else {}),
        # the model's prompt is written its own way
        **_mapping_fields(job),
        **({"inputs": dict(job.inputs)} if job.inputs else {}),
        # its first frame is cut again when it starts (the node fills in `continuity`)
        **({"continuity_after": dict(job.continuity)} if job.continuity else {}),
        # made from a draft: the provider rendered that draft at 1080p
        **({"from_draft": dict(job.from_draft)} if job.from_draft else {}),
        # continuous: latent: the render held this many frames of the previous
        # take at its head, trimmed off (the node fills in `continued_from`)
        **({"hold": int((job.recompiled or job.shot)["hold"])}
           if (job.recompiled or job.shot).get("hold") else {}),
        **({"notes": notes} if notes else {}),
        # a hosted model decides what a seed means: this take can't be made
        # again by rendering the same settings (only said when so)
        **({"reproducible": False} if not job_target(job).reproducible else {}),
        # where the negative prompt came from (a target that takes one)
        **({"negative_source": job.negative_source} if job.negative_source != "none" else {}),
        # which installed file each model param used (resolve_models)
        **({"resolved": copy.deepcopy(job.resolved)} if job.resolved else {}),
        **({"base": True} if job.based else {}),
        # asked for; the saver records the file itself as `latent`
        **({"save_latent": True} if job.save_latent else {}),
        # a dub track; the sound overrides.json set (a dub's source), which the
        # take is stale against when it changes
        **({"dub_track": True} if job.dub_track else {}),
        **({"dub_voice": "generate"} if job.dub_track and (job.sound or {}).get("mode") == "generate" else {}),
        **({"sound": dict(job.sound)} if job.sound else {}),
        **_dub_lines_field(job),
        **({"redo_range": {k: job.redo_range[k] for k in ("take", "first", "last", "via")}}
           if job.redo_range else {}),
    }


def range_spec(t: "TG.Target") -> dict | None:
    """How `t` makes frames of a take again: target.json's `range` (LTX-2: two stages),
    else its `continuous.latent` (H3's family: one sampler, its grid)."""
    if t.spec.get("range"):
        return t.spec["range"]
    latent = (t.spec.get("continuous") or {}).get("latent")
    return {"grid": "h3", "sampler": latent["sampler"]} if latent else None


def plan_range(job: Job, asked: dict, takes: list) -> None:
    """A re-render of frames of a take: the take must have kept its latent, on
    this model, and the range must be inside it."""
    src = next((t for t in takes if t.take == asked["take"]), None)
    if src is None or not src.usable:
        job.error = f"no usable take {asked['take']} of {job.shot['id']} to re-render frames of"
        return
    if not range_spec(job_target(job)):
        job.error = f"{job.target} can't make frames of a take again"
        return
    made_on = (src.sidecar or {}).get("target") or job.built_target
    same_model = made_on == job.target
    via_frames = asked.get("via") == "frames" or not same_model or not os.path.isfile(src.paths.latent)
    if via_frames and not os.path.isfile(src.paths.mp4):
        job.error = f"take {src.take} has no video to encode"
        return
    length = int((src.sidecar or {}).get("frames") or (src.sidecar or {}).get("length") or 0)
    first, last = int(asked["first"]), int(asked["last"])
    if not 0 <= first <= last or (length and last >= length) or (not length and last >= job.frames):
        job.error = f"frames {first}-{last} aren't inside take {src.take} ({length} frames)"
        return
    made = (length, (src.sidecar or {}).get("width"), (src.sidecar or {}).get("height"))
    if via_frames and not length:
        job.error = f"take {src.take} doesn't say how many frames it has"
        return
    if length:
        # the take's own size and length, whatever the shot says now, as near as this
        # model's grids allow: its frames rounded up for sampling and trimmed back after
        fps = float((src.sidecar or {}).get("fps") or job.fps)
        if abs(fps - float(job.fps)) > 0.01:
            job.error = (f"take {src.take} is {length} frames at {fps:g} fps; {job.target} renders "
                         f"at {float(job.fps):g} fps")
            return
        template = job_target(job).template
        try:
            if made[1] and made[2]:
                job.size = template.fit_size(int(made[1]), int(made[2]))
            grid = template.snap(length)
        except ValueError as e:
            job.error = str(e)
            return
        # (the loader works its length out from `duration`)
        fitted = {"length": grid, "duration": length / float(job.fps)}
        job.shot = {**job.shot, **fitted}
        if job.recompiled:
            job.recompiled = {**job.recompiled, **fitted}
        if grid != length:                               # its latent wouldn't be this take's
            job.save_latent = False
    # the new frames sit between the held ones, so they ask what the take asked,
    # not what the script says today, unless given their own wording (the held
    # frames don't follow it, only the new ones)
    # (another model's prompt is written for that model: this one's is built today)
    asked_then = (F.read_json_or(src.paths.shotlist, {}).get("shots") or [{}])[0].get("prompt")
    if asked.get("prompt") or (asked_then and same_model):
        job.prompt = asked.get("prompt") or asked_then
    job.redo_range = {"take": src.take, "first": first, "last": last,
                      "via": "frames" if via_frames else "latent",
                      "latent": "" if via_frames else src.paths.latent,
                      "video": src.paths.mp4 if via_frames else "",
                      "keep": length or job.frames, "sound": T.take_sound(src) or "",
                      "take_video": src.paths.mp4}
    job.notes.append(f"frames {first}-{last} of take {src.take} made again, the rest held")


def start_job(job: Job) -> T.Take:
    """Reserve the take and write its sidecar and frozen shotlist. No ComfyUI yet."""
    take = T.reserve_take(job.root, job.pass_, job.id, sidecar_for(job),
                          take=job.take if job.forced else None, folder=job.folder)
    job.take = take.take
    place_staged(job, take)
    T.write_json(take.paths.shotlist, frozen_shotlist(job))
    return take


def place_staged(job: Job, take: T.Take) -> None:
    """The files a target composed for this take (stage_inputs: the ingredients
    reference sheet) into the take as <stem><suffix>, listed in the sidecar's
    refs with their sha1s. start_job does it; seriesmith's queue, which stages
    a take when its job starts, does it then."""
    if not job.staged:
        return
    made = []
    for f in job.staged:
        dst = os.path.join(take.paths.dir, take.paths.stem + f["suffix"])
        F.replace(f["tmp"], dst)
        # a portable render uploads it from where it now is
        for name, p in list(job.input_files.items()):
            if p == f["tmp"]:
                job.input_files[name] = dst
        made.append({"slot": f["slot"], "kind": f.get("kind", "image"),
                     "path": os.path.relpath(dst, job.root).replace(os.sep, "/"),
                     "role": f.get("role"), "sha1": T.file_sha1(dst)})
    job.staged = []
    sc = T.read_sidecar(take.paths.sidecar) or {}
    take.sidecar = T.update_sidecar(take.paths.sidecar,
                                    refs=list(sc.get("refs") or []) + made)


def mark_queued(take: T.Take, prompt_id: str) -> None:
    take.sidecar = T.record_queued(take.paths.sidecar, prompt_id)


def mark_failed(take: T.Take, why: str) -> None:
    take.sidecar = T.record_failed(take.paths.sidecar, why)


def finish_job(take: T.Take) -> str:
    """After ComfyUI reports success: make sure the sidecar says so.

    The saver normally does this itself. A workflow or node pack from before
    sidecars leaves it `queued`, so close it here from what is on disk.
    """
    sc = T.read_sidecar(take.paths.sidecar) or {}
    if sc.get("status") != "queued":
        take.sidecar = sc
        return sc.get("status", "?")
    if os.path.isfile(take.paths.mp4):
        take.sidecar = T.update_sidecar(
            take.paths.sidecar, status="ok", finished=T.now(),
            mp4=os.path.basename(take.paths.mp4),
            thumb=os.path.basename(take.paths.thumb) if os.path.isfile(take.paths.thumb) else None,
            strip=os.path.basename(take.paths.strip) if os.path.isfile(take.paths.strip) else None,
            save_notes="closed by jobs: the saver did not update the sidecar")
        return "ok"
    mark_failed(take, "ComfyUI finished but the mp4 is missing")
    return "failed"


def mark_submitted(take: T.Take, backend: str, job_id: str, prompt_id: str | None = None) -> None:
    """The take is in a backend's hands: which one and its id for the job
    (`backend_job`). `comfy_prompt_id`, what the editor follows a take's
    progress by, is `prompt_id` when seriesmith's queue runs it (the queue's
    job id), else the backend's."""
    take.sidecar = T.update_sidecar(take.paths.sidecar, backend=backend, backend_job=job_id,
                                    comfy_prompt_id=prompt_id or job_id)


FRAME_FILE = re.compile(r".+_t\d+_\d{6}\.png$")


def collect_take(take: T.Take, run, saver: str, status: str) -> str:
    """After a portable run (make_portable) has ended with `status`: the files
    its saver reported go into the take's folder under their own names (the
    take's stem), and the saver's record is merged into the take's record,
    as h3pipe's save node did itself. Returns the take's status."""
    from seriesmith.shotnodes import RECORD_SUFFIX

    if status != "succeeded":
        mark_failed(take, run.error or f"the job ended {status}")
        return "failed"
    record = None
    got = []
    for out in run.outputs():
        if out.node != saver:
            continue
        if out.name.endswith(RECORD_SUFFIX):
            tmp = os.path.join(take.paths.dir, f".{out.name}.part")
            try:
                record = T.read_json(out.save(tmp))
            finally:
                if os.path.exists(tmp):
                    os.remove(tmp)
        elif FRAME_FILE.match(out.name):
            # save_frames: the PNG sequence, in frames/ beside the take as h3pipe kept it
            out.save(os.path.join(take.paths.dir, "frames", out.name))
        else:
            out.save(os.path.join(take.paths.dir, out.name))
            got.append(out.name)
    if not isinstance(record, dict):
        mark_failed(take, f"the job finished but its saver reported no record "
                          f"(got {', '.join(got) or 'nothing'})")
        return "failed"
    # `master` (an imported edit's original footage, a path on this PC) is the import's to
    # write, never a job's answer
    fields = {k: v for k, v in record.items() if k not in ("shot", "take", "master")}
    if fields.get("status") == "ok" and not os.path.isfile(take.paths.mp4):
        fields.update(status="failed",
                      save_notes=f"{fields.get('save_notes', '')}; the mp4 didn't come back")
    sc = T.read_sidecar(take.paths.sidecar) or {}
    # any dub chosen for this shot: the take carries what the model gave back
    if fields.get("status") == "ok" and (sc.get("sound") or {}).get("mode") == "dub":
        note = remux_dub(take)
        if note:
            fields["save_notes"] = f"{fields.get('save_notes', '')}; {note}"
    take.sidecar = T.update_sidecar(take.paths.sidecar, **fields)
    return take.sidecar.get("status", "?")


def collect_router_take(take: T.Take, run, status: str, arguments: dict | None = None) -> str:
    """After a hosted model's run has ended with `status`: its video becomes
    the take's mp4, and seriesmith makes what a save node would have (frame
    count, frame rate, thumbnail, strip: seriesmith.finish) and closes the
    take's record. `arguments` (what was sent) is recorded without its
    inputs, which are the take's refs already. Returns the take's status."""
    from seriesmith import finish as F

    if status != "succeeded":
        mark_failed(take, run.error or f"the request ended {status}")
        return "failed"
    outs = list(run.outputs())
    videos = [o for o in outs if o.type == "video"]
    if not videos:
        # a link with no extension (MiniMax's: .../minimax/<id>?Expires=...): one
        # of unknown type is tried, and kept only if it probes as a video below
        videos = [o for o in outs if o.type == "file"][:1]
    if not videos:
        mark_failed(take, f"the model returned no video (outputs: "
                          f"{', '.join(o.name for o in run.outputs()) or 'none'})")
        return "failed"
    notes = []
    try:
        videos[0].save(take.paths.mp4)
        info = F.probe(take.paths.mp4)
    except (OSError, F.FinishError) as e:
        mark_failed(take, f"the video didn't come back whole: {e}")
        return "failed"
    notes.append(f"mp4 from {run.backend} ({'with' if info['audio'] else 'no'} audio, "
                 f"{info['width']}x{info['height']})")
    thumb = strip = None
    try:
        F.thumb(take.paths.mp4, take.paths.thumb, info["frames"])
        thumb = os.path.basename(take.paths.thumb)
        F.strip(take.paths.mp4, take.paths.strip, info["frames"])
        strip = os.path.basename(take.paths.strip)
    except F.FinishError as e:
        notes.append(f"thumbnails failed: {e}")
    sent = None
    if arguments is not None:
        sent = {k: v for k, v in arguments.items() if k != "content"}
        sent["inputs"] = [c.get("role") or c.get("type") for c in arguments.get("content") or []]
    # what the provider says of it: its own task id, the seed it used, its
    # usage; a draft's task id is what its final is made from (7 days)
    result = getattr(run, "result", None)
    provider = {}
    draft = None
    if isinstance(result, dict):
        # "cost" is the provider's own figure in its own units (Runway's credits
        # are not Comfy's): recorded as it comes, when it comes
        provider = {k: result[k] for k in ("id", "seed", "usage", "cost", "draft", "resolution")
                    if k in result}
        if result.get("draft") and result.get("id"):
            made = result.get("created_at") or time.time()
            draft = {"task": result["id"], "made": T.now(),
                     "expires": time.strftime("%Y-%m-%dT%H:%M:%S%z",
                                              time.localtime(float(made) + DRAFT_DAYS * 86400))}
    take.sidecar = T.update_sidecar(
        take.paths.sidecar, status="ok", finished=T.now(), frames=info["frames"],
        fps=info["fps"], mp4=os.path.basename(take.paths.mp4), thumb=thumb, strip=strip,
        # the provider decides the size (a draft's final is 1080p): the video's, not the ask's
        **({"width": info["width"], "height": info["height"]}
           if info.get("width") and info.get("height") else {}),
        save_notes=f"{take.paths.stem}: " + "; ".join(notes),
        **({"model_request": {"model": getattr(run, "model", None), "id": run.id, **sent,
                              **({"provider": provider} if provider else {}),
                              # who served it, when another provider was asked for
                              **({"served_by": run.served_by} if getattr(run, "served_by", None) else {})}}
           if sent is not None else {}),
        **({"draft": draft} if draft else {}))
    return "ok"


# how long a Seedance draft's task id can be made into its final (BytePlus)
DRAFT_DAYS = 7


def draft_of(sidecar: dict | None) -> dict | None:
    """A take's draft ({"task", "made", "expires", "expired"}) when it is
    one, else None."""
    d = (sidecar or {}).get("draft")
    if not isinstance(d, dict) or not d.get("task"):
        return None
    try:
        left = time.mktime(time.strptime(d["expires"][:19], "%Y-%m-%dT%H:%M:%S")) - time.time()
    except (KeyError, ValueError, TypeError):
        left = 0
    return {**d, "expired": left <= 0}


# ---------------------------------------------------------------------------
# graph patching
# ---------------------------------------------------------------------------

DEFAULT_LORA_SPEC = {"class_type": LORA, "name": "lora_name", "strength": "strength_model",
                     "input": "model", "chain": True}


def _next_id(g: dict) -> int:
    return max(int(k) for k in g if k.isdigit()) + 1 if any(k.isdigit() for k in g) else 1000


def apply_loras(g: dict, loras: list[dict], spec: dict | None = None) -> None:
    """Put `loras` into the graph: the first in the workflow's LoRA loader, the
    rest chained after it. No LoRAs: the loader stays wired at strength 0.

    `spec` is the binding's `loras` param: the loader's class_type, its `name`
    and `strength` widgets, the `input` it chains through (output 0 of one
    feeds that input of the next) and whether `chain` is allowed (without it
    more than one LoRA is an error). A workflow with no LoRA loader at all
    gets one when the spec says where (`insert_after`: {"class_type",
    "output"}, e.g. the UNETLoader's MODEL): everything that read that output
    reads the last LoRA instead. Default spec: the default target's."""
    spec = dict(DEFAULT_LORA_SPEC, **(spec or {}))
    ctype, name_w, str_w, link = (spec["class_type"], spec["name"], spec["strength"],
                                  spec["input"])
    title = spec.get("title")
    # `title` picks one loader among several (a two-stage graph's per-stage LoRA)
    ids = [k for k, v in g.items() if v["class_type"] == ctype
           and (not title or (v.get("_meta") or {}).get("title") == title)]
    if not ids and loras and spec.get("insert_after"):
        at = spec["insert_after"]
        src = select_nodes(g, {k: v for k, v in at.items() if k in ("class_type", "title")})[0]
        slot = int(at.get("output", 0))
        consumers = _consumers(g, src, slot)
        nid = str(_next_id(g))
        g[nid] = {"class_type": ctype, "inputs": {link: [src, slot], name_w: "", str_w: 1.0},
                  "_meta": {"title": title or "LoRA 1 (jobs)"}}
        for k, name in consumers:
            g[k]["inputs"][name] = [nid, 0]
        ids = [nid]
    if len(ids) != 1:
        if loras or ids:
            raise ValueError(f"LoRAs need exactly one {ctype} node in the workflow "
                             f"(found {len(ids)})")
        return
    first = ids[0]
    if not loras:
        g[first]["inputs"][str_w] = 0.0
        return
    if len(loras) > 1 and not spec.get("chain"):
        raise ValueError(f"this workflow takes one LoRA ({ctype}), not {len(loras)}")
    g[first]["inputs"][name_w] = loras[0]["name"]
    g[first]["inputs"][str_w] = float(loras[0].get("strength", 1.0))
    consumers = _consumers(g, first)
    prev = first
    next_id = _next_id(g)
    for i, lo in enumerate(loras[1:], start=2):
        nid = str(next_id)
        next_id += 1
        g[nid] = {"class_type": ctype,
                  "inputs": {link: [prev, 0], name_w: lo["name"],
                             str_w: float(lo.get("strength", 1.0))},
                  "_meta": {"title": f"LoRA {i} (jobs)"}}
        prev = nid
    for k, name in consumers:
        g[k]["inputs"][name] = [prev, 0]


def remove_loras(g: dict, spec: dict | None = None) -> None:
    """Take the binding's LoRA loaders (class, and `title` when the spec has
    one) out of the graph: whatever read a loader's output reads what fed its
    `input` instead."""
    spec = dict(DEFAULT_LORA_SPEC, **(spec or {}))
    title, link = spec.get("title"), spec["input"]
    ids = [k for k, v in g.items() if v["class_type"] == spec["class_type"]
           and (not title or (v.get("_meta") or {}).get("title") == title)]
    for nid in ids:
        src = g[nid]["inputs"].get(link)
        for k, name in _consumers(g, nid):
            g[k]["inputs"][name] = list(src) if isinstance(src, list) else src
        del g[nid]


def lora_stage(lora: dict) -> str | None:
    """The sampling stage a LoRA belongs to in a two-stage graph: its own
    `stage`, else from its name (Wan 2.2 LoRAs come in `*high_noise*` /
    `*low_noise*` pairs), else None (both stages)."""
    if lora.get("stage"):
        return str(lora["stage"])
    name = str(lora.get("name", "")).lower().replace("-", "_")
    for stage in ("high", "low"):
        if f"{stage}_noise" in name or f"{stage}noise" in name:
            return stage
    return None


def loras_for(loras: list[dict], spec: dict) -> list[dict]:
    """The LoRAs one loader spec takes: all of them, or for a spec with a
    `stage` (a binding with one LoRA chain per sampling stage) those of that
    stage and those of none."""
    stage = spec.get("stage")
    if not stage:
        return list(loras)
    return [lo for lo in loras if lora_stage(lo) in (None, stage)]


def job_target(job: Job) -> "TG.Target":
    # root: the show's own targets count too (targets.load_target, Phase 12)
    return TG.load_target(job.target, "video", root=job.root)


def select_nodes(g: dict, spec: dict) -> list[str]:
    """The nodes a binding widget spec names (see targets.Binding): its
    class_type, narrowed by `title` and `feeds` ([class, input]: the node whose
    output feeds that input of a node of that class; [class, input, title]: of
    that node titled so, which tells apart a prompt and a negative that both
    feed a CLIPTextEncode's text). Exactly one, unless
    `all` (then one or more). ValueError otherwise, naming the spec."""
    ctype = spec["class_type"]
    ids = [k for k, v in g.items() if v["class_type"] == ctype]
    if spec.get("title"):
        ids = [k for k in ids if (g[k].get("_meta") or {}).get("title") == spec["title"]]
    if spec.get("feeds"):
        cls, inp, *to = spec["feeds"]
        fed = {v["inputs"].get(inp)[0] for v in g.values()
               if v["class_type"] == cls and isinstance(v["inputs"].get(inp), list)
               and (not to or (v.get("_meta") or {}).get("title") == to[0])}
        ids = [k for k in ids if k in fed]
    what = ctype + (f" titled {spec['title']!r}" if spec.get("title") else "") + (
        f" feeding {spec['feeds'][0]}.{spec['feeds'][1]}" if spec.get("feeds") else "") + (
        f" (titled {spec['feeds'][2]!r})" if len(spec.get("feeds") or ()) > 2 else "")
    if spec.get("all"):
        if not ids:
            raise ValueError(f"workflow must contain a {what} node")
        return ids
    if len(ids) != 1:
        hint = (": give the one seriesmith should use a title of its own in ComfyUI (right-click "
                "it, Title), save the workflow and inspect it again") if len(ids) > 1 else ""
        raise ValueError(f"workflow must contain exactly one {what} node (found {len(ids)}){hint}")
    return ids


def _set_widget(g: dict, spec: dict | None, value) -> None:
    """Patch a {"class_type", "field"} param; a {"via": "loader"} one (or none)
    needs nothing, the frozen shotlist carries it."""
    if spec and spec.get("class_type") and spec.get("field"):
        if spec.get("scale") is not None and isinstance(value, (int, float)) \
                and not isinstance(value, bool):
            value = value * spec["scale"]
            value = int(round(value)) if isinstance(value, float) and value.is_integer() \
                else value
        for nid in select_nodes(g, spec):
            g[nid]["inputs"][spec["field"]] = value


def patch_param(g: dict, binding, name: str, value) -> None:
    """Every widget the binding's param `name` names gets `value`."""
    for spec in binding.specs(name):
        _set_widget(g, spec, value)


def _prompt_text(prompt) -> str:
    return "\n\n".join(prompt) if isinstance(prompt, list) else (prompt or "")


# Params graph_for sets from the job itself; any other param a binding names
# (a text encoder, a VAE, an upscaler) takes the shotlist's `defaults` value.
JOB_PARAMS = ("model", "loras", "steps", "seed")


def job_values(job: Job) -> dict:
    """The values of a job's other binding params (prompt, negative, size,
    length, fps, ...), for a target whose workflow takes them as widgets.
    None means "leave the workflow's value"."""
    d = job.doc.get("defaults", {})
    vals = {"prompt": _prompt_text(job.prompt),
            "negative": job.shot.get("negative", d.get("negative")),
            "width": job.width or None, "height": job.height or None,
            "length": job.frames or None, "fps": job.fps,
            "shot_id": job.id, "audio_policy": job.shot.get("audio_policy") or "generate"}
    for name in job_target(job).binding.params:
        if name not in vals and name not in JOB_PARAMS:
            vals[name] = job.shot.get(name, d.get(name))
    # resolve_models' substitutes and the base preset's settings win
    vals.update({k: v for k, v in job.values.items() if k not in JOB_PARAMS})
    return vals


def prepare_saver(g: dict, binding) -> None:
    """Put the binding's saver in the graph when the workflow ends in another
    node (`saver.replace`): it takes that node's inputs, the node and the
    `saver.drop` classes go, and `saver.set` fixes some of its inputs."""
    sv = binding.saver
    if not sv.get("replace") or any(v["class_type"] == binding.saver_class for v in g.values()):
        return
    rep = sv["replace"]
    old = node_of(g, rep["class_type"])
    inputs = {mine: g[old]["inputs"][theirs] for mine, theirs in (rep.get("inputs") or {}).items()
              if theirs in g[old]["inputs"]}
    inputs.update(sv.get("set") or {})
    for k, _ in _consumers(g, old):
        del g[k]
    del g[old]
    for k in [k for k, v in g.items() if v["class_type"] in (sv.get("drop") or [])]:
        del g[k]
    g["h3_saver"] = {"class_type": binding.saver_class, "inputs": inputs,
                     "_meta": {"title": f"{binding.saver_class} (h3pipe)"}}


def prune(g: dict, keep: str) -> None:
    """Drop every node `keep` doesn't depend on."""
    need, stack = set(), [keep]
    while stack:
        nid = stack.pop()
        if nid in need or nid not in g:
            continue
        need.add(nid)
        for v in g[nid]["inputs"].values():
            if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str):
                stack.append(v[0])
    for k in [k for k in g if k not in need]:
        del g[k]


def bypass_nodes(g: dict, bypass: dict[str, str]) -> list[str]:
    """Splice out every node of a class in `bypass` ({class: the input its
    output passes through}): whatever read its output reads that input's
    source instead. Returns the classes taken out, each once."""
    gone: list[str] = []
    for nid in [k for k, v in g.items() if v.get("class_type") in bypass]:
        node = g.get(nid)
        if node is None:
            continue
        via = node.get("inputs", {}).get(bypass[node["class_type"]])
        if not (isinstance(via, list) and len(via) == 2):
            continue                      # nothing to pass through: left as it is
        for v in g.values():
            ins = v.get("inputs") or {}
            for k, x in ins.items():
                if isinstance(x, list) and len(x) == 2 and x[0] == nid:
                    ins[k] = list(via)
        del g[nid]
        if node["class_type"] not in gone:
            gone.append(node["class_type"])
    return gone


# `attention:` by the node that takes the sparse one's place, the model going through it
ATTENTION_NODES = {
    "full_fast": ("ModelAttentionBackend", {"attention": "comfy kitchen attention"}),
    "sla": ("H3SLAAttention", {"sparsity_ratio": 0.85, "block_size": "64", "min_seq_len": 8192,
                               "dense_last_steps": 0, "protect_audio": True, "enabled": True}),
}
ATTENTION_NOTES = {
    "full": "full attention (attention: full): closest to the model's own picture, much slower",
    "full_fast": "full attention on comfy kitchen (attention: full_fast): slower than Spark",
    "sla": "SLA attention (attention: sla), from ComfyUI-PlagueKind-Nodes",
}


def set_attention(g: dict, bypass: dict[str, str], how: str | None) -> None:
    """The graph's sparse attention as a shot's `attention:` says (ir.ATTENTIONS). `bypass` is
    the target's: the sparse attention's class, and the input its output passes through. None
    and "spark" leave the graph as the target has it."""
    if how == "full":
        bypass_nodes(g, bypass)
    elif how in ATTENTION_NODES:
        ctype, inputs = ATTENTION_NODES[how]
        for v in g.values():
            via = bypass.get(v.get("class_type") or "")
            if via and via in (v.get("inputs") or {}):
                v["inputs"] = {"model": v["inputs"][via], **inputs}
                v["class_type"] = ctype


def upstream_node(g: dict, start: str, ctype: str) -> str | None:
    """The nearest node of class `ctype` that `start` depends on (breadth first
    through its links), or None."""
    seen, queue = {start}, [start]
    while queue:
        nid = queue.pop(0)
        for v in g.get(nid, {}).get("inputs", {}).values():
            if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str) and v[0] not in seen:
                if g.get(v[0], {}).get("class_type") == ctype:
                    return v[0]
                seen.add(v[0])
                queue.append(v[0])
    return None


def latent_node(g: dict, saver: str, spec: dict) -> str:
    """The node a binding's `saver.latent` names: the only one of its class, or
    with `upstream_of: <saver input>`, the nearest one feeding that input (a
    two-stage graph's final sampler, e.g. LTX-2's)."""
    if spec.get("upstream_of"):
        link = g[saver]["inputs"].get(spec["upstream_of"])
        nid = None
        if isinstance(link, list) and link and isinstance(link[0], str):
            first = link[0]
            nid = (first if g.get(first, {}).get("class_type") == spec["class_type"]
                   else upstream_node(g, first, spec["class_type"]))
        if nid is None:
            raise ValueError(f"no {spec['class_type']} feeds the saver's {spec['upstream_of']}")
        return nid
    return node_of(g, spec["class_type"])


def graph_for(base: dict, job: Job, take: T.Take, *, panel_mode: str | None = None,
              save_frames: bool | None = None, review_copy: bool = True,
              strip_meta: bool = False, inputs: dict | None = None,
              portable: bool = False) -> dict:
    """`base` (the target's workflow as an API graph) patched for one take,
    following the job's target's binding: the loader (if the target has one)
    reads the take's frozen shotlist, the saver writes into the take, and the
    widgets the binding names get the job's values (model, LoRAs, steps, seed,
    and for a loader-less target the prompt, size, length, fps, ...). Then the
    target's own graph code, if any (keyframes: `inputs`, default
    job.inputs), and `prune`.

    `portable`: the graph any backend can run (make_portable): the loader is
    given the shot and its files instead of the episode folder, and the saver
    reports its files instead of writing the take."""
    t = job_target(job)
    b = t.binding
    g = copy.deepcopy(base)
    prepare_saver(g, b)
    saver = node_of(g, b.saver_class)
    if b.loader_class:
        loader = node_of(g, b.loader_class)
        lin = dict({"root": "project_root", "shotlist": "shotlist_file", "index": "index"},
                   **(b.loader.get("inputs") or {}))
        li = g[loader]["inputs"]
        li[lin["root"]] = job.root
        li[lin["shotlist"]] = os.path.relpath(take.paths.shotlist, job.root)
        li[lin["index"]] = 0
        if panel_mode:
            li["panel_mode"] = panel_mode
    if job.model:
        patch_param(g, b, "model", job.model)
    if job.loras is not None:
        # one chain per spec: a two-stage binding lists one per stage
        for spec in b.specs("loras") or [None]:
            mine = loras_for(job.loras, spec or {})
            if not mine and job.based:
                # the base preset: the accelerator LoRA isn't installed, so
                # its loader must go (at strength 0 it would still load it)
                remove_loras(g, spec)
            else:
                apply_loras(g, mine, spec)
    patch_param(g, b, "steps", job.steps)
    patch_param(g, b, "seed", job.seed)
    for name, value in job_values(job).items():
        if value is not None and name in b.params and name not in JOB_PARAMS:
            patch_param(g, b, name, value)
    sin = dict({"root": "project_root", "subfolder": "subfolder", "take": "take",
                "sidecar": "sidecar"}, **(b.saver.get("inputs") or {}))
    si = g[saver]["inputs"]
    si[sin["root"]] = job.root
    si[sin["subfolder"]] = os.path.relpath(os.path.dirname(take.paths.dir), job.root)
    si[sin["take"]] = take.take
    si[sin["sidecar"]] = os.path.relpath(take.paths.sidecar, job.root)
    if save_frames is not None:
        si["save_frames"] = save_frames
    if (b.loader_class == "H3ShotListLoader" and g[saver]["class_type"] == "H3SaveShot"
            and "ref_info" not in si):
        # the loader's info (what each reference was: file, cut, size, slot)
        # goes into the take's record as `loaded_refs`
        si["ref_info"] = [loader, LOADER_INFO_OUTPUT]
    if job.save_latent and b.saver.get("latent"):
        # the saver keeps the take's latent: link the node the binding names
        spec = b.saver["latent"]
        si["latent"] = [latent_node(g, saver, spec), int(spec.get("output", 0))]
    if not review_copy:
        for k in [k for k, v in g.items() if v["class_type"] in b.review_nodes]:
            del g[k]
    if t.supports("patch_graph"):
        t.patch_graph(g, job, dict(job.inputs if inputs is None else inputs))
    if b.bypass:
        # `attention:` on a shot, its sequence, a profile or the series
        set_attention(g, dict(b.bypass), shot_attention(job))
    if job.continuity:
        continuity_frame(g, job, take, dict(job.inputs if inputs is None else inputs))
    if (job.recompiled or job.shot).get("hold"):
        chain_latent(g, job, take)
    if job.redo_range:
        range_latent(g, job)
    if job.duration_head:
        add_duration_predictor(g, t, job)
    if b.prune:
        prune(g, saver)
    if portable:
        make_portable(g, job, take, loader if b.loader_class else None, saver)
    if strip_meta:
        for v in g.values():
            v.pop("_meta", None)
    return g


# The portable loader and saver (comfy_nodes/shot.py), in place of h3pipe's,
# which read and wrote the episode folder.
PORTABLE_LOADER = "SeriesmithShotLoader"
PORTABLE_SAVER = "SeriesmithSaveTake"
PORTABLE = {"H3ShotListLoader": PORTABLE_LOADER, "H3SaveShot": PORTABLE_SAVER}
# every h3pipe class a target's workflow may still name, as a job sends it
# (make_portable, chain_portable): what readiness asks the backend for
SENT_AS = {**PORTABLE, "H3ChainLatent": "SeriesmithChainLatent",
           "H3ChainTrim": "SeriesmithChainTrim"}
# an image or voice take is sent with its workflow's own SaveImage / SaveAudio
# in place of these (refs.graph_for, portable)
KEPT_SAVE = frozenset({"H3SaveRefTake", "H3SaveRefAudio"})


class NotPortable(ValueError):
    """A graph that still needs the episode folder (a target not ported to
    the portable nodes yet: docs/PLAN.md, step 5)."""


def shot_files(job: Job) -> list[str]:
    """The files the loader reads for this take (ref_slots of what it
    renders), episode-relative as the shotlist names them, each once, in slot
    order. A missing one is left out: the loader then treats it as missing."""
    out: list[str] = []
    for r in ref_slots(job.doc, job.recompiled or job.shot):
        p = r.get("path")
        if p and p not in out and os.path.isfile(_abs(job.root, p)):
            out.append(p)
    return out


def run_name(job: Job, take: T.Take) -> str:
    """The saver's folder for one job, unique even when one take is tried
    twice: <episode>_<pass>_<stem>_<8 hex>."""
    ep = P.safe_id(os.path.basename(os.path.normpath(job.root)))
    return f"{ep}_{job.pass_}_{take.paths.stem}_{uuid.uuid4().hex[:8]}"


def make_portable(g: dict, job: Job, take: T.Take, loader: str | None, saver: str) -> None:
    """The loader (a target with one) gets the take's frozen shotlist as text
    and its files as uploads (File inputs the backend replaces with their
    names in ComfyUI's input folder). A target without one takes its pictures
    in LoadImage nodes: each input naming a file stage_portable worked out
    becomes that file, uploaded. The saver gets a folder of its own under
    ComfyUI's output and reports what it writes there. NotPortable for a
    graph that still reads the episode folder some other way."""
    from seriesmith.backends import File
    from seriesmith import shotnodes as SN

    swaps = ((loader, PORTABLE_LOADER), (saver, PORTABLE_SAVER)) if loader else \
        ((saver, PORTABLE_SAVER),)
    for nid, ctype in swaps:
        have = g[nid]["class_type"]
        if have not in (ctype, *[k for k, v in PORTABLE.items() if v == ctype]):
            raise NotPortable(f"{job.target}'s workflow uses {have}, which reads or writes "
                              f"the episode folder (docs/PLAN.md, step 5)")
        g[nid]["class_type"] = ctype
    if loader:
        li = g[loader]["inputs"]
        for k in ("project_root", "shotlist_file"):
            li.pop(k, None)
        files = shot_files(job)
        if len(files) > SN.MAX_FILES:
            raise NotPortable(f"{job.id} needs {len(files)} files; the loader takes "
                              f"{SN.MAX_FILES}")
        li["shotlist"] = json.dumps(frozen_shotlist(job), ensure_ascii=False)
        li["files"] = json.dumps(files, ensure_ascii=False)
        for i, rel in enumerate(files):
            li[SN.file_input(i)] = File(_abs(job.root, rel))
    if job.inputs and not job.input_files:
        raise NotPortable(f"{job.id}'s inputs were staged in ComfyUI, not for a portable "
                          f"render (stage_portable)")
    if job.chain_from is not None:
        chain_portable(g, job.chain_from)
    for v in g.values():
        ins = v.get("inputs") or {}
        for k, val in list(ins.items()):
            if isinstance(val, str) and val in job.input_files:
                ins[k] = File(job.input_files[val])
    si = g[saver]["inputs"]
    for k in ("project_root", "subfolder", "sidecar"):
        si.pop(k, None)
    si["run"] = run_name(job, take)
    si["take"] = take.take


def chain_portable(g: dict, src: dict) -> None:
    """h3pipe's chain nodes (chain_latent) made seriesmith's: SeriesmithChainLatent
    is given the previous take as files to upload -- its kept latent, and its
    mp4 for the VAE fallback -- instead of finding it in the episode folder;
    H3ChainTrim becomes SeriesmithChainTrim."""
    from seriesmith.backends import File
    for v in g.values():
        if v["class_type"] == "H3ChainLatent":
            ins = v["inputs"]
            new = {k: ins[k] for k in ("latent", "overlap", "hold_audio", "fps",
                                       "video_vae", "audio_vae") if k in ins}
            new["source"] = json.dumps(src.get("from") or {})
            new["previous"] = File(src["latent"]) if src.get("latent") else ""
            new["previous_video"] = File(src["video"]) if src.get("video") else ""
            if src.get("tail"):
                new["skip_end"] = int(src["tail"])   # the frames the cut trims off its end
            v["class_type"], v["inputs"] = "SeriesmithChainLatent", new
            v.setdefault("_meta", {})["title"] = "Chain latent (seriesmith)"
        elif v["class_type"] == "H3ChainTrim":
            v["class_type"] = "SeriesmithChainTrim"


def continuity_frame(g: dict, job: Job, take: T.Take, inputs: dict) -> None:
    """A continuity shot's first frame read when the job starts, not when it was
    queued: the LoadImage the target wired for the `first` input becomes
    H3ContinuityFrame (refs.continuity_at_start), which cuts it again from
    the take the cut uses then (a take queued ahead of it in the same run has
    rendered by then) and falls back to the queued copy (`image`)."""
    name = inputs.get("first")
    if not name:
        return
    for v in g.values():
        if v["class_type"] == "LoadImage" and v["inputs"].get("image") == name:
            v["class_type"] = "H3ContinuityFrame"
            v["inputs"] = {"image": name, "project_root": job.root, "shot": job.shot["id"],
                           "pass_": job.continuity.get("pass") or job.pass_,
                           "sidecar": os.path.relpath(take.paths.sidecar, job.root)}
            v.setdefault("_meta", {})["title"] = "Continuity first frame"


def range_latent(g: dict, job: Job) -> None:
    """A re-render of frames of a take (RenderRequest.redo_range): SeriesmithRangeLatent
    between the target's `continuous.latent.sampler` input and its source, given the
    take's kept latent to hold. Only a target that can hold a latent can do this."""
    from seriesmith.backends import File
    t = job_target(job)
    spec = range_spec(t)
    if not spec:
        raise ValueError(f"{t.short} can't make frames of a take again")
    s = spec["sampler"]
    r = job.redo_range
    grid = spec.get("grid", "h3")
    samplers = [k for k, v in g.items() if v["class_type"] == s["class_type"]]
    refine = None
    if spec.get("stages") == 2:
        # the sampler the take's own latent came from is the second stage
        refine = latent_node(g, node_of(g, t.binding.saver_class), t.binding.saver["latent"])
        samplers = [k for k in samplers if k != refine]
    sampler = node_of(g, s["class_type"]) if not refine else samplers[0]
    held = {"take_latent": File(r["latent"]) if r["latent"] else "", "fps": float(job.fps), "grid": grid}
    if r["video"] or refine:
        held["take_video"] = File(r["video"] or r["take_video"])
        for name in ("video_vae", "audio_vae"):
            specs = t.binding.specs(name)
            found = select_nodes(g, specs[0]) if specs else []
            if found:
                held[name] = [found[0], 0]
    frames = {"first_frame": int(r["first"]), "last_frame": int(r["last"])}
    nid = str(_next_id(g))
    g[nid] = {"class_type": "SeriesmithRangeLatent", "inputs": {
        "latent": g[sampler]["inputs"][s["input"]], **held, **frames,
        "source": json.dumps({"shot": job.shot["id"], "take": r["take"], "pass": job.pass_})},
        "_meta": {"title": "Range latent (frames of a take made again)"}}
    g[sampler]["inputs"][s["input"]] = [nid, 0]
    if refine:
        rid = str(_next_id(g))
        g[rid] = {"class_type": "SeriesmithRangeRefine", "inputs": {
            "latent": g[refine]["inputs"][s["input"]], **frames, "grid": grid,
            "take_latent": held["take_latent"],
            **({} if r["latent"] else {"take_video": held["take_video"], "video_vae": held.get("video_vae")})},
            "_meta": {"title": "Range refine (the take's latent, the range from the first stage)"}}
        g[refine]["inputs"][s["input"]] = [rid, 0]
    # after decoding: the take's frame count, and its own sound over the picture
    si = g[node_of(g, t.binding.saver_class)]["inputs"]
    images, audio = si.get("images"), si.get("audio")
    if not is_link(images):
        raise ValueError(f"{t.short}'s saver has no images input")
    tid = str(_next_id(g))
    g[tid] = {"class_type": "SeriesmithRangeFinish", "inputs": {
        "images": images, "frames": int(r["keep"]), "fps": float(job.fps),
        **({"sound": File(r["sound"])} if r["sound"] else {"sound": ""}),
        **({"audio": audio} if is_link(audio) and not r["sound"] else {})},
        "_meta": {"title": "Range finish (the take's length and sound)"}}
    for k, v in g.items():
        if k == tid:
            continue
        for name, val in v["inputs"].items():
            if val == images:
                v["inputs"][name] = [tid, 0]
            elif is_link(audio) and val == audio:
                v["inputs"][name] = [tid, 1]


def chain_latent(g: dict, job: Job, take: T.Take) -> None:
    """A `continuous: latent` shot (its entry's `hold`, docs/CONTINUOUS.md):
    H3ChainLatent between the target's `continuous.latent.sampler` input and
    its source, which holds the previous take's last frames at the head of the
    render (found as it runs: a whole chain queues at once), fed the binding's
    video_vae / audio_vae to encode that take's frames when it kept no latent;
    then H3ChainTrim on what the saver is given (every consumer of it), which
    cuts the held frames and their sound off again. The saver writes what was
    held (the node's `record`) into the take's record as `continued_from`:
    nothing writes it while the job runs, when the queuer may still be."""
    t = job_target(job)
    spec = (t.spec.get("continuous") or {}).get("latent")
    if not spec:
        raise ValueError(f"{t.short} can't render a continuous: latent shot")
    b = t.binding
    hold = int((job.recompiled or job.shot)["hold"])
    s = spec["sampler"]
    sampler = node_of(g, s["class_type"])
    vaes = {}
    for name in ("video_vae", "audio_vae"):
        specs = b.specs(name)
        found = select_nodes(g, specs[0]) if specs else []
        if found:
            vaes[name] = [found[0], 0]
    nid = str(_next_id(g))
    g[nid] = {"class_type": "H3ChainLatent", "inputs": {
        "latent": g[sampler]["inputs"][s["input"]], "project_root": job.root,
        "shot": job.shot["id"], "pass_": job.pass_, "overlap": hold,
        "hold_audio": bool(spec.get("hold_audio", True)),
        "fps": float(job.fps), **vaes},
        "_meta": {"title": "Chain latent (continuous: latent)"}}
    g[sampler]["inputs"][s["input"]] = [nid, 0]
    saver = node_of(g, b.saver_class)
    si = g[saver]["inputs"]
    si["chain"] = [nid, 1]
    images, audio = si.get("images"), si.get("audio")
    if not is_link(images):
        raise ValueError(f"{t.short}'s saver has no images input to trim")
    tid = str(_next_id(g))
    g[tid] = {"class_type": "H3ChainTrim", "inputs": {
        "images": images, "frames": hold, "fps": float(job.fps),
        **({"audio": audio} if is_link(audio) else {})},
        "_meta": {"title": "Chain trim (the held frames off)"}}
    for k, v in g.items():
        if k == tid:
            continue
        for name, val in v["inputs"].items():
            if val == images:
                v["inputs"][name] = [tid, 0]
            elif is_link(audio) and val == audio:
                v["inputs"][name] = [tid, 1]


def add_duration_predictor(g: dict, target: "TG.Target", job: Job) -> None:
    """`dur: model` with the duration head installed (plan_duration): add
    ModelPatchLoader (job.duration_head) and LTXVDurationPredictor, fed the
    model and positive conditioning the workflow already has (the binding's
    `duration_predictor`: {"model"|"positive": {"class_type", "input"}}, what
    feeds that input of that node), and link its num_frames into every widget
    the binding's `length` param names, in place of the estimate."""
    spec = (target.spec.get("binding") or {}).get("duration_predictor") or {}
    if not (spec.get("model") and spec.get("positive")):
        raise ValueError(f"{target.id}'s binding has no duration_predictor (model, positive)")

    def source(s: dict) -> list:
        ids = sorted(k for k, v in g.items() if v["class_type"] == s["class_type"]
                     and isinstance(v["inputs"].get(s["input"]), list))
        if not ids:
            raise ValueError(f"the {target.id} workflow has no {s['class_type']} with a "
                             f"linked {s['input']} for the duration predictor")
        return list(g[ids[0]]["inputs"][s["input"]])

    rng = job.shot.get("duration_predict") or {}
    lo, hi = TG.PREDICT_RANGE
    g["h3_duration_head"] = {"class_type": "ModelPatchLoader",
                             "inputs": {"name": job.duration_head},
                             "_meta": {"title": "duration head (h3pipe)"}}
    g["h3_duration"] = {"class_type": "LTXVDurationPredictor",
                        "inputs": {"model": source(spec["model"]),
                                   "positive": source(spec["positive"]),
                                   "duration_head": ["h3_duration_head", 0],
                                   "frame_rate": float(job.fps),
                                   "min_seconds": float(rng.get("min_seconds", lo)),
                                   "max_seconds": float(rng.get("max_seconds", hi))},
                        "_meta": {"title": "duration predictor (h3pipe)"}}
    lengths = target.binding.specs("length")
    if not lengths:
        raise ValueError(f"{target.id}'s binding names no length widget to drive")
    for s in lengths:
        for nid in select_nodes(g, s):
            g[nid]["inputs"][s["field"]] = ["h3_duration", 0]


# ---------------------------------------------------------------------------
# inputs: images a render loads through ComfyUI's input folder
# ---------------------------------------------------------------------------

DURATION_LOADER = ("ModelPatchLoader", "name")
DURATION_NODE = "LTXVDurationPredictor"


def duration_head_file(job: Job) -> str:
    """The duration head a job's target preset names ("" if none)."""
    if job.values.get("duration_head"):                 # another installed head (resolve_models)
        return str(job.values["duration_head"])
    p = job_target(job).presets.get(job.pass_)
    return str(job.shot.get("duration_head") or (p.extra.get("duration_head") if p else "")
               or "")


def plan_duration(job: Job, comfy=None) -> None:
    """`dur: model` on a target that predicts (the entry's `duration_predict`):
    ask ComfyUI whether the preset's duration head is installed (the choices
    of ModelPatchLoader, /object_info) and the predictor node known. Yes:
    job.duration_head is set, graph_for adds the predictor, and the take's
    length_source is "predicted". No (or no ComfyUI to ask): the take renders
    the build's estimate, with a note saying why. Never fails."""
    job.duration_head = ""
    old = job.duration_note
    if old in job.notes:
        job.notes.remove(old)
    job.duration_note = ""
    if not job.shot.get("duration_predict"):
        return
    t = job_target(job)
    est = estimate_seconds(job.doc, job.shot)
    head = duration_head_file(job)
    job.length_source = "estimate"
    why = ""
    if not head:
        why = f"{t.id}'s {job.pass_} preset names no duration_head"
    elif comfy is None:
        why = "the duration head wasn't checked (no ComfyUI to ask)"
    else:
        try:
            have = comfy.choices(*DURATION_LOADER)
            node = have is not None and comfy.has_node(DURATION_NODE)
        except Exception as e:
            have, node, why = None, False, f"couldn't ask ComfyUI for the duration head ({e})"
        if why:
            pass
        elif have is None or not node:
            why = (f"this ComfyUI has no {DURATION_LOADER[0] if have is None else DURATION_NODE} "
                   f"node (update ComfyUI)")
        elif head not in have:
            why = f"{t.short} duration head not installed (models/model_patches: {head})"
    if why:
        note = f"{why}; used the estimate {est} s"
    else:
        job.duration_head, job.length_source = head, "predicted"
        rng = job.shot["duration_predict"]
        note = (f"length predicted by {head} ({rng['min_seconds']:g}-{rng['max_seconds']:g} s); "
                f"the build's estimate was {est} s")
    job.notes.append(note)
    job.duration_note = note


# ---------------------------------------------------------------------------
# model files: is each one the family its target needs? (targets/modelid.py)
# ---------------------------------------------------------------------------

# a models folder's older names, as ComfyUI still reads them
MODEL_FOLDER_ALIASES = {"diffusion_models": ("diffusion_models", "unet"),
                        "text_encoders": ("text_encoders", "clip")}
DEFAULT = object()                     # "work it out" (model_resolver, the temp cache)


def model_resolver():
    """How a model file's name becomes a path: inside ComfyUI (the routes),
    folder_paths.get_full_path; else under $COMFYUI_PATH/models (the CLI);
    else None (names only)."""
    try:
        import folder_paths                               # only inside ComfyUI
        get = folder_paths.get_full_path
    except Exception:
        get = None
    if get is not None:
        def resolve(folder: str, name: str) -> str | None:
            try:
                return get(folder, name)
            except Exception:
                return None
        return resolve
    comfy = os.environ.get("COMFYUI_PATH", "").strip()
    if not comfy:
        return None
    models = os.path.join(comfy, "models")

    def resolve(folder: str, name: str) -> str | None:
        for f in MODEL_FOLDER_ALIASES.get(folder, (folder,)):
            p = os.path.join(models, f, *name.replace("\\", "/").split("/"))
            if os.path.isfile(p):
                return p
        return None
    return resolve


def series_model_families(root: str) -> dict:
    """The model_families of the series config beside the episode (or in its
    parent folder), {} without one. ValueError on a malformed block."""
    p = P.series_config_path(root)
    return TG.series_model_families(F.read_json_or(p, {}, want=dict)) if p else {}


def own_families(root: str) -> dict:
    """series_model_families, {} for no episode or a malformed block (a render or the
    readiness check says what's wrong with it)."""
    try:
        return series_model_families(root) if root else {}
    except ValueError:
        return {}


def model_values(job: Job) -> dict[str, str]:
    """{param: file} for every model param the job's target declares a family
    for: the job's model, the shotlist's (else the preset's) text encoder,
    VAEs, upscaler, ..., and the duration head when the shot predicts its
    length. A param with no file set is left out, and so is one whose spec
    names the audio `policies` it serves when the shot renders another (H3
    FL2VA's LTX voice files: a clone shot's only)."""
    t = job_target(job)
    vals = job_values(job)
    preset = t.presets.get(job.pass_) or t.presets.get("final")
    final = t.presets.get("final")
    policy = (job.recompiled or job.shot or {}).get("audio_policy")
    out = {}
    for param, m in t.models.items():
        if param == "loras":                            # a list: resolve_models reads job.loras
            continue
        if m.get("policies") and policy not in m["policies"]:
            continue
        if param == "model":
            v = job.model
        elif param == "duration_head":
            v = duration_head_file(job) if job.shot.get("duration_predict") else ""
        else:
            v = vals.get(param) or job.shot.get(param) or job.doc.get("defaults", {}).get(param)
            for p in (preset, final):
                if not v and p is not None:
                    v = p.extra.get(param)
            # the file the workflow loads on its own (H3 Ref2VA's text encoder)
            v = v or m.get("default")
        if isinstance(v, str) and v:
            out[param] = v
    return out


def model_lister(comfy=None, model_list=None):
    """listing(spec) for resolve_models: the files ComfyUI offers for a models
    spec, or None when that can't be known (then the param is left alone).
    `model_list(folder, class_type, field)` (the routes: ComfyUI's
    folder_paths) wins; else the loader's choices from `comfy`'s
    /object_info/<class> (the CLI), asked once per class."""
    asked: dict = {}

    def listing(spec: dict):
        if model_list is not None:
            return model_list(spec.get("folder"), spec.get("class_type"), spec.get("field"))
        if comfy is None or not hasattr(comfy, "choices"):
            return None
        key = (spec.get("class_type"), spec.get("field"))
        if not all(key):
            return None
        if key not in asked:
            try:
                asked[key] = comfy.choices(*key, strict=True)
            except Exception:
                asked[key] = None
        return asked[key]
    return listing


def resolve_models(job: Job, listing=None, resolve=DEFAULT, cache=DEFAULT,
                   extra: dict | None = None) -> dict:
    """Pick the installed file each model param of `job` renders with, before
    its take is reserved (targets.resolve_models): the wanted file if
    installed, else the best installed file of its family; an accelerator
    (turbo LoRA) that isn't installed switches the pass to its `base` preset
    (steps, cfg, sampler, no LoRA: the loader leaves the graph); a missing
    optional file turns its feature off; a missing required file makes the
    job "missing_files" (it doesn't run; job.missing_files says what to
    download). `listing` is model_lister's (None: nothing is resolved, as
    before). Records job.resolved (the sidecar's `resolved`) and notes.
    Returns targets.resolve_models' answer ({} when not run)."""
    if not job.runs:
        return {}
    b = job_target(job).binding
    how = shot_attention(job) if b.bypass else None
    note = ATTENTION_NOTES.get(how or "", "")
    if note and note not in job.notes:
        job.notes.append(note)
    if listing is None:
        # nothing to check files against: nothing is resolved, unless the turbo
        # is turned off (`lora: none`), which needs no list to render the base preset
        if job.loras != []:
            return {}
        listing = lambda spec: None                               # noqa: E731
    if resolve is DEFAULT:
        resolve = model_resolver()
    if cache is DEFAULT:
        cache = TG.modelid.temp_cache()
    if extra is None:
        try:
            extra = series_model_families(job.root)
        except ValueError:
            extra = {}
    t = job_target(job)
    wanted = dict(model_values(job))
    if job.loras is not None:
        wanted["loras"] = [dict(lo) for lo in job.loras]
    slot = TG.lora_slot(t, job.pass_, None, job.doc.get("defaults") or {})
    r = TG.resolve_models(t, job.pass_, wanted, listing, resolve, extra, cache, slot)
    job.resolved = r["resolved"]
    for param, using in r["files"].items():
        if param == "model":
            job.model = using
        else:
            job.values[param] = using
    if r["loras"] is not None:
        job.loras = r["loras"]
    if r["base"] is not None:
        job.based = True
        base_steps = r["base"].get("steps")
        if base_steps is not None:
            if job.steps_set:
                job.notes.append(f"steps {job.steps} kept (set for this shot), though the base "
                                 f"preset says {base_steps}")
            else:
                job.steps = int(base_steps)
        job.values.update({k: v for k, v in r["values"].items() if k != "steps"})
    # the duration head's own note comes from plan_duration
    job.notes.extend(n for n in r["notes"] if "duration_head" not in n)
    if r["blocked"]:
        job.missing_files = r["blocked"]
        job.action = "missing_files"
    return r


def check_models(job: Job, resolve=DEFAULT, cache=DEFAULT,
                 extra: dict | None = None) -> list[dict]:
    """Check each model file a job would load against its target's families
    (targets.check_model), before its take is reserved.

    A name that matches passes silently. Otherwise the file's header decides
    (`resolve`, default model_resolver(): ComfyUI's folder_paths in the
    routes, $COMFYUI_PATH in the CLI, else names only; `cache`, default the
    temp folder's modelid cache): the right family passes with a note in the
    sidecar; unknown (or unchecked) passes with a note; ANOTHER family makes
    the job "mismatch" (it doesn't run), unless the request allowed a model
    mismatch, when it renders with a note. `extra` is the series config's
    model_families (default: read beside the episode). Replaces any earlier
    check's notes. Returns job.model_checks."""
    for n in job.model_notes:
        if n in job.notes:
            job.notes.remove(n)
    job.model_notes, job.model_checks = [], []
    if job.action == "mismatch":                          # a re-check starts over
        job.action = job.mismatch_from or "render"
    if job.action in ("skip", "busy", "blocked", "error"):
        return []
    if resolve is DEFAULT:
        resolve = model_resolver()
    if cache is DEFAULT:
        cache = TG.modelid.temp_cache()
    t = job_target(job)
    notes = []
    if extra is None:
        try:
            extra = series_model_families(job.root)
        except ValueError as e:
            extra = {}
            notes.append(f"series.json model_families ignored: {e}")
    for param, name in model_values(job).items():
        c = TG.check_model(t, param, name, resolve, extra, cache)
        if c is None:
            continue
        job.model_checks.append(c)
        if c["block"] and job.allow_model_mismatch:
            notes.append(f"model mismatch, rendered anyway: {c['message']}")
        elif c["message"] and not c["block"]:
            notes.append(c["message"])
    job.model_notes = notes
    job.notes.extend(notes)
    if any(c["block"] for c in job.model_checks) and not job.allow_model_mismatch:
        job.mismatch_from, job.action = job.action, "mismatch"
    return job.model_checks


INPUT_SUBFOLDER = "seriesmith"


def input_name(path: str) -> str:
    """The name a file gets in ComfyUI's input folder: input/seriesmith/<sha1>.<ext>.
    By content, so re-picking a keyframe never serves a stale copy and the
    same picture is uploaded once."""
    ext = os.path.splitext(path)[1].lower() or ".png"
    return f"{INPUT_SUBFOLDER}/{T.file_sha1(path)[:20]}{ext}"


def stage_inputs(job: Job, comfy=None, probe=None) -> dict:
    """Copy the images a job conditions on (a target's `role` ref slots that
    exist on disk: LTX's first / last keyframes) into ComfyUI's input folder
    and record their names in job.inputs ({role: "seriesmith/<sha1>.png"}).
    `comfy` uploads them (jobs.Comfy.upload_input: POST /upload/image, which
    works wherever ComfyUI runs); without it (a dry run) only the names are
    worked out. A target that makes an input of its own (ltx2_ingredients
    composes the shot's reference sheet) does it here too, in its
    `stage_inputs`; a file it keeps for the take waits in job.staged until
    start_job moves it into the take.

    `dur: model` is decided here too (plan_duration): `comfy`, or for a dry
    run `probe` (asked, never written to), says whether the duration head is
    installed."""
    # a collector (stage_portable) only takes files: ComfyUI itself, if
    # anything, is asked about the duration head
    plan_duration(job, probe if isinstance(comfy, InputCollector) else (comfy or probe))
    out = {}
    for r in ref_slots(job.doc, job.shot):
        role, p = r.get("role"), r.get("path")
        if not role or not p:
            continue
        full = _abs(job.root, p)
        if not os.path.isfile(full):
            continue
        name = input_name(full)
        if comfy is not None:
            comfy.upload_input(full, name)
        out[role] = name
    t = job_target(job)
    if t.supports("stage_inputs"):
        out.update(t.stage_inputs(job, comfy) or {})
    job.inputs = out
    return out


POLICY_OF = {"generate": "generate", "clone": "clone"}
DUB_AIR = 0.3         # seconds a shot runs past the line it follows (trimmed in the cut if it's too long)


def apply_sound(job: Job, sound: dict) -> None:
    """The shot's sound as overrides.json (or a dub track) sets it: the shot
    compiled again with that audio policy when its entry has another, and a
    dub from a take's or a dub track's sound with that sound, levelled
    (audiocut.levelled), as the shot's own recording (`audio_file`): H3 FL2VA
    anchors it, LTX holds it, H3 Ref2VA / FastH3 Omni's Shot Loader reads it
    whole (`DUB_BY_FILE`). Anything it can't do makes the job an "error"."""
    t = job_target(job)
    entry = job.recompiled or job.shot
    job.sound = dict(sound)
    try:
        if sound["mode"] != "dub":
            if entry.get("audio_policy") != POLICY_OF[sound["mode"]]:
                recompile_sound(job, POLICY_OF[sound["mode"]])
            return
        src = sound["dub"]
        dub = "dub_keep_foley" if sound.get("keep_foley", True) else "dub"
        from seriesmith import hold as H
        held = H.is_hold(t)
        if held:
            dub = "dub"                  # a held picture makes nothing of its own to keep under it
        if src["from"] == "track":
            if entry.get("audio_policy") != dub:
                if "audio_in" not in entry:
                    raise ValueError(f"{job.id} has no window on the recorded track "
                                     f"(`seriesmith align` writes these)")
                recompile_sound(job, dub)
            job.dub_label = "the recorded track"
            return
        if not (held or t.supports("DUB_BY_FILE")):
            raise ValueError(f"{t.short} can't dub a track of its own")
        sound_file, label = T.dub_source(job.root, job.id, src)
        if not sound_file:
            raise ValueError(f"its dub track, {label}, isn't a finished take with sound")
        from seriesmith import audiocut as AC
        level = AC.levelled(sound_file)
        # a line, or another shot's sound, wasn't made to this shot's length: the shot follows it.
        # A held picture never does: its length is the edit's, and the voice is laid in it (hold.py)
        follows = not held and (src["from"] == "line" or (src.get("shot") or job.id) != job.id)
        long = AC.duration(level) if follows else None
        recompile_sound(job, dub, os.path.relpath(level, job.root).replace(os.sep, "/"),
                        seconds=long + DUB_AIR if long else None)
        job.dub_label = label
        job.notes.append(f"dubbed to {label}")
    except Exception as e:                                # noqa: BLE001  said on the job
        job.action, job.error = "error", f"can't render {job.id}'s sound as set: {e}"


def recompile_sound(job: Job, policy: str, audio_file: str | None = None,
                    seconds: float | None = None) -> None:
    """job.shot compiled again from the build's script IR with `policy`; with
    `audio_file` (relative to the episode) a dub of that file: its window the
    shot's own length, or `seconds`, and the file the shot's recording (and, for
    the compile, the track it is in). Replaces job.shot, and job.prompt unless overridden."""
    import copy as _copy
    t = job_target(job)
    story, series_cfg = episode_story(job.root)
    story = _copy.deepcopy(story)
    sh = next((s for s in story.shots() if s.id == job.id), None)
    if sh is None:
        raise ValueError(f"{job.id} is not in shots.json (rebuild the episode)")
    sh.audio = policy
    if audio_file:
        shot = job.recompiled or job.shot
        seconds = seconds or (float(shot["audio_out"]) - float(shot["audio_in"]) if "audio_in" in shot
                              else float(shot.get("duration") or job.frames / (job.fps or 24.0)))
        sh.timing = {"audio_in": 0.0, "audio_out": round(seconds, 3)}
        # a window wants a recorded track to be in: the file is this shot's,
        # so it is the track for this compile (a series with none: Ballroom)
        series_cfg = _copy.deepcopy(series_cfg)
        series_cfg.setdefault("audio", {})["track"] = audio_file
    doc, _ = t.compile_episode(story, series_cfg, job.pass_, only={job.id})
    entry = dict(doc["shots"][0])
    if audio_file:
        entry["audio_file"] = audio_file
        # prompted as asked (dub_keep_foley: the model's sound laid under the
        # given voice), saved as a dub: the saver strips no voice for a recording
        # laid in at the cut (demucs, for nothing), and remux_dub puts the whole
        # mix in
        entry["audio_policy"] = "dub"
    job.shot, job.recompiled = entry, None
    if "prompt" not in job.overridden:
        job.prompt = entry["prompt"]


def remux_dub(take: T.Take) -> str:
    """A take dubbed to a file: its mp4 made to carry the model's whole mix (its
    _h3.wav, the dub spoken in it, the model's sound under it), as a generate or
    clone take's does, where a dub's saver leaves it mute for a recording laid
    in at the cut. Returns a note ("" when nothing was done)."""
    from seriesmith import ff as FF
    if not (os.path.isfile(take.paths.mp4) and os.path.isfile(take.paths.h3_wav)):
        return ""
    tmp = F.temp_beside(take.paths.mp4, ".mp4")
    try:
        r = PROC.run([*FF.tool("ffmpeg"), "-v", "error", "-nostdin", "-y",
                            "-i", take.paths.mp4, "-i", take.paths.h3_wav,
                            "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
                            "-c:a", "aac", "-b:a", "192k", "-shortest", tmp],
                           capture_output=True, timeout=600)
        if r.returncode != 0 or not os.path.isfile(tmp):
            return f"the dub's mix wasn't put in the mp4: {r.stderr.decode('utf-8', 'replace')[-200:]}"
        F.replace(tmp, take.paths.mp4)
        return "the mp4 carries the dubbed mix"
    finally:
        if os.path.isfile(tmp):
            os.remove(tmp)


class InputCollector:
    """Stands in for ComfyUI where stage_inputs would upload: it records what
    would have gone up, under the name it would have had, so a portable graph
    (make_portable) can send each file as an input of the job instead."""

    def __init__(self, keep_dir: str | None = None):
        """`keep_dir`: copy each file there as it is "uploaded" -- for a caller
        that removes its temporary files right after (refs' cropped views)."""
        self.files: dict[str, str] = {}
        self.keep_dir = keep_dir

    def upload_input(self, path: str, name: str) -> str:
        if self.keep_dir:
            import shutil
            os.makedirs(self.keep_dir, exist_ok=True)
            kept = os.path.join(self.keep_dir, os.path.basename(name))
            if not os.path.isfile(kept):
                shutil.copyfile(path, kept)
            path = kept
        self.files[name] = path
        return name


def files_as_uploads(g: dict, files: dict[str, str]) -> None:
    """Every input of `g` naming one of `files` (a name it would have had in
    ComfyUI's input folder) becomes that local file, uploaded by the backend."""
    from seriesmith.backends import File
    for v in g.values():
        ins = v.get("inputs") or {}
        for k, val in list(ins.items()):
            if isinstance(val, str) and val in files:
                ins[k] = File(files[val])


def stage_portable(job: Job, probe=None) -> dict:
    """stage_inputs for a portable render: the same inputs (a target's
    keyframes, a composed reference sheet) worked out and made, nothing
    uploaded; job.input_files says which local file each name stands for.
    `probe` (ComfyUI, asked, never written to) decides `dur: model`."""
    collector = InputCollector()
    out = stage_inputs(job, collector, probe)
    job.input_files = collector.files
    return out
