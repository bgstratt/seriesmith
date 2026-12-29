# Ideogram 4.6 dev as an image target

The design record and checklist of `ideogram_46`: Ideogram's open-weights image model on local
ComfyUI, for every picture seriesmith makes (series refs, keyframes, plates and their angles,
relights and crops, free edits), with its prompts written as the JSON captions it was trained on.

Started 2026-12-09, the day the weights came out.

## The model

- 9.3B single-stream DiT; Qwen3-VL-8B as the text encoder; FLUX.2's VAE. One set of weights
  for text to image and edit: references go in through `ReferenceMultiLatent`, and with none
  the graph is text to image (as `flux3_klein`).
- Native in ComfyUI 0.48.0 (`comfy_extras/nodes_ideogram4.py`): `Ideogram4Scheduler`
  (12 steps, mu 1.25, std 2.25, alpha 0.25 for 4.6), `Ideogram46MagicPrompt` (the prompt
  rewriter), `Ideogram46Snapback` (an edit's unchanged pixels put back from the reference).
  Euler, no guidance (`BasicGuider`, one pass).
- Files, `ideogram-ai/Ideogram-4.6-dev-Comfy` (gated: accept the licence, then a Hugging Face
  token): `ideogram_4.6_bf16` / `ideogram_4.6_int8_convrot` (diffusion model),
  `qwen3vl_8b_bf16` / `qwen3vl_8b_int8_convrot` (text encoder: the int8 file is byte for byte
  Comfy-Org's Qwen-Image 2.1 one), `flux2-vae` (another tensor naming of Comfy-Org's
  `flux2-dev` VAE: it decodes pixel-identically), the magic-prompt LoRA.
- Licence: Ideogram 4.6 Non-Commercial; commercial use allowed under US$1M annual revenue;
  hosting it as a service is not.
- Tried live 2026-12-09 on a 5090 (the templates in API form, bf16 model, int8 encoder): text
  to image at 2 MP in 36 s cold, an edit in 16 s; VRAM peak about 28 GB.

## The prompt: seriesmith writes the caption

Ideogram 4.6 reads a JSON caption. Its own rewriter (Magic Prompt, the LoRA on the text
encoder) turns a short prompt into one, and invents whatever the prompt leaves open: a beach
chair, passers-by, the film stock, clothes nobody asked for, different per seed. A show needs
the same person and place from shot to shot, so the rewriter is left out and seriesmith
writes the caption from what it already knows: the cast's designs, the place, the look, the
framing, the moment, the references and what each one is.

Two shapes (Ideogram's docs/prompting.md):

- **Text to image** (no references): `high_level_description`, then
  `compositional_deconstruction` with `background` and `elements` (one `obj` per character,
  prop or group). `style_description` is left out: it must say photo or art style and split
  the look into aesthetics, lighting and medium, and a series' look is one free sentence; the
  look goes in the high-level description instead. Key order is the schema's.
- **Instruction caption** (with references): `instruction_caption` holding
  `high_level_instruction`, `content_change_instructions`, `content_that_stay_the_same`,
  `style_change_instructions`, `style_that_stay_the_same`, each entry `{type, desc}`, every
  reference named by its number ("Ada from image 1").

JSON is written with `separators=(",", ":")` and `ensure_ascii=False`, as Ideogram's pipeline
does.

### Where it plugs in: a prompt profile names the writer

`recipe.prompt` in target.json names a prompt profile (presets/prompt.json); a profile names a
writer. The new profile `ideogram_json` names the writer `ideogram_json`, and its request
template is `{prompt}` alone: the `image` profile's `{prompt} {mentions}` would put words after
the JSON.

Every image prompt is made in refs.py, from one shared set of prose functions (krea2/prompt.py,
image/common.py). Each of those calls asks the target's writer first: a writer module has
functions of the same names and arguments (`keyframe_prompt`, `plate_prompt`, `angle_prompt`,
`view_prompt`, `view_edit_prompt`, `group_prompt`, `object_prompt`, `edit_prompt`, and
`relight_prompt` / `crop_prompt`, which take `edit_prompt`'s arguments and fall back to it), and
what it lacks falls back to the prose (`targets/image/common.py prompt_fn`). Any other model that reads
Ideogram captions (the hosted Ideogram on Router) can name the same profile.

### What each prompt becomes

| seriesmith's prompt | Caption |
|---|---|
| keyframe, no references | text to image: the frame, the place as background, one element per person or thing in frame with their design, extras as one element, the moment |
| keyframe with references | instruction: the shot's frame and moment as the change; each character "from image N" and the plate's setting as what stays; the look as the style that stays |
| plate | text to image: the place, empty of people |
| angle (edit of the master's plate) | instruction: `perspective_shift`, the place from image 1 kept |
| relight | instruction: `style_transfer` from image 1's light to the new one, the place and everything in it kept |
| crop | instruction: `perspective_shift` closer on the named part |
| character view | text to image: one element, the view's framing and design, plain background |
| a variant's view (edit of the base's) | instruction: `character_reference:character_modify` with the new design, the view, face and build kept |
| sheet (refs_todo, for a person) | the prose, unchanged: it is read by a person |
| object, group | text to image: one element on a plain background |
| free edit | instruction: the person's words as the change (`general_edits`), everything else kept |

### Snapback

`Ideogram46Snapback` pastes the reference back over the parts of an edit that didn't change. It
is right only where the output lines up with image 1 pixel for pixel: a free edit and a
relight. A keyframe, an angle, a crop and a view are new compositions, where it would pull the
picture toward the reference. The workflow carries it, and target.py cuts it out unless the job
is one of those two.

### What the live runs showed (2026-12-09, the test fixture's episode, local ComfyUI)

- Every caption the writer made for the episode (38: each view of each character and variant,
  props, plates, an angle, a relight, a crop, a free edit) passes Ideogram's own
  `CaptionVerifier` with no warnings.
- Plates, props and character views follow their designs closely (the kettle's whistle cap on
  its chain, the kitchen's ticket rail). A wardrobe variant's views, made as edits of the
  character's, keep the face, glasses and pose and change only the clothes.
- "A plain flat neutral background" came back as a transparency checkerboard behind two of four
  views; the backdrop is now said as a colour (`BACKDROP`: light grey, white since 2026-12-17,
  docs/CHARACTER_VIEWS.md), and the four views come back on it.
- A free edit ("night, the lights off, a red exit sign") kept the plate's layout exactly
  (Snapback), and a keyframe with Ada's view and the kitchen's plate put her, unchanged, small
  and full-length into that kitchen as its wide framing asks.
- The FLUX.2 VAE in Ideogram's repo decodes pixel-identically to Comfy-Org's
  `flux2-vae.safetensors` (another tensor naming of the same weights), so the target uses that.

### On the user's shows (2026-12-09)

- Live action: solid for characters and their turns (the four views).
- Claymation: the turns are good, but the styling comes out different from the show's other
  models. Ideogram is more literal with the design and the look than they are, so a claymation
  character isn't drawn as the prose models would draw it. Nothing was changed for it; the
  `style_description` item under Open is where a show's look could be given more fully.

## Checklist

- [x] Weights installed on the dev machine, the templates run live (2026-12-09)
- [x] `ideogram_json` profile in presets/prompt.json
- [x] the writer, `seriesmith/targets/image/ideogram_caption.py`, and its tests
      (`tests/test_ideogram.py`: each shape's keys in the schema's order)
- [x] refs.py asks the writer first (built_prompt, keyframe_prompt, the free edit:
      `targets/image/common.py prompt_fn`)
- [x] the target: `targets/image/ideogram_46/` (target.json, target.py, workflow.json); its
      header in `targets/modelid.py`; its feature in `features.py`
- [x] the new nodes in `tests/fixtures/workflows/object_info_image.json`
- [x] `tests/test_targets.py`; INSTALL.md's model list, FULL_SETUP.md's pictures table, the
      site's pages regenerated
- [x] live: plates, a character's views and a variant's, a prop, a free edit, a keyframe with
      references
- [ ] live: a relight through Relight (its caption passes the verifier; not rendered yet)
- [x] FULL_SETUP.md and EDITOR.md: its row among the picture models

## Open

- `style_description` from the series config: a show could give its look as Ideogram's
  aesthetics, lighting, medium and photo / art style (and a colour palette) once a picture
  shows it's worth it.
- Bounding boxes for the elements from the framing (a close-up's face filling the frame) are
  left out: the framing is said in words, as every other target says it.
