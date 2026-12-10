# LTX-2.5 detail pass: an upscale method

The design record and checklist of the `ltx` upscale method: a take's frames upscaled by
LTX-2.5 with one of Lightricks' detail IC-LoRAs (Refine Details, Restore), sampled in
overlapping tiles that share one canvas (ComfyUI-LTXVideo's Tiled Fusion sampler). Started
2026-11-13.

## Why

Comfy's LTX VFX release (November 2026) brought a V2V upscale to FullHD, 4K or 8K with open
weights: `LTX-2.5_V2V_TiledFusion_Upscale.json` in ComfyUI-LTXVideo's examples. We ran it
against the methods seriesmith has on three last-light takes (1344×768 H3 Ref2VA) to 4K,
2026-11-13, RTX 5090:

| | sh010 EWS, 107 f | sh060 MS speaking, 73 f | sh060 face sharpness (source 1.18) | shimmer vs source | drift from source |
|---|---|---|---|---|---|
| H3 latent 2x | 3.3 min | 1.1 min | 1.55 | 1.07–1.38x | 2.1–3.1 |
| H3 latent 2x + SeedVR2 | 11.3 min | 7.0 min | 2.79 | 1.20–1.44x | 2.2–3.1 |
| H3 VAE 2x | 1.7 min | 1.2 min | 1.51 | 0.94–1.32x | 3.1–4.0 |
| H3 VAE 2x + SeedVR2 | 11.5 min | 7.5 min | 2.49 | 1.13–1.29x | 3.2–4.0 |
| SeedVR2 7B | 8.8 min | 5.4 min | 2.42 | 1.23–1.57x | 1.3 |
| LTX Refine Details | 19.4 min | 10.4 min | 1.56 | 0.99–1.14x | 3.5–3.9 |
| LTX Restore | 19.9 min | 10.8 min | 1.56 | 1.13–1.23x | 4.1–4.9 |

(shimmer: frame-to-frame change of the fine detail, against the source's own; drift: mean
difference from the source at 480×270; face sharpness: mean Laplacian on the face crop.)

What it is good at: the steadiest of the generated-detail methods (Refine's shimmer is the
source's), plausible texture in water, spray and surfaces, no tile seams. What it isn't:
faces come out soft (no better than the H3 latent re-sample's, well behind SeedVR2's), and it
is the slowest (about 10 s a frame at 4K; a 4.5 s take peaked at 30.4 GB). Restore regrades
the picture (more saturated); the colour finish after it takes the tone back from the take.
H3's VAE route starts where LTX does (the take's frames, no kept latent) and still draws the
face cleanly, at a tenth of LTX's time: what keeps a face is H3 re-sampling the shot under its
own prompt and references, not the latent.

Then SeedVR2's clean-up after it (post's production tier, 7B at the same size, on the LTX
upscales without our colour finish), 2026-11-13:

| | sh010 shimmer | sh030 shimmer | sh060 shimmer | sh060 face | clean-up time |
|---|---|---|---|---|---|
| LTX Refine + SeedVR2 | 1.74x | 1.77x | 1.23x | still soft, a comb of dots along the hair | 3–9 min |
| LTX Restore + SeedVR2 | 1.60x | 1.67x | 1.32x | still soft, the same | 3–9 min |
| (H3 latent + SeedVR2) | 1.36x | 1.44x | 1.20x | clean | |

The clean-up sharpens what LTX drew (the spray in sh030 is the crispest of every method, the
bokeh in sh010 clean), but it can't draw a face LTX didn't, and it takes away LTX's one lead:
the shimmer ends up above H3 + SeedVR2's. So LTX's place is the soft parts of a frame, with
the characters left to H3: a composite (a matte per character, H3 inside it, LTX outside) is
the open idea, not a chain of the two.

So it is offered as a method beside SeedVR2, for takes with no latent to re-sample (imported
footage, other models' takes) and for wides where steadiness matters more than faces. No
recommendation in the user docs (the user judges the look).

## Design

- `method: "ltx"`, with `ltx_lora`: `refine` (Refine Details, the default), `restore`, or a
  LoRA file name. A recipe field and a per-shot field like `seedvr2_model`; the dialog's
  method radio and the master recipe's method list. Any take, of any target: no latent, no
  prompt of the take's.
- The size: the scale (or `deliver`'s covering frame, as SeedVR2's), rounded up onto LTX's
  32 grid; the saver crops or pads to the delivery as for every method. 1344×768 to 4K:
  3840×2208, cropped to 3840×2160.
- The frames: the loader holds the last frame to 8n+1 (LTX's), `ImageFromBatch` keeps the
  take's count after the decode.
- The graph, flattened from the example (it is subgraphs): `UNETLoader` (the distilled
  transformer the `ltx2` target uses), `LTXICLoRALoaderModelOnly`, `CLIPLoader` (Gemma,
  `ltxv`), the LTX-2.5 video VAE, `LTXVConditioning`, `ImageScale` (lanczos to the canvas) as
  the guide, `EmptyLTXVLatentVideo`, `LTXAddVideoICLoRAGuide` (streaming in windows),
  `KSamplerSelect` euler, `ManualSigmas` (the example's 8 distilled steps),
  `LTXVTiledFusionSampler`, `VAEDecodeTiled`, then our `SeriesmithFinishUpscale` (colour and
  tone from the take, as after SeedVR2) and the saver, the take's audio copied on. No prompt
  enhancer and no audio branch: the saver copies the take's sound.
- Tiles and windows planned in seriesmith (`ltx_tiling`), the rules of ComfyUI-LTXVideo's
  `tiled_fusion_sizes.py` (2026-11-12): the HD tile (1280 long edge, the take's own size when
  within 200 px), overlap 0.5, `tile_frames` 97, or the clip itself up to 121.
- The prompt: look only (light, palette, sharpness, grain). Lightricks: a named thing can
  stamp into every tile.
- The seed: the take's.
- Readiness: the nodes (ComfyUI-LTXVideo as of 2026-11-12 for `LTXVTiledFusionSampler`), the
  transformer, Gemma and VAE (the int8 or bf16 file, whichever is installed), the LoRA.
- Features: "LTX-2.5 detail pass" under Upscale: the pack, the `ltx2` target's transformer,
  text encoder and video VAE, the two LoRAs (gated, as LTX-2.5).
- Not in it (yet): on top of an earlier upscale (`from_upscale`), as a `then` step after a
  re-sample, the Native 4K/8K two-stage graph, SDR to HDR.

## Checklist

- [x] The comparison (above): sh010, sh030, sh060 of last-light, every method, 4K.
- [x] H3 VAE route in the comparison.
- [x] `seriesmith/upscale.py`: the method, its plan, size, graph, readiness, record, recipe
      field, CLI flags.
- [x] `api.py` (request, options), `mcp.py`.
- [x] Features: the item.
- [x] The editor: Upscale dialog, master recipe, record's text; types.
- [x] Tests.
- [x] Docs: FINISHING, COMMANDS, API, FULL_SETUP, INSTALL (generated); site regenerated.
- [x] Live, from the command line: sh030 t03 of the scratch copy to 4K (`--method ltx --deliver
      4k`), 6.1 min, 3840×2160, its 39 frames, its audio copied, the int8 files chosen.
- [x] Live (the user, 2026-11-13): from the Upscale dialog, and from a recipe.
- [x] LTX's hosted upscale beside it (one paid run, the user's go-ahead, 2026-11-13): Comfy's
      partner node `LtxApiVideoUpscale` (the API's `POST /v2/video-upscale`: `video_uri` and
      `resolution` 1080p / 4k / 8k only; no prompt, strength or seed; H.264 or HEVC in, H.264
      MP4 out; $0.08 / $0.30 / $1.20 a second of input; 601 frames at most to 4K, 241 to 8K).
      sh060 t01 to 4K in 100 s, 3780×2160 (fit inside, aspect kept), 73 frames, audio kept.
      Face sharpness 1.58 (local Refine 1.56, H3 latent + SeedVR2 2.79), drift 2.65 (the
      least of the generative methods), shimmer the source's (1.00x): as soft as ours on the
      face, the same family of result, ten times quicker. Nothing to add to seriesmith for it.

## A second comparison: Ballroom ep02 sh020, 2026-12-09

Prompted by a post comparing LTX Refine Details 2x against H3's take resized with lanczos (not
against H3's latent re-sample). sh020 is a medium close-up, one character (Cindy), 56 frames,
1344×768, `minimax_h3_ref2va` on the 8-step turbo LoRA; RTX 5090, local ComfyUI. The files and
stills are kept outside the repo (the user's comparison folder).

The numbers below are this test's own (a new face box and a new scale for the Laplacian), so they
compare within this section, not with the tables above. Face sharpness: variance of the
Laplacian on a face crop resized to 620×500. Shimmer: frame-to-frame change of the fine detail
against the source's. Drift: mean difference from the source at 480×270.

**t01's upscales** (frame 45 and 10 face crops, forehead and ear zooms):

| t01 | time | face (source 0.43) | shimmer | drift |
|---|---|---|---|---|
| H3 latent 2x (step 7 of 8) | 36 s | 0.93 | 1.00x | 3.07 |
| H3 latent 2x + SeedVR2 to 4K | 296 s | 8.42 | 1.05x | 3.12 |
| LTX Refine 2x (2688×1536) | 199 s | 1.17 | 0.96x | 1.41 |
| LTX Refine to 4K | 471 s | 1.31 | 0.98x | 3.50 |
| H3 latent 2x, `--detail 2` (step 5 of 8) | 65 s | (0.62 vs the 2x's 0.68 on another box) | | 4.05 |

- On a medium close-up LTX at 2x does not leave the face soft, unlike the medium shot above.
  It is the most faithful (least drift: the tiara keeps its shape) and the steadiest, and the
  user saw more surface detail in it than in SeedVR2's: the forehead's skin, the mass of hair
  around the ear. SeedVR2's is the finer edge detail: single flyaway hairs, lashes, jewellery.
  LTX straight to 4K adds nothing over its 2x but drift.
- H3's latent re-sample re-reads the references: the tiara takes the reference's blue stones,
  which the take didn't have. Starting it two steps earlier (`--detail 2`) on the turbo LoRA
  adds drift (more of the reference), not detail.

**Native 2688×1536 renders** (each a new performance, compared by eye and face crops):

| take | model, steps | time | face |
|---|---|---|---|
| t02 | `minimax_h3_ref2va`, 8-step turbo | 1:53 | soft; glowing blue strands across the dress and table: an artifact at twice the trained size |
| t03 | `h3_hybrid`, 8-step turbo | 1:48 | 0.38: clean and coherent, smooth skin |
| t04 | `h3_hybrid`, 20 steps, no LoRA (`res_multistep`) | ~3:25 | 0.67: lashes, teeth, a few marks on the skin |
| t05 | `h3_hybrid`, 20 steps, no LoRA | ~3:25 | 1.03: the crispest; the reference's likeness held |
| t06 | `h3_hybrid`, 20 steps, at 1344×768, then latent 2x (from step 18 of 20) | 1:03 + 1:02 | 0.77: clean, a step below t05 |

- The smoothness at 2K was the turbo LoRA (`minimax_h3_ref2v_turbo_8step_v1.0_768p`: distilled
  at 768p for 8 steps), not the reference: the character's picture goes in whole at 1328×1760
  (`ref_image_size: max` only scales a short edge over 2048 down). Freckles in the reference
  still mostly don't carry: in a full-length picture they are a few pixels each.
- Memory was no issue at 2688×1536 on the 5090, nor for a latent 1.5x of t05 to 4032×2304
  (4K by `--scale 1.5`: any eighth from 1 to 4 whose size lands on the 32 grid).
- 768 then 2x against native: the upscale re-draws only the last steps on a composition
  decided at 768, so lashes, teeth and filigree stay a 768 picture's; native draws them at 2K
  from the first step.

**t05 to 4K:**

| t05 | time | face | chest | dress |
|---|---|---|---|---|
| native 2688×1536 | | 1.03 | 0.37 | 1.01 |
| + SeedVR2 to 4K (1.43x) | 4:46 | 15.89 | 2.67 | 5.41 |
| + H3 latent 1.5x (4032×2304, from step 18) to 4K | 2:26 | 2.43 | 0.72 | 1.82 |

- The latent pass, re-drawing only the last 2 of 20 steps at three times H3's size, keeps t05
  and adds little; SeedVR2 adds lashes, teeth, tiara, backlit hairs and skin grain. It falters
  on fast mouth movement (frame 45, mid-open: a jagged lower row of teeth, cleaner once the
  mouth settles).
- SeedVR2's 4K is fine detail on a 2K structure: it reads as 4K at a viewing distance;
  close-up, the texture is evenly sharp and fine edges can harden.

**Where this leaves it (the user's read):** clear, crisp detail needs the 20-step base, not the
turbo. The best picture was Hybrid at 20 steps, native 2688×1536, then SeedVR2 to 4K (about 3.4
minutes a 2.3 s shot, plus SeedVR2). For a take already approved at 1344×768, latent 2x then
SeedVR2 still keeps the performance. LTX at 2x stays the faithful, steady option where H3's
re-sample would redraw a prop.
