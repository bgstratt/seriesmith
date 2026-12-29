# Steppe as an upscale method

**Dropped 2026-12-23.** The user doesn't want a node that calls out every time it runs. Steppe's
loader node does: on every model load it calls `catalog.report_updates()`, which fetches the
repository's `config.json` from Hugging Face (`hf_hub_download(..., etag_timeout=5)`), even when
the model is already on disk. Its download of a missing model on first use would have been fine.

Both commits were reverted:
- 8019a942: the take's `method: "steppe"`;
- 32bbce34: Steppe as a crop's upscale, beside Kandinsky ImageSR.

The pack is in ComfyUI's `custom_nodes\.disabled`. Nothing had used Steppe but the one live test
below, and the comparison had already ruled it out as a default.

What follows is the record as it stood.

Steppe 2.0 (TensorForger's ComfyUI-Steppe, v2.0.0) as a take's upscale: `method: "steppe"`.
Its video upscalers enlarge a latent 2x without a sampler, and the result is decoded by the
model's own VAE. Started 2026-12-21, after the comparison below; the user wanted it as an
alternative to the H3 re-sample, not a replacement for it.

## What it takes

- **H3** (`steppe_h3_video_259M_4step`, `_base`; MiniMax H3 Community licence): H3's 24-channel
  video latent. Every target whose video VAE is H3's (`steppe_family`: the target's
  `video_vae` file names H3's video VAE).
- **Wan 2.1's VAE** (`steppe_wan_2_1_200M_1step`, `_base`; MIT): Wan 2.1 and Wan 2.2 14B, so
  `wan22_i2v` and `wan22_vace` (their workflow loads `wan_2.1_vae.safetensors`). Not
  `wan22_ti2v` (5B, Wan 2.2's own 48-channel VAE).
- **Not LTX**, FLUX video or the hosted models: Steppe has no upscaler for their latents.
  Steppe's image upscalers (AyVAE-2D) are the crops' (PLATE_VARIANTS.md), not takes'.

Steppe's temporal 2x (double frame rate) isn't used: the shows are 24 fps.

## The job

- The latent: an H3 take's kept one (`<stem>.latent.safetensors`, its video part through
  `LTXVSeparateAVLatent`), route `latent`; otherwise the take's frames through the model's VAE
  (`VAEEncode`), route `vae`. H3's VAE is the one a render would load now (`choose_vae`, the
  MT int8 first); Wan's is `wan_2.1_vae.safetensors`.
- `SteppeUpscaleLatent` once up to 2x, twice past it (`steppe_passes`), at the pack's
  defaults: hff -1, guidance 1, steps 0 (the model's own count), spatial only. `h3_tiling`
  `auto` on H3's loader. The seed is the take's.
- `VAEDecodeTiled` (512, 64; 64 frames, 8), fitted (lanczos) to the size, then
  `SeriesmithFinishUpscale` against the take's frames, as after SeedVR2, and `H3SaveUpscale`
  with the take's audio copied on.
- `steppe_model`: `fast` (default: H3's four-step, Wan's one-step), `base`, or a file name.
  In the dialog, the master recipe (a target section's `method`/`steppe_model`), a shot's
  recipe, the API and `seriesmith upscale --method steppe --steppe-model`.
- Readiness asks for the pack's node and, for a Wan take, Wan 2.1's VAE. It can't ask for
  Steppe's model files: its loader lists its catalogue whether downloaded or not, and fetches a
  missing one from Hugging Face when the job runs (and its config on loading). The Features
  window (`upscale.steppe_video`) downloads them first, sha256-checked.

## The comparison (2026-12-21)

What's Your 20? ep01 sh170 t04 (H3 Hybrid, 768x1344, 56 frames), each in a fresh ComfyUI on
the RTX 5090, judged at the show's 1080x1920 delivery:

| | time | size |
|---|---|---|
| H3's own latent upscale, the show's recipe (1.5x, re-sampled from step 7) | 40 s | 1152x2016 |
| Steppe 4-step | 16 s | 1536x2688 |
| Steppe 4-step, hff 0.95 (the pack's example) | 20 s | 1536x2688 |
| Steppe base | 42 s | 1536x2688 |

Sharpness about the same at delivery size; Steppe redrew small things (earrings, a ring,
pearls a little square, teeth uneven in one frame), where H3's re-sample kept them. The user:
"the built in h3 upscaler is much cleaner than steppe at any level on faces, and detail". So
Steppe is a choice, never a default. The comparison skipped the show's frequency-split finish
and the clips' sound.

## Checklist

- [x] `upscale.py`: `STEPPE_VIDEO`, `steppe_family`, `steppe_file`, `steppe_readiness`,
      `_plan_steppe`, `steppe_graph`, its record, description, settings and readiness in
      `not_ready`; a delivery size sets its scale as for SeedVR2
- [x] `core/recipes.py`: the method and `steppe_model`
- [x] API (`steppe_model`, options' `steppe`), master's load key, the status's `steppe_model`,
      MCP's upscale tool, the command's `--steppe-model`
- [x] Features: `upscale.steppe_video` (the pack, four files, sha256)
- [x] The editor: the Upscale dialog's Steppe and its model, the master recipe's, a take's
      upscale badge
- [x] Tests: `tests/test_phase13.py::PixelUpscaleTest::test_steppe`, the editor's upscale and
      request tests
- [x] Run live on an H3 take (2026-12-23, What's Your 20? arc 1 ep03 sh015 t01, from the editor;
      torch 2.16, Triton 3.9):
      - route `latent`, the 4-step model, 2x: 768x1344 to 1536x2688, 39 frames;
      - 22 s in ComfyUI, the take's audio copied on;
      - faithful to the take: edges a little crisper, nothing redrawn. The shot is mostly
        shallow focus, so there was little to sharpen.

      Loading a model, the pack read its repository's `config.json` on Hugging Face (a HEAD
      request). That is only an update notice (`catalog.report_updates`), and it never
      downloads anything. A failure is caught, with a 5 s timeout, so offline it costs up to
      5 s and the job runs.
- [ ] Run live on a Wan 2.2 14B take
