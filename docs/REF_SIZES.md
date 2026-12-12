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
- A sheet is stitched at its tallest view's height, at least 1024, at most 2048 (H3 reads no
  more). `kreagen --panel-height` still forces one.
- An imported picture was and is kept at its own size; a crop is as large as its master.
- The Generate bar lists 2K sizes and takes a typed one.

## Checklist

- [x] The series config's sizes, the sheet, the form, the bar, tests
- [x] A real character made at 2048 and stitched, on local ComfyUI (8192x2048)
- [ ] What larger references cost an H3 final in time
- [x] `refs.tour_size`, the graph, the form, a test
- [x] `refs.tour_steps`: the full model, a test
- [ ] A tour at 2688x1536, 20 steps, live: its time, and its holds as angles
