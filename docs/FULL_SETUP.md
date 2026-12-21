# Full setup

[Getting started](QUICKSTART.md) gets you writing, rendering, cutting and
exporting on the models you already have. This page is everything on top of that, grouped
by what it gives you: the node packs, model files, LoRAs and other software for each
feature.

You only need the parts for what you use. Install any of it in any order.

## Install it from the editor

You don't have to do any of this by hand. **Settings → Features…** lists every feature on
this page, grouped the same way:
- what's already installed is ticked;
- tick the rest you want, and the window shows how much it will download;
- press **Install**.

seriesmith then puts each piece in:
- **model files** go into ComfyUI's `models/` folders;
- **ffmpeg** is a full build downloaded into seriesmith's own folder.

The window shows each item's progress. A stopped download resumes where it left off next
time.

Three kinds of piece you put in yourself, and the window says how for each one missing:
- **node packs**: install them with ComfyUI-Manager (or clone the repo the window names
  into `custom_nodes/`), then restart ComfyUI;
- **Python packages**: the window gives the pip command for the Python that uses them,
  to copy and run;
- **the Comfy API key** the hosted models run on (Hosted models): set it in **Settings**.

A ComfyUI node pack may neither install Python packages while it runs nor install other
node packs (the Comfy Registry's rules), so seriesmith doesn't.

Mix and match as you like: for example, RTX Video Super Resolution instead of Real-ESRGAN
for pixel upscales, or SeedVR2 without the H3 latent upscaler.

The **What's missing** window has an **Install** button too, beside each missing file
that has a known download and beside each missing node. For a node it names the pack that
provides it and how to put it in (or links seriesmith's own); for one of ComfyUI's own
nodes it says to update ComfyUI.

**Gated models.** LTX-2.5 and the FLUX models are gated on Hugging Face:
1. Accept the licence on the model's page (the window links it).
2. Make a read token on huggingface.co (Settings → Access Tokens).
3. Paste the token into **Settings → Hugging Face token**, or set `HF_TOKEN`.

**Where it installs.** Inside ComfyUI, seriesmith uses that ComfyUI's own folders. The
standalone editor asks the ComfyUI on this machine where its folders are. For a ComfyUI it
can't ask, set **Settings → Folders → ComfyUI folder**.

To see what's still missing without installing anything: each model picker's **What's
missing** window, or `seriesmith targets` with ComfyUI running.

This page isn't the list of every model seriesmith supports. That list, with every file,
folder and link, is [INSTALL.md, section 4](../INSTALL.md#4-models).

- [Install it from the editor](#install-it-from-the-editor)
- [At a glance](#at-a-glance)
- [Rendering video](#rendering-video)
- [Pictures: characters, places, props and keyframes](#pictures-characters-places-props-and-keyframes)
- [Sound: voices and recorded dialogue](#sound-voices-and-recorded-dialogue)
- [Upscaling](#upscaling)
- [Post-processing](#post-processing)
- [Master, publish and the export](#master-publish-and-the-export)
- [360s and turned views](#360s-and-turned-views)
- [Software outside ComfyUI](#software-outside-comfyui)

By hand instead: put each model file in the ComfyUI `models/` folder named beside it
(`models/loras/`, `models/vae/`, ...). ComfyUI also reads `models/unet/` for `diffusion_models` and
`models/clip/` for `text_encoders`. Install node packs with ComfyUI-Manager or by
cloning them into `custom_nodes/`, then restart ComfyUI.

## At a glance

| For | Node packs | Model files | Other |
|---|---|---|---|
| MiniMax H3 at full quality and speed | | H3's 4 files, 2 turbo LoRAs | |
| Shots that carry on from the one before | | H3 FL2VA's model, 2 turbo LoRAs | |
| Reference pictures and keyframes | | Krea 2's 3 files; Qwen-Image 2.1's, or FLUX.2 Klein's 3 | |
| Location tours | | H3 FL2VA's | |
| Generated voice samples | ComfyUI-LTXVideo | LTX-2.5's transformer, text encoder, audio VAE | |
| Recorded dialogue | | | faster-whisper; demucs for `dub_keep_foley`; seriesmith's node pack for the vocal stem (optional) |
| Music cues and songs | | Stable Audio 3 Medium's 2 (score); YuE2's checkpoint (songs), SheetSage2's for a theme from a recording; ACE-Step 1.5's 4; ACE Music V1 Flash's 1 (songs) | |
| Ambience beds | ComfyUI-MMAudio | MMAudio's 4 files (or Stable Audio 3 Small SFX's 2) | |
| Effects from the picture | ComfyUI-LTXVideo for LTX-2.3 Foley; ComfyUI-HunyuanVideo-Foley for Hunyuan | H3 FL2VA's 4 files (or LTX-2.3 Foley's 7, HunyuanVideo-Foley XL's 3) | |
| Voices only (the takes' voices without their music) | seriesmith's node pack (its vocal-stem node) | Hybrid Demucs's weights (Features: Vocal stem; a copy torchaudio downloaded before counts) | |
| Upscaling H3 takes | None on ComfyUI 0.44 or later; before that Comfyui_Minimax_h3_latent_Upscaler or its Plus version, and comfyui-obvpm-timeline for takes over 5.5 s | H3's latent upscaler | |
| Upscaling any take | Nvidia RTX Nodes (optional); ComfyUI-LTXVideo (the LTX detail pass) | RealESRGAN, SeedVR2, or LTX-2.5 and its detail LoRAs | |
| Post-processing | | RealESRGAN / SeedVR2 7B / SUPIR + SDXL; RAFT for motion blur | |
| Refine faces (post) | ComfyUI-H3-FaceRefine | H3 Ref2VA's files (above) and `face_yolov8m.pt` | `insightface` in ComfyUI's Python |
| Master and publish | | | a title font (ffmpeg comes with seriesmith) |
| 360s and turned views | | 3 LoRAs | |
| Relights, and Turn without its LoRA | | any edit picture model (FLUX.2 Klein edit by default) | |
| Hosted models (Comfy Router), Comfy Cloud, deployments | | | a Comfy API key; comfy-sdk |
| Local renders through comfy-api-proxy (optional) | | | `pip install comfy-api-proxy` |
| The count check: more people in a take than its shot has (optional) | ComfyUI-Impact-Subpack (or `pip install ultralytics` for ComfyUI's Python) | 2 YOLOv8 detectors (Features: Count check) | |

## Rendering video

seriesmith renders on whichever video model is installed: see
[Which models it uses](QUICKSTART.md#which-models-it-uses). The default, and the one every
feature is built around, is **MiniMax H3 Ref2VA**. It keeps characters and places like
their pictures and lip-syncs what they say.

**MiniMax H3 Ref2VA** (`minimax_h3_ref2va`):

| File | Folder | Download |
|---|---|---|
| `minimax_h3_ref2va_pruned_int8_convrot.safetensors` | `diffusion_models` | [Comfy-Org/MiniMax-H3](https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/diffusion_models/minimax_h3_ref2va_pruned_int8_convrot.safetensors) |
| `qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors` | `text_encoders` | [Comfy-Org/MiniMax-H3](https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors) |
| `minimax_h3_video_vae_fp16.safetensors` | `vae` | [Comfy-Org/MiniMax-H3](https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/vae/minimax_h3_video_vae_fp16.safetensors) |
| `minimax_h3_audio_vae_fp32.safetensors` | `vae` | [Comfy-Org/MiniMax-H3](https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/vae/minimax_h3_audio_vae_fp32.safetensors) |
| `minimax_h3_ref2v_turbo_8step_v1.0_768p_comfyui_bf16.safetensors` (final pass) | `loras` | [lightx2v/Minimax-h3-Turbo](https://huggingface.co/lightx2v/Minimax-h3-Turbo/resolve/main/minimax_h3_ref2v_turbo_8step_v1.0_768p_comfyui_bf16.safetensors) |
| `minimax_h3_ref2v_lightx2v_turbo_4step_v0.1_resized_avg_rank_20_bf16.safetensors` (proxy pass) | `loras` | [Kijai/MiniMax-H3_comfy](https://huggingface.co/Kijai/MiniMax-H3_comfy/resolve/main/loras/minimax_h3_ref2v_lightx2v_turbo_4step_v0.1_resized_avg_rank_20_bf16.safetensors) |

- **The two LoRAs** are accelerators. Without them a pass still renders, on the slower
  base preset, and the take says so.
- **Sparse attention** makes H3 much faster at large sizes. Every H3 model, the H3 still and
  the location tours use ComfyUI's own (Spark), which needs ComfyUI 0.48 or newer and no
  pack. An older ComfyUI renders without it, slower, and the take says so.
- **The MT video VAE** (optional, Features: H3 MT video VAE) is lovartai's fine-tune of H3's
  video decoder. Once it's in `models/vae/`, every H3 model's renders and upscales, and
  Refine faces, use it instead of the stock one. With several installed, the order is MT
  int8, MT fp16, stock fp16, stock int8;
  [`model_families`](#renamed-or-merged-model-files-model_families) sets another for a show.
  Both files: [int8](https://huggingface.co/Kijai/MiniMax-H3-experimental/resolve/main/minimax_h3_mt_video_vae_int8_convrot.safetensors),
  [fp16](https://huggingface.co/lovartai/H3-VAE-MT/resolve/main/comfy/minimax_h3_video_vae_mt_fp16.safetensors).
- **The default H3 stack** wants a recent NVIDIA card. seriesmith is developed on a 32 GB
  RTX 5090.

**Shots that carry on from the one before** (`continuous: first`) render on
**MiniMax H3 FL2VA**. FL2VA uses H3's text encoder and VAEs, plus:

| File | Folder | Download |
|---|---|---|
| `minimax_h3_fl2va_pruned_int8_convrot.safetensors` | `diffusion_models` | [Comfy-Org/MiniMax-H3](https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/diffusion_models/minimax_h3_fl2va_pruned_int8_convrot.safetensors) |
| `minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors` | `loras` | [lightx2v/Minimax-h3-Turbo](https://huggingface.co/lightx2v/Minimax-h3-Turbo/resolve/main/minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors) |
| `minimax_h3_fl2v_lightx2v_turbo_4step_v0.1_comfy.safetensors` | `loras` | [Kijai/MiniMax-H3_comfy](https://huggingface.co/Kijai/MiniMax-H3_comfy/resolve/main/loras/minimax_h3_fl2v_lightx2v_turbo_4step_v0.1_comfy.safetensors) |

FL2VA also runs the editor's **location tours**.

**Other models.** FastH3 Omni, H3 Singularity (a community fine-tune of H3 Ref2VA), H3 Hybrid (a merge
of H3's two checkpoints, for Ref2VA's lattice on thin things), LTX-2.5
(it makes its own sound), LTX-2.3 ingredients, and Wan 2.2 I2V, 5B and VACE (Wan makes no
sound) are listed file by file in
[INSTALL.md, Everything, by model family](../INSTALL.md#everything-by-model-family), and
each is a line in Features. All of them use core ComfyUI nodes, except LTX-2.5 + MSR (two
packs, Features names them). LTX-2.5's extras are lines of their own: the duration head
(`dur: model`), the dev transformer (its quality profile) and the ingredients IC-LoRA
(reading reference sheets, with ComfyUI-LTXVideo). The hosted models on Comfy Router need
no files, only a Comfy API key ([SETUP.md](SETUP.md); Features: Hosted models).

## What's installed: `seriesmith targets`

Run `seriesmith targets` (with ComfyUI running). It prints one
line per target, `ready`, `degraded`, `not_ready` or `unknown` (ComfyUI didn't answer),
and under it every file that target is missing, with the models folder it goes in and
where to download it:

```
  ltx2                 degraded   missing 1 optional
      optional    duration_head ltx-2.5-duration-head-bf16.safetensors  [feature off: dur: model (duration head)]
                  -> models/model_patches/   https://huggingface.co/Lightricks/LTX-2.5/...
```

Add an episode (`seriesmith targets Shows\ep05`) to use its series config (the pass
blocks' model and LoRA, `model_families`) and mark the episode's target. `--json` prints
the same as data.

- **Required** files (the model, text encoder, VAEs): without one the target can't render.
  Its shots are skipped when you queue them, and the message names the file, the folder
  and the download link.
- **Accelerators** (the turbo LoRAs, LTX 2.3's distilled checkpoint): without one the
  shot still renders, on the pass's slower `base` settings (more steps, no turbo LoRA),
  and the take says so.
- **Optional** files (the LTX duration head): only their feature is off (`dur: model`
  renders the estimate).

In the editor, a missing file with a link has an **Install** button in the model
picker's **What's missing** window, and **Settings → Features…** installs a whole model (or
an upscaler, a node pack, ffmpeg) at once. A link is only given when ComfyUI's own
templates, your saved workflows or ComfyUI-Manager's model list record it. Otherwise the line says to search for the exact
file name. If you have a file of the same family under another name (another
precision, a merge), it is used instead, and the take notes which file it was.

## Pictures: characters, places, props and keyframes

**Krea 2** draws the character sheets, props and location plates (`krea2`, the default
picture model):

| File | Folder | Download |
|---|---|---|
| `krea2_turbo_fp8_scaled.safetensors` | `diffusion_models` | [Comfy-Org/Krea-2](https://huggingface.co/Comfy-Org/Krea-2/resolve/main/diffusion_models/krea2_turbo_fp8_scaled.safetensors) |
| `qwen3vl_4b_fp8_scaled.safetensors` | `text_encoders` | [Comfy-Org/Krea-2](https://huggingface.co/Comfy-Org/Krea-2/resolve/main/text_encoders/qwen3vl_4b_fp8_scaled.safetensors) |
| `wan_2.1_vae.safetensors` | `vae` | [Comfy-Org/Wan_2.2_ComfyUI_Repackaged](https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/vae/wan_2.1_vae.safetensors) |

**Qwen-Image 2.1** draws shot keyframes from the characters' and places' pictures when it's
installed (`qwen_image_21`; its files are in [INSTALL.md](../INSTALL.md#everything-by-model-family)).
Without it they're drawn on **FLUX.2 Klein 9B edit** (`flux2_klein_edit`), and without that on
the picture model:

| File | Folder | Download |
|---|---|---|
| `flux-2-klein-9b-kv.safetensors` | `diffusion_models` | [black-forest-labs/FLUX.2-klein-9b-kv](https://huggingface.co/black-forest-labs/FLUX.2-klein-9b-kv/resolve/main/flux-2-klein-9b-kv.safetensors) |
| `qwen_3_8b_fp8mixed.safetensors` | `text_encoders` | [Comfy-Org/flux2-klein-9B](https://huggingface.co/Comfy-Org/flux2-klein-9B/resolve/main/split_files/text_encoders/qwen_3_8b_fp8mixed.safetensors) |
| `flux2-vae.safetensors` | `vae` | [Comfy-Org/flux2-dev](https://huggingface.co/Comfy-Org/flux2-dev/resolve/main/split_files/vae/flux2-vae.safetensors) |

The other picture models (Z-Image Turbo, Qwen-Image 2.1, FLUX.3 Klein, MOSS-Image, FLUX.1 Kontext,
Qwen-Image-Edit Rapid) are in [INSTALL.md](../INSTALL.md#everything-by-model-family).

Which one makes what is the series config's `refs` block (`target`, `keyframe_target`,
`voice_target`; [AUTHORING.md](AUTHORING.md)), the editor's per-episode choice, or a
ref's own. Every picture model, and the voice model:

| image target | what it is |
|---|---|
| `krea2` | Krea 2 turbo, text to image (the default for refs) |
| `z_image_turbo` | Z-Image Turbo, fast text to image |
| `flux2_klein` | FLUX.2 Klein 9B, text to image |
| `flux2_klein_edit` | FLUX.2 Klein 9B with up to 4 reference images (the default for keyframes when Qwen-Image 2.1 isn't installed; without either, keyframes use the refs model) |
| `flux_kontext` | FLUX.1 Kontext dev, with one reference image |
| `minimax_h3_still` | MiniMax H3 — the video model, rendering 5 frames and keeping the first, with up to 9 reference images. No second model stack to install if you already render on H3 |
| `qwen_image_21` | Qwen-Image 2.1 — one model for both jobs: text to image for a character's own views, an edit of up to 16 reference images for a variant's. Takes a real negative prompt, and its cfg, scheduler and denoise are ordinary sampler settings |
| `flux3_klein` | FLUX.3 Image Klein — like `qwen_image_21`, one model for both jobs: text to image, or an edit of up to 10 reference images. Takes a real negative prompt |
| `flux3_klein_turbo` | FLUX.3 Image Klein step-distilled: the same as `flux3_klein` in 16 steps, over twice as fast, without a negative prompt |
| `minimax_h3_image` | MiniMax-H3-Image, MiniMax's own image model — like `qwen_image_21`, one model for both jobs: text to image, or an edit of up to 16 reference images. 6 steps at cfg 1, drawing at about 4 MP. Its text encoder is H3's, so with H3 installed it adds the model (21 GB) and its VAE |
| `fasth3_omni_still` | FastH3 Omni as an image model, as `minimax_h3_still`: up to 9 reference images, 8 steps, no turbo LoRA |
| `fibo2_dev` | Bria's Fibo 2.0 Dev: text to image, or an edit of up to 4 reference images (relights too); 50 steps at cfg 5. Non-commercial licence (CC BY-NC 4.0) |
| `fibo2_edit_turbo` | Fibo 2.0 Edit Turbo: edits only (it needs a picture to start from), 4 steps at cfg 1. Non-commercial licence |
| `hidream_o1` | HiDream-O1-Image — like `qwen_image_21`, one model for both jobs: text to image, or an edit of up to 10 reference images. 40 steps at cfg 5 with a real negative prompt, drawing at about 4 MP. One checkpoint (15 GB at bf16) holds the model, its text encoder and VAE. MIT licence |
| `hidream_o1_dev` | HiDream-O1-Image Dev, distilled: the same as `hidream_o1` in 28 steps at cfg 1, without a negative prompt |
| `ideogram_46` | Ideogram 4.6 dev — one model for both jobs: text to image, or an edit of up to 4 reference images, in 12 steps. seriesmith writes its prompts as the JSON captions it was trained on (character, place, look, framing, and each picture by number), so nothing is left for a prompt rewriter to invent. Needs ComfyUI 0.48; gated, non-commercial licence (commercial use under US$1M a year in revenue) |
| `moss_image_sft` | MOSS-Image SFT, text to image: strong on lettering and layout, 50 steps at cfg 3 with a real negative prompt |
| `moss_image_base` | MOSS-Image Base: the model the SFT is tuned from, for LoRAs trained on the base |
| `qwen_rapid_aio` | Qwen-Image-Edit Rapid AIO: a 4-step all-in-one edit checkpoint, up to 3 reference images |
| `klein_erp_360` | FLUX.2 Klein 9B with a 360 outpaint LoRA: a plate as an equirectangular panorama (the Refs tab's **Make 360**) |
| hosted on Comfy Router: `krea_2_router`, `nano_banana_pro`, `nano_banana_2_1`, `gemini_3_1_flash_image`, `seedream_5_0`, `gpt_image_2`, `flux_kontext_pro`, `flux_2_pro`, `qwen_image_3`, `kling_image_o1` | one call a picture, nothing to install; most take reference images |

| audio target | what it is |
|---|---|
| `ltx2_voice` | LTX-2.5 audio-only: one speaking voice saying a line from the script, from the character's `voice` line, or continuing the voice ref's own sample when it has one (the default for voices) |
| `drama3` | Fish Audio Drama 3 (ComfyUI-Drama3): a character's sample cloned, the words alone sent; with no sample, its own voice steered by the `voice` line |
| `qwen3_tts` | Qwen3-TTS 1.7B (ComfyUI-Qwen-TTS): a voice designed from the character's description, then cloned from their sample |
| `moss_tts` | MOSS-TTS v1.5 (MOSS-TTS-ComfyUI): a voice designed from the character's description on the 1.7B VoiceGenerator, then cloned from their sample on the 4B Local-Transformer, at 48 kHz. A line's note (`NARRATOR (booming, movie-trailer): ...`) is said that way, in the cloned voice |
| `fishaudio_drama3` | Drama 3 hosted, through ComfyUI's Fish Audio partner nodes: the sample cloned on Fish Audio's side, paid per take on the Comfy API key |

What each picture model takes (generated from the models by `python tools/make_refs_md.py`):

<!-- BEGIN PICTURE MODELS (generated by tools/make_refs_md.py — do not edit) -->

| Picture model | | Runs on | Reference pictures | Makes |
|---|---|---|---|---|
| `fasth3_omni_still` | Omni still | your ComfyUI | up to 9 | edits and new pictures |
| `fibo2_dev` | Fibo | your ComfyUI | up to 4 | edits and new pictures |
| `fibo2_edit_turbo` | Fibo turbo | your ComfyUI | up to 4 | edits and new pictures |
| `flux2_klein` | Klein | your ComfyUI | none | new pictures |
| `flux2_klein_edit` | Klein edit | your ComfyUI | up to 4 | edits and new pictures |
| `flux3_klein` | Klein 3 | your ComfyUI | up to 10 | edits and new pictures |
| `flux3_klein_turbo` | Klein 3 turbo | your ComfyUI | up to 10 | edits and new pictures |
| `flux_kontext` | Kontext | your ComfyUI | up to 1 | edits and new pictures |
| `hidream_o1` | HiDream O1 | your ComfyUI | up to 10 | edits and new pictures |
| `hidream_o1_dev` | HiDream O1 Dev | your ComfyUI | up to 10 | edits and new pictures |
| `ideogram_46` | Ideogram 4.6 | your ComfyUI | up to 4 | edits and new pictures |
| `klein_erp_360` | Klein 360 | your ComfyUI | up to 1 | new pictures |
| `krea2` | krea2 | your ComfyUI | none | new pictures |
| `krea2_raw` | Krea 2 Raw | your ComfyUI | none | new pictures |
| `minimax_h3_image` | H3 Image | your ComfyUI | up to 16 | edits and new pictures |
| `minimax_h3_still` | H3 still | your ComfyUI | up to 9 | edits and new pictures |
| `moss_image_base` | MOSS base | your ComfyUI | none | new pictures |
| `moss_image_sft` | MOSS | your ComfyUI | none | new pictures |
| `qwen_image_21` | Qwen 2.1 | your ComfyUI | up to 16 | edits and new pictures |
| `qwen_rapid_aio` | Rapid AIO | your ComfyUI | up to 3 | edits and new pictures |
| `z_image_turbo` | Z-Image | your ComfyUI | none | new pictures |
| `flux_2_pro` | Flux 2 Pro | Comfy Router | up to 8, as links | edits and new pictures |
| `flux_kontext_pro` | Kontext Pro | Comfy Router | up to 4, as links | edits and new pictures |
| `gemini_3_1_flash_image` | Gemini Flash | Comfy Router | up to 3, inline | edits and new pictures |
| `gpt_image_2` | GPT Image | Comfy Router | up to 8, as links | edits and new pictures |
| `kling_image_o1` | Kling Image | Comfy Router | up to 10, as links | edits and new pictures |
| `krea_2_router` | Krea 2 (Router) | Comfy Router | none | new pictures |
| `nano_banana_2_1` | Nano Banana | Comfy Router | up to 6, inline | edits and new pictures |
| `nano_banana_pro` | Nano Banana Pro | Comfy Router | up to 6, inline | edits and new pictures |
| `qwen_image_3` | Qwen Image | Comfy Router | up to 3, as links | edits and new pictures |
| `seedream_5_0` | Seedream | Comfy Router | up to 10, as links | edits and new pictures |

<!-- END PICTURE MODELS -->

## Sound: voices and recorded dialogue

H3 and LTX-2.5 make a shot's sound themselves. These are for the rest.

**Generated voice samples** give each character a voice sample. A shot whose audio is
`clone` then speaks its lines in that voice (`ltx2_voice`). This needs
[ComfyUI-LTXVideo](https://github.com/Lightricks/ComfyUI-LTXVideo) (its audio-only nodes)
and three of LTX-2.5's files:

| File | Folder | Download |
|---|---|---|
| `ltx-2.5-22b-distilled-transformer-comfy-int8-convrot.safetensors` | `diffusion_models` | [Lightricks/LTX-2.5](https://huggingface.co/Lightricks/LTX-2.5/resolve/main/diffusion_models/ltx-2.5-22b-distilled-transformer-comfy-int8-convrot.safetensors) |
| `gemma4-12b-with-proj-ltx-2.5-comfy-int8-convrot.safetensors` | `text_encoders` | [Lightricks/LTX-2.5](https://huggingface.co/Lightricks/LTX-2.5/resolve/main/text_encoders/gemma4-12b-with-proj-ltx-2.5-comfy-int8-convrot.safetensors) |
| `ltx-2.5-audio-vae-bf16.safetensors` | `vae` | [Lightricks/LTX-2.5](https://huggingface.co/Lightricks/LTX-2.5/resolve/main/vae/ltx-2.5-audio-vae-bf16.safetensors) |

ComfyUI-LTXVideo also lets the `ltx2` video model read reference sheets.

A character with no `voice_sample` still has a voice ref: generating one and picking it
writes `refs/voices/<id>.wav` **and** adds the `voice_sample` line to `series.json` for
you (the only thing the editor writes there). `seriesmith refs <ep> --voices` does the
same from the command line, and `--from-take sh020:3:1.2-6.4` makes a sample out of a
line the model already spoke in a take, with no model at all.

Generating a voice that **already has a sample** copies it: the first 1.5–2.5 seconds of the
sample (cut in a pause between words) are played to `ltx2_voice`, which carries on in that
voice with the character's line, and that head is cut off again. So a short or rough
recording, or a few seconds cut from a take, becomes a clean sample of the character saying
their own words. The voice comes out close, not identical: listen before you pick.

Three voice models **clone** a sample instead of continuing it, sent the words alone; pick one
under **Voices with:** on the Refs tab, or as the series config's `refs.voice_target`:

- **Fish Audio Drama 3** (`drama3`): [ComfyUI-Drama3](https://github.com/PedroMarinhoDev/ComfyUI-Drama3),
  its codec, Qwen3-ASR (which hears the sample's words) and one size of its experts. The
  Features window downloads W4A8 (24.6 GB) and offers W6A8 (32.7 GB) and int8 (38.7 GB) beside
  it: the largest installed is used. Its experts (90% of the model) go in VRAM when the whole
  file and 4 GiB fit the GPU (W4A8 on a 32 GB card), else in system RAM with the free VRAM
  caching the ones in use, which runs from 8 GB cards up but wants about the file's size plus
  8 GB of RAM free besides everything else. Short of that, ComfyUI's RAM-pressure cache frees
  the model after each take, so the next loads it again (half a minute) and RAM runs out. Fish
  Audio Community License: free under USD 500k yearly revenue, credit "Built with Fish Audio".
- **Qwen3-TTS** (`qwen3_tts`): [ComfyUI-Qwen-TTS](https://github.com/flybirdxx/ComfyUI-Qwen-TTS)
  and three models (about 9 GB), downloaded by the Features window into
  `models/qwen-tts/<model>/`, where the pack reads them (not `models/qwen-tts/Qwen/`, as its
  README draws it). With no sample it designs the voice from the character's description. On
  transformers 5.21 or later its cloning needs the pack's fix for the Mimi encoder
  ([flybirdxx/ComfyUI-Qwen-TTS#115](https://github.com/flybirdxx/ComfyUI-Qwen-TTS/pull/115)).
- **MOSS-TTS** (`moss_tts`): [MOSS-TTS-ComfyUI](https://github.com/CloudRipple/MOSS-TTS-ComfyUI)
  and four models (about 28 GB), downloaded by the Features window into
  `models/mosstts/<model>/`, where the pack reads them: MOSS-VoiceGenerator (1.7B), which
  designs the voice from the character's description when there's no sample, the
  Local-Transformer v1.5 (4B), which clones the sample at 48 kHz, and their two audio
  tokenizers. Its Voice Clone takes no transcript: it clones from the voice alone. Apache 2.0.
- **Drama 3 on Comfy** (`fishaudio_drama3`): ComfyUI's own Fish Audio partner nodes, paid per
  take on the Comfy API key in Settings, nothing to download.

**Recorded dialogue** lip-syncs an episode to lines you recorded
([RECORDED_DIALOGUE.md](RECORDED_DIALOGUE.md)):

- `pip install faster-whisper numpy` for `seriesmith align` and the editor's Recording
  window. Install them in seriesmith's Python, or in any Python on PATH; the Recording
  window names the one it found and prints the exact `pip install` line for it. With an NVIDIA
  card, `pip install nvidia-cublas-cu12` there too: faster-whisper is built on CUDA 12 and
  doesn't bring its cuBLAS (ComfyUI's PyTorch has CUDA 13's), so without it Whisper runs on
  the CPU, minutes instead of seconds. Align runs in the Python of the server you start it
  from: seriesmith's own server uses seriesmith's Python, the editor inside ComfyUI uses
  ComfyUI's. Install these in the one you run align from; the Features window's command is
  for the server it's open on.
- The Whisper model align transcribes with: download it in the Features window (**Recorded
  dialogue** has the default, `medium.en`; each other model the Recording window offers is a
  line of its own, **Whisper large-v3 (align)** and so on). It goes into the Hugging Face
  cache, where faster-whisper looks; align reads it from there and never downloads it, so
  until it's there align stops and says to download it.
- `pip install demucs`, in ComfyUI's own Python (the portable build's
  `python_embeded\python.exe -m pip install demucs`), for the `dub_keep_foley` audio
  policy. It strips H3's own vocal and keeps the foley under yours. Its model (htdemucs, 80
  MB) you download in the Features window (**Keep H3's foley under your vocal**), into
  torch's hub cache where demucs looks; until it's there a take keeps no foley bed, and its
  notes say to download it.
- The **vocal stem** of a song (optional: `align --vocals`, and dub shots that hear the
  singing alone) is made on your ComfyUI by seriesmith's own node pack with torchaudio,
  which ComfyUI already has. Its weights (`hdemucs_high_trained.pt`, 320 MB) you download in
  the Features window (**Vocal stem**), into `models/demucs/` (a copy torchaudio downloaded
  before, in torch's hub cache, counts); without them the split stops and says so.

**Music** cues use ComfyUI's own nodes. Score's default, `stable_audio3`, needs
`stable_audio_3_medium.safetensors` in `checkpoints` and `t5gemma_b_b_ul2.safetensors` in
`text_encoders`; a song's, `yue2`, needs `yue2_3b_int8_convrot.safetensors` in `checkpoints`,
and `sheetsage2_bf16.safetensors` in `audio_encoders` to sing a theme transcribed from a
recording ([Comfy-Org/YuE2](https://huggingface.co/Comfy-Org/YuE2); YuE2's and SheetSage2's
weights are CC BY-NC 4.0, non-commercial). `ace_step15` (MIT) takes the four files of
[Comfy-Org/ace_step_1.5_ComfyUI_files](https://huggingface.co/Comfy-Org/ace_step_1.5_ComfyUI_files)
(INSTALL.md lists them). `ace_music_flash`, a song model, needs ComfyUI 0.49 and
`ace_music_v1_flash_int8_convrot.safetensors` in `checkpoints`
([Comfy-Org/ACE-Music-V1-Flash](https://huggingface.co/Comfy-Org/ACE-Music-V1-Flash); its
community licence). The Features window has each under Sound (and SheetSage2 as a line of its
own).

**Ambience beds** are a place's room tone or air, made once from its location's `ambience`
words and looped under its shots in the mix ([AUTHORING.md](AUTHORING.md), "What a place
sounds like"). The default, `sa3_sfx_ambience` (Stable Audio 3 Small SFX, ComfyUI's own
nodes), needs `stable_audio_3_small_sfx.safetensors` in `checkpoints` and
`t5gemma_b_b_ul2.safetensors` in `text_encoders`
([Comfy-Org/stable-audio-3](https://huggingface.co/Comfy-Org/stable-audio-3)); Stability AI's
Community License, free under its revenue threshold, and Gemma's terms for the text encoder.
`mmaudio_ambience` makes steadier beds, but its weights are CC BY-NC 4.0, not for a show that's
sold. It needs [ComfyUI-MMAudio](https://github.com/kijai/ComfyUI-MMAudio) (MIT; ComfyUI-Manager
installs it and its requirements) and four files in `models/mmaudio`, from
[Kijai/MMAudio_safetensors](https://huggingface.co/Kijai/MMAudio_safetensors):
`mmaudio_large_44k_v2_fp16`, `mmaudio_vae_44k_fp16`, `mmaudio_synchformer_fp16` and
`apple_DFN5B-CLIP-ViT-H-14-384_fp16` (`.safetensors`), and NVIDIA's BigVGAN v2 vocoder
(`config.json` and `bigvgan_generator.pt` from
[nvidia/bigvgan_v2_44khz_128band_512x](https://huggingface.co/nvidia/bigvgan_v2_44khz_128band_512x))
in `models/mmaudio/nvidia/bigvgan_v2_44khz_128band_512x`, where the pack looks for it. (Left to
itself the pack would fetch the whole BigVGAN repo, 4 GB, the first time a bed is made;
seriesmith doesn't queue a bed until it's there.) The Features window has both under Sound.

**Effects** are a shot's sync sound made from the frames of the take the cut plays (a clip's
Sound ▸ Make effects, `seriesmith fx`). With the Dialogue track on **Voices only** the takes'
own effects go with their music, so a shot's effects are worth making there. The default, `h3_foley`, is MiniMax H3 FL2VA asked for
the sound of the video it's given: H3 FL2VA's model, its text encoder and its two VAEs, the
files H3 FL2VA shots use (no turbo LoRA), and ComfyUI's own nodes. `ltx23_foley` is Lightricks'
LTX-2.3 Foley LoRA on the LTX-2.3 dev model: [ComfyUI-LTXVideo](https://github.com/Lightricks/ComfyUI-LTXVideo)
and seven files, about 36 GB (the dev transformer, the text projection and both VAEs from
[Kijai/LTX2.3_comfy](https://huggingface.co/Kijai/LTX2.3_comfy), the distilled LoRA from
[Comfy-Org/ltx-2.3](https://huggingface.co/Comfy-Org/ltx-2.3), Gemma 3 12B fp8 from
[Comfy-Org/ltx-2](https://huggingface.co/Comfy-Org/ltx-2), the foley LoRA from
[Lightricks/LTX-2.3-22b-LoRA-Foley-V2A](https://huggingface.co/Lightricks/LTX-2.3-22b-LoRA-Foley-V2A)).
`hunyuan_xl_foley` is Tencent's HunyuanVideo-Foley XL through
[ComfyUI-HunyuanVideo-Foley](https://github.com/phazei/ComfyUI-HunyuanVideo-Foley) and three
files in `models/foley` from [phazei/HunyuanVideo-Foley](https://huggingface.co/phazei/HunyuanVideo-Foley)
, and Google's SigLIP2 ([google/siglip2-base-patch16-512](https://huggingface.co/google/siglip2-base-patch16-512))
and LAION's CLAP ([laion/larger_clap_general](https://huggingface.co/laion/larger_clap_general))
in the Hugging Face cache, where the pack reads them: the Features window downloads them all
(left to itself the pack would fetch SigLIP2 and CLAP the first time it runs; seriesmith
doesn't queue an effects take until they're there). Its licence is Tencent's community
licence, which doesn't apply in some territories. The Features window has all three under Sound.

## Upscaling

You only need this to upscale takes: `seriesmith upscale`, the editor's **Upscale**,
**Export 2x**, `master`. A render never needs it. Each method is independent: install the
ones you want.

**H3 takes, re-sampled at 2x:**
- **The nodes:** ComfyUI 0.44 or later has them. On an older ComfyUI, update it or install
  [Comfyui_Minimax_h3_latent_Upscaler](https://github.com/LBH-123-AI/Comfyui_Minimax_h3_latent_Upscaler)
  or its Plus version, which ComfyUI-Manager lists. Only one of the two can be installed.
- **The model:** `minimax_h3_latent_upscaler_3d_fp16.safetensors` in
  `models/latent_upscale_models/`. Its Hugging Face repo now publishes it as
  `minimax_h3_latent_upscaler_3d_conv_v1_fp16.safetensors`; save it under the old name
  ([download](https://huggingface.co/LBH-123-AI/Minimax_h3_latent_Upscaler)).
- **For takes longer than 5.5 s:** context windows let a long shot at 2x fit a 32 GB card.
  ComfyUI 0.44 or later has them too; on an older ComfyUI, update it or install
  [comfyui-obvpm-timeline](https://github.com/chanon/comfyui-obvpm-timeline).
- **To choose the packs on a newer ComfyUI:** see "Choosing the nodes" in
  [FINISHING](FINISHING.md).

**LTX-2.5 takes** need nothing: an upscale runs the model's own latent upsampler again.

**Any take, through an upscale model** (the pixel method): put one or more in
`models/upscale_models/`. RealESRGAN_x2 is the default; RealESRGAN_x4 is the other choice.
Both come from the [xinntao/Real-ESRGAN releases](https://github.com/xinntao/Real-ESRGAN/releases).
4x-UltraSharp (`4x-UltraSharp.safetensors`, from [Kim2091/UltraSharp](https://huggingface.co/Kim2091/UltraSharp))
is another 4x choice, under a non-commercial licence (CC BY-NC-SA 4.0). Any other model in that
folder is offered too. The Features window downloads each (Upscaling).

**A crop of a plate** (Upscale on its row in the Refs tab; pictures only) runs on Kandinsky
ImageSR 2.0, on ComfyUI's own nodes (a ComfyUI newer than 0.49.0). The Features window downloads
both files (Upscaling, Kandinsky ImageSR 2.0). The model is under the MIT licence, the VAE under
Apache 2.0:

| File | Folder | Download |
|---|---|---|
| `kandinsky_imagesr_2.0_bf16.safetensors` | `diffusion_models` | [kandinskylab/Kandinsky-ImageSR-2.0](https://huggingface.co/kandinskylab/Kandinsky-ImageSR-2.0/resolve/main/transformer/diffusion_pytorch_model.safetensors), saved under this name |
| `ae.safetensors` | `vae` | [Comfy-Org/Lumina_Image_2.0_Repackaged](https://huggingface.co/Comfy-Org/Lumina_Image_2.0_Repackaged/resolve/main/split_files/vae/ae.safetensors) (FLUX.1's VAE) |

Steppe 2.0 is the other choice for a crop, picked in the same list on its row: **Steppe 2x** and
**Steppe 4x**. It needs TensorForger's [ComfyUI-Steppe](https://github.com/TensorForger/ComfyUI-Steppe)
node pack and three files, all under the MIT licence; the Features window installs them
(Upscaling, Steppe 2.0), then restart ComfyUI. Its loaders fetch a missing file from Hugging Face
by themselves when a job runs.

| File | Folder | Download |
|---|---|---|
| `steppe_ayvae_2d_500M_base.safetensors` (Steppe 2x) | `latent_upscale_models` | [TensorForger/Steppe-AyVAE-2D](https://huggingface.co/TensorForger/Steppe-AyVAE-2D/resolve/main/steppe_ayvae_2d_500M_base.safetensors) |
| `steppe_ayvae_2d_500M_1step.safetensors` (Steppe 4x) | `latent_upscale_models` | [TensorForger/Steppe-AyVAE-2D](https://huggingface.co/TensorForger/Steppe-AyVAE-2D/resolve/main/steppe_ayvae_2d_500M_1step.safetensors) |
| `ayvae_2d.safetensors` | `vae` | [TensorForger/AyVAE-2D](https://huggingface.co/TensorForger/AyVAE-2D/resolve/main/ayvae_2d.safetensors) |

**Any take, with SeedVR2**, which adds real detail and is slower. It runs on ComfyUI's
own nodes. You need the VAE and at least one model:

| File | Folder | Download |
|---|---|---|
| `seedvr2_ema_vae_fp16.safetensors` | `vae` | [Comfy-Org/SeedVR2](https://huggingface.co/Comfy-Org/SeedVR2/resolve/main/vae/seedvr2_ema_vae_fp16.safetensors) |
| `seedvr2_7b_int8_convrot.safetensors` | `diffusion_models` | [Comfy-Org/SeedVR2](https://huggingface.co/Comfy-Org/SeedVR2/resolve/main/diffusion_models/seedvr2_7b_int8_convrot.safetensors) |
| `seedvr2_3b_int8_convrot.safetensors` | `diffusion_models` | [Comfy-Org/SeedVR2](https://huggingface.co/Comfy-Org/SeedVR2/resolve/main/diffusion_models/seedvr2_3b_int8_convrot.safetensors) |

**H3 and Wan 2.2 14B takes, with Steppe**: TensorForger's
[ComfyUI-Steppe](https://github.com/TensorForger/ComfyUI-Steppe) node pack and its video
upscalers; the Features window installs them (Upscaling, Steppe 2.0 video), then restart
ComfyUI. Its loader fetches a missing file from Hugging Face by itself when a job runs. H3's
files are under the MiniMax H3 Community licence, Wan's under MIT. Wan takes also need Wan 2.1's
VAE, `wan_2.1_vae.safetensors`, which the Wan 2.2 14B models already use.

| File | Folder | Download |
|---|---|---|
| `steppe_h3_video_259M_4step.safetensors` (H3, fast) | `latent_upscale_models` | [TensorForger/Steppe-H3-Video](https://huggingface.co/TensorForger/Steppe-H3-Video/resolve/main/steppe_h3_video_259M_4step.safetensors) |
| `steppe_h3_video_259M_base.safetensors` (H3, base) | `latent_upscale_models` | [TensorForger/Steppe-H3-Video](https://huggingface.co/TensorForger/Steppe-H3-Video/resolve/main/steppe_h3_video_259M_base.safetensors) |
| `steppe_wan_2_1_200M_1step.safetensors` (Wan, fast) | `latent_upscale_models` | [TensorForger/Steppe-Wan2.1](https://huggingface.co/TensorForger/Steppe-Wan2.1/resolve/main/steppe_wan_2_1_200M_1step.safetensors) |
| `steppe_wan_2_1_200M_base.safetensors` (Wan, base) | `latent_upscale_models` | [TensorForger/Steppe-Wan2.1](https://huggingface.co/TensorForger/Steppe-Wan2.1/resolve/main/steppe_wan_2_1_200M_base.safetensors) |

**Any take, with the LTX-2.5 detail pass** (slow; up to 8K): ComfyUI-LTXVideo from
2026-11-12 or later (its Tiled Fusion sampler), LTX-2.5's distilled transformer, text encoder
and video VAE (the same files as the `ltx2` model), and the detail LoRAs. LTX-2.5's files are
gated: accept the licence on Hugging Face and set a token in Settings.

| File | Folder | Download |
|---|---|---|
| `ltx-2.5-22b-distilled-transformer-comfy-int8-convrot.safetensors` | `diffusion_models` | [Lightricks/LTX-2.5](https://huggingface.co/Lightricks/LTX-2.5/resolve/main/diffusion_models/ltx-2.5-22b-distilled-transformer-comfy-int8-convrot.safetensors) |
| `gemma4-12b-with-proj-ltx-2.5-comfy-int8-convrot.safetensors` | `text_encoders` | [Lightricks/LTX-2.5](https://huggingface.co/Lightricks/LTX-2.5/resolve/main/text_encoders/gemma4-12b-with-proj-ltx-2.5-comfy-int8-convrot.safetensors) |
| `ltx-2.5-video-vae-bf16.safetensors` | `vae` | [Lightricks/LTX-2.5](https://huggingface.co/Lightricks/LTX-2.5/resolve/main/vae/ltx-2.5-video-vae-bf16.safetensors) |
| `ltx-2.5-22b-ic-lora-refine-details-1.0.safetensors` | `loras` | [Lightricks/LTX-2.5-22b-IC-LoRA-Refine-Details](https://huggingface.co/Lightricks/LTX-2.5-22b-IC-LoRA-Refine-Details/resolve/main/ltx-2.5-22b-ic-lora-refine-details-1.0.safetensors) |
| `ltx-2.5-22b-ic-lora-restore-1.0.safetensors` | `loras` | [Lightricks/LTX-2.5-22b-IC-LoRA-Restore](https://huggingface.co/Lightricks/LTX-2.5-22b-IC-LoRA-Restore/resolve/main/ltx-2.5-22b-ic-lora-restore-1.0.safetensors) |

The bf16 transformer and text encoder work in place of the int8 ones.

**Any take, on an NVIDIA RTX card, with RTX Video Super Resolution** (no model file, and
fast):
1. Install Comfy-Org's **Nvidia RTX Nodes** (ComfyUI-Manager: search "RTX"; it needs
   CUDA PyTorch cu130 or newer).
2. If ComfyUI's log says `No module named 'nvvfx'`, run
   `python_embeded\python.exe -m pip install nvidia-vfx --extra-index-url https://pypi.nvidia.com`
   and restart ComfyUI.

## Post-processing

Post-processing runs after the upscale: whole-frame enhancement, then each character's
face refined (optional), then motion blur ([POST_PROCESSING.md](POST_PROCESSING.md)).

| Tier | Needs |
|---|---|
| Draft | an upscale model (RealESRGAN_x2), as above |
| Production | SeedVR2 7B and its VAE, as above |
| Cinematic | `SUPIR-v0F_fp16.safetensors` in `models/model_patches/` ([Kijai/SUPIR_pruned](https://huggingface.co/Kijai/SUPIR_pruned/resolve/main/SUPIR-v0F_fp16.safetensors)), and the SDXL base checkpoint `sd_xl_base_1.0_0.9vae.safetensors` in `models/checkpoints/` ([stabilityai/stable-diffusion-xl-base-1.0](https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0)) |
| Deblur on RTX | Nvidia RTX Nodes, as above |
| Refine faces | [Carasibana's ComfyUI-H3-FaceRefine](https://github.com/Carasibana/ComfyUI-H3-FaceRefine) in `custom_nodes/`; H3 Ref2VA's final weights, text encoder, VAEs and 8-step turbo LoRA, as above; `face_yolov8m.pt` in `models/ultralytics/bbox/` ([Bingsu/adetailer](https://huggingface.co/Bingsu/adetailer/resolve/main/face_yolov8m.pt)); `insightface` in ComfyUI's Python, which tells two characters' faces apart (if it fails to import with an onnx error, `pip install onnx==1.22.0` there). `person_yolov8m-seg.pt` is used as a body fallback where Impact Subpack has it. Restart ComfyUI after installing the pack |
| Motion blur | `raft_large_C_T_SKHT_V2-ff5fadd5.pth` in `models/optical_flow/` ([torchvision's weights](https://download.pytorch.org/models/raft_large_C_T_SKHT_V2-ff5fadd5.pth); ComfyUI doesn't download them) |

## Master, publish and the export

Assemble, master and publish cut with ffmpeg. You don't need to install it:
- **seriesmith's own install** brings a static ffmpeg build (imageio-ffmpeg) and PyAV;
- **inside ComfyUI**, PyAV is always there. `ffmpeg` itself comes from:
  - imageio-ffmpeg in ComfyUI's Python (ComfyUI-Manager installs it with seriesmith's
    pack);
  - otherwise the repo's `.venv`, once `run_seriesmith` has made it;
  - otherwise one on PATH.
- **Your own ffmpeg** comes first:
  - the folder named in **Settings → Folders → ffmpeg folder**;
  - else the full build **Features → ffmpeg and ffprobe** downloads (gyan.dev's on
    Windows, a static build on Linux);
  - else one on PATH (`winget install Gyan.FFmpeg`, `apt install ffmpeg`,
    `brew install ffmpeg`).

**Titles.** Publish writes the episode's title under the series title on the series'
intro and outro clips, with one font file for every episode. The default is Windows' Segoe
Script (`segoescb.ttf`); set the title font in Series settings' **Intro and outro**
(`publish.subtitle.font`) to another font's file name, or a `.ttf` or `.otf` kept in the show
folder ([TITLES_GUIDE.md](TITLES_GUIDE.md)). The intro and outro clips themselves are yours to
make, once per series ([COMMANDS.md](COMMANDS.md)).

## 360s and turned views

The Refs tab's **Make 360** and a character's **Turn** each use a LoRA in `models/loras/`.
Only the button that uses one needs it (Turn also runs on any edit model without it, told
the turn in words, chosen in the Refs tab's **Made with** › **Turns with**):

| File | Used by | Download |
|---|---|---|
| `flux-2-klein-9B-360-erp-outpaint-lora_V1.safetensors` | **Make 360** on FLUX.2 Klein (the default; also needs `flux-2-klein-base-9b-fp8.safetensors`) | [nomadoor/flux-2-klein-9B-360-erp-outpaint-lora](https://huggingface.co/nomadoor/flux-2-klein-9B-360-erp-outpaint-lora/resolve/main/flux-2-klein-9B-360-erp-outpaint-lora_V1.safetensors) |
| `pano360_qwen21_edit_v1.safetensors` | **Make 360** on Qwen-Image 2.1 | [Gogodr/qwen-image-2.1-edit-pano360-lora](https://huggingface.co/Gogodr/qwen-image-2.1-edit-pano360-lora/resolve/main/pano360_qwen21_edit_v1.safetensors) |
| `angles_v2_full_qwen21_multiple_angles_v2_qwen21_multiple_angles_v2_000001500.safetensors` | a character's **Turn** (Qwen-Image 2.1) | [akhaliq/Qwen-Image-2.1-Multiple-Angles-LoRA](https://huggingface.co/akhaliq/Qwen-Image-2.1-Multiple-Angles-LoRA/resolve/main/checkpoints_v2/angles_v2_full_qwen21_multiple_angles_v2_qwen21_multiple_angles_v2_000001500.safetensors) |

A **relight** (a plate, or a whole sequence's plates, under another light) is an edit of
the plate, so it runs on the episode's edit model: any picture model above that edits
(FLUX.2 Klein edit, the default; Qwen-Image 2.1, FLUX.3 Klein, Fibo 2.0, FLUX.1 Kontext,
Qwen-Image-Edit Rapid, H3 or FastH3 Omni still). Nothing else to install. Features lists it
under 360s, turned views and relights with the default's files.

## Renamed or merged model files: `model_families`

Every model file a shot loads is checked against the model family its target needs
(LTX 2.5 for `ltx2`, H3 Ref2VA for `minimax_h3_ref2va`, ...) when it is queued. A file
named like the family passes. Any other name is identified from the file's own header
(the tensor names and shapes of a `.safetensors` file; the weights aren't loaded). If the
header says it's the right family, it renders with a note. If it says it's **another**
family, the shot is skipped ("wan2.2_i2v_low_noise_14B_fp8_scaled is Wan 2.2 I2V 14B
low-noise, but this LTX-2 target's model must be LTX 2.5") unless you render anyway.

A header can't tell every family apart. H3 Ref2VA and FL2VA files are identical inside, and
so are Wan 2.2's high- and low-noise experts and the LTX 2.3 and 2.5 upscalers. For
those, the name decides. If you rename or merge such a file, add its name to the series
config so the pipeline knows which one it is:

```json
"model_families": {
  "ltx2.5": ["my_ltx25_merge*"],
  "minimax-h3-ref2va": ["h3_faces_finetune*"]
}
```

- Keys are family ids: `minimax-h3-ref2va`, `minimax-h3-fl2va`, `ltx2.5`, `ltx2.3`,
  `ltx2.5-latent-upscaler`, `krea2`, `wan2.2-i2v-14b-high`, `wan2.2-i2v-14b-low`, ...
  (`targets/modelid.py` lists them all; each target's `target.json` `models` block says
  which one each of its model settings needs).
- Values are file-name patterns: `*` matches anything, case doesn't matter. They add to
  the target's own patterns; they don't replace them.
- A matching name is trusted without reading the file, so keep the patterns specific.
- Where a model ranks its files (H3's video VAE, Drama 3), the show's patterns come first, so
  this also chooses between installed files. To keep a show on H3's stock video VAE:
  `"model_families": {"minimax-h3-video-vae": ["minimax_h3_video_vae_fp16*"]}`.

## Software outside ComfyUI

| Install | For |
|---|---|
| Python 3.10 or later | the editor on its own page and the `seriesmith` command (`run_seriesmith` sets up the rest) |
| `pip install faster-whisper numpy`, in the Python of the server align runs from | recorded dialogue: `align` and the Recording window (seriesmith's own server: seriesmith's Python; the editor inside ComfyUI: ComfyUI's) |
| `pip install nvidia-cublas-cu12`, in that same Python | Whisper on an NVIDIA card instead of the CPU (faster-whisper brings no CUDA 12 cuBLAS) |
| `pip install demucs`, for ComfyUI's `python` | the `dub_keep_foley` audio policy |
| `pip install ultralytics`, for ComfyUI's `python` (the Impact Subpack brings it) | the count check |
| `pip install comfy-api-proxy`, in seriesmith's Python | local renders through comfy-api-proxy (optional; [SETUP.md](SETUP.md)) |
| Node.js 20.19+ and `npm install` in `web/` | only to rebuild the editor after changing `web/` |
| `pip install pytest` | the test suite |

Comfy Cloud, deployments and the hosted Router models need only a Comfy API key, set in
**Settings** ([SETUP.md](SETUP.md)), and Comfy's SDK (comfy-sdk), which they run on.
seriesmith's own install and ComfyUI-Manager's bring the SDK; if it's missing, Settings
(and Features → Hosted models) gives the pip command for the Python seriesmith runs on.
