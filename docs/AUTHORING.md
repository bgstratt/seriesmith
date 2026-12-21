# Writing an episode for seriesmith

Everything the renderer does comes from two files you write by hand: `series.json`, the
series config, and `epNN.md`, the script. This document is the whole format. It is written to be
useful to a person, and to be pasted into an AI assistant's instructions — `prompts/` holds
generated copies for that.

The script and the series config describe **the film**, not a model. Each shot renders on a
**video target** (a model plus its ComfyUI workflow): MiniMax H3 Ref2VA unless the series
config, the script or the editor says otherwise. The build writes each target's prompt for
you, from the same script. Sections that only hold for some targets say which.

## Your first episode

Two files in one folder — and `seriesmith new Shows\ep01` writes both of them for
you (so does **New episode…** in the editor's project folders). This is what it writes,
and it is also `examples/starter/`, so you can read it before you run anything.

`Shows\ep01\series.json` first. `audio.mode: generate` means the model invents the
voices from each character's `voice` line, so nothing has to be recorded first. The
pictures are named `../refs/...`, one level up: that way every episode of the show
shares one `refs` folder while each keeps a series config of its own (a config in the
episode wins, the one beside it is the fallback), which is what lets episode four add
a character without touching the first three.

A show can instead keep one `series.json` in its folder, beside the episodes, for every
episode to use. Its paths read the same: a path in a series config is the episode's,
wherever the config is, so the shared one names `../refs/...` too (a series theme's
file is the exception, relative to the config: see **The episode's sound: the `sound` block**). An episode
with a `series.json` of its own uses that one instead, whole: nothing is merged from
the show's.

Every file a series config or script names (a picture, the recording, a theme, a title
clip, a font of the show's) is inside the show (the folder holding its episodes) or a
project folder; a path that leads anywhere else is refused when it's used. A file from
elsewhere on the PC comes in by importing it, which copies it into the show. A title font
may also be one of this machine's own.

The folder can be called anything — `ep01` here, but `s2ep01`, `s3ep07` or `pilot`
just as well, which is how a show with seasons keeps them apart. Name the script
after the folder (`s2ep01\s2ep01.md`) and everything finds it: that is the only
name that still works when the episodes share one `series.json` in the folder above
them, and it is what lets `seriesmith build Shows --each` pick up every episode
under a show at once.

```json
{
  "series": {
    "id": "first_light",
    "title": "First Light",
    "fps": 24,
    "width": 1344,
    "height": 768
  },
  "proxy": { "width": 896, "height": 512 },
  "style": {
    "look": "a 2D hand-drawn cartoon animation with flat 2D illustration, clean black line art, flat solid colors, and cel-shaded artwork"
  },
  "subjects": {
    "ada": {
      "kind": "character",
      "name": "Ada",
      "design": "a nine-year-old girl with short curly black hair, a green raincoat, and yellow rain boots, drawn with thick confident outlines",
      "sheet": "../refs/ada/ada_sheet_4panel.png",
      "voice": "bright, quick, a little breathless"
    },
    "lantern": {
      "kind": "prop",
      "name": "the porch lantern",
      "design": "a dented brass hurricane lantern with a smoke-stained glass chimney and a wire handle",
      "sheet": "../refs/props/lantern.png"
    }
  },
  "locations": {
    "porch": {
      "description": "a wooden front porch at dawn, wet boards, a hanging lamp still lit, mist over the lawn beyond",
      "plate": "../refs/_bg/porch.png"
    },
    "porch_lamp": {
      "of": "porch",
      "crop": "center",
      "zoom": 1.5,
      "description": "the wet porch boards and the hanging lamp by the door, mist beyond the rail"
    },
    "porch_lamp_close": {
      "of": "porch",
      "crop": "center",
      "zoom": 2.2,
      "description": "the porch wall and the hanging lamp, close"
    }
  },
  "audio": { "mode": "generate" }
}
```

`Shows\ep01\ep01.md`:

```
= ep01  First Light

# sq01  porch

## sh010
who: ada
size: wide
dur: 3
Ada steps out onto the wet porch and stops, looking at the mist on the lawn.
camera: holds a static wide shot
sound: dawn birdsong, dripping water, a faint breeze

## sh020
who: ada
with: lantern
size: medium
plate: porch_lamp
dur: 4
Ada lifts the lantern off its hook and turns the flame down until it gutters out.
camera: holds static
sound: a metal hook ringing, the soft pop of a flame going out

## sh030
who: ada
size: close
plate: porch_lamp_close
dur: auto
Ada grins and pulls her hood up, her eyes out over the lawn, off to frame left.
camera: pushes in with small amplitude at slow speed
ADA: It rained all night and nobody saw it but me.
sound: rustling raincoat, dripping water, distant birds
```

Build it with `seriesmith check Shows\ep01` and then `seriesmith build Shows\ep01`.

<!-- skill:omit -->
[INSTALL.md](../INSTALL.md) has the rest of the commands. `docs/SCRIPT_CONVERSION.md` works a
real screenplay scene through to shots if you are starting from one, and
`docs/STORY_STRUCTURES.md` has the story structures for outlining one from scratch (the
script-writing skill bundles both as references).
<!-- /skill:omit -->

<!-- skill:ref series_config -->
## Starting a series: what to settle first

The first episode (**Your first episode**) is the smallest series config that builds. A series that will be
finished (upscaled, mastered and published) needs a few more decisions. They're made once,
and they all live in the series config. Settle them before the first script: changing the
size later only changes the takes rendered after the change, and a master needs its
recipe before it can run.

| Decision | What to ask | Where it goes | With no answer |
|---|---|---|---|
| **Look** | Live action or animated? What should it look like (film stock, lens, palette, drawing style)? | `style.look` | Ask. Told to just start, take it from the brief's genre and say which look you chose. See **Writing the `look` line** |
| **Delivery** | 1080p, 1440p or 4K? An exact 16:9 frame, or is H3's 7:4 fine? Fast iterations, or every take at full size? | `series.width` / `height`, `proxy`, `upscale.master` | Render at 1344×768 (it renders on every target with nothing extra installed), proxy 896×512, and master 1440p: the **Render at size** setup. See **Render size and delivery** |
| **Voices** | Generated from a description, cloned from voice samples, or lip-synced to dialogue you've recorded? | `audio.mode` (`generate`, `clone`, `source_track`), each character's `voice` / `voice_sample` | `generate` |
| **Finishing** | Clean up the upscale (edges, blocky motion) before the master? | `post` | `"enhance": "production"`, `"motion_blur": 0.3` for a 1080p or 1440p master; none for 4K. See **Post-process** |
| **Titles** | Is there a series intro and outro (clips made once for the whole show)? | `_titles/INTRO.mp4` and `OUTRO.mp4` in the show folder; `publish` only to name other files or style the episode title | Nothing to write: a master picks the clips up when they're there. See **Series intro and outro** |
| **Model** | Does it have to render on one model (what's installed, a hosted one)? | `series.target`, `series.first_target`, `refs` | Leave both out: the series renders on the machine's default models |
| **Pace** | How fast do people talk? | `speech.pace` | `normal` |

Ask these in **one message**, only the ones the brief doesn't already answer ("for
YouTube at 4K", "the voices are recorded" answer two). If the person would rather you
just start, use the defaults and say which ones you used. Then write the whole config:
its other blocks, not only the cast and the places.

A series rendered at size and mastered at 1440p, with generated voices, the finishing
pass, and the intro and outro picked up from `_titles/`:

```json
{
  "series": { "id": "last_light", "title": "Last Light", "fps": 24,
              "width": 1344, "height": 768 },
  "proxy": { "width": 896, "height": 512, "steps": 8,
             "lora": "minimax_h3_ref2v_turbo_8step_v1.0_768p_comfyui_bf16.safetensors" },
  "style": { "look": "a live-action film shot on 35mm, anamorphic lenses, sodium-vapour night light, wet streets, shallow depth of field" },
  "speech": { "pace": "normal" },
  "subjects": { },
  "locations": { },
  "audio": { "mode": "generate" },
  "upscale": { "save_latents": "final",
    "master": { "deliver": "1440p", "fit": "crop", "quality": "master",
      "finish": { "frequency_split": true },
      "targets": {
        "minimax_h3_*": { "method": "latent", "scale": 2 },
        "ltx2*":        { "method": "latent", "scale": 2 },
        "wan22_*":      { "method": "seedvr2", "seedvr2_model": "7b" },
        "*":            { "method": "pixel", "pixel_model": "RealESRGAN_x2.pth" } } } },
  "post": { "master": { "enhance": "production", "motion_blur": 0.3 } }
}
```

The other deliveries change the size and the recipe together (**Render size and
delivery**). Add `"fasth3_*": { "method": "latent", "scale": 2 }` beside the H3 section
when the series renders on FastH3 Omni.

**An existing series config** is the show's, not yours to restyle. Add the subjects and
locations a new episode needs, and change nothing else unasked. If it has no
`upscale.master` or `post` block, say once that the show can't be mastered by recipe
until it has one, and offer to add one.
<!-- /skill:ref -->

## The one thing that shapes every decision

A screenplay is read once, front to back, by someone who remembers. A shot list is consumed
**once per shot, independently, by a model with no memory**. Shot 94 knows nothing about
shot 93. So:

- Every shot's action must stand on its own. "He keeps walking" means nothing — write
  "Riley walks down the dirt path, already halfway along."
- Never write "as before", "same as the last shot", "still holding the ball". State it fresh
  or it does not exist.
- Character descriptions live in the series config, written once, injected into every prompt they
  appear in. Never repeat a character's appearance in the script.

<!-- skill:ref models -->
## Choosing a video target

| target | what pins the look | sound | keyframes | length grid | good for |
|---|---|---|---|---|---|
| `minimax_h3_ref2va` (default) | your sheets and plate, as up to nine reference pictures: eight subjects and the plate | generated, dubbed to a recording, or cloned from voice samples | first, when the series' `first_target` sends its continuing shots to it (otherwise they go to H3 FL2VA) | `17k+5` frames at 24 fps | recurring characters who talk; lip sync to your recording |
| `fasth3_omni` | as Ref2VA | as Ref2VA | not read | `17k+5` at 24 fps | crowded shots (up to eight characters, props and vehicles); FastVideo's 8-step H3, no turbo LoRA |
| `h3_singularity` | as Ref2VA | as Ref2VA | first, on a shot that asks for one | `17k+5` at 24 fps | Ref2VA shots on AIGC-Singularity's fine-tune of H3 Ref2VA (its v2 pruned INT8: sharper highlights, distant faces, motion). A shot that asks for a first frame (`continuous: first`, a `first:` line) opens on it here, its pictures kept |
| `h3_hybrid` | as Ref2VA | as Ref2VA | first, on a shot that asks for one | `17k+5` at 24 fps | Ref2VA shots on a merge of H3's two checkpoints: FL2VA's cleaner picture with Ref2VA's reference pictures. For shots where Ref2VA's turbo draws a lattice over thin things in a reference (a stethoscope, a phone cord, a lanyard); it holds a reference a little less tightly. A shot that asks for a first frame opens on it here, its pictures kept |
| `fasth3_fl2va`, `h3_singularity_fl2va` | the first/last keyframes, as FL2VA | as FL2VA | as FL2VA | as FL2VA | FL2VA's graph with FastH3 Omni's or Singularity's weights. `fasth3_fl2va` is where a `continuous: first` shot on FastH3 Omni goes, so it keeps FastH3's look; either can be named, or be the series' `first_target` |
| `minimax_h3_fl2va` | the shot's first/last keyframes, plus words | generated, dubbed, or cloned (the lines made by LTX first) | optional | `17k+5` at 24 fps, best 5–15 s | picking up exactly where the previous shot ended |
| `ltx2` | words, plus keyframes when there are any | generated, dubbed to a recording, or cloned from voice samples | optional | `8k+1` at 24 fps, up to ~20 s | fast text-to-video with sound; `dur: model` |
| `ltx2_ingredients` | a reference sheet made from your refs (required) | generated, or dubbed (no clone) | not read | `8k+1` at 24 fps, 2–20 s, best 5.04 s | identity on LTX |
| `ltx2_msr` | your sheets and plate as up to five pictures: four people or things and the place (required) | generated, dubbed, or cloned | not read | `8k+1` at 24 fps, up to ~20 s | identity on LTX-2.5, several people in a shot |
| `wan22_i2v` | a first frame (required) | none | first required, last optional | `4k+1` at 24 fps, best ≤ 3 s | animating a still |
| `wan22_ti2v` | words, or a first frame | none | first optional | `4k+1` at 24 fps | cheap proxies; where an I2V shot without a first frame can go |
| `wan22_vace` | a reference picture made from your sheets | none | optional | `4k+1` at 24 fps, best ≤ 3 s | identity without sound |
| hosted models on Comfy Router (`seedance_2_5`, `kling_v3_omni`, `veo_3_1_fast`, `wan_3_0`, `minimax_h3`, …) | your refs as pictures (one panel of a sheet, then the plate; Seedance 2.5 up to 30 pictures, 2.0 up to 9, the rest in the table under **Rendering a shot on a hosted model**) or the keyframes, plus words | generated (Runway: none); Seedance also dubbed or cloned | first, and last on most | whole seconds, each model's range | trying a shot on another model with no install; a Comfy API key, paid per take |

- **Leave the target out** unless the choice is a decision about the film. Shots with no
  `target:` render on the episode's target (set in the editor) or the series config's
  `series.target`, so a whole episode can be moved to another model without touching the
  script.
- **Name it** (`target:` on a shot, or under a `#` header for its sequence) when a shot
  needs something only one model does: a silent insert on Wan, a shot whose length you want
  LTX to choose (`dur: model`). A `continuous: first` shot moves to a model that reads a
  first frame by itself: H3 Ref2VA's to H3 FL2VA, FastH3 Omni's to its own FL2VA; H3
  Singularity opens on it itself (see **Continuous shots**).
- **Dialogue needs a target with sound**, and lip sync to a recording needs one of the H3
  workflow targets (`minimax_h3_ref2va`, `fasth3_omni`, `h3_singularity`, `h3_hybrid`, `minimax_h3_fl2va`). Wan acts the lines silently.
- **On a target that takes no reference pictures** (`ltx2`, `minimax_h3_fl2va`, `wan22_i2v`,
  `wan22_ti2v`; `wan22_vace` takes the sheets but not the plate), the `design` and location
  `description` sentences are what the model knows about the look, apart from any
  keyframe. Keep them complete.
- A keyframe is a picture: plan `first:` / `last:` lines (see **Keyframes**) for the
  targets that read them.

Details per target are under **Rendering a shot on …**. A show can have models of
its own too (another hosted model, or a workflow saved in ComfyUI), named in `target:` like
any other.
<!-- /skill:ref -->

## The series config: series.json

<!-- skill:omit -->
```json
{
  "series": { "id": "gold_path", "title": "The Gold Path",
              "fps": 24, "width": 1344, "height": 768, "steps": 8 },
  "proxy":  { "width": 896, "height": 512, "steps": 4, "audio_mode": "generate" },
  "style":  { "look": "a 2D hand-drawn cartoon animation with clean black line art, flat solid colors and cel shading" },
  "speech": { "pace": "normal" },
  "subjects": {
    "riley": {
      "kind": "character",
      "name": "Riley",
      "design": "an eight-year-old boy with cornrow braids, an oversized yellow hoodie, baggy grey shorts and worn high-top sneakers, drawn with thick confident outlines",
      "sheet": "refs/riley/riley_sheet_4panel.png",
      "voice": "fast, bright, always slightly too loud",
      "voice_sample": "audio/voices/riley_sample.wav"
    },
    "backpack": {
      "kind": "prop",
      "name": "Riley's backpack",
      "design": "a battered olive-green canvas backpack with two front buckles and a shoelace for a zipper pull",
      "sheet": "refs/props/backpack.png"
    }
  },
  "locations": {
    "street_gate": {
      "description": "a late-afternoon suburban street seen from the yard gate, dense treeline beyond, warm low sun raking in from the left and long shadows across the asphalt",
      "plate": "refs/_bg/street_gate.png"
    }
  },
  "audio": { "mode": "clone" }
}
```
<!-- /skill:omit -->

- `style.look` opens every shot's description ("The target video is …"), so it sets the
  photography of the whole series. See **Writing the `look` line**.
- `kind` is `character`, `prop` or `vehicle`. Only characters speak. An animal is a
  character with `"animal": true` (see **A group: the same extras every shot**).
- A character's `sheet` is a **four-panel strip** (three-quarter body, side, back, face),
  and a shot gets one panel of it: the three-quarter body, or the face on a one-character
  close-up. A picture you supply that is **one image** of the character needs
  `"sheet_panels": 1`, or it is cut into quarters.
- `views`: a character's picture per shot size. See **A picture for each distance: `views`**.
- **No picture yet.** A location with a `description` and no `plate`, or a subject with a
  `design` and no `sheet`, is described **in words** on H3 Ref2VA: it takes no Picture slot
  and nothing waits for a picture. That's fine for a one-off clip or a first try, but a
  series stays consistent through its pictures: without one, each shot imagines the place
  or the person its own way. Add the `plate` / `sheet` (and make the picture) when it
  should look the same every time.
- `members` makes a character a **group**: one picture of that many people (2–12), cast
  like any character and costing one slot. See **A group: the same extras every shot**.
- `of` makes the subject a **wardrobe variant** of another one — the same character in
  different clothes, the same prop in a different state. See **A wardrobe change is a new
  subject**.
- `audio.mode` sets how dialogue shots sound: `clone` (the model speaks the written lines in
  each character's sampled voice, their `voice_sample`), `source_track` (you supply a recorded mix, `audio.track`,
  and shots dub to it; see `RECORDED_DIALOGUE.md`) or `generate` (the default: the model
  invents the voices from each `voice` line; no recordings or samples needed).
  `proxy.audio_mode` can use another mode for the animatic (`generate` is the usual one),
  `audio.default_policy` forces one policy for every dialogue shot, and `audio.retention`
  sets the dub `retention:` default. A target that can't do a mode says so and generates.
  For a song as the recording, `audio.dub_from: "vocals"` sends each dub shot's window from
  the song's vocal stem instead of the whole mix (optional; off by default; see
  `RECORDED_DIALOGUE.md`).
- `series.width` / `height` and the `proxy` block: see **Render size and delivery**.
- `steps`, `lora` and `model` are optional per pass (the model's own otherwise). `lora`
  takes one LoRA or a chain, as the script's `lora:` line does
  (`"lora": "turbo_8step.safetensors, soft_light.safetensors:0.6"`).
- `series.target` names the video model the episode renders on (one of the ids in
  **Choosing a video target**). Leave it out unless they want one in particular: the series
  then renders on this machine's default. `series.backend` says where its jobs run
  (`local`, `cloud`, `deployment:<target>`, `router`), else each model's own.

**Required and optional.** A series config must have `series` with an `id` and a `title`,
`style.look`, and `subjects` and `locations` blocks (either may be empty); every subject a
`name` and a `design` (or only a `voice`, for someone who is never seen), every location a
`description`. Everything else is optional, and left out means:

| Key | Left out |
|---|---|
| `series.fps` | 24 |
| `series.width` / `height` | the model's own (1344×768 on H3) |
| `proxy` | the model's own proxy (896×512 on H3) |
| `series.target` | this machine's default model |
| `audio.mode` | `generate` (`source_track` when `audio.track` names a recording) |
| `speech.pace` | `normal` |
| `refs` | Krea 2 for pictures, LTX-2.5 for voices |
| `upscale.master`, `post` | no recipe: the episode can't be mastered by recipe |
| a subject's `sheet`, a location's `plate` | described in words only (fine for a first try) |

<!-- skill:ref series_config -->
### Render size and delivery

`series.width` / `series.height` is the size every final take renders at, and
`proxy.width` / `proxy.height` the proxy pass's. Sizes on H3 must be multiples of 32 on
both axes (**1280×720 is illegal**: 720 isn't); the other models snap a size to their own
grid. The four setups, and the master each delivers:

| Setup | final | proxy | delivers | for |
|---|---|---|---|---|
| **Render at size** (the default) | 1344×768 | 896×512 | 1344×768, or a 1440p master | anything; renders on every model with nothing extra installed |
| **Render small, master 1080p** | 960×544 | 864×480 | 1920×1080 (8 rows cropped) | the cheapest takes; mostly H3 shots, upscaled after the cut is locked |
| **16:9, master 1080p or 4K** | 1024×576 | 512×288 | 1920×1080 or 3840×2160 exactly | an exact 16:9 frame; many shots on LTX |
| **At size, master 1440p** | 1344×768 | 896×512, 8 steps | 2560×1440 (23 rows cropped) | live action with close dialogue, where faces need the pixels |

- 1344×768 is 7:4, H3's native canvas, not 16:9: a 16:9 delivery crops it slightly
  (`fit: crop`) or pads it with bars (`fit: pad`). Say so when someone names a 16:9 size.
- A proxy under 480 rows is too small to judge faces and hands by (16:9's 512×288 is the
  exception: H3's grid has no 16:9 size between it and 1024×576). Without a `proxy` block
  the proxy is the model's own (896×512 on H3, 1344×768's shape): write one whenever the
  final is another size, so the two passes keep one shape.
- Changing the size later changes only the takes rendered after it; never change an
  existing series' size unasked.
- Why each setup, its timings, and the upscale methods are in [FINISHING.md](FINISHING.md).

```json
"series": { "id": "porchlight", "title": "Porchlight", "fps": 24, "width": 960, "height": 544 },
"proxy":  { "width": 864, "height": 480 }
```

**How large H3 reads the reference pictures** is `ref_image_size`, in `series` for finals and
in `proxy` for proxies (H3 Ref2VA and its family). `match` shrinks each picture to about the
render's own size; `max` sends it at full size, up to 2048 on the short side. Left out, finals
use `max` and proxies `match`. With pictures much larger than the render (2048 pixel sheets on
a 1344×768 shot), `"ref_image_size": "match"` in `series` renders faster. A number is the
short side in pixels for the characters' and props' pictures, such as `"ref_image_size": 1024`:
the files stay as they are and the shot is sent smaller ones, while the place's picture goes as
with `match`. It frees memory for a longer shot at 2560×1440.

### The master recipe: `upscale.master`

A **master** is the locked cut delivered at one size, every shot upscaled the same way.
The recipe says how, per video model (an id or a glob; the exact id wins, then the most
specific glob, then `"*"`):

- `deliver` (`1080p`, `1440p`, `4k` or `WxH`), `fit` (`crop` or `pad`), `quality`
  (`master` for delivery, `review` quicker).
- Per model: `method` (`latent`: re-sampled by the take's own model, the best for H3 and
  LTX; `pixel`: an upscale model, `pixel_model`; `seedvr2`: a restoration model,
  `seedvr2_model`; `ltx`: the LTX-2.5 detail pass, `ltx_lora` `refine` or `restore`; `steppe`:
  Steppe 2.0's latent upscaler, H3 and Wan 2.2 14B only, `steppe_model` `fast` or `base`), `scale` (a number, or `"auto"`: the smallest that covers `deliver`),
  `then` (an upscale model file, or `"seedvr2"`, after a re-sample).
- FastH3 Omni re-samples as H3 does but isn't `minimax_h3_*`: give `fasth3_*` its own
  section, or its shots fall to `"*"`.
- `upscale.save_latents` (`"final"`, the default) keeps each final take's latent so a
  re-sample can start from it.

One recipe per delivery; pick the one they asked for. With no answer it is 1440p, which the
default render size (1344×768) doubles to; 1080p for a series rendered small or at 16:9; 4K
only when asked:

```json
"upscale": { "save_latents": "final",
  "master": { "deliver": "1080p", "fit": "crop", "quality": "master",
    "finish": { "frequency_split": true },
    "targets": {
      "minimax_h3_*": { "method": "latent" },
      "fasth3_*":     { "method": "latent" },
      "ltx2*":        { "method": "latent" },
      "wan22_*":      { "method": "seedvr2", "seedvr2_model": "7b" },
      "*":            { "method": "pixel", "pixel_model": "RealESRGAN_x2.pth" } } } }
```

- **1440p** (rendered at 1344×768): `"deliver": "1440p"` and `"scale": 2` on the H3,
  FastH3 and LTX sections.
- **4K** (rendered at 960×544 or 1024×576): `"deliver": "4k"`, `"then": "RealESRGAN_x2.pth"`
  on the H3, FastH3 and LTX sections, and `RealESRGAN_x4.pth` as the pixel model for Wan
  and `"*"`.

### Post-process: the `post` block

A clean-up pass over each upscale before the master (blocky edges and shadows, smeared
motion), then motion blur:

```json
"post": { "master": { "enhance": "production", "motion_blur": 0.3 } }
```

`enhance` is `production` (SeedVR2 7B, the one to use), `draft` (a quick upscale-model
sharpen), `cinematic` (SUPIR, very slow) or `none`; `motion_blur` is a fraction of the
frame interval (0.3 smooths blocky motion, 0.5 is a 180° shutter). Write it for a 1080p or
1440p master, asked for or not (it is the default); leave it out for 4K (unmeasured there).
`"faces": true` redraws each character's face from their sheet where it's too small to
have eyes and a mouth (wides and full shots; about a minute a character a shot; a large
face is barely touched). Leave it out by default: the user marks the clips that need it
with R while watching the dailies. Put it in `post.master` (Series settings → Finishing →
**Post: refine faces** → every shot) only when they ask for every shot without marking; a
shot's own `post` in overrides.json (`true` or `false`) is over it, and a clip's R mark
(either way) is over both.

### Series intro and outro: the `publish` block

The show's opening and closing are two clips made once for the whole series, not shots in
a script: `_titles\INTRO.mp4` and `_titles\OUTRO.mp4` in the show folder. Every master is
made with them when they're there, the episode's title (its `=` line) written under the
series title. Nothing to write unless the clips live elsewhere:

```json
"publish": { "intro": "../_titles/INTRO.mp4", "outro": "../_titles/OUTRO.mp4" }
```

An optional `subtitle` object sets the title's `font`, `size`, `y`, `color`, `glow` and fades.

### Render profiles

A profile is a named render setup for a kind of shot, so you set it once instead of
repeating `model:` / `lora:` / `steps:` on every shot. Declare profiles in the series config
and pick one with `profile:` under a `#` sequence header or on a `##` shot:

```json
"profiles": {
  "dialogue_close": { "model": "h3_finetune_faces.safetensors",
                      "loras": ["turbo_8step.safetensors", "soft_light.safetensors:0.6"],
                      "steps": 8 },
  "action_wide":    { "steps": 10 }
}
```

- Every key is optional: `target`, `model`, `loras` (a list of LoRA names; `name:0.6`
  sets a strength, `"none"` means no LoRA), `steps`, `attention`, and two that change the
  picture rather than the render: `look`, words added to the series look for these shots,
  and `lens`, a `lens:` value. Each shot's prompt opens with them (the look words, then the
  lens), so every model reads them. A shot's own `lens:` line still wins over its profile's.
- **A flashback, a dream sequence:** a profile is how a stretch of the story looks
  different without touching the series look:

  ```json
  "profiles": { "flashback": { "look": "a faded, desaturated memory with soft halation",
                               "lens": "vintage" },
                "dream":     { "look": "a hazy dreamlike glow, soft focus at the edges",
                               "lens": "shallow" } }
  ```

  then `profile: flashback` under the sequence's `#` header. Pair it with relit plates
  (**A relit plate is a location too**) for the flashback's light.
- A profile applies to both passes, like a shot's own `model:` line.
- **What wins**, from weakest to strongest: the series config's `series` / `proxy` block →
  the sequence's profile → the sequence's own `model:` / `lora:` / `steps:` lines → the
  shot's profile → the shot's own lines. So `profile: dialogue_close` plus `steps: 9` on a
  shot renders the profile's model and LoRAs at 9 steps. A `lora:` line replaces the
  profile's whole LoRA list.
- A profile name that isn't in the series config is an error.
- **The full model for the shots that need it.** H3's 8-step turbo is fast but weak on big
  camera moves (a pull out, a pan, a tilt from the rooftops), which it leaves faint or
  flickering. A profile with no LoRA renders those on the full model instead, H3's base
  preset (20 steps, `res_multistep`), about twice as slow; add `"attention": "full"` for the
  smoothest frames, slower again:

  ```json
  "profiles": { "full": { "loras": ["none"] },
                "full_smooth": { "loras": ["none"], "attention": "full" } }
  ```

  then `profile: full` on the shots with a big move (or `lora: none` on one shot, or
  `"lora": "none"` in the series config's `series` block for all of them).
<!-- /skill:ref -->

<!-- skill:ref models -->
### Which model a shot renders on

Most specific first:

1. the render request (`render --target`, the New take dialog);
2. the shot's override in the editor (`seriesmith override <ep> sh020 --target ltx2`);
3. the script: a `target:` line, or a profile's target, on the shot or its sequence;
4. the episode target set in the editor (kept in `overrides.json`, not `series.json`);
5. `series.target` in `series.json`;
6. this machine's default: the model picked in Settings, else the first installed.

So leave `target:` out of a script and `series.target` out of a config unless the choice is
the film's: the episode then follows whatever the person renders on. Which models are
installed, and what each still needs, is `seriesmith targets` ([FULL_SETUP.md](FULL_SETUP.md)).
<!-- /skill:ref -->

<!-- skill:ref series_config -->
### Reference images and voices: the `refs` block

The pictures (character sheets, props, plates) and shot keyframes are made by an image
model, a character's voice sample by an audio model. Leave the block out for the defaults
(Krea 2 for pictures, Qwen-Image 2.1 for keyframes when it's installed, then FLUX.2 Klein edit,
LTX-2.5 for voices), or name others:

```json
"refs": {"target": "krea2", "keyframe_target": "flux2_klein_edit", "edit_target": "qwen_image_21",
         "turn_target": "qwen_image_21", "voice_target": "ltx2_voice", "ambience_target": "mmaudio_ambience"}
```

(`edit_target` is the model that edits a picture you already have: the editor's Edit and
Relight. It must be one that reads reference images; left out, it's `flux3_klein` for a
character and `qwen_image_21` for anything else, each the other when it isn't installed, then
the first of `keyframe_target` and `target` that can. `turn_target` is the one a character's view is
turned on: `qwen_image_21` adds the multiple-angles LoRA, any other edit model is told the
turn in words; left out, Qwen 2.1 + angles when it's installed, else `edit_target`.)

(`ambience_target` makes the places' ambience beds: `sa3_sfx_ambience`, the default, or
`mmaudio_ambience` (non-commercial weights: not for a show that's sold). `voice_target` can also name a video model that renders a dub track,
`minimax_h3_ref2va`, `fasth3_omni` or `ltx2`: the editor's dub tracks then start on it, and
voice samples stay on `ltx2_voice`; a voice sample can still come from H3, as a dub track whose
voices are made from their descriptions (COMMANDS.md, `render --dub-track --dub-voice generate`). Four voice models clone a character's sample rather than
continue it: `drama3`, `qwen3_tts` and `moss_tts` on your GPU, `fishaudio_drama3` hosted and paid; each
is sent the words alone, and without a sample makes the voice from the `voice` line.)

How large the pictures are made is the image model's own (1024x1024 for a character's view or
a prop, 1344x768 for a place or a group, on most), or the show's:

```json
"refs": {"view_size": "2048x2048", "plate_size": "2688x1536", "group_size": "1344x768", "object_size": "2048x2048", "tour_size": "2688x1536"}
```

(`view_size` is a character's views, as a number of pixels each in its own shape: at
1024x1024 the full-length views are 768x1344, the waist up 896x1152, the face 1024x1024;
`plate_size` a location, `group_size` a group,
`object_size` a prop or vehicle, `tour_size` a camera tour of a place, whose held frames become
its angles (`"tour_steps": 20` beside it renders the tour on H3's full model rather than its
8-step turbo LoRA: sharper at a large size, several times as long); each size WIDTHxHEIGHT, 256 to 4096 a side, each optional. A ref's
own size in the editor beats it. Larger pictures hold more detail and take longer to make. A
group doesn't follow `plate_size`: a model may draw more people than asked for in a larger
picture.)

The picture models, and what each needs installed, are in [FULL_SETUP.md](FULL_SETUP.md)
(**Pictures**). Two things matter when writing:

- A **variant**'s pictures (a subject with `of:`) are edits of its original's, on a model
  that reads reference images, so the face carries. On a text-to-image model (Krea 2) the
  variant is drawn from its `design` alone: write that sentence as close to the
  original's as the change allows.
- `voices`, on a character, is the speaker it has on a provider, by provider, written when you
  pick one in the editor: `"voices": {"elevenlabs": {"id": "JBFqnCBsd6RMkjVDRZzb", "name": "George"}}`.
  An id belongs to the provider, and one private to an account fails on another's.
- A character with no `voice_sample` still gets one: generating and picking a voice in the
  editor (or `seriesmith refs <ep> --voices`) writes `refs/voices/<id>.wav` and adds the
  `voice_sample` line to `series.json`. Don't invent a `voice_sample` path for a file that
  doesn't exist.

### The episode's sound: the `sound` block

The sound under the cut (the Dialogue, Effects, Ambience and Music tracks, the cues, the
levels) is made in the editor and kept in each episode's `mix.json`, not in the series
config. The `sound` block holds only what carries across a series, and every key is
optional; leave the block out for the defaults:

```json
"sound": {"score": "orchestral, a solo horn for the hero, low strings for the sea",
          "music_model": "stable_audio3", "song_model": "yue2", "effects_model": "h3_foley",
          "tracks": {"music": {"gain_db": -14}, "ambience": {"duck_db": -9}},
          "loudness": {"target_lufs": -16, "true_peak_db": -1}}
```

- `score` is the series' score direction in words. It goes before each score cue's own
  style in the music model's prompt (a song's only when the cue's Direction is ticked), so
  write the sound of the show, not of one scene.
- `music_model` is what score cues render on (`stable_audio3`, the default, or
  `ace_step15`); `song_model` what songs render on (`yue2`, the default, non-commercial).
  A cue given its own model in the editor keeps it.
- `effects_model` is what a shot's effects are made on (`h3_foley`, the default,
  `ltx23_foley` or `hunyuan_xl_foley`).
- `tracks` are each track's default level: `gain_db` (the fader; music sits at -12 dB when
  nothing sets it), `duck_db` (how far it dips under speech), `mute`. A level set in the
  editor's mix wins over these.
- `loudness` is the export's target: `target_lufs` (default -16) and `true_peak_db` (the
  limiter's ceiling, default -1). The episode's mix can set its own.
- `themes` are the show's recurring music, by name, for any episode's cue to carry: each a
  picked take of a cue (`{"ep": "ep01", "cue": "m04", "take": 3}`, the episode's folder beside
  this one) or a file (`{"file": "themes/glance.wav", "bpm": 80}`, relative to the series
  config), with `role` (`show`, `story` or `runner`), `words` (what it is) and `for` (whose it
  is: cast ids; a character's theme is the episode's own whenever they lead it). They're made
  in the editor from a take you pick (its **★ Series theme**), not written by hand; leave the
  key out when writing a new series.
- `format` is a show's own first-pass score, for a show whose episodes share a shape of their
  own (Porch Lights' Cold Open, The Read, The Cost...): what the draft (**Draft…** on the
  spotting sheet, `seriesmith score-draft`) does with each of its `// beat:` names, in place
  of a structure's Music table (STORY_STRUCTURES.md). `{"like": "episodic drama", "beats":
  {"Cold Open": {"music": "score", "words": "felt piano, a low pulse", "energy": [2, 3],
  "theme": "mark", "hits": ["turn"]}}, "other": {...}, "marks": {"glance": "sting"}}`:
  `music` is `score`, `under`, `gaps` (only where no one speaks), `sting` or `dry`; `theme`
  a role (`story`, `show`, `runner`), `lead` (the theme `for` the beat's lead, else
  `theme_else`) or a theme's name; `like` the structure for the beats it doesn't name;
  `other` any beat neither names (`talk_max`: dry above that share of lines); `marks` how a
  `// theme:` mark of that theme plays. A show that follows one of the structures needs none.

The place's ambience bed is the location's `ambience` (below) and its model
`refs.ambience_target` (above). How to score an episode is in [SCORING.md](SCORING.md); a
music video, with the song as the recording, in [MUSIC_VIDEO.md](MUSIC_VIDEO.md).

### Negative prompts

Targets that take a negative prompt (LTX-2, Wan 2.2 and the image models; not H3) use, most
specific first: the render request's, the shot's override (the editor, per pass), the
episode's **`negative.txt`** (a text file beside the script), the series config's
`"negative": "..."`, then the model's own. The take records which one it used. Turbo and
distilled models sample without guidance (cfg 1): there a negative does nothing, and the
take says so.
<!-- /skill:ref -->

### Writing the `design` sentence

This is the highest-leverage sentence in the pipeline. The model sheet is generated from it,
and a model that gets no picture of the character draws them from it alone. Where the sheet
goes with the shot, H3 Ref2VA's prompt names the character by their picture and leaves the
sentence out: the sheet already shows it, and wardrobe listed in words gets drawn whether the
framing has room for it or not. Other models get the sentence beside the picture.

Describe **what a model sheet artist could draw**. Age and build, silhouette, hair, wardrobe
with specific colors, one or two distinctive accessories, line quality. Concrete nouns.

Weak: *"a mischievous kid with boundless energy who never sits still"* — none of that is
drawable, and it crowds out detail that is.

Lead with who they are (*"a young woman"*), then hair, then wardrobe and accessories; keep the
body to build and silhouette (*tall*, *stocky*, *slight*). A design that leads with clothes
and hair reads the same on every model, a hosted one behind its provider's filter included.

<!-- skill:ref series_config -->
**A character much smaller or bigger than the rest** (a squirrel, a mouse, a giant) gets a
`scale` line: `"scale": "small: a squirrel no taller than a grown person's knee"`. A sheet fills
its frame whatever the character's size, so without it they come out the size of whoever they
stand beside. It follows their picture in every shot's prompt on H3 (a wardrobe variant keeps
its subject's). Size in the `design` sentence doesn't do it: the shots with a sheet don't send it.
A prop takes a `scale` line too, for one that comes out too big or too small beside the people
(`"scale": "about as wide as a grown man's chest"`): its picture fills its frame just the same, and
inches in its design don't change that.

**A character the model keeps drawing as someone else** (a green-skinned witch who comes out
glamour-made-up, her tattoo gone, or pale on a four-panel sheet) gets an `identity` line: only
what the picture alone loses against the model's own idea of such a character, in a few words.
`"identity": "pale sage-green skin, a soft natural face with light blue-grey eyes and soft pink
lips, a dark grey floral tattoo just below her left collarbone"`. It follows their picture in
every shot's prompt on H3, where the `design` sentence doesn't go (a wardrobe variant keeps its
subject's). Keep it to the face, skin and marks: wardrobe in words gets drawn whether the framing
has room or not. Most characters need none; other models get the whole `design` beside the
picture, so say these things there too.
<!-- /skill:ref -->

<!-- skill:omit -->
Hosted models (Seedance, Kling, Veo, Seedream, …) run behind their provider's content filter,
and an explicit description of a body is what it refuses: for those, seriesmith tells the
model the design without it, in the shot's prose and a reference picture's prompt alike (the
pictures carry the look). Your own ComfyUI's models get the sentence as you wrote it.
<!-- /skill:omit -->

Location descriptions work the same way and must include the light: time of day, direction,
quality. The plate is generated from that sentence. **Name the sources**: the pendant lamp
over the table, the chandeliers, the TV's glow, the streetlight through the blinds. A room
lit by things you can point at renders as a lit set, with pools of light and shadow
between them; "warm lighting" renders as an evenly lit showroom.

<!-- skill:ref series_config -->
### Writing the `look` line

`style.look` is the first sentence of every shot's description, so it is the series'
photography. Write it the way a director of photography would brief a crew: what the lens,
the focus, the light and the film stock do. Adjectives about quality ("cinematic",
"beautiful", "high quality") give the model nothing to draw.

Weak: *"a cinematic prestige drama with moody lighting"*.

Strong: *"a naturalistic live-action prestige drama shot on 35mm anamorphic lenses: shallow
depth of field with the background falling into soft bokeh, low-key practical light with pools
of light and deep soft shadows, lifted blacks, muted desaturated color and fine film grain"*.

**Leave people and places out of it.** The look also opens every reference picture's
prompt, a place's empty plate included, and every shot's. Words about characters, faces,
figures or skin ("soft rounded character design with expressive faces") draw people into a
place that should be empty; words about places or things ("night streets lit by neon
signs", "practical lamps in each room", "luminous skies") draw those in, or fight the
shot's own place (a lighthouse gallery asked to be a neon street). Say how things are lit
and rendered (soft rounded forms, magenta and cyan light, warm tones) and let the cast and
the locations bring the people and the places. A picture's whole prompt, look and all, is under **What the model is
told** in its row in Refs.

**Name the light's quality, not its sources.** "Practical light from the windows and candles"
asks every shot for windows and candles, and a close-up is framed wider to fit them in or has
them invented behind the face. In one H3 test, an extreme close-up asked for "eyes and mouth"
came out a close-up, hairline to collar with candle flames behind, until only that clause of
the look changed to "soft practical light". On the same seed it was then eyes to lips, with
nothing behind but the plate's blur, and a wide of the same room lost nothing but an invented
chandelier. Write "low-key practical light, pools of light and deep soft shadow"; the
windows, candles and lamps go in each location's description, where the shots that see them
read them. `seriesmith check` warns when a look (the series' or a profile's) names a light
source. (`style.look_parts` is the editor's look builder's own record; only `style.look`
reaches a prompt.)

**Leave named colours out of it: they go on whatever is in the picture.** A look with
"rich saturated jewel-toned color with deep greens, sky blues, heraldic reds and burnished
golds" turned the show's character pictures green, blue and red, a white shield with them.
In shots (H3 Ref2VA, one scene), all five takes put someone in a red and gold robe or vest
their picture doesn't have; without that clause, on three of the same seeds, none did, and
the place was as colourful. Colour belongs to the thing that has it: each costume, coat and
prop in its `design`, each place (its stone, its heather, its light) in its location's
`description`. Where colour is the style itself (neo-noir, Technicolor), say it as light or as
a grade ("magenta and cyan light at night", "muted desaturated color") and name every
costume's colours in its `design`.

**A series with day exteriors keeps the light's level out of the look too.** "Low-key" and
"pools of light" ask every shot for night. Under a look of "low-key light motivated by the
practical lamps, windows, screens and signs in each place", an H3 shot on a sunlit morning
parking-lot plate came out at dusk, string lights and all, on every take. For a show that
goes outdoors in daylight, say only how the light behaves ("natural motivated light with
soft contrast, deep soft shadows") and let each location say day or night (**Time of day is
part of the location**).

Each clause is something the model can see: shallow focus and bokeh separate the subject
from the room and soften what the model draws worst, low-key practical light gives the frame
contrast and shape, and grain gives the image the texture of film. Keep it to one sentence;
the per-shot light belongs in the location descriptions and the action.
<!-- /skill:ref -->

### A location is one angle, not one place

One plate per location means every cut rebuilds the same view, and characters appear to pop
into an unchanged picture instead of being discovered by a camera. Author two to four angles
per place and let each shot name its own with `plate:`:

```
office_desk    the desk against the wall, bulb overhead
office_lid     looking up at the propped lid and the moonlight
office_boxes   the wall of file boxes
office_wide    the whole interior at once
```

**Time of day is part of the location.** `street_day` and `street_night` are two entries with
two plates, because the plate carries the light. (A plate can also be made from another by
relighting it: a location with `of:` and `relight:`.)

**Write the angles as one place.** Each plate is drawn from its own `description`, so unless
those sentences share fixed features they describe several rooms with the same name rather
than one room from several sides. Anchor every angle to the same things: *"the kitchen from
the hallway door, sink under the window on the left, the living-room arch behind camera"* and
*"the kitchen from the sink, the hallway door on the right, the arch beyond it"*. That is what
makes the geography hold together across a cut.

**Tie the angles to one master with `of`.** Words alone still give each angle its own
walls and furniture. Give one entry the plate you like (the master) and mark the others as
angles of it:

```json
"ambulance_bay_night":    {"description": "the ambulance bay of a county hospital at night ...",
                           "plate": "../refs/_bg/ambulance_bay_night.png"},
"ambulance_bay_on_drive": {"of": "ambulance_bay_night",
                           "description": "looking back down the covered drive from the doors ...",
                           "plate": "../refs/_bg/ambulance_bay_on_drive.png"}
```

- An angle inherits nothing. It keeps its own `description` and `plate`, and shots still name
  it with `plate:`.
- On an edit model (Klein, Qwen, Rapid AIO, H3 still), an angle's plate is generated **from
  the master's plate**: the same building, materials and light, with only the camera moved.
  On a text-to-image model (Krea 2) it is drawn from its words as before.
- An angle's master must be a location that isn't itself an angle.

<!-- skill:ref series_config -->
**A relit plate is a location too.** The same view under another light (the street at dusk
for a flashback, the porch at night) is a location with `of:` and `relight:`, a relight
preset's id (`dusk`, `night`, `rain`, `neon`, …) or the instruction in your own words:

```json
"street_dusk": {"name": "Street (Dusk)", "of": "street", "relight": "dusk",
                "description": "a wet night street ... It is dusk, a deep blue evening sky ...",
                "plate": "../refs/_bg/street_dusk.png"}
```

- On an edit model its plate is made **from the source's plate** with that relight: the
  same place, only the light changed. Its description should carry the new light, since
  shots read it.
- Name it like any location: `# sq04 street_dusk`, or `plate: street_dusk` on a shot.
- The source may be an angle; a relit plate's source can't itself be relit.
- The editor can also make these from the plates (Relight on a sequence; a 360 panorama or a
  camera tour of a master for its angles' pictures): in a config you only name them.
<!-- /skill:ref -->

### Medium and close shots get a crop of the plate

A video model takes a plate as what the place *is*, not what the camera sees. In front of a
wide establishing plate, a medium shot comes out as wide as the plate, or, told less about
the room, the model invents what fills the closer view. Give it the closer view as a picture:
a **crop**, a location that is one part of another's plate, closer.

```json
"vending_alcove_drinks": {"of": "vending_alcove_night", "crop": "left",
                          "description": "the drinks machine and the water fountain of a small hospital vending alcove at night"}
```

- `crop` says which part: `center`, `left`, `right`, `top`, `bottom`, `top-left`, `top-right`,
  `bottom-left` or `bottom-right`. `zoom` says how much closer, 1.2 to 3 (1.6 when left out):
  the crop keeps 1/zoom of the plate's width and height, centred on that part.
- `description` says what that part shows; left out, it's the master's. Its picture is made
  from the master's plate, cut and enlarged, when you build or render (**Upscale** on its row in
  the Refs tab gives it the detail a stretch can't); `plate` names it if you want it somewhere
  else. A picture you put there yourself (or make in the Refs tab with an edit model) is kept.
- A crop's master may be an angle or a relit plate, not another crop: crop the master with a
  larger `zoom` instead.

seriesmith never crops by itself: the script decides. Go through every medium and close shot:

1. **Every `ms`, `mws`, `cowboy`, `mcu` and `cu` gets a crop**, unless its plate is already that
   close: a location whose description is one thing filling the frame, just what is directly
   behind a person at that size (a door, a counter seen from a stool, the wall behind a desk
   chair). **An angle is not close because it is an angle**: an `_on_` location whose description
   names a whole wall, a room's corner, a car seat with the dash and windows, a row of pews, or
   more than one or two things, is wide for a medium shot. Go by what the description says it
   shows, not by its name; when in doubt, crop. Mark a location that is already close
   `"framing": "close"` (or `"medium"`): `seriesmith check` warns about every medium and close
   shot on a wide location's whole plate (and the Refs tab badges the place **uncropped**),
   and a location marked so, or a crop, is never flagged.
2. **The zoom follows the size**: `mws` and `cowboy` about 1.4 to 1.5, `ms` 1.5, `mcu` and `cu`
   2.2 (2.0 when 2.2 would cut away the thing the person is at: the door, the desk, the pump).
   A plate with both medium and close shots in one part gets two crops of that part, one for
   each (`<master>_<part>` at 1.5 and `<master>_<part>_close` at 2.2): a close-up on the 1.5
   crop comes out medium.
3. **The part is what is behind the person**: where they stand or sit in the plate, so the crop
   keeps the thing the action puts them at (the door they wait by, the desk they lean on).
   Take it from the words: the location's description ("the office door on the right", "the
   drinks machine on the left") and the shot's staging; when neither says where the thing is,
   `center`, which is where a plate's subject usually sits. Shots in different parts of one
   plate get different crops.
4. **Two people facing each other** never share a crop: each gets a crop of their own angle
   (**Two people talking need an angle each**), or of another part.
5. **Keep the full plate** for wide shots (`ws`, `fs`, `ews`); `ecu` inserts of hands, papers and
   screens, where the object fills the frame; a shot the action composes against the whole
   view ("small on the left third, the pickup on the right", "walks toward camera down the
   corridor"); and a plate that is what the person looks at rather than what is behind them.
6. **Ids are the show's, not the episode's**: crop pictures live beside their master in the
   show's `refs/`, so an id another episode already uses for a different crop (another part or
   zoom, or a master with another plate) needs a different id.
7. **Give each crop a `description` of what that part must show** ("the green side door with its
   padlock and the brick around it"): it says what the crop is for, and lets whoever builds the
   episode check it. Each crop is cut at the build and shown on its row in the Refs tab; one that
   shows only wall, floor or sky, or misses what its description names, has the wrong part or too
   much zoom: move the part or lower the zoom. Working from the script alone, without the
   pictures, say so when you hand it over, so the crops get that look. A crop without one
   speaks with its master's description, and an insert (a close shot of a thing, no one in
   it) names its place by the first clause, up to the first comma: start the crop's
   description with the thing itself ("close on the cracked dashboard of an old pickup
   truck, its air vents and an old radio"), not with the room it's in.

<!-- skill:ref series_config -->
### What a place sounds like: `ambience`

A location may say what is **heard** there, its room tone or air, in `ambience`. An
ambience bed is made from those words (on MMAudio by default, with "No music, no voices,
no speech." added) and looped under every shot of every sequence set there, so a room's
hum runs across its cuts instead of starting and stopping with each take:

```json
"diner": {"description": "a small roadside diner at night, a red vinyl booth ...",
          "plate": "../refs/_bg/diner.png",
          "ambience": "Room tone of a small roadside diner at night: a refrigerator hum, the buzz of a neon sign, the faint clink of dishes from the kitchen, an occasional car passing outside."}
```

- Write what is heard, as a sound designer would: the steady bed first (a hum, rain, wind,
  traffic), then a few sparse events (a clink, a car passing). Never music, a voice or a
  line someone says.
- A bed belongs to the **place**: an angle or a relit version (`of:`) plays its place's bed,
  so the cut between them doesn't change the room. Give a variant its own `ambience` only
  when it sounds different (the hall at golden hour, with evening birds).
- The bed's file is `ambience_bed`, a path like `plate`'s. Leave it out: it is `_amb/<id>.wav`
  in the refs folder the plate is in (`../refs/_amb/diner.wav` beside `../refs/_bg/diner.png`).
  A recording of your own can be named there with no `ambience` words.
- Nothing is automatic: a location with no `ambience` (and whose place has none) gets no
  bed. `seriesmith refs` makes the beds refs_todo lists; the editor's Refs tab has them under
  **Ambience**. Its level is the mix's (the Ambience lane, [EDITOR.md](EDITOR.md)).
<!-- /skill:ref -->

### Two people talking need an angle each

This is the one that spoils scenes most often, and the build warns about it.

<!-- skill:omit -->
```
sequence sq11: Skye and Dr. Walter each get their own shot on the same plate (cafe_couch), so
they are drawn against one background from one view and the cut reads as a single camera
rather than a reverse angle. Give the location an angle per speaker and name it with `plate:`.
```
<!-- /skill:omit -->

One plate is one picture. Two singles built on it are drawn against the same background from
the same view, so cutting between them looks like one locked-off camera that people step into
and out of — not a conversation. No wording fixes it, because the plate is a picture and the
prompt is only words.

Author the scene as three entries and name one per shot:

```
cafe_couch          the whole seating area, both of them in it — the establishing shot
cafe_couch_on_skye  past Walter's shoulder to Skye on the left of the couch, window behind her
cafe_couch_on_walt  past Skye's shoulder to Walter in the armchair, the counter behind him
```

```
## sh768
who: skye, walter
plate: cafe_couch
size: medium
dur: 3.04
They settle in with their cups.

## sh772
who: skye
plate: cafe_couch_on_skye
size: close
dur: 2.33
Skye looks up over the rim of her cup, her eyes off to frame right.
SKYE: You're early.
```

**Keep them on one side of the line.** Decide who sits on which side and keep it: if Skye is
on the left of the two-shot, she stays screen-left in her single and looks off to frame
right, and Walter looks off to frame left. Write that into the **action** line — *"her eyes
off to frame right"*, *"he answers with his head bowed, his eyes down and to frame left"*.
There is no field for it; the action sentence reaches every target's prompt and is where a
real script would put it anyway. Without it a model does what it was trained to do and talks
to the camera. Say only where the eyes go: "not at the camera" puts the camera in the prompt,
and the model turns to it (see **Say what is there**).

The same applies to a character alone in a room who is meant to be aware of someone off
screen: say where they are looking. `seriesmith check` warns about a single whose one person
speaks and whose action never says where they look.

**An eyeline is a direction, never a person.** In a single, the one being spoken to isn't in
the shot, so don't name them in it: write where the eyes go, "looking off to frame left", not
"looking off to frame left at Junior", "at him" or even "at Junior, who is out of frame". The model draws whoever the words mention, wherever the sentence puts them.
The same goes for anyone the action reaches toward or stages ("holds up a hand to stop her at
the foot of the steps", "slides the folder toward him") or puts where the frame can see in
passing ("her shoulder soft in the foreground", "past her"): say the gesture and its
direction ("holds up a flat hand off to frame right"). In one H3 test, a single of Earl,
"looking off to frame right down at her", with no one else in `who:`, got an invented girl
in a plaid bow. Who they're looking at is the cut's job: the reverse shot shows them. If the
shot really does hold both people, put both in `who:` (an over-the-shoulder is `size: ots`),
and then naming them is right. `seriesmith check` warns when the action names a character
who isn't in the shot's `who:`.

### Say what is there

A video model attends to every word of its prompt, and most have no negative prompt to steer
away from anything. A thing named in order to forbid it is still
named: "no photographs on the wall" hangs the wall with photographs, "never looks at the
camera" turns the head to it, "without a cut" asks for a cut. Say what is there instead:
"bare plaster walls", "her eyes off to frame left", "one unbroken take". This holds for
every line that reaches a prompt: a shot's action, `camera:`, `extras:` and `sound:`, and
the series config's look, the designs and voices of the people in the shots, and the
locations' descriptions. `seriesmith check` warns about each such phrase ("no", "not",
"never", "without" and the rest, passing over "no more than" and its like).

Words someone says go in a dialogue line, never in quotation marks in the action (`Ada says,
"Run."`): a line is what the model voices and the cut times. `seriesmith check` warns about
quoted words with a speaking verb in the action; quoted lettering (a sign that reads "OPEN")
is left alone, though on-screen lettering has its own field, `text:`.

**Clothes are fixed within a shot.** They come from the character's `design` and sheet, so
"takes off his hat" or "pulls on her coat" can't be written as action: a character who
changes is a second subject (a variant), and the change itself is cut round.

<!-- skill:ref people -->
### A picture for each distance: `views`

On H3 Ref2VA a character can have up to five separate pictures, and the shot's `size:`
picks the one it sends, whole:

```json
"views": {
  "full": "../refs/ada/ada_full.png",
  "medium": "../refs/ada/ada_medium.png",
  "close": "../refs/ada/ada_close.png",
  "side": "../refs/ada/ada_side.png",
  "back": "../refs/ada/ada_back.png"
}
```

`full` (head to toe, three-quarter) goes to wides and the angles `low`, `high` and `pov`; `medium` (the
waist up) to `ms`, `mws`, `cowboy` and `ots`; `close` (head and shoulders) to `mcu`, `cu`
and `ecu`. A strip's medium shots get the full-length panel, where the face is small and
the model fills it in, so `medium` and `close` are the two worth making first. A
shot's `view:` names one instead, any of the five at any size, for everyone in it or by name
(`view: ada back, bo close`): `view: close` for a wide that pushes in to a face. `side` and
`back` are sent only when a shot asks. A view that
isn't there gives way to the nearest one. `views` may stand beside a `sheet` (which other models still read) or replace it. A
wardrobe variant has `views` of its own, never its base's. Props and vehicles have none.

### A wardrobe change is a new subject

A character's clothes live in their `design` sentence and in their
model sheet, so a character who changes clothes is a second subject with `of:` — a
**variant** — not a note in the action line:

```json
"gina": {
  "kind": "character", "name": "Gina", "design": "a woman in her forties, dark hair cut short, a grey mechanic's coverall over a black tee, steel-toed boots",
  "sheet": "refs/gina/gina_sheet_4panel.png",
  "voice": "low and dry, never hurried",
  "voice_sample": "audio/voices/gina_sample.wav"
},
"gina_towel": {
  "of": "gina",
  "design": "a woman in her forties, dark hair cut short and soaked flat, a white bath towel wrapped and tucked at the chest, bare feet"
}
```

A variant needs exactly two lines: `of:` and its own `design`. Everything else — `kind`,
`name`, `voice`, `voice_sample` — is inherited, so one character still has one
voice, and a `sheet` path is derived from the original's (`refs/gina/gina_sheet_4panel.png`
becomes `refs/gina/gina_towel_sheet_4panel.png`). Give it its own `sheet` line to put it
somewhere else. Generate that sheet like any other reference; starting from the original's
approved views holds the face far better than generating it cold.

In the script, name the variant where it is on screen and go on calling the character by
their name:

```
## sh120
who: gina_towel
size: medium
dur: 3.04
Gina leans out of the bathroom door, one hand on the frame.
GINA (low): Don't come in.
```

`who:` takes the variant; `GINA:` still speaks, and the line is given to whichever of her is
in the shot. A shot names one or the other, never both, and never two variants of the same
subject — cut the shot where the change happens.

**Why not a `wear:` line on the shot?** Because the reference sheet would still show the old
clothes, and the prompt would have to argue with the picture. H3 preserves a subject as a
whole — its `fully_preserved` marker covers face, hair, proportions *and* wardrobe — so the
only way to contradict the sheet is to weaken the whole subject, which loosens the face in
order to change the clothes. A variant keeps the identity lock and swaps the picture. It also
costs nothing on the other targets: LTX-2 and Wan have no reference images and read the
`design` sentence, which is already the variant's.

A variant is for a state a shot is *in*, not a change it *makes*.

### Never show the change itself

No video model today can take a hat off, pull on a glove or shrug out of a jacket and keep it
off. The item comes back, doubles, or melts into the hands, and the next shot puts the sheet's
version straight back on him. So **a shot's wardrobe is fixed from its first frame to its last,
and it is what the subject's sheet shows.** Don't write dressing or undressing into an action
line: not taking off a hat, gloves or glasses, not hanging up a coat, not stepping into
coveralls or tying on an apron. Small things matter most, because they are the easiest to
forget. A mesh glove pulled off in one shot is back on in the next, because nothing told the
next shot it was gone.

When the story needs the change, cut around it:

- **Start it, then cut.** Show only the beginning (his hand going to the brim, fingers on the
  zipper) and end the shot there. The next shot is already in the new state.
- **Land on an insert.** Cut to the item or the hands, not the face: the hard hat held against
  his chest, framed below the chin, or a bare forearm hanging the navy jacket on a locker hook.
  Make the item a prop (`with: hard_hat`) and keep the character out of `who:`, or frame it
  tight enough that only the hands show. An insert has no face to drift and needs no new sheet.
- **Cut away.** Go to the other character's line or reaction, then come back to the variant.
- **Change off screen.** End one scene in the old clothes and open the next in the new ones.
  Luis walks into the locker room in his jacket, and the next scene finds him on the line as
  `luis_plant`.
- **Don't change at all.** The gesture is often not needed. Glasses can be looked over or
  pushed up instead of taken off, and a man can fold his hands and wait with his hat still on.

Once the new state is on screen it holds. Every later shot of that character names the
variant until another cut brings the old clothes back, so add the variant (a design sentence
that says how he looks now: "bareheaded, a hairnet over short grey hair") before writing the
shots that need it. Its sheet is an edit of the original's views, so it's cheap.

For example, the hat coming off in Kemp's office. Written as an action, the hat is on again
two shots later:

```
## sh320
who: luis_plant
Standing just inside the door, Luis takes off his hard hat and holds it in both hands, ...
```

Instead, let Kemp's shot before it be the cut-away, and have Luis enter his next shot already
bareheaded, holding the hat as a prop:

```
## sh320
who: luis_plant_bareheaded
with: hard_hat
Standing just inside the door, Luis holds his hard hat in both hands against his chest, ...
```

and every later shot of him in the office is `luis_plant_bareheaded` too.
<!-- /skill:ref -->

## The script: epNN.md

```
= ep01  The Gold Path

# sq01  street_gate

## sh010
who: huey
size: wide
dur: 3.04
Huey drifts to a stop at the edge of the yard and looks off down the empty street.
camera: pushes in on him at slow speed
sound: late-afternoon suburban ambience, distant birds, a faint breeze

## sh020
who: riley, huey
with: backpack
size: medium
dur: 4.46
plate: street_yard
Riley runs into frame from the left and pulls up hard beside Huey.
Huey does not turn his head.
camera: arcs around behind them with small amplitude at slow speed
RILEY (breathless): There's gold at the end of the path.
HUEY (flat): There is not.
MOM (V.O.): Shoes off in the house!
sound: running footsteps on grass, fabric movement
```

| Line | Meaning |
|---|---|
| `= id  Title` | episode header, once at the top |
| `# sqNN  location` | sequence; the location must be a series config key |
| `## shNNN` | a shot. **Every `##` is a cut** — no `CUT TO:` needed |
| `who: a, b` | characters on screen, in this order (on H3 Ref2VA they become `<Picture 1>`, `<Picture 2>`, … in it); `cast:` is the same |
| `with: x, y` | props and vehicles, after the characters; `props:` is the same |
| `size: mcu` | shot size, from extreme close-up to extreme wide (`ecu`, `cu`/`close`, `mcu`, `ms`/`medium`, `cowboy`, `mws`, `fs`/`full`, `ws`/`wide`, `ews`), or an angle (`pov`, `ots`, `low`, `high`); the full names work too. Opens the shot's prompt as its framing ("A medium close-up frames… from the chest up"), and decides how much of the location and of the sheet is used. See **Faces need room** |
| `plate: street_gate` | this shot's angle; defaults to the sequence's location |
| `dur: 3.04` | duration in seconds, from the grid below (`duration:` is the same) |
| `dur: auto` | derive the duration from the dialogue at this shot's pace |
| `dur: model` / `dur: model 3-8` | let the video model choose the length when it renders, optionally between 3 and 8 seconds; see **Letting the model time a shot** |
| `audio: 3.10-7.40` | window on a locked dialogue mix; sets the duration instead |
| `pace: slow/normal/fast` | 3.6 / 4.4 / 5.4 syllables per second |
| `camera: pushes in…` | camera move, **without** the words "The camera" |
| `sound: …` | ambience and physical action sounds |
| `music: …` | audience-only score; omit for none |
| `extras: …` | other people in frame, described; see **Crowds and extras** |
| `text: OPEN 24 HOURS` | on-screen text the picture must show (a sign, a note, a screen), quoted into the prompt. Never the series title or credits: those are added in the edit, not rendered into a shot |
| `policy: generate` | this shot's audio: `generate` (the model makes all of it), `dub` (lip sync to the recording's `audio:` window, which becomes the soundtrack), `dub_keep_foley` (the same, keeping the model's sound effects under it) or `clone` (spoken in each speaker's `voice_sample`). Without it, dialogue shots follow `audio.mode` and silent ones generate |
| `retention: partially_copy` | how closely a dubbed shot copies the recording: `fully_copy`, `partially_copy` or `reference` (H3 Ref2VA; dub shots only) |
| `model:`, `lora:`, `steps:` | per-shot render overrides; also valid under a `#` header. `lora:` takes one LoRA (`soft_light.safetensors`, `soft_light.safetensors:0.6` for a strength) or a chain of them separated by commas, applied in that order (`lora: turbo_8step.safetensors, soft_light.safetensors:0.6`); `lora: none` for none: where the pass's LoRA is a turbo (H3's), that renders the full model, the pass's base preset (20 steps, `res_multistep` on H3); a shot's own `steps:` still wins |
| `attention: full` | how H3 attends: `spark` (the default, fast), `full` (closest to the model's own picture, much slower), `full_fast` or `sla`. Also under a `#` header, in a profile or in the `series` block. The older `sla: off` means `full` |
| `view: back` | which of a character's `views` is sent, instead of the size's: `full`, `medium`, `close`, `side` or `back` |
| `lens: shallow` | the lens the shot is shot on: `spherical`, `anamorphic`, `vintage`, `wide`, `long`, `shallow`, `tilt_shift` or `deep` (the look builder's Lens row). The action opens with its words ("Shallow depth of field: the subject sharp, the background falling into soft bokeh."), so every model reads it. Also under a `#` header, for its shots. Shallow focus shows the most |
| `profile: dialogue_close` | a render profile from the series config; also valid under a `#` header |
| `target: ltx2` | the video model for this shot or sequence (`minimax_h3_ref2va`, `fasth3_omni`, `h3_singularity`, `h3_hybrid`, `ltx2`, `ltx2_ingredients`, `ltx2_msr`, `minimax_h3_fl2va`, `wan22_i2v`, `wan22_ti2v`, `wan22_vace`, a hosted model such as `seedance_2_5`, `hold` for a picture held still, or a show's own); see **Choosing a video target** |
| `first: generate` / `last: refs/x.png` | how this shot's first / last keyframe is made: `generate`, `import`, `none`, or a path to an image; also valid under a `#` header (the default of its shots); see **Keyframes** |
| `continuous: first` | this shot carries straight on from the previous one in the cut: `first` (open on its last frame) or `latent` (hold the previous take's last frames and carry on from them); `multishot` renders it in one generation with the shot before (see **Several shots in one generation**); under a `#` header, every shot after the sequence's first; `none` breaks the chain; see **Continuous shots** |
| `cold_open: true` | it plays before the opening titles: a master puts the series intro in right after the cold open's last shot. Under a `#` header, every shot of the sequence; on a shot, that shot (`cold_open: false` takes one out of its sequence's). The cold open is the cut's first shots, one after another: see **A cold open** |
| `overlap: 39` | frames of the previous take a `continuous: latent` shot holds (39, the default, is right almost always; any other number rounds up to 22, 39, 56, 73, ...); also valid under a `#` header |
| `NAME: line` | dialogue from someone on screen (the name is a character's key, in capitals) |
| `NAME (breathless): line` | a delivery direction, written into the prompt |
| `NAME (V.O.): line` | voiceover: speaks, is not drawn, costs no reference slot |
| `NAME (O.S.): line` | off-screen: in the space, outside the frame |
| `NAME (V.O., on the truck radio): line` | a voice marker and a delivery together; the note describes the voice and is never spoken |
| `// text` | comment |
| `// structure: Pixar Story Spine` | the episode's story structure ([STORY_STRUCTURES.md](STORY_STRUCTURES.md)), near the top: the first-pass score reads it. A comment: nothing renders from it |
| `// beat: Until one day…` | above the first shot of a beat (or its sequence's `#` header), the beat's name as its structure writes it: the score's sections and turns. A **Cold Open** or **Teaser** beat's sequences also get `cold_open: true` |
| `// duration: 22:00` | near the top: the length the episode is aiming at, which sets the storyboard's targets ([STORYBOARD.md](STORYBOARD.md)). Nothing else reads it |
| `// act: My Own Act` | above a beat: an act of your own on the storyboard, for a beat its structure doesn't place. Nothing else reads it |
| `// theme: show, tender` | above a shot: a theme on that moment, held low to the end of its scene (`sting` in the words: a sting on the shot). The theme is `story`, `show`, `runner` or one the series config names |
| `// flashback` | above a sequence that's a flashback: its music an echo, thinner and further away |

Any other line is action prose. Prose under a `#` header before its first shot is a
scene-setting note and is ignored. A line under a `#` header (`model:`, `lora:`, `steps:`,
`profile:`, `target:`, `first:`, `last:`, `overlap:`) is the default for every shot in the
sequence (`continuous:` for every shot after the first); a shot's own line beats it.

<!-- skill:ref models -->
### Rendering a shot on LTX-2

`target: ltx2` on a `##` shot, under a `#` header, or in a profile renders that shot (or
sequence) on LTX-2.5; one episode can mix models freely. What changes for an LTX shot:

- **Words first, pictures when they're there.** Everyone in `who:` / `with:` is described
  from their `design` and the place from its `description`, so those sentences must carry
  the look. When the pictures exist and LTX's ingredients LoRA is installed, they're also
  tiled into one reference sheet for the shot (`lora: none` turns that off). One person on
  the sheet holds well; with two or more LTX can render the sheet itself, so put a group
  shot on `ltx2_msr`, or render it from words with `lora: none`. A first or last keyframe
  pins the picture when there is one.
- **Its own grid:** `8k + 1` frames, up to about 20 s; a `dur:` lands slightly differently
  than on H3.
- **Sound** is made with the picture: generated, dubbed to the recording, or cloned from
  each speaker's `voice_sample`.
- **`camera:`** for a move you want; without it the camera stays still.
- **A quality pass:** the default transformer is distilled (8 fixed steps). The dev
  transformer renders a 30-step quality profile for crisper lines and steadier faces, at
  little extra cost; give the shots that want it a profile:

  ```json
  "profiles": { "quality": { "target": "ltx2",
                             "model": "ltx-2.5-22b-dev-transformer-comfy-int8-convrot.safetensors" } }
  ```

### Rendering a shot on LTX-2 with its refs: `target: ltx2_ingredients`

LTX-2.3 with the "ingredients" LoRA, which keeps a recurring character like its sheet.
As LTX-2 above, except:

- **Its pictures are required**: one sheet tiled from each character in `who:` (the face on
  a one-character close-up, else the body), each prop in `with:`, then the plate. The model
  only reproduces what's on the sheet, and bigger panels carry better: keep important shots
  to few subjects, and the plate clean.
- **Best at 5.04 s** (what it was trained on); 2 to 20 s render, with a warning off 5.04.
- No `clone`: such shots generate.

### Rendering a shot on LTX-2.5 with several people's pictures: `target: ltx2_msr`

LTX-2.5 with the MSR LoRA: up to four people or things as pictures, plus the plate. As
LTX-2 above, except:

- **Its pictures are required.** A person's face picture can be a variant named for it
  (`charming_face`, `"of": "charming"`); without one, the top of their picture is used.
- **Write the action plainly.** MSR follows the words closely: "the women behind him" in a
  close-up can put them in it. Name who is in frame and keep anyone else out of the sentence.
- **Give a group time.** Three people held in 4–5 s shots; in 1–2 s shots one or two often
  went missing. One person holds at any length.
- Speech varies by seed: reroll a garbled line. No `continuous: multishot`.

### Rendering a shot on H3 from keyframes: `target: minimax_h3_fl2va`

H3's first/last-frame model: H3's grid, sizes and dialogue, but **no reference pictures**.
What pins the look is the shot's keyframes (`first:` / `last:`, or the previous shot's last
frame with `continuous: first`); with neither it is text-to-video.

- Everyone is described from their `design`, the place from its `description`; a keyframe
  wins where it and the words differ.
- Sound: generated, dubbed, or cloned (the lines are made by LTX-2.5 first, so `clone` needs
  LTX-2.5 installed too).
- Best at 5 to 15 s; longer renders with a warning.

### Rendering a shot on Wan 2.2: `wan22_i2v`, `wan22_ti2v`, `wan22_vace`

Three silent models:

- **`wan22_i2v`** (14B) animates a picture: **a first frame is required** (`first:
  generate`, an imported picture, or `continuous: first`). A last frame too makes it a
  first/last-frame shot.
- **`wan22_ti2v`** (5B): text-to-video, or from a first frame when there is one. The fast,
  cheap one, and where an I2V shot with no first frame can go.
- **`wan22_vace`** (14B): keeps characters like their sheets (one picture made from the
  sheets of `who:` and `with:`; the place is in words). First and last frames optional.

What every Wan shot has in common:

- **No sound.** Dialogue is acted silently (`check` warns); the sound goes on in the edit.
  Keep a shot that needs lip sync on a model with sound.
- **Keep it to 3 s or less.** The 14B models were trained on 3.4 s and follow the prompt less
  after that; past 6.7 s a shot must be split. Lengths are on a `4k + 1` grid.
- **No `sound:` or `music:`**: they are ignored.
- Sizes are the model's own (1280×720 or 1280×704 final, 832×480 proxy); the cut scales them.

### Keyframes: `first:` and `last:`

Some models start (or end) a shot on a picture: its **keyframes**. Which shots need one
follows from the model:

- `wan22_i2v` and `hold` **require** a first frame;
- `ltx2`, the FL2VA models, `wan22_ti2v` (first only), `wan22_vace` and the hosted models
  use them when they exist (a hosted model given a first frame is sent the keyframes instead
  of the character pictures);
- H3 Ref2VA, H3 Singularity and H3 Hybrid read a first or last frame on a shot that asks for
  one (a `first:` or `last:` line; **Continuous shots** says where a `continuous: first` shot
  renders), their pictures kept; nothing when it asks for neither;
- FastH3 Omni, `ltx2_ingredients` and `ltx2_msr` don't read them.

How each is made, on the shot or under a `#` header for all its shots:

```
# sq02  workshop
first: generate

## sh030
last: generate
first: refs/stills/sh030_open.png
```

| value | meaning |
|---|---|
| `generate` | a still made from the shot's own description (the default) |
| `import` | the person will import one |
| a path | this image, relative to the episode |
| `none` | no keyframe, even where the model could use one (a required one stays required) |

A generated still draws the shot's look, framing, place and cast at a moment of the action:
`first` from the action's first sentence (about to happen), `last` from its last (done). So
write the action as a short sequence of sentences, and both ends come out right.

A first frame from the previous shot isn't a `first:` value: the shot says
`continuous: first`.
<!-- /skill:ref -->

<!-- skill:ref continuity -->
### Continuous shots: `continuous:`

A shot that carries on from the one before it says so, and how. There are three ways, and
they answer different needs:

| `continuous:` | What it does | Use it for | Renders on |
|---|---|---|---|
| `first` | opens on the previous shot's last frame | picking up exactly where a shot ended, on almost any model | every model that reads a first frame; H3 Ref2VA's and FastH3 Omni's move to their FL2VA |
| `latent` | holds the previous take's last 1.6 s (picture and sound) and goes on from them | one unbroken take built from several renders: the camera and the action keep running, no cut | H3 Ref2VA, FastH3 Omni, H3 Singularity, H3 Hybrid; the shot it continues can be from any model |
| `multishot` | renders it **in the same generation** as the shot before: one clip with cuts in it | a scene cut between angles, where the model sees every shot at once | the H3 family (Ref2VA, FastH3 Omni, FL2VA, Singularity), Seedance, Kling v3 Omni, Kling O1 |

`first` and `latent` make a **continuous take**: each shot is its own render, joined so the
cut doesn't show. `multishot` makes **real cuts inside one render**: the model draws a shot,
cuts, and draws the next, keeping the people, the light and the blocking the same across
them because it sees them all at once.

```
## sh090
continuous: first
```

- Only the shot that continues says it, and "previous" is the previous shot in the cut.
- Under a `#` header, `continuous:` covers every shot after the first **in that sequence**.
  A shot breaks the chain with `continuous: none`.
- Use `first` or `latent` only when the shot really picks up the previous picture (the same
  framing carrying on, a match on action). After a real cut (a new subject, a new angle, a
  different size) leave it off.

**`first`.** A shot on a model that reads a first frame (LTX-2, Wan, the hosted ones) stays
on it. One on H3 Ref2VA moves to H3 FL2VA, and one on FastH3 Omni to its own FL2VA, unless
the shot names its own `target:`. FL2VA draws everyone from words, without their pictures.
H3 Singularity opens on the frame itself with its pictures kept, and so can Ref2VA with
`"first_target": "minimax_h3_ref2va"` in the `series` block (`"h3_singularity"` sends the
continuing H3 shots there instead).

**`latent`.** The render holds the end of the previous take at its head and generates the
rest from there, so motion, sound and the camera carry across the join; the held frames are
cut off again, so the take starts where the previous one ended. It keeps its own pictures.
The previous shot can be on any model: when it isn't H3's, its last frames are encoded
instead (a silent one, such as Wan, holds no sound). On H3 Ref2VA, H3 Singularity and H3
Hybrid a `latent` shot can also end on a picture: give it a `last:` line, and it carries on
from the shot before and lands on that frame (the next shot's first frame, say), so the
join after it can match too.

- **Keep the framing and the camera move the same across a latent chain**, and open each
  shot's action on what the held frames show. A shot that asks for a new size, a new move or
  a new place in the room is read as a new shot, and H3 cuts to it right after the held
  frames.
- **Over a long chain, prefer `latent` to `first`.** Every latent shot gets its pictures
  again, so the look stays anchored; a `first` shot on FL2VA has only the frame it opens on,
  so whatever drifts in one shot is where the next starts. In a ten-shot test of one man
  pacing a room, the latent chain held its brightness (36 to 39 of 255) while the FL2VA
  chain climbed to 90, doubled its contrast and redrew the room.
- **`overlap:`** is how many frames are held: leave it at the default, 39 (1.6 s). Fewer
  give H3 too little motion to carry on; more cost time for nothing. Any other number rounds
  up to H3's next (22, 39, 56, 73, …). Per shot, under a header, or for the series:
  `"continuous": { "overlap": 39 }`.
- A latent shot costs about 40% more render time, and its take can run up to 0.7 s longer
  than its `dur:`.

### Several shots in one generation: `continuous: multishot`

`continuous: multishot` on a shot renders it **in one generation with the shot before it**.
A run of such shots, with the shot they follow, is a **group**: the model sees the whole
scene at once, so blocking, light and performance carry across the cuts, and the same
people come back after a cutaway as themselves.

```
## sh040
who: stepmother, mia, ava
size: ms
dur: 4.46
...
## sh050
continuous: multishot
who: charming_face
size: cu
dur: 1.62
...
## sh060
continuous: multishot
who: stepmother, ava, mia
dur: 1.62
...
```

- **Every shot stays a shot in the script**, with its own `who:`, `size:`, `dur:`, action,
  lines and `sound:`. Under a `#` header it groups every shot after the sequence's first;
  `continuous: none` starts a new group. A group never crosses a `#`.
- **It renders as one take**, under the group's first shot, its length the shots' `dur:`
  together. The model lands its cuts near the script's times: H3 within about half a second,
  Kling v3 Omni within about a second, Kling O1 to the frame; Seedance times them itself.
- **Limits:** Kling, at most 6 shots and 15 s; Seedance 2.5, 30 s (2.0: 15 s). `check`
  refuses a group on a model that renders one shot a call (Veo, Runway, Wan, LTX).
- **One set of pictures for the whole generation**: every person in the group once (a
  wardrobe variant in a later shot isn't sent), up to the model's slots (Ref2VA, Singularity and
  FastH3 Omni eight: background people can be one group subject, `members`), and **one plate**,
  the first shot's (Seedance: every shot's). A close-up on another plate is drawn as a
  blurred crop of the one sent; a wider shot on another plate gets its place in words.
- **A group can carry on from the shot before it** with `continuous: latent` on its first
  shot. `continuous: first` works too, but renders the group from words and that frame,
  without its pictures.
- **Sound is generated**: a dubbed or cloned shot can't be in a group.
- It is no fix for a jump cut: two near-identical shots in one generation still cut as one.
<!-- /skill:ref -->

<!-- skill:ref series_config -->
### A cold open: `cold_open:`

A teaser before the opening titles: the episode's first scene, then the series intro, then
the rest. Mark the sequences (or shots) that play before the titles:

```
# sq01  diner_night
cold_open: true
```

- **It's the cut's first shots, one after another.** A master (and the editor's **Titles**)
  puts the series intro in right after the last of them; without any, at the start.
- **The cut's order decides.** A marked shot moved after one that isn't is a gap: master
  refuses until it's fixed. In the editor, right-click the clip the cold open should end on,
  **In the cut › Cold open ends here**: the marks are rewritten to the cut as it is.
- **A dissolve can't cross the break**: the titles go in on a cut.
- Export and the mix are the cut as it is, with no titles; Play all's **Titles** plays the
  intro and outro where a master puts them.
- **Writing one:** a structure's **Cold Open** or **Teaser** beat is a cold open, and so is a
  screenplay's `COLD OPEN` or `TEASER` heading (SCRIPT_CONVERSION.md): mark those
  sequences, and only those.
<!-- /skill:ref -->

<!-- skill:ref models -->
### A picture held still: `target: hold`

`target: hold` holds the shot's first keyframe still for its `dur:`: a card ("Two hours
later"), a title, a still, a freeze frame. It runs on this machine and costs nothing.

```
## sh045
target: hold
dur: 2
first: cards/two_hours_later.png
A card: Two hours later.
```

- **The picture is required**: a picture of the person's (`first:` a path), or
  `continuous: first` for a freeze frame of the shot before.
- It reads nothing else but its `camera:` line, but write an action all the same: it's what
  the shot is.
- **It can move.** `camera: slow push-in` closes in on the picture's centre across the hold
  (8%; `push in` 15%, `fast push in` 30%), `slow pull back` opens out from it. A freeze held
  dead still can look like the player stalled; a slow push keeps it alive. Any other camera
  line holds it still.
- **Its lines are voiced.** A hold with dialogue (a narrator over a freeze frame) makes its
  lines on the episode's voice model when it's generated, then holds the picture over them.
  The voice model is H3, rendering a tiny dub track for the sound only, unless the episode's
  voice model is another. The voice is laid as it came, and the hold keeps its `dur:`, so
  give it room for the line. Where it sits is adjusted in the cut. A hold with no lines is
  silent.

```
## sh210
target: hold
continuous: first
camera: slow push-in
dur: 4
NARRATOR (V.O., over the freeze, dramatic): And so begins... a love story. With a fish.
```

### Rendering a shot on a hosted model: Seedance, Kling, Veo, …

A hosted model (`target: seedance_2_5`, `kling_v3_omni`, `veo_3_1_fast`, `wan_3_0`, …)
renders in its provider's cloud, one paid call per take (it needs a Comfy API key). What it
is sent:

- **The prompt:** the same prose LTX and Wan get, with each character's `design` less what
  describes a body: the provider's content filter reads the request (see **Writing the
  `design` sentence**). The provider looks at the pictures too: a revealing reference can be
  refused whatever the prompt says.
- **The pictures:** the shot's keyframes when the model reads a first one and the shot has
  it. Otherwise one picture of each character in `who:`, each prop in `with:`, then the
  plate, up to the model's limit (the table below). Past the limit the rest are left to the
  words, and `check` says who wasn't sent: pick a model that takes more, or describe a
  subject in the action instead.
- **Who's who:** Seedance's prompt defines each picture from the opening of its `design`
  (*Define a young woman with blonde hair … in @Image 1 as Cindy*), so a design that leads
  with who they are, their hair and their clothes defines them best. Kling names each
  picture; the others take them in order.
- **FLUX 3 video** takes no character pictures, only keyframes: make the first keyframe of
  any shot whose people must look like themselves. 5 to 20 s a shot, no seed.
- **Sound on Seedance:** a `clone` shot sends each speaker's `voice_sample` (2 to 15 s), a
  `dub` shot its window of the recording; with audio, its keyframes are left out. A dub comes
  back re-performed at Seedance's own pace: keep the take's sound rather than the recording.
  The other hosted models make their own sound.

What each video model takes (generated from the models by `python tools/make_refs_md.py`):

<!-- BEGIN PICTURES (generated by tools/make_refs_md.py — do not edit) -->

| Video model | | Runs on | Reference pictures | Keyframes | Told who's who |
|---|---|---|---|---|---|
| `fasth3_fl2va` | FastH3 FL2V | your ComfyUI | none | first and last | — |
| `fasth3_omni` | Omni | your ComfyUI | 8 subjects + the plate | — | `<Subject N>` … `<Picture N>` |
| `h3_hybrid` | H3 Hybrid | your ComfyUI | 8 subjects + the plate | first and last, when the shot asks | `<Subject N>` … `<Picture N>` |
| `h3_singularity` | Singularity | your ComfyUI | 8 subjects + the plate | first and last, when the shot asks | `<Subject N>` … `<Picture N>` |
| `h3_singularity_fl2va` | Singularity FL2V | your ComfyUI | none | first and last | — |
| `hold` | Hold | this machine | none | first | — |
| `ltx2` | LTX-2 | your ComfyUI | none | first and last | — |
| `ltx2_ingredients` | LTX+refs | your ComfyUI | one sheet tiled from the subjects and the plate | — | by their order |
| `ltx2_msr` | LTX+MSR | your ComfyUI | 4 subjects + the plate | — | `Image N`, by their order |
| `minimax_h3_fl2va` | H3 FL2V | your ComfyUI | none | first and last | — |
| `minimax_h3_ref2va` | H3 | your ComfyUI | 8 subjects + the plate | first and last, when the shot asks | `<Subject N>` … `<Picture N>` |
| `pika_h3_flex` | Pika Flex | your ComfyUI | 8 subjects + the plate | first, when the shot asks | `<Subject N>` … `<Picture N>` |
| `pika_h3_flex_fl2va` | Pika Flex FL2VA | your ComfyUI | none | first and last | — |
| `wan22_i2v` | Wan I2V | your ComfyUI | none | first and last | — |
| `wan22_ti2v` | Wan 5B | your ComfyUI | none | first | — |
| `wan22_vace` | Wan+refs | your ComfyUI | one picture made from the subjects' sheets | first and last | by their order |
| `flux_3_video` | FLUX 3 | Comfy Router | none | first and last | — |
| `kling_v3_omni` | Kling | Comfy Router | up to 7: the subjects, then the plate; as links | first and last | names each: `<<<image_N>>>` is … |
| `kling_video_o1` | Kling O1 | Comfy Router | up to 4: the subjects, then the plate; as links | first and last | names each: `<<<image_N>>>` is … |
| `minimax_h3` | MiniMax | Comfy Router | up to 9: the subjects, then the plate; as links | first and last | by their order |
| `runway_gen4_turbo` | Runway | Comfy Router | none | first | — |
| `seedance_2_0` | Seedance | Comfy Router | up to 9: the subjects, then the plate; through the Seedance library (`asset://`) | first and last | defines each first: *Define … in @Image N as …* |
| `seedance_2_0_fast` | Seedance | Comfy Router | up to 9: the subjects, then the plate; through the Seedance library (`asset://`) | first and last | defines each first: *Define … in @Image N as …* |
| `seedance_2_0_mini` | Seedance | Comfy Router | up to 9: the subjects, then the plate; through the Seedance library (`asset://`) | first and last | defines each first: *Define … in @Image N as …* |
| `seedance_2_5` | Seedance | Comfy Router | up to 30: the subjects, then the plate; through the Seedance library (`asset://`) | first and last | defines each first: *Define … in @Image N as …* |
| `veo_3_1` | Veo | Comfy Router | up to 3: the subjects, then the plate; inline | first and last | by their order |
| `veo_3_1_fast` | Veo | Comfy Router | up to 3: the subjects, then the plate; inline | first and last | by their order |
| `veo_3_1_lite` | Veo | Comfy Router | up to 3: the subjects, then the plate; inline | first and last | by their order |
| `wan_2_7_i2v` | Wan | Comfy Router | none | first and last | — |
| `wan_2_7_r2v` | Wan | Comfy Router | up to 5: the subjects, then the plate; as links | first | by their order |
| `wan_3_0` | Wan | Comfy Router | up to 10: the subjects, then the plate; as links | first and last | by their order |
| `wan_3_0_prime` | Wan | Comfy Router | up to 10: the subjects, then the plate; as links | first and last | by their order |

<!-- END PICTURES -->

### Letting the model time a shot: `dur: model`

`dur: model` hands the shot's length to the video model: LTX-2.5 reads the prompt and
predicts how long the shot naturally runs, then renders that. `dur: model 3-8` keeps the
prediction between 3 and 8 seconds (without a range: 1 to 20).

- **The build still needs a length** for the cut and the runtime, so it writes an
  **estimate**: the `dur: auto` length when the shot has dialogue, else 5 seconds, inside
  your range. The take records the real length it came out at, and the editor's timeline
  and Play all use that once it's rendered.
- **Only `ltx2` can predict**, and only once its duration head is installed (the file
  `ltx-2.5-duration-head-bf16.safetensors` in ComfyUI's `models/model_patches`). Until then,
  and on every other target (H3, `ltx2_ingredients`, Wan), the shot renders at the estimate:
  `--check` warns and the take's notes say so.
- Use it for silent action and establishing shots whose length you don't care to pick. A
  dialogue shot is better with `dur: auto` or an `audio:` window, which keep the lines
  their room.
<!-- /skill:ref -->

## Durations land on a grid

Every video model takes only certain frame counts, and a `dur:` between two of them rounds
**up**, so you pay for frames you throw away. The grid is the target's: `17k + 5` frames on
the H3 targets, `8k + 1` on LTX, `4k + 1` on Wan (at 24 fps; best kept to 3 s), whole
seconds in each model's range on a hosted one. The build
snaps each shot to its own target's grid, and the check's runtime line says how many frames
that added (`+16f grid pad`).

Write for H3's grid, the default; the other grids are fine-grained enough that these
lengths land close on them too. At 24fps these are free on H3:

| Frames | Seconds | Use for |
|---|---|---|
| 39 | **1.62** | a single word, a snap |
| 56 | **2.33** | a quick reaction, one short line |
| 73 | **3.04** | the workhorse shot |
| 90 | **3.75** | a beat with a little air |
| 107 | **4.46** | two lines of dialogue |
| 124 | **5.17** | a long beat, a small piece of business |
| 192 | **8.00** | rare: a sustained action run |

Render cost scales as roughly `duration^1.29`, so long shots are *less* efficient per second
than short ones. Cartoon pacing, 2 to 5 seconds, is both better filmmaking and cheaper.

## Dialogue has to fit the shot

Dialogue needs a model with sound: H3 and LTX have it, the Wan models are silent, and a
spoken line on one of those is a warning.

This is the easiest way to wreck an episode, and it does not announce itself: a model that
speaks (H3, LTX) will fit any line into any window by speeding the delivery up. The words
are all there, the lip sync is fine, and the performance is gone. On Wan, which acts the
lines silently, the recording laid in at the edit still needs the room.

A 2.33s shot holds about **seven syllables**. Never guess — the check measures it, in its
pacing table:

```
seriesmith check Shows\ep01
```

Three ways out of a crammed shot, in the order worth trying:

1. **Split it.** A line needing six seconds usually wanted a reaction cut in the middle
   anyway, and the split buys the second angle the scene was missing.
2. **Cut words.** Over-packed shots are usually over-written.
3. **Lengthen it.** `dur: auto` derives the length and snaps it to the grid.

`pace: fast` marks a rush that is deliberate and silences the warning.

## Camera moves use H3's vocabulary

Every target inserts the `camera:` line after the words "The camera", so write the verb
phrase only. Without one, the camera holds still. The vocabulary below is H3's training
vocabulary; the other models read it as plain English.
Compose from **motion + amplitude + speed**; the last two are optional.

**Motion:** zooms in / out · pushes in / pulls out · pans left / right · trucks left / right ·
tilts up / down · pedestals up / down · arcs around · tracks · holds a static shot · shakes
slightly / strongly · takes the subject's POV · rolls clockwise / counterclockwise

**Amplitude:** with small amplitude · with large amplitude
**Speed:** at slow speed · at fast speed

**Say where the move goes.** A move alone tells the model how the camera travels, not what
the frame should hold at the end, and a bare `pulls out` often barely moves. Finish the line
with what it travels toward or reveals, the way H3's own prompt guide writes every move:

```
camera: pushes in with small amplitude at slow speed toward the folded letter in her hands
camera: pulls out with large amplitude at slow speed, revealing the whole square around her
camera: pans right with large amplitude at slow speed from the cafe along the street to the station
camera: tilts down at slow speed from the rooftops to her standing by the bench
camera: trucks left at slow speed along the shop fronts, the street lamp sliding past in the foreground
```

A large move wants `at slow speed`: a large, fast one can flash or smear on the way. A truck
or a pedestal reads by what slides past in the foreground (parallax), so name something
there. For what a character sees, use `size: pov` and say in the action whose eyes they are.

"Arcs around them with large amplitude at fast speed" beats "swoops around dramatically",
because it names a move the model was trained on.

Film terms translate into that vocabulary:

| You mean | Write |
|---|---|
| dolly in / dolly out (back) | `pushes in…` / `pulls out…` |
| slide, crab | `trucks left…` / `trucks right…` |
| pivot, swivel | `pans left…` / `pans right…` |
| whip pan | `pans right with large amplitude at fast speed` |
| crane / jib up or down | `pedestals up…` / `pedestals down…` |
| orbit | `arcs around <name>…` |
| follow, lead | `tracks <name> as she walks…` (in front of or behind, in the action) |
| handheld | `shakes slightly` |
| over the shoulder | not a move: `size: ots`, with both in `who:`, and say whose shoulder in the action ("over Ada's shoulder, Bo faces camera") |
| rack focus | not a move: say it in the action, "the focus shifts from the cup to Ada's face" |

<!-- skill:omit -->
Staging (where people stand, who faces camera, how a scene's angles cut together) is the
director's craft and is best learned from a book like Christopher Kenworthy's *Master
Shots*; this guide covers only how to say the result to the model.
<!-- /skill:omit -->

On a wide full of big architecture (a plant, a street front, a church), prefer holding still,
a pan or a slow push over a track, truck or arc. A camera that moves through the space makes
the model redraw the buildings as it goes, and they build and unbuild themselves on screen.

A static hold (`camera: holds a static shot`) suits a reaction, or any shot where stillness
is the point. On another wide you have just cut to, a slow push gives the space depth, and
costs nothing extra.

## Breaking a scene into shots

A scene with three paragraphs of action is six to ten shots, and deciding where they fall is
the job.

**Cut when** the subject changes, a new beat lands, someone new speaks, time skips, or the
framing must change materially. **Don't cut** when only the distance shifts a little — use a
camera move. A cut should bring new information; a cut to the same thing slightly closer is a
jump cut, and it will render as one (see **Cutting within a location**).

A workable rhythm for a dialogue scene: wide establishing → medium two-shot for the exchange →
close on the reaction that matters → back out. Keep the wide short and empty of anything
that has to read on a face (see **Faces need room**).

**Open every shot on movement.** The model has no memory of the previous cut, so a shot whose
action describes a *position* renders that position and then looks for something to do with
it. Write the state change: "Dex swings his boots onto the desk and settles back", not "Dex
sits with his boots on the desk".

### Faces need room

`size:` is written into the prompt as the shot's framing (`A close-up frames <Subject 1>…`,
`A medium shot frames…`, `A wide shot takes in…`), so it is what the model frames, not a
label. Choose it by what the shot has to show:

| `size:` | Framing | Holds | Use it for |
|---|---|---|---|
| `ecu` | extreme close-up | one detail: the eyes, a hand on the latch | an insert; tension |
| `cu` (`close`) | close-up | the face, chin to hairline | the reaction or line that matters |
| `mcu` | medium close-up | chest up | **most dialogue**: face and a little body language |
| `ms` (`medium`) | medium shot | waist up | two-shots, business at a counter |
| `cowboy` | cowboy shot | mid-thigh up | standing confrontations, a hand at the hip |
| `mws` | medium-wide shot | knees up | walking and talking, a figure with their surroundings |
| `fs` (`full`) | full shot | head to toe | a whole-body action: a trip, a dance step, a fall |
| `ws` (`wide`) | wide shot | the subject in the room | geography, entrances |
| `ews` | extreme wide shot | the subject small in a big setting | scale, isolation, establishing a place |
| `pov` | POV shot | what a character sees, through their eyes | discovery, a threat approaching, reaching for something |
| `ots` (`over-the-shoulder`) | over-the-shoulder shot | past one person's shoulder onto the other | dialogue coverage, a confrontation; put both in `who:` |
| `low` (`low-angle`) | low-angle shot | the subject seen from below | power, menace, a hero moment |
| `high` (`high-angle`) | high-angle shot | the subject seen from above | weakness, isolation, a fall seen from the top |

The last four are angles, framings H3's guide names beside the sizes: they say where the
camera looks from rather than how much it holds, act like a medium for the plate and the
sheet, and are never counted as a jump cut against another size. Say the distance in the
action when it matters ("a low-angle close-up of his face", "a high-angle wide of the square").

The full names work too (`size: medium close-up`), and so do `ls` (long shot) and `els`. The
in-between sizes put what the frame holds into the prompt ("from the chest up"), so a model
that doesn't know the term still frames it. For the plate and the sheet, `ecu`/`mcu` act like
a close-up, `cowboy`/`mws` like a medium, and `fs`/`ews` like a wide.

**A face needs pixels to have a face.** H3 draws in cells of 16×16 pixels. On a wide of a
standing person, the face is a few cells across, too few for eyes and a mouth: it comes out
soft and smeared, and an upscale sharpens the smear rather than finding the face. At 960×544
it is worse than at 1344×768. Measured on a 1344-wide full-body walk, the face was 50 pixels
tall: three cells.

- **Dialogue, reactions, and anything the audience must read on a face: `mcu`, `cu`, or
  `ms`.** A medium close-up gives the face a few hundred pixels at 960×544; a close-up fills
  the frame with it.
- **Wides (`fs`, `ws`, `ews`) carry geography, entrances, crowds and big physical action**,
  where nobody's expression has to read: a figure crossing a room, a back to camera, two
  people seen from across a lot. Don't hold a wide on a face and expect the face to be there.
- **Cut in for the face.** A fall, a collision or an entrance plays as `fs` for the action →
  `cu` on the face that reacts → `mws` or `ms` for the result, not one wide shot that holds the
  face at a distance.

The prompt also scales the location to the framing: a wide describes the whole place around
the subjects, a medium the part behind them, a medium close-up a magnified, softly focused
slice of it, and a close-up or an extreme close-up (`cu`, `ecu`) a tightly cropped portion of
the plate, completely blurred into soft bokeh. On H3 Ref2VA that last is named by its picture
alone, without the location's description, so the model isn't asked to draw the room. That is
why a close-up on H3 has the room behind the face, blurred, and not a studio backdrop. A
close-up still leaves the room's layout to the shots around it, so stage the space on a
medium first. (When a sharp plate still shows through behind a close-up, it can be given a
blurred plate of its own.)

<!-- skill:ref people -->
**When the room still shows behind a close-up.** The blur is words, and the model follows the
plate's picture more than the prompt: a sharp plate still comes through, windows and candles
and all. For a close-up that must have nothing behind the face but soft bokeh, make its
background yourself:

1. Find where the subject's head sits in the plate (behind Cindy, the open doorway; behind
   Charming, the fireplace wall).
2. Crop a patch of the plate there, in the frame's shape: about an eighth of the plate's
   width for an `ecu`, a fifth for a `cu`.
3. Scale it up to the render size and blur it heavily, until nothing in it has an edge.
4. Give it a location of its own, an angle of the place (`of:`), with a description that names
   nothing in it, and name it with `plate:` on the shot:

```json
"hall_bokeh_cindy": {"of": "hall",
                     "description": "a magnified, completely out-of-focus crop of the background behind the subject: a soft wash of grey daylight framed by dark shadow, nothing recognizable",
                     "plate": "../refs/_bg/hall_bokeh_cindy.png"}
```

Don't name the room's things in that description (the fireplace, the door), even out of
focus: on H3 the words were drawn as a sharp room over the blurred picture. A plate that is
only a blurred patch can't show where someone stands in a two-shot, so keep it to singles.
<!-- /skill:ref -->

**Say how tight an extreme close-up is, in its action.** The framing's name alone gives a
close-up of the whole face; the action says what fills the frame: "an extreme close-up of
Cindy's face from her eyebrows to her lips", "an extreme close-up of Cindy's hand, the diamond
ring on her finger". Keep the subject's picture an ordinary face or full-length one: a
picture cropped to the eyes was read as part of someone to be placed in a room, and the model
drew the room and moved her into it.

### Cutting within a location

Every shot is generated on its own, so a shot never continues the one before it: it poses
everyone from scratch. Cut between two shots that look alike and the eye reads it as a
glitch, with people jerking into new positions or appearing out of nowhere. That's a jump
cut. Two consecutive shots with **the same people on the same plate** need one of these
between them:

1. **A new angle.** Give the second shot another `plate:` of the place. A real change of
   camera position (film's 30-degree rule) makes the new pose read as a new view. This is
   the cheapest fix and why a location wants several angles.
2. **A size two or more steps away**, along `ecu` `cu` `mcu` `ms` `cowboy` `mws` `fs` `ws`
   `ews`: `mws` → `mcu`, `ms` → `cu`, `ws` → `ms`. One step (`ms` → `mcu`, `fs` → `ws`) reads
   as the camera twitching.
3. **A cutaway**, then back: the other character's reaction, an `ecu` insert of hands or a
   prop, what she's looking at. Under a second is enough (H3's shortest take is 0.92 s), and
   after it the return can be in any pose.
4. **A cut on action.** Open the second shot mid-movement ("already turning to the door"),
   not at rest: movement across the cut hides the change of pose. It helps the other three;
   on its own it seldom saves a cut.
5. **Continue the picture**, only when the second shot really is the same moment carrying
   on: a `continuous:` line opens it on the previous shot's last frame, or carries its
   motion and sound across (see **Continuous shots** before writing one).

`continuous: multishot` is no fix for a jump cut: the model draws the cut the script asks
for, so two near-identical shots in one generation still cut as one.

`seriesmith check` warns about consecutive shots that do none of the first two and don't continue:
the same people, the same plate, sizes less than two steps apart, the second not
continuing the first (`continuous:`). It can't see a cutaway or a cut on
action in the action text, so treat it as a question to answer, not an error.

<!-- skill:ref continuity -->
**Nobody pops in or out.** On the same plate at sizes less than two steps apart, someone who
wasn't in the shot before has to come into frame in the action ("walks in from the left",
"steps up behind her"), and someone who leaves has to go out of frame in the shot before
("hurries out of frame", "slides away out of frame"). An empty room and then the same view with
someone standing in it is a jump cut, and so is a shot of two people followed by one of them
alone. `seriesmith check` warns about both. The surest fix is to continue the shot
(`continuous: latent`): it opens on the last frames of the one before, so whoever comes in has
to walk in rather than be placed half in frame. An insert between them works too: an extreme
close-up, or a close shot of a prop with nobody in it, is what the next shot looks at, not the
same view.
<!-- /skill:ref -->

Worked through: Ada at the counter, then closer for her line. As written, a jump cut:

```
## sh020
who: ada
size: ms

## sh030
who: ada
size: mcu
```

With Bo's reaction between them, and the return two steps tighter:

```
## sh020
who: ada
size: ms

## sh025
who: bo
size: mcu

## sh030
who: ada
size: cu
```

### Every shot starts from an empty plate

Plates are drawn empty, and the model sees one shot at a time. Whatever the scene established
three cuts ago — who is in the car, the diners at the other tables, that Harold sat down — is
gone unless this shot says it again.

- **Everyone physically in frame is in `who:`**, even mostly unseen: the driver of a two-shot
  in a car is both people, the passenger's shoulder included. Leave one out and the plate's empty
  seat is all H3 gets, so they vanish for a shot and come back on the next. The same goes for
  anyone the action touches or looks at in frame: "Harold reaches for Cora's elbow" with no
  Cora in `who:` gets an invented stranger.
- **A populated room is populated in every shot of it**, closes included: nothing carries
  over from the previous shot, and without its people the room is empty on the cut. A shot's
  `extras:` says who else is there ("diners at the far tables, blurred behind him"), drawn
  afresh each time. So **anyone who comes back and is seen** (the clerk behind the register,
  the nurse at the desk, two paramedics, the workers at the next table) is a character, or
  for several a group subject, cast in each shot: `seriesmith check` warns when two shots at
  one place name the same people in `extras:` (see **A group: the same extras every shot**).
- **Say the posture.** A plate of a kitchen table is an empty table, and the sheet shows the
  character standing. Open on the posture plus the movement: "Seated at the kitchen table,
  Harold turns his head slowly…", not "Harold turns his head slowly…".
- **Give every moving object a hand.** "The briefcase opens" opens by itself; "Mills lifts the
  lid of the briefcase" puts Mills in `who:` and in frame.
- **Settle carried props.** If a character's `design` has a bag on the arm and the shot seats
  them, set the bag down in the action ("her handbag set beside the ledger"), or H3 draws a
  second, standing copy of them to carry it.
- **The plate is where the camera stands.** The model keeps the plate's point of view and
  puts the people into it; it doesn't move the camera. A shot that faces someone needs a
  plate seen from the camera's side of them. A plate looking forward out through a truck's
  windshield sees the road, not the driver's face. In one H3 test, a shot asking for the
  driver's face on that plate failed on eight takes of ten, whatever the prompt said. Pick
  the angle whose camera is where this shot's is, or author one (**A location is one angle,
  not one place**). The same holds for things: a plate shot from the visitors' side sees the
  back of the monitor; if the screen matters, have someone turn it.
- **One or two physical steps per shot.** Crossing a lot, climbing steps and knocking is three
  shots, not one 4-second shot; crammed motion smears into interlace-like lines. Start the shot
  where its plate is.
- **Pick people up where the last shot left them.** If sh160 parks the truck by the building,
  sh170 doesn't walk him across the lot. Name the spot in the first shot ("parks at the far
  end of the lot") so the next one can start from it.
- **The crowd is already there.** On an empty plate, people written as arriving materialise
  in the middle of the shot. Write them as present from the first frame: "the line already
  running, a worker at every station".

<!-- skill:ref people -->
### Vehicles in motion

A moving vehicle with a loose description wanders: it swerves toward the people in frame,
speeds up when it should stop, and smears.

- **Give it one clean path**: direction across frame, lane and speed. "The pickup rolls slowly
  left to right in the near lane, never leaving the road."
- **Arriving and getting out are separate shots.** One shot drives in; the next opens with the
  door already opening.
- **Parking is its own beat**, and the shot starts with the vehicle already slowing. Say where
  it stops, so the next shot can pick up from there.
- **Inside, a cab is a location with angles.** Its plate decides which way everyone faces, so
  give it one per kind of shot: the driver from the passenger seat (his window and the
  ridges sliding past behind him), the windshield from outside on the hood (both front seats
  facing camera), the back seat looking forward (both heads, the road ahead). The view
  forward out of the windshield is for a POV or a shot from behind, never a face.
<!-- /skill:ref -->

## Shot IDs

Shot IDs go `sh010, sh020, sh030`, leaving gaps so you can insert `sh015` later. Renumbering
changes seeds and invalidates renders. An ID is unique across the whole episode, not just its
sequence: continue the numbering (`sh110` in the next sequence, or keep counting) rather than
restarting at `sh010`.

**A shot's ID is its identity**, beyond its seed: its takes, its overrides and everything the
cut says about it (the pick, trims, lock, audio source, and whether it's left out of the cut)
are kept by ID. So when revising a script:

- **the same shot, rewritten:** keep its ID. Its takes are flagged stale where the prompt
  changed, and the cut's decisions about it still apply;
- **a different shot:** give it a new ID, and never reuse an ID you removed; the old one's
  takes and cut decisions (a pick, trims, "left out") would land on the new shot;
- **a shot added between two others:** an in-between ID (`sh065` between `sh060` and `sh070`),
  so every other shot keeps its ID;
- **a shot removed:** just delete it; its takes stay on disk, and its cut entry is skipped.
  To try the cut without a shot, leave it out of the cut in the editor instead of deleting it.

## Reference slots (H3 Ref2VA)

This section is about the default target, `minimax_h3_ref2va`. The other targets take no
slots (their limits are under **Rendering a shot on …**), but one habit holds everywhere:
a shot about more than three things is usually two shots.

Every shot hands H3 its subjects and the plate. Slots 1–3 are the first three subjects —
characters first, then props and vehicles, in the order `who:` and `with:` list them. **Slot 4
is always the location plate**, and subjects four to eight take slots 5–9.

That caps you at **eight subjects on screen**, and a ninth is an error, not a silent drop. Each
picture costs render time, and the model tells people apart less well as the count grows. When
a scene is too full, stage someone out of frame, split the shot, or describe the
extra in the action text without referencing it. Crowds cost nothing that way — they just
won't look the same from shot to shot, unless they are a group (one slot for all of them;
see **A group: the same extras every shot**).

A `(V.O.)` or `(O.S.)` speaker costs no slot, is never drawn, and needs no sheet — only a
`voice` in the series config. A shot may have no `who:` at all: an establishing plate with narration
over it.

### Crowds and extras

On H3 Ref2VA a shot's prompt states that exactly one character appears in it per referenced
character, which is what stops H3 drawing the same face twice. The moment the action puts
someone else in frame — a dance partner, a mob, a crowd at a door — that sentence contradicts
the action, and H3 resolves the contradiction by **duplicating the referenced character**,
often with interlace-looking smearing where the copies overlap.

`extras:` names those people, so the prompt keeps identity locked for the subject and allows
everyone else:

```
## sh090
who: eleanor_30
extras: one masked man in black tails, his back mostly to camera, and far-off dancers blurred into bokeh
Eleanor circles a masked man in black tails, one hand in his, laughing as she turns around him.
camera: arcs around Eleanor with small amplitude at slow speed
```

<!-- skill:ref people -->
### A group: the same extras every shot

`extras:` people are invented fresh every shot, so they change sex, size and colour from
cut to cut. When the same people recur in two shots or more — the clerk behind the register,
the ladies watching from the edge of the ballroom, a family at the next table — take them out of
`extras:` and give them a picture. One person is an ordinary character with a sheet (`name` can
be "the night clerk"). Several are one **group** subject: a character with `members`, whose
picture holds all of them. `seriesmith check` warns when two shots' `extras:` name the same
people (however alike the words: the same words twice mean the same people, and the model
still draws new ones), and says which to make. That goes for a crowd too: the lunch table's
three workers, the day-shift nurses round the station. Make the ones the camera sees clearly a
group subject, and leave only far-off, blurred people in `extras:`.

```json
"ladies": {
  "kind": "character",
  "name": "the ladies",
  "members": 4,
  "design": "four young women in Regency ball gowns: one in pale blue with dark curls, one in rose with a feathered headband, one in white with red hair, one in green silk with long gloves",
  "sheet": "../refs/ladies/ladies.png"
}
```

Cast it like anyone else (`who:` or `with:`), in every shot they're in, and drop them from those
shots' `extras:`. It takes one slot however many people it holds (H3 has eight besides the
plate): two named characters and a group of four is three subjects, six people who stay the
same. The prompt defines it as a picture of N
different people and counts its members in the shot's headcount ("Exactly six characters
appear in this shot: <Subject 1>, <Subject 2> and the four members of <Subject 3>"), which
is what keeps H3 from drawing the same woman twice. Put where they are in the action text
("the ladies watch from the far wall, soft in the background").

- **The picture is one whole image** of all of them (`sheet_panels: 1` is implied; a group is
  never a four-panel sheet). Generated, it is a row of everyone head to feet, apart and facing
  the viewer, at the plate's size. A picture you supply works the same way; keep every face
  and outfit visible, since a person half-hidden in the reference is one the model invents.
- **Describe each member** in `design`, with differences in age, build, hair and colour. A group
  of four identical gowns is read as one person four times.
- **A group that isn't people** says what its members are: `"members_are": "horses"` (a team of
  horses, a flock of geese). Every prompt calls them that instead of "people"; left out, a
  pair of carriage horses is drawn with a driver beside them. A group of animals also takes
  `"animal": true`.
- **An animal, alone or a group, is a character with `"animal": true`** (a horse, a lion cub,
  a goat): it has a sheet, a slot and a voice like anyone, but its prompts never count it
  among the people in frame or keep a face and clothes for it, only its coat, markings and
  build. Counted as a person, a knight's warhorse had H3 add two more men to the shot. Cast a
  rider's horse in `who:` with them, or the model invents one.
- It works on every target. H3 Ref2VA defines it in the headcount. LTX-2, Wan and H3 from
  keyframes call it "N different people, each appearing once" in their prose, and their
  reference sheets carry its picture whole, never cut to one panel.
- A group can speak (`voice` is one voice for all of them: a murmur, children giggling).
- Twelve is the limit. A crowd bigger than that belongs in `extras:`.

Two habits go with it. **Keep people out of the plate**: a location described as "full of
masked dancers" is rebuilt as figures that compete with the subject and feed the duplication
— describe the empty space and let the far background fall off into bokeh. And **name the
subject in the camera move**: "arcs around them" leaves the model to decide who "them" is.

**Extras in the lead's wardrobe take the lead's face.** The prompt already tells H3 the extras are
strangers, each with their own face, build and clothes, but twenty white smocks and hard hats around a man in a white
smock and hard hat still turn into twenty of him. When the extras share the lead's uniform,
vary them in `extras:`: men and women, different ages and builds, hairnets instead of hard
hats, faces turned away or soft in the background.

Add a prop to `with:` only when its exact design matters and recurs. A generic mug is better
described in the action text, because every referenced prop spends a slot.
<!-- /skill:ref -->

## Sequences

A sequence is one location, continuously. A new place — or the same place at a different time
of day — starts a new `#` sequence. Intercutting is just alternating sequences: `# sq03
kitchen`, `# sq04 phone_room`, `# sq05 kitchen`.

Keep a sequence intact and vary the shots with `plate:` rather than splitting a scene into
one-shot sequences, which re-seeds every shot in it.

## What goes on which line

These map to different fields in the generated prompt, and mixing them dilutes all three.

- **action** — what is visibly happening, present tense, concrete and physical. Not
  motivation, not backstory, not what a character feels.
- **camera** — the move only.
- **sound** — ambience and physical action sounds: footsteps, fabric, doors, wind, impacts.
  Not dialogue, not score.
- **music** — audience-only score. Omit it on most shots; scoring is usually a conform
  decision.

## Finish by validating

```
seriesmith check Shows\ep01     # counts, runtime, references, warnings, then dialogue pacing per shot
```

(It runs `seriesmith build series.json ep01.md --check` and then `--pace`; those take the two
files by name where there is no episode folder.) The check compiles every shot for the
target it renders on, so it also reports each target's limits.

Errors name the line and quote it. Common ones: a name in `who:` that is not in the series config; a
location that isn't in the series config, or one with no `description`; an ALL-CAPS `NAME:` line for someone who cannot speak (usually a typo,
which would otherwise become action prose); more than eight subjects on H3 Ref2VA; a shot
with neither `dur:` nor `audio:`; `dur: auto` on a shot with no dialogue; a `dur: model`
range that isn't `min-max` seconds with min below max; a `target:` or `profile:` name that
doesn't exist; a `first:` / `last:` that isn't a method or an image path; a `continuous:`
the shot's own target can't render (`latent` on a model that isn't H3 Ref2VA or one of its
family, `first` on a target that reads no first frame). Warnings cover
crammed dialogue and what a target can't do (a dialogue shot on Wan,
a `clone` shot on `ltx2_ingredients`).

A script that does not compile is not a draft, it is a bug. Fix and re-run until it is clean.
