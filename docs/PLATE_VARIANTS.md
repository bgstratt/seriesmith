# Plate variants: a closer part of a plate for medium and close shots

Status (2026-11-12): **built**; the Refs tab's view of a crop still to check. This file is the
design record and the checklist.

## Why

A video model given a plate takes it as what the place *is*, not as what the camera sees: H3
Ref2VA encodes a plate as it encodes a character, an identity to keep, and draws a new picture.
Asked for a medium shot in front of a wide establishing plate, it either keeps the plate's
framing (the whole room, the person small in it) or, told less about the room so it frames
closer, invents what fills the closer view, and on some seeds pulls that from a character's
sheet. Porchlights ep02 sh1115, four seeds by four prompts (docs/KEYFRAME_FRAMING.md):

| Prompt | Framed as a medium | Problems |
|---|---|---|
| the full description | 0 of 4 | none |
| the plate alone in the shot line | 3 of 4 | an artifact, a changed place |
| the place's first clause | 3 of 4 | an artifact |
| a centre crop of the plate, and the first clause | **4 of 4** | none (one seed went to the corridor beside it) |

Given a picture that already is the closer view, the model has nothing to invent. It's the same
lesson Ballroom taught for reverse angles: a speaker facing the other way needs a plate of that
view (an angle), not words asking for it.

## What it is

A **crop** is a location of its own, beside its master, as an angle or a relit plate is:

```json
"vending_alcove_drinks": {
  "of": "vending_alcove_night",
  "crop": "left",
  "description": "the drinks machine and the water fountain of the vending alcove"
}
```

- `of`: the location it is a part of (a master, an angle or a relit plate: anything with a plate).
- `crop`: which part: `center`, `left`, `right`, `top`, `bottom`, `top-left`, `top-right`,
  `bottom-left`, `bottom-right`.
- `zoom` (optional): how much closer, 1.2 to 3; 1.6 when left out (about the middle 60% of the
  plate, what sh1115 was tested at).
- `description` (optional): what that part shows; the master's when left out.
- `plate` (optional): its picture. Left out, it's `refs/_bg/<id>.png`.

The **writer decides** (a person, or the script-writing skill): when a run of medium or close
shots plays in one part of a wide plate, that part becomes a crop, and those shots name it with
`plate:`. Nothing is cropped behind the writer's back; a wide shot keeps the whole plate.

## Its picture

- **Made by seriesmith**, when the crop's picture isn't there: the master's plate cut to that part
  and enlarged to the plate's size (Pillow, no model), before a render or a keyframe needs it,
  and from the Refs tab. A record beside it (`<id>.crop.json`: the master's sha1, the crop, the
  zoom) says what it was made from: when the master's plate changes, or the crop or zoom does,
  it's made again.
- **Or yours**: a picture that isn't the one seriesmith made (its sha1 isn't the record's) is
  kept and never replaced. Made by hand, or as an edit of the master in the Refs tab (an angle's
  generate, told which part).
- **Upscaled**, queued from the crop as any variant's picture is (its **Upscale** in the Refs
  tab, `POST /seriesmith/refs/upscale-crop`): the crop's part of the master's plate, cut and not
  enlarged, through Kandinsky ImageSR 2.0 on this machine's ComfyUI, at the
  plate's size, at creativity 0 unless its row (or the request's `creativity`) says more, up to 8
  (Features, Upscaling: 7.9 GB and FLUX.1's VAE; ComfyUI newer than 0.49.0); or through Steppe
  2x or 4x, picked in the same list (`model`, below). Without
  it the crop stays stretched and the job says what to install; an upscale model runs only when
  the request names it (`model`). The record says which model
  (`upscaled`) and its `creativity`. The master is never touched. When the master's plate changes the crop is
  stretched again at once (a render never uses a crop of the old picture), and can be upscaled
  again; a result that comes back after the crop changed, or after its picture became yours,
  isn't kept. Live (2026-11-12, ep02 `vending_alcove_drinks`, 4x-UltraSharp): 2.7 s, the bottle
  labels, shelf edges and poster text sharp where the stretch smeared them; a touch brighter
  and cooler than the stretch. Compared 2026-12-20 (The First Oath `camelot_hall_tables_cu`,
  2.2x of the Camelot hall, all four from the same part to 2688x1536): 4x-UltraSharp the
  crispest but it drew hairline scratches and cracks into the carving that the stretch hasn't,
  dark speckle in the recesses and hard edges; RealESRGAN x4 clean, the carving's shapes kept,
  a little smooth on flat stone and glass; x2 the same, a touch softer. The user's pick: x4
  (a plate is what H3 copies, so what an upscaler invents can be drawn into the place), the
  first choice for a day. Times in ComfyUI, the model loaded each time: x4 3.0 s, x2 1.8 s,
  UltraSharp 3.9 s. Crops upscaled before keep their pictures until upscaled again.
  **Kandinsky ImageSR 2.0** (2026-12-21, the same hall and three Percival plates: a goat pen at
  night and in dawn mist, a cottage wall): at creativity 0 it kept the carving, the glass, the
  dark detail and the mist on all four, in about 4 s; at 2 and 4 it drew a crosshatch on plain
  glass. RealESRGAN x4 crushed the shadows and smeared the mist. Rendered on H3 (sh2230, one
  seed, 2560x1440), the detail came through: leaves, bark and grass sharpest on Kandinsky's
  crop, smeared and greyed on RealESRGAN's, below the plain stretch. The person was drawn
  smaller and entered later on both upscaled crops than on the stretch; one seed, so not known
  to be the crop's doing.
  Creativity became a choice the same day. On a 1344x768 clay bedroom (The Green Stuff, 2.2x) 4
  and 8 drew crisper wood grain and canvas weave than 0, and 8 redrew the light switch's markings.
  **Steppe 2.0** (TensorForger's ComfyUI-Steppe, AyVAE-2D upscalers, MIT) became the other choice
  the same day, by its file's name in `model`: Steppe 2x is the base model once (hff 0.78,
  guidance 1.1), Steppe 4x the one-step model twice (0.88/1.2, then 0.73/1.1) and shrunk, both
  with the High decoder, as the pack's example workflows set them. AyVAE-2D works in sides of 8:
  the part is padded with its edge pixels, the padding cut off after. Compared on the same four
  crops at 2688x1536: 4–10 s each; closer to the stretch's colour and cleaner on plain glass than
  Kandinsky at 0 (whose glass took faint speckle), softer or grainier on hay, grass and wicker;
  the user called 2x and 4x "pretty solid", Kandinsky the sharpest. Its loaders list their models
  whether downloaded or not, and fetch a missing one (and on loading, its config) from Hugging
  Face: the Features window downloads them first. Steppe-H3-Video as a take's upscale (one
  What's Your 20? take, against H3's own latent upscale): faster (16–20 s against 40 s), but it
  redrew earrings, a ring, pearls and teeth; not added.
- A crop of a crop isn't one: `of` names a location with a plate of its own that isn't a crop.

## Checklist

- [x] The series config: `crop` and `zoom` on a location with `of`, checked; its description
      and plate filled in from the master (`core/series_config.py`: `CROPS`, `crop_box`).
- [x] The picture: made when missing or out of date, kept when it's yours (`plates.py`), at the
      end of a build (`seriesmith build` prints each one), before a render (the command and
      `POST /seriesmith/render`) and before any ref generation (`refs.queue_generate`: a
      keyframe's plate).
- [x] Generate in the Refs tab: an edit of the master told which part, how much closer
      (`refs.built_prompt`).
- [x] The Refs tab: a crop shows as a location with its picture (the user, 2026-11-13).
- [x] AUTHORING.md (and so the skill): **Medium and close shots get a crop of the plate**.
- [x] Live (2026-11-12, Porchlights ep02 on a scratch copy, H3 Hybrid): sh1115 (MS) on
      `alcove_drinks` (left, 1.6): waist up between the drinks machine and the fountain, clean,
      at its stable seed and at the seed that grew a jacket on the machine with the plate-only
      prompt and black shapes with the first clause. sh1110 (MWS) on a looser crop (left, 1.3):
      knees up, bending to the tray, seen from the side with a corridor door behind; clean.
      The cut between them is no longer a jump.
- [ ] Live: a Ballroom close-up on a crop of an angle.
- [x] The work order lists a needed crop's master (`build.with_crop_masters`): a shot on a crop
      needs the master's plate even when no shot names the master, which is listed with the
      crop's shots as the ones it blocks (2026-12-18: What's Your 20? ep01 sh030's crop was listed
      missing and its master, an angle no shot named, nowhere, so `seriesmith refs` never made it).
- [x] A plate's size hint is the series' final render size (`build.with_render_size`), not the
      landscape 1344x768 the H3 targets' `size_hints` say (2026-12-18: a vertical show's).
- [x] Upscale a crop, queued from it (`plates.py`: `crop_of`, `stage_part`, `pick`, `job_graph`,
      `collect_upscale`; `Runner.enqueue_crop_upscale`; the Refs tab's **Upscale**).
- [x] Live: a render on an upscaled crop beside one on the stretched crop (2026-12-21, above).
- [ ] A close crop made soft on purpose (`soft: true`), if close-up renders ask for it.
- [x] Medium and close shots left on a wide plate: `seriesmith check` warns per location
      (`build.uncropped`), the Refs tab badges the place **uncropped N**; a location says its
      plate is already close with `framing: medium | close` (`core/series_config.FRAMINGS`).
