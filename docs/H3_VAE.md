# H3's MT video VAE: the comparison

Measured 2026-12-07 on an RTX 5090 with ComfyUI 0.45. The result: every H3 model prefers
the MT video VAE once it's installed, the int8 file first. This is the record of why. How to
install it, and how a show keeps the stock one, is in [FULL_SETUP.md](FULL_SETUP.md).

## What it is

[lovartai/H3-VAE-MT](https://huggingface.co/lovartai/H3-VAE-MT) is H3's video VAE with its
decoder fine-tuned and its encoder left as it was. The latents are the same, so takes already
rendered decode and upscale with it, and ComfyUI's own `VAELoader` loads it. MiniMax H3 Community
License. Four files were compared:

| | File |
|---|---|
| Stock fp16 | `minimax_h3_video_vae_fp16` |
| Stock int8 | `minimax_h3_video_vae_int8_convrot` |
| MT fp16 | `minimax_h3_video_vae_mt_fp16` (lovartai) |
| MT int8 | `minimax_h3_mt_video_vae_int8_convrot` (Kijai) |

Its **audio** VAE was not tried here and isn't used: its own published figures are worse than
the stock one's on a single round (SI-SDR 13.84 to 9.97).

## How it was measured

Kept latents were decoded by each file, so a shot's decodes differ only by the VAE.

- **Sharpness** is the mean strength of fine detail (a Laplacian of the luma) over the whole
  shot. It counts specks and noise as detail too.
- **Steady texture** and **steady edges** are the fine detail that stays put over six frames,
  on the stillest half of the picture. Edges are its strongest tenth by gradient. This is what
  tells texture from speckle.
- **Flicker** is the change from frame to frame on the stillest half.

There's no true picture to compare with, so a PSNR against the stock decode says how different
two decodes are, not which is better. The user judged that, side by side.

## One decode, as a render does it

Eight takes at 1344x768. MT fp16 against stock fp16:

| Shot | Sharpness | Steady texture | Steady edges | Flicker, stock to MT |
|---|---|---|---|---|
| sh1610, live action, a close face | +2% | +5% | -13% | 0.83 to 0.84 |
| sh2190, live action, a group | -4% | +2% | 0% | 1.60 to 1.51 |
| sh010, live action, a store | -4% | -8% | -7% | 1.11 to 0.97 |
| sh3110, puppets | -11% | -12% | -8% | 1.60 to 1.24 |
| sh7242, puppets | -6% | -17% | -28% | 0.57 to 0.49 |
| sh1770 | -8% | -8% | +2% | 0.47 to 0.47 |
| sh3022 | -7% | -8% | -5% | 0.99 to 0.84 |
| sh4210, fast motion | -8% | too much motion to say | too much motion to say | 26.5 to 26.5 |

- MT is softer by the numbers on seven of the eight. By eye, much of what goes is coloured
  specks.
- MT is brighter by about 1 to 2 levels of 255.
- The user found MT slightly better on most of the shots, and saw little difference on sh1770.

## A 2x latent upscale

Five takes re-sampled to 2688x1536 from step 7 of 8, each upscaled latent decoded by each file:

| Shot | Sharpness | Steady texture | Steady edges | Decode, MT fp16 | Decode, MT int8 |
|---|---|---|---|---|---|
| sh1610, live action | +4% | +4% | -1% | 28 s | about 13 s |
| sh2190, live action | -5% | -1% | -4% | 41 s | 19 s |
| sh010, live action | -7% | -5% | -10% | 41 s | 17 s |
| sh3110, puppets | -8% | -8% | -2% | 36 s | 16 s |
| sh7242, puppets | -4% | -7% | -8% | 17 s | 7 s |

- Less texture is lost than on the plain decode of the puppet shots, and almost none on faces.
- On the close face, MT's fine texture changes about 20% more from frame to frame. Stills can't
  say whether that's grain or shimmer.
- Stock fp16 decodes in the same time as MT fp16.

## int8 against fp16

MT int8 is 58 to 61 dB from MT fp16 on the upscales, with no difference seen, and decodes about
2.3 times as fast. Kijai's card says int8 needs ComfyUI 0.36 or later for its full speed. The
user chose int8.

The **stock** int8 still ranks after the stock fp16: it was as close by PSNR in an earlier test
(2026-11-10), but its gradients banded a little on skin, zoomed in.

## Through the VAE more than once

Three takes' stock decodes encoded and decoded again, one and three times, by the same VAE. PSNR
against the first decode:

| Shot | Stock, 1 round | MT, 1 round | Stock, 3 rounds | MT, 3 rounds |
|---|---|---|---|---|
| sh1610 | 43.0 | 45.9 | 35.7 | 43.8 |
| sh2190 | 38.5 | 39.4 | 32.9 | 36.3 |
| sh3110 | 36.6 | 36.8 | 30.6 | 33.1 |

The stock VAE also darkens the picture by about 1 level a round, and MT barely drifts. A render
and an upscale from its latent go through once. What goes through again is the face pass, an
upscale of a take with no kept latent, and a `continuous` shot that can't use the previous
take's latent.

## What was decided

- The order is MT int8, MT fp16, stock fp16, stock int8, the first one installed
  (`models.video_vae` `prefer` in each H3 target). The stock fp16 stays the file a new install
  downloads; the MT ones are optional in Features.
- A show's `model_families` comes before that order.
- Latent upscales and Refine faces choose the same way (`upscale.choose_vae`, `post.face_vae`).
  Before, they loaded the stock file by name.

## Not tested

- A whole face pass, or an upscale through the VAE, made with MT.
- A cut that mixes stock and MT takes: with MT 1 to 2 levels brighter, a join inside one scene
  is where it would show.
