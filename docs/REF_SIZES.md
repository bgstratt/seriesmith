# Reference picture sizes

Design record and checklist: reference pictures made, and imported, larger than 1024.

## Why

Krea 2 makes noticeably more detailed characters, animals and places at 2048x2048 and
2688x1536 than at 1024x1024 and 1344x768 (same seeds, local; about 29 s a picture against
6 s). H3's final pass reads a reference up to 2048 on its short side.

A ref could already be made at a size of its own (the Generate bar, for one run; the ref's
settings, saved). Three things were missing: a size for the whole show, the larger sizes in the
bar's list, and the sheet: the four views were always stitched 1024 tall, so a character's
larger views (made, imported, or a model's own, as Hidream O1's) lost it there.

## What it does

- `refs.view_size`, `plate_size`, `group_size`, `object_size` in the series config
  (`targets.refs_size`), in the editor's Series settings, Models. Order: the run's, the ref's
  own, the series config's, the image model's. Left out, nothing changes.
- `view_size` is a budget, not each view's size (2026-12-18): each view has about as many
  pixels, in its own shape (docs/CHARACTER_VIEWS.md: full length 9:16, waist up 3:4, face
  square).
- A group doesn't follow `plate_size`: at 2688x1536 Krea 2 drew six people for four.
- `refs.tour_size`: a tour (`seriesmith/tour.py`) renders at exactly that size, its frame
  scaled and centre-cropped to it (rounded down onto H3's 16-pixel cells), so a hold taken as
  an angle is as large as the plates; the tour's sidecar records `size`. Left out, the
  workflow's own: the frame scaled to a megapixel.
- `refs.tour_steps` (1 to 50): a tour's steps. 8, or left out, is the turbo LoRA the workflow
  carries (the 8-step FL2V v1.0, as the FL2VA target's final; it was the 4-step v0.1 until
  2026-12-11); any other count renders the full model, as the FL2VA target's `base` preset (no
  LoRA, res_multistep, no CFG). The sidecar records `steps`. For Percival: 20, since H3's
  native-2K renders were softer on turbo.
- A tour hold upscaled (`tour.plan_hold_upscale`, 2026-12-13). A whole tour at 2688x1536 and
  20 steps doesn't fit a 32 GB card: 10 s at that size was still running after nine hours, and
  6 s hadn't finished in 30 minutes, where 1344x768 takes about 2.4 minutes. So a tour renders
  at 1344x768 and only the hold chosen goes to 2688x1536: the one picture as a 22-frame still
  clip, through H3's 2x latent upscaler, then the last 2 of 20 steps.
- A sheet is stitched at its tallest view's height, at least 1024, at most 2048 (H3 reads no
  more). `kreagen --panel-height` still forces one.
- An imported picture was and is kept at its own size; a crop is as large as its master.
- The Generate bar lists 2K sizes and takes a typed one.
- `ref_image_size` as a number (2026-12-14): the short side, in pixels, of the subjects'
  pictures as a render sends them (`shotplan.fit_short`, the shot loader and Comfy Cloud's
  path). `match` at 2560x1440 still sends a 2048 panel at about 1920; at 1024 a picture costs
  far less memory, and the test shots showed no visible loss. The
  sheets on disk keep their size, so nothing is lost and a re-picked sheet needs no second
  copy. The plate isn't touched.

## Checklist

- [x] `ref_image_size` as a number: the preset, the compile, the loader, Cloud, tests
- [ ] A take rendered with it on local ComfyUI
- [x] The series config's sizes, the sheet, the form, the bar, tests
- [x] A real character made at 2048 and stitched, on local ComfyUI (8192x2048)
- [ ] What larger references cost an H3 final in time
- [x] `refs.tour_size`, the graph, the form, a test
- [x] `refs.tour_steps`: the full model, a test
- [x] A tour at 2688x1536, 20 steps, live: doesn't fit (above); 1344x768 for tours
- [x] A hold upscaled 2x on H3: the job, the route, the button, tests
- [x] A hold's upscale compared live, at 2688x1536 on the same daylight hold: H3 from step 18
      kept the place and gave natural stone, leaves and hay (29 s; it can add a small stone
      or flower); from step 16 it redrew more; held to its own first frame it gained almost
      nothing; SeedVR2 (13 s) etched the leaves; 4x-UltraSharp (7 s) left hard edges. The
      shipped graph, run straight on ComfyUI, on a daylight and a firelit hold: 26 s, 29 s
- [x] The route live, through the queue (28 s, 22 s), and an upscaled hold copied into an
      angle and picked as its plate
- [ ] The button itself, clicked in the page
