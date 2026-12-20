# Hold voices: a held shot's lines from a voice model

Status: built 2026-12-19 (branch attention-and-views).

## What it's for

A held picture (`target: hold`) makes no sound. Its dialogue, such as a narrator over a freeze, has
always been made somewhere else. Each line was recorded as a voice-over shot in a scratch episode,
then the voice stem was cut from that take and laid in the mix by hand (What's Your 20?'s
`tools/narrator.py`). This change lets a hold voice its own lines. You pick a voice model, it makes
the line, and the hold's take carries that line under the picture.

## What's already here

- **Dub tracks** (`jobs.RenderRequest.dub_track`). A shot is rendered on the voice model (H3 Ref2VA)
  at 64x64 for its sound only and kept in `<ep>/dub/<shot>/`. With `dub_voice: generate` the voice
  comes from the character's `voice` line, and with `clone` it comes from their sample.
- **Lines** (`lines.py`). Each line is a take from an audio target (Qwen3-TTS, LTX voice, Drama3, a
  provider's), and `shot_sound_file` joins a shot's picked takes into one file.
- **A shot's sound set to dub** (`overrides.json` `sound`). It can come from `track`, `take`, `dub`
  or `line`, and `jobs.apply_sound` makes it the shot's `audio_file`.
- **Hold's dub policy**. `hold.dub_audio` lays the recording's window, or the file, under the
  picture.

What's missing is one refusal. `apply_sound` asks the target for `DUB_BY_FILE`, Hold doesn't have
it, and so "Dub track, then render" on a hold fails with "Hold can't dub a track of its own".

## The design

1. **Hold dubs a file.** Hold gets `DUB_BY_FILE`, and `hold.dub_audio` lays the shot's
   `audio_file`. The hold keeps the length the script gave it, even when the dub is a line. A held
   picture's length is the edit's, so the hold doesn't stretch to fit the line. A line longer than
   the hold is cut at the hold's end, and the take's notes say so.
2. **A voice model on the hold.** The hold's Sound card offers a voice model for its lines. The list
   holds the voice models seriesmith already has:
   - the audio targets, which go through `lines`. Each line is a take there, picked there, and the
     hold dubs `line`.
   - **H3 (sound only, 64x64)**, which goes through the dub track. The hold is rendered on H3
     Ref2VA at 64x64 for its sound, and the hold dubs `dub` with that take.

   Choosing one queues the voice and then the hold, the way "Dub track, then render" does now.
   This is one step for both kinds of model.
3. **A hold with lines dubs by default.** When a hold has dialogue and its sound isn't set,
   "Generate" (`POST /render`) makes the voice on the episode's dub-track model (`jobs.dub_target`:
   H3 Ref2VA unless the episode's voice model is another video one), then holds the picture over
   it. This replaces the old behaviour, where it held silent and `check` warned "Hold makes no
   sound". `check` now says which holds it voices. A hold with no lines stays silent, as before.
   Any sound set on the shot is kept as set, so `generate` holds it silent. The command line's
   `seriesmith render` doesn't voice a hold: that's the server's (it needs the queue's steps).
4. **The voice is laid as it came.** Nothing is trimmed or moved: the hold carries the voice
   as the model made it, from the cut, cut at the hold's end if it's longer (the take says so).
   Where it sits is the cut's to adjust: In the cut › Adjust… (the clip's audio: its offset,
   start and level), no render. A lead in the sound block (trimmed to the first sound, then 8
   frames in) was built first and taken out the same day: the person sets that by ear.

5. **A hold's dub track fits inside it.** A model's frame grid rounds a length up (H3 renders
   17k+5 frames, so a 96-frame hold asked for 107) and the model paces the line to fill what it
   renders, so the read ran past the hold's end and was cut. A hold's dub track is rounded down
   onto the grid instead (96 frames: 90), and the take's notes say so
   (`jobs._held_dub_length`).

## What doesn't change

- A hold with no lines, a card or a title, is silent, as now.
- The mix still decides how loud the voice is and where it sits against music. The hold's take
  carries the voice, and the cut plays it on the dialogue track.
- A cut entry's own `audio` still wins over the take's sound.

## H3 in the Refs tab's voices

The same 64x64 dub track makes a voice's samples (2026-12-19). A voice ref whose model is a
video voice model (the request's, the ref's own, or the episode's) gets a dub track of the
character's longest solo line in the episode, the voice from its description, and a step
lands each read as a candidate (`refs.voice_dub_model`, `api._voice_ref_dub`,
`_voiceref_step`). The read is always the character's ordinary voice: the shot's delivery note
becomes "in a calm, natural, everyday speaking voice", and the Voices tab's typed line, when
given, is said in place of the script's (`jobs.said_instead`). Each shot's own note colours
the voice when the shot clones the sample. Before this, a read was a dub track imported by hand.

## Checklist

- [x] Hold dubs a file (`jobs.apply_sound`: a hold never follows the line; `hold.render` places
      the voice); the hold keeps its own length; a long line is cut at the end, with a note
- [x] the voice laid as it came (the lead and the trim taken out, 2026-12-19)
- [x] the hold's dialogue dubs by default (`edit.queue_shots` `voice_first`, `api._voice_hold`);
      `check` says which holds it voices (target.json `recipe.voices_dialogue`)
- [x] `POST /seriesmith/hold/voice`; the Sound card's **Its voice** (audio targets and H3 sound
      only, voice then hold in one step)
- [x] tests (tests/test_hold.py `HoldVoiceTest`): a line, a dub track by default, nothing moved, a long
      line cut, the route
- [x] docs: AUTHORING, EDITOR, API
- [x] H3 as a voice model in the Refs tab (tests/test_api_refs.py `VoiceOnH3Test`)
- [ ] live: arc 01 ep01 sh006 and sh210 voiced from their scripts on H3, against the hand-laid
      narrator lines
