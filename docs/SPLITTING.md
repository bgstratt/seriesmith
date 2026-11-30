# Splitting and merging shots from the timeline

The design record and checklist of building a script from the cut: a shot split in two at the
playhead, two shots merged into one, and the recording's words on the timeline to cut by. It
started from songs (a number begins as a held shot per section and is cut up while it plays),
but nothing in it is only for songs: any episode cut to a recording, or a rendered shot that
should have been two, needs it.

## Why

A number, or any episode on a recording, is written against time: this line lands here, the
cut comes on that beat. The script is written in shots, and shots are what the editor can't
make: the timeline trims, reorders and drops them, but a new one comes from the script editor
or the storyboard, each with its duration typed and its window aligned again. Writing every
phrase as its own shot up front gives thirty to eighty three-second shots that don't fit what
the person sees when they watch it. Cutting a long shot where the music says to, while it
plays, does.

It's what every editing application does (a blade or razor at the playhead, a join through an
edit), so it's what a person will look for.

## What the person does

1. Plays the cut and stops where the shot should change: on a beat, between two sung lines,
   on the word the reaction comes on. The **words** on the hits lane show where each word of
   the recording falls.
2. **Split here** (`Ctrl+K`, the clip's menu, or right-click a word ▸ **Split before this
   word**). The shot under the playhead becomes two: the left one ends there, a new one
   carries on for the rest of its time.
3. Gives the new shot its own action and cast in Edit shot (it starts as a copy of the left
   one's, marked as needing its own).
4. **Merge with next** (the clip's menu) when two shots should be one again.
5. `Ctrl+Z` undoes either, as it undoes a trim.

## Split

### Where it splits

At the playhead, in the clip under it. The **magnet** (a toggle in the timeline's head, on by
default) snaps it, as it snaps an edge trim today, to the nearest:

- beat or downbeat, when the mix has music or the recording is a song;
- start of a word of the recording (the words lane), which wins a tie: between two words is
  where a line divides cleanly;
- hit;

within a quarter of a second of the playhead, inside the clip (never its own edges). Hold **Alt**
to do the other: the frame the playhead is on with the magnet on, a snap with it off. The magnet
is one setting for trims and splits both: a second toggle for splits alone would be two rules to
learn. While Play all is paused with the magnet on, the snap points inside the clip under the
playhead are ticks on its ruler (a word's in the text's colour, a beat's or a hit's grey), the one
Ctrl+K would take in the playhead's red; the message after a split says which it took ("on a
downbeat", "before “night”").

Not snapping is safe in an episode on a recording: the recording plays unbroken under the
cut, so a split only decides which picture is on screen. A word cut in two goes, as a line, to
the side holding most of it; the mouths around the cut may be a frame or two out on that word.
In an episode whose shots make their own sound (generate, clone), each half makes its own, and
a line cut mid-word would be two half-lines: there the lines stay where they are (below) and
the split says so.

### The script

The left shot keeps its id, its seed and everything it says, and ends at the split. The new
shot goes straight after it, with an id between the two (`board._new_shot_id`: `sh015`
between `sh010` and `sh020`), and takes the left shot's lines, as they are, except:

| Line | Left | New shot |
|---|---|---|
| `dur:` (or `// dur: (align)`) | the split's time | the rest |
| `audio:` (the window on the recording) | its start to the split | the split to its end |
| `first:` | kept | none |
| `last:` | none | the left shot's |
| `continuous:` | kept | none (a new shot isn't a carry-on unless said) |
| dialogue | the lines sung or said before the split | those after (below) |
| the comments above the shot (`// section:`, `// beat:`) | kept | none |
| action, `who:`, `with:`, `size:`, `plate:`, `camera:`, `sound:`, `policy:`, `retention:`, `target:` ... | kept | copied |

The new shot's action is the left one's under a `// split from sh010: give it its own action`
comment, so the two never quietly render as one shot twice (a jump cut). `seriesmith check`
reports two neighbours with the same action as a warning, and the comment goes when the action
is changed in Edit shot.

**Dialogue.** Each line goes to the side it's heard on: the words heard in the shot (in an
episode on a recording, the recording's inside its window: the `words.json` beside the recording
align reads, the vocal stem's when the series dubs from it; in any other shot, its take's own,
which the take checks' Whisper keeps beside the take's sound) are matched to its lines in order,
and a line goes where most of its words are. A line that runs across the split
by more than a word on each side is divided at the split, its words on each side, the speaker
on both. With nothing heard (not rendered, a take the checks haven't heard) the lines are placed by the
script's timing (`splitshot.script_words`: the speech pace core/speech uses, squeezed into a shot
too short for them), and the split says to check them once it's rendered; in a shot on a
recording not heard yet, they stay on the left.

### The take

A shot with a picked take keeps its picture on both sides: the split is a razor through the
take, not a request to render again.

- Each side gets a new take cut from the picked one (`takeimport.encode_span`): the left frames
  0 to the split, the right the split to the end, with the sound the take had. Each is that
  shot's next take, picked, and recorded as cut from its parent (`cut_from: {shot, take,
  first, frames}` on the sidecar).
- A cut take is a copied take, so it's never stale: "render the stale shots" doesn't redo
  them. Rendering either side again is the person's choice, as for any take.
- The parent stays in the left shot's takes, pickable: picking it plays the whole take again
  on a shorter shot (stale, as any take of a changed shot).
- A copied take upscales by the pixel methods or SeedVR2, as any imported take does: the
  latent methods need the parent's own render. Upscaling the parent before splitting, or
  rendering a side again, is the way to a latent upscale.
- Trims carry: the left keeps its head trim, the right its tail trim.

A shot with no take (a held shot, a stand-in) is split in the script alone.

### The cut and the mix

The new shot goes into `cut.json` straight after the left one, with the left's lock, colour
and flag, and its picked take. Everything on the lanes anchored in the left shot past the split
(hits, music and ambience items' in and out, volume points, duck regions, effects points) is
anchored to the new shot at the same place, so nothing on the timeline moves. A shot's effects
(`fx`) stay with the left shot.

### Undo

A split is one step of the timeline's undo, with the cut's and the mix's edits: the server keeps
the script, `cut.json` and `mix.json` as they were (the `_history/` copies, named for the
edit), and undoing puts them back if nothing has changed them since (the script's hash). The
takes cut for it stay on disk as extra takes. Redo splits again.

## Merge with next

The shot and the one after it become one, the earlier one's:

- `dur:` and the `audio:` window run to the later one's end; its `last:` is the later one's.
- Its action, cast and everything else stay the earlier one's; the later one's dialogue is
  added after its own. When the later one had an action of its own (not a split's copy), the
  menu asks first, naming what goes.
- With both picked takes there, the merged shot gets a take that is the two joined (the
  earlier's as the cut played it, then the later's), so the cut plays as it did until it's
  rendered again as one. Otherwise the earlier's take stays picked, and stale.
- The later shot's takes stay on disk under its id; its cut entry goes, and what was anchored
  in it is anchored in the merged shot past the earlier one's end.
- Not across a sequence's end (the later shot's sequence, place and seeds differ), nor into a
  locked clip.

## The words on the timeline

The recording's words drawn on the hits lane, each at the frame it starts, a word to a tick
with the word as its label where there's room (a line's first word always): the same lane and
anchors as hits, so they follow trims and reorders, but drawn apart (grey, below the hits) and
never saved in `mix.json`. They come from the recording's transcript, so they're always the
recording's; saved as hits they'd go stale when it changes, and the scoring rules would read
them as music to land. They're not hits to the cue window or the score draft.

Right-click a word: **Split before** it. Hover: the word, its shot and frame.

Where there are words: a shot with a window on the recording once align has heard it; any
other shot whose take the take checks heard (a shot whose model spoke its lines, `generate` or
`clone`; takecheck.py keeps `<sound>.words.json` beside the take). A clip playing another's sound
shows none. A shot with lines and nothing heard shows its script's, where the speech pace puts
them, in grey italics; heard words are in the text's own colour, and the hits keep theirs.

## The API

docs/API.md has them in full:

- `POST /seriesmith/shot/split {ep, pass, shot, frame, base_hash}`: `frame` a frame of the take at
  the cut's rate, counted from its first (an anchor's frame); the split as above. Answers `{made,
  lines, lines_moved, takes: {pass: {from, left, right}}, note, undo, hash}`; 409 when the script
  changed since `base_hash`.
- `POST /seriesmith/shot/merge {ep, pass, shot, base_hash, next?}`: the shot and the one after it
  in the script; `next` the one the timeline expects there (the cut can be in another order).
- `POST /seriesmith/shot/split/undo {ep, token, redo?}`: put back, or made again.
- `GET /seriesmith/words?ep=&pass=`: `{words: [{word, at: {shot, frame}, end: {shot, frame}}]}`.

The snapshot an undo puts back (the script, `cut.json` and `mix.json` as they were) is kept in
`<ep>/_cache/undo/<token>.json`, the newest 50; the files' `_history/` copies are kept as for any
edit.

## Checklist

- [x] `core/board.py`: `split_shot(doc, block, seconds, total, dialogue)` and
      `merge_shots(doc, block, total)`, the table above; stdlib only (tests/test_splitshot.py)
- [x] dialogue divided by the recording's words (`splitshot.divide_lines`: the window's words
      matched to the shot's lines in order)
- [x] the razor: both sides' takes cut from the parent, `cut_from` on the record; a merge's
      joined take (`joined_from`)
- [x] `cut.json` and `mix.json` re-anchored; the undo snapshot and restore
- [x] `seriesmith check`: two shots in a row with the same action warned (`build.same_action`)
- [x] the API routes (docs/API.md)
- [x] MCP tools: `split_shot` (a frame, or seconds into the shot), `merge_shots`, `undo_split`,
      `cut_words`
- [x] the timeline: Split (`Ctrl+K`, the head's button, the clip menu), Merge with the next, the
      magnet toggle (trims too) and Alt, on the undo stack
- [x] the snap ticks on the ruler of the clip under the paused playhead, the one Ctrl+K takes marked
- [x] the words on the hits lane, their menu
- [x] EDITOR.md (the timeline, the clip menu, the keys), site docs
- [x] tried live on a song episode (2026-11-29: splits and merges on a number)
- [x] the storyboard: **Split in two…** (seconds into the shot, half by default) and **Merge with
      the next shot** on a shot's menu, the same edits as the timeline's (Ctrl+Z on the timeline
      undoes them)

## Open questions

- Whether a split in an episode that makes its own sound should divide the lines by the
  speech pacing's estimate (core/speech) instead of leaving them on the left.
