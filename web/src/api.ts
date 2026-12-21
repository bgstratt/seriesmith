// The typed client for docs/API.md: one function per route. The same `Api`
// interface is implemented by the mock (src/mock/) for the dev page.
//
// What the contract still leaves open (the UI works around each one):
//  - TODO(contract): a placeholder cut entry's take lives in the other pass;
//    episode_status gives its number but not its thumb/strip/mp4, so the UI
//    loads the other pass's status to draw it.
//  - TODO(contract): there is no prompt override per target: a retargeted
//    shot's per-pass prompt override is ignored, so the inspector shows its
//    `effective.prompt` read-only.

import type { OwnBeat, StoryboardAnswer, StoryboardBlock, StoryboardEdit, StoryboardSketchAnswer } from "./lib/storyboard";
import type { MixBeats } from "./lib/beats";
import type { LevelClip } from "./lib/levels";
import type {
  ColorMatch,
  MatchBy,
  AlignJob, AlignReady, AlignRequest, AlignResult, AssembleOptions, AssembleResult, BrowseFiles, BrowseResult, BuildResult, CancelResult, ComfyQueue, Config, CutEntry,
  CutFile, CutWhat, DiscardResult, EpisodeStatus, EpisodeSummary, ClipQueueResult, EpisodeTargetResult, EpisodeTemplate, Issue, IssueAddRequest, IssueCategory, ModelList, NewEpisodeRequest,
  ImportSeriesRequest, ImportSeriesResult, XmlImportRequest, XmlImportSummary, XmlImportUpload, NewEpisodeResult, OverrideRequest, OverrideResult, Pass,
  PeaksResult, PickRequest, Ref, RefDefaults, RefDiscardRequest, RefGenerateMissingRequest, RefGenerateMissingResult, RefGenerateRequest,
  FrameSaveRequest, FrameSaved, RefGenerateResult, RefImportRequest, RefKeyframeRequest, RefList, RefMatchResult, RefOverrideInfo, RefOverrideRequest, RefPickRequest, RefPickResult,
  RefTake, RefUploadRequest, RenderRequest, RenderResult, Seed, ShotDetail, TakeInfo, TakeRef, TargetKind, TargetList, TrackResult, VocalsResult,
  MasterJob, MasterResult, UpscaleOptions, UpscaleRequest, UpscaleResult,
  PostOptions, PostRequest, PostResult,
  CustomTargetResult, Limits, SharedField, Target, TargetProposal, VoiceFromTakeRequest, VoiceFromTakeResult,
  WorkflowFile, WorkflowInstallResult,
  PromoteHashes, PromotePlan, PromoteResult, ShotPreview, SourceCheck, SourceDoc, SourceFile, SourceHash, SourceSaveRequest, SourceSaveResult, OwnerTake, PresetList, RelightRequest, RelightResult,
  LookPreset, OwnPresetRequest, PresetPictureSource, RelightPreset, ImportedShotTake, TakeCopyRequest, TakeImportRequest, TakeUploadRequest,
  AmbienceBed, FxShot, FxShotSummary, DubSources, ShotSound, Mix, MixResult, CuePreset, CueResult, CueSpec, CueSummary, CueTake, ColdOpenState, TitlesInfo, FontsInfo, SoundKind, SoundListing, SoundTakeDetail,
  ScoreDraftResult, CutWord, SplitAnswer, MergeAnswer,
} from "./types";
import { comboChoices } from "./lib/targets";
import type { McpLaunch } from "./lib/mcpSetup";

/** A ref take as the import routes return it. */
export type ImportedTake = RefTake & { view?: string | null };

/** Upload progress: bytes sent so far, and the total (0 when unknown). */
export type UploadProgress = (sent: number, total: number) => void;

/** POST /seriesmith/refs/import (multipart) refuses a file over this (413). */
export const UPLOAD_LIMIT = 64 * 1024 * 1024;

/** Where a frame comes from: a take's frame, or a time into a kept video. */
export type FrameSource =
  | { pass: string; shot: string; take: number; frame: number | "last" }
  | { video: string; time: number };

/** A Router model's proposed target (POST /seriesmith/targets/router-inspect). */
export interface RouterProposal {
  proposal: Record<string, unknown> & { id: string; label: string; router: { model: string; inputs: Record<string, unknown> } };
  /** input -> where it goes in the model's request */
  mapped: Record<string, string>;
  /** fields the model requires that nothing was placed in */
  unplaced: string[];
  warnings: string[];
  /** the proposal's limits, to look over before saving */
  limits?: Limits;
  /** limits section -> the schema fields written for several models at once */
  shared?: Record<string, SharedField[]>;
}

/** One of Router's models (GET /seriesmith/router/models): its kind guessed from its name. */
export interface RouterCatalogModel {
  id: string;
  provider: string;
  model: string;
  kind: "video" | "image" | "other";
  /** its name says text-to-video: seriesmith can't use it for shots */
  text_only: boolean;
  /** the target that already drives it */
  added?: string;
}

/** POST /seriesmith/targets/router-dryrun: a Router target's request for one shot. */
export interface RouterDryRun {
  ok: boolean;
  shot: string;
  why?: string;
  pass?: string;
  model?: string;
  arguments?: Record<string, unknown>;
  routing?: Record<string, unknown>;
  prompt_chars?: { written: number };
}

/** One value a prompt template can use, as it is on the shot being looked at. */
export interface PromptPart {
  name: string;
  about: string;
  value: string;
}

/** GET /seriesmith/providers: a provider of the user's own. The key itself never comes back. */
export interface ProviderRow {
  id: string;
  label: string;
  base_url: string;
  source: "shipped" | "yours";
  /** written from its docs, and not yet proved by a real render */
  untested: boolean;
  has_key: boolean;
  key_hint?: string;
  key_from_env: string | null;
  env_name: string;
  docs: string;
  /** the models its docs have been read for: picked rather than pasted */
  catalog: { id: string; label: string; kind: ModelMakes; note?: string }[];
  key_url?: string;
  voices?: { browse: string; lists: { id: string; label: string; free: boolean; searches: boolean }[] } | null;
  definition: Record<string, unknown>;
}

/** POST /seriesmith/providers/read-spec: a model's API reference read into a proposed target. */
export interface LineTake {
  take: number;
  status: "running" | "ok" | "failed";
  text: string;
  source?: string;
  voice_name?: string;
  file?: string;
  seconds?: number;
  error?: string;
  /** what its checks found (seriesmith/linecheck.py): "words", "long", "gap"; absent: not checked */
  checks?: { flags: string[]; seconds: number; expected: number; gap: number;
             words?: { heard?: string; match?: number; why?: string } };
}

export interface LineRow {
  id: string;
  shot: string;
  who: string;
  name: string;
  text: string;
  chars: number;
  status: "missing" | "ok" | "changed";
  speaker: { id: string; name?: string; preview?: string } | null;
  picked?: number | null;
  takes: LineTake[];
}

/** GET /seriesmith/lines */
export interface LinesPlan {
  available: boolean;
  why?: string;
  target: string | null;
  label: string;
  service: string;
  lines: LineRow[];
  paid?: boolean;
  characters: { who: string; name: string; lines: number; chars: number; speaker: LineRow["speaker"]; to_make?: { lines: number; chars: number };
    source?: { status: "running" | "ok" | "failed"; name?: string; error?: string; lines?: number; cut?: number; unheard?: string[]; notes?: string[] } | null }[];
  to_make: { lines: number; chars: number };
  no_speaker: string[];
  recording: string | null;
  can_lay: boolean;
}

export interface ProviderVoice {
  id: string;
  name: string;
  preview: string;
  about: string;
  category: string;
  labels: Record<string, string>;
}

export interface ProviderSpecRead {
  model?: string;
  form: "openapi" | "curl" | "example" | "catalog";
  /** the requests of an OpenAPI document; with no proposal, one to choose */
  paths: string[];
  proposal: Record<string, unknown> | null;
  unplaced?: string[];
  warnings?: string[];
  schema?: ModelSchema;
  auth?: Record<string, unknown>;
}

/** POST /seriesmith/providers/draft: a provider set up from what its docs give. */
export interface ProviderDraft {
  form: Record<string, unknown>;
  definition: Record<string, unknown>;
  /** what's left to fill in */
  problems: string[];
  notes?: string[];
  /** the model the pasted request names */
  model?: string;
  paths?: string[];
}

/** One call a job on a provider would make: nothing is sent, and the key shows as how it goes. */
export interface PlannedCall {
  what: string;
  method: string;
  url: string;
  key: string;
  sends?: unknown;
  takes?: unknown;
  until?: unknown;
  answers?: string;
}

/** One value a hosted model takes, where it goes, and what it comes to on the shot. */
export interface MappingRow {
  role: string;
  what: string;
  spec: unknown;
  field: string;
  now: unknown;
}

/** POST /seriesmith/targets/schema: the fields a Router model's schema has. */
export interface ModelSchema {
  available: boolean;
  why?: string;
  required: string[];
  fields: { path: string; type: string; required: boolean; values?: unknown[]; min?: number; max?: number; about?: string }[];
}

/** POST /seriesmith/targets/prompt-preview: a model's prompt on one shot, or ref. */
/** What a model on a provider makes: a shot, a picture, a character's voice, or music (cues and songs). */
export type ModelMakes = "video" | "image" | "audio" | "music";

export interface PromptPreview {
  ok: boolean;
  /** a music model: the episode's cues to try it on (`shot` is the cue's id) */
  cues?: { id: string; label: string; kind: string }[];
  why?: string;
  id: string;
  kind?: string;
  label: string;
  scope: string;
  hosted: boolean;
  shot: string;
  pass: string;
  /** false: the model writes its own prompt (H3's fields), shown and not edited */
  editable: boolean;
  /** this show has saved a change to it */
  changed: boolean;
  template: string;
  request: string;
  shipped: { template: string; request: string; inputs?: Record<string, unknown>; arguments?: Record<string, unknown> };
  problems: { template: string[]; request: string[] };
  rows?: MappingRow[];
  calls?: PlannedCall[];
  /** a provider model's fields, read from the reference pasted when it was added */
  schema?: ModelSchema;
  inputs?: Record<string, unknown>;
  fixed_arguments?: Record<string, unknown>;
  /** what the model's schema requires and nothing fills */
  unfilled?: string[];
  /** a shot of each kind to try it on */
  samples?: Record<string, string>;
  parts: PromptPart[];
  request_parts: PromptPart[];
  prompt?: string;
  sent?: string;
  limit?: number | null;
  overridden?: boolean;
  entry?: Record<string, unknown>;
  model?: string;
  arguments?: Record<string, unknown>;
  routing?: Record<string, unknown>;
  request_error?: string;
  takes_on_model?: number;
}

/** A Seedance draft its shot's final can be made from (GET /seriesmith/drafts). */
export interface DraftItem {
  shot: string;
  take: number;
  thumb: string | null;
  mp4: string | null;
  expires: string;
  expired: boolean;
  /** the shot's final takes, and those made from this draft */
  finals: number;
  made_from_it: number[];
  target: string | null;
}

/** A video kept to take frames from (POST /seriesmith/refs/video). */
export interface KeptVideo {
  /** relative to the episode */
  path: string;
  name: string;
  size: number;
  modified: number;
  copied?: boolean;
  duration?: number | null;
}

export interface Api {
  /** A server path fetched through the host (inside ComfyUI its api.fetchApi,
   * which knows the /api prefix and a ComfyUI served under a sub-path), for the
   * windows that read the server's own routes (Jobs, Settings, Features). */
  fetch(path: string, init?: RequestInit): Promise<Response>;
  getConfig(): Promise<Config>;
  putConfig(roots: string[]): Promise<Config>;
  episodes(): Promise<EpisodeSummary[]>;
  episode(ep: string, pass: Pass): Promise<EpisodeStatus>;
  /** P9: `target` answers for a one-off run on that video target -- the size and
   * length it would really produce. Nothing is saved. */
  shot(ep: string, pass: Pass, shot: string, target?: string | null): Promise<ShotDetail>;
  /** What one take was made with (the gallery). */
  take(ep: string, pass: Pass, shot: string, take: number): Promise<TakeInfo>;
  /** Several of the episode's files zipped (the gallery's Download of a selection), for `downloadUrl`. */
  download(ep: string, paths: string[], name?: string): Promise<{ id: string; name: string; files: number; bytes: number }>;
  downloadUrl(id: string): string;
  build(ep: string): Promise<BuildResult>;
  /** P5: POST /seriesmith/episode/new — a new episode from a template, in `parent`. */
  newEpisode(req: NewEpisodeRequest): Promise<NewEpisodeResult>;
  /** A frame of a take -- or of a video of your own, at a time -- as a
   * character's or a place's picture (steps 13 and 5). */
  refsFromFrame(req: FrameSource & { ep: string; ref: string;
                       view?: string | null; instruction?: string; target?: string | null; views?: boolean; pick?: boolean }):
    Promise<{ frame: unknown; edits: string[]; step: string | null }>;
  /** A video of your own kept in the show's refs/_videos/ to take frames from:
   * a path on this machine, or a file uploaded from this computer. */
  refsVideo(ep: string, from: { source_path: string } | { file: Blob; name?: string }, onProgress?: UploadProgress): Promise<KeptVideo>;
  /** The videos kept to take frames from, newest first. */
  refsVideos(ep: string): Promise<{ videos: KeptVideo[] }>;
  /** A shared ref another episode picked: that episode's candidates for it, read-only. */
  refsOwnerTakes(ep: string, ref: string): Promise<{ owner: string | null; takes: OwnerTake[] }>;
  /** A shared ref's candidates in the episodes named (its `shared_with`): the gallery. */
  refsSharedTakes(ep: string, ref: string, from: string[]): Promise<{ takes: OwnerTake[] }>;
  /** The Seedance drafts the proxy cut uses: what finals can be made from. */
  drafts(ep: string): Promise<{ drafts: DraftItem[] }>;
  /** Simple mode: the Clips project (made the first time). */
  clipsEnsure(root?: string | null): Promise<{ ep: string; made: boolean }>;
  /** Simple mode: a project of its own, `<root>/<Name>/<name>/` (default the first root). */
  clipsNew(title: string, root?: string | null): Promise<{ ep: string }>;
  /** Simple mode: a clip's missing pictures, then its takes. */
  clipQueue(req: { ep: string; shot: string; pass?: Pass; takes?: number; backend?: string | null }): Promise<ClipQueueResult>;
  /** GET /seriesmith/episode/new — what a new episode in `parent` (or its new show folder) starts from. */
  episodeTemplate(parent: string, show?: string | null): Promise<EpisodeTemplate>;
  /** seriesmith: a series config and scripts into episode folders (POST /seriesmith/import) */
  importSeries(req: ImportSeriesRequest): Promise<ImportSeriesResult>;
  /** POST /seriesmith/import/xml: an edit (FCP7 XML) on the server's machine into a new
   * show and episode (`dry_run`: what it would make, nothing written). */
  importXml(req: XmlImportRequest): Promise<XmlImportSummary>;
  /** POST /seriesmith/import/xml as multipart: the XML picked in the browser. */
  uploadXml(req: XmlImportUpload, onProgress?: UploadProgress): Promise<XmlImportSummary>;
  /** URL of a file inside the episode (for <img>/<video>); supports Range. */
  fileUrl(ep: string, path: string): string;
  /** A JSON file inside the episode (e.g. a frozen shotlist), seeds as strings. */
  readJson<T = unknown>(ep: string, path: string): Promise<T>;
  render(req: RenderRequest): Promise<RenderResult>;
  cancel(take: TakeRef): Promise<CancelResult>;
  /** POST /seriesmith/discard: move a take's files to `_trash/` (409 while queued). */
  discard(take: TakeRef): Promise<DiscardResult>;
  pick(req: PickRequest): Promise<{ cut: CutFile }>;
  putCut(ep: string, pass: Pass, entries: CutEntry[]): Promise<{ cut: CutFile }>;
  /** GET /seriesmith/mix: the pass's mix, the series config's sound defaults under it, and the defaults. */
  getMix(ep: string, pass: Pass): Promise<MixResult>;
  /** PUT /seriesmith/mix: replace the pass's mix; answers it as stored (defaults dropped). */
  putMix(ep: string, pass: Pass, mix: Mix): Promise<{ mix: Mix }>;
  /** GET /seriesmith/mix/duck: how much someone is speaking, 0..1 per `step` seconds of the cut (Play all ducks with it). */
  getMixDuck(ep: string, pass: Pass): Promise<{ step: number; curve: number[] }>;
  /** GET /seriesmith/mix/beats: each music item's beat grid and the recording's (the timeline snaps trims to them). */
  getMixBeats?(ep: string, pass: Pass): Promise<MixBeats>;
  /** GET /seriesmith/ambience: every place's ambience bed (a ref each), without its takes. */
  ambience?(ep: string): Promise<{ beds: AmbienceBed[]; target: string | null }>;
  /** GET /seriesmith/refs/one: one ref with its takes (an ambience bed's row, when it opens). */
  refsOne?(ep: string, ref: string): Promise<Ref>;
  /** GET /seriesmith/fx: one shot's effects takes with stale state (fetched when its menu opens). */
  fxTakes?(ep: string, pass: Pass, shot: string): Promise<FxShot>;
  /** GET /seriesmith/fx/shots: the shots with effects takes in the pass (the Refs tab's Effects). */
  fxShots?(ep: string, pass: Pass): Promise<{ shots: FxShotSummary[] }>;
  /** POST /seriesmith/fx/render: effects for those shots from the cut's takes, on the queue. */
  renderFx?(req: { ep: string; pass: Pass; shots: string[]; target?: string | null; n?: number }): Promise<{
    queued: { shot: string; take: number; job: string; seed: number; target: string }[]; skipped: { shot: string; why: string }[] }>;
  /** POST /seriesmith/voices: the cut's takes split into their voice stems, on the queue (shots: default the whole cut). */
  makeVoices?(req: { ep: string; pass: Pass; shots?: string[]; redo?: boolean }): Promise<{
    queued: { shot: string; take: number; job: string }[]; skipped: { shot: string; why: string }[] }>;
  /** POST /seriesmith/fx/pick: a shot's effects take into the pass's mix (null: out). */
  pickFx?(req: { ep: string; pass: Pass; shot: string; take: number | null }): Promise<{ mix: Mix }>;
  /** GET /seriesmith/titles: the intro and outro a master puts around the episode, and its title. */
  getTitles?(ep: string): Promise<TitlesInfo>;
  /** GET /seriesmith/fonts: the server's font files, and (with `font`) the file that name finds. */
  getFonts?(ep: string | null, font?: string): Promise<FontsInfo>;
  /** GET /seriesmith/sound/gallery: the gallery's Sound tab, every take of the episode's sound. */
  soundGallery?(ep: string, pass: Pass): Promise<SoundListing>;
  /** GET /seriesmith/sound/gallery/take: what one sound take was made with (fetched when it opens). */
  soundTake?(ep: string, pass: Pass, kind: SoundKind, id: string, take: number): Promise<SoundTakeDetail>;
  /** GET /seriesmith/cold-open: the cold open against the pass's cut (where a master's intro goes). */
  getColdOpen?(ep: string, pass: Pass): Promise<ColdOpenState>;
  /** PUT /seriesmith/cold-open: the cold open marked in the script as the cut has it, every shot up to `end`
   * (null: none); a history copy of the script kept, and rebuilt. */
  putColdOpen?(ep: string, pass: Pass, end: string | null): Promise<ColdOpenState & { changed: boolean }>;
  /** docs/SPLITTING.md: a shot in two at a frame of its take, two merged, either undone */
  splitShot?(req: { ep: string; pass: Pass; shot: string; frame: number; base_hash: string }): Promise<SplitAnswer>;
  mergeShot?(req: { ep: string; pass: Pass; shot: string; base_hash: string; next?: string }): Promise<MergeAnswer>;
  splitUndo?(req: { ep: string; token: string; redo?: boolean }): Promise<SplitAnswer | MergeAnswer | { undone: string }>;
  words?(ep: string, pass: Pass): Promise<{ words: CutWord[] }>;
  /** GET /seriesmith/cues: the episode's music cues, each its spec and take counts; with
   * `pass`, each planned against that pass's cut too (its tempo, the take in the mix, what's stale). */
  cues(ep: string, pass?: Pass): Promise<{ cues: CueSummary[]; unreadable?: { id: string; error: string }[] }>;
  /** GET /seriesmith/cue: a cue's spec, its plan against the pass's cut, its takes best first. */
  getCue(ep: string, pass: Pass, cue: string): Promise<CueResult>;
  /** PUT /seriesmith/cue: write a cue's spec; answers it as stored. */
  putCue(ep: string, cue: CueSpec): Promise<{ spec: CueSpec }>;
  /** DELETE /seriesmith/cue: the cue's folder (spec, takes) moved to the episode's _history/,
   * its items taken out of every pass's mix; 409 while a take of it is on the queue. */
  deleteCue(ep: string, cue: string): Promise<{ cue: string; moved_to: string; takes: number; mixes: Pass[] }>;
  /** POST /seriesmith/cue/render: queue `takes` takes (absent: its model's preset's). */
  renderCue(req: { ep: string; pass: Pass; cue: string; takes?: number; backend?: string | null }): Promise<{ queued: { take: number; job: string; seed: number }[] }>;
  /** POST /seriesmith/cue/pick: a take as the cue's item on the music track (gain: fit its level to the arc). */
  pickCue(req: { ep: string; pass: Pass; cue: string; take: number; gain?: boolean }): Promise<{ mix: Mix }>;
  /** POST /seriesmith/cue/theme: a finished take made a series theme (`sound.themes.<name>`), written
   * into the series config of this episode and (everywhere, the default) every episode beside it. */
  pinCueTheme(req: { ep: string; cue: string; take: number; name: string; role?: string | null; words?: string | null; for?: string[] | null; everywhere?: boolean }):
    Promise<{ theme: { name: string; ep: string; cue: string; take: number; role?: string; words?: string }; written: string[]; same: string[] }>;
  /** POST /seriesmith/cue/number: a finished take as a musical number, an episode of its own beside this one
   * (docs/MUSICAL_NUMBERS.md "Made from a take"): the take its recording, a held stand-in per section. */
  makeNumber?(req: { ep: string; cue: string; take: number; name: string; singer?: string | null; place: string; title?: string | null }):
    Promise<{ ep: string; name: string; shots: number; sections: { name: string; start: number; seconds: number }[]; recording: string; seconds: number }>;
  /** GET /seriesmith/structures: the story structures with a Music table, each with its beats' names. */
  structures(): Promise<{ structures: { id: string; name: string; beats: string[]; own?: boolean }[]; own_file?: string }>;
  /** POST /seriesmith/structures/own: a story structure of your own, for every show on this machine. */
  saveStructure(req: { name: string; beats: OwnBeat[]; replace?: boolean }): Promise<{ own_file: string }>;
  /** DELETE /seriesmith/structures/own */
  deleteStructure(name: string): Promise<{ own_file: string }>;
  /** GET /seriesmith/storyboard/block: a structure and a duration, in seconds, as shots per beat. */
  storyboardBlock(structure: string, duration: number, shot?: number): Promise<StoryboardBlock>;
  /** GET /seriesmith/storyboard: the episode's script against a structure's targets. */
  storyboard(ep: string, structure: string, duration: number, shot: number): Promise<StoryboardAnswer>;
  /** POST /seriesmith/storyboard/edit: 409 when the script changed since `base_hash`. */
  storyboardEdit(req: { ep: string; base_hash: string; structure: string; duration: number; shot: number } & StoryboardEdit): Promise<StoryboardAnswer>;
  /** POST /seriesmith/storyboard/sketch: first frames for shots with no picture yet. */
  storyboardSketch(req: { ep: string; shots: string[]; backend?: string }): Promise<StoryboardSketchAnswer>;
  /** POST /seriesmith/cue/draft: the first-pass score from the script's structure; written (its cues, hits and
   * the dialogue to voices only unless keep_sound) only with `write`. */
  scoreDraft(req: { ep: string; pass: Pass; write?: boolean; replace?: boolean; rendered?: boolean; keep_sound?: boolean;
    structure?: string | null; mark?: boolean }): Promise<ScoreDraftResult>;
  /** POST /seriesmith/cue/comp: a new take, take `take` with the cue's bars [a, b) from take `from`, spliced on bar lines, measured and ranked. */
  compCue(req: { ep: string; pass: Pass; cue: string; take: number; from: number; bars: [number, number] }): Promise<{ take: CueTake }>;
  /** POST /seriesmith/cue/repaint: a new take queued, take `take` with the cue's bars [a, b) made again on its own model (`fresh`: new music there), the rest kept. */
  repaintCue(req: { ep: string; pass: Pass; cue: string; take: number; bars: [number, number]; seed?: number; fresh?: boolean; backend?: string | null }): Promise<{ queued: { take: number; job: string; seed: number } }>;
  /** Phase 9b: POST /seriesmith/cut/reset: script order and/or zero trims (picks, locks, notes kept). */
  cutReset(ep: string, pass: Pass, what: CutWhat): Promise<{ cut: CutFile }>;
  /** Phase 9b: POST /seriesmith/cut/copy: one pass's order and/or trims onto the other (never picks). */
  cutCopy(ep: string, from: Pass, to: Pass, what: CutWhat): Promise<{ cut: CutFile }>;
  /** POST /seriesmith/levels: Play all's levelling, each speaking clip's change as the export's mix makes it. */
  levels(ep: string, pass: Pass, clips: LevelClip[]): Promise<{ limit_db: number; middle: number | null; gains: Record<string, number>; unmeasured: string[] }>;
  /** Phase 9b: GET /seriesmith/peaks: `bins` peaks (0..255) of a media file over start..end seconds. */
  peaks(ep: string, path: string, bins: number, start?: number | null, end?: number | null): Promise<PeaksResult>;
  /** Phase 9d: POST /seriesmith/audio/import as multipart: a media file from this
   * computer into the episode, to be one clip's audio source. Answers where it
   * landed, relative to the episode. See the contract gap above. */
  uploadClipAudio(req: ClipAudioUploadRequest, onProgress?: UploadProgress): Promise<{ path: string }>;
  putOverride(req: OverrideRequest): Promise<OverrideResult>;
  deleteOverride(ep: string, shot: string, pass?: Pass): Promise<OverrideResult>;
  assemble(ep: string, pass: Pass, partial: boolean, opts?: AssembleOptions): Promise<AssembleResult>;
  /** Phase 13: POST /seriesmith/upscale: queue upscales of final takes (409: this ComfyUI can't). */
  upscale(req: UpscaleRequest): Promise<UpscaleResult>;
  /** Phase 13: GET /seriesmith/upscale/options: pixel models and each target's latent upscale. */
  upscaleOptions(ep?: string | null): Promise<UpscaleOptions>;
  /** Phase 13e: PUT /seriesmith/upscale/recipe: one shot's upscale recipe (the
   * request's fields; null clears it) */
  /** Phase 13e: POST /seriesmith/master: plan, queue the upscales, or assemble the master */
  master(req: { ep: string; pass?: Pass; action: "plan" | "queue" | "assemble" | "prores"; conform?: boolean;
                allow_gaps?: boolean; prores?: boolean; order?: "cut" | "target";
                post?: boolean | "off" | "present" | "recipe"; audio?: "recording" }): Promise<MasterResult>;
  /** POST /seriesmith/post: queue posts (each take's fresh upscale finished: enhance, motion blur) */
  post(req: PostRequest): Promise<PostResult>;
  /** GET /seriesmith/post/options: the tiers, the blur, readiness, the episode's post recipe */
  postOptions(ep?: string | null): Promise<PostOptions>;
  /** DELETE /seriesmith/post: remove a take's post (409 while it is queued) */
  deletePost(ep: string, shot: string, take: number, pass?: Pass): Promise<{ shot: string; take: number; deleted: boolean }>;
  /** GET /seriesmith/master/job: the master being assembled (or the last one), null: none */
  masterJob(ep: string): Promise<{ job: MasterJob | null }>;
  /** Phase 13e: PUT /seriesmith/upscale/keep: mark a take's upscale Keep, or clear it */
  putUpscaleKeep(ep: string, shot: string, take: number, keep: boolean, pass?: Pass): Promise<{ shot: string; take: number; keep: boolean }>;
  putUpscaleRecipe(ep: string, shot: string, recipe: Record<string, unknown> | null): Promise<{ shot: string; recipe: Record<string, unknown> | null; text: string | null }>;
  /** Phase 13: DELETE /seriesmith/upscale: remove a take's upscale (409 while it is queued). */
  deleteUpscale(ep: string, shot: string, take: number, pass?: Pass): Promise<{ shot: string; take: number; deleted: boolean }>;
  /** Folders on the ComfyUI machine; no path = the starting points. `files`
   * lists image or audio files too (for importing a ref). */
  browse(path?: string | null, files?: BrowseFiles | null): Promise<BrowseResult>;
  refs(ep: string): Promise<RefList>;
  /** URL of a ref file (live file or a candidate, `../` beside a parent-folder
   * series config); `version` busts the image cache after a re-pick. */
  refFileUrl(ep: string, path: string, version?: string | null): string;
  /** GET /seriesmith/presets: the relight and look presets the editor offers as pictures. */
  presets(): Promise<PresetList>;
  /** GET /seriesmith/presets?kind=cue: the cue window's presets ([] from a server without them). */
  cuePresets(): Promise<CuePreset[]>;
  /** A preset's sample picture (GET /seriesmith/presets/image), by the name presets gave. */
  presetImageUrl(name: string): string;
  /** POST /seriesmith/presets/own: keep one of your own looks or relights */
  presetSaveOwn(req: OwnPresetRequest): Promise<LookPreset | RelightPreset>;
  /** POST /seriesmith/presets/own/delete */
  presetDeleteOwn(req: { kind: "look" | "relight"; id: string }): Promise<{ ok: boolean }>;
  /** POST /seriesmith/presets/own/picture: its picture from your work */
  presetPicture(req: { kind: "look" | "relight"; id: string; from: PresetPictureSource }): Promise<LookPreset | RelightPreset>;
  /** the same, a picture file of yours (multipart) */
  presetPictureUpload(req: { kind: "look" | "relight"; id: string; file: Blob; name?: string }): Promise<LookPreset | RelightPreset>;
  /** POST /seriesmith/presets/own/render: its picture rendered on the sample scene */
  presetRender(req: { kind: "look" | "relight"; id: string; target: string; backend?: string }): Promise<{ ref: string; take: number }>;
  /** A picture made small (GET /seriesmith/thumb): `width` px wide, rounded up to
   * 128 / 256 / 512 / 1024. For a picture shown small; the file itself for one shown whole. */
  thumbUrl(ep: string, path: string, width: number, version?: string | null): string;
  refsGenerate(req: RefGenerateRequest): Promise<RefGenerateResult>;
  /** P5: POST /seriesmith/refs/tour, a camera tour of a location (answers once queued) */
  refsTour(req: { ep: string; ref: string; move: string; seconds?: number; count?: number }): Promise<{ queued: { tour: number; comfy_prompt_id: string }[] }>;
  /** P5: POST /seriesmith/refs/copy-take, a finished take copied into another ref as a candidate */
  refsCopyTake(req: { ep: string; ref: string; view?: string | null; take: number; to: string }): Promise<RefTake>;
  /** POST /seriesmith/refs/relight: a sequence relight (relit locations, their edits queued) */
  refsRelight(req: RelightRequest): Promise<RelightResult>;
  /** crops' pictures upscaled: queued on the local backend (plates.py) */
  refsUpscaleCrop(req: { ep: string; crops?: string[]; all?: boolean; redo?: boolean; model?: string; creativity?: number }): Promise<{ queued: { id: string; job: string }[]; skipped: { id: string; why: string }[] }>;
  /** P5: POST /seriesmith/refs/tour-frame, any moment of a finished tour as a hold */
  refsTourFrame(req: { ep: string; ref: string; tour: number; seconds: number }): Promise<RefTake>;
  /** POST /seriesmith/refs/tour-upscale: a hold redrawn at twice its size on H3, as a new hold */
  refsTourUpscale(req: { ep: string; ref: string; take: number }): Promise<RefTake>;
  /** POST /seriesmith/refs/generate-missing: one candidate for every missing series
   * ref, and every needed keyframe filled (continuity, a still, or the script's file). */
  refsGenerateMissing(req: RefGenerateMissingRequest): Promise<RefGenerateMissingResult>;
  /** PUT /seriesmith/refs/pick. Phase 9c-B: picking a voice may write the series
   * config's `voice_sample` (`series_changed: true` in the answer). */
  refsPick(req: RefPickRequest): Promise<RefPickResult>;
  refsImport(req: RefImportRequest): Promise<ImportedTake>;
  /** POST /seriesmith/refs/import as multipart (drag and drop, a file picker), with
   * upload progress where the transport can report it. */
  refsUpload(req: RefUploadRequest, onProgress?: UploadProgress): Promise<ImportedTake>;
  /** GET /seriesmith/mcp: how an LLM client starts this install's MCP server, talking
   * to the server on `port` (the one this page reached). */
  mcpLaunch(port: string | null): Promise<McpLaunch>;
  /** POST /seriesmith/take/import: a video on the server's machine as a shot's take. */
  importTake(req: TakeImportRequest): Promise<ImportedShotTake>;
  /** POST /seriesmith/series/rename: an entry's id, while nothing names it. */
  renameEntry(req: { ep: string; id: string; to: string }): Promise<{ id: string; build: BuildResult | null }>;
  /** POST /seriesmith/take/import as multipart (a dropped or picked file), with progress. */
  uploadTake(req: TakeUploadRequest, onProgress?: UploadProgress): Promise<ImportedShotTake>;
  /** POST /seriesmith/take/copy: another shot's take copied in (the gallery's drag). */
  copyTake(req: TakeCopyRequest): Promise<ImportedShotTake>;
  /** POST /seriesmith/color/match: the colour bringing clips in line with `base`
   * (default: the rest of its sequence), worked out, not written. */
  colorMatch(ep: string, pass: Pass, base: string, shots?: string[], by?: MatchBy): Promise<ColorMatch>;
  /** POST /seriesmith/color/measure: the look of each of the cut's takes that has none yet. */
  colorMeasure(ep: string, pass: Pass): Promise<{ measured: string[]; had: number }>;
  // ---- P10: a pass's issues (the notepad) ----
  /** GET /seriesmith/issues: what was noted for a pass, each with `addressed`. */
  issues(ep: string, pass?: Pass | null): Promise<Issue[]>;
  /** POST /seriesmith/issues: note what is wrong with a shot as it was rendered. */
  addIssue(req: IssueAddRequest): Promise<Issue>;
  /** DELETE /seriesmith/issues: drop one by id. */
  resolveIssue(ep: string, id: string): Promise<Issue[]>;
  /** DELETE /seriesmith/issues?clear=1: empty a pass, or only what has been addressed. */
  clearIssues(ep: string, pass?: Pass | null, addressedOnly?: boolean): Promise<Issue[]>;
  /** GET /seriesmith/issues/export: the markdown to hand to an assistant. */
  exportIssues(ep: string, pass?: Pass | null): Promise<string>;
  /** GET /seriesmith/issues/categories: what a note can be filed as, in order. */
  issueCategories(): Promise<IssueCategory[]>;
  /** P8: POST /seriesmith/refs/match -- which slot each file name means. Read-only,
   * names only (no file bodies), so the table can be shown before anything is sent. */
  refsMatch(ep: string, names: string[]): Promise<RefMatchResult>;
  /** POST /seriesmith/refs/discard: move a candidate to `_trash/`; its pick is cleared.
   * Returns the ref as `refs` lists it. */
  refsDiscard(req: RefDiscardRequest): Promise<Ref>;
  /** A shot's first / last keyframe from a frame of a video take (continuity);
   * returns the keyframe ref as `refs` lists it. */
  refsKeyframe(req: RefKeyframeRequest): Promise<Ref>;
  /** POST /seriesmith/frame/save: a frame of a take kept as a picture in the episode's refs/stills/. */
  frameSave(req: FrameSaveRequest): Promise<FrameSaved>;
  /** POST /seriesmith/hold/voice: a held shot's lines voiced on a voice model (the episode's when
   * unset), then the picture held over them, the voice as it came. A model on a provider is paid:
   * 409 with `chars` until `confirm_chars` says them. */
  holdVoice(req: { ep: string; pass: Pass; shot: string; model?: string | null; confirm_chars?: number; backend?: string | null }): Promise<{ voice: "dub" | "lines"; model: string; queued: unknown[]; steps: string[] }>;
  /** POST /seriesmith/render/fallback: the take's shot on its target's fallback (FL2VA) from a first frame. */
  renderFallback(req: { ep: string; pass: Pass; shot: string; take: number; backend?: string | null }): Promise<{ did: string; frame: string | null; target: string | null; lines: string[] }>;
  /** DELETE /seriesmith/refs/pick: unpick a ref (its live file is removed; its takes
   * stay). For a keyframe this is Clear: the shot renders without one. */
  refsUnpick(ep: string, ref: string, view?: string | null): Promise<Ref>;
  /** PUT /seriesmith/refs/defaults: the episode's ref targets (null clears one; a
   * key left out is kept). `voice_target` is an audio target (Phase 9c-B). */
  putRefDefaults(ep: string, fields: RefDefaultFields): Promise<{ defaults: RefDefaults }>;
  /** POST /seriesmith/refs/voice-from-take: a span of a take's sound as a voice candidate. */
  refsVoiceFromTake(req: VoiceFromTakeRequest): Promise<VoiceFromTakeResult>;
  /** Phase 9c-A: GET /seriesmith/align/ready: what align needs, and in which Python. */
  alignReady(): Promise<AlignReady>;
  /** POST /seriesmith/track: attach a recording by its path on the ComfyUI machine. */
  attachTrack(ep: string, sourcePath: string, pass?: Pass): Promise<TrackResult>;
  /** POST /seriesmith/track as multipart: upload a recording from this computer. */
  uploadTrack(req: TrackUploadRequest, onProgress?: UploadProgress): Promise<TrackResult>;
  /** POST /seriesmith/track `{track: null}`: forget the recording (the file stays). */
  clearTrack(ep: string, pass?: Pass): Promise<TrackResult>;
  /** POST /seriesmith/align: run align (a 409's ApiError.data is an AlignMissing). */
  align(req: AlignRequest): Promise<AlignResult | { job: AlignJob }>;
  /** POST /seriesmith/vocals: make the recording's vocal stem (queued on local ComfyUI). */
  makeVocals(ep: string, redo?: boolean): Promise<VocalsResult>;
  /** POST /seriesmith/track/dub_from: where each dub shot's window is cut from. */
  setDubFrom(ep: string, dubFrom: "recording" | "vocals", pass?: Pass): Promise<TrackResult>;
  /** GET /seriesmith/align/job: the episode's align on the queue (or the last one), null: none */
  alignJob(ep: string): Promise<{ job: AlignJob | null }>;
  putRefOverride(req: RefOverrideRequest): Promise<{ override: RefOverrideResult }>;
  deleteRefOverride(ep: string, ref: string, view?: string | null): Promise<{ override: RefOverrideResult }>;
  /** ComfyUI's own lists (not seriesmith routes). */
  models(): Promise<string[]>;
  loras(): Promise<string[]>;
  comfyQueue(): Promise<ComfyQueue>;
  /** Phase 7: every target (video and image), for the target picker. A kind
   * filters; `ready: true` asks for each target's `readiness` (`?ready=1`). */
  targets(opts?: TargetKind | TargetsQuery): Promise<TargetList>;
  /** PUT /seriesmith/episode-target: the episode's default target; null clears it
   * (back to series.json's). */
  putEpisodeTarget(ep: string, target: string | null): Promise<EpisodeTargetResult>;
  /** What a shot can be dubbed to: its track's window, its dub tracks, its takes with sound. */
  dubs(ep: string, shot: string): Promise<DubSources>;
  /** Set shots' sound (null: back to the script's). */
  putSound(ep: string, shots: string[], sound: ShotSound | null): Promise<{ shots: string[]; sound: ShotSound | null }>;
  /** Phase 11: copy a target's repo workflow into ComfyUI's saved workflows, to
   * edit it on the canvas. Its renders use that copy from then on. 409
   * (ApiError) when one of that name is already saved and `overwrite` is off. */
  installWorkflow(target: string, opts?: { name?: string; overwrite?: boolean }): Promise<WorkflowInstallResult>;
  /** Phase 11: delete that saved copy, so the target renders the repo's again. */
  revertWorkflow(target: string, name?: string): Promise<WorkflowInstallResult>;
  /** Phase 12b: the workflows saved in this ComfyUI, for the target wizard. */
  workflows(): Promise<WorkflowFile[]>;
  /** Phase 12b: propose the target.json for one workflow. Read-only. */
  inspectTarget(req: { ep?: string | null; workflow?: string; graph?: unknown; id?: string; label?: string; kind?: "auto" | "video" | "image" }): Promise<TargetProposal>;
  /** A Comfy Router model proposed as a target, from its published schema. */
  routerInspect(req: { model: string; ep?: string | null }): Promise<RouterProposal>;
  /** Phase 12b: save a show's own target (validated first; 400 lists every problem). */
  saveCustomTarget(ep: string, target: Record<string, unknown>, opts?: { scope?: "show" | "user"; limits?: Partial<Limits> | null }): Promise<CustomTargetResult>;
  /** PUT /seriesmith/targets/limits: null puts a built-in back as shipped */
  putTargetLimits(ep: string | null, id: string, limits: Partial<Limits> | null): Promise<{ ok: boolean; id: string; path: string; target: Target }>;
  routerModels(ep: string | null): Promise<{ models: RouterCatalogModel[] }>;
  routerDryRun(req: { ep: string; target: Record<string, unknown> | string; limits?: Partial<Limits> | null; shot?: string | null; pass?: string; ref?: string | null; view?: string | null }): Promise<RouterDryRun>;
  /** What a model's prompt comes to on a shot, with the templates as they stand. Nothing is saved or sent. */
  promptPreview(req: { ep: string; id?: string; target?: Record<string, unknown>; limits?: Record<string, unknown>; shot?: string | null; ref?: string | null; pass?: string; template?: string; request?: string; inputs?: Record<string, unknown>; arguments?: Record<string, unknown>; required?: string[]; count?: boolean }): Promise<PromptPreview>;
  /** Save how a model's prompt is written and where its values go, for this show; empty goes back to the model's own. */
  putTargetPrompt(ep: string, id: string, template: string, request: string, inputs?: Record<string, unknown>, args?: Record<string, unknown>): Promise<{ ok: boolean; id: string; path: string; changed: boolean }>;
  providers(): Promise<{ providers: ProviderRow[] }>;
  /** `key_dropped`: the definition sends the key to hosts the saved one didn't, so the saved key was removed */
  putProvider(definition: Record<string, unknown>): Promise<{ ok: boolean; id: string; key_dropped?: boolean; providers: ProviderRow[] }>;
  /** Write-only: null removes it. */
  putProviderKey(id: string, key: string | null): Promise<{ ok: boolean; id: string; providers: ProviderRow[] }>;
  draftProvider(req: { text?: string; answer?: string; poll?: string; poll_answer?: string; path?: string; form?: Record<string, unknown> }): Promise<ProviderDraft>;
  /** One read that starts nothing. The key isn't kept. */
  checkProvider(definition: Record<string, unknown>, key: string): Promise<{ reached: boolean; key_ok: boolean; proves_key?: boolean; status: number | null; says: string }>;
  readProviderSpec(req: { service: string; model: string; kind?: string; text: string; path?: string }): Promise<ProviderSpecRead>;
  /** What an episode's lines are, and what generating them would make: costs nothing. */
  lines(ep: string, target?: string | null): Promise<LinesPlan>;
  /** Paid: `confirm_chars` is the total the person was shown. */
  generateLines(req: { ep: string; confirm_chars: number; lines?: string[]; who?: string; target?: string; retry?: { tries: number; paid?: boolean } }): Promise<{ queued: { line: string; take: number; job: string }[]; errors: { line: string; error: string }[] }>;
  /** A character's whole file, cut into a take per line: costs nothing but Whisper. */
  characterLines(ep: string, who: string, file: File): Promise<{ job: unknown }>;
  pickLine(ep: string, line: string, take: number): Promise<{ ok: boolean }>;
  /** Line a shot's dub up with the take the cut plays: Whisper hears both, nothing is rendered. */
  lineUpSound(ep: string, pass: Pass, shot: string): Promise<{ job: unknown }>;
  /** A take rendered to its dub: the cut plays the dub, or what the model gave back. */
  setDubModelSound(ep: string, shot: string, on: boolean): Promise<{ ok: boolean; on: boolean }>;
  /** How far a shot's dub is slid in the cut, in seconds. */
  setSoundOffset(ep: string, shot: string, offset: number): Promise<{ ok: boolean; offset: number }>;
  layLines(ep: string): Promise<{ path: string; seconds: number; lines: number; timed: boolean; notes: string[] }>;
  /** A provider's speakers: one read that costs nothing. */
  providerVoices(req: { service: string; list?: string; search?: string; after?: string }): Promise<{ voices: ProviderVoice[]; next: string }>;
  /** Null `id` takes the speaker away. */
  putProviderVoice(req: { ep: string; subject: string; service: string; id: string | null; name?: string; preview?: string }): Promise<{ ok: boolean; changed: boolean }>;
  /** The fields a Router model's schema has (free, kept an hour). */
  modelSchema(model: string): Promise<ModelSchema>;
  /** Phase 12b: remove one. */
  deleteCustomTarget(ep: string, id: string): Promise<CustomTargetResult>;
  /** Phase 12c: stop being a draft (a probe render proved it), or go back to one. */
  setTargetDraft(ep: string, id: string, draft: boolean): Promise<CustomTargetResult>;
  /** ComfyUI's choices for one combo widget (`/object_info/<class_type>`), or
   * null when the node or widget isn't there. */
  widgetChoices(classType: string, field: string): Promise<string[] | null>;
  /** GET /seriesmith/models: one model param's files, matching the target's family first.
   * `backend` ("cloud"): Comfy Cloud's files; none: the episode's backend (its
   * overrides, the series config), else this machine's. */
  modelFiles(target: string, param: string, ep?: string | null, backend?: string | null): Promise<ModelList>;
  /** Phase 9a: GET /seriesmith/source: the script or the series config, with its hash. */
  source(ep: string, file: SourceFile): Promise<SourceDoc>;
  /** GET /seriesmith/source?…&hash_only=1: has the file changed on disk? */
  sourceHash(ep: string, file: SourceFile): Promise<SourceHash>;
  /** POST /seriesmith/source/check: parse and check `text` without writing it. */
  checkSource(ep: string, file: SourceFile, text: string): Promise<SourceCheck>;
  /** PUT /seriesmith/source: 409 (ApiError.data = {error, hash, text}) when the file
   * changed since `base_hash`; 400 for a series config that isn't JSON. */
  putSource(req: SourceSaveRequest): Promise<SourceSaveResult>;
  /** The shot form's preview: the script with a shot as edited, compiled in memory. */
  previewShot(ep: string, pass: Pass, text: string, shot: string): Promise<ShotPreview>;
  /** GET /seriesmith/promote: what the authored files can take from the overrides. */
  promotePlan(ep: string, shot?: string | null): Promise<PromotePlan>;
  /** POST /seriesmith/promote: 409 when either file changed since the plan; 400 for
   * an id the plan (for the same `shot`) doesn't offer. */
  promote(ep: string, items: string[] | "all", hashes: PromoteHashes, shot?: string | null): Promise<PromoteResult>;
}

/** A ref override route's answer: the (effective) override values, plus `stale`. */
export type RefOverrideResult = NonNullable<RefOverrideInfo["values"]> & { stale?: boolean };

/** PUT /seriesmith/refs/defaults: any of the four; null clears one. */
export interface RefDefaultFields {
  target?: string | null;
  keyframe_target?: string | null;
  edit_target?: string | null;
  turn_target?: string | null;
  voice_target?: string | null;
}

/** mix.py's defaults, for a server that answers without them. */
export const MIX_DEFAULTS: MixResult["defaults"] = {
  tracks: ["dialogue", "effects", "ambience", "music"],
  gain_db: { dialogue: 0, effects: 0, ambience: 0, music: -12 },
  duck_db: { effects: 0, ambience: -6, music: -9 },
  duck: { threshold_db: -45, attack_ms: 60, release_ms: 450 },
  loudness: { target_lufs: -16, true_peak_db: -1 },
};

/** Phase 9d: POST /seriesmith/audio/import as multipart/form-data. */
export interface ClipAudioUploadRequest {
  ep: string;
  file: Blob;
  /** the file's name (a File has its own) */
  name?: string;
}

/** POST /seriesmith/track as multipart/form-data (drag and drop, a file picker). */
export interface TrackUploadRequest {
  ep: string;
  file: Blob;
  /** the file's name (a File has its own) */
  name?: string;
  pass?: Pass;
}

export interface TargetsQuery {
  kind?: TargetKind;
  /** ask for readiness (`?ready=1`) */
  ready?: boolean;
  /** the episode open: its show's own targets are listed too */
  ep?: string | null;
}

/** `targets("video")` and `targets({kind, ready})` both work. */
export function targetsQuery(opts?: TargetKind | TargetsQuery): TargetsQuery {
  if (!opts) return {};
  return typeof opts === "string" ? { kind: opts } : opts;
}

export class ApiError extends Error {
  /** `data`: the error response's JSON body, when it had one (a 409's `{hash, text}`). */
  constructor(message: string, public status: number, public route: string, public data?: unknown) {
    super(message);
    this.name = "ApiError";
  }
}

// ---------------------------------------------------------------------------
// seeds
// ---------------------------------------------------------------------------

const SEED_RE = /^\d{1,20}$/;

export function isSeed(s: unknown): s is Seed {
  return typeof s === "string" && SEED_RE.test(s);
}

/** A typed seed from a text field: digits only, trimmed. Throws a readable error. */
export function parseSeed(text: string): Seed {
  const s = text.trim();
  if (!SEED_RE.test(s)) throw new Error(`A seed is a whole number (digits only), not "${text}".`);
  // no leading zeros, but keep "0"
  const t = s.replace(/^0+(?=\d)/, "");
  if (BigInt(t) >= 2n ** 64n) throw new Error("That seed is larger than 64 bits.");
  return t;
}

/**
 * JSON.parse that keeps every `"seed": <integer>` as a string. The routes already
 * send strings, but files read through /seriesmith/file (frozen shotlists, sidecars)
 * are raw JSON, and JSON.parse would round a 63-bit seed to the nearest double.
 * Only matches a real key (a `"seed"` inside a JSON string has escaped quotes).
 */
export function parseJsonSeedSafe<T = unknown>(text: string): T {
  const quoted = text.replace(/("seed"\s*:\s*)(-?\d+)(?=\s*[,}\]\r\n])/g, '$1"$2"');
  return JSON.parse(quoted) as T;
}

// ---------------------------------------------------------------------------
// the HTTP client
// ---------------------------------------------------------------------------

export interface Transport {
  /** fetch a server path such as "/seriesmith/episodes" */
  fetch(path: string, init?: RequestInit): Promise<Response>;
  /** the absolute URL of a server path, for <img src> / <video src> */
  url(path: string): string;
  /** POST a multipart form with upload progress (XMLHttpRequest); without it,
   * uploads go through `fetch` and report no progress. */
  upload?(path: string, form: FormData, onProgress?: UploadProgress): Promise<{ status: number; statusText: string; text: string }>;
}

/** An XMLHttpRequest upload to `url`, for a Transport's `upload`. */
export function xhrUpload(url: string, form: FormData, onProgress?: UploadProgress): Promise<{ status: number; statusText: string; text: string }> {
  return new Promise((resolve, reject) => {
    const x = new XMLHttpRequest();
    x.open("POST", url);
    if (onProgress) x.upload.onprogress = (e) => onProgress(e.loaded, e.lengthComputable ? e.total : 0);
    x.onload = () => resolve({ status: x.status, statusText: x.statusText, text: x.responseText });
    x.onerror = () => reject(new Error("the upload didn't reach ComfyUI"));
    x.onabort = () => reject(new Error("the upload was cancelled"));
    x.send(form);
  });
}

/** The server's JSON (seeds kept as strings), or an ApiError for a failed status. */
function answer<T>(method: string, route: string, status: number, statusText: string, text: string): T {
  let data: unknown = undefined;
  if (text) {
    try {
      data = parseJsonSeedSafe(text);
    } catch {
      data = undefined;
    }
  }
  if (status < 200 || status >= 300) {
    const msg = (data && typeof data === "object" && typeof (data as { error?: unknown }).error === "string")
      ? (data as { error: string }).error
      : status === 413
        ? `The file is too big to upload (the limit is ${UPLOAD_LIMIT / 1024 / 1024} MB).`
        : status === 404 && route.startsWith("/seriesmith/") && data === undefined
          ? `${route} isn't there (HTTP 404). Is the seriesmith server up to date?`
          : `${method} ${route} failed: HTTP ${status} ${statusText}`.trim();
    throw new ApiError(msg, status, route, data);
  }
  if (data === undefined && text) {
    throw new ApiError(`${method} ${route} answered with something that isn't JSON.`, status, route);
  }
  return data as T;
}

function qs(params: Record<string, string | undefined | null>): string {
  const u = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v != null) u.set(k, v);
  return u.toString();
}

export function createHttpApi(t: Transport): Api {
  async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
    const route = path.split("?")[0];
    let res: Response;
    try {
      res = await t.fetch(path, {
        method,
        headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
        body: body !== undefined ? JSON.stringify(body) : undefined,
      });
    } catch (e) {
      throw new ApiError(`Can't reach ComfyUI (${method} ${route}): ${errText(e)}`, 0, route);
    }
    return answer<T>(method, route, res.status, res.statusText, await res.text());
  }

  const get = <T>(path: string) => call<T>("GET", path);

  /** A multipart POST (the browser sets the boundary): with progress through
   * the transport's `upload` when it has one, else plain `fetch`. */
  async function postForm<T>(path: string, form: FormData, onProgress?: UploadProgress): Promise<T> {
    const route = path.split("?")[0];
    try {
      if (t.upload) {
        const r = await t.upload(path, form, onProgress);
        return answer<T>("POST", route, r.status, r.statusText, r.text);
      }
      const res = await t.fetch(path, { method: "POST", body: form });
      return answer<T>("POST", route, res.status, res.statusText, await res.text());
    } catch (e) {
      if (e instanceof ApiError) throw e;
      throw new ApiError(`Can't reach ComfyUI (POST ${route}): ${errText(e)}`, 0, route);
    }
  }

  return {
    fetch: (path, init) => t.fetch(path, init),
    getConfig: () => get("/seriesmith/config"),
    putConfig: (roots) => call("PUT", "/seriesmith/config", { roots }),
    episodes: () => get("/seriesmith/episodes"),
    episode: (ep, pass) => get(`/seriesmith/episode?${qs({ ep, pass })}`),
    shot: (ep, pass, shot, target) => get(`/seriesmith/shot?${qs({ ep, pass, shot, target: target || undefined })}`),
    take: (ep, pass, shot, take) => get(`/seriesmith/take?${qs({ ep, pass, shot, take: String(take) })}`),
    download: (ep, paths, name) => call("POST", "/seriesmith/download", { ep, paths, ...(name ? { name } : {}) }),
    downloadUrl: (id) => t.url(`/seriesmith/download?${qs({ id })}`),
    build: (ep) => call("POST", "/seriesmith/build", { ep }),
    newEpisode: (req) => call("POST", "/seriesmith/episode/new", req),
    refsFromFrame: (req) => call("POST", "/seriesmith/refs/from-frame", req),
    refsVideo: (ep, from, onProgress) => {
      if ("source_path" in from) return call("POST", "/seriesmith/refs/video", { ep, source_path: from.source_path });
      const form = new FormData();
      form.append("ep", ep);
      const name = from.name ?? (typeof File !== "undefined" && from.file instanceof File ? from.file.name : "video.mp4");
      form.append("file", from.file, name);
      return postForm("/seriesmith/refs/video", form, onProgress);
    },
    refsVideos: (ep) => get(`/seriesmith/refs/videos?${qs({ ep })}`),
    refsOwnerTakes: (ep, ref) => get(`/seriesmith/refs/owner-takes?${qs({ ep, ref })}`),
    refsSharedTakes: (ep, ref, from) => get(`/seriesmith/refs/shared-takes?${qs({ ep, ref, from: from.join(",") })}`),
    drafts: (ep) => get(`/seriesmith/drafts?${qs({ ep })}`),
    clipsEnsure: (root) => call("POST", "/seriesmith/clips/ensure", root ? { root } : {}),
    clipsNew: (title, root) => call("POST", "/seriesmith/clips/new", root ? { title, root } : { title }),
    clipQueue: (req) => call("POST", "/seriesmith/clip/queue", req),
    episodeTemplate: (parent, show) => get(`/seriesmith/episode/new?${qs({ parent, show: show || undefined })}`),
    importSeries: (req) => call("POST", "/seriesmith/import", req),
    importXml: (req) => call("POST", "/seriesmith/import/xml", req),
    uploadXml: (req, onProgress) => {
      const form = new FormData();
      const { file, filename, ...rest } = req;
      for (const [k, v] of Object.entries(rest)) {
        if (v !== undefined && v !== null && v !== "") form.append(k, String(v));
      }
      const name = filename ?? (typeof File !== "undefined" && file instanceof File ? file.name : "edit.xml");
      form.append("file", file, name);
      return postForm("/seriesmith/import/xml", form, onProgress);
    },
    fileUrl: (ep, path) => t.url(`/seriesmith/file?${qs({ ep, path })}`),
    readJson: (ep, path) => get(`/seriesmith/file?${qs({ ep, path })}`),
    render: (req) => {
      if (req.seed !== null && !isSeed(req.seed)) {
        return Promise.reject(new Error(`Seed must be a string of digits, got ${String(req.seed)}`));
      }
      return call("POST", "/seriesmith/render", req);
    },
    cancel: (take) => call("POST", "/seriesmith/cancel", take),
    discard: ({ ep, pass, shot, take }) => call("POST", "/seriesmith/discard", { ep, shot, take, pass }),
    pick: (req) => call("PUT", "/seriesmith/pick", req),
    putCut: (ep, pass, entries) => call("PUT", "/seriesmith/cut", { ep, pass, entries }),
    getMix: async (ep, pass) => {
      const r = await get<Partial<MixResult>>(`/seriesmith/mix?${qs({ ep, pass })}`);
      // everything the server sends (places, track_list, files...), the parts the editor leans on made safe
      const { voices, ...rest } = r ?? {};
      return { ...rest, mix: r?.mix ?? {}, series: r?.series ?? {}, defaults: { ...MIX_DEFAULTS, ...(r?.defaults ?? {}) },
               beds: Array.isArray(r?.beds) ? r.beds : [], fx: Array.isArray(r?.fx) ? r.fx : [],
               ...(voices && Array.isArray(voices.shots) ? { voices } : {}) };
    },
    fxTakes: (ep, pass, shot) => get(`/seriesmith/fx?${qs({ ep, pass, shot })}`),
    fxShots: (ep, pass) => get(`/seriesmith/fx/shots?${qs({ ep, pass })}`),
    renderFx: (req) => call("POST", "/seriesmith/fx/render", req),
    pickFx: (req) => call("POST", "/seriesmith/fx/pick", req),
    makeVoices: (req) => call("POST", "/seriesmith/voices", req),
    ambience: async (ep) => {
      const r = await get<Partial<{ beds: AmbienceBed[]; target: string | null }>>(`/seriesmith/ambience?${qs({ ep })}`);
      return { beds: Array.isArray(r?.beds) ? r.beds : [], target: r?.target ?? null };
    },
    refsOne: (ep, ref) => get(`/seriesmith/refs/one?${qs({ ep, ref })}`),
    putMix: (ep, pass, mix) => call("PUT", "/seriesmith/mix", { ep, pass, mix }),
    getMixDuck: async (ep, pass) => {
      const r = await get<Partial<{ step: number; curve: number[] }>>(`/seriesmith/mix/duck?${qs({ ep, pass })}`);
      return { step: typeof r?.step === "number" && r.step > 0 ? r.step : 0.05, curve: Array.isArray(r?.curve) ? r.curve : [] };
    },
    getMixBeats: async (ep, pass) => {
      const r = await get<Partial<MixBeats>>(`/seriesmith/mix/beats?${qs({ ep, pass })}`);
      return { items: Array.isArray(r?.items) ? r.items : [], recording: r?.recording ?? null };
    },
    getColdOpen: async (ep, pass) => {
      const r = await get<Partial<ColdOpenState>>(`/seriesmith/cold-open?${qs({ ep, pass })}`);
      return { shots: Array.isArray(r?.shots) ? r.shots : [], end: r?.end ?? null, frame: r?.frame ?? null,
               seconds: r?.seconds ?? null, gaps: Array.isArray(r?.gaps) ? r.gaps : [], error: r?.error ?? null,
               marked: Array.isArray(r?.marked) ? r.marked : [], crossing: Array.isArray(r?.crossing) ? r.crossing : [] };
    },
    getTitles: (ep) => get<TitlesInfo>(`/seriesmith/titles?${qs({ ep })}`),
    getFonts: (ep, font) => get<FontsInfo>(`/seriesmith/fonts?${qs({ ep, font })}`),
    soundGallery: async (ep, pass) => {
      const r = await get<Partial<SoundListing>>(`/seriesmith/sound/gallery?${qs({ ep, pass })}`);
      return { sections: Array.isArray(r?.sections) ? r.sections : [], errors: Array.isArray(r?.errors) ? r.errors : [] };
    },
    soundTake: (ep, pass, kind, id, take) => get<SoundTakeDetail>(`/seriesmith/sound/gallery/take?${qs({ ep, pass, kind, id, take: String(take) })}`),
    putColdOpen: (ep, pass, end) => call("PUT", "/seriesmith/cold-open", { ep, pass, end }),
    splitShot: (req) => call("POST", "/seriesmith/shot/split", req),
    mergeShot: (req) => call("POST", "/seriesmith/shot/merge", req),
    splitUndo: (req) => call("POST", "/seriesmith/shot/split/undo", req),
    words: (ep, pass) => get<{ words: CutWord[] }>(`/seriesmith/words?${qs({ ep, pass })}`),
    cues: async (ep, pass) => {
      const r = await get<Partial<{ cues: CueSummary[]; unreadable: { id: string; error: string }[] }>>(`/seriesmith/cues?${qs(pass ? { ep, pass } : { ep })}`);
      return { cues: Array.isArray(r?.cues) ? r.cues : [], unreadable: Array.isArray(r?.unreadable) ? r.unreadable : [] };
    },
    getCue: async (ep, pass, cue) => {
      const r = await get<Partial<CueResult> & { spec: CueSpec }>(`/seriesmith/cue?${qs({ ep, pass, cue })}`);
      return { spec: r.spec, plan: r.plan ?? null, plan_error: r.plan_error ?? null, takes: Array.isArray(r.takes) ? r.takes : [] };
    },
    putCue: (ep, cue) => call("PUT", "/seriesmith/cue", { ep, cue }),
    deleteCue: (ep, cue) => call("DELETE", `/seriesmith/cue?${qs({ ep, cue })}`),
    renderCue: (req) => call("POST", "/seriesmith/cue/render", req),
    pickCue: (req) => call("POST", "/seriesmith/cue/pick", req),
    pinCueTheme: (req) => call("POST", "/seriesmith/cue/theme", req),
    makeNumber: (req) => call("POST", "/seriesmith/cue/number", req),
    scoreDraft: (req) => call("POST", "/seriesmith/cue/draft", req),
    structures: () => get("/seriesmith/structures"),
    saveStructure: (req) => call("POST", "/seriesmith/structures/own", req),
    deleteStructure: (name) => call("DELETE", `/seriesmith/structures/own?${qs({ name })}`),
    storyboard: (ep, structure, duration, shot) => get(`/seriesmith/storyboard?${qs({ ep, structure, duration: String(duration), shot: String(shot) })}`),
    storyboardEdit: (req) => call("POST", "/seriesmith/storyboard/edit", req),
    storyboardSketch: (req) => call("POST", "/seriesmith/storyboard/sketch", req),
    storyboardBlock: (structure, duration, shot) => get(`/seriesmith/storyboard/block?${qs({ structure, duration: String(duration), shot: shot === undefined ? undefined : String(shot) })}`),
    compCue: (req) => call("POST", "/seriesmith/cue/comp", req),
    repaintCue: (req) => call("POST", "/seriesmith/cue/repaint", req),
    cutReset: (ep, pass, what) => call("POST", "/seriesmith/cut/reset", { ep, pass, what }),
    cutCopy: (ep, from, to, what) => call("POST", "/seriesmith/cut/copy", { ep, from, to, what }),
    levels: async (ep, pass, clips) => {
      const r = await call<{ limit_db?: unknown; middle?: unknown; gains?: unknown; unmeasured?: unknown }>(
        "POST", "/seriesmith/levels", { ep, pass, clips });
      const gains: Record<string, number> = {};
      if (r?.gains && typeof r.gains === "object") {
        for (const [k, v] of Object.entries(r.gains as Record<string, unknown>)) if (typeof v === "number" && Number.isFinite(v)) gains[k] = v;
      }
      return { limit_db: typeof r?.limit_db === "number" ? r.limit_db : 0, middle: typeof r?.middle === "number" ? r.middle : null,
               gains, unmeasured: Array.isArray(r?.unmeasured) ? r.unmeasured.filter((x): x is string => typeof x === "string") : [] };
    },
    peaks: async (ep, path, bins, start, end) => {
      const n = Math.max(1, Math.round(bins));
      const r = await get<Partial<PeaksResult>>(`/seriesmith/peaks?${qs({
        ep, path, bins: String(n),
        start: start != null && Number.isFinite(start) ? String(round6(start)) : undefined,
        end: end != null && Number.isFinite(end) ? String(round6(end)) : undefined,
      })}`);
      const peaks = Array.isArray(r?.peaks) ? r.peaks.map((x) => (typeof x === "number" && Number.isFinite(x) ? x : 0)) : [];
      return {
        duration: typeof r?.duration === "number" ? r.duration : 0, bins: peaks.length, peaks, silent: !!r?.silent,
        start: typeof r?.start === "number" ? r.start : null, end: typeof r?.end === "number" ? r.end : null,
      };
    },
    uploadClipAudio: (req, onProgress) => {
      const form = new FormData();
      form.append("ep", req.ep);
      const name = req.name ?? (typeof File !== "undefined" && req.file instanceof File ? req.file.name : "audio.wav");
      form.append("file", req.file, name);
      return postForm("/seriesmith/audio/import", form, onProgress);
    },
    putOverride: (req) => {
      const s = req.fields.seed;
      if (s !== undefined && s !== null && !isSeed(s)) {
        return Promise.reject(new Error(`Seed must be a string of digits, got ${String(s)}`));
      }
      return call("PUT", "/seriesmith/override", req);
    },
    deleteOverride: (ep, shot, pass) => call("DELETE", `/seriesmith/override?${qs({ ep, shot, pass })}`),
    assemble: (ep, pass, partial, opts) => call("POST", "/seriesmith/assemble", {
      ep, pass, partial,
      // only when set: older servers don't know them
      ...(opts?.upscaled ? { upscaled: true } : {}),
      ...(opts?.size ? { size: opts.size } : {}),
      ...(opts?.publish ? { publish: true } : {}),
      ...(opts?.xml ? { xml: true } : {}),
      ...(opts?.audio ? { audio: opts.audio } : {}),
    }),
    upscale: (req) => call("POST", "/seriesmith/upscale", req),
    upscaleOptions: (ep) => get(`/seriesmith/upscale/options${ep ? `?${qs({ ep })}` : ""}`),
    master: (req) => call("POST", "/seriesmith/master", req),
    post: (req) => call("POST", "/seriesmith/post", req),
    postOptions: (ep) => get(`/seriesmith/post/options${ep ? `?${qs({ ep })}` : ""}`),
    deletePost: (ep, shot, take, pass) => call("DELETE", `/seriesmith/post?${qs({ ep, shot, take: String(take), pass })}`),
    masterJob: (ep) => get(`/seriesmith/master/job?${qs({ ep })}`),
    putUpscaleKeep: (ep, shot, take, keep, pass) => call("PUT", "/seriesmith/upscale/keep", { ep, shot, take, keep, ...(pass ? { pass } : {}) }),
    putUpscaleRecipe: (ep, shot, recipe) => call("PUT", "/seriesmith/upscale/recipe", { ep, shot, recipe }),
    deleteUpscale: (ep, shot, take, pass) => call("DELETE", `/seriesmith/upscale?${qs({ ep, shot, take: String(take), pass })}`),
    browse: (path, files) => get(`/seriesmith/browse?${qs({ path: path || undefined, files: files || undefined })}`),
    refs: (ep) => get(`/seriesmith/refs?${qs({ ep })}`),
    refFileUrl: (ep, path, version) => t.url(`/seriesmith/file?${qs({ ep, path, v: version || undefined })}`),
    presets: async () => {
      const r = await get<Partial<PresetList>>("/seriesmith/presets");
      const list = <T,>(v: T[] | undefined) => (Array.isArray(v) ? v : []);
      return { relight: list(r?.relight), look: list(r?.look), framing: list(r?.framing), camera: list(r?.camera),
        look_builder: list(r?.look_builder) };
    },
    cuePresets: async () => {
      const r = await get<{ cue?: CuePreset[] }>("/seriesmith/presets?kind=cue");
      return Array.isArray(r?.cue) ? r.cue : [];
    },
    presetImageUrl: (name) => t.url(`/seriesmith/presets/image?${qs({ name })}`),
    presetSaveOwn: (req) => call("POST", "/seriesmith/presets/own", req),
    presetDeleteOwn: (req) => call("POST", "/seriesmith/presets/own/delete", req),
    presetPicture: (req) => call("POST", "/seriesmith/presets/own/picture", req),
    presetPictureUpload: (req) => {
      const form = new FormData();
      form.append("kind", req.kind);
      form.append("id", req.id);
      const name = req.name ?? (typeof File !== "undefined" && req.file instanceof File ? req.file.name : "picture.png");
      form.append("file", req.file, name);
      return postForm("/seriesmith/presets/own/picture", form);
    },
    presetRender: (req) => call("POST", "/seriesmith/presets/own/render", req),
    thumbUrl: (ep, path, width, version) => t.url(`/seriesmith/thumb?${qs({ ep, path, w: String(Math.round(width)), v: version || undefined })}`),
    refsGenerate: (req) => {
      if (req.seed !== null && !isSeed(req.seed)) {
        return Promise.reject(new Error(`Seed must be a string of digits, got ${String(req.seed)}`));
      }
      // `target` and `seconds` only when set (an older server may reject an
      // unknown field's null, and `seconds` is 400 on anything but a voice ref)
      const { target, seconds, ...rest } = req;
      const body: Record<string, unknown> = { ...rest };
      if (target) body.target = target;
      if (seconds != null) body.seconds = seconds;
      return call("POST", "/seriesmith/refs/generate", body);
    },
    refsTour: (req) => call("POST", "/seriesmith/refs/tour", req),
    refsCopyTake: (req) => call("POST", "/seriesmith/refs/copy-take", req),
    refsRelight: (req) => call("POST", "/seriesmith/refs/relight", req),
    refsUpscaleCrop: (req) => call("POST", "/seriesmith/refs/upscale-crop", req),
    refsTourFrame: (req) => call("POST", "/seriesmith/refs/tour-frame", req),
    refsTourUpscale: (req) => call("POST", "/seriesmith/refs/tour-upscale", req),
    refsGenerateMissing: (req) => {
      // only what's set: the server's defaults apply to the rest
      const body: Record<string, unknown> = { ep: req.ep };
      for (const k of ["pass", "kinds", "target", "keyframe_target", "backend"] as const) if (req[k] != null) body[k] = req[k];
      if (req.dry_run) body.dry_run = true;
      if (req.unused) body.unused = true;
      return call("POST", "/seriesmith/refs/generate-missing", body);
    },
    refsPick: (req) => call("PUT", "/seriesmith/refs/pick", req),
    refsVoiceFromTake: (req) => call("POST", "/seriesmith/refs/voice-from-take", req),
    alignReady: async () => {
      const r = await get<Partial<AlignReady>>("/seriesmith/align/ready");
      return {
        ready: !!r?.ready,
        ffmpeg: r?.ffmpeg ?? null,
        missing: Array.isArray(r?.missing) ? r.missing.filter((x): x is string => typeof x === "string") : [],
        python: r?.python ?? "",
        install: r?.install ?? "",
        ...(r?.ffmpeg_hint ? { ffmpeg_hint: r.ffmpeg_hint } : {}),
        ...(r?.packages ? { packages: r.packages } : {}),
        ...(r?.models ? { models: r.models } : {}),
      };
    },
    attachTrack: (ep, sourcePath, pass) =>
      call("POST", "/seriesmith/track", pass ? { ep, source_path: sourcePath, pass } : { ep, source_path: sourcePath }),
    uploadTrack: (req, onProgress) => {
      const form = new FormData();
      form.append("ep", req.ep);
      if (req.pass) form.append("pass", req.pass);
      const name = req.name ?? (typeof File !== "undefined" && req.file instanceof File ? req.file.name : "recording.wav");
      form.append("file", req.file, name);
      return postForm("/seriesmith/track", form, onProgress);
    },
    clearTrack: (ep, pass) => call("POST", "/seriesmith/track", pass ? { ep, track: null, pass } : { ep, track: null }),
    align: (req) => {
      // only what's set: the server's own defaults (snap true, dry_run false) apply
      const body: Record<string, unknown> = { ep: req.ep };
      if (req.track) body.track = req.track;
      if (req.model) body.model = req.model;
      if (req.snap === false) body.snap = false;
      if (req.dry_run) body.dry_run = true;
      if (req.vocals) body.vocals = true;
      if (req.pass) body.pass = req.pass;
      return call("POST", "/seriesmith/align", body);
    },
    makeVocals: (ep, redo) => call("POST", "/seriesmith/vocals", redo ? { ep, redo: true } : { ep }),
    setDubFrom: (ep, dubFrom, pass) => call("POST", "/seriesmith/track/dub_from", pass ? { ep, dub_from: dubFrom, pass } : { ep, dub_from: dubFrom }),
    alignJob: (ep) => get(`/seriesmith/align/job?${qs({ ep })}`),
    refsImport: ({ pick, ...req }) => call("POST", "/seriesmith/refs/import", pick ? { ...req, pick: true } : req),
    refsUpload: (req, onProgress) => {
      const form = new FormData();
      form.append("ep", req.ep);
      form.append("ref", req.ref);
      if (req.view) form.append("view", req.view);
      if (req.pick) form.append("pick", "1");
      const name = req.name ?? (typeof File !== "undefined" && req.file instanceof File ? req.file.name : "upload");
      form.append("file", req.file, name);
      return postForm("/seriesmith/refs/import", form, onProgress);
    },
    mcpLaunch: (port) => get(`/seriesmith/mcp?${qs({ port })}`),
    importTake: (req) => call("POST", "/seriesmith/take/import", req),
    uploadTake: (req, onProgress) => {
      const form = new FormData();
      form.append("ep", req.ep);
      form.append("pass", req.pass);
      form.append("shot", req.shot);
      if (req.pick) form.append("pick", "1");
      const name = req.name ?? (typeof File !== "undefined" && req.file instanceof File ? req.file.name : "video.mp4");
      form.append("file", req.file, name);
      return postForm("/seriesmith/take/import", form, onProgress);
    },
    copyTake: (req) => call("POST", "/seriesmith/take/copy", req),
    colorMeasure: (ep, pass) => call("POST", "/seriesmith/color/measure", { ep, pass }),
    colorMatch: (ep, pass, base, shots, by) => call("POST", "/seriesmith/color/match", { ep, pass, base, ...(shots ? { shots } : {}), ...(by ? { by } : {}) }),
    issues: (ep, pass) => get<{ issues: Issue[] }>(`/seriesmith/issues?${qs({ ep, pass: pass || undefined })}`)
      .then((r) => r.issues),
    addIssue: (req) => call("POST", "/seriesmith/issues", req),
    resolveIssue: (ep, id) => call<{ issues: Issue[] }>("DELETE", `/seriesmith/issues?${qs({ ep, id })}`)
      .then((r) => r.issues),
    clearIssues: (ep, pass, addressedOnly) => call<{ issues: Issue[] }>(
      "DELETE",
      `/seriesmith/issues?${qs({ ep, pass: pass || undefined, clear: "1",
                             addressed: addressedOnly ? "1" : undefined })}`,
    ).then((r) => r.issues),
    exportIssues: (ep, pass) => get<{ text: string }>(`/seriesmith/issues/export?${qs({ ep, pass: pass || undefined })}`)
      .then((r) => r.text),
    issueCategories: () => get<{ categories: IssueCategory[] }>("/seriesmith/issues/categories")
      .then((r) => r.categories),
    refsMatch: (ep, names) => call("POST", "/seriesmith/refs/match", { ep, names }),
    refsDiscard: ({ ep, ref, view, take }) => call("POST", "/seriesmith/refs/discard", view ? { ep, ref, view, take } : { ep, ref, take }),
    refsKeyframe: (req) => call("POST", "/seriesmith/refs/keyframe", req),
    frameSave: (req) => call("POST", "/seriesmith/frame/save", req),
    renderFallback: (req) => call("POST", "/seriesmith/render/fallback", req),
    holdVoice: (req) => call("POST", "/seriesmith/hold/voice", req),
    refsUnpick: (ep, ref, view) => call("DELETE", `/seriesmith/refs/pick?${qs({ ep, ref, view: view || undefined })}`),
    putRefDefaults: (ep, fields) => call("PUT", "/seriesmith/refs/defaults", { ep, ...fields }),

    putRefOverride: (req) => {
      const s = req.fields.seed;
      if (s !== undefined && s !== null && !isSeed(s)) {
        return Promise.reject(new Error(`Seed must be a string of digits, got ${String(s)}`));
      }
      return call("PUT", "/seriesmith/refs/override", req);
    },
    deleteRefOverride: (ep, ref, view) => call("DELETE", `/seriesmith/refs/override?${qs({ ep, ref, view: view || undefined })}`),
    models: async () => {
      try {
        const m = await get<string[]>("/models/diffusion_models");
        if (Array.isArray(m) && m.length) return m;
      } catch {
        /* older installs: fall through to unet */
      }
      return get<string[]>("/models/unet");
    },
    loras: () => get("/models/loras"),
    targets: async (opts) => {
      const { kind, ready, ep } = targetsQuery(opts);
      const r = await get<Partial<TargetList>>(`/seriesmith/targets?${qs({ kind, ready: ready ? "1" : undefined, ep: ep || undefined })}`);
      return { targets: Array.isArray(r?.targets) ? r.targets : [], default: r?.default ?? {} };
    },
    installWorkflow: async (target, opts) => {
      const r = await call<WorkflowInstallResult | undefined>("POST", "/seriesmith/workflow/install", {
        target, name: opts?.name, overwrite: opts?.overwrite ?? false,
      });
      return r ?? {};
    },
    revertWorkflow: async (target, name) => {
      const r = await call<WorkflowInstallResult | undefined>("DELETE", `/seriesmith/workflow/install?${qs({ target, name })}`);
      return r ?? {};
    },
    workflows: async () => {
      const r = await get<{ workflows?: WorkflowFile[] }>("/seriesmith/workflows");
      return Array.isArray(r?.workflows) ? r.workflows : [];
    },
    inspectTarget: (req) => call("POST", "/seriesmith/targets/inspect", req),
    routerInspect: (req) => call("POST", "/seriesmith/targets/router-inspect", req),
    saveCustomTarget: (ep, target, opts) => call("PUT", "/seriesmith/targets/custom", {
      ep, target, ...(opts?.scope ? { scope: opts.scope } : {}), ...(opts?.limits ? { limits: opts.limits } : {}),
    }),
    putTargetLimits: (ep, id, limits) => call("PUT", "/seriesmith/targets/limits", { ...(ep ? { ep } : {}), id, limits }),
    routerDryRun: (req) => call("POST", "/seriesmith/targets/router-dryrun", req),
    promptPreview: (req) => call("POST", "/seriesmith/targets/prompt-preview", req),
    putTargetPrompt: (ep, id, template, request, inputs, args) => call("PUT", "/seriesmith/targets/prompt", {
      ep, id, template, request, ...(inputs ? { inputs } : {}), ...(args ? { arguments: args } : {}),
    }),
    modelSchema: (model) => call("POST", "/seriesmith/targets/schema", { model }),
    providers: () => get("/seriesmith/providers"),
    putProvider: (definition) => call("PUT", "/seriesmith/providers", { definition }),
    putProviderKey: (id, key) => call("PUT", "/seriesmith/providers/key", { id, key }),
    readProviderSpec: (req) => call("POST", "/seriesmith/providers/read-spec", req),
    providerVoices: ({ service, list, search, after }) => call("GET", `/seriesmith/providers/voices?service=${encodeURIComponent(service)}${list ? `&list=${encodeURIComponent(list)}` : ""}${search ? `&search=${encodeURIComponent(search)}` : ""}${after ? `&after=${encodeURIComponent(after)}` : ""}`),
    putProviderVoice: (req) => call("PUT", "/seriesmith/refs/provider-voice", req),
    lines: (ep, target) => call("GET", `/seriesmith/lines?ep=${encodeURIComponent(ep)}${target ? `&target=${encodeURIComponent(target)}` : ""}`),
    generateLines: (req) => call("POST", "/seriesmith/lines/generate", req),
    characterLines: (ep, who, file) => {
      const form = new FormData();
      form.append("ep", ep);
      form.append("who", who);
      form.append("file", file, file.name);
      return postForm("/seriesmith/lines/character", form);
    },
    pickLine: (ep, line, take) => call("POST", "/seriesmith/lines/pick", { ep, line, take }),
    lineUpSound: (ep, pass, shot) => call("POST", "/seriesmith/sound/line_up", { ep, pass, shot }),
    setSoundOffset: (ep, shot, offset) => call("PUT", "/seriesmith/sound/offset", { ep, shot, offset }),
    setDubModelSound: (ep, shot, on) => call("PUT", "/seriesmith/sound/model", { ep, shot, on }),
    layLines: (ep) => call("POST", "/seriesmith/lines/lay", { ep }),
    draftProvider: (req) => call("POST", "/seriesmith/providers/draft", req),
    checkProvider: (definition, key) => call("POST", "/seriesmith/providers/check", { definition, key }),
    routerModels: (ep) => get(`/seriesmith/router/models?${qs({ ep: ep || undefined })}`),
    deleteCustomTarget: (ep, id) => call("DELETE", `/seriesmith/targets/custom?${qs({ ep, id })}`),
    setTargetDraft: (ep, id, draft) => call("PUT", "/seriesmith/targets/custom", { ep, id, draft }),
    dubs: (ep, shot) => get<DubSources>(`/seriesmith/dubs?ep=${encodeURIComponent(ep)}&shot=${encodeURIComponent(shot)}`),
    putSound: (ep, shots, sound) => call("PUT", "/seriesmith/sound", { ep, shots, sound }),
    putEpisodeTarget: async (ep, target) => {
      if (target !== null && (typeof target !== "string" || !target)) {
        return Promise.reject(new Error(`An episode target is a target id or null, got ${String(target)}`));
      }
      const r = await call<EpisodeTargetResult | undefined>("PUT", "/seriesmith/episode-target", { ep, target });
      return r ?? {};
    },
    widgetChoices: async (classType, field) => {
      const info = await get<unknown>(`/object_info/${encodeURIComponent(classType)}`);
      return comboChoices(info, classType, field);
    },
    modelFiles: async (target, param, ep, backend) => {
      const r = await get<Partial<ModelList>>(`/seriesmith/models?${qs({ target, param, ep: ep || undefined, backend: backend || undefined })}`);
      return {
        target: r?.target ?? target, param: r?.param ?? param, family: r?.family ?? "", label: r?.label ?? r?.family ?? "",
        patterns: Array.isArray(r?.patterns) ? r.patterns : [], fingerprint: !!r?.fingerprint,
        backend: typeof r?.backend === "string" ? r.backend : "local",
        files: Array.isArray(r?.files) ? r.files : [],
      };
    },
    source: (ep, file) => get(`/seriesmith/source?${qs({ ep, file })}`),
    sourceHash: (ep, file) => get(`/seriesmith/source?${qs({ ep, file, hash_only: "1" })}`),
    checkSource: (ep, file, text) => call("POST", "/seriesmith/source/check", { ep, file, text }),
    putSource: (req) => call("PUT", "/seriesmith/source", req),
    renameEntry: (req) => call("POST", "/seriesmith/series/rename", req),
    previewShot: (ep, pass, text, shot) => call("POST", "/seriesmith/shot/preview", { ep, pass, text, shot }),
    promotePlan: (ep, shot) => get(`/seriesmith/promote?${qs({ ep, shot: shot || undefined })}`),
    promote: (ep, items, hashes, shot) => call("POST", "/seriesmith/promote", shot ? { ep, items, hashes, shot } : { ep, items, hashes }),
    comfyQueue: async () => {
      const q = await get<{ queue_running?: unknown[][]; queue_pending?: unknown[][] }>("/queue");
      const ids = (xs?: unknown[][]) => (xs ?? []).map((x) => String(x[1]));
      return { running: ids(q.queue_running), pending: ids(q.queue_pending) };
    },
  };
}

function round6(n: number): number {
  return Math.round(n * 1e6) / 1e6;
}

export function errText(e: unknown): string {
  if (e instanceof Error) return e.message;
  if (typeof e === "string") return e;
  try {
    return JSON.stringify(e);
  } catch {
    return String(e);
  }
}
