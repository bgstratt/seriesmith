// One module-level store shared by every surface. Each surface is its own React
// root, but they all live in one bundle, so they all see this module.

import { useSyncExternalStore } from "react";
import type { MixBeats } from "./lib/beats";
import type { ToastAction } from "./host";
import type { ExportProblem, ExportRun } from "./lib/exportCheck";
import type { ShotColor } from "./lib/color";
import type { GalleryScope } from "./lib/gallery";
import type { RefFilter } from "./lib/refs";
import type { DialogueLevels } from "./lib/levels";
import type {
  AlignReady, AlignResult, BuildResult, Config, CutAudioSource, EpisodeStatus, EpisodeSummary, ModelList, Pass, Ref,
  ColdOpenState, CueResult, CueSummary, Issue, MasterJob, MixResult, RefDefaults, RefGenerateMissingResult, RefMatchResult, SeedMode, ShotDetail, SourceFile, TakeRef,
  TargetList, PresetList, Anchor, CutWord } from "./types";

// ---------------------------------------------------------------------------
// a tiny store
// ---------------------------------------------------------------------------

export interface Store<S> {
  get(): S;
  set(patch: Partial<S> | ((s: S) => Partial<S>)): void;
  subscribe(fn: () => void): () => void;
}

export function createStore<S extends object>(initial: S): Store<S> {
  let state = initial;
  const subs = new Set<() => void>();
  return {
    get: () => state,
    set(patch) {
      const p = typeof patch === "function" ? patch(state) : patch;
      let changed = false;
      for (const k in p) {
        if (!Object.is((p as S)[k as keyof S], state[k as keyof S])) {
          changed = true;
          break;
        }
      }
      if (!changed) return;
      state = { ...state, ...p };
      subs.forEach((f) => f());
    },
    subscribe(fn) {
      subs.add(fn);
      return () => {
        subs.delete(fn);
      };
    },
  };
}

/** Subscribe a component to a slice. The selector must return a stable value
 * (a piece of state, or a primitive), not a fresh object. */
export function useSelector<S, T>(store: Store<S>, sel: (s: S) => T): T {
  return useSyncExternalStore(store.subscribe, () => sel(store.get()), () => sel(store.get()));
}

// ---------------------------------------------------------------------------
// the editor's state
// ---------------------------------------------------------------------------

export type CompareMode = "single" | "side" | "wipe";

/**
 * The floating viewer shows one of:
 *  - `takes`: one shot's takes, A/B compare (the take viewer);
 *  - `cut`: Play all, the cut in order from its takes;
 *  - `image`: a ref's candidates (stills), A/B side by side or wipe;
 *  - `cue`: a music cue's window (its bars, sections, arc and takes).
 */
export type ViewerKind = "takes" | "cut" | "image" | "cue";

export interface ViewerState {
  kind: ViewerKind;
  /** takes: the shot; cut: the shot playing now; image: unused ("") */
  shot: string;
  pass: Pass;
  a: number | null;
  b: number | null;
  mode: CompareMode;
  /** which slot a plain click in the strip loads */
  target: "a" | "b";
  /** image mode: the ref and view whose candidates are compared (a/b are take numbers) */
  ref?: string;
  view?: string | null;
  /**
   * image mode: a live ref file to show instead of candidates, relative to the
   * episode. A character's stitched sheet is not a take -- mksheet makes it out
   * of the four picked views -- so it has no take number to compare by.
   */
  file?: string | null;
  /** cue mode: the cue's id; cut mode with `spot`: the spotting sheet's selected cue */
  cue?: string;
  /** cut mode: the spotting sheet (the cut player with the episode's music map) instead of Play all's window */
  spot?: boolean;
  /** floats instead of taking the page's dock: opened from the storyboard, which would cover the dock */
  floating?: boolean;
  /** takes: shown by a selection, not asked to play: its take waits on its first frame */
  paused?: boolean;
  /** cue mode: opened from the spotting sheet (its head goes back there) */
  back?: "spot";
  /** cue mode: the scoring window's tab it opens on (Score when none) */
  cueTab?: "score" | "arc" | "orch";
}

/** A cue's take played in the cue's place under the picture, in the preview only (the spotting sheet's audition). */
export interface Audition {
  ep: string;
  pass: Pass;
  cue: string;
  take: number;
  /** the take's wav, relative to the episode */
  path: string;
  /** seconds into it of the cue's in point (its measured offset) */
  offset: number;
  /** frames of its fade out (a bar, as a pick lays it) */
  fadeOut: number;
  /** the cue's span and label */
  in: Anchor;
  out: Anchor;
  label: string;
}

/** The gallery: its scope, and where it is in it. */
export interface GalleryState extends GalleryScope {
  /** the picture open in its viewer (an item key); null: the grid */
  open: string | null;
  /** the grid's cursor: the picture last opened or moved to */
  at: string | null;
}

export interface CutPlayState {
  /** wanted: the player follows it */
  playing: boolean;
  /** the playhead on the cut's clock, seconds (written by the player) */
  pos: number;
  /** a seek request; `n` changes on every request so the same time can be sought twice */
  seek: { t: number; n: number } | null;
  /** Phase 9b: J / L shuttle speed: 1, 2, 4 forwards, -1, -2, -4 backwards (absent: 1) */
  rate?: number;
}

/** Phase 9b: what Play all sounds like: each clip's own audio, or the recorded dialogue. */
export type CutAudio = "clips" | "recording";

/** Phase 9c-A: "track" picks the episode's dialogue recording.
 * Phase 9d: "clip-audio" picks a media file for one clip's sound. */
export type BrowsePurpose = "roots" | "import" | "track" | "clip-audio" | "picture" | "folder";

export interface BrowseState {
  purpose: BrowsePurpose;
  /** import: which ref (and view) the file becomes a candidate of */
  ref?: string;
  view?: string | null;
  /** import: images, or audio for a voice (and for a recording) */
  files?: "image" | "audio" | "video";
  /** clip-audio: the clip whose audio the chosen file becomes */
  shot?: string;
  /** picture: which form field asked (components/Picture.tsx PicturePath), and what for */
  key?: string;
  what?: string;
  /** picture: the path as chosen, anywhere (it will be imported), not relative to the episode */
  absolute?: boolean;
}

/** A folder chosen in the browser (purpose "folder") for the field that asked (`key`). */
export interface FolderPicked {
  key: string;
  path: string;
}

export interface RenderAsk {
  shots: string[];
  pass: Pass;
  redo: boolean;
  title: string;
  /** P2: "same" for Re-render stale (each shot's built seed); "auto" otherwise */
  seedMode?: SeedMode;
}

/** Phase 13e: the Master dialog's subject: a pass's cut. */
export interface MasterAsk {
  pass: Pass;
}

/** the Picture window for one of your presets */
export interface PresetPictureAsk {
  kind: "look" | "relight";
  id: string;
  label: string;
}

/** the sequence relight dialog: the sequence whose plates it relights */
/** The Refs tab's sound "+" dialogs (SoundAdd.tsx): a new cue (opening on `tab`), effects
 * for shots, an ambience bed for a place. */
export type SoundAddAsk =
  | { kind: "cue"; tab?: "score" | "arc" | "orch"; shots?: string[] }
  | { kind: "fx"; shots?: string[] }
  | { kind: "bed"; place?: string };

export interface RelightAsk {
  sequence: string;
}

/** Phase 13: the Upscale dialog's subject: named takes of a pass, or that pass's whole cut. */
export interface UpscaleAsk {
  title: string;
  pass: Pass;
  /** null: the pass's cut's takes */
  takes: { shot: string; take: number }[] | null;
  /** start with "again, where already upscaled" ticked */
  redo?: boolean;
}

/** The Post-process dialog's subject: named takes of a pass, or that pass's whole cut. */
export interface PostAsk extends UpscaleAsk {
  /** opened as "Refine faces": this run, faces only (no enhance, no blur) */
  facesOnly?: boolean;
}

export interface RefTakeRef {
  ep: string;
  ref: string;
  view: string | null;
  take: number;
}

export interface MenuState {
  x: number;
  y: number;
  shot: string;
  pass: Pass;
  take: number | null;
  /** the frame the viewer showed when it opened the menu (continuity keyframes) */
  frame?: number | "last" | null;
}

export interface RedoState {
  shot: string;
  pass: Pass;
  parent: number | null;
}

export interface Toast {
  id: number;
  severity: "success" | "info" | "warn" | "error";
  summary: string;
  detail?: string;
  action?: ToastAction;
}

/** The What's missing window: one target's files, or (target null) every target. */
export interface MissingPanelState {
  target: string | null;
  /** Add a model from another API opened from Settings: on a provider, or with Add a provider open */
  api?: { service?: string; addProvider?: boolean };
}

/** A file being uploaded into a ref slot (drag and drop, or the file picker). */
export interface UploadState {
  /** the file's name */
  name: string;
  /** bytes sent / total (total 0: unknown) */
  sent: number;
  total: number;
  /** set when it failed (the slot shows it until dismissed or retried) */
  error?: string;
  /** finished: the new candidate's take */
  take?: number;
}

/** The key of a ref slot's upload: the ref, and a character's view. */
/** The shot form's subject: a shot to edit, or a new one after `after` (null: at
 * the end; `before`: ahead of that shot instead). A new one may come with a video
 * dropped between two clips (takeDrop): its length as `dur`, the file imported as
 * its take on Save, the clip then moved to `gap` (after `left` in the cut). */
export interface ShotFormOpen {
  shot: string | null;
  after: string | null;
  before?: string | null;
  file?: File | null;
  dur?: string | null;
  left?: string | null;
}

export function uploadKey(ref: string, view?: string | null): string {
  return `${ref}|${view ?? ""}`;
}

/** Phase 9c-A: the Recording window (attach a recording, align the script). */
export interface TrackPanelState {
  /** the episode it was opened for */
  ep: string;
}

/** Phase 9c-A: an align run, from the `seriesmith.align` events. */
export interface AlignRun {
  ep: string;
  busy: boolean;
  dryRun: boolean;
  stage: string;
  pct: number;
  text: string;
  error: string | null;
  /** the queue's job it follows (null: one run in the request) */
  job?: string | null;
}

/** Phase 9c-B: the "use a line from a take" window, for one voice ref. */
export interface VoiceClipState {
  ref: string;
  shot: string | null;
  take: number | null;
  pass: Pass;
}

/**
 * Phase 9d: the "Replace audio…" window. `draft` is the source being edited,
 * null meaning the clip's own sound; nothing is saved until Use this audio.
 */
export interface ClipAudioState {
  shot: string;
  pass: Pass;
  draft: CutAudioSource | null;
  /** a file being uploaded into the episode for this clip (null: none) */
  upload?: { name: string; sent: number; total: number; error?: string } | null;
}

/**
 * P8: the Supply window -- files dropped in bulk, matched to ref slots by name
 * (POST /seriesmith/refs/match) and shown before anything is sent. `done` fills in
 * as the uploads go through, one file at a time.
 */
export interface SupplyState {
  files: File[];
  /** null while the match is in flight */
  match: RefMatchResult | null;
  error: string | null;
  /** the file being uploaded now, and what has finished */
  busy: string | null;
  done: { file: string; ref: string; view: string | null; ok: boolean; why?: string }[];
}

/**
 * P10: the "what's wrong with this shot" box. Opened from the clip's menu or by
 * `n` on the selected clip; `shot` and `take` are what it is about, `text` what
 * has been typed. Nothing is written until Save.
 */
export interface IssueDraft {
  shot: string;
  pass: Pass;
  take: number | null;
  text: string;
  /** what it is filed as (one of issueCategories), or null */
  category: string | null;
  busy?: boolean;
  error?: string | null;
}

/** seriesmith: one backend a render can go to (GET /seriesmith/backends) */
export interface BackendInfo {
  name: string;
  kind: string;
  /** why it doesn't answer, or null when it does */
  down: string | null;
  where: string;
}

export interface AppState {
  config: Config | null;
  configError: string | null;
  episodes: EpisodeSummary[] | null;
  episodesError: string | null;
  ep: string | null;
  pass: Pass;
  /** keyed by statusKey(ep, pass) */
  status: Record<string, EpisodeStatus>;
  statusError: Record<string, string>;
  statusLoading: Record<string, boolean>;
  /** keyed by detailKey(ep, pass, shot) */
  details: Record<string, ShotDetail>;
  detailError: Record<string, string>;
  shot: string | null;
  take: number | null;
  /** several shots selected (Ctrl/Shift-click, lib/multiSelect), in the cut's order; empty: just `shot` */
  multi: string[];
  /** where a Shift-click's range starts */
  anchor: string | null;
  expanded: Record<string, boolean>;
  collapsedSeq: Record<string, boolean>;
  /** ComfyUI prompt id -> the take it renders */
  prompts: Record<string, TakeRef>;
  /** the prompt ComfyUI is executing now */
  running: string | null;
  pending: string[];
  progress: Record<string, { value: number; max: number }>;
  viewer: ViewerState | null;
  gallery: GalleryState | null;
  /** the floating inspector is open (it follows `shot`) */
  inspector: boolean;
  cutPlay: CutPlayState;
  browse: BrowseState | null;
  /** the folder the browser handed back (purpose "folder"), until its field takes it */
  folderPicked: FolderPicked | null;
  /** the render confirmation (shots that will be skipped for missing refs) */
  renderAsk: RenderAsk | null;
  upscaleAsk: UpscaleAsk | null;
  postAsk: PostAsk | null;
  masterAsk: MasterAsk | null;
  relightAsk: RelightAsk | null;
  soundAdd: SoundAddAsk | null;
  presetPictureAsk: PresetPictureAsk | null;
  /** the episode's master job: being assembled, or the last one (null: none known) */
  masterJob: MasterJob | null;
  /** refs by episode (GET /seriesmith/refs) */
  refs: Record<string, Ref[]>;
  refsError: Record<string, string>;
  refsLoading: Record<string, boolean>;
  refsFilter: RefFilter;
  /** expanded rows in the Refs tab, by ref id */
  refOpen: Record<string, boolean>;
  /** the selected candidate in the Refs tab */
  refSel: { ref: string; view: string | null; take: number } | null;
  /** ComfyUI prompt id -> the ref take it generates */
  refPrompts: Record<string, RefTakeRef>;
  /** the episode's image targets for refs and keyframes, as /refs sends them, by episode */
  refDefaults: Record<string, RefDefaults | null>;
  /** Phase 8.6: uploads into ref slots, by uploadKey(ref, view) */
  uploads: Record<string, UploadState>;
  /** Phase 8.6: the last Generate missing, by episode (what it queued, picked and skipped) */
  missingResult: Record<string, RefGenerateMissingResult & { pass: Pass; at: number }>;
  /** Phase 8.5: the Refs tab scrolls to this ref (n changes on every request) */
  refFocus: { id: string; n: number } | null;
  menu: MenuState | null;
  redo: RedoState | null;
  /** frames of a take made again: the dialog (components/RangeDialog.tsx) */
  rangeRedo: { shot: string; take: number; pass: Pass } | null;
  sidecar: { shot: string; pass: Pass; take: number } | null;
  toasts: Toast[];
  models: string[] | null;
  loras: string[] | null;
  modelsError: string | null;
  /** Phase 7: GET /seriesmith/targets (null until loaded, or on a server without it) */
  targets: TargetList | null;
  targetsError: string | null;
  /** readiness (`?ready=1`) is being fetched */
  readinessLoading: boolean;
  /** when the target list (with readiness) was last loaded, ms since epoch */
  readinessAt: number | null;
  /** the What's missing window (null: closed) */
  missingPanel: MissingPanelState | null;
  /** ComfyUI choices of the combo widgets targets bind, by "class_type|field" */
  widgetChoices: Record<string, string[]>;
  /** GET /seriesmith/models, by "target|param" */
  modelFiles: Record<string, ModelList>;
  /** GET /seriesmith/presets (null until loaded; a server without it: empty lists) */
  presets: PresetList | null;
  zoom: number;
  /** a clip's colour while its sliders are dragged, before it's saved: what the preview shows */
  colorPreview: { shot: string; color: ShotColor } | null;
  build: { busy: boolean; result: BuildResult | null; error: string | null };
  /** `publish`: the running one is a Publish (assemble, then the titles) */
  assemble: { busy: boolean; output: string | null; report: string | null; error: string | null; publish?: boolean; xml?: boolean };
  /** Export, Titles or a 2x of either, held while the cut's problems are shown (lib/exportCheck) */
  exportCheck: { run: ExportRun; ep: string; pass: Pass; problems: ExportProblem[] } | null;
  /** in-flight actions, by a caller-chosen key, to disable buttons */
  busy: Record<string, boolean>;
  /** Phase 9a: the Script / Series config windows are open */
  sourceOpen: Record<SourceFile, boolean>;
  /** Phase 9a: a window's buffer has unsaved edits (set by the window) */
  sourceDirty: Record<SourceFile, boolean>;
  /** Phase 9a: scroll the Script window to this shot (n changes on every request) */
  scriptFocus: { shot: string; n: number } | null;
  /** Phase 9a: bumped when the authored files changed through the editor (promote,
   * a save in the other window): open windows check the disk again */
  sourceN: number;
  /** Phase 9a: the Promote dialog (shot null: the whole episode) */
  promote: { shot: string | null } | null;
  /** Phase 9b: Play all's sound (the recording needs the episode's `track`) */
  cutAudio: CutAudio;
  /** Phase 13: the viewer and Play all show each take's fresh upscale (2x) where it has one */
  upscaled: boolean;
  /** the timeline's sound lanes (hits, dialogue, effects, ambience, music) are unfolded */
  sound: boolean;
  /** the timeline's magnet: trims and splits snap to the music's beats, the recording's words and
   * the hits (Alt does the other); off, they land on the frame */
  magnet: boolean;
  /** the recording's words as the cut plays them (GET /seriesmith/words), by statusKey */
  words: Record<string, CutWord[]>;
  /** GET /seriesmith/mix of the pass open, by statusKey (fetched with its status) */
  mix: Record<string, MixResult>;
  mixError: Record<string, string>;
  /** GET /seriesmith/mix/duck of the pass open, by statusKey (fetched with the mix): Play all ducks with it */
  mixDuck: Record<string, { step: number; curve: number[] }>;
  /** Play all's levelling (lib/levels.ts), by statusKey(ep, pass) */
  dialogueLevels: Record<string, DialogueLevels>;
  /** GET /seriesmith/mix/beats of the pass open, by statusKey: fetched when the mix's music files (or the
   * recording) change, never polled; `sig` is what it was fetched for. The timeline snaps trims to them. */
  mixBeats: Record<string, { sig: string; beats: MixBeats }>;
  /** GET /seriesmith/cold-open, by statusKey(ep, pass): fetched when the cut's order changes (the timeline) */
  coldOpen: Record<string, ColdOpenState>;
  /** GET /seriesmith/cues, by episode (fetched with the mix while the lanes are unfolded, and on opening a cue) */
  cues: Record<string, CueSummary[]>;
  /** GET /seriesmith/cue of the cue open, by cueKey(ep, pass, cue) */
  cue: Record<string, CueResult>;
  cueError: Record<string, string>;
  /** the cues planned against a pass (GET /seriesmith/cues?pass=: the spotting sheet's), by statusKey(ep, pass) */
  cueStates: Record<string, CueSummary[]>;
  /** the cues the server left out of that list, their spec not checking, by statusKey(ep, pass) */
  cueUnreadable: Record<string, { id: string; error: string }[]>;
  /** a take auditioned under the picture in place of its cue's (null: the mix as it is) */
  audition: Audition | null;
  /** Phase 9b: what Ctrl+Z / Ctrl+Shift+Z would undo / redo, by statusKey */
  cutUndo: Record<string, { undo: string | null; redo: string | null }>;
  /** Phase 9b: the timeline's Cut menu, open at (x, y) */
  cutMenu: { x: number; y: number } | null;
  /** the timeline's Export menu (Export, Titles, XML, each 2x; Master), open at (x, y) */
  exportMenu: { x: number; y: number } | null;
  /** the last export's whole log is open (Export ▸ Last export's report) */
  exportReport: boolean;
  /** Phase 9c-A: the Recording window (null: closed) */
  trackPanel: TrackPanelState | null;
  /** Phase 9c-A: GET /seriesmith/align/ready, once loaded (null: not asked yet) */
  alignReady: AlignReady | null;
  alignReadyError: string | null;
  /** Phase 9c-A: the run going now, with its live progress (null: none) */
  alignRun: AlignRun | null;
  /** Phase 9c-A: the last run's answer, by episode */
  alignResult: Record<string, AlignResult>;
  /** Phase 9c-A: the build the last attach/clear answered with, by episode
   * (it fails until the script has `audio:` windows: "align to finish") */
  trackBuild: Record<string, BuildResult | null>;
  /** Phase 9c-B: the "use a line from a take" window (null: closed) */
  voiceClip: VoiceClipState | null;
  /** P5: the 360 viewer: a location and one of its panoramas (null: closed) */
  panoView: { ref: string; take: number } | null;
  /** Phase 9d: the "Replace audio…" window for one clip (null: closed) */
  clipAudio: ClipAudioState | null;
  /** P8: the Supply window for files dropped in bulk (null: closed) */
  supply: SupplyState | null;
  /** P10: a pass's issues, keyed by statusKey(ep, pass) */
  issues: Record<string, Issue[]>;
  /** seriesmith: the backends this host can send renders to (null: this host
   * renders on its own ComfyUI only, as inside ComfyUI) */
  backends: BackendInfo[] | null;
  /** seriesmith: where renders go this session ("" : each shot's own backend) */
  renderBackend: string;
  /** what a render asks when a take fails its checks, this session: `tries` new seeds, then
   * `fallback` (the target's FL2VA from the take's first frame); sent as `retry` */
  renderRetry: { tries: number; fallback: boolean };
  /** seriesmith: the Jobs window is open */
  jobsOpen: boolean;
  /** the queue's controls live in the editor's own panels (inside ComfyUI,
   * whose page has no top bar of ours): set once the server has a queue */
  queueInPanel: boolean;
  /** the Finals from drafts window (components/FinalsFromDrafts.tsx) */
  draftsOpen: boolean;
  /** the storyboard window (components/Storyboard.tsx) */
  storyboardOpen: boolean;
  /** the standalone page's Settings window (components/SettingsWindow.tsx) */
  settingsOpen: boolean;
  /** the Features window: what can be added, and the installer (components/FeaturesWindow.tsx) */
  featuresOpen: boolean;
  /** a Features entry to show when the window opens (scrolled to, opened, ticked) */
  featuresFocus: string | null;
  /** the Sound dialog's shots (generate, clone, or dub a track) */
  soundAsk: { shots: string[]; focus?: "cut" | null } | null;
  /** P10: the note being written (null: no box open) */
  issueDraft: IssueDraft | null;
  /** what a note can be filed as (GET /seriesmith/issues/categories), read once */
  issueCategories: import("./types").IssueCategory[] | null;
  /** P10: the Issues window is open */
  issuesOpen: boolean;
  /** the Series settings form (components/SeriesForm.tsx) */
  seriesFormOpen: boolean;
  /** the shot form (components/ShotForm.tsx): a shot to edit, or a new one after `after` */
  shotForm: ShotFormOpen | null;
  /** the cast card open (components/SubjectCard.tsx): an entry, or a new one (`id` null) */
  subjectCard: { kind: import("./lib/seriesForm").CardKind; id: string | null } | null;
  /** the entry a new cast card last added (Simple's + Create picks it) */
  cardAdded: { kind: import("./lib/seriesForm").CardKind; id: string } | null;
  /** the new episode wizard (components/NewEpisodeWizard.tsx): the folder it starts in,
   *  and whether it starts a new series (a show folder of its own) */
  wizard: { parent: string; newSeries: boolean; from?: "board" | "script" | "agent" | "write" | "xml" } | null;
  /** the guide is open (components/FilmPath.tsx) */
  filmPath: boolean;
  /** a picture picked in Browse for a form's field (`key`), relative to the
   *  episode: the field takes it and clears it */
  picturePick: { key: string; path: string } | null;
  /** simple mode (components/SimplePanel.tsx): most settings out of sight;
   *  this browser's own choice (SIMPLE_KEY) */
  simple: boolean;
  /** Play all limited to these shots (a clip of several shots), else the whole cut */
  cutOnly: string[] | null;
  /** a frame of a take being made into a character or a place (FrameUse.tsx) */
  /** or a video of your own (`video`: kept, null: none chosen yet), scrubbed to a frame */
  frameUse: { shot: string; take: number; pass: string; frame: number | "last" } | { video: string | null } | null;
}

export const ZOOM_MIN = 8;
export const ZOOM_MAX = 200;
export const ZOOM_DEFAULT = 40;

export function initialState(prefs: Prefs = {}): AppState {
  return {
    config: null,
    configError: null,
    episodes: null,
    episodesError: null,
    ep: prefs.ep ?? null,
    // a page that has never chosen starts on final: most work renders final and
    // re-renders what is wrong (a proxy take is no preview of its final anyway)
    pass: prefs.pass ?? "final",
    status: {},
    statusError: {},
    statusLoading: {},
    details: {},
    detailError: {},
    shot: null,
    take: null,
    multi: [],
    anchor: null,
    expanded: {},
    collapsedSeq: {},
    prompts: {},
    running: null,
    pending: [],
    progress: {},
    viewer: null,
    gallery: null,
    inspector: false,
    cutPlay: { playing: false, pos: 0, seek: null },
    browse: null,
    folderPicked: null,
    renderAsk: null,
    upscaleAsk: null,
    postAsk: null,
    masterAsk: null,
    relightAsk: null,
    soundAdd: null,
    presetPictureAsk: null,
    masterJob: null,
    refs: {},
    refsError: {},
    refsLoading: {},
    refsFilter: "episode",
    refOpen: {},
    refSel: null,
    refPrompts: {},
    refDefaults: {},
    uploads: {},
    missingResult: {},

    refFocus: null,
    menu: null,
    redo: null,
    rangeRedo: null,
    sidecar: null,
    toasts: [],
    models: null,
    loras: null,
    modelsError: null,
    targets: null,
    targetsError: null,
    readinessLoading: false,
    readinessAt: null,
    missingPanel: null,
    widgetChoices: {},
    modelFiles: {},
    presets: null,
    zoom: clampZoom(prefs.zoom ?? ZOOM_DEFAULT),
    colorPreview: null,
    build: { busy: false, result: null, error: null },
    assemble: { busy: false, output: null, report: null, error: null },
    exportCheck: null,
    busy: {},
    sourceOpen: { script: false, series: false },
    sourceDirty: { script: false, series: false },
    scriptFocus: null,
    sourceN: 0,
    promote: null,
    cutAudio: "clips",
    backends: null,
    renderBackend: "",
    renderRetry: { tries: 0, fallback: false },
    jobsOpen: false,
    queueInPanel: false,
    draftsOpen: false,
    storyboardOpen: false,
    settingsOpen: false,
    featuresOpen: false,
    featuresFocus: null,
    soundAsk: null,
    upscaled: prefs.upscaled ?? false,
    // the clips' waveform lane was its own toggle before the sound lanes: one who had it on gets them
    sound: prefs.sound ?? prefs.waves ?? false,
    magnet: prefs.magnet ?? true,
    words: {},
    mix: {},
    mixError: {},
    mixDuck: {},
    dialogueLevels: {},
    mixBeats: {},
    coldOpen: {},
    cues: {},
    cue: {},
    cueError: {},
    cueStates: {},
    cueUnreadable: {},
    audition: null,
    cutUndo: {},
    cutMenu: null,
    exportMenu: null,
    exportReport: false,
    trackPanel: null,
    alignReady: null,
    alignReadyError: null,
    alignRun: null,
    alignResult: {},
    trackBuild: {},
    voiceClip: null,
    panoView: null,
    clipAudio: null,
    supply: null,
    issues: {},
    issueDraft: null,
    issueCategories: null,
    issuesOpen: false,
    seriesFormOpen: false,
    shotForm: null,
    subjectCard: null,
    cardAdded: null,
    wizard: null,
    filmPath: false,
    picturePick: null,
    simple: readSimple(),
    cutOnly: null,
    frameUse: null,
  };
}

export function statusKey(ep: string, pass: Pass): string {
  return `${ep}|${pass}`;
}

/** P9: a one-off `target` changes the answer (its frame grid decides the shot's
 *  length), so it is part of the key -- the shot's own detail stays cached. */
export function detailKey(ep: string, pass: Pass, shot: string, target?: string | null): string {
  return `${ep}|${pass}|${shot}${target ? `|${target}` : ""}`;
}

/** The cached details less `ep`'s, except those `onScreen` ("pass|shot"): those
 *  stay until a refetch replaces them, so what shows them isn't unmounted. */
export function keepDetails<T>(details: Record<string, T>, ep: string, onScreen: Set<string>): Record<string, T> {
  const out: Record<string, T> = {};
  for (const [k, v] of Object.entries(details)) {
    if (!k.startsWith(ep + "|") || onScreen.has(k.slice(ep.length + 1))) out[k] = v;
  }
  return out;
}

export function clampZoom(z: number): number {
  return Number.isFinite(z) ? Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, z)) : ZOOM_DEFAULT;
}

// ---------------------------------------------------------------------------
// remembered between sessions: last episode, pass and zoom (localStorage)
// ---------------------------------------------------------------------------

export const PREFS_KEY = "seriesmith.editor.v1";
export const SIMPLE_KEY = "seriesmith.simple";

/** Whether this browser was last in simple mode (advanced when it can't tell). */
export function readSimple(): boolean {
  try {
    return typeof localStorage !== "undefined" && localStorage.getItem(SIMPLE_KEY) === "1";
  } catch {
    return false;
  }
}

export interface Prefs {
  ep?: string | null;
  pass?: Pass;
  zoom?: number;
  /** the old waveform lane's toggle, read only to open the sound lanes in its place */
  waves?: boolean;
  /** Phase 13: play upscales (the viewer's and Play all's 2x) */
  upscaled?: boolean;
  /** the timeline's sound lanes unfolded */
  sound?: boolean;
  /** the timeline's magnet (absent: on) */
  magnet?: boolean;
}

type KV = Pick<Storage, "getItem" | "setItem">;

function defaultStorage(): KV | null {
  try {
    return typeof localStorage !== "undefined" ? localStorage : null;
  } catch {
    return null;
  }
}

export function loadPrefs(storage: KV | null = defaultStorage()): Prefs {
  try {
    const raw = storage?.getItem(PREFS_KEY);
    if (!raw) return {};
    const p = JSON.parse(raw) as Prefs;
    return {
      ep: typeof p.ep === "string" ? p.ep : null,
      pass: p.pass === "final" || p.pass === "proxy" ? p.pass : undefined,
      zoom: typeof p.zoom === "number" ? p.zoom : undefined,
      waves: typeof p.waves === "boolean" ? p.waves : undefined,
      upscaled: typeof p.upscaled === "boolean" ? p.upscaled : undefined,
      sound: typeof p.sound === "boolean" ? p.sound : undefined,
      ...(typeof p.magnet === "boolean" ? { magnet: p.magnet } : {}),
    };
  } catch {
    return {};
  }
}

export function savePrefs(s: Pick<AppState, "ep" | "pass" | "zoom"> & { upscaled?: boolean; sound?: boolean; magnet?: boolean }, storage: KV | null = defaultStorage()) {
  try {
    storage?.setItem(PREFS_KEY, JSON.stringify({ ep: s.ep, pass: s.pass, zoom: s.zoom,
                                               ...(s.upscaled != null ? { upscaled: s.upscaled } : {}),
                                               ...(s.sound != null ? { sound: s.sound } : {}),
                                               ...(s.magnet === false ? { magnet: false } : {}) }));
  } catch {
    /* private window or blocked storage: not remembering is fine */
  }
}

/** Save prefs whenever they change. Returns the unsubscribe. */
export function persistPrefs(st: Store<AppState>, storage: KV | null = defaultStorage()): () => void {
  let last = { ep: st.get().ep, pass: st.get().pass, zoom: st.get().zoom, upscaled: st.get().upscaled, sound: st.get().sound, magnet: st.get().magnet };
  return st.subscribe(() => {
    const s = st.get();
    if (s.ep !== last.ep || s.pass !== last.pass || s.zoom !== last.zoom
        || s.upscaled !== last.upscaled || s.sound !== last.sound || s.magnet !== last.magnet) {
      last = { ep: s.ep, pass: s.pass, zoom: s.zoom, upscaled: s.upscaled, sound: s.sound, magnet: s.magnet };
      savePrefs(last, storage);
    }
  });
}

// ---------------------------------------------------------------------------
// derived
// ---------------------------------------------------------------------------

/** Take numbers of `shot` whose ComfyUI job is executing now. */
export function renderingTakes(
  s: Pick<AppState, "running" | "prompts">, ep: string, pass: Pass, shot: string,
): Set<number> {
  const out = new Set<number>();
  if (s.running) {
    const r = s.prompts[s.running];
    if (r && r.ep === ep && r.pass === pass && r.shot === shot) out.add(r.take);
  }
  return out;
}

/** The prompt id rendering a take, if known. */
export function promptOf(s: Pick<AppState, "prompts">, ref: TakeRef): string | undefined {
  for (const [pid, r] of Object.entries(s.prompts)) {
    if (r.ep === ref.ep && r.pass === ref.pass && r.shot === ref.shot && r.take === ref.take) return pid;
  }
  return undefined;
}

// ---------------------------------------------------------------------------
// the singleton
// ---------------------------------------------------------------------------

export const store: Store<AppState> = createStore(initialState(loadPrefs()));

export function useApp<T>(sel: (s: AppState) => T): T {
  return useSelector(store, sel);
}

export function currentStatus(s: AppState = store.get()): EpisodeStatus | undefined {
  return s.ep ? s.status[statusKey(s.ep, s.pass)] : undefined;
}

export function currentRefs(s: AppState = store.get()): Ref[] | undefined {
  return s.ep ? s.refs[s.ep] : undefined;
}
