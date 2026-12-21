// Everything that talks to the API and changes the store. Components call these.

import { ApiError, UPLOAD_LIMIT, errText } from "./api";
import { api, host, type Severity } from "./host";
import { audioOf, normalizeAudio } from "./lib/audioSource";
import { epRelative, reachable, sameDir } from "./lib/browse";
import { absPath, promptText, sameEp, tn } from "./lib/format";
import { normPath, splitByMissingRefs } from "./lib/missingRefs";
import { staleShots } from "./lib/progress";
import { pairFiles } from "./lib/importSeries";
import { exportCheck, type ExportRun } from "./lib/exportCheck";
import { clickSelection, selectedShots, type Mods } from "./lib/multiSelect";
import { buildPlaylist, startOf, totalDuration, upscalesNeeded, type PlayItem } from "./lib/playlist";
import { type RefTargetKind } from "./lib/imageTargets";
import {
  clearKeyframeText, clearSeriesRefText, isKeyframeRef, keyframeOf, keyframeRefId, keyframeSource, type KeyframeEnd,
} from "./lib/keyframes";
import { cutKey, gallerySections, liveKey, shotSections, type GalleryScope } from "./lib/gallery";
import { discardRefText, discardTakeText, fileKindProblem, missingResultText } from "./lib/lookback";
import { passesFilter, usedBy, viewLabel, type RefFilter } from "./lib/refs";
import { filesFromDrag } from "./lib/dropped";
import { sharedWarning } from "./lib/shared";
import { cantDub, dubTrackBlock, dubTrackDefault, folderPath, isMissingFileSkip, readinessOf, skipMissingFiles } from "./lib/readiness";
import { overrideTargetValue, seriesDefaultTarget, shotTarget } from "./lib/targets";
import { buildError, changedShots, needsAlignBuild, resultSummary, scriptClash, trackFileProblem, trackName } from "./lib/track";
import {
  detailKey, keepDetails, persistPrefs, statusKey, store, uploadKey, type AppState, type BackendInfo, type BrowseState,
  type ClipAudioState,
  type CompareMode, type MissingPanelState, type RefTakeRef, type ShotFormOpen, type VoiceClipState, SIMPLE_KEY,
} from "./store";
import type {
  AlignEvent, VocalsEvent, AlignJob, AlignMissing, AlignRequest, AlignResult, AssembleOptions, BuildResult, CutAudioSource, EpisodeStatus, ImportSeriesResult, Lora, NewEpisodeResult, SourceFile, OverrideFields, Pass,
  Limits, ProgressEvent, PromptEvent, Ref, RefEvent, RefGenerateRequest, RefTake, RenderRequest, RenderResult, RenderSkip, Seed,
  Issue, MasterJob, SeedMode, ShotDetail, ShotStatus, TakeEvent, TakeRef, TargetProposal, TrackResult,
  UpscaleEvent, UpscaleRequest, VoiceFromTakeRequest, WorkflowFile, PostRequest, RelightRequest, RelightResult,
  OwnPresetRequest, PresetPictureSource,
  ShotSound,
} from "./types";

const set = store.set;
const get = store.get;

export function report(summary: string, e: unknown) {
  host().toast("error", summary, errText(e));
}

function setBusy(key: string, on: boolean) {
  set((s) => {
    const busy = { ...s.busy };
    if (on) busy[key] = true;
    else delete busy[key];
    return { busy };
  });
}

async function withBusy<T>(key: string, fn: () => Promise<T>): Promise<T> {
  setBusy(key, true);
  try {
    return await fn();
  } finally {
    setBusy(key, false);
  }
}

// ---------------------------------------------------------------------------
// start-up, config, episodes
// ---------------------------------------------------------------------------

let started = false;

/** Load config and episodes, restore the last episode, subscribe to live events. */
export async function start() {
  if (started) return;
  started = true;
  persistPrefs(store);
  wireEvents();
  await loadConfig();
  void loadTargets();
  // the episode open last time: its shots asked for now, beside the episodes
  // list, not after it (loadEpisodes then leaves it be)
  const ep = get().ep;
  if (ep) void openOnTakes(ep);
  await ensureEpisodes();
}

// ---------------------------------------------------------------------------
// targets (Phase 7/8)
// ---------------------------------------------------------------------------

let targetsLoading: Promise<void> | null = null;

/** GET /seriesmith/targets?ready=1 once (readiness included; a server that doesn't
 * know `ready` just leaves it out, and a failing `ready=1` falls back to the
 * plain list). A server without the route leaves `targets` null, and the UI
 * keeps its pre-target behaviour (no picker, unfiltered model lists). */
export function loadTargets(force = false): Promise<void> {
  if (targetsLoading) return targetsLoading;
  if (!force && get().targets) return Promise.resolve();
  set({ readinessLoading: true });
  targetsLoading = (async () => {
    try {
      let targets;
      try {
        // with the episode open: its show's own targets (a workflow, a Router model) too
        targets = await api().targets({ ready: true, ep: get().ep });
      } catch (e) {
        // readiness failing (ComfyUI busy, older server) mustn't lose the picker
        if (e instanceof ApiError && e.status === 404) throw e;
        targets = await api().targets({ ep: get().ep });
      }
      set({ targets, targetsError: null, readinessAt: Date.now() });
    } catch (e) {
      set({ targetsError: errText(e) });
    } finally {
      targetsLoading = null;
      set({ readinessLoading: false });
    }
  })();
  return targetsLoading;
}

/** Re-check what's installed (the What's missing panel's Refresh). */
export async function refreshReadiness(): Promise<void> {
  await loadTargets(true);
  const err = get().targetsError;
  if (err) host().toast("error", "Couldn't check the models", err);
}

/** Open the What's missing window, for one target or (null) all of them.
 * Readiness older than a minute is re-checked. */
/** The Models window, on `target`'s row (null: the list); `api`: Add a model from another API
 * opened (from Settings: on a provider, or with Add a provider open). */
export function openMissing(target: string | null = null, api?: MissingPanelState["api"]) {
  set({ missingPanel: { target, ...(api ? { api } : {}) }, menu: null });
  const at = get().readinessAt;
  if (!at || Date.now() - at > 60_000) void loadTargets(true);
}

export function closeMissing() {
  set({ missingPanel: null });
}

/**
 * The episode's default target (overrides.json `episode.target`): every shot
 * without a target of its own renders on it. `null` goes back to series.json's.
 */
export async function setEpisodeTarget(target: string | null): Promise<boolean> {
  const ep = get().ep;
  if (!ep) return false;
  return withBusy("episode-target", async () => {
    try {
      await api().putEpisodeTarget(ep, target);
      // every shot that follows the episode target changed: refetch both passes
      // and drop the cached shot details (their `target` / `effective` moved)
      set((s) => ({ details: keepDetails(s.details, ep, new Set(s.shot ? [`${s.pass}|${s.shot}`] : [])) }));
      await Promise.all((["final", "proxy"] as Pass[]).map((p) => (get().status[statusKey(ep, p)] || p === get().pass ? refreshEpisode(ep, p) : Promise.resolve(undefined))));
      if (get().shot) void loadDetail(get().shot!, get().pass, true, ep);
      const st = get().status[statusKey(ep, get().pass)];
      const label = (id: string | null | undefined) => get().targets?.targets.find((t) => t.id === id)?.label ?? id ?? "";
      host().toast(
        "success",
        target ? `The episode now renders on ${label(target)}` : `The episode is back on series.json's target${st?.target ? ` (${label(st.target)})` : ""}`,
        target ? "Every shot without a target of its own. Set in the editor (overrides.json); series.json isn't changed." : undefined,
      );
      return true;
    } catch (e) {
      report("Couldn't change the episode's target", e);
      return false;
    }
  });
}

/**
 * Phase 11: copy a target's repo workflow into ComfyUI's saved workflows, so it
 * can be opened and edited on the canvas. From then on that saved copy is what
 * the target renders. An existing file of that name is only replaced with
 * `overwrite` (the caller asks first).
 */
export async function installWorkflow(target: string, overwrite = false): Promise<boolean> {
  return withBusy(`workflow|${target}`, async () => {
    try {
      const r = await api().installWorkflow(target, { overwrite });
      await loadTargets(true);
      host().toast(
        "success",
        `${r.installed ?? "the workflow"} is now in ComfyUI's workflows`,
        r.renders === false
          ? "A scratch copy: renders keep using the workflow the target looks up."
          : "Open it in ComfyUI, edit and save — this target's renders use it from then on.",
      );
      return true;
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) return false;   // the caller confirms
      report("Couldn't copy the workflow to ComfyUI", e);
      return false;
    }
  });
}

/** Phase 11: delete that saved copy, so the target renders the repo's graph again. */
export async function revertWorkflow(target: string): Promise<boolean> {
  return withBusy(`workflow|${target}`, async () => {
    try {
      const r = await api().revertWorkflow(target);
      await loadTargets(true);
      host().toast(
        "success",
        r.deleted ? `${r.name} was removed from ComfyUI's workflows` : `ComfyUI had no ${r.name}`,
        r.deleted ? "This target renders the repo's workflow again." : undefined,
      );
      return true;
    } catch (e) {
      report("Couldn't remove the workflow from ComfyUI", e);
      return false;
    }
  });
}

// ---------------------------------------------------------------------------
// a show's own targets, from a ComfyUI workflow (Phase 12)
// ---------------------------------------------------------------------------

/** GET /seriesmith/workflows: what ComfyUI has saved, for the wizard's picker. */
export async function loadWorkflows(): Promise<WorkflowFile[]> {
  try {
    return await api().workflows();
  } catch (e) {
    report("Couldn't list ComfyUI's workflows", e);
    return [];
  }
}

/** POST /seriesmith/targets/inspect: the target.json a workflow suggests. */
export async function inspectTarget(req: { workflow?: string; graph?: unknown; id?: string; label?: string; kind?: "auto" | "video" | "image" }): Promise<TargetProposal | null> {
  const ep = get().ep;
  return withBusy("target-inspect", async () => {
    try {
      return await api().inspectTarget({ ...req, ep });
    } catch (e) {
      report("Couldn't read that workflow", e);
      return null;
    }
  });
}

/** PUT /seriesmith/targets/custom: save it (a draft until a render proves it). */
export async function saveCustomTarget(target: Record<string, unknown>,
  opts?: { scope?: "show" | "user"; limits?: Partial<Limits> | null }): Promise<boolean> {
  const ep = get().ep;
  if (!ep) return false;
  return withBusy("target-save", async () => {
    try {
      const r = await api().saveCustomTarget(ep, target, opts);
      await loadTargets(true);
      host().toast("success", `${r.id} is saved`,
        r.draft ? "A draft: render one shot on it from here, then enable it for shots." : undefined);
      return true;
    } catch (e) {
      const problems = e instanceof ApiError ? (e.data as { problems?: string[] })?.problems : undefined;
      report("That target can't be saved yet",
        problems?.length ? new Error(problems.join("; ")) : e);
      return false;
    }
  });
}

/** Save how a model's prompt is written and where its values go, for this show, then build: the
 * episode's shots hold their prompts, so they're compiled again. Empty goes back to the model's own. */
export async function savePromptTemplates(id: string, template: string, request: string,
  inputs?: Record<string, unknown>, args?: Record<string, unknown>): Promise<boolean> {
  const ep = get().ep;
  if (!ep) return false;
  return withBusy("prompt-save", async () => {
    try {
      await api().putTargetPrompt(ep, id, template, request, inputs, args);
      await loadTargets(true);
    } catch (e) {
      report("That template can't be saved", e);
      return false;
    }
    await build();
    return true;
  });
}

/** Change a video target's limits (PUT /seriesmith/targets/limits): a built-in's
 * on this machine, `null` putting it back as shipped; your own in its target.json. */
export async function saveTargetLimits(id: string, limits: Partial<Limits> | null): Promise<boolean> {
  const ep = get().ep;
  return withBusy("target-save", async () => {
    try {
      await api().putTargetLimits(ep, id, limits);
      await loadTargets(true);
      host().toast("success", limits ? `${id}'s limits are saved` : `${id} is back to its shipped limits`);
      return true;
    } catch (e) {
      const problems = e instanceof ApiError ? (e.data as { problems?: string[] })?.problems : undefined;
      report("Those limits can't be saved", problems?.length ? new Error(problems.join("; ")) : e);
      return false;
    }
  });
}

/** Clear `draft`: the target joins the shot and episode pickers. */
export async function enableCustomTarget(id: string, draft = false): Promise<boolean> {
  const ep = get().ep;
  if (!ep) return false;
  return withBusy("target-save", async () => {
    try {
      await api().setTargetDraft(ep, id, draft);
      await loadTargets(true);
      host().toast("success", draft ? `${id} is a draft again`
        : `${id} is ready: shots and episodes can render on it`);
      return true;
    } catch (e) {
      report("Couldn't change that target", e);
      return false;
    }
  });
}

export async function deleteCustomTarget(id: string): Promise<boolean> {
  const ep = get().ep;
  if (!ep) return false;
  return withBusy("target-save", async () => {
    try {
      await api().deleteCustomTarget(ep, id);
      await loadTargets(true);
      host().toast("success", `${id} was removed`);
      return true;
    } catch (e) {
      report("Couldn't remove that target", e);
      return false;
    }
  });
}

/**
 * The probe render of Phase 12c: one shot on a draft target, at the proxy pass,
 * so a wrong frame grid or a missing file shows up before the target is used
 * for real. Queued like any other render; watch the take to see how it went.
 */
export async function probeTarget(target: string, which?: string | null): Promise<boolean> {
  const ep = get().ep;
  const st = get().status[statusKey(ep ?? "", "proxy")] ?? get().status[statusKey(ep ?? "", "final")];
  // the shot asked for, else the episode's first
  const shot = which || st?.shots?.[0]?.shot;
  if (!ep || !shot) {
    host().toast("error", "Nothing to probe with", "Build the episode first: the probe renders its first shot.");
    return false;
  }
  return withBusy("target-probe", async () => {
    try {
      const r = await api().render({
        ep, pass: "proxy", shots: [shot], target, redo: true, seed_mode: "auto", seed: null,
        model: null, loras: null, steps: null, prompt: null, parent_take: null,
        note: `probe render for ${target}`, allow_missing_refs: true,
      });
      const err = r.errors?.[0]?.error || r.skipped?.[0]?.reason;
      if (err) {
        host().toast("error", `${target} couldn't render ${shot}`, err);
        return false;
      }
      host().toast("success", `${shot} is queued on ${target}`,
        "When the take finishes, look at it — then enable the target for shots.");
      return true;
    } catch (e) {
      report("Couldn't queue the probe render", e);
      return false;
    }
  });
}

const choicesLoading = new Map<string, Promise<void>>();

/** ComfyUI's choices for a combo widget a target binds (cached; failures are
 * quiet: the picker falls back to the generic list). */
export function loadWidgetChoices(classType: string, field: string): Promise<void> {
  const key = `${classType}|${field}`;
  if (get().widgetChoices[key]) return Promise.resolve();
  const running = choicesLoading.get(key);
  if (running) return running;
  const p = (async () => {
    try {
      const c = await api().widgetChoices(classType, field);
      if (c) set((s) => ({ widgetChoices: { ...s.widgetChoices, [key]: c } }));
    } catch {
      /* fall back to the generic list */
    } finally {
      choicesLoading.delete(key);
    }
  })();
  choicesLoading.set(key, p);
  return p;
}

const modelFilesLoading = new Map<string, Promise<void>>();

let presetsLoading: Promise<void> | null = null;

/** GET /seriesmith/presets, once (a server without the route: empty lists, the pickers stay text) */
/**
 * Keep one of your own looks or relights (POST /seriesmith/presets/own),
 * asking its name first; `picture` (a ref's take) becomes its tile. The
 * presets are read again, so it shows at once. True when kept.
 */
export async function saveOwnPreset(req: Omit<OwnPresetRequest, "label" | "picture">, suggested = "",
                                    picture?: { ref: string; view?: string | null; take?: number | null }): Promise<boolean> {
  const label = window.prompt(`Name this ${req.kind === "look" ? "look" : "relight"} (it's kept for every show on this machine):`, suggested);
  if (!label?.trim()) return false;
  const ep = get().ep;
  try {
    const p = await api().presetSaveOwn({ ...req, label: label.trim(), picture: picture && ep ? { ep, ...picture } : null });
    host().toast("success", `Saved “${p.label}”`, "Under Yours, in every show's presets.");
    await reloadPresets();
    return true;
  } catch (e) {
    report(`Couldn't save the ${req.kind}`, e);
    return false;
  }
}

/** Forget one of your own presets, after asking. */
export async function deleteOwnPreset(kind: "look" | "relight", id: string, label: string) {
  if (!confirm(`Remove your ${kind} “${label}”? Series that use its words keep them.`)) return;
  try {
    await api().presetDeleteOwn({ kind, id });
    await reloadPresets();
  } catch (e) {
    report(`Couldn't remove “${label}”`, e);
  }
}

/** The Picture window for one of your presets. */
export function openPresetPicture(kind: "look" | "relight", id: string, label: string) {
  set({ presetPictureAsk: { kind, id, label } });
}

export function closePresetPicture() {
  set({ presetPictureAsk: null });
}

let presetPoll: ReturnType<typeof setTimeout> | null = null;

/** While a picture of yours is rendering, read the presets again every few seconds
 * (the list makes a finished render the tile). */
function pollPresetRenders() {
  if (presetPoll) return;
  // loadPresets calls this again while one is still rendering
  presetPoll = setTimeout(() => {
    presetPoll = null;
    void reloadPresets();
  }, 4000);
}

/** A picture for one of your presets: from your work or a file of yours (`from` a
 * PresetPictureSource or a File), or rendered on the sample scene on `target`. */
export async function setPresetPicture(kind: "look" | "relight", id: string,
                                       how: { from: PresetPictureSource } | { file: File } | { target: string }): Promise<boolean> {
  try {
    if ("target" in how) {
      const backend = get().renderBackend || undefined;
      await api().presetRender({ kind, id, target: how.target, ...(backend ? { backend } : {}) });
      host().toast("info", "Rendering its picture", "It shows on the tile when it's done.");
      await reloadPresets();
      pollPresetRenders();
    } else {
      await ("file" in how
        ? api().presetPictureUpload({ kind, id, file: how.file })
        : api().presetPicture({ kind, id, from: how.from }));
      await reloadPresets();
    }
    return true;
  } catch (e) {
    report("Couldn't set the picture", e);
    return false;
  }
}

/** Read the presets again (after one of yours changed). */
export function reloadPresets(): Promise<void> {
  set({ presets: null });
  return loadPresets();
}

export function loadPresets(): Promise<void> {
  if (get().presets || presetsLoading) return presetsLoading ?? Promise.resolve();
  presetsLoading = (async () => {
    try {
      const presets = await api().presets();
      set({ presets });
      if ([...presets.look, ...presets.relight].some((x) => x.rendering)) pollPresetRenders();
    } catch {
      set({ presets: { relight: [], look: [], framing: [], camera: [], look_builder: [] } });
    } finally {
      presetsLoading = null;
    }
  })();
  return presetsLoading;
}

/** The modelFiles key of one target's model param, as listed for `backend`
 * ("": the episode's own backend, as the server decides). */
export function modelFilesKey(target: string, param: string, backend = ""): string {
  return `${target}|${param}|${backend}`;
}

/** GET /seriesmith/models for one target's model param (cached per target,
 * param and backend; failures are quiet: an older server has no such route,
 * and the picker keeps its flat list). `backend` "cloud": Comfy Cloud's files. */
export function loadModelFiles(target: string, param = "model", force = false, backend = ""): Promise<void> {
  const key = modelFilesKey(target, param, backend);
  if (!force && get().modelFiles[key]) return Promise.resolve();
  const running = modelFilesLoading.get(key);
  if (running) return running;
  const p = (async () => {
    try {
      const list = await api().modelFiles(target, param, get().ep, backend || null);
      set((s) => ({ modelFiles: { ...s.modelFiles, [key]: list } }));
    } catch {
      /* no route: the flat list */
    } finally {
      modelFilesLoading.delete(key);
    }
  })();
  modelFilesLoading.set(key, p);
  return p;
}

/**
 * Retarget a shot: the override's `target`, shared by both passes. `null` (or
 * the built target) goes back to the target the build compiled it for.
 */
export async function setShotTarget(shot: string, target: string | null, builtTarget?: string | null): Promise<boolean> {
  const ep = get().ep;
  if (!ep) return false;
  const value = overrideTargetValue(target, builtTarget, get().status[statusKey(ep, get().pass)]);
  return withBusy(`override|${shot}`, async () => {
    try {
      await api().putOverride({ ep, pass: get().pass, shot, both: true, fields: { target: value } });
      // shared by both passes: refetch both
      await Promise.all((["final", "proxy"] as Pass[]).flatMap((p) => [
        loadDetail(shot, p, true, ep),
        get().status[statusKey(ep, p)] ? refreshEpisode(ep, p) : Promise.resolve(undefined),
      ]));
      const label = (id: string | null | undefined) => get().targets?.targets.find((t) => t.id === id)?.label ?? id ?? "";
      host().toast(
        "success",
        value ? `${shot} now renders on ${label(value)}` : target ? `${shot} is back on ${label(target)} (no target of its own)` : `${shot} is back on its own target`,
        value ? "Both passes. Its prompt, model, LoRAs and steps come from the new target; a per-pass prompt override is ignored." : undefined,
      );
      return true;
    } catch (e) {
      report(`Couldn't change ${shot}'s target`, e);
      return false;
    }
  });
}

export async function loadConfig() {
  try {
    const config = await api().getConfig();
    set({ config, configError: null });
  } catch (e) {
    set({ configError: errText(e) });
  }
}

export async function saveRoots(roots: string[]) {
  return withBusy("config", async () => {
    try {
      const config = await api().putConfig(roots);
      set({ config, configError: null });
      await loadEpisodes();
      return true;
    } catch (e) {
      report("Couldn't save the project roots", e);
      return false;
    }
  });
}

let episodesLoading: Promise<void> | null = null;

/**
 * The episode list when it isn't loaded yet: the request already on its way
 * when there is one (the page's start and every episode picker on screen ask
 * at once; each asking for its own sent four, and each answer opened the
 * episode again), else nothing when it's loaded. loadEpisodes reads it again.
 */
export function ensureEpisodes(): Promise<void> {
  if (episodesLoading) return episodesLoading;
  if (get().episodes) return Promise.resolve();
  episodesLoading = loadEpisodes().finally(() => { episodesLoading = null; });
  return episodesLoading;
}

export async function loadEpisodes() {
  try {
    const episodes = await api().episodes();
    set({ episodes, episodesError: null });
    const s = get();
    const keep = s.ep && episodes.find((e) => sameEp(e.ep, s.ep));
    const ep = keep ? keep.ep : episodes[0]?.ep ?? null;
    if (ep !== s.ep) selectEpisode(ep);
    else if (ep && !s.status[statusKey(ep, s.pass)] && !s.statusLoading[statusKey(ep, s.pass)]) void openOnTakes(ep);
  } catch (e) {
    set({ episodesError: errText(e) });
  }
}

export function selectEpisode(ep: string | null) {
  set((s) => ({
    ep, shot: null, take: null, multi: [], anchor: null, viewer: null, menu: null, redo: null, renderAsk: null, upscaleAsk: null, postAsk: null, masterAsk: null, masterJob: null, refSel: null,
    cutPlay: { ...s.cutPlay, playing: false, pos: 0 },
    build: { busy: false, result: null, error: null },
    // Phase 9c: the Recording and voice-clip windows belong to one episode
    trackPanel: null, voiceClip: null, alignRun: null,
    // the gallery stays open, on the same scope, at the new episode's pictures
    gallery: s.gallery && { ...s.gallery, ref: null, seq: null, shot: null, open: null, at: null },
  }));
  if (ep) {
    // the shots only: the refs are fetched by whatever shows them first (useRefs),
    // so an open that never looks at a ref doesn't wait on them
    void openOnTakes(ep);
    // another show may have its own targets
    void loadTargets(true);
  }
}

/**
 * An episode opened on the pass that has its takes: when the pass this
 * browser is on has none and the other has some, it switches, saying so.
 * (A page remembers its own pass: ComfyUI's and the standalone's are
 * different pages, so one opened on proxy showed an all-final episode as
 * shots with no takes.)
 */
async function openOnTakes(ep: string) {
  await passWithTakes(ep);
  showFirst(ep);
}

async function passWithTakes(ep: string) {
  const pass = get().pass;
  const st = await refreshEpisode(ep, pass);
  if (!st || get().ep !== ep || get().pass !== pass) return;
  if (st.shots.some((x) => x.takes.length)) return;
  const other: Pass = pass === "proxy" ? "final" : "proxy";
  const ot = await refreshEpisode(ep, other);
  if (!ot || get().ep !== ep || get().pass !== pass || !ot.shots.some((x) => x.takes.length)) return;
  setPass(other);
  host().toast("info", `Showing ${other}`, `This episode's takes are all ${other}: ${pass} has none yet.`);
}

/** The take a shot shows by default: the cut's, else its newest that plays. */
function shownTake(x: ShotStatus): number | null {
  if (!x.cut.placeholder && x.cut.take != null && x.takes.some((t) => t.take === x.cut.take)) return x.cut.take;
  return [...x.takes].reverse().find((t) => t.status === "ok" && t.has_video)?.take ?? null;
}

/** Whether the take viewer has a place of its own in the page (the standalone page docks
 * it in the middle); elsewhere it is a window, open only when asked for. */
function viewerDocked(): boolean {
  return !!host().topBar;
}

/**
 * A selected shot in the take viewer, paused on its take in the cut: where the viewer
 * is docked, always (it is never empty with an episode open); where it is a window,
 * only when it is open on a shot's takes already. Play all, a ref's pictures, a cue's
 * window and a viewer floated over the storyboard are left as they are.
 */
function showSelected(shot: string | null) {
  const s = get();
  if (!shot || !s.ep) return;
  const v = s.viewer;
  if (v ? v.kind !== "takes" || v.floating : !viewerDocked() || s.simple) return;
  const x = s.status[statusKey(s.ep, s.pass)]?.shots.find((y) => y.shot === shot);
  if (!x) return;
  if (v && v.shot === shot && v.pass === s.pass) {
    // the shot it has: another of its takes picked in the list, shown alone
    if (v.mode === "single" && s.take != null && s.take !== v.a && x.takes.some((t) => t.take === s.take && t.mp4)) {
      set({ viewer: { ...v, a: s.take, paused: true } });
    }
    return;
  }
  const a = s.take != null && x.takes.some((t) => t.take === s.take) ? s.take : shownTake(x);
  // nothing of it to show: a docked viewer goes back to what it had only when that was nothing
  if (a == null && !v) return;
  set({ viewer: { kind: "takes", shot, pass: s.pass, a, b: null, mode: "single", target: "a", paused: true } });
}

/** An episode just opened where the viewer is docked: its first shot with a take, shown. */
function showFirst(ep: string) {
  const s = get();
  if (!viewerDocked() || s.simple || s.ep !== ep || s.viewer || s.shot) return;
  const first = s.status[statusKey(ep, s.pass)]?.shots.find((x) => !x.orphan && !x.cut.out && shownTake(x) != null);
  if (first) select(first.shot, shownTake(first));
}

export function setPass(pass: Pass) {
  if (pass === get().pass) return;
  set({ pass, take: null, menu: null });
  void refreshEpisode();
  const shot = get().shot;
  if (shot) void loadDetail(shot);
}

export function setZoom(zoom: number) {
  set({ zoom });
}

// ---------------------------------------------------------------------------
// episode status and shot detail
// ---------------------------------------------------------------------------

const inflight = new Map<string, Promise<EpisodeStatus | undefined>>();
/** A refresh asked for while one is running: that one may have been read before
 * the change the caller just made (a pick, a queued take), so one more runs when
 * it ends. Every caller in the meantime shares it. */
const followUp = new Map<string, Promise<EpisodeStatus | undefined>>();
/** Picks shown before the server's status has them (showPick), per status key:
 * a status read before the pick would put the old take back, so each is laid
 * over every status whose request started before it was made. */
const shownPicks = new Map<string, { shot: string; take: number; at: number }[]>();

/** Phase 9b: a status fetched while cut edits are still being saved would undo
 * them on screen (and the next edit, written from it, would drop them): the
 * cut's actions lay the edits in flight over each fetched status. */
type StatusHook = (ep: string, pass: Pass, st: EpisodeStatus) => EpisodeStatus;
let statusHook: StatusHook | null = null;

export function setStatusHook(h: StatusHook | null) {
  statusHook = h;
}

/** Called after each status a refresh brings (the mix is fetched with its pass's status). */
const statusLoaded = new Set<(ep: string, pass: Pass) => void>();

export function onStatusLoaded(fn: (ep: string, pass: Pass) => void): () => void {
  statusLoaded.add(fn);
  return () => void statusLoaded.delete(fn);
}

/** A music cue's take landed (seriesmith.cue): cueActions listens. */
const cueEvents = new Set<(d: { ep?: string; cue?: string; take?: number; status?: string }) => void>();

export function onCueEvent(fn: (d: { ep?: string; cue?: string; take?: number; status?: string }) => void): () => void {
  cueEvents.add(fn);
  return () => void cueEvents.delete(fn);
}

/** A shot's effects take landed (seriesmith.fx): an open effects menu listens. */
export type FxEvent = { ep?: string; pass?: string; shot?: string; take?: number; status?: string };
const fxEvents = new Set<(d: FxEvent) => void>();

export function onFxEvent(fn: (d: FxEvent) => void): () => void {
  fxEvents.add(fn);
  return () => void fxEvents.delete(fn);
}

export function refreshEpisode(ep = get().ep, pass = get().pass): Promise<EpisodeStatus | undefined> {
  if (!ep) return Promise.resolve(undefined);
  const key = statusKey(ep, pass);
  const running = inflight.get(key);
  if (running) {
    let next = followUp.get(key);
    if (!next) {
      // the running one's finally has cleared `inflight` by the time this runs
      next = running.then(() => {
        followUp.delete(key);
        return refreshEpisode(ep, pass);
      });
      followUp.set(key, next);
    }
    return next;
  }
  const p = (async () => {
    set((s) => ({ statusLoading: { ...s.statusLoading, [key]: true } }));
    const started = Date.now();
    try {
      const raw = await api().episode(ep, pass);
      // Phase 9b: cut edits still on their way to the server stay applied
      const st = statusHook ? statusHook(ep, pass, raw) : raw;
      set((s) => {
        const statusError = { ...s.statusError };
        delete statusError[key];
        return { status: { ...s.status, [key]: st }, statusError };
      });
      const picks = (shownPicks.get(key) ?? []).filter((p) => p.at > started);
      if (picks.length) shownPicks.set(key, picks);
      else shownPicks.delete(key);
      for (const p of picks) layPick(key, pass, p.shot, p.take);
      void afterStatus(ep, pass, st);
      statusLoaded.forEach((f) => f(ep, pass));
      return st;
    } catch (e) {
      set((s) => ({ statusError: { ...s.statusError, [key]: errText(e) } }));
      return undefined;
    } finally {
      set((s) => {
        const statusLoading = { ...s.statusLoading };
        delete statusLoading[key];
        return { statusLoading };
      });
      inflight.delete(key);
    }
  })();
  inflight.set(key, p);
  return p;
}

/** After a status load: fetch the other pass if a placeholder needs it, and learn
 * the prompt ids of queued takes so websocket progress can be matched to them. */
async function afterStatus(ep: string, pass: Pass, st: EpisodeStatus) {
  const other = st.shots.some((s) => s.cut.placeholder && s.cut.pass !== pass);
  if (other) {
    const op: Pass = pass === "proxy" ? "final" : "proxy";
    if (!get().status[statusKey(ep, op)]) void refreshEpisode(ep, op);
  }
  const known = new Set(Object.values(get().prompts).map((r) => `${r.pass}|${r.shot}|${r.take}`));
  const learned: Record<string, TakeRef> = {};
  const needDetail: string[] = [];
  for (const s of st.shots) {
    for (const t of s.takes) {
      if (t.status !== "queued" || known.has(`${pass}|${s.shot}|${t.take}`)) continue;
      if (t.comfy_prompt_id) learned[t.comfy_prompt_id] = { ep, pass, shot: s.shot, take: t.take };
      else if (!needDetail.includes(s.shot)) needDetail.push(s.shot);
    }
  }
  // servers from before comfy_prompt_id: one /seriesmith/shot per shot with a queued take
  for (const shot of needDetail.slice(0, 24)) {
    const d = await loadDetail(shot, pass, true, ep);
    for (const t of d?.takes ?? []) {
      const pid = t.sidecar?.comfy_prompt_id;
      if (t.status === "queued" && pid) learned[pid] = { ep, pass, shot, take: t.take };
    }
  }
  if (Object.keys(learned).length) set((s) => ({ prompts: { ...s.prompts, ...learned } }));
  if (st.shots.some((s) => s.takes.some((t) => t.status === "queued"))) void refreshQueue();
}

/** Which of our prompts ComfyUI is running / has pending (ComfyUI's own /queue). */
export async function refreshQueue() {
  try {
    const q = await api().comfyQueue();
    set({ running: q.running[0] ?? null, pending: q.pending });
  } catch {
    /* informational only */
  }
}

export async function loadDetail(shot: string, pass = get().pass, force = false, ep = get().ep,
                                 target: string | null = null): Promise<ShotDetail | undefined> {
  if (!ep) return undefined;
  const key = detailKey(ep, pass, shot, target);
  if (!force && get().details[key]) return get().details[key];
  try {
    const d = await api().shot(ep, pass, shot, target);
    set((s) => {
      const detailError = { ...s.detailError };
      delete detailError[key];
      return { details: { ...s.details, [key]: d }, detailError };
    });
    return d;
  } catch (e) {
    set((s) => ({ detailError: { ...s.detailError, [key]: errText(e) } }));
    return undefined;
  }
}

let refreshTimer: ReturnType<typeof setTimeout> | null = null;

/** Coalesce bursts of events into one refetch of what's on screen. */
export function scheduleRefresh(delay = 200) {
  if (refreshTimer) clearTimeout(refreshTimer);
  refreshTimer = setTimeout(() => {
    refreshTimer = null;
    const s = get();
    if (!s.ep) return;
    const ep = s.ep;
    // every loaded pass of this episode
    for (const key of Object.keys(s.status)) {
      const [e, p] = key.split("|");
      if (e === ep) void refreshEpisode(ep, p as Pass);
    }
    if (!s.status[statusKey(ep, s.pass)]) void refreshEpisode();
    const onScreen = new Set<string>();
    if (s.shot) onScreen.add(`${s.pass}|${s.shot}`);
    if (s.viewer) onScreen.add(`${s.viewer.pass}|${s.viewer.shot}`);
    if (s.redo) onScreen.add(`${s.redo.pass}|${s.redo.shot}`);
    // drop cached details for this episode; the ones on screen stay until their
    // refetch replaces them (dropping them unmounted the inspector's form, and a
    // take landing took the edit in it with it)
    set((st) => ({ details: keepDetails(st.details, ep, onScreen) }));
    for (const k of onScreen) {
      const [p, shot] = k.split("|");
      void loadDetail(shot, p as Pass, true, ep);
    }
  }, delay);
}

// ---------------------------------------------------------------------------
// selection and floating UI
// ---------------------------------------------------------------------------

export function select(shot: string | null, take: number | null = null) {
  // a shot outside the selection (a key, a link) leaves it
  set((s) => ({ shot, take, ...(shot && s.multi.includes(shot) ? {} : { multi: [], anchor: shot }) }));
  if (shot) void loadDetail(shot);
  showSelected(shot);
}

/** A click on a shot's row, tile or clip: alone, or with Ctrl/⌘ and Shift several (lib/multiSelect). */
export function clickShot(shot: string, take: number | null, mods: Mods) {
  const s = get();
  const st = s.ep ? s.status[statusKey(s.ep, s.pass)] : undefined;
  const order = (st?.shots ?? []).filter((x) => !x.orphan).map((x) => x.shot);
  const next = clickSelection({ shot: s.shot, multi: s.multi, anchor: s.anchor }, shot, order, mods);
  const same = next.shot === s.shot;
  set({ ...next, take: next.shot === shot ? take : same ? s.take : null });
  if (next.shot) void loadDetail(next.shot);
  // one shot clicked alone: several picked with Ctrl or Shift leave the viewer where it is
  if (next.shot === shot && !next.multi.length) showSelected(shot);
}

export function clearMulti() {
  set({ multi: [] });
}

/** A dub track of each shot: the shot rendered for its sound only on a voice model
 * (H3 Ref2VA at 64x64 unless another is chosen), its voices cloned, kept apart from
 * its takes to dub the shot with (the Sound dialog). */
export function generateDubTracks(shots: string[], target: string | null = null, thenRender = false) {
  const s = get();
  if (!s.ep || !shots.length) return;
  // the series' voice model when it renders dub tracks, else H3 Ref2VA
  target = target ?? dubTrackDefault(s.refDefaults[s.ep]);
  if (thenRender) {
    // a shot whose own model can't dub a track would make one for nothing
    const st = s.status[statusKey(s.ep, s.pass)];
    const def = seriesDefaultTarget(s.targets, st);
    const no = cantDub(s.targets, shots, (id) => shotTarget(st?.shots.find((x) => x.shot === id), def));
    if (no.length) {
      host().toast("warn", `${no.join(", ")} can't be dubbed on ${no.length === 1 ? "its" : "their"} model`,
        "Render them on an H3 or LTX model for that. " + (no.length < shots.length ? "The rest are queued." : ""));
      shots = shots.filter((x) => !no.includes(x));
      if (!shots.length) return;
    }
  }
  // the voice model isn't installed here: show it in Features, ticked to install
  if (dubTrackBlock(s.targets, target)) {
    return openFeatures(true, `target:${target}`);
  }
  if (shots.length > 8 && !confirm(`Queue ${shots.length} dub tracks${thenRender ? `, each then dubbed and rendered` : ""}?`)) return;
  void queueRender({ ...baseRender(s.ep, s.pass, shots, false, target), redo: true, dub_track: true,
                     note: "dub track", ...(thenRender ? { then_render: true } : {}) });
}

/** The Sound dialog, for these shots; `focus` "cut": at what the cut plays (Replace audio…). */
export function openSound(shots: string[], focus: "cut" | null = null) {
  set({ soundAsk: shots.length ? { shots, focus } : null, menu: null });
}

export function closeSound() {
  set({ soundAsk: null });
}

/** Set shots' sound (null: back to the script's); their takes made otherwise go stale. */
export async function setSound(shots: string[], sound: ShotSound | null): Promise<boolean> {
  const ep = get().ep;
  if (!ep || !shots.length) return false;
  return withBusy(`sound|${shots.join(",")}`, async () => {
    try {
      await api().putSound(ep, shots, sound);
      scheduleRefresh(0);
      return true;
    } catch (e) {
      report("Couldn't set the sound", e);
      return false;
    }
  });
}

/** Queue the selected shots: a new take of each (its first at the built seed, else a
 * new seed, as Generate does), or the Render dialog first. */
export function renderSelected(ask = false) {
  const s = get();
  const shots = selectedShots(s);
  if (!shots.length) return;
  const title = `Render ${shots.length === 1 ? shots[0] : `${shots.length} selected shots`}`;
  if (ask) set({ renderAsk: { shots, pass: s.pass, redo: true, seedMode: "auto", title }, menu: null });
  else requestRender(shots, true, title, "auto");
}

export function toggleExpanded(shot: string) {
  set((s) => ({ expanded: { ...s.expanded, [shot]: !s.expanded[shot] } }));
}

export function toggleSequence(key: string) {
  set((s) => ({ collapsedSeq: { ...s.collapsedSeq, [key]: !s.collapsedSeq[key] } }));
}

export function openViewer(shot: string, a: number | null, b: number | null = null, mode?: CompareMode, pass = get().pass) {
  const prev = get().viewer;
  set({
    viewer: {
      kind: "takes",
      shot,
      pass,
      a,
      b,
      mode: mode ?? (b != null ? "side" : prev?.mode === "single" || !prev ? "single" : prev.mode),
      target: b != null || mode === "side" || mode === "wipe" ? "b" : "a",
      ...(prev?.floating ? { floating: true } : {}),
    },
    menu: null,
    shot,
    take: a,
  });
  void loadDetail(shot, pass);
}

export function updateViewer(patch: Partial<NonNullable<AppState["viewer"]>>) {
  const v = get().viewer;
  if (v) set({ viewer: { ...v, ...patch } });
}

export function closeViewer() {
  set((s) => ({ viewer: null, cutPlay: { ...s.cutPlay, playing: false }, audition: null }));
}

// where focus was when a context menu opened: its keys (space, J/K/L, the
// arrows) belong there again once an item has run
let menuFrom: HTMLElement | null = null;

export function openMenu(x: number, y: number, shot: string, take: number | null, pass = get().pass,
  frame: number | "last" | null = null) {
  const at = typeof document !== "undefined" ? document.activeElement : null;
  menuFrom = at instanceof HTMLElement && at !== document.body ? at : null;
  set({ menu: { x, y, shot, take, pass, ...(frame != null ? { frame } : {}) } });
}

/** After a menu item has run: focus back where the menu was opened (else the
 * timeline), so its keys work, unless the item put focus somewhere itself (a
 * dialog). Without it focus fell to the page and space did nothing. */
export function refocusAfterMenu() {
  const back = menuFrom;
  menuFrom = null;
  if (typeof requestAnimationFrame === "undefined") return;
  requestAnimationFrame(() => {
    const now = document.activeElement;
    if (now && now !== document.body) return;
    const el = back?.isConnected ? back : document.querySelector<HTMLElement>(".h3-timeline");
    el?.focus({ preventScroll: true });
  });
}

export function closeMenu() {
  if (get().menu) set({ menu: null });
}

export function openRedo(shot: string, parent: number | null, pass = get().pass) {
  set({ redo: { shot, parent, pass }, menu: null });
  void loadDetail(shot, pass);
  void loadModels();
}

export function closeRedo() {
  set({ redo: null });
}

export function openRangeRedo(shot: string, take: number, pass = get().pass) {
  set({ rangeRedo: { shot, take, pass }, menu: null });
  void loadDetail(shot, pass);
}

export function closeRangeRedo() {
  set({ rangeRedo: null });
}

export function openSidecar(shot: string, take: number, pass = get().pass) {
  set({ sidecar: { shot, take, pass }, menu: null });
  void loadDetail(shot, pass);
}

export function closeSidecar() {
  set({ sidecar: null });
}

let toastId = 0;
export function pushToast(t: Omit<AppState["toasts"][number], "id">, ms = 6000) {
  const id = ++toastId;
  set((s) => ({ toasts: [...s.toasts, { ...t, id }].slice(-5) }));
  setTimeout(() => dismissToast(id), t.severity === "error" ? ms * 2 : ms);
}

export function dismissToast(id: number) {
  set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) }));
}

// ---------------------------------------------------------------------------
// the cut
// ---------------------------------------------------------------------------

export async function pickTake(shot: string, take: number | null, fromPass: Pass | null = null) {
  const s = get();
  if (!s.ep) return;
  const ep = s.ep;
  const pass = s.pass;
  const req = { ep, pass, shot, take, from_pass: fromPass && fromPass !== pass ? fromPass : null };
  // Phase 9b: a locked clip keeps its take (the server answers 409 too)
  if (s.status[statusKey(ep, pass)]?.shots.find((x) => x.shot === shot)?.cut?.locked) {
    host().toast("warn", `${shot} is locked`, `A locked clip keeps its take. Unlock it from its menu to change it.`);
    return;
  }
  return withBusy(`pick|${shot}`, async () => {
    try {
      await api().pick(req);
    } catch (e) {
      if (e instanceof ApiError && e.status === 409 && (e.data as { locked?: unknown } | undefined)?.locked === true) {
        // Phase 9b: locked on the server (this view was out of date): the lock wins
        host().toast("warn", `${shot} is locked`, `A locked clip keeps its take. Unlock it from its menu to change it.`);
        void refreshEpisode(ep, pass);
        return;
      }
      if (e instanceof ApiError && e.status === 409 && take != null) {
        if (!confirm(`${errText(e)}\n\nPick ${shot} ${tn(take)} anyway?`)) return;
        try {
          await api().pick({ ...req, force: true });
        } catch (e2) {
          report(`Couldn't pick ${shot} ${tn(take)}`, e2);
          return;
        }
      } else {
        report(`Couldn't pick ${shot} ${take != null ? tn(take) : "latest"}`, e);
        return;
      }
    }
    host().toast("success", take != null ? `${shot}: the ${pass} cut now uses ${tn(take)}` : `${shot}: back to the latest usable take`);
    // show the pick at once; the status that follows (this refresh, and the
    // server's seriesmith.episode event) fills in everything else
    if (take != null && (!fromPass || fromPass === pass)) showPick(ep, pass, shot, take);
    void refreshEpisode(ep, pass);
  });
}

/** Lay a pick over the loaded status, from the take's own summary, so the cut
 * shows it before the episode status comes back. */
function showPick(ep: string, pass: Pass, shot: string, take: number) {
  const key = statusKey(ep, pass);
  const list = (shownPicks.get(key) ?? []).filter((p) => p.shot !== shot);
  shownPicks.set(key, [...list, { shot, take, at: Date.now() }]);
  layPick(key, pass, shot, take);
}

function layPick(key: string, pass: Pass, shot: string, take: number) {
  set((s) => {
    const st = s.status[key];
    const row = st?.shots.find((x) => x.shot === shot);
    const t = row?.takes.find((x) => x.take === take);
    if (!st || !row || !t) return {};
    const usable = t.status === "ok" && t.has_video;
    const own = row.cut.audio == null;
    const cut = {
      ...row.cut, take, picked: true, pass, placeholder: false, usable,
      frames: usable ? t.frames ?? null : null,
      fps: (usable ? t.fps : null) ?? row.cut.fps,
      ...(own ? { audio_file: t.audio ?? null, audio_why: null } : {}),
    };
    const shots = st.shots.map((x) => (x === row ? { ...row, cut } : x));
    return { status: { ...s.status, [key]: { ...st, shots } } };
  });
}

// ---------------------------------------------------------------------------
// build, render, cancel, assemble
// ---------------------------------------------------------------------------

export async function build() {
  const ep = get().ep;
  if (!ep) return;
  set({ build: { busy: true, result: null, error: null } });
  try {
    const result = await api().build(ep);
    set({ build: { busy: false, result, error: null } });
    if (!result.ok) host().toast("error", "The build failed", firstError(result));
    else host().toast("success", "Built both passes");
    await loadEpisodes();
    scheduleRefresh(0);
  } catch (e) {
    set({ build: { busy: false, result: null, error: errText(e) } });
    report("Build didn't run", e);
  }
}

function firstError(r: { passes: Partial<Record<Pass, { ok: boolean; error: string }>>; error?: string }): string {
  for (const p of ["final", "proxy"] as Pass[]) {
    const x = r.passes[p];
    if (x && !x.ok) return `${p}: ${x.error}`;
  }
  // a build that couldn't start has no passes, only `error`
  return r.error ?? "";
}

export function baseRender(ep: string, pass: Pass, shots: string[], allowMissingRefs = false, target: string | null = null, allowModelMismatch = false): RenderRequest {
  const r: RenderRequest = {
    ep, pass, shots, redo: false, seed_mode: "auto", seed: null, model: null, loras: null,
    steps: null, prompt: null, parent_take: null, note: "",
  };
  // only sent when set: false is the server's default, and older servers don't know it
  if (allowMissingRefs) r.allow_missing_refs = true;
  // the same for a one-off target (Phase 8)
  if (target) r.target = target;
  // and for "render anyway (model mismatch)"
  if (allowModelMismatch) r.allow_model_mismatch = true;
  return r;
}

export interface RenderToast {
  severity: "success" | "info" | "warn";
  summary: string;
  detail: string;
  /** a "What's missing" button: the targets the skipped shots need files for
   * (empty: the server didn't name them) */
  missingTargets?: string[];
}

/** Skips for missing files, one line per file (or reason) with the shots it
 * stopped: a whole episode on a target without its LoRA is one line, not 45. */
function missingFilesDetail(skips: RenderSkip[]): string {
  const byLine = new Map<string, string[]>();
  for (const x of skips) {
    const f = skipMissingFiles(x);
    const keys = f.length ? f.map((m) => `${m.want}${m.folder ? ` (${folderPath(m.folder)})` : ""}`) : [x.reason];
    for (const k of keys) byLine.set(k, [...(byLine.get(k) ?? []), x.shot]);
  }
  const MAX = 6;
  return [...byLine].map(([k, shots]) => {
    const list = shots.length > MAX ? `${shots.slice(0, MAX).join(", ")} and ${shots.length - MAX} more` : shots.join(", ");
    return `${k}: ${list}`;
  }).join("\n");
}

/** The toasts after a render call: what queued, what was skipped and why, what failed. */
export function renderReport(r: RenderResult, targetLabel: (id: string) => string = (id) => id): RenderToast[] {
  const out: RenderToast[] = [];
  if (r.queued.length) {
    out.push({ severity: "success", summary: `Queued ${r.queued.length} take${r.queued.length > 1 ? "s" : ""}`, detail: r.queued.map((q) => `${q.shot} ${tn(q.take)}`).join(", ") });
  }
  const skipped = r.skipped ?? [];
  const files = skipped.filter(isMissingFileSkip);
  const rest = skipped.filter((x) => !isMissingFileSkip(x));
  if (files.length) {
    const targets = [...new Set(files.map((x) => x.target).filter((t): t is string => !!t))];
    const what = targets.length === 1 ? `${targetLabel(targets[0])} isn't ready` : "required model files missing";
    out.push({
      severity: "warn",
      summary: `Skipped ${files.length} shot${files.length > 1 ? "s" : ""}: ${what}`,
      detail: missingFilesDetail(files) + "\nDownload the files (What's missing), then Refresh there and render again.",
      missingTargets: targets,
    });
  }
  const missing = rest.filter((x) => x.missing_refs?.length);
  const mismatch = rest.filter((x) => !x.missing_refs?.length && x.model_mismatch?.length);
  const other = rest.filter((x) => !x.missing_refs?.length && !x.model_mismatch?.length);
  if (mismatch.length) {
    out.push({
      severity: "warn",
      summary: `Skipped ${mismatch.length} shot${mismatch.length > 1 ? "s" : ""}: model mismatch`,
      detail: mismatch.map((x) => `${x.shot}: ${x.model_mismatch!.map((m) => m.message).join("; ")}`).join("\n") +
        "\nPick a model of the right family, or Redo… with “Render anyway (model mismatch)”.",
    });
  }
  if (missing.length) {
    out.push({
      severity: "warn",
      summary: `Skipped ${missing.length} shot${missing.length > 1 ? "s" : ""}: missing refs`,
      detail: missing.map((x) => `${x.shot}: ${x.missing_refs!.map((m) => `${m.slot} ${m.path}`).join(", ")}`).join("\n") +
        "\nMake the refs in the Refs tab, or render anyway (missing pictures become flat grey).",
    });
  }
  if (other.length) {
    out.push({
      severity: r.queued.length ? "info" : "warn",
      summary: r.queued.length ? `Skipped ${other.length} shot${other.length > 1 ? "s" : ""}` : "Nothing queued",
      detail: other.map((x) => `${x.shot}: ${x.reason}`).join("\n"),
    });
  }
  if (!out.length && !r.errors?.length) out.push({ severity: "info", summary: "Nothing to queue", detail: "" });
  return out;
}

/** Queue takes and remember their prompt ids. Returns the result, or undefined on error. */
export async function queueRender(req: RenderRequest): Promise<RenderResult | undefined> {
  const key = `render|${req.pass}|${req.shots.join(",")}`;
  return withBusy(key, async () => {
    try {
      // seriesmith: the session's backend, when one was chosen (the render dialog)
      const backend = req.backend ?? (get().renderBackend || null);
      // the session's retries (the render dialogs' Retry row), on what isn't a dub track
      const rt = get().renderRetry;
      const retry = req.retry ?? (!req.dub_track && (rt.tries > 0 || rt.fallback) ? rt : undefined);
      const r = await api().render({ ...req, ...(backend ? { backend } : {}), ...(retry ? { retry } : {}) });
      const learned: Record<string, TakeRef> = {};
      for (const q of r.queued) learned[q.prompt_id] = { ep: req.ep, pass: req.pass, shot: q.shot, take: q.take };
      set((s) => ({ prompts: { ...s.prompts, ...learned } }));
      const label = (id: string) => get().targets?.targets.find((t) => t.id === id)?.label ?? id;
      for (const t of renderReport(r, label)) {
        if (!t.missingTargets) {
          host().toast(t.severity, t.summary, t.detail || undefined);
          continue;
        }
        // the target: the one the server named, else this run's, else all of them
        const one = t.missingTargets.length === 1 ? t.missingTargets[0] : !t.missingTargets.length && req.target ? req.target : null;
        host().toast(t.severity, t.summary, t.detail || undefined, { label: "What's missing", run: () => openMissing(one) });
        // what's installed may have changed since the list was loaded
        void loadTargets(true);
      }
      for (const x of r.errors ?? []) host().toast("error", `${x.shot} didn't queue`, x.error);
      scheduleRefresh(0);
      return r;
    } catch (e) {
      report("Render request failed", e);
      return undefined;
    }
  });
}

export function renderShots(shots: string[], redo = false, allowMissingRefs = false,
                            target: string | null = null, seedMode: SeedMode = "auto") {
  const s = get();
  if (!s.ep || !shots.length) return Promise.resolve(undefined);
  return queueRender({ ...baseRender(s.ep, s.pass, shots, allowMissingRefs, target), redo,
                       seed_mode: seedMode });
}

/**
 * Render with a look first: if any of `shots` is missing refs, open the render
 * dialog (which lists what will be skipped and offers "render anyway");
 * otherwise queue straight away (confirming big batches).
 */
export function requestRender(shots: string[], redo = false, title?: string,
                              seedMode: SeedMode = "auto") {
  const s = get();
  const st = s.ep ? s.status[statusKey(s.ep, s.pass)] : undefined;
  if (!s.ep || !shots.length) return;
  const { blocked } = splitByMissingRefs(st?.shots ?? [], shots);
  // a shot on a target that isn't ready would be skipped: show the dialog, which says so
  const def = seriesDefaultTarget(s.targets, st);
  const notReady = shots.some((id) => readinessOf(s.targets, shotTarget(st?.shots.find((x) => x.shot === id), def))?.status === "not_ready");
  if (blocked.length || notReady) {
    set({ renderAsk: { shots, pass: s.pass, redo, seedMode,
                       title: title ?? `Render ${shots.length === 1 ? shots[0] : `${shots.length} shots`}` }, menu: null });
    return;
  }
  const paid = paidRuns(shots);
  if (paid.n > 1) {
    if (!confirm(`${paid.n === shots.length ? `All ${paid.n}` : `${paid.n} of these ${shots.length}`} renders go to a paid `
      + `backend (${paid.where}): each is billed to your Comfy account.\n\nQueue them?`)) return;
  } else if (shots.length > 8 && !confirm(`Queue ${shots.length} ${s.pass} renders?`)) return;
  void renderShots(shots, redo, false, null, seedMode);
}

/**
 * Make the finals of Seedance drafts ({shot: its proxy draft take}): each a
 * paid 1080p render of that draft as drawn (POST /seriesmith/render with
 * from_draft). The caller has asked (the dialog, or the take's menu).
 */
export async function makeFinalsFromDrafts(picks: Record<string, number>): Promise<boolean> {
  const ep = get().ep;
  const shots = Object.keys(picks);
  if (!ep || !shots.length) return false;
  const r = await queueRender({ ...baseRender(ep, "final", shots), redo: true, from_draft: picks });
  if (!r) return false;
  const n = r.queued?.length ?? 0;
  if (n) host().toast("success", `${n} final${n > 1 ? "s" : ""} from drafts queued`,
    "1080p on Seedance: they arrive in the final pass when they're done.");
  return n > 0;
}

/** The Finals from drafts window. */
export function openDrafts(open = true) {
  set({ draftsOpen: open, menu: null });
}

/** The storyboard window. */
export function openStoryboard(open = true) {
  set({ storyboardOpen: open, menu: null });
}

/** The guide (components/FilmPath.tsx): where the open episode has got to, and what's next. */
export function openFilmPath(open = true) {
  set({ filmPath: open, menu: null });
}

/** A backend that bills (Comfy Cloud, Router, a deployment); "" is each shot's own. */
export function isPaidBackend(name: string | null | undefined): boolean {
  return !!name && name !== "local";
}

/** How many of `shots` would go to a paid backend: all of them when Render on
 * names one, else those whose model only runs hosted (a Router model). */
export function paidRuns(shots: string[]): { n: number; where: string } {
  const s = get();
  if (isPaidBackend(s.renderBackend)) return { n: shots.length, where: s.renderBackend };
  const st = s.ep ? s.status[statusKey(s.ep, s.pass)] : undefined;
  const def = seriesDefaultTarget(s.targets, st);
  const hosted = (id: string) => {
    const t = s.targets?.targets.find((x) => x.id === shotTarget(st?.shots.find((x) => x.shot === id), def));
    const b = (t?.capabilities as { backends?: string[] } | undefined)?.backends;
    return !!b && b.length > 0 && !b.includes("local");
  };
  return { n: shots.filter(hosted).length, where: "Router" };
}

/**
 * P2: re-render the shots whose newest take is stale — the script, a reference,
 * the preset or the target changed since it rendered. At each shot's **built**
 * seed (`seed_mode: "same"`, which is `stable_seed`), so the new take differs
 * from the old one by the edit and nothing else. A take that was itself a redo
 * on a rolled seed therefore goes back to the built seed: that is the shot as it
 * would render now, which is the question being asked.
 */
export function renderStale() {
  const s = get();
  const st = s.ep ? s.status[statusKey(s.ep, s.pass)] : undefined;
  const ids = staleShots(st?.shots);
  if (!ids.length) return;
  requestRender(ids, true, `Re-render ${ids.length} stale shot(s)`, "same");
}

/**
 * Re-render a sequence (its header's Re-render…): every shot of it as a new
 * take with the same seed, so a relight or a character change is all that
 * differs. Asks first; a shot whose refs aren't picked yet goes through the
 * render dialog, as any render does.
 */
export function renderSequence(sequence: string, shots: string[]) {
  if (!shots.length) return;
  // requestRender asks itself past 8 shots or for a paid backend
  const asks = shots.length > 8 || paidRuns(shots).n > 1;
  if (!asks && !confirm(`Re-render ${sequence}: ${shots.length} shot${shots.length === 1 ? "" : "s"}, new takes with the same seeds?`)) return;
  requestRender(shots, true, `Re-render ${sequence}`, "same");
}

export function closeRenderAsk() {
  set({ renderAsk: null });
}

export async function cancelTake(ref: TakeRef) {
  return withBusy(`cancel|${ref.pass}|${ref.shot}|${ref.take}`, async () => {
    try {
      await api().cancel(ref);
      host().toast("info", `Cancelled ${ref.shot} ${tn(ref.take)}`);
      scheduleRefresh(0);
    } catch (e) {
      report(`Couldn't cancel ${ref.shot} ${tn(ref.take)}`, e);
    }
  });
}

/**
 * Phase 13: queue upscales (POST /seriesmith/upscale): named final takes, or the
 * final cut's take of each of `shots` (null: the whole final cut). Says what
 * was queued and why anything wasn't; the seriesmith.upscale events refresh the
 * status as each one finishes.
 */
export async function upscale(req: Omit<UpscaleRequest, "ep">, busyKey: string) {
  const s = get();
  if (!s.ep) return;
  const ep = s.ep;
  set({ menu: null });
  return withBusy(`upscale|${busyKey}`, async () => {
    try {
      const r = await api().upscale({ ep, ...req });
      const n = r.queued.length;
      const why = [...r.errors.map((x) => `${x.shot}: ${x.error}`), ...r.skipped.map((x) => `${x.shot}: ${x.reason}`)];
      host().toast(r.errors.length ? "warn" : n ? "info" : "warn",
                   n ? `Queued ${n} upscale${n === 1 ? "" : "s"}` : "Nothing to upscale",
                   why.slice(0, 6).join("\n") + (why.length > 6 ? `\n… and ${why.length - 6} more` : ""));
      scheduleRefresh(0);
    } catch (e) {
      report("Couldn't upscale", e);
    }
  });
}

/** Phase 13: the Upscale dialog for one take, either pass (`redo`: it already has a fresh one). */
export function upscaleTake(ref: TakeRef, redo = false) {
  set({ menu: null, upscaleAsk: { title: `Upscale ${ref.shot} ${tn(ref.take)}`, pass: ref.pass,
                                  takes: [{ shot: ref.shot, take: ref.take }], redo } });
}

/** Phase 13: the Upscale dialog for every take of the current pass's cut. */
export function upscaleCut() {
  const pass = get().pass;
  set({ menu: null, upscaleAsk: { title: `Upscale the ${pass} cut`, pass, takes: null } });
}

export function closeUpscale() {
  set({ upscaleAsk: null });
}

/**
 * Queue posts (POST /seriesmith/post): each take's fresh upscale finished by the
 * series recipe or the dialog's choice. Says what was queued and why anything
 * wasn't; the seriesmith.post events refresh the status as each one finishes.
 */
export async function queuePost(req: Omit<PostRequest, "ep">, busyKey: string) {
  const s = get();
  if (!s.ep) return;
  const ep = s.ep;
  set({ menu: null });
  return withBusy(`post|${busyKey}`, async () => {
    try {
      const r = await api().post({ ep, ...req });
      const n = r.queued.length;
      const why = [...r.errors.map((x) => `${x.shot}: ${x.error}`), ...r.skipped.map((x) => `${x.shot}: ${x.reason}`)];
      host().toast(r.errors.length ? "warn" : n ? "info" : "warn",
                   n ? `Queued ${n} post${n === 1 ? "" : "s"}` : "Nothing to post-process",
                   why.slice(0, 6).join("\n") + (why.length > 6 ? `\n… and ${why.length - 6} more` : ""));
      scheduleRefresh(0);
    } catch (e) {
      report("Couldn't post-process", e);
    }
  });
}

/** The Post-process dialog for one take (`redo`: it already has a fresh post). */
export function postTake(ref: TakeRef, redo = false, facesOnly = false) {
  set({ menu: null, postAsk: { title: `${facesOnly ? "Refine faces in" : "Post-process"} ${ref.shot} ${tn(ref.take)}`,
                               pass: ref.pass, takes: [{ shot: ref.shot, take: ref.take }], redo, facesOnly } });
}

/** The Post-process dialog for every take of the current pass's cut. */
export function postCut() {
  const pass = get().pass;
  set({ menu: null, postAsk: { title: `Post-process the ${pass} cut`, pass, takes: null } });
}

/** The Post-process dialog on faces alone, for the takes of the current pass's cut
 * marked for faces (R). A marked clip with no take in the cut is left out. */
export function postFaceMarked() {
  const s = get();
  const st = s.ep ? s.status[statusKey(s.ep, s.pass)] : undefined;
  const marked = (st?.shots ?? []).filter((x) => x.cut?.refine_faces ?? x.cut?.faces_default);
  const takes = marked.filter((x) => x.cut.take != null).map((x) => ({ shot: x.shot, take: x.cut.take as number }));
  if (!takes.length) {
    set({ menu: null });
    host().toast("info", "No marked clip has a take", "R marks the clip on screen for faces.");
    return;
  }
  set({ menu: null, postAsk: { title: `Refine faces on ${takes.length} marked clip${takes.length === 1 ? "" : "s"}`,
                               pass: s.pass, takes, facesOnly: true } });
}

export function closePost() {
  set({ postAsk: null });
}

/** Remove a take's post (DELETE /seriesmith/post). Asks first. */
export async function removePost(ref: TakeRef) {
  set({ menu: null });
  if (!confirm(`Remove ${ref.shot} ${tn(ref.take)}'s post? Its upscale stays.`)) return;
  return withBusy(`unpost|${ref.shot}|${ref.take}`, async () => {
    try {
      await api().deletePost(ref.ep, ref.shot, ref.take, ref.pass);
      scheduleRefresh(0);
    } catch (e) {
      report(`Couldn't remove ${ref.shot} ${tn(ref.take)}'s post`, e);
    }
  });
}

/** Phase 13e: the Master dialog for the current pass's cut. */
export function masterCut() {
  set({ menu: null, masterAsk: { pass: get().pass } });
}

export function closeMaster() {
  set({ masterAsk: null });
}

/** The sequence relight dialog for sequence `sequence`. */
export function openRelight(sequence: string) {
  set({ menu: null, relightAsk: { sequence } });
}

export function closeRelight() {
  set({ relightAsk: null });
}

/**
 * A sequence relight (POST /seriesmith/refs/relight): its plates relit as new
 * locations, their edits queued, the sequence re-pointed if asked. Returns the
 * result, or null when it failed (reported).
 */
export async function relightSequence(req: Omit<RelightRequest, "ep">): Promise<RelightResult | null> {
  const ep = get().ep;
  if (!ep) return null;
  return withBusy(`relight|${req.sequence ?? ""}`, async () => {
    try {
      const backend = get().renderBackend || undefined;
      const r = await api().refsRelight({ ...req, ep, ...(backend ? { backend } : {}) });
      if (req.dry_run) return r;
      const learned: Record<string, RefTakeRef> = {};
      for (const q of r.queued) learned[q.prompt_id] = { ep, ref: q.ref, view: q.view ?? null, take: q.take };
      set((s) => ({ refPrompts: { ...s.refPrompts, ...learned } }));
      if (r.queued.length) {
        host().toast("success", `Relighting ${r.queued.length} plate${r.queued.length > 1 ? "s" : ""}`,
          r.queued.map((q) => `${refLabel(q.ref, q.view)} ${tn(q.take)}`).join(", ")
          + (r.repointed.length ? ` · ${req.sequence} now uses them` : ""));
      }
      for (const x of r.errors) host().toast("error", `${x.ref ? refLabel(x.ref, x.view ?? null) : "A plate"} didn't queue`, x.error);
      scheduleRefsRefresh(0);
      scheduleRefresh(0);
      return r;
    } catch (e) {
      report(`Couldn't relight ${req.sequence ?? "the plates"}`, e);
      return null;
    }
  });
}

/** GET /seriesmith/master/job: the episode's master as it is now (the Master
 * dialog asks on opening, so a run started before it was closed shows). */
/** notices already shown on this page (seriesmith.notice's `key`) */
const toldNotices = new Set<string>();

export function showMasterJob(job: MasterJob): void {
  if (sameEp(job.ep, get().ep)) set({ masterJob: job });
}

export async function loadMasterJob(): Promise<void> {
  const ep = get().ep;
  if (!ep) return;
  try {
    const { job } = await api().masterJob(ep);
    if (sameEp(get().ep, ep)) set({ masterJob: job });
  } catch {
    /* an older ComfyUI pack without the route: the dialog works as before */
  }
}

/** The Upscale dialog's choices. `method` "auto" leaves each take's default. */
export interface UpscaleForm {
  method: "auto" | "latent" | "pixel" | "seedvr2" | "ltx" | "steppe";
  /** the Steppe method's upscaler: fast or base (null: the server's default, fast) */
  steppeModel?: string | null;
  /** the SeedVR2 method's model (null: the server's default, 7b) */
  seedvr2Model?: string | null;
  /** the LTX detail pass's LoRA: refine or restore (null: the server's default, refine) */
  ltxLora?: string | null;
  pixelModel: string | null;
  detail: 0 | 1 | 2;
  redo: boolean;
  vae: boolean;
  /** the re-sample's nodes ("": ComfyUI's own; "pack"), and its windows' */
  upscaler?: string;
  windowing?: string;
  /** re-sample takes of other models through this one (null: each take's own) */
  through?: string | null;
  /** 2 is the server's default */
  scale: number;
  /** a pixel step after a re-sample: its model (null: none) and scale */
  thenModel: string | null;
  thenScale: number;
  /** what the then step is: an upscale model (thenModel), or SeedVR2 (seedvr2Model) */
  thenMethod?: "pixel" | "seedvr2";
  /** an exact output size ("1080p", "1440p", "4k", "WxH"; null: as scaled), and how a
   * frame of another shape meets it: crop to fill, or pad with bars */
  deliver?: string | null;
  fit?: "crop" | "pad";
  /** pixel: on each take's existing upscale instead of the take */
  fromUpscale: boolean;
  encoder: "auto" | "nvenc" | "x264";
  /** how the .up.mp4 is encoded: review, or master (for delivery; slower) */
  quality?: "review" | "master";
  precision: "fp16" | "fp32";
  frequencySplit: boolean;
  keepSoft: number;
  grain: number;
}

/** The POST /seriesmith/upscale body (less `ep`) for the dialog's choices: only
 * what differs from the server's defaults is sent. */
export function upscaleRequestOf(f: UpscaleForm, ask: { pass: Pass; takes: { shot: string; take: number }[] | null },
                                 /** a take's re-sample starts with a pixel model (Wan) */ refineNeedsModel = false): Omit<UpscaleRequest, "ep"> {
  const req: Omit<UpscaleRequest, "ep"> = ask.takes ? { pass: ask.pass, takes: ask.takes } : { pass: ask.pass, shots: null };
  if (f.method !== "auto") req.method = f.method;
  // the controls only a re-sample has (each take's default may be one)
  const latentish = f.method === "auto" || f.method === "latent";
  if (f.method !== "seedvr2" && f.method !== "ltx" && f.method !== "steppe" && (f.method !== "latent" || refineNeedsModel) && f.pixelModel) req.pixel_model = f.pixelModel;
  if (f.method === "steppe" && f.steppeModel) req.steppe_model = f.steppeModel;
  if (f.method === "seedvr2" && f.seedvr2Model) req.seedvr2_model = f.seedvr2Model;
  if (f.method === "ltx" && f.ltxLora) req.ltx_lora = f.ltxLora;
  if ((f.method === "pixel" || f.method === "seedvr2") && f.fromUpscale) req.from_upscale = true;
  if (f.encoder !== "auto") req.encoder = f.encoder;
  if (f.quality === "master") req.quality = "master";
  if (f.precision !== "fp16") req.precision = f.precision;
  if (!f.frequencySplit) req.frequency_split = false;
  if (f.keepSoft) req.keep_soft = f.keepSoft;
  if (f.grain) req.grain = f.grain;
  if (latentish && f.detail) req.detail = f.detail;
  if (latentish && f.vae) req.vae = true;
  if (latentish && f.upscaler) req.upscaler = f.upscaler;
  if (latentish && f.windowing) req.windowing = f.windowing;
  if (latentish && f.through) req.through = f.through;
  // a delivery size decides the pixel method's scale, and a then-pixel step's
  const sized = !!f.deliver;
  if (f.scale !== 2 && !(sized && !latentish)) req.scale = f.scale;
  if (latentish && f.thenModel) {
    if (f.thenMethod === "seedvr2") {
      req.then_method = "seedvr2";
      if (f.seedvr2Model) req.seedvr2_model = f.seedvr2Model;
    } else {
      req.then_pixel_model = f.thenModel;
    }
    if (f.thenScale !== 2 && !sized) req.then_scale = f.thenScale;
  }
  if (sized) {
    req.deliver = f.deliver!;
    if (f.fit === "pad") req.fit = "pad";
  }
  if (f.redo) req.redo = true;
  return req;
}

/** Phase 13: remove a take's upscale (DELETE /seriesmith/upscale). Asks first. */
/** Phase 13e: mark a take's upscale Keep (Master and a wholesale redo leave it alone), or clear it. */
export async function keepUpscale(ref: TakeRef, keep: boolean) {
  set({ menu: null });
  return withBusy(`keepup|${ref.shot}|${ref.take}`, async () => {
    try {
      await api().putUpscaleKeep(ref.ep, ref.shot, ref.take, keep, ref.pass);
      scheduleRefresh(0);
    } catch (e) {
      report(`Couldn't ${keep ? "keep" : "unkeep"} ${ref.shot} ${tn(ref.take)}'s upscale`, e);
    }
  });
}

export async function removeUpscale(ref: TakeRef) {
  set({ menu: null });
  if (!confirm(`Remove ${ref.shot} ${tn(ref.take)}'s upscale? The take itself stays.`)) return;
  return withBusy(`unupscale|${ref.shot}|${ref.take}`, async () => {
    try {
      await api().deleteUpscale(ref.ep, ref.shot, ref.take, ref.pass);
      scheduleRefresh(0);
    } catch (e) {
      report(`Couldn't remove ${ref.shot} ${tn(ref.take)}'s upscale`, e);
    }
  });
}

/**
 * Discard a take (POST /seriesmith/discard): its files move to `_trash/` beside
 * them (nothing is deleted), and a cut that picked it goes back to the latest
 * usable take. Refused for a queued take (cancel it first). Asks first.
 */
export async function discardTake(ref: TakeRef, ask = true): Promise<boolean> {
  const s = get();
  const t = s.status[statusKey(ref.ep, ref.pass)]?.shots.find((x) => x.shot === ref.shot)?.takes.find((x) => x.take === ref.take);
  const st = s.status[statusKey(ref.ep, ref.pass)]?.shots.find((x) => x.shot === ref.shot);
  set({ menu: null });
  if (t?.status === "queued") {
    host().toast("warn", `${ref.shot} ${tn(ref.take)} is still queued`, "Cancel the render first, then discard it.");
    return false;
  }
  const inCut = !!st && st.cut.take === ref.take && st.cut.pass === ref.pass && !st.cut.placeholder;
  if (ask && !confirm(discardTakeText(ref.shot, ref.take, ref.pass, s.status[statusKey(ref.ep, ref.pass)]?.folder, inCut && st!.cut.picked))) return false;
  return withBusy(`discard|${ref.pass}|${ref.shot}|${ref.take}`, async () => {
    try {
      const r = await api().discard(ref);
      host().toast(
        "info",
        `Discarded ${ref.shot} ${tn(ref.take)}`,
        `${r.moved.length} file${r.moved.length === 1 ? "" : "s"} moved to _trash (move ${r.moved.length === 1 ? "it" : "them"} back by hand to undo).`
          + (r.cut_changed ? ` The ${ref.pass} cut picked it: it now uses the latest usable take.` : ""),
      );
      // nothing on screen may point at the discarded take
      set((x) => {
        const patch: Partial<AppState> = {};
        if (x.take === ref.take && x.shot === ref.shot && x.pass === ref.pass) patch.take = null;
        const v = x.viewer;
        if (v && v.kind === "takes" && v.shot === ref.shot && v.pass === ref.pass && (v.a === ref.take || v.b === ref.take)) {
          patch.viewer = { ...v, a: v.a === ref.take ? v.b : v.a, b: null, mode: "single", target: "a" };
          if (patch.viewer.a == null) patch.viewer = null;
        }
        if (x.sidecar && x.sidecar.shot === ref.shot && x.sidecar.take === ref.take && x.sidecar.pass === ref.pass) patch.sidecar = null;
        if (x.redo && x.redo.shot === ref.shot && x.redo.parent === ref.take && x.redo.pass === ref.pass) patch.redo = { ...x.redo, parent: null };
        return patch;
      });
      await Promise.all([refreshEpisode(ref.ep, ref.pass), loadDetail(ref.shot, ref.pass, true, ref.ep)]);
      return true;
    } catch (e) {
      report(`Couldn't discard ${ref.shot} ${tn(ref.take)}`, e);
      return false;
    }
  });
}

/**
 * Export, Titles, the XML, or a 2x of any (the Timeline's Export menu): what the cut is
 * missing is said first (lib/exportCheck), and nothing runs until it's answered.
 * A cut with nothing wrong goes straight on.
 */
export function checkThenExport(run: ExportRun) {
  const s = get();
  if (!s.ep) return;
  const problems = exportCheck(s.status[statusKey(s.ep, s.pass)], s.ep, s.pass, Object.values(s.prompts));
  if (!problems.length) return void runExport(run);
  set({ exportCheck: { run, ep: s.ep, pass: s.pass, problems } });
}

/** The export held by checkThenExport, now (Export anyway). */
export function runExport(run: ExportRun) {
  set({ exportCheck: null });
  // Titles needs the whole cut; the export and the XML skip what's missing
  const partial = run.kind !== "titles";
  const opts: AssembleOptions | undefined = run.kind === "titles" ? { publish: true } : run.kind === "xml" ? { xml: true } : undefined;
  if (run.upscaled) return exportUpscaled(partial, opts);
  return assemble(partial, opts);
}

export function closeExportCheck() {
  set({ exportCheck: null });
}

export async function assemble(partial = true, opts?: AssembleOptions) {
  const s = get();
  if (!s.ep) return;
  const pub = !!opts?.publish;
  const xml = !!opts?.xml;
  set({ assemble: { busy: true, output: null, report: null, error: null, publish: pub, xml } });
  try {
    const r = await api().assemble(s.ep, s.pass, partial, opts);
    set({ assemble: { busy: false, output: r.output, report: r.report, error: r.ok ? null : r.report } });
    if (r.ok && xml) {
      host().toast("success", "Timeline written", `${absPath(s.ep, r.output)}
Open it in Premiere (File ▸ Import) or Resolve (File ▸ Import ▸ Timeline).`);
    } else if (r.ok) {
      // the loudness check and the picture's checks on the export (assemble made them; nothing changed)
      const lc = r.loudness;
      const off = lc && (!lc.on_target || lc.over_peak);
      const ck = r.checks;
      host().toast(off || (ck && !ck.ok) ? "warn" : "success", pub ? "Published" : "Assembled",
        absPath(s.ep, r.output) + (lc ? `
Loudness: ${lc.verdict}${off && !lc.mixed ? " (no mix brings the cut's own sound to the target)" : ""}` : "")
        + (ck ? `
Checks: ${ck.verdict}` : ""));
    }
    else if (pub && r.cut) host().toast("error", "Assembled, but publishing failed", r.error || r.report.slice(-400));
    else host().toast("error", xml ? "The XML failed" : "Assemble failed", r.report.slice(-400));
  } catch (e) {
    set({ assemble: { busy: false, output: null, report: null, error: errText(e) } });
    report(pub ? "Publish failed" : xml ? "The XML failed" : "Assemble failed", e);
  }
}

/**
 * The 2x exports (Export, Titles, the XML): the cut from each clip's fresh upscale.
 * A clip without one is upscaled first, by the series config's upscale.master recipe
 * (Master's), else each take's defaults; clips already being upscaled are waited for.
 * The export runs by itself when the last one is in (upscalePending, followed through
 * the seriesmith.upscale events); a failed one stops it, and says which.
 */
export async function exportUpscaled(partial: boolean, extra?: AssembleOptions) {
  const s = get();
  if (!s.ep) return;
  const ep = s.ep;
  const pass = s.pass;
  const { make, waiting } = upscalesNeeded(s.status[statusKey(ep, pass)]);
  const opts: AssembleOptions = { upscaled: true, ...extra };
  const verb = extra?.publish ? "add titles" : extra?.xml ? "write the XML" : "export";
  if (!make.length && !waiting.length) return assemble(partial, opts);
  const names = [...make, ...waiting].map((x) => x.shot);
  const list = names.slice(0, 8).join(", ") + (names.length > 8 ? ` and ${names.length - 8} more` : "");
  if (!confirm(`${names.length} clip${names.length === 1 ? " has" : "s have"} no fresh upscale (${list}).\n\n`
    + `Upscale ${make.length ? "them" : "nothing new"}${waiting.length ? ` (${waiting.length} already on the way)` : ""} `
    + `by the series recipe, then ${verb} at 2x when they're done?`)) return;
  if (make.length) {
    const req = { pass, takes: make };
    try {
      await api().upscale({ ep, ...req, recipe: true });
    } catch (e) {
      // no upscale.master recipe in the series config: each take's defaults
      if (!(e instanceof ApiError && e.status === 409 && /recipe/i.test(errText(e)))) {
        report("Couldn't queue the upscales", e);
        return;
      }
      try {
        await api().upscale({ ep, ...req });
      } catch (e2) {
        report("Couldn't queue the upscales", e2);
        return;
      }
    }
  }
  upscalePending = { ep, pass, partial, opts, left: new Set(names), failed: [] };
  host().toast("info", `Upscaling ${names.length} clip${names.length === 1 ? "" : "s"}`,
               `${extra?.publish ? "Titles" : extra?.xml ? "The XML" : "The export"} at 2x starts when they're done (keep this page open).`);
  scheduleRefresh(0);
}

/** A 2x export waiting for its upscales: which shots are still to come. */
let upscalePending: {
  ep: string; pass: Pass; partial: boolean; opts: AssembleOptions; left: Set<string>; failed: string[];
} | null = null;

/** A seriesmith.upscale event: one fewer to wait for; the export when none are left. */
function upscaleArrived(u: UpscaleEvent) {
  const p = upscalePending;
  if (!p || !sameEp(u.ep, p.ep) || !p.left.has(u.shot) || (u.status !== "ok" && u.status !== "failed")) return;
  p.left.delete(u.shot);
  if (u.status === "failed") p.failed.push(u.shot);
  if (p.left.size) return;
  upscalePending = null;
  if (p.failed.length) {
    host().toast("error", "The 2x export didn't run", `${p.failed.join(", ")}: the upscale failed. Fix or redo it, then 2x again.`);
    return;
  }
  if (!sameEp(get().ep, p.ep) || get().pass !== p.pass) {
    host().toast("info", "The upscales are done", "Open the episode again and press 2x to export.");
    return;
  }
  void assemble(p.partial, p.opts);
}

// ---------------------------------------------------------------------------
// overrides and redo
// ---------------------------------------------------------------------------

export async function saveOverride(shot: string, pass: Pass, both: boolean, fields: OverrideFields): Promise<boolean> {
  const ep = get().ep;
  if (!ep) return false;
  if (!Object.keys(fields).length) return true;
  return withBusy(`override|${shot}`, async () => {
    try {
      await api().putOverride({ ep, pass, shot, both, fields });
      await Promise.all([loadDetail(shot, pass, true), refreshEpisode(ep, pass)]);
      if (both) {
        const other: Pass = pass === "proxy" ? "final" : "proxy";
        void loadDetail(shot, other, true);
      }
      return true;
    } catch (e) {
      report(`Couldn't save ${shot}'s override`, e);
      return false;
    }
  });
}

export async function revertOverride(shot: string, pass: Pass | null) {
  const ep = get().ep;
  if (!ep) return;
  return withBusy(`override|${shot}`, async () => {
    try {
      await api().deleteOverride(ep, shot, pass ?? undefined);
      host().toast("info", pass ? `${shot}: ${pass} override removed` : `${shot}: override removed`);
      await Promise.all([loadDetail(shot, get().pass, true), refreshEpisode(ep, get().pass)]);
    } catch (e) {
      report(`Couldn't remove ${shot}'s override`, e);
    }
  });
}

export type RedoSeed = { mode: "new" } | { mode: "same"; seed: Seed } | { mode: "typed"; seed: Seed };

export interface RedoPlan {
  /** send allow_missing_refs: true */
  allowMissingRefs?: boolean;
  /** send allow_model_mismatch: true */
  allowModelMismatch?: boolean;
  shot: string;
  pass: Pass;
  parent: number | null;
  seed: RedoSeed;
  model: string;
  loras: Lora[] | null;
  /** null: the model has none (a hosted model's preset says 0 steps) */
  steps: number | null;
  prompt: string;
  note: string;
  saveAsOverride: boolean;
  /** Phase 8: the target for this run (sent as `target`); null/absent = the shot's own */
  target?: string | null;
  /** keep the take's frames as a PNG sequence (sent as `save_frames`): for a
   * shot that is right but for a frame or two. Absent leaves the workflow's own
   * setting, which is off. */
  keepFrames?: boolean;
  /** keep the take's latent for an upscale (sent as `save_latent`); null/absent
   * leaves the server's default: the final pass only, or the series config's rule */
  keepLatent?: boolean | null;
  /** The prompt isn't the user's to set: the shot is retargeted, or this run is on
   * another target (its prompt is compiled at queue time). Sent as null, never saved. */
  lockPrompt?: boolean;
  /** "WxH" for this run only (sent as `size`, never saved to the override); null/absent =
   * the shot's own size */
  size?: string | null;
}

/** What to send for a redo: the override to write first (if any) and the render. */
export function planRedo(p: RedoPlan, ep: string, d: ShotDetail): { override: OverrideFields | null; render: RenderRequest } {
  const seedMode: SeedMode = p.seed.mode === "new" ? "new" : "auto";
  const seed: Seed | null = p.seed.mode === "new" ? null : p.seed.seed;
  const current = d.target || d.built_target || null;
  const target = p.target && p.target !== current ? p.target : null;
  const base = { ...baseRender(ep, p.pass, [p.shot], !!p.allowMissingRefs, target, !!p.allowModelMismatch), redo: true, parent_take: p.parent, note: p.note, seed_mode: seedMode, seed };
  // only sent when asked for: the server leaves the workflow's value alone otherwise
  if (p.keepFrames) base.save_frames = true;
  // only when the user chose: the series config's rule applies otherwise
  if (p.keepLatent != null) base.save_latent = p.keepLatent;
  // this run only: a bigger take is a choice for one take, not every later one
  if (p.size) base.size = p.size;
  const prompt = p.lockPrompt ? null : p.prompt;
  // a one-off run on another target isn't saved: the override is the shot's own target's
  if (!p.saveAsOverride || target) {
    return {
      override: null,
      render: { ...base, model: p.model || null, loras: p.loras, steps: p.steps, prompt },
    };
  }
  // The override then carries the settings, so the take records them as overrides.
  // Only changed fields are written: re-sending an unchanged prompt would re-stamp
  // its base_hash and silently clear an "override stale" warning.
  const f: OverrideFields = {};
  const eff = d.effective;
  if (!p.lockPrompt && p.prompt !== eff.prompt) f.prompt = p.prompt === d.built_prompt ? null : p.prompt;
  if (p.model !== eff.model) f.model = p.model || null;
  if (!sameLoras(p.loras, eff.loras)) f.loras = p.loras;
  if (p.steps != null && p.steps !== eff.steps) f.steps = p.steps;
  if (seed != null && seed !== d.override.seed) f.seed = seed;
  return { override: Object.keys(f).length ? f : null, render: base };
}

export function sameLoras(a: Lora[] | null | undefined, b: Lora[] | null | undefined): boolean {
  if (a == null || b == null) return a == b;
  return a.length === b.length && a.every((l, i) => l.name === b[i].name && l.strength === b[i].strength);
}

export async function runRedo(p: RedoPlan): Promise<boolean> {
  const ep = get().ep;
  if (!ep) return false;
  const d = get().details[detailKey(ep, p.pass, p.shot)] ?? (await loadDetail(p.shot, p.pass, false, ep));
  if (!d) {
    host().toast("error", `Couldn't load ${p.shot}`, get().detailError[detailKey(ep, p.pass, p.shot)]);
    return false;
  }
  const plan = planRedo(p, ep, d);
  if (plan.override) {
    const ok = await saveOverride(p.shot, p.pass, false, plan.override);
    if (!ok) return false;
  }
  const r = await queueRender(plan.render);
  return !!r && r.queued.length > 0;
}

/** The prompt a take was rendered with, from its frozen shotlist. */
export async function takePrompt(shot: string, take: number, pass = get().pass): Promise<string | null> {
  const ep = get().ep;
  if (!ep) return null;
  const d = await loadDetail(shot, pass);
  const file = d?.takes.find((t) => t.take === take)?.files.shotlist;
  if (!file) return null;
  const doc = await api().readJson<{ shots?: { prompt?: string | string[] }[] }>(ep, file);
  const p = doc.shots?.[0]?.prompt;
  return p == null ? null : promptText(p);
}

// ---------------------------------------------------------------------------
// models
// ---------------------------------------------------------------------------

let modelsLoading: Promise<void> | null = null;

export function loadModels(force = false): Promise<void> {
  if (!force && (get().models || modelsLoading)) return modelsLoading ?? Promise.resolve();
  modelsLoading = (async () => {
    try {
      const [models, loras] = await Promise.all([api().models(), api().loras()]);
      set({ models, loras, modelsError: null });
    } catch (e) {
      set({ modelsError: errText(e) });
    } finally {
      modelsLoading = null;
    }
  })();
  return modelsLoading;
}

// ---------------------------------------------------------------------------
// misc
// ---------------------------------------------------------------------------

export async function copyText(text: string, what = "Path") {
  try {
    await navigator.clipboard.writeText(text);
    host().toast("info", `${what} copied`, text);
  } catch {
    // clipboard blocked (no focus, insecure context): show it so it can be copied by hand
    prompt(`${what}:`, text);
  }
}

// ---------------------------------------------------------------------------
// live events
// ---------------------------------------------------------------------------

function num(v: unknown): number {
  return typeof v === "number" && Number.isFinite(v) ? v : 0;
}

function isOurs(pid: string | undefined): pid is string {
  return !!pid && !!get().prompts[pid];
}

export function wireEvents() {
  const h = host();
  h.on("progress", (d) => {
    const p = (d ?? {}) as ProgressEvent;
    if (!p.prompt_id) return;
    const pid = p.prompt_id;
    set((s) => ({ running: pid, progress: { ...s.progress, [pid]: { value: num(p.value), max: num(p.max) } } }));
  });
  h.on("execution_start", (d) => {
    const pid = (d as PromptEvent | null)?.prompt_id;
    if (pid) set((s) => ({ running: pid, pending: s.pending.filter((x) => x !== pid) }));
  });
  h.on("executing", (d) => {
    // ComfyUI sends the node id; null means the prompt finished
    if (d == null) set({ running: null });
  });
  const finished = (d: unknown) => {
    const pid = (d as PromptEvent | null)?.prompt_id;
    if (!pid) return;
    set((s) => {
      const progress = { ...s.progress };
      delete progress[pid];
      return { progress, running: s.running === pid ? null : s.running };
    });
    if (isOurs(pid)) scheduleRefresh();
    if (get().refPrompts[pid]) scheduleRefsRefresh();
  };
  h.on("execution_success", finished);
  h.on("execution_interrupted", finished);
  h.on("execution_error", (d) => {
    const e = (d ?? {}) as PromptEvent;
    const pid = e.prompt_id;
    if (isOurs(pid)) {
      const r = get().prompts[pid];
      host().toast("error", `${r.shot} ${tn(r.take)} failed in ComfyUI`, [e.node_type, e.exception_message].filter(Boolean).join(": "));
    }
    const rr = pid ? get().refPrompts[pid] : undefined;
    if (rr) host().toast("error", `${refLabel(rr.ref, rr.view)} ${tn(rr.take)} failed in ComfyUI`, [e.node_type, e.exception_message].filter(Boolean).join(": "));
    finished(d);
  });
  h.on("seriesmith.take", (d) => {
    const t = (d ?? {}) as TakeEvent;
    if (!sameEp(t.ep, get().ep)) return;
    if (t.status === "ok" && isTracked(t)) host().toast("success", `${t.shot} ${tn(t.take)} rendered`);
    scheduleRefresh();
  });
  h.on("seriesmith.upscale", (d) => {
    const u = (d ?? {}) as UpscaleEvent;
    if (!sameEp(u.ep, get().ep)) return;
    if (u.status === "ok") host().toast("success", `${u.shot} ${tn(u.take)} upscaled`);
    if (u.status === "failed") host().toast("error", `${u.shot} ${tn(u.take)}'s upscale failed`, "Its .up.json says why (Show details).");
    scheduleRefresh();
    upscaleArrived(u);
  });
  h.on("seriesmith.post", (d) => {
    const u = (d ?? {}) as UpscaleEvent;
    if (!sameEp(u.ep, get().ep)) return;
    if (u.status === "ok") host().toast("success", `${u.shot} ${tn(u.take)} post-processed`);
    if (u.status === "failed") host().toast("error", `${u.shot} ${tn(u.take)}'s post failed`, "Its .post.json says why.");
    scheduleRefresh();
  });
  h.on("seriesmith.episode", (d) => {
    const ep = (d as { ep?: string } | null)?.ep;
    if (!sameEp(ep, get().ep)) return;
    scheduleRefresh();
    if (get().ep && get().refs[get().ep!]) scheduleRefsRefresh();
  });
  h.on("seriesmith.cue", (d) => {
    const c = (d ?? {}) as { ep?: string; cue?: string; take?: number; status?: string };
    if (!sameEp(c.ep, get().ep)) return;
    cueEvents.forEach((f) => f(c));
  });
  h.on("seriesmith.fx", (d) => {
    const f = (d ?? {}) as FxEvent;
    if (!sameEp(f.ep, get().ep)) return;
    const t = f.take != null ? ` ${tn(f.take)}` : "";
    if (f.status === "ok") host().toast("success", `${f.shot}'s effects${t} made`, "Right-click its block on the Effects lane to hear and pick it.");
    if (f.status === "failed") host().toast("error", `${f.shot}'s effects${t} failed`, "Its block's menu on the Effects lane says why.");
    fxEvents.forEach((fn) => fn(f));
  });
  h.on("seriesmith.vocals", (d) => {
    const v = (d ?? {}) as VocalsEvent;
    if (!v.ep || !sameEp(v.ep, get().ep)) return;
    if (v.status === "ok") host().toast("success", "The vocal stem is made", `${v.recording.replace(/\\/g, "/").split("/").pop()}.vocals.wav`);
    if (v.status === "failed") host().toast("error", "The vocal stem wasn't made", v.error || undefined);
    void refreshEpisode(v.ep, get().pass);
  });
  h.on("seriesmith.master", (d) => {
    const j = (d ?? null) as MasterJob | null;
    if (!j || !sameEp(j.ep, get().ep)) return;
    set({ masterJob: j });
    const prores = j.action === "prores";
    if (j.state === "done") host().toast("success", prores ? "ProRes .mov made" : "Master assembled", (prores ? j.mov : j.output) ?? undefined);
    if (j.state === "failed" && j.error) host().toast("error", prores ? "The ProRes .mov wasn't made" : "The master wasn't assembled", j.error);
  });
  h.on("seriesmith.notice", (d) => {
    const n = (d ?? {}) as { level?: Severity; title?: string; text?: string; key?: string };
    if (!n.title) return;
    if (n.key && toldNotices.has(n.key)) return;
    if (n.key) toldNotices.add(n.key);
    host().toast(n.level ?? "warn", n.title, n.text);
  });
  h.on("seriesmith.align", (d) => {
    const a = (d ?? {}) as AlignEvent;
    if (!sameEp(a.ep, get().ep)) return;
    if (a.state) {
      // a queued align's end: the run this page follows (one run in the request answers itself)
      const run = get().alignRun;
      if (run?.busy && run.job && run.job === a.job) {
        finishAlign({ id: a.job, ep: a.ep, state: a.state, dry_run: run.dryRun, stage: a.stage, pct: num(a.pct),
                      text: a.text ?? "", result: a.result ?? null, error: a.error ?? "", started: null, finished: null });
      }
      return;
    }
    set((s) => (s.alignRun
      ? { alignRun: { ...s.alignRun, stage: a.stage || s.alignRun.stage, pct: num(a.pct), text: a.text ?? "" } }
      : {}));
  });
  h.on("seriesmith.ref", (d) => {
    const r = (d ?? {}) as RefEvent;
    if (!sameEp(r.ep, get().ep)) return;
    const tracked = Object.values(get().refPrompts).some((x) => x.ref === r.ref && (x.view ?? null) === (r.view ?? null) && x.take === r.take);
    if (tracked && r.status === "ok") host().toast("success", `${refLabel(r.ref, r.view)} ${tn(r.take)} ready`);
    if (tracked && r.status === "failed") host().toast("error", `${refLabel(r.ref, r.view)} ${tn(r.take)} failed`);
    scheduleRefsRefresh();
  });
}

function isTracked(t: TakeEvent): boolean {
  return Object.values(get().prompts).some((r) => r.pass === t.pass && r.shot === t.shot && r.take === t.take);
}

// ---------------------------------------------------------------------------
// the floating inspector
// ---------------------------------------------------------------------------

/** Open the inspector window; with a shot, select it too. It follows the selection. */
export function openInspector(shot?: string | null, take?: number | null) {
  if (shot) select(shot, take ?? (get().shot === shot ? get().take : null));
  set({ inspector: true, menu: null });
}

export function closeInspector() {
  set({ inspector: false });
}

// ---------------------------------------------------------------------------
// Play all
// ---------------------------------------------------------------------------

let plCache: { a?: EpisodeStatus; b?: EpisodeStatus; up?: boolean; only?: string[] | null; items: PlayItem[] } = { items: [] };

/** The current pass's cut as a playlist (memoised on the status objects). */
const NO_ITEMS: PlayItem[] = [];

/** Phase 13: the viewer's and Play all's 2x (remembered). */
export function toggleUpscaled(on?: boolean) {
  set((s) => ({ upscaled: on ?? !s.upscaled }));
}

export function currentPlaylist(s: AppState = get()): PlayItem[] {
  // a stable empty list: components select it (useSyncExternalStore wants the same value back)
  if (!s.ep) return NO_ITEMS;
  const st = s.status[statusKey(s.ep, s.pass)];
  const other = s.status[statusKey(s.ep, s.pass === "proxy" ? "final" : "proxy")];
  if (plCache.a !== st || plCache.b !== other || plCache.up !== s.upscaled || plCache.only !== s.cutOnly) {
    const all = buildPlaylist(st, other, s.upscaled);
    plCache = { a: st, b: other, up: s.upscaled, only: s.cutOnly,
                items: s.cutOnly ? all.filter((it) => s.cutOnly!.includes(it.shot)) : all };
  }
  return plCache.items;
}

function nextSeek(t: number) {
  return { t, n: (get().cutPlay.seek?.n ?? 0) + 1 };
}

/** Play the cut in the viewer, from the start or from `fromShot`; `only`
 * plays just those shots (a clip of several), the whole cut otherwise. */
export function playAll(fromShot?: string | null, only: string[] | null = null) {
  if (get().cutOnly !== only) set({ cutOnly: only });
  const s = get();
  if (!s.ep) return;
  const items = currentPlaylist(s);
  if (!items.length) {
    host().toast("info", "Nothing to play", "The cut has no shots.");
    return;
  }
  const resume = s.viewer?.kind === "cut" && s.cutPlay.pos < totalDuration(items) - 0.05;
  const t = fromShot ? startOf(items, fromShot) ?? 0 : resume ? s.cutPlay.pos : 0;
  set({
    // the spotting sheet stays the sheet (it is this player)
    viewer: { kind: "cut", shot: fromShot ?? items[0].shot, pass: s.pass, a: null, b: null, mode: "single", target: "a",
              ...(s.viewer?.kind === "cut" && s.viewer.spot ? { spot: true, cue: s.viewer.cue } : {}) },
    menu: null,
    cutPlay: { playing: true, pos: t, seek: nextSeek(t) },
  });
  // placeholders need the other pass's takes
  const op: Pass = s.pass === "proxy" ? "final" : "proxy";
  const st = s.status[statusKey(s.ep, s.pass)];
  if (st?.shots.some((x) => x.cut.placeholder) && !s.status[statusKey(s.ep, op)]) void refreshEpisode(s.ep, op);
}

export function seekCut(t: number) {
  const s = get();
  const total = totalDuration(currentPlaylist(s));
  const c = Math.min(Math.max(0, t), total);
  set({ cutPlay: { ...s.cutPlay, pos: c, seek: nextSeek(c) } });
}

/** The playhead `d` frames back or on from the frame it's on, paused there. */
export function stepFrame(d: number, fps: number) {
  const s = get();
  const f = Math.round(s.cutPlay.pos * fps + 1e-6);
  if (s.cutPlay.playing) set({ cutPlay: { ...s.cutPlay, playing: false, rate: 1 } });
  seekCut((f + d) / fps);
}

/** Jump the open cut player to a shot. Returns false when the player isn't open. */
export function seekToShot(shot: string): boolean {
  const s = get();
  if (s.viewer?.kind !== "cut") return false;
  const t = startOf(currentPlaylist(s), shot);
  if (t == null) return false;
  seekCut(t);
  return true;
}

export function setCutPlaying(playing: boolean) {
  const s = get();
  if (s.viewer?.kind !== "cut") {
    if (playing) playAll();
    return;
  }
  const total = totalDuration(currentPlaylist(s));
  // playing again from the end starts over
  if (playing && s.cutPlay.pos >= total - 0.02) {
    set({ cutPlay: { playing: true, pos: 0, seek: nextSeek(0) } });
    return;
  }
  set({ cutPlay: { ...s.cutPlay, playing } });
}

export function toggleCutPlay() {
  const s = get();
  setCutPlaying(!(s.viewer?.kind === "cut" && s.cutPlay.playing));
}

/** Written by the player as it plays: the playhead, and the shot on screen. */
export function reportCutPos(pos: number, shot: string | null, ended = false) {
  const s = get();
  const patch: Partial<AppState> = {};
  if (Math.abs(s.cutPlay.pos - pos) > 1e-4 || (ended && s.cutPlay.playing)) {
    patch.cutPlay = { ...s.cutPlay, pos, playing: ended ? false : s.cutPlay.playing };
  }
  if (shot && s.viewer?.kind === "cut" && s.viewer.shot !== shot) patch.viewer = { ...s.viewer, shot };
  if (Object.keys(patch).length) set(patch);
}

// ---------------------------------------------------------------------------
// folder browser: roots, episodes, files to import
// ---------------------------------------------------------------------------

export function openBrowse(b: BrowseState) {
  set({ browse: b, menu: null });
}

export function closeBrowse() {
  set({ browse: null });
}

/** The browser's folder (purpose "folder") handed to the field that asked for it. */
export function pickFolder(key: string, path: string) {
  set({ folderPicked: { key, path }, browse: null });
}

/** The field took the folder it asked for. */
export function tookFolder() {
  set({ folderPicked: null });
}

export async function addRoot(path: string): Promise<boolean> {
  const roots = get().config?.roots ?? [];
  if (roots.some((r) => sameDir(r, path))) {
    host().toast("info", "Already a root", path);
    return true;
  }
  const ok = await saveRoots([...roots, path]);
  if (ok) host().toast("success", "Added a project root", path);
  return ok;
}

export async function removeRoot(path: string): Promise<boolean> {
  const roots = get().config?.roots ?? [];
  return saveRoots(roots.filter((r) => !sameDir(r, path)));
}

/**
 * P5: a new episode in `parent` (the show's folder, not the episode's), from a
 * template — the newest episode already there, else the shipped starter. On
 * success the new episode is opened, so the next thing on screen is Build.
 */
export async function makeEpisode(parent: string, name: string, title: string): Promise<NewEpisodeResult | null> {
  setBusy("newEpisode", true);
  try {
    const res = await api().newEpisode({ parent, name, title: title.trim() || null });
    const from = res.template === "starter"
      ? "from the starter template"
      : `from ${(res.from ?? "").replace(/[\\/]+$/, "").split(/[\\/]/).pop()}`;
    host().toast("success", `Made ${res.episode.name}`, `${res.ep}\n${from}`);
    await loadEpisodes();
    await openEpisodeAt(res.ep, parent);
    return res;
  } catch (e) {
    report("The episode wasn't made", e);
    return null;
  } finally {
    setBusy("newEpisode", false);
  }
}

/**
 * Open an episode picked in the browser. If the roots don't reach it (episodes
 * are found up to two levels below a root), its parent folder becomes a root.
 */
export async function openEpisodeAt(ep: string, parent: string | null): Promise<boolean> {
  const find = () => get().episodes?.find((e) => sameEp(e.ep, ep));
  let hit = find();
  if (!hit) {
    const roots = get().config?.roots ?? [];
    if (!reachable(ep, roots)) {
      const root = parent || ep;
      if (!(await saveRoots([...roots, root]))) return false;
      host().toast("info", "Added a project root", root);
    } else {
      await loadEpisodes();
    }
    hit = find();
  }
  if (!hit) {
    host().toast("error", "That folder isn't listed as an episode", `${ep}\nAn episode needs a series.json (here or in its parent) and a script.`);
    return false;
  }
  selectEpisode(hit.ep);
  return true;
}

// ---------------------------------------------------------------------------
// references (Phase 5)
// ---------------------------------------------------------------------------

const refsInflight = new Map<string, Promise<Ref[] | undefined>>();

export function refLabel(ref: string, view?: string | null): string {
  const ep = get().ep;
  const r = ep ? get().refs[ep]?.find((x) => x.id === ref) : undefined;
  const name = r?.name ?? ref.replace(/^[a-z]+:/, "");
  return view ? `${name} (${viewLabel(view)})` : name;
}

/** Resolves once the episode's shots are in (or couldn't be), or it isn't
 * the open episode any more; at most `wait` ms. */
export function afterShots(ep: string, wait = 15000): Promise<void> {
  const done = () => get().ep !== ep || (["proxy", "final"] as Pass[]).some((p) =>
    !!get().status[statusKey(ep, p)] || !!get().statusError[statusKey(ep, p)]);
  if (done()) return Promise.resolve();
  return new Promise((resolve) => {
    const finish = () => { clearTimeout(timer); unsubscribe(); resolve(); };
    const timer = setTimeout(finish, wait);
    const unsubscribe = store.subscribe(() => { if (done()) finish(); });
  });
}

/** loadRefs once the episode's shots are in (the Refs tab opening with the page). */
export async function loadRefsAfterShots(ep: string): Promise<Ref[] | undefined> {
  await afterShots(ep);
  return get().ep === ep ? loadRefs(ep) : undefined;
}

export function loadRefs(ep = get().ep): Promise<Ref[] | undefined> {
  if (!ep) return Promise.resolve(undefined);
  const running = refsInflight.get(ep);
  if (running) return running;
  const p = (async () => {
    set((s) => ({ refsLoading: { ...s.refsLoading, [ep]: true } }));
    try {
      const { refs, defaults } = await api().refs(ep);
      set((s) => {
        const refsError = { ...s.refsError };
        delete refsError[ep];
        return { refs: { ...s.refs, [ep]: refs }, refsError, refDefaults: { ...s.refDefaults, [ep]: defaults ?? null } };
      });
      learnRefPrompts(ep, refs);
      return refs;
    } catch (e) {
      set((s) => ({ refsError: { ...s.refsError, [ep]: errText(e) } }));
      return undefined;
    } finally {
      set((s) => {
        const refsLoading = { ...s.refsLoading };
        delete refsLoading[ep];
        return { refsLoading };
      });
      refsInflight.delete(ep);
    }
  })();
  refsInflight.set(ep, p);
  return p;
}

/** Queued ref takes that carry a prompt id (if the server sends it). */
function learnRefPrompts(ep: string, refs: Ref[]) {
  const learned: Record<string, RefTakeRef> = {};
  for (const r of refs) {
    const lists: [string | null, RefTake[]][] = [[null, r.takes], ...(r.views ?? []).map((v): [string, RefTake[]] => [v.view, v.takes])];
    for (const [view, takes] of lists) {
      for (const t of takes) if (t.status === "queued" && t.comfy_prompt_id) learned[t.comfy_prompt_id] = { ep, ref: r.id, view, take: t.take };
    }
  }
  if (Object.keys(learned).length) set((s) => ({ refPrompts: { ...s.refPrompts, ...learned } }));
}

let refsTimer: ReturnType<typeof setTimeout> | null = null;

export function scheduleRefsRefresh(delay = 200) {
  if (refsTimer) clearTimeout(refsTimer);
  refsTimer = setTimeout(() => {
    refsTimer = null;
    if (get().ep) void loadRefs();
  }, delay);
}

export function setRefsFilter(refsFilter: RefFilter) {
  set({ refsFilter });
}

export function toggleRefOpen(id: string, open?: boolean) {
  set((s) => ({ refOpen: { ...s.refOpen, [id]: open ?? !s.refOpen[id] } }));
}

export function selectRefTake(ref: string, view: string | null, take: number | null) {
  set({ refSel: take == null ? null : { ref, view, take } });
}

/** Open the Refs tab on the refs a shot (or the whole episode) is missing. */
export function showMissingRefs(shot?: string | null) {
  const s = get();
  const st = s.ep ? s.status[statusKey(s.ep, s.pass)] : undefined;
  const paths = new Set((st?.shots ?? []).filter((x) => !shot || x.shot === shot).flatMap((x) => (x.missing_refs ?? []).map((m) => normPath(m.path))));
  set({ menu: null });
  host().show("refs");
  void loadRefs().then((refs) => {
    const open: Record<string, boolean> = {};
    for (const r of refs ?? []) if (paths.has(normPath(r.path))) open[r.id] = true;
    set((x) => ({ refsFilter: "missing", refOpen: { ...x.refOpen, ...open } }));
  });
}

export async function generateRef(req: Omit<RefGenerateRequest, "ep">): Promise<boolean> {
  const ep = get().ep;
  if (!ep) return false;
  return withBusy(`refgen|${req.ref}`, async () => {
    try {
      const backend = get().renderBackend || undefined;
      const r = await api().refsGenerate({ ...req, ep, ...(backend ? { backend } : {}) });
      const learned: Record<string, RefTakeRef> = {};
      for (const q of r.queued) learned[q.prompt_id] = { ep, ref: q.ref, view: q.view ?? null, take: q.take };
      set((s) => ({ refPrompts: { ...s.refPrompts, ...learned } }));
      if (r.queued.length) {
        host().toast("success", `Queued ${r.queued.length} candidate${r.queued.length > 1 ? "s" : ""}`, r.queued.map((q) => `${refLabel(q.ref, q.view)} ${tn(q.take)}`).join(", "));
      }
      // a voice on H3: dub tracks of one of its lines, each landing as a candidate when it's made
      if (r.dub_tracks?.length) {
        host().toast("success", `Queued ${r.dub_tracks.length} read${r.dub_tracks.length > 1 ? "s" : ""} of ${r.shot} on ${r.target}`,
          `“${r.line}”: each lands as a candidate when it's done.`);
      }
      for (const x of r.errors) host().toast("error", `${refLabel(x.ref ?? req.ref, x.view)} didn't queue`, x.error);
      scheduleRefsRefresh(0);
      return r.queued.length > 0 || (r.dub_tracks?.length ?? 0) > 0;
    } catch (e) {
      report(`Couldn't generate ${refLabel(req.ref, req.view)}`, e);
      return false;
    }
  });
}

/**
 * Generate missing (POST /seriesmith/refs/generate-missing): one candidate for
 * every missing series ref, and every needed keyframe filled (continuity from
 * the neighbouring take, else a still; a script path imported). A dry run
 * first lists what it would do, to confirm: it can be a lot of GPU work.
 */
/** `unused`: also the pictures no shot uses yet (the guide's: a new episode has no shots). */
export async function generateMissing(ask = true, unused = false): Promise<void> {
  const s = get();
  const ep = s.ep;
  if (!ep) return;
  const pass = s.pass;
  const scope = unused ? { unused: true } : {};
  await withBusy("refgen|missing", async () => {
    try {
      if (ask) {
        const plan = await api().refsGenerateMissing({ ep, pass, dry_run: true, ...scope });
        const lines = [
          ...plan.queued.map((q) => `• ${refLabel(q.ref, q.view)}${q.method && q.method !== "generate" ? ` (${q.method})` : ""}`),
          ...plan.picked.map((p) => `• ${refLabel(p.ref, p.view)} (${p.method ?? "import"})`),
        ];
        if (!lines.length) {
          host().toast("info", "Nothing to generate", plan.skipped.length
            ? plan.skipped.slice(0, 8).map((x) => `${refLabel(x.ref, x.view)}: ${x.reason}`).join("\n")
            : "Every missing ref already has a candidate queued or waiting.");
          return;
        }
        const n = lines.length;
        const more = n > 30 ? `\n… and ${n - 30} more` : "";
        const paidNote = isPaidBackend(get().renderBackend)
          ? `\n\nThey go to ${get().renderBackend}: each is a paid run on your Comfy account.` : "";
        if (!confirm(`Generate ${n} missing ref${n > 1 ? "s" : ""} (${pass})?${paidNote}\n\n${lines.slice(0, 30).join("\n")}${more}`
          + `${plan.skipped.length ? `\n\n${plan.skipped.length} skipped (already queued, or can't be made here).` : ""}`
          + "\n\nEach becomes live automatically when it finishes (you can pick another candidate later).")) return;
      }
      const backend = get().renderBackend || undefined;
      const r = await api().refsGenerateMissing({ ep, pass, ...scope, ...(backend ? { backend } : {}) });
      const learned: Record<string, RefTakeRef> = {};
      for (const q of r.queued) if (q.prompt_id && q.take != null) learned[q.prompt_id] = { ep, ref: q.ref, view: q.view ?? null, take: q.take };
      set((st) => ({
        refPrompts: { ...st.refPrompts, ...learned },
        missingResult: { ...st.missingResult, [ep]: { ...r, pass, at: Date.now() } },
      }));
      const text = missingResultText(r);
      const errors = r.errors ?? [];
      if (r.queued.length || r.picked.length) host().toast("success", text.summary, text.detail || undefined);
      else host().toast("info", text.summary, text.detail || undefined);
      if (errors.length) {
        host().toast("error", `${errors.length} didn't queue`, errors.map((x) => `${x.ref ? `${refLabel(x.ref, x.view)}: ` : ""}${x.error}`).join("\n"));
      }
      scheduleRefsRefresh(0);
      if (r.picked.length) scheduleRefresh(0);
    } catch (e) {
      report("Generate missing failed", e);
    }
  });
}

export function dismissMissingResult() {
  const ep = get().ep;
  if (!ep) return;
  set((s) => {
    const missingResult = { ...s.missingResult };
    delete missingResult[ep];
    return { missingResult };
  });
}

/**
 * The episode's image target for refs or keyframes (PUT /seriesmith/refs/defaults,
 * kept in overrides.json; series.json isn't changed). null goes back to the
 * series config's, else the built-in default.
 */
export async function setRefDefault(kind: RefTargetKind, target: string | null): Promise<boolean> {
  const ep = get().ep;
  if (!ep) return false;
  return withBusy(`refdefaults|${kind}`, async () => {
    try {
      const fields = kind === "keyframes" ? { keyframe_target: target } : kind === "edits" ? { edit_target: target }
        : kind === "turns" ? { turn_target: target } : kind === "voices" ? { voice_target: target } : { target };
      const r = await api().putRefDefaults(ep, fields);
      set((s) => ({ refDefaults: { ...s.refDefaults, [ep]: r.defaults ?? null } }));
      const what = kind === "keyframes" ? "Keyframes" : kind === "edits" ? "Edits" : kind === "turns" ? "Turns" : kind === "voices" ? "Voices" : "Refs";
      const label = (id: string | null | undefined) => get().targets?.targets.find((t) => t.id === id)?.label ?? id ?? "";
      const now = kind === "keyframes" ? r.defaults?.keyframe_target : kind === "edits" ? r.defaults?.edit_target
        : kind === "turns" ? r.defaults?.turn_target : kind === "voices" ? r.defaults?.voice_target : r.defaults?.target;
      host().toast(
        "success",
        target ? `${what} now generate with ${label(target)}` : `${what} are back on ${label(now) || "automatic"}`,
        target ? "For this episode (kept in overrides.json; series.json isn't changed). A ref with its own model keeps it." : undefined,
      );
      // the picked model changes what each ref's `effective` says
      // each ref's effective target (and a keyframe's edit_refs) follow
      await loadRefs(ep);
      return true;
    } catch (e) {
      report("Couldn't change the image model", e);
      return false;
    }
  });
}

/** A still for a shot's keyframe, with the keyframe image model. */
export async function generateKeyframe(shot: string, which: KeyframeEnd = "first"): Promise<boolean> {
  const ep = get().ep;
  if (!ep) return false;
  set({ menu: null });
  return generateRef({
    ref: keyframeRefId(shot, which), view: null, count: 1, seed_mode: "auto", seed: null, prompt: null, model: null, loras: null, steps: null, note: "",
  });
}

/**
 * Unpick a ref (DELETE /seriesmith/refs/pick): its live file goes, its candidates
 * stay. For a keyframe this is Clear: the shot renders without one. Asks
 * first (a series ref gets a stronger warning).
 */
export async function clearRef(ref: string, view: string | null = null, ask = true): Promise<boolean> {
  const s = get();
  const ep = s.ep;
  if (!ep) return false;
  const r = s.refs[ep]?.find((x) => x.id === ref);
  const kf = isKeyframeRef(r ?? { id: ref, kind: "keyframe", scope: "shot" }) && /^shot:/.test(ref);
  let text = kf
    ? clearKeyframeText(r ?? { id: ref, need: null })
    : clearSeriesRefText(refLabel(ref, view), r ? usedBy(r, s.pass).length : 0);
  // other episodes read this live file: clearing it blocks them too
  const warn = r ? sharedWarning(r, ep, "clear") : null;
  if (warn) text = `${warn.title}

${warn.body}

${text}`;
  set({ menu: null });
  if ((ask || warn) && !confirm(text)) return false;
  return withBusy(`refclear|${ref}`, async () => {
    try {
      replaceRef(ep, await api().refsUnpick(ep, ref, view));
      const k = kf ? keyframeOf(r ?? { id: ref }) : null;
      host().toast("info", kf && k ? `${k.shot}'s ${k.which} keyframe cleared` : `${refLabel(ref, view)} cleared`,
        kf ? (r?.need === "required" ? `${k?.shot} can't render until it has one again.` : `${k?.shot} renders without it; its candidates stay.`) : "Its candidates stay; pick one to make it live again.");
      scheduleRefsRefresh(0);
      scheduleRefresh(0);
      const shot = get().shot;
      if (shot) void loadDetail(shot, get().pass, true, ep);
      return true;
    } catch (e) {
      report(`Couldn't clear ${refLabel(ref, view)}`, e);
      return false;
    }
  });
}

/** Open the Refs tab on one ref, scrolled to it and expanded. */
export function focusRef(id: string) {
  set((s) => ({
    menu: null,
    // keep the filter unless it would hide the ref
    refsFilter: (() => {
      const r = s.ep ? s.refs[s.ep]?.find((x) => x.id === id) : undefined;
      return r && passesFilter(r, s.refsFilter, s.pass) ? s.refsFilter : "all";
    })(),
    refOpen: { ...s.refOpen, [id]: true },
    refFocus: { id, n: (s.refFocus?.n ?? 0) + 1 },
  }));
  host().show("refs");
  void loadRefs();
}

function replaceRef(ep: string, ref: Ref) {
  if (!ref || typeof ref !== "object" || !("id" in ref)) return;
  set((s) => {
    const list = s.refs[ep];
    if (!list) return {};
    return { refs: { ...s.refs, [ep]: list.map((r) => (r.id === ref.id ? ref : r)) } };
  });
}

/**
 * Discard a candidate (POST /seriesmith/refs/discard): it moves to
 * `refs/_takes/_trash/` (nothing is deleted). If it's the live pick, the ref
 * (or view) is cleared as Clear does. Refused for a queued one. Asks first.
 */
export async function discardRefTake(ref: string, view: string | null, take: number, ask = true): Promise<boolean> {
  const s = get();
  const ep = s.ep;
  if (!ep) return false;
  const r = s.refs[ep]?.find((x) => x.id === ref);
  const list = r ? (view ? r.views?.find((v) => v.view === view)?.takes : r.takes) ?? [] : [];
  const t = list.find((x) => x.take === take);
  if (t?.status === "queued") {
    host().toast("warn", `${refLabel(ref, view)} ${tn(take)} is still queued`, "It can be discarded once it has finished or failed.");
    return false;
  }
  // Phase 9c-B: discarding a voice's live candidate clears it too, as for an
  // image — except a voice the series config names no sample for (nothing to clear)
  const clearable = !!r && (r.kind !== "voice" || !!r.path);
  const live = clearable && (view ? r!.views?.find((v) => v.view === view)?.picked : r!.picked) === take;
  let text = discardRefText(refLabel(ref, view), take, live, r && isKeyframeRef(r) ? "keyframe" : "ref");
  // discarding the live take clears the ref, which removes a file other
  // episodes may be reading
  const warn = live && r ? sharedWarning(r, ep, "clear") : null;
  if (warn) text = `${warn.title}

${warn.body}

${text}`;
  if ((ask || warn) && !confirm(text)) return false;
  return withBusy(`refdiscard|${ref}|${view ?? ""}|${take}`, async () => {
    try {
      replaceRef(ep, await api().refsDiscard({ ep, ref, view, take }));
      const sel = get().refSel;
      if (sel && sel.ref === ref && (sel.view ?? null) === view && sel.take === take) set({ refSel: null });
      const v = get().viewer;
      if (v?.kind === "image" && v.ref === ref && (v.view ?? null) === view && (v.a === take || v.b === take)) set({ viewer: null });
      host().toast("info", `Discarded ${refLabel(ref, view)} ${tn(take)}`,
        `Moved to refs/_takes/_trash (move it back by hand to undo).${live ? " It was live: the ref is cleared until you pick another." : ""}`);
      scheduleRefsRefresh(0);
      if (live) scheduleRefresh(0);
      return true;
    } catch (e) {
      report(`Couldn't discard ${refLabel(ref, view)} ${tn(take)}`, e);
      return false;
    }
  });
}

/**
 * Upload a file into a ref slot (a character's view, a keyframe, any ref):
 * multipart POST /seriesmith/refs/import with pick=1, so it goes live at once.
 * Progress and errors show on the slot (store.uploads).
 */
export async function uploadRef(ref: string, view: string | null, file: File, pick = true): Promise<boolean> {
  const ep = get().ep;
  if (!ep) return false;
  const key = uploadKey(ref, view);
  const r = get().refs[ep]?.find((x) => x.id === ref);
  const problem = fileKindProblem(file, r?.kind === "voice" ? "audio" : "image") || (file.size > UPLOAD_LIMIT ? `${file.name} is ${(file.size / 1024 / 1024).toFixed(0)} MB: the limit is ${UPLOAD_LIMIT / 1024 / 1024} MB.` : "");
  const put = (u: AppState["uploads"][string] | null) => set((s) => {
    const uploads = { ...s.uploads };
    if (u) uploads[key] = u;
    else delete uploads[key];
    return { uploads };
  });
  if (problem) {
    put({ name: file.name, sent: 0, total: file.size, error: problem });
    return false;
  }
  if (get().uploads[key] && !get().uploads[key].error && get().uploads[key].take == null) return false; // one at a time per slot
  // an upload that picks overwrites the live file, which other episodes may read
  if (pick && r) {
    const warn = sharedWarning(r, ep, "pick");
    if (warn && !confirm(`${warn.title}

${warn.body}`)) return false;
  }
  put({ name: file.name, sent: 0, total: file.size });
  try {
    const t = await api().refsUpload({ ep, ref, view, pick, file, name: file.name }, (sent, total) => {
      const cur = get().uploads[key];
      if (cur && !cur.error) put({ ...cur, sent, total: total || cur.total });
    });
    put(null);
    host().toast("success", `${refLabel(ref, view)}: ${file.name} uploaded`, t?.take != null ? `${tn(t.take)}${pick ? " is live" : ": pick it to make it live"}.` : undefined);
    await loadRefs(ep);
    if (t?.take != null) selectRefTake(ref, view, t.take);
    // a new live file: missing refs and ref-stale takes follow
    if (pick) {
      scheduleRefresh(0);
      const shot = get().shot;
      if (shot) void loadDetail(shot, get().pass, true, ep);
    }
    return true;
  } catch (e) {
    put({ name: file.name, sent: 0, total: file.size, error: errText(e) });
    return false;
  }
}

// ---------------------------------------------------------------------------
// P8: supplying files in bulk
// ---------------------------------------------------------------------------

/**
 * Files dropped in bulk (or picked). The server says which slot each name means
 * (POST /seriesmith/refs/match) and the window shows that table before a byte is
 * sent: routing a picture by guessing its name is only safe if the guess is on
 * screen first.
 *
 * One file is not bulk -- `slot` sends it straight to that slot, as a drop on a
 * single ref row always has.
 */
export async function openSupply(files: File[]): Promise<void> {
  const ep = get().ep;
  if (!ep || !files.length) return;
  set({ supply: { files, match: null, error: null, busy: null, done: [] } });
  if (!get().refs[ep]) void loadRefs(ep);              // the dialog names each ref
  try {
    const match = await api().refsMatch(ep, files.map((f) => f.name));
    if (get().supply) set({ supply: { ...get().supply!, match } });
  } catch (e) {
    if (get().supply) set({ supply: { ...get().supply!, error: errText(e) } });
  }
}

export function closeSupply() {
  set({ supply: null });
}

/**
 * Upload every matched file, one at a time so a 68-file supply can't flood
 * ComfyUI, picking each so it goes live. The window fills in as it goes and the
 * summary names anything that failed.
 */
export async function runSupply(): Promise<void> {
  const st = get().supply;
  const ep = get().ep;
  if (!st || !ep || !st.match || st.busy) return;
  const byName = new Map(st.files.map((f) => [f.name, f]));
  const done: NonNullable<AppState["supply"]>["done"] = [];
  for (const m of st.match.matched) {
    const file = byName.get(m.file);
    if (!file) continue;
    if (!get().supply) return;                       // closed while we worked
    set({ supply: { ...get().supply!, busy: m.file, done: [...done] } });
    let ok = false;
    let why: string | undefined;
    try {
      const t = await api().refsUpload(
        { ep, ref: m.ref, view: m.view, pick: true, file, name: file.name });
      ok = t?.take != null;
    } catch (e) {
      why = errText(e);
    }
    done.push({ file: m.file, ref: m.ref, view: m.view, ok, why });
  }
  if (!get().supply) return;
  set({ supply: { ...get().supply!, busy: null, done } });
  const good = done.filter((d) => d.ok).length;
  const bad = done.length - good;
  await loadRefs(ep);
  scheduleRefresh(0);
  if (good) {
    host().toast(bad ? "info" : "success", `Supplied ${good} reference${good === 1 ? "" : "s"}`,
                 bad ? `${bad} didn't go in — the window says which.` : "Each one is live.");
  } else if (bad) {
    host().toast("error", "Nothing was supplied", done[0]?.why ?? "");
  }
  if (!bad) closeSupply();
}

/** A drop, following any folders in it (P8). Reads the entries before the drop
 *  event is over, so callers hand over the DataTransfer, not a file list. */
export async function dropFilesFromDrag(dt: DataTransfer | null,
                                        slot?: { ref: string; view: string | null }): Promise<void> {
  const files = await filesFromDrag(dt);
  await dropFiles(files, slot);
}

/** A drop or a file pick anywhere that takes many: one file keeps the old
 *  single-slot path when a slot is given, otherwise it goes through Supply. */
export async function dropFiles(files: FileList | File[] | null,
                               slot?: { ref: string; view: string | null }): Promise<void> {
  const list = Array.from(files ?? []);
  if (!list.length) return;
  if (slot && list.length === 1) {
    await uploadRef(slot.ref, slot.view, list[0]);
    return;
  }
  await openSupply(list);
}

// ---------------------------------------------------------------------------
// P10: a pass's issues — the notepad you fill while watching
// ---------------------------------------------------------------------------

export async function loadIssues(ep = get().ep, pass = get().pass): Promise<void> {
  if (!ep) return;
  try {
    const issues = await api().issues(ep, pass);
    set((s) => ({ issues: { ...s.issues, [statusKey(ep, pass)]: issues } }));
  } catch {
    // a server without the routes (an older node pack): no notepad, no noise
  }
}

/** The issues on screen now, newest last. */
export function issuesOf(ep: string | null, pass: Pass): Issue[] {
  return (ep ? get().issues[statusKey(ep, pass)] : undefined) ?? [];
}

/**
 * Open the note box for a shot. `n` on the selected clip and the clip menu's
 * **Add issue…** both come here; the take defaults to the one the cut plays,
 * which is what the person is looking at.
 */
export function openIssue(shot: string, pass = get().pass, take?: number | null, text = "") {
  const s = get();
  const st = s.ep ? s.status[statusKey(s.ep, pass)] : undefined;
  const sh = st?.shots.find((x) => x.shot === shot);
  set({
    menu: null,
    issueDraft: {
      shot, pass,
      take: take ?? sh?.cut.take ?? null,
      text, category: null, error: null,
    },
  });
  void loadIssueCategories();
}

/** The categories a note can be filed as, read once from the server. */
export async function loadIssueCategories(): Promise<void> {
  if (get().issueCategories) return;
  try {
    set({ issueCategories: await api().issueCategories() });
  } catch {
    // a server without the route (an older node pack): the box has no category
  }
}

export function setIssueText(text: string) {
  const d = get().issueDraft;
  if (d) set({ issueDraft: { ...d, text, error: null } });
}

export function setIssueCategory(category: string | null) {
  const d = get().issueDraft;
  if (d) set({ issueDraft: { ...d, category, error: null } });
}

export function closeIssue() {
  set({ issueDraft: null });
}

/** Save the note. The box stays open with the reason if it is refused. */
export async function saveIssue(): Promise<boolean> {
  const d = get().issueDraft;
  const ep = get().ep;
  if (!d || !ep || d.busy) return false;
  if (!d.text.trim()) {
    set({ issueDraft: { ...d, error: "Say what is wrong with the shot." } });
    return false;
  }
  set({ issueDraft: { ...d, busy: true, error: null } });
  try {
    await api().addIssue({
      ep, pass: d.pass, shot: d.shot, note: d.text.trim(), take: d.take,
      ...(d.category ? { category: d.category } : {}),
    });
    set({ issueDraft: null });
    await loadIssues(ep, d.pass);
    host().toast("success", `Noted for ${d.shot}`, "It is in this pass's issues.");
    return true;
  } catch (e) {
    set({ issueDraft: { ...get().issueDraft!, busy: false, error: errText(e) } });
    return false;
  }
}

/** A cast card: an entry of the series config as a form (null closes it). */
export function openSubjectCard(card: { kind: import("./lib/seriesForm").CardKind; id: string | null } | null) {
  set({ subjectCard: card, menu: null });
}

/** A new cast card's entry was added (Simple's + Create picks it). */
export function noteCardAdded(added: { kind: import("./lib/seriesForm").CardKind; id: string }) {
  set({ cardAdded: added });
}

/** The shot form: edit `shot`, or add one after `after` (null: at the end). */
export function openShotForm(form: ShotFormOpen | null) {
  set({ shotForm: form, menu: null });
}

/** The new episode wizard: an episode in `parent`, or a new series in a show
 * folder made inside it (null closes it). */
export function openWizard(w: { parent: string; newSeries: boolean; from?: "write" | "xml" } | null) {
  set({ wizard: w, menu: null });
}

/** The Series settings form: the series config as fields. */
export function openSeriesForm(open = true) {
  set({ seriesFormOpen: open, menu: null });
}

export function openIssues(open = true) {
  set({ issuesOpen: open });
  if (open) {
    void loadIssues();
    void loadIssueCategories();
  }
}

export async function resolveIssue(id: string): Promise<void> {
  const ep = get().ep;
  if (!ep) return;
  const pass = get().pass;
  try {
    await api().resolveIssue(ep, id);
    await loadIssues(ep, pass);
  } catch (e) {
    report("The issue wasn't resolved", e);
  }
}

export async function clearIssues(addressedOnly: boolean): Promise<void> {
  const ep = get().ep;
  if (!ep) return;
  const pass = get().pass;
  const n = issuesOf(ep, pass).filter((x) => !addressedOnly || x.addressed).length;
  if (!n) return;
  const what = addressedOnly
    ? `Clear ${n} addressed issue${n === 1 ? "" : "s"}?`
    : `Clear all ${n} issue${n === 1 ? "" : "s"} of the ${pass} pass?`;
  if (!confirm(`${what}\n\nThe notes go; nothing else is touched.`)) return;
  try {
    await api().clearIssues(ep, pass, addressedOnly);
    await loadIssues(ep, pass);
  } catch (e) {
    report("The issues weren't cleared", e);
  }
}

/**
 * The markdown on the clipboard, to paste into an assistant. It is pages long,
 * so this does its own copy rather than `copyText` (whose toast shows the text)
 * and says what to do when the clipboard is blocked.
 */
export async function copyIssueExport(): Promise<void> {
  const ep = get().ep;
  if (!ep) return;
  const pass = get().pass;
  let text: string;
  try {
    text = await api().exportIssues(ep, pass);
  } catch (e) {
    report("The export didn't come", e);
    return;
  }
  const n = issuesOf(ep, pass).filter((x) => !x.addressed).length;
  try {
    await navigator.clipboard.writeText(text);
    host().toast("success", `${n} issue${n === 1 ? "" : "s"} copied`,
                 "Paste it into an assistant; it carries the script and prompt for each shot.");
  } catch {
    // no clipboard (no focus, insecure context): the CLI writes the same document
    host().toast("warn", "The clipboard is blocked",
                 `Run: seriesmith issues "${ep}" --${pass} --export -o issues.md`);
  }
}

export function dismissUpload(ref: string, view: string | null) {
  const key = uploadKey(ref, view);
  set((s) => {
    const uploads = { ...s.uploads };
    delete uploads[key];
    return { uploads };
  });
}


export async function pickRef(ref: string, view: string | null, take: number): Promise<boolean> {
  const ep = get().ep;
  if (!ep) return false;
  // P9: the live file may be one other episodes read, and may be one nothing has
  // a candidate for. Silent when it is this episode's own pick (the usual case).
  const r = get().refs[ep]?.find((x) => x.id === ref);
  const warn = r ? sharedWarning(r, ep, "pick") : null;
  if (warn && !confirm(`${warn.title}

${warn.body}`)) return false;
  return withBusy(`refpick|${ref}`, async () => {
    try {
      const r = await api().refsPick({ ep, ref, view, take });
      const isRef = !!r && typeof r === "object" && "id" in r;
      if (isRef) replaceRef(ep, r);
      const sheet = !!view && isRef && !!r.views && r.views.length >= 4 && r.live_from === "views";
      // Phase 9c-B: picking a voice for a character with no `voice_sample`
      // writes one into series.json (through the 9a save path, with a history copy)
      const wrote = isRef && r.series_changed === true;
      host().toast(
        "success",
        `${refLabel(ref, view)}: ${tn(take)} is live`,
        wrote
          ? view ? `series.json's \`views\` now name this character's separate pictures, and each shot sends the one its size asks for (the old file is in _history/).`
            : `series.json now names ${r.path ?? "the sample"} as this character's voice_sample (the old file is in _history/).`
          : sheet ? "All four views are picked: the sheet is stitched." : undefined,
      );
      // the live file changed: missing refs and ref-stale takes follow
      scheduleRefsRefresh(0);
      scheduleRefresh(0);
      // the series config changed on disk: an open window looks again
      if (wrote) afterAuthoredWrite(null);
      return true;
    } catch (e) {
      report(`Couldn't pick ${refLabel(ref, view)} ${tn(take)}`, e);
      return false;
    }
  });
}

/**
 * A shot's first (or last) keyframe from a frame of a video take
 * (POST /seriesmith/refs/keyframe). With no source: the neighbouring shot in the
 * cut (previous for first, next for last) and the take its cut entry uses.
 */
/** A take's shot rendered on its model's fallback (H3 Ref2VA: H3 FL2VA) from a first frame: the
 * shot's own first keyframe, else the take's first frame, else one made on the keyframe model
 * (POST /seriesmith/render/fallback; the retries' last rung, asked for by hand). */
/** A held shot's lines voiced on `model` (the episode's voice model when null), then the picture
 * held over them, the voice as it came (POST /seriesmith/hold/voice). A paid model asks first. */
export async function voiceHold(shot: string, model: string | null): Promise<boolean> {
  const ep = get().ep;
  if (!ep) return false;
  const pass = get().pass;
  const backend = get().renderBackend || null;
  return withBusy(`holdvoice|${shot}`, async () => {
    const ask = (confirm_chars?: number) => api().holdVoice({ ep, pass, shot, model,
      ...(confirm_chars != null ? { confirm_chars } : {}), ...(backend ? { backend } : {}) });
    try {
      let r;
      try {
        r = await ask();
      } catch (e) {
        const chars = e instanceof ApiError && e.status === 409 ? (e.data as { chars?: number } | undefined)?.chars : undefined;
        if (chars == null) throw e;
        if (!confirm(`${(e as ApiError).message}\n\nSend ${chars} characters?`)) return false;
        r = await ask(chars);
      }
      host().toast("success", `${shot}: voicing its lines, then holding it`,
        r.voice === "dub" ? `a dub track on ${r.model}` : `a take of each line on ${r.model}`);
      scheduleRefresh(0);
      return true;
    } catch (e) {
      report(`Couldn't voice ${shot}`, e);
      return false;
    }
  });
}

export async function renderFallback(shot: string, take: number, pass?: Pass): Promise<boolean> {
  const ep = get().ep;
  if (!ep) return false;
  const p = pass ?? get().pass;
  return withBusy(`fallback|${shot}`, async () => {
    try {
      const backend = get().renderBackend || null;
      const r = await api().renderFallback({ ep, pass: p, shot, take, ...(backend ? { backend } : {}) });
      host().toast("success", `${shot}: rendering ${r.did}`, r.lines.join("\n") || undefined);
      scheduleRefsRefresh(0);
      scheduleRefresh(0);
      return true;
    } catch (e) {
      report(`Couldn't render ${shot} from a first frame`, e);
      return false;
    }
  });
}

export async function keyframeFromTake(opts: {
  shot: string;
  which?: KeyframeEnd;
  sourceShot?: string | null;
  sourceTake?: number | null;
  frame?: number | "first" | "last" | null;
  pass?: Pass;
  /** true: it goes live even over a keyframe the shot has (its own take's frame, asked for) */
  pick?: boolean;
}): Promise<Ref | null> {
  const ep = get().ep;
  if (!ep) return null;
  const which = opts.which ?? "first";
  const pass = opts.pass ?? get().pass;
  return withBusy(`keyframe|${opts.shot}|${which}`, async () => {
    try {
      const r = await api().refsKeyframe({
        ep, pass, shot: opts.shot, which,
        source_shot: opts.sourceShot ?? null, source_take: opts.sourceTake ?? null, frame: opts.frame ?? null,
        ...(opts.pick ? { pick: true } : {}),
      });
      upsertRef(ep, r);
      const t = r.takes[r.takes.length - 1];
      const from = keyframeSource(t);
      const live = !!t && r.picked === t.take;
      host().toast(
        "success",
        `${opts.shot}: ${which} frame${from ? ` from ${from}` : ""}`,
        live
          ? `${tn(t.take)} is the live ${which} keyframe.`
          : `Added as ${tn(t?.take)}; ${opts.shot} already has a ${which} keyframe (${tn(r.picked)}). Pick the new one in the Refs tab to use it.`,
      );
      // the live keyframe may have changed: takes that used the old one go ref-stale
      scheduleRefsRefresh(0);
      scheduleRefresh(0);
      return r;
    } catch (e) {
      report(`Couldn't make ${opts.shot}'s ${which} keyframe`, e);
      return null;
    }
  });
}

/** Open the Refs tab on a shot's keyframes. */
export function openKeyframesInRefs(shot: string) {
  set((s) => ({
    menu: null,
    refsFilter: s.refsFilter === "missing" ? "episode" : s.refsFilter,
    refOpen: { ...s.refOpen, [keyframeRefId(shot, "first")]: true, [keyframeRefId(shot, "last")]: true },
  }));
  host().show("refs");
  void loadRefs();
}

/** A ref from a route: replace it in the list, or add it (a new keyframe). */
function upsertRef(ep: string, ref: Ref) {
  if (!ref || typeof ref !== "object" || !("id" in ref)) return;
  set((s) => {
    const list = s.refs[ep];
    if (!list) return {};
    const has = list.some((r) => r.id === ref.id);
    return { refs: { ...s.refs, [ep]: has ? list.map((r) => (r.id === ref.id ? ref : r)) : [...list, ref] } };
  });
}

export async function importRef(ref: string, view: string | null, sourcePath: string): Promise<boolean> {
  const ep = get().ep;
  if (!ep) return false;
  return withBusy(`refimport|${ref}`, async () => {
    try {
      const t = await api().refsImport({ ep, ref, view, source_path: sourcePath });
      host().toast("success", `Imported into ${refLabel(ref, view)}`, `${tn(t?.take)} from ${sourcePath}. Pick it to make it live.`);
      await loadRefs(ep);
      if (t?.take != null) selectRefTake(ref, view, t.take);
      return true;
    } catch (e) {
      report(`Couldn't import into ${refLabel(ref, view)}`, e);
      return false;
    }
  });
}

export async function saveRefOverride(ref: string, fields: OverrideFields, view: string | null = null): Promise<boolean> {
  const ep = get().ep;
  if (!ep) return false;
  if (!Object.keys(fields).length) return true;
  return withBusy(`refoverride|${ref}`, async () => {
    try {
      await api().putRefOverride({ ep, ref, view, fields });
      host().toast("success", `${refLabel(ref, view)}: settings saved`, Object.keys(fields).join(", "));
      await loadRefs(ep);
      return true;
    } catch (e) {
      report(`Couldn't save ${refLabel(ref, view)}'s settings`, e);
      return false;
    }
  });
}

export async function revertRefOverride(ref: string, view: string | null = null) {
  const ep = get().ep;
  if (!ep) return;
  return withBusy(`refoverride|${ref}`, async () => {
    try {
      await api().deleteRefOverride(ep, ref, view);
      host().toast("info", `${refLabel(ref, view)}: back to the series config's settings`);
      await loadRefs(ep);
    } catch (e) {
      report(`Couldn't revert ${refLabel(ref, view)}`, e);
    }
  });
}

/** Compare a ref's candidates (stills) in the viewer. */
/** The live file of a ref (a character's stitched sheet, a prop, a plate). */
export function openRefFile(ref: string, file: string) {
  set({
    viewer: { kind: "image", shot: "", pass: get().pass, a: null, b: null,
              mode: "single", target: "a", ref, view: null, file },
    menu: null,
  });
}

/** The gallery, on a ref (its live picture open) or a shot (its cut take
 * open), a group, a sequence, or everything. Its switches (live only, whole
 * series) stay as they were, when it's open already. */
export function openGallery(scope: Partial<GalleryScope> = {}) {
  const s = get();
  const prev = s.gallery;
  const next: GalleryScope = {
    kind: "refs", group: null, ref: null, seq: null, shot: null,
    picksOnly: prev?.picksOnly ?? false, series: prev?.series ?? false, query: "",
    ...scope,
  };
  const refs = (s.ep && s.refs[s.ep]) || [];
  const st = s.ep ? s.status[statusKey(s.ep, s.pass)] : undefined;
  const open = next.kind === "refs"
    ? (next.ref ? liveKey(gallerySections(refs, next, s.pass), next.ref) : null)
    : next.kind === "shots" ? (next.shot ? cutKey(shotSections(st, next, s.pass), next.shot) : null)
    : null;
  set({ gallery: { ...next, open, at: open }, menu: null });
}

export function updateGallery(patch: Partial<NonNullable<AppState["gallery"]>>) {
  const g = get().gallery;
  if (g) set({ gallery: { ...g, ...patch } });
}

export function closeGallery() {
  set({ gallery: null });
}

export function openImageCompare(ref: string, view: string | null, a: number | null, b: number | null = null) {
  set({
    viewer: { kind: "image", shot: "", pass: get().pass, a, b, mode: b != null ? "side" : "single", target: b != null ? "b" : "a", ref, view },
    menu: null,
  });
}

// ---------------------------------------------------------------------------
// Phase 9a: the Script and Series config windows, promote
// ---------------------------------------------------------------------------

export function openSource(file: SourceFile) {
  set((s) => ({ sourceOpen: { ...s.sourceOpen, [file]: true }, menu: null }));
}

/** Close a window (the window asks about unsaved edits first). */
export function closeSource(file: SourceFile) {
  set((s) => ({
    sourceOpen: { ...s.sourceOpen, [file]: false },
    sourceDirty: { ...s.sourceDirty, [file]: false },
    // a request to show a shot is for this opening only
    scriptFocus: file === "script" ? null : s.scriptFocus,
  }));
}

export function setSourceDirty(file: SourceFile, dirty: boolean) {
  if (get().sourceDirty[file] !== dirty) set((s) => ({ sourceDirty: { ...s.sourceDirty, [file]: dirty } }));
}

/** Open the Script window scrolled to a shot's lines, and select the shot. */
export function showInScript(shot: string) {
  if (get().shot !== shot) select(shot, null);
  set((x) => ({
    sourceOpen: { ...x.sourceOpen, script: true },
    scriptFocus: { shot, n: (x.scriptFocus?.n ?? 0) + 1 },
    menu: null,
  }));
}

export function openPromote(shot: string | null = null) {
  set({ promote: { shot }, menu: null });
}

export function closePromote() {
  set({ promote: null });
}

/**
 * After the editor wrote an authored file (a save, a promote): show the build,
 * refresh the episode (and its refs), and have the open windows look at the
 * disk again.
 */
export function afterAuthoredWrite(buildResult: BuildResult | null) {
  if (buildResult) {
    set({ build: { busy: false, result: buildResult, error: null } });
    if (!buildResult.ok) host().toast("error", "The build failed", firstError(buildResult));
  }
  set((s) => ({ sourceN: s.sourceN + 1 }));
  void loadEpisodes();
  scheduleRefresh(0);
  const ep = get().ep;
  if (ep && get().refs[ep]) scheduleRefsRefresh(0);
}

// ---------------------------------------------------------------------------
// Phase 9c-A: the dialogue recording (attach, clear, align)
// ---------------------------------------------------------------------------

export function openTrackPanel() {
  const ep = get().ep;
  if (!ep) return;
  set({ trackPanel: { ep }, menu: null });
  void loadAlignReady();
}

export function closeTrackPanel() {
  set({ trackPanel: null });
}

/** GET /seriesmith/align/ready (cached; `force` asks again after an install). */
export async function loadAlignReady(force = false): Promise<void> {
  if (!force && get().alignReady) return;
  try {
    const alignReady = await api().alignReady();
    set({ alignReady, alignReadyError: null });
  } catch (e) {
    // an older server has no such route: the panel says so and still offers a run
    set({ alignReadyError: errText(e) });
  }
}

/** What the attach / clear answer means for the rest of the editor. */
function afterTrack(ep: string, r: TrackResult, what: string) {
  set((s) => ({ trackBuild: { ...s.trackBuild, [ep]: r.build ?? null } }));
  // the series config changed on disk (audio.track / audio.mode)
  afterAuthoredWrite(null);
  const aligned = r.track?.aligned ?? 0;
  if (r.build && !r.build.ok) {
    // expected while the script has no `audio:` windows: aligning writes them
    const e = needsAlignBuild(r.build);
    host().toast(
      e ? "warn" : "error",
      e ? `${what} — align to finish` : "The rebuild failed",
      e
        ? "With a recording attached every dialogue shot is a dub, and the build needs an `audio: in-out` window on each. Run “Align to the recording…” and it writes them."
        : buildError(r.build),
    );
  } else {
    host().toast("success", what, aligned ? `${aligned} shot${aligned === 1 ? "" : "s"} already have a dialogue window.` : undefined);
  }
}

/** POST /seriesmith/track with a path on the ComfyUI machine. */
export async function attachTrack(sourcePath: string): Promise<boolean> {
  const ep = get().ep;
  if (!ep || !sourcePath.trim()) return false;
  return withBusy("track", async () => {
    try {
      const r = await api().attachTrack(ep, sourcePath.trim(), get().pass);
      afterTrack(ep, r, r.copied === false
        ? `Using ${r.path ?? sourcePath} where it is`
        : `Attached ${r.path ?? sourcePath}`);
      return true;
    } catch (e) {
      report("Couldn't attach the recording", e);
      return false;
    }
  });
}

/** POST /seriesmith/track as multipart: a file from this computer. */
export async function uploadTrack(file: File): Promise<boolean> {
  const ep = get().ep;
  if (!ep) return false;
  const problem = trackFileProblem(file)
    || (file.size > UPLOAD_LIMIT ? `${file.name} is ${(file.size / 1024 / 1024).toFixed(0)} MB: the limit is ${UPLOAD_LIMIT / 1024 / 1024} MB.` : "");
  const key = uploadKey("track", null);
  const put = (u: AppState["uploads"][string] | null) => set((s) => {
    const uploads = { ...s.uploads };
    if (u) uploads[key] = u;
    else delete uploads[key];
    return { uploads };
  });
  if (problem) {
    put({ name: file.name, sent: 0, total: file.size, error: problem });
    return false;
  }
  put({ name: file.name, sent: 0, total: file.size });
  try {
    const r = await api().uploadTrack({ ep, file, name: file.name, pass: get().pass }, (sent, total) => {
      const cur = get().uploads[key];
      if (cur && !cur.error) put({ ...cur, sent, total: total || cur.total });
    });
    put(null);
    afterTrack(ep, r, `Attached ${r.path ?? file.name}`);
    return true;
  } catch (e) {
    put({ name: file.name, sent: 0, total: file.size, error: errText(e) });
    return false;
  }
}

/** POST /seriesmith/track `{track: null}`: the series config forgets it (the file stays). */
export async function clearTrack(ask = true): Promise<boolean> {
  const ep = get().ep;
  if (!ep) return false;
  const st = get().status[statusKey(ep, get().pass)];
  const name = trackName(st?.track);
  if (ask && !confirm(`Forget ${name || "the recording"}?\n\nThe file stays on disk; series.json stops naming it and the audio mode goes back to what it was. The script's \`audio:\` windows are left alone.`)) {
    return false;
  }
  return withBusy("track", async () => {
    try {
      const r = await api().clearTrack(ep, get().pass);
      afterTrack(ep, r, `${name || "The recording"} is no longer the episode's track`);
      return true;
    } catch (e) {
      report("Couldn't clear the recording", e);
      return false;
    }
  });
}

/**
 * POST /seriesmith/align: time the script against the recording. Progress arrives
 * as `seriesmith.align` events while it runs; a 409 means a dependency is missing
 * (the panel then says what to install, and into which Python).
 */
export async function runAlign(opts: { dryRun?: boolean; model?: string | null; snap?: boolean; vocals?: boolean } = {}): Promise<boolean> {
  const ep = get().ep;
  if (!ep) return false;
  const dryRun = !!opts.dryRun;
  const req: AlignRequest = { ep, pass: get().pass, dry_run: dryRun };
  if (opts.model) req.model = opts.model;
  if (opts.snap === false) req.snap = false;
  if (opts.vocals) req.vocals = true;
  set({
    alignRun: { ep, busy: true, dryRun, stage: "transcribe", pct: 0, text: dryRun ? "starting (dry run)" : "starting", error: null },
  });
  try {
    const r = await api().align(req);
    if (!("ok" in r)) {
      // queued (the cpu lane): its events follow it, and its last one has the answer
      followAlign(r.job);
      const { job } = await api().alignJob(ep);
      if (job && job.id === r.job.id && job.state !== "running") finishAlign(job);
      return true;
    }
    alignDone(ep, dryRun, r);
    return r.ok;
  } catch (e) {
    const data = e instanceof ApiError && e.status === 409 ? (e.data as (AlignMissing & { job?: AlignJob }) | undefined) : undefined;
    if (data?.job) {
      // one is already running for this episode: follow that one
      followAlign(data.job);
      return false;
    }
    set({ alignRun: { ep, busy: false, dryRun, stage: "", pct: 0, text: "", error: errText(e) } });
    if (data) {
      // keep the readiness panel truthful: the 409 carries the same fields
      set((s) => ({ alignReady: { ...(s.alignReady ?? { ready: false, python: "", install: "", ffmpeg: null, missing: [] }), ...data, ready: false } }));
      host().toast("warn", "align can't run yet", `${data.error}\n${data.install || ""}`.trim());
    } else {
      report("Align failed", e);
    }
    return false;
  }
}

/** POST /seriesmith/vocals: the recording's vocal stem made on local ComfyUI (optional:
 * for align from the stem, or an episode that dubs from it). `seriesmith.vocals` says when
 * it lands. */
export async function makeVocals(redo = false): Promise<boolean> {
  const ep = get().ep;
  if (!ep) return false;
  return withBusy("track", async () => {
    try {
      const r = await api().makeVocals(ep, redo);
      if (r.job) host().toast("info", "Making the vocal stem", "Queued on local ComfyUI (Jobs shows it).");
      else {
        host().toast("success", "The vocal stem is there", r.stem ?? undefined);
        await refreshEpisode(ep, get().pass);
      }
      return true;
    } catch (e) {
      report("Couldn't make the vocal stem", e);
      return false;
    }
  });
}

/** POST /seriesmith/track/dub_from: each dub shot's window cut from the recording's vocal
 * stem ("vocals") or the recording ("recording", the default). The stem is made when it
 * isn't there yet. */
export async function setDubFrom(dubFrom: "recording" | "vocals"): Promise<boolean> {
  const ep = get().ep;
  if (!ep) return false;
  const st = get().status[statusKey(ep, get().pass)];
  const ok = await withBusy("track", async () => {
    try {
      const r = await api().setDubFrom(ep, dubFrom, get().pass);
      afterTrack(ep, r, dubFrom === "vocals" ? "Dub shots now hear the vocal stem" : "Dub shots now hear the recording");
      return true;
    } catch (e) {
      report("Couldn't change where the dub shots' windows come from", e);
      return false;
    }
  });
  if (ok && dubFrom === "vocals" && !st?.track?.vocals) await makeVocals();
  return ok;
}

/** The page follows an align on the queue (just asked for, or found running). */
function followAlign(job: AlignJob) {
  set({
    alignRun: { ep: job.ep, busy: true, dryRun: job.dry_run, stage: job.stage, pct: num(job.pct),
                text: job.stage === "waiting" ? "waiting its turn (another long job is running)" : job.text, error: null, job: job.id },
  });
}

/** A queued align ended: its answer as a run in the request gives it, or why not. */
function finishAlign(job: AlignJob) {
  const run = get().alignRun;
  if (!run || run.job !== job.id || !run.busy) return;
  if (job.state === "done" && job.result) {
    alignDone(job.ep, job.dry_run, job.result);
    return;
  }
  set({ alignRun: { ep: job.ep, busy: false, dryRun: job.dry_run, stage: "", pct: 0, text: "", error: job.error || "align failed", job: job.id } });
  if (job.error === "canceled") host().toast("info", "Align canceled", "Nothing was written.");
  else host().toast("error", "Align failed", job.error);
}

/** GET /seriesmith/align/job: an align still running for the episode (the
 * window opened, or the page reloaded, while it runs) is followed again. */
export async function loadAlignJob(): Promise<void> {
  const ep = get().ep;
  if (!ep) return;
  try {
    const { job } = await api().alignJob(ep);
    if (job && job.state === "running" && sameEp(get().ep, ep) && !get().alignRun?.busy) followAlign(job);
  } catch {
    /* an older server without the route: the window works as before */
  }
}

/** An align's answer: the result shown, the toast, and after a real run the episode followed. */
function alignDone(ep: string, dryRun: boolean, r: AlignResult) {
  set((s) => ({
    alignRun: { ep, busy: false, dryRun, stage: "write", pct: 100, text: r.ok ? "done" : "finished with problems", error: null },
    alignResult: { ...s.alignResult, [ep]: r },
  }));
  const n = changedShots(r).length;
  host().toast(
    r.ok ? "success" : "warn",
    dryRun ? `Dry run: ${resultSummary(r)}` : `Aligned: ${resultSummary(r)}`,
    dryRun ? "Nothing was written. Run it for real to write the windows." : `${n} shot${n === 1 ? "" : "s"} changed; the script and series.json were written (copies in _history/).`,
  );
  if (!dryRun) {
    // the script changed on disk: open windows, the episode and its refs follow
    afterAuthoredWrite(r.build ?? null);
    set((s) => ({ trackBuild: { ...s.trackBuild, [ep]: r.build ?? null } }));
    // align leaves align_report.md beside the script: a folder whose
    // script isn't <folder>.md then has two .md files and won't build
    const clash = scriptClash(r.build ?? null);
    if (clash) host().toast("warn", "Aligned, but the rebuild couldn't start", clash);
  }
}

export function dismissAlignResult() {
  const ep = get().ep;
  if (!ep) return;
  set((s) => {
    const alignResult = { ...s.alignResult };
    delete alignResult[ep];
    return { alignResult, alignRun: null };
  });
}

// ---------------------------------------------------------------------------
// Phase 9c-B: voice refs
// ---------------------------------------------------------------------------

/** Open "use a line from a take…" for one voice ref. */
export function openVoiceClip(ref: string, shot?: string | null, take?: number | null) {
  set((s) => ({ voiceClip: { ref, shot: shot ?? s.shot ?? null, take: take ?? null, pass: s.pass }, menu: null }));
}

export function updateVoiceClip(patch: Partial<VoiceClipState>) {
  const v = get().voiceClip;
  if (v) set({ voiceClip: { ...v, ...patch } });
}

export function closeVoiceClip() {
  set({ voiceClip: null });
}

/** P5: open the 360 viewer on a location's panorama. */
export function openPano(ref: string, take: number) {
  set({ panoView: { ref, take }, menu: null });
}

export function closePano() {
  set({ panoView: null });
}

// ---------------------------------------------------------------------------
// Phase 9d: a shot's audio from elsewhere
// ---------------------------------------------------------------------------

/** Open "Replace audio…" for one clip, starting from what it plays now (its dub too: saved,
 * that placing becomes the clip's own). */
export function openClipAudio(shot: string, pass: Pass = get().pass) {
  const s = get();
  const cut = s.ep ? s.status[statusKey(s.ep, pass)]?.shots.find((x) => x.shot === shot)?.cut : undefined;
  const draft = audioOf(cut) ?? (cut?.audio_dub ? normalizeAudio(cut.audio, shot) : null);
  set({ clipAudio: { shot, pass, draft, upload: null }, menu: null });
}

export function updateClipAudio(patch: Partial<ClipAudioState>) {
  const c = get().clipAudio;
  if (c) set({ clipAudio: { ...c, ...patch } });
}

/** Change the draft source (null: the clip's own sound). */
export function setClipAudioDraft(draft: CutAudioSource | null) {
  updateClipAudio({ draft });
}

export function closeClipAudio() {
  set({ clipAudio: null });
}

/** The browse dialog, filtered to audio, for this clip's file source. */
export function browseClipAudio(shot: string) {
  set({ browse: { purpose: "clip-audio", files: "audio", shot } });
}

/**
 * A file chosen in the browser becomes the draft's path: it has to be inside
 * the episode (or beside a parent-folder series config), which is what
 * PUT /seriesmith/cut takes.
 */
export function useClipAudioFile(chosen: string): boolean {
  const s = get();
  const c = s.clipAudio;
  if (!s.ep || !c) return false;
  const absolute = /^([a-zA-Z]:|[\\/])/.test(chosen);
  // a path typed relative to the episode is already what cut.json wants
  const rel = absolute ? epRelative(chosen, s.ep) : chosen.replace(/\\/g, "/");
  if (!rel) {
    host().toast(
      "warn",
      "That file is outside the episode",
      `A clip's audio has to live inside ${s.ep} (or beside a parent-folder series config). Copy it into the episode's audio/ folder first, or upload it.`,
    );
    return false;
  }
  setClipAudioDraft({ ...(c.draft?.source === "file" ? c.draft : {}), source: "file", path: rel });
  return true;
}

/** A picture picked for a form's field (a keyframe, a sheet, a plate): kept
 * relative to the episode, as the script and the series config name pictures,
 * for the field that asked to take. */
export function usePictureFile(chosen: string): boolean {
  const s = get();
  const key = s.browse?.key;
  if (!s.ep || !key) return false;
  if (s.browse?.absolute) {
    set({ picturePick: { key, path: chosen } });
    return true;
  }
  const absolute = /^([a-zA-Z]:|[\\/])/.test(chosen);
  const rel = absolute ? epRelative(chosen, s.ep) : chosen.replace(/\\/g, "/");
  if (!rel) {
    if (s.browse?.files === "audio") {
      host().toast("warn", "That file is outside the episode",
        `A sound is named relative to the episode, so it has to live inside ${s.ep} (or in the show's folder beside it). Copy it in first.`);
      return false;
    }
    host().toast("warn", "That picture is outside the episode",
      `A picture is named relative to the episode, so it has to live inside ${s.ep} (or in the show's refs folder beside it). Copy it in first, or import it on the Refs tab.`);
    return false;
  }
  set({ picturePick: { key, path: rel } });
  return true;
}

/**
 * Upload a media file from this computer into the episode and use it as this
 * clip's audio (POST /seriesmith/audio/import; see the contract gap in api.ts).
 */
export async function uploadClipAudio(file: File): Promise<boolean> {
  const ep = get().ep;
  const c = get().clipAudio;
  if (!ep || !c) return false;
  const problem = fileKindProblem(file, "audio")
    || (file.size > UPLOAD_LIMIT ? `${file.name} is ${(file.size / 1024 / 1024).toFixed(0)} MB: the limit is ${UPLOAD_LIMIT / 1024 / 1024} MB.` : "");
  if (problem) {
    updateClipAudio({ upload: { name: file.name, sent: 0, total: file.size, error: problem } });
    return false;
  }
  updateClipAudio({ upload: { name: file.name, sent: 0, total: file.size } });
  try {
    const r = await api().uploadClipAudio({ ep, file, name: file.name }, (sent, total) => {
      const cur = get().clipAudio;
      if (cur?.upload && !cur.upload.error) updateClipAudio({ upload: { ...cur.upload, sent, total: total || cur.upload.total } });
    });
    const path = r?.path;
    if (!path) throw new Error("the server didn't say where the file landed");
    updateClipAudio({ upload: null, draft: { source: "file", path } });
    host().toast("success", `${file.name} is in the episode`, `${path} — it is this clip's audio once you save.`);
    return true;
  } catch (e) {
    const gone = e instanceof ApiError && (e.status === 404 || e.status === 405);
    updateClipAudio({
      upload: {
        name: file.name, sent: 0, total: file.size,
        error: gone
          ? "This ComfyUI has no upload route for clip audio yet (POST /seriesmith/audio/import). Copy the file into the episode and use Browse instead."
          : errText(e),
      },
    });
    return false;
  }
}

/**
 * POST /seriesmith/refs/voice-from-take: `start..end` of a take's sound becomes a
 * voice candidate (no model runs). It is picked when the voice has no live
 * file yet — and that pick can write the series config's `voice_sample`.
 */
export async function voiceFromTake(req: Omit<VoiceFromTakeRequest, "ep">): Promise<boolean> {
  const ep = get().ep;
  if (!ep) return false;
  return withBusy(`voiceclip|${req.ref}`, async () => {
    try {
      const r = await api().refsVoiceFromTake({ ...req, ep });
      // the answer's `picked` is a boolean, not the listing's picked take
      // (TODO(contract): it overwrites the ref's own `picked`), so the
      // listing is refetched rather than patched from it
      const span = `${req.start.toFixed(2)}–${req.end.toFixed(2)} s of ${req.shot} ${tn(req.take)}`;
      host().toast(
        "success",
        `${refLabel(req.ref)}: ${tn(r?.take)} from a take`,
        r?.picked
          ? `${span} is now the live voice sample.${r.series_changed ? " series.json gained the voice_sample line (a copy of the old file is in _history/)." : ""}`
          : `${span} added as a candidate. Pick it to make it live.`,
      );
      selectRefTake(req.ref, null, r?.take ?? null);
      await loadRefs(ep);
      if (r?.picked) scheduleRefresh(0);
      if (r?.series_changed) afterAuthoredWrite(null);
      return true;
    } catch (e) {
      report(`Couldn't cut a voice out of ${req.shot} ${tn(req.take)}`, e);
      return false;
    }
  });
}

// ---------------------------------------------------------------------------
// seriesmith: where renders go, and the Jobs window
// ---------------------------------------------------------------------------

/** Where this session's renders go ("" : each shot's own backend). */
export function setRenderBackend(name: string) {
  set({ renderBackend: name });
}

/** What a render asks of a take that fails its checks, for the rest of the session. */
export function setRenderRetry(retry: { tries: number; fallback: boolean }) {
  set({ renderRetry: retry });
}

/** The backends this host offers (the standalone page reads them; null inside ComfyUI). */
export function setBackends(backends: BackendInfo[] | null) {
  set({ backends });
}

/** A frame of a take, or of a video of your own (`video`), to be made into a
 * character or a place (null closes it). */
export function openFrameUse(f: { shot: string; take: number; pass: string; frame: number | "last" } | { video: string | null } | null) {
  set({ frameUse: f, menu: null });
}

/** Simple or advanced mode (remembered in this browser). */
export function setSimple(on: boolean) {
  set({ simple: on, menu: null });
  try {
    localStorage.setItem(SIMPLE_KEY, on ? "1" : "0");
  } catch {
    /* not remembered: fine */
  }
}

export function openSettings(open = true) {
  set({ settingsOpen: open });
}

/** The Features window: what can be added to this install, and its installer. */
/** `focus`: a Features entry to show (scrolled to, opened, ticked to install). */
export function openFeatures(open = true, focus: string | null = null) {
  set({ featuresOpen: open, featuresFocus: open ? focus : null, menu: null });
}

export function closeFeatures() {
  set({ featuresOpen: false });
}

export function openJobs(open = true) {
  set({ jobsOpen: open });
}

/**
 * seriesmith: a series config and a stack of scripts, made into episode
 * folders under `parent` (in a show folder of their own when `show` is
 * named), each with the series config and its script, named by the script's
 * header. The first one made is opened; none is built yet.
 */
export async function importSeries(parent: string, show: string, files: File[]): Promise<ImportSeriesResult | null> {
  // a picked folder's files carry their path inside it (webkitRelativePath)
  const picked = await Promise.all(files.map(async (f) => ({
    path: (f as File & { webkitRelativePath?: string }).webkitRelativePath || f.name,
    text: await f.text(),
  })));
  const pairing = pairFiles(picked);
  if (pairing.problems.length) {
    host().toast("error", "Nothing imported", pairing.problems.join("\n"));
    return null;
  }
  setBusy("importSeries", true);
  try {
    const res = await api().importSeries({
      parent, show: show.trim() || null, series: pairing.shared?.text ?? null,
      scripts: pairing.scripts.map((s) => ({ name: s.script.path, text: s.script.text,
                                             ...(s.config ? { series: s.config.text } : {}) })),
    });
    const bad = res.episodes.filter((e) => !e.check.ok);
    const lines = [
      ...res.episodes.map((e) => `${e.name}${e.own_config ? " (its own series config)" : ""}`
        + `${e.check.ok ? "" : " — has script errors (open it to see)"}`),
      ...res.skipped.map((s) => `${s.name}: skipped, ${s.why}`),
      ...res.errors.map((e) => `${e.file}: ${e.error}`),
      ...(pairing.notScripts.length ? [`${pairing.notScripts.length} .md file(s) without an episode header left out`] : []),
    ];
    host().toast(res.episodes.length && !res.errors.length ? (bad.length ? "warn" : "success") : "warn",
      `Imported ${res.episodes.length} episode${res.episodes.length === 1 ? "" : "s"} into ${res.show}`,
      lines.join("\n"));
    await loadEpisodes();
    if (res.episodes[0]) await openEpisodeAt(res.episodes[0].ep, res.show);
    return res;
  } catch (e) {
    report("The series wasn't imported", e);
    return null;
  } finally {
    setBusy("importSeries", false);
  }
}
