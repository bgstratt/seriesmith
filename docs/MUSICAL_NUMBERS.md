# Musical numbers

*The design record and checklist of songs sung on screen in a spoken show (One Horse Open Sleigh, 2026-11).*

## Decided (2026-11-15): a number is an episode of its own

A song that characters sing on screen is cut song-first: the song is the recording, the sung lines are
dialogue, `align` gives each shot its window, and the singing shots lip-sync to theirs (MUSIC_VIDEO.md). That
machinery is whole-episode (one recording, align over every shot, `source_track` in the series config), and it
is all extra to a spoken episode. So a number stays an episode of its own beside its act (`ep01_song1`,
`ep02_reprise`), cut as a music video, and the act keeps a `// song:` slot where it goes.

Considered and set aside: a number as a block of the act's script (a Song cue's picked take as the block's
recording, align scoped to the block, a window cut out of a shot's own `audio_file`). It would put the songs
in the act's export, but at the cost of song-first timing, scoped align and a second kind of recording inside
a spoken episode. The one thing it gave that separate episodes don't, a smooth way in and out of the song, is
had more cheaply by the joins below.

## The pieces

1. **The song is made first**, as a Song cue in a scratch episode (the show's `songbook`: a held title card
   per song, TITLES_GUIDE.md "The song first, the picture after"), its lyrics on its sections. Takes are
   rendered and one is picked.
2. **The number is a music video.** The picked take is the number's recording (`<number>\audio\song.wav`);
   its script has every sung line as dialogue, word for word (the hook lines on camera, the rest `(V.O.)`
   over the action); align, build, render, cut on the song's beats. The number has a series config of its own:
   align writes `source_track` into the config its episode uses, and the act's must stay `generate`.
3. **The joins.** The number's first shot opens on the act's last frame before the slot; the act's first shot
   after the slot opens on the number's last frame (a first keyframe: H3 Ref2VA, Singularity and Hybrid read
   one on a shot that asks for it; FL2VA and LTX also a last). So Fanny walks into the song and out of it in
   one movement. A keyframe is cut only from a take of the same episode (refs.keyframe_from_take), so the
   frame is copied in by hand: export it from the other episode's take and drop it on the shot's first
   keyframe in the editor (or save it as `refs\shots\<shot>\first.png` and give the shot `first: import`).
   Decided (2026-11-15): that's enough; no cross-episode keyframe.
4. **Singing in the characters' voices: a voice pass.** The song models can't sing in a given voice
   (MiniMax Music 3 and YuE2 take no voice at all; ACE-Step's timbre reference is untested on voices; Lyria 3
   takes no audio). After a take is picked: its vocal stem (vocals.py, Demucs), cut at each sung line's window
   (align on the stem), each piece converted to its singer's `voice_sample`, the pieces laid back into a
   converted stem and remixed over the take's band. The converted take becomes the number's recording.
   The converter is **SoulX-Singer-SVC** (Soul-AILab, Apache-2.0 code and weights, zero-shot from a short
   reference), installed beside ComfyUI in its own environment (`F:\tools\SoulX-Singer`, Python 3.11, torch
   2.7.1 cu128 for the 5090; only what conversion needs: no speech recognition, no separator) and run as a
   subprocess. Open: how well it sings from a *spoken* sample (test a line per character; then the best
   converted line can be that singer's reference), children's voices, chorus lines (several singers: left as
   sung).
5. **The whole show as one cut**, outside seriesmith (decided 2026-11-16; FILM.md, shelved). Each act and
   number is exported with its stems and its `assemble --xml`, and joined in order in an NLE. A number's
   whole song, `audio/song_full.wav`, is there to lay its band intro under the act's last lines.

## Made from a take (2026-11-29)

Piece 2 was set up by hand: a folder beside the act, the take copied in, a series config with the
music video's `audio`, and a script with every sung line. **Make a number…** on a song take's row
in the cue window (POST /seriesmith/cue/number, number.py) does the setting up:

- **The episode** beside the songbook, named from the cue's label, made as **New episode** makes
  one (`source.new_episode`).
- **The recording**: the take, as `audio/song.wav` and `audio/song_full.wav` (piece 5's whole song).
  Cutting the band intro to about two bars before the first sung line is still by hand.
- **Its series config**: the songbook's, with `audio` set for a music video: `source_track` on the
  song, `default_policy: dub`, `retention: fully_copy` (the mouths follow the recording: the songs'
  re-render of 2026-11-28 is why), `dub_from: vocals`, and `keep_whole: true`: align starts the
  first shot at the song's start and ends the last at its end. Without it align keeps the intro
  and outro shots about their scripted length, and Two Forty's first test lost its 31 s band
  intro to a 9 s shot, the picture starting 21.75 s into the song the mix plays from its start.
- **Its script**: one sequence in the place asked, and a held stand-in (`target: hold`) per
  section of the cue, under a `// section:` comment, with that section's lyrics as the singer's
  lines (one singer to start; the lines' speakers are changed in Edit shot). Each holds a grey
  card as its picture, as a storyboard stand-in does, so Refs doesn't ask for first frames to be
  made; the card goes when the shot is put on a video model. Thirty to eighty
  three-second shots written up front wouldn't fit what the person sees when they watch it; a shot
  per section is the length people think of a song in, and Split (docs/SPLITTING.md) cuts them up
  while it plays.
- **Each section's window** (`audio:`) is its share of the take by its bars, from the take's
  measured downbeat: a take seldom keeps the plan's length (MiniMax Music 3's Night Fishing ran
  about 3 s a bar against 2.14 planned), and align puts every shot on the song anyway. Written as
  a window, not a `dur:`, so the number builds as it's made (a dub needs a window) and opens built.
- **Its mix**: the whole song on the Music track from the first shot, at 0 dB with no ducking, and
  the Dialogue track muted (MUSIC_VIDEO.md "Export with the song unbroken"). The Dialogue track is
  each shot's window of what it dubs from, the vocal stem here, so without this Play all and the
  export would hear the singing without the band.
- **Aligned at once** from the vocal stem (the stem made first, on local ComfyUI), unless unticked:
  align fills the instrumental sections' shots between the sung ones.

The singers aren't marked in the cue's lyrics: the song models take no singer per line, and who sings
a line belongs to the number's script, which is what the voice pass works from.

## Outside seriesmith (decided 2026-11-16)

seriesmith makes the song: a Song cue in the songbook, rendered on a music model that sings (MiniMax Music 3,
YuE2, ACE-Step), a take picked. Everything after that is done by hand, outside seriesmith, and stays
that way. It's a show's own craft work, and too particular to each song to make into a job.

- **The voice pass** (piece 4): SoulX-Singer-SVC in its own environment, converting the take's vocal stem to
  each singer's voice. Its fixes, found on songs 1–6:
  - **Octave errors.** The pitch tracker's octave jumps are folded back, and the spans they changed are
    converted again.
  - **Groups.** A group section can't be converted into one voice. A chorus sung by a group keeps the take's
    original vocals at a matched level.
- **A song from its sheet music** (Jingle Bells, song 7):
  - The tune is laid out from the score on the cue's grid, and each character's sections are sung from it by
    SoulX-Singer (singing voice synthesis, the words' pronunciations given where its dictionary guesses).
  - The band is an instrumental cue in the songbook (m10) on Stable Audio 3, which takes no lyrics and so is
    no Song model. A plain arrangement of the tune (the guide) is its theme: the latent it starts from, so the
    band plays that tune in its own instruments.
  - The voices are laid over the band, the band 8 dB under them.
- **A recording cut to the script's form.** Long band intros are cut at a bar line, and passes the script
  doesn't have are cut out. The transcript is fixed by hand where Whisper heard what isn't sung.

Each result is kept as a new take of its cue, so the songbook and the number pick it as any take.

Considered and set aside (2026-11-16): the voice pass as a seriesmith job. The pieces around it are there (the
vocal stem, the lines' windows, the singers' voice samples, a cue's takes), but SoulX-Singer would have to be
ported into ComfyUI's Python as a node of the pack, and its group sections still need an ear. It works as a
standalone tool already, and a take it makes comes back into seriesmith as any take does.

## Checklist

- [x] the songbook: a Song cue per song over a held title card, its lyrics, style, tempo, meter and key
      (2026-11-14; nine cues, 27 takes rendered)
- [x] the numbers written as music-video episodes, every sung line in order (2026-11-15; nine)
- [x] SoulX-Singer-SVC: installed, and its own example converted on the 5090 (2026-11-15: `F:\tools\SoulX-Singer`,
      the 51.5 s example in 14 s of inference, about 25 s more to load; out at 24 kHz, resampled when remixed;
      fp16 with `--auto_shift`)
- [x] the voice pass tried by hand, from spoken voice samples (2026-11-15/16): a picked take's vocals converted
      per singer, a duet or ensemble spliced line by line from the lyric sheet's singer marks (Whisper's word
      times matched to the sheet), the result kept as a new take of the cue; songs 1–6 done this way
- [x] a number's recording starts about two bars before its first sung line (decided 2026-11-15): the take's
      long band intros are cut from the number (faded in at a bar line), kept whole as `audio\song_full.wav`;
      the act can carry the intro low under its last lines into the slot instead
- [x] ~~the voice pass in seriesmith: a job~~: stays outside seriesmith, done by hand (decided 2026-11-16)
- [x] a number made from a song take (2026-11-29): **Make a number…**, the episode, its recording and config,
      a held shot per section with its lyrics, aligned from the vocal stem (number.py, tests/test_number.py)
- [ ] tried on a real songbook take through the editor (the align from the stem, then splitting it)
- [ ] the band intro cut to about two bars before the first sung line, when asked
- [x] ~~the whole show as one cut in seriesmith~~: joined in an NLE (decided 2026-11-16; FILM.md, shelved)
