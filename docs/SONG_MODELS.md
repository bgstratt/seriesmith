# Song models

The design record and checklist of the models that sing a song cue (`kind: song`): what each
is for, what was measured, and what's open. docs/SOUND.md is the record of the episode's
sound as a whole, and its music table lists every music model; this document covers the songs.

## The models

| Model | Target | Status | Licence |
|---|---|---|---|
| YuE2 | `yue2` | the default song model (`cue.KIND_MODEL`); a theme sung as its melody | CC BY-NC 4.0 (non-commercial) |
| MiniMax Music 3 | `minimax_music3`, `minimax_music3_cloud` | a choice per cue: its words come through clearest, but it doesn't hold the tempo | MiniMax community licence (free under US$20M a year) |
| ACE-Step 1.5 XL | `ace_step15` | the default score model; also sings, its theme heard as its timbre | MIT |
| ACE Music V1 Flash | `ace_music_flash` | added 2026-12-20: a choice per cue, measured below | ACE Music v1 Flash Community License |
| HeartMuLa 3B | none | added and reverted 2026-11-04 (no pack ran on transformers 5; the weakest of three measured); not wanted (2026-12-20) | Apache 2.0 |
| DiffRhythm 2 | none | not wanted (2026-12-20); its only pack has 3 commits from November 2025, unpinned requirements (torch among them) and needs eSpeak NG installed system-wide | Apache 2.0 |

## ACE Music V1 Flash

ACE Studio's open-weights song model (2026-12-11; ComfyUI's core nodes since 0.49, PR #18379):
a caption and lyrics to a whole song, up to 600 s, 48 kHz stereo, 30 languages, or instrumental
with no lyrics. It is not an ACE-Step checkpoint. One file, `ace_music_v1_flash_int8_convrot`
(6.92 GB, `models/checkpoints`, from Comfy-Org/ACE-Music-V1-Flash; its sha256 is the template's).

Its graph is YuE2's shape: **ACE Music Flash Generate ABC** (`AceMusicFlashGenerateABC`)
writes a YAML plan (bpm, caption, duration, keyscale, language, timesignature) and an ABC score
in YuE2's own format (`M:`, `L:1/32`, `Q:` after `L:`, a vocal and an instrument voice, the
sections as `% verse` comments); **ACE Music Flash Generate Music** (`TextEncodeAceMusicFlash`)
writes the audio codes from the caption, lyrics, plan and score, with a `seconds` output for
**Empty ACE Music Flash Latent Audio**; KSampler 15 steps `ab3` `simple` cfg 1 (a zeroed negative);
`VAEDecodeAudio`. Each stage's `plan_mode` is a dynamic combo: `generate` (the model writes the
plan) or `use supplied plan` (`plan_mode.plan`, the YAML as text).

The licence allows commercial use. Past US$500,000 in yearly revenue the licensor must be told
in writing within 30 days, and use past 90 days after that needs a separate licence; running it
as a music service for others always does.

### Measured (2026-12-20, local ComfyUI 0.49 development build, RTX 5090)

One 90 s song (warm folk-pop, two verses and two choruses of original lyrics), seeds 1-3 (E:
1-5), the tempo heard by `beats.file_grid`:

| Way | Plan bpm | `Q:` | Heard |
|---|---|---|---|
| A: the model's own plan, 96 BPM in the caption | 188 | 95, 97, 96 | 94.6, 97.7, 95.4 |
| B: a supplied plan at `bpm: 96` | 96 | 95, 97, 96 | 95.2, 97.0, 97.1 |
| C: `Q:1/4=84` set, 96 in the caption | 188 | 84 | 92.0, 90.9, 91.7 |
| D: `Q:1/4=110` set, no bpm in the caption | 176-188 | 110 | 109.5, 98.0, 109.8 |
| **E: 110 everywhere: the caption, a supplied plan, `Q:`** | 110 | 110 | **110.0, 109.7, 110.1, 110.6, 110.3** |

- **The score's `Q:` line drives the tempo, as YuE2's does, but the caption pulls it**: set
  against the caption's words (C), it lands between them. Its own plan writes double time
  (176-188 for a 96 ask) and that doesn't matter: the score is what's sung.
- **The tempo said the same in all three places holds it** (E: within 0.6 bpm, five of five).
  The target does that.
- **Length**: every take filled the length asked to within a second (89.0-90.0 s of 90).
  `duration` is a cap the song can end before, but these didn't.
- **Fast**: about 30 s for a 90 s song with the model loaded (15 s of compute per 31 s of audio,
  the template says); the later E takes ran 90-150 s because an H3 render shared the GPU.

## The target, `ace_music_flash`

- **Its brief** (`prompt.py`): the caption is the cue's head with the tempo in words, "vocals",
  and the script's music notes. The lyrics are the sections that have them, under YuE2's tags.
  The plan is the cue's bpm, the caption, its seconds, its key and its meter's beats as YAML,
  given to both stages. `tempo` is the `Q:` line the second RegexReplace puts after `L:`, as
  YuE2's.
- **Its graph** (`workflow.json`): the template's, flattened, with YuE2's two RegexReplace
  nodes between the stages and its two SaveText nodes (the plan as written, `cue_plan_written`,
  and as sung, `cue_plan`), so a take's plan is kept and read as YuE2's is (`structure: plan`).
- **A song needs lyrics** (`needs_lyrics`): with none it would be instrumental.
- **No default**: YuE2 stays the song default; ACE Music V1 Flash is picked per cue or as the
  series config's `sound.song_model`.

## Checklist

- [x] ComfyUI updated to a build with the nodes; the checkpoint downloaded and its sha256
  checked (2026-12-20)
- [x] The template run as it is, then the tempo measured four ways (above)
- [x] The target: brief, graph, binding, files, Features entry, tests
- [x] The target's own graph (`cue.graph` on a test episode's song cue, 104 bpm, G major, a
  verse and a chorus) accepted and rendered by ComfyUI: 104.1 heard, 18.44 s of 18.46 asked,
  both plans saved (2026-12-20)
- [ ] A song rendered through seriesmith on a real episode, heard by the user
- [ ] Its words measured against YuE2's and MiniMax Music 3's (the word error rate, as SOUND.md
  measured theirs)
- [ ] A theme: the score takes an ABC (`abc`), so another take's plan, or SheetSage2's
  transcription, may be sung as YuE2 sings one. Not tried.
- [ ] Non-English songs: seriesmith has no language setting, so the plan leaves `language`
  out and the node uses `en` when there are words. A series or cue language would go in the plan.
- [ ] As score (no lyrics: instrumental): not tried.
