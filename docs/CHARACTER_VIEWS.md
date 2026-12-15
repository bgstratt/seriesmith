# Character views

Design record and checklist: a character's reference as separate pictures (full length,
medium, close-up, back), chosen by the shot's framing, in place of the four-panel strip.

## Why

A character's sheet is four square views stitched into a strip, and a render cuts one panel
back out of it: the close-up for a close shot with one subject in it, the full-length body for
everything else. Two things go wrong (found 2026-12-15, on native 2560x1440 finals):

- **The face is missing where it shows.** Every medium shot, and every close shot with a second
  subject (an animal counts), gets the full-length panel, where the head is about an eighth of
  the picture's height. H3 makes the face up, and makes it younger. A sixteen-year-old read as
  about thirteen in a medium shot; on the same seed and prompt with the body and face panels
  he read as sixteen or seventeen.
- **Most of a full-length panel is empty.** The figure is about a third of a square panel's
  width. `ref_image_size` limits the short side, so the empty wall is what brings the figure
  down: at 1024 the panel goes as 1024x1024 and the figure is about 950 pixels tall. Trimmed to
  the figure, the same picture goes as about 650x2048: twice the height for about a quarter
  more pixels (a cloak, being wider, costs about three quarters more).

The strip has no use of its own in a render: one panel of it is sent, since a picture with
several figures in it gets drawn as several people.

## What it does

A character has up to four pictures, each a file of its own:

| View | Holds | Sent for |
|---|---|---|
| `full` | head to feet, trimmed at the sides | `fs`, `ws`, `ews`, `low`, `high`, `pov` |
| `medium` | the waist up | `ms`, `mws`, `cowboy`, `ots` |
| `close` | head and shoulders | `mcu`, `cu`, `ecu` |
| `back` | head to feet from behind, trimmed | only when the shot asks |

- The framing decides, however many subjects the shot has. Each subject sends one picture.
- A shot can name the view itself, per character: a person seen from behind, or a wide that
  pushes in to a face.
- A view that isn't there falls back to the nearest that is: `medium` to `close`, `close` to
  `medium`, then `full`. `back` falls back to `full`, with a warning.
- The prompt says what the picture sent shows (a waist-up view, a view from behind).
- The side view is no longer made: no render sent it.
- Trimming the empty sides is undecided (the test below): the code sends a view's file as it is.
- A character with only a strip renders as before, a panel cut from it, so a show made before
  this keeps working. Converting a show cuts and trims its strips into `full`, `close` and
  `back`; `medium` is made from `full` and `close` on an edit model.
- Targets that take a strip today (the LTX ones, some hosted models) are given views one at a
  time, as their own change each; until then the strip is still composed for them.

## Tests

ep02 sh4870 and sh2780 of The First Oath, on the seeds of the takes they are compared with.

| Shot | Sent | Result |
|---|---|---|
| sh4870, medium, alone | the full-length panel | about thirteen; face unlike the sheet |
| sh4870 | the full-length and face panels | sixteen or seventeen; the sheet's face |
| sh4870 | a waist-up picture, trimmed | about sixteen; the framing stays a medium. A red cloth over the breastplate, also there with the strip on other seeds: not the view's doing |
| sh0080, close, with a donkey | the full-length panels | about thirteen |
| sh0080 | the face panels | about fifteen; freckles and brooch right |
| sh2780, full shot, alone | the full-length panel | good |
| sh2780 | the full-length picture, trimmed | the face about the same; he comes up larger and his head leaves the top of the frame. Trimming is undecided |

## Checklist

- [x] The two renders above
- [ ] Trimming: a wide with the figure small in it, trimmed and not, two seeds each
- [x] The series config: `views` on a character or a group, never inherited by a variant; with
  no `sheet`, the widest view stands in for it
- [x] The view chosen from the framing (`framing.view`); the script's `view:`; the prompt's wording;
  a multishot group sends the widest its shots ask for; `--panel-mode face` is `close`, `body` is
  `full`, `pair` and `full` still the strip's panels
- [x] The shot loader and Cloud's path send a view's file (the entry's `pictures`); the face pass
  draws from `close`; renaming a subject moves its views
- [ ] The Refs tab: four views, the waist-up one made from the other two
- [ ] Converting a show's strips
- [ ] The other targets
- [x] AUTHORING, H3_TARGET, the skill, tests (`tests/test_character_views.py`)
- [ ] The First Oath converted; then Porchlights
