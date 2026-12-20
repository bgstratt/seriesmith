"""
moss_tts: OpenMOSS's MOSS-TTS v1.5 on CloudRipple's MOSS-TTS-ComfyUI (target.json
beside this file). Sent the words alone (targets/audio/common.py words_line /
words_prompt).

Two models, one per case, as the pack splits them:

- **No voice sample yet:** MOSS-VoiceGenerator (1.7B), the workflow as it is, told
  how the character sounds in Voice Design's `instruction`
  (common.voice_description: their design's first sentence and the series
  config's `voice` line), then how the line is said.
- **A sample:** MOSS-TTS-Local-Transformer v1.5 (4B, 48 kHz) clones it.
  patch_graph loads that model instead and puts Voice Clone in Voice Design's
  place, reading the staged clip through LoadAudio. It clones from the voice
  alone: the pack's Voice Clone takes no transcript. A line's script note
  (`NARRATOR (booming): ...`) is its `instruction` (common.delivery_instruction):
  the sample's voice, said that way.

The seed is folded into the pack's range (0 to 2**31 - 1); the take records
seriesmith's own.

Stdlib only.
"""
from __future__ import annotations

from seriesmith.targets.audio.common import NEGATIVE, NEUTRAL_LINE, delivery_instruction, voice_description  # noqa: F401
from seriesmith.targets.audio.common import words_line as voice_line  # noqa: F401
from seriesmith.targets.audio.common import words_prompt as voice_prompt  # noqa: F401

WHAT = "voice sample"
LOADER = "MossTTSV15_LoadModel"
DESIGN = "MossTTSV15_VoiceDesign"
CLONE = "MossTTSV15_VoiceClone"
CLONE_MODEL = "MOSS-TTS-Local-Transformer-v1.5 (4B, 48kHz stereo)"
SEED_MAX = 2 ** 31 - 1
# the pack's Voice Clone defaults for the Local-Transformer (Design's are
# VoiceGenerator's own: 1.5 / 0.6 / 50 / 1.1)
CLONE_KNOBS = {"audio_temperature": 1.7, "audio_top_p": 0.8, "audio_top_k": 25,
               "audio_repetition_penalty": 1.0}
# what Voice Clone takes over from Voice Design as it is
SHARED = ("mosstts_model", "text", "language", "text_temperature", "text_top_p", "text_top_k",
          "target_tokens", "max_new_tokens", "do_sample", "seed")


def _node(graph: dict, class_type: str) -> str:
    for k, v in graph.items():
        if v.get("class_type") == class_type:
            return k
    raise ValueError(f"moss_tts: the graph has no {class_type}")


def _free_id(graph: dict) -> str:
    return str(max((int(k) for k in graph if str(k).isdigit()), default=0) + 1)


def patch_graph(target, graph: dict, job, inputs: dict) -> None:
    """Voice Design told the character's voice; or, with a staged sample
    (`inputs["reference_audio"]`), the Local-Transformer loaded and Voice
    Clone in Design's place, on the same id so what reads it still does."""
    design = _node(graph, DESIGN)
    d = graph[design]["inputs"]
    d["seed"] = int(d.get("seed") or 0) % (SEED_MAX + 1)
    name = (inputs or {}).get("reference_audio")
    if not name:
        ref = getattr(job, "ref", None)
        entry = getattr(ref, "entry", None) or {}
        d["instruction"] = " ".join(x for x in (
            voice_description(entry.get("name") or getattr(ref, "subject", "") or "",
                              entry.get("voice", ""), entry.get("design", ""))
            or "A clear, natural speaking voice.", delivery_instruction(getattr(job, "delivery", ""))) if x)
        return
    graph[_node(graph, LOADER)]["inputs"]["model"] = CLONE_MODEL
    load = _free_id(graph)
    graph[load] = {"class_type": "LoadAudio", "inputs": {"audio": name}, "_meta": {"title": "Voice sample"}}
    graph[design] = {"class_type": CLONE, "_meta": {"title": "MOSS-TTS Voice Clone"},
                     "inputs": {"reference_audio": [load, 0],
                                "instruction": delivery_instruction(getattr(job, "delivery", "")),
                                **CLONE_KNOBS, **{k: d[k] for k in SHARED if k in d}}}
