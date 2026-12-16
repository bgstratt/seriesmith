# H3's sparse attention

Which sparse attention H3 renders with, what was compared, and what is open. Started
2026-12-16, on native 2560x1440 finals (20 steps, no turbo LoRA), where a 5 s shot is
about 143,000 tokens and full attention is too slow for an episode.

## Decision

H3 Ref2VA and FL2VA use ComfyUI's own node, `BlockSparseAttention`, with `selection:
spark-attn`, 20% kept, every step, conditioning rows exact (`exact_kv_and_rows`). Every
option is written out in the workflow, so a ComfyUI update can't change them.

It replaced `H3SLAAttention` (ComfyUI-PlagueKind-Nodes, 85% sparse). SLA is a fixed top-k
pattern meant for weights trained for it, and the 20-step model isn't: it drew a woven
lattice over dark walls and a green haze over skies.

## The comparison

Same graph, seed and prompt; only the attention changed. RTX 5090, 2560x1440. Judged from
stills.

A wide of one man on a sea cliff, sky above (5.17 s):

| Attention | Minutes | Picture |
|---|---|---|
| SLA 85%, comfy_kitchen engine | 7.9 | green speckle over the sky; composition far from full |
| SLA 85%, triton engine | 12.4 | a see-through meadow over the sky: the engine isn't the cause |
| Sol, tau 1.0 | 9.7 | clean; pose and coastline differ from full |
| **Spark 20%** | **10.5** | clean; close to full |
| Spark 20%, the first 4 steps full | 12.8 | clean; nearly the same as full |
| Spark 40% | not timed | clean; no visible gain on 20% |
| Veda, 80% sparse (27% computed) | 12.5 | clean; pose, castle and coastline differ from full |
| Veda as trained (32 tiles, 15% computed) | 9.1 | pale haze over the far meadow; composition far from full |
| Full, comfy_kitchen | 19.9 | clean: the reference |

A seated figure before a dark carved wall (5.88 s): SLA 9.3 min, a mesh over the whole
wall; Spark 20% 12.5 min, the carving drawn. A dissolve to a closer view at about 1 s was
in both, so it isn't the attention.

Veda's predictor is for 1344x768 and the 8-step turbo LoRA; 2560x1440 at 20 steps is
outside what it was trained on, and with 20% kept it is slower than Spark and further from full.

## A workflow saved in ComfyUI

A copy of a target's workflow saved in ComfyUI wins over the repo's, so one saved before this
change still renders SLA: `seriesmith targets --install-workflow minimax_h3_ref2va --force`
updates it, `--revert-workflow` removes it. Jobs already queued keep the graph they were
queued with.

## An older ComfyUI

`spark-attn` came with ComfyUI 0.48; the node is older. Where the node is there without it
(`jobs.choice_missing`), the backend takes the node out and the take says so, as where the
node isn't there at all.

## Open

- [ ] H3 Hybrid, Singularity, Pika H3 Flex, the H3 still and the location tours still use SLA.
- [ ] Spark with the turbo LoRAs (the proxy pass): clean on one 832x480, 4-step
      proxy, 26 to 32 s against SLA's 19.
- [ ] `sla: off` runs PyTorch's attention (46.8 min for a 5.17 s shot); ComfyUI's
      `ModelAttentionBackend` (comfy kitchen) took 19.9.
