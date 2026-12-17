# H3's sparse attention

Which sparse attention H3 renders with, what was compared, and what is open. Started
2026-12-16, on native 2560x1440 finals (20 steps, no turbo LoRA), where a 5 s shot is
about 143,000 tokens and full attention is too slow for an episode.

## Decision

Every H3 model (Ref2VA, FL2VA, Hybrid, Singularity, Pika H3 Flex, the H3 still) and the
location tours use ComfyUI's own node, `BlockSparseAttention`, with `selection:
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

## The other H3 graphs

The same seed with the old attention and with Spark, two scenes each (the dark carved wall,
the sky over the sea), 5.17 s at 1344x768 at each model's own steps and LoRA:

| Graph | Before | Spark | Picture |
|---|---|---|---|
| Singularity | SLA, 74 s | 91 s | SLA drew strings of red specks in the sky; Spark clean |
| Pika H3 Flex | SLA, 60 s | 72 s | both clean, close to each other |
| Singularity FL2VA, a first frame | full, 123 s | 55 s | nearly the same picture |
| Pika H3 Flex FL2VA, a first frame | full, 96 s | 45 s | nearly the same picture |
| H3 still, 2048x1152 | SLA, 17 s | 19 s | both clean |
| Location tour, 8 steps | SLA, 56 s | 62 s | both clean; see "A tour of two moves" |

No target needs ComfyUI-PlagueKind-Nodes now. Its node is still taken out of a graph where
ComfyUI hasn't it (`targets.RETIRED_BYPASS`): a workflow saved before this has it.

### A tour of two moves

"Push in toward the throne, then pan right along the wall", 5 s at 1344x768. At first Spark
seemed to lose the pan: at 8 steps SLA panned on two seeds of three, Spark on none. Full
attention settles it:

| Steps | Seed | Full attention | Spark | SLA |
|---|---|---|---|---|
| 8 | 4242 | push only, 130 s | push only | pushed and panned |
| 8 | 777 | push, a drift right, 128 s | push, a drift right | pushed and panned |
| 20 | 4242 | pushed and panned, 282 s | pushed and panned, 112 s | |
| 20 | 777 | push only, 283 s | push only, 112 s | |

Spark follows full attention, framing and all; the pan at 8 steps was SLA's own departure from
it. Whether a second move comes through is the seed's and the steps': ask for one move a tour.

## Choosing it: `attention:`

`spark` (the target's own graph), `full`, `full_fast` or `sla`, on a shot, a sequence, a
profile or the series (`ir.ATTENTIONS`, `jobs.set_attention`). It was `sla: on | off`, which
still reads (`on` is `spark`, `off` is `full`). `full_fast` puts ComfyUI's
`ModelAttentionBackend` (comfy kitchen) in the sparse node's place, `sla` the
`H3SLAAttention` the graphs had before Spark; where ComfyUI hasn't the node, the take renders
on full attention and says so. Tours always use Spark.

Not settings, to try first on a shot that goes wrong: keeping 30% rather than 20%, and full
attention for the first two or four steps, where the layout settles, then Spark.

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

- [ ] Spark with the turbo LoRAs (the proxy pass): clean on one 832x480, 4-step
      proxy, 26 to 32 s against SLA's 19.
- [ ] `attention: full_fast`'s picture against `full`'s: only timed so far (19.9 min for a
      5.17 s shot at 2560x1440, PyTorch's 46.8).
- [ ] The next release's notes say near the top that H3's speed needs ComfyUI 0.48: on an
      older one its shots render on full attention, much slower at large sizes.
