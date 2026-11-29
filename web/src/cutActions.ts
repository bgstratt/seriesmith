// Phase 9b: editing the cut from the timeline (order, trims, locks), undo /
// redo, and play-through (seek from the ruler, J / K / L, the recording).
// Each edit is one PUT /seriesmith/cut of the whole pass's list, shown at once
// (optimistic) and rolled back if the server refuses it.

import { ApiError, errText } from "./api";
import {
  currentPlaylist, openIssue, playAll, refreshEpisode, report, seekCut, select, setCutPlaying, setStatusHook,
} from "./actions";
import { api, host } from "./host";
import { audioOf, audioWhy, normalizeAudio, sameAudio } from "./lib/audioSource";
import { cleanColor, type ShotColor } from "./lib/color";
import {
  JOIN_MAX, applyEntries, clampTrim, clearAudio, clearTrims, entriesOf, fieldsOf, moveTo, nudge, sameEntries, scriptOrder,
  withFields, type JoinKey,
} from "./lib/cutEdit";
import { PeaksCache } from "./lib/peaks";
import { locate, totalDuration } from "./lib/playlist";
import { UndoStack, applyEdit, diffEdit, type CutEdit } from "./lib/undo";
import { statusKey, store, type CutAudio } from "./store";
import type { CutAudioSource, CutEntry, CutWhat, EpisodeStatus, MatchBy, Mix, Pass } from "./types";

const set = store.set;
const get = store.get;

// ---------------------------------------------------------------------------
// undo stacks (one per episode and pass, for the session)
// ---------------------------------------------------------------------------

const stacks = new Map<string, UndoStack>();

export function undoStack(ep: string, pass: Pass): UndoStack {
  const k = statusKey(ep, pass);
  let s = stacks.get(k);
  if (!s) {
    s = new UndoStack();
    stacks.set(k, s);
  }
  return s;
}

function syncUndo(ep: string, pass: Pass) {
  const s = undoStack(ep, pass);
  const k = statusKey(ep, pass);
  set((st) => ({ cutUndo: { ...st.cutUndo, [k]: { undo: s.undoLabel, redo: s.redoLabel } } }));
}

/** An edit made elsewhere (the mix) onto the pass's stack: undone in turn with the cut's. */
export function pushEdit(ep: string, pass: Pass, edit: CutEdit) {
  undoStack(ep, pass).push(edit);
  syncUndo(ep, pass);
}

/** How a mix edit is undone or redone (mixActions sets it): save that mix. */
type MixUndo = (ep: string, pass: Pass, mix: Mix, what: string) => Promise<boolean>;
let mixUndo: MixUndo | null = null;

export function setMixUndo(fn: MixUndo | null) {
  mixUndo = fn;
}

/** How a split or merge is undone or redone (splitActions sets it): the new token, or null. */
type SplitUndo = (ep: string, pass: Pass, token: string, dir: "undo" | "redo", what: string) => Promise<string | null>;
let splitUndo: SplitUndo | null = null;

export function setSplitUndo(fn: SplitUndo | null) {
  splitUndo = fn;
}

/** Ctrl+K: split at the playhead (splitActions sets it; Alt: the magnet the other way). */
let splitHere: ((altKey: boolean) => void) | null = null;

export function setSplitHere(fn: ((altKey: boolean) => void) | null) {
  splitHere = fn;
}

/** For tests: forget every stack. */
export function resetCutHistory() {
  stacks.clear();
  set({ cutUndo: {} });
}

// ---------------------------------------------------------------------------
// saving: one PUT per edit, in order, shown before the server answers
// ---------------------------------------------------------------------------

let chain: Promise<unknown> = Promise.resolve();

/** The latest entries being saved, by statusKey: laid over any status fetched meanwhile. */
const inFlight = new Map<string, { entries: CutEntry[]; n: number }>();
let seq = 0;
setStatusHook((ep, pass, st) => {
  const f = inFlight.get(statusKey(ep, pass));
  return f ? applyEntries(st, f.entries) : st;
});

/** Resolves once every cut save started so far has finished (tests, and before a server-side edit). */
export function cutSettled(): Promise<void> {
  return chain.then(() => undefined, () => undefined);
}

/**
 * Show `entries` as the pass's cut now and PUT them. On an error the status
 * goes back to what it was (and is refetched: the server is the truth).
 */
function save(ep: string, pass: Pass, prev: EpisodeStatus, entries: CutEntry[], what: string): Promise<boolean> {
  const key = statusKey(ep, pass);
  const optimistic = applyEntries(prev, entries);
  set((s) => ({ status: { ...s.status, [key]: optimistic } }));
  const n = ++seq;
  inFlight.set(key, { entries, n });
  const done = () => {
    if (inFlight.get(key)?.n === n) inFlight.delete(key);
  };
  const run = chain.then(async () => {
    try {
      await api().putCut(ep, pass, entries);
      done();
      return true;
    } catch (e) {
      done();
      if (get().status[key] === optimistic) set((s) => ({ status: { ...s.status, [key]: prev } }));
      report(`Couldn't save the cut (${what})`, e);
      void refreshEpisode(ep, pass);
      return false;
    }
  });
  chain = run;
  return run;
}

interface Ctx {
  ep: string;
  pass: Pass;
  st: EpisodeStatus;
}

function ctx(): Ctx | null {
  const s = get();
  if (!s.ep) return null;
  const st = s.status[statusKey(s.ep, s.pass)];
  return st ? { ep: s.ep, pass: s.pass, st } : null;
}

/**
 * One undoable edit: `change` turns the pass's entries into the new ones
 * (null: nothing to do). Returns whether it was saved.
 */
export async function editCut(label: string, change: (entries: CutEntry[], st: EpisodeStatus) => CutEntry[] | null): Promise<boolean> {
  const c = ctx();
  if (!c) return false;
  const before = entriesOf(c.st);
  const after = change(before, c.st);
  if (!after || sameEntries(before, after)) return false;
  const edit = diffEdit(label, before, after);
  const ok = await save(c.ep, c.pass, c.st, after, label.toLowerCase());
  if (ok && edit) {
    undoStack(c.ep, c.pass).push(edit);
    syncUndo(c.ep, c.pass);
  }
  return ok;
}

async function step(dir: "undo" | "redo"): Promise<boolean> {
  const c = ctx();
  if (!c) return false;
  const stack = undoStack(c.ep, c.pass);
  const edit: CutEdit | undefined = dir === "undo" ? stack.takeUndo() : stack.takeRedo();
  if (!edit) {
    host().toast("info", dir === "undo" ? "Nothing to undo" : "Nothing to redo", `Cut edits in this session (${c.pass} pass).`);
    return false;
  }
  syncUndo(c.ep, c.pass);
  let ok: boolean;
  if (edit.split) {
    await cutSettled();
    const token = splitUndo ? await splitUndo(c.ep, c.pass, edit.split.token, dir, `${dir} ${edit.label.toLowerCase()}`) : null;
    ok = token != null;
    if (token) edit.split.token = token;
  } else if (edit.mix) {
    ok = !!mixUndo && (await mixUndo(c.ep, c.pass, dir === "undo" ? edit.mix.before : edit.mix.after, `${dir} ${edit.label.toLowerCase()}`));
  } else {
    const entries = applyEdit(entriesOf(c.st), edit, dir);
    ok = sameEntries(entries, entriesOf(c.st)) || (await save(c.ep, c.pass, c.st, entries, `${dir} ${edit.label.toLowerCase()}`));
  }
  if (!ok) {
    if (dir === "undo") stack.restoreUndo(edit);
    else stack.restoreRedo(edit);
    syncUndo(c.ep, c.pass);
    return false;
  }
  host().toast("info", `${dir === "undo" ? "Undid" : "Redid"}: ${edit.label}`);
  return true;
}

export const undoCut = () => step("undo");
export const redoCut = () => step("redo");

// ---------------------------------------------------------------------------
// the edits
// ---------------------------------------------------------------------------

function isLocked(st: EpisodeStatus, shot: string): boolean {
  return !!st.shots.find((s) => s.shot === shot)?.cut?.locked;
}

function refuseLocked(shot: string, what: string) {
  host().toast("warn", `${shot} is locked`, `A locked clip can't be ${what}. Unlock it from its menu first.`);
}

/** Move a clip to insertion point `gap` (0..n in the current cut order). */
export function moveClip(shot: string, gap: number): Promise<boolean> {
  const c = ctx();
  if (!c) return Promise.resolve(false);
  if (isLocked(c.st, shot)) {
    refuseLocked(shot, "moved");
    return Promise.resolve(false);
  }
  return editCut(`Move ${shot}`, (list) => moveTo(list, shot, gap));
}

/** Alt+← / Alt+→: move a clip one place. */
export function nudgeClip(shot: string, delta: -1 | 1): Promise<boolean> {
  const c = ctx();
  if (!c) return Promise.resolve(false);
  if (isLocked(c.st, shot)) {
    refuseLocked(shot, "moved");
    return Promise.resolve(false);
  }
  return editCut(`Move ${shot} ${delta < 0 ? "left" : "right"}`, (list) => nudge(list, shot, delta));
}

/** Set a clip's colour (exposure, contrast, black, saturation, warmth, tint; {} as shot), applied by assemble. */
export function setColor(shot: string, color: ShotColor, label = `Colour ${shot}`): Promise<boolean> {
  const c = ctx();
  if (!c) return Promise.resolve(false);
  if (isLocked(c.st, shot)) {
    refuseLocked(shot, "recoloured");
    return Promise.resolve(false);
  }
  return editCut(label, (list) => withFields(list, shot, { color: cleanColor(color) }));
}

/** How long a fade or a dissolve is when it's switched on from a menu (frames). */
export const JOIN_DEFAULT = 12;

const JOIN_WORDS: Record<JoinKey, string> = { fade_in: "fade in", fade_out: "fade out", dissolve: "dissolve" };

/** Set a clip's fade in / fade out / dissolve from the clip before (frames; 0 none). */
export function setJoin(shot: string, key: JoinKey, frames: number): Promise<boolean> {
  const c = ctx();
  if (!c) return Promise.resolve(false);
  if (isLocked(c.st, shot)) {
    refuseLocked(shot, "given a fade or a dissolve");
    return Promise.resolve(false);
  }
  const n = Math.max(0, Math.min(JOIN_MAX, Math.round(frames)));
  return editCut(n ? `${JOIN_WORDS[key]} ${shot} ${n}f` : `No ${JOIN_WORDS[key]} on ${shot}`,
    (list) => withFields(list, shot, { [key]: n }));
}

/** Measure the cut's takes made before looks were kept, so the timeline's colour
 * check (the out-of-line badge) covers them. */
export async function checkColour(): Promise<void> {
  const c = ctx();
  if (!c) return;
  try {
    const r = await api().colorMeasure(c.ep, c.pass);
    host().toast("success", "Colour checked",
      r.measured.length
        ? `${r.measured.length} take(s) measured (${r.had} were already). A clip out of line with its sequence has the colour badge.`
        : `Every take in the cut was already measured (${r.had}). A clip out of line with its sequence has the colour badge.`);
    await refreshEpisode(c.ep, c.pass);
  } catch (e) {
    host().toast("error", "Couldn't check the colour", errText(e));
  }
}

/** What each way of matching compares, in the editor's words (types.MatchBy). */
export const MATCH_WAYS: { by: MatchBy; label: string; title: string }[] = [
  { by: "skin", label: "Skin", title: "the people's skin: exposure, warmth, tint and saturation, so faces sit in the same light whatever else is in the frame (best across different framings; a clip with little skin is skipped). Contrast and the black point stay as they are" },
  { by: "frame", label: "Frame", title: "the whole picture: all six sliders. Good between shots of the same setup; across different framings it matches what's in them too (a frame of green dresses pulls a close-up green)" },
  { by: "luma", label: "Luma", title: "the brightness alone: exposure, contrast and the black point. Warmth, tint and saturation stay as they are" },
];

/** Match the colour of the rest of `base`'s sequence (or `shots`) to `base`, compared
 * `by` (skin, the whole frame, the brightness): worked out by the server from their
 * pictures, then set as one cut edit (one undo). */
export async function matchColors(base: string, shots?: string[], by: MatchBy = "frame"): Promise<boolean> {
  const c = ctx();
  if (!c) return false;
  const key = `colormatch|${base}`;
  if (store.get().busy[key]) return false;
  store.set((s) => ({ busy: { ...s.busy, [key]: true, [`${key}|${by}`]: true } }));
  try {
    const r = await api().colorMatch(c.ep, c.pass, base, shots, by);
    const ids = Object.keys(r.colors);
    const skipped = r.skipped.length ? ` Skipped: ${r.skipped.map((x) => `${x.shot} (${x.why})`).join(", ")}.` : "";
    if (!ids.length) {
      host().toast("warn", `Nothing to match to ${base}`, `No clip could be matched.${skipped}`);
      return false;
    }
    const ok = await editCut(`Match ${ids.length} clip(s) to ${base} (${by})`,
      (list) => ids.reduce((l, id) => withFields(l, id, { color: cleanColor(r.colors[id]) }), list));
    if (ok) host().toast("success", `${ids.length} clip(s) matched to ${base} by ${by}`, `${ids.join(", ")}: their sliders are set; Ctrl+Z undoes it.${skipped}`);
    return ok;
  } catch (e) {
    host().toast("error", `Couldn't match to ${base}`, errText(e));
    return false;
  } finally {
    store.set((s) => {
      const busy = { ...s.busy };
      delete busy[key];
      delete busy[`${key}|${by}`];
      return { busy };
    });
  }
}

/** The clip's untrimmed length in the cut's frames (null: unknown), from Play all's list. */
export function clipTotal(shot: string): number | null {
  return currentPlaylist().find((i) => i.shot === shot)?.total ?? null;
}

/** Set a clip's trims (frames of the cut), each clamped so at least one frame stays. */
export function setTrims(shot: string, trimIn: number, trimOut: number, label = `Trim ${shot}`): Promise<boolean> {
  const c = ctx();
  if (!c) return Promise.resolve(false);
  if (isLocked(c.st, shot)) {
    refuseLocked(shot, "trimmed");
    return Promise.resolve(false);
  }
  const total = clipTotal(shot);
  return editCut(label, (list) => {
    const f = fieldsOf(list.find((e) => e.shot === shot));
    let a = Math.max(0, Math.round(trimIn));
    let b = Math.max(0, Math.round(trimOut));
    // the side being changed gives way to the other
    if (a !== f.trim_in) {
      b = clampTrim("out", b, total, 0, 0);
      a = clampTrim("in", a, total, 0, b);
    } else {
      a = clampTrim("in", a, total, 0, 0);
      b = clampTrim("out", b, total, a, 0);
    }
    return withFields(list, shot, { trim_in: a, trim_out: b });
  });
}

// ---------------------------------------------------------------------------
// Phase 9d: a clip's audio from elsewhere
// ---------------------------------------------------------------------------

/**
 * Set (or, with null, clear) a clip's audio source. One more cut edit, so it
 * is optimistic, undoable and part of the history like a trim.
 */
export function setClipAudio(shot: string, audio: CutAudioSource | null, label?: string): Promise<boolean> {
  const c = ctx();
  if (!c) return Promise.resolve(false);
  if (isLocked(c.st, shot)) {
    refuseLocked(shot, "given another audio source");
    return Promise.resolve(false);
  }
  const want = normalizeAudio(audio, shot);
  const text = label ?? (want ? `Audio of ${shot} from ${audioWhy(want, shot)}` : `${shot} back to its own audio`);
  return editCut(text, (list) => withFields(list, shot, { audio: want }));
}

/** The Inspector's and the menu's Clear: back to the clip's own take's sound. */
export function clearClipAudio(shot: string): Promise<boolean> {
  return setClipAudio(shot, null);
}

/** Whether a clip already plays something other than its own sound. */
export function clipAudioOf(shot: string, pass: Pass = get().pass): CutAudioSource | null {
  const s = get();
  if (!s.ep) return null;
  return audioOf(s.status[statusKey(s.ep, pass)]?.shots.find((x) => x.shot === shot)?.cut);
}

/** True when `audio` is what the clip already plays (the window's Save is then idle). */
export function clipAudioUnchanged(shot: string, audio: CutAudioSource | null): boolean {
  return sameAudio(clipAudioOf(shot), audio);
}

export function toggleLock(shot: string, locked?: boolean): Promise<boolean> {
  const c = ctx();
  if (!c) return Promise.resolve(false);
  const on = locked ?? !isLocked(c.st, shot);
  return editCut(on ? `Lock ${shot}` : `Unlock ${shot}`, (list) => withFields(list, shot, { locked: on }));
}

/** Leave a shot out of the cut (it stays in the script, with its takes and
 * place), or put it back. A locked one refuses, as the server does. */
export function toggleOut(shot: string, out?: boolean): Promise<boolean> {
  const c = ctx();
  if (!c) return Promise.resolve(false);
  if (isLocked(c.st, shot)) {
    refuseLocked(shot, "left out or put back");
    return Promise.resolve(false);
  }
  const on = out ?? !c.st.shots.find((s) => s.shot === shot)?.cut?.out;
  return editCut(on ? `Leave ${shot} out` : `Put ${shot} back`, (list) => withFields(list, shot, { out: on }));
}

/** Flag a clip to come back to (re-render it, change its prompt), or clear
 * the flag. A bookmark: nothing played changes, so a locked clip takes one too. */
export function toggleFlag(shot: string, flag?: boolean): Promise<boolean> {
  const c = ctx();
  if (!c) return Promise.resolve(false);
  const on = flag ?? !c.st.shots.find((s) => s.shot === shot)?.cut?.flag;
  return editCut(on ? `Flag ${shot}` : `Unflag ${shot}`, (list) => withFields(list, shot, { flag: on }));
}

/** Whether a clip gets the face pass: its own mark (R), else what the series and
 * its overrides say (faces_default: "every shot"). */
export function facesOn(s: { cut?: { refine_faces?: boolean | null; faces_default?: boolean } } | undefined): boolean {
  return s?.cut?.refine_faces ?? !!s?.cut?.faces_default;
}

/** R: turn a clip's face pass the other way, saved as its own mark (true, or
 * false: kept out even when the series refines every shot); `mark` says which,
 * null clears the mark (back to the series'). Changes nothing played. */
export function toggleRefineFaces(shot: string, mark?: boolean | null): Promise<boolean> {
  const c = ctx();
  if (!c) return Promise.resolve(false);
  const on = mark === undefined ? !facesOn(c.st.shots.find((s) => s.shot === shot)) : mark;
  return editCut(on === null ? `${shot}'s faces as the series says` : on ? `Mark ${shot} for faces` : `Keep ${shot} out of faces`,
                 (list) => withFields(list, shot, { refine_faces: on }));
}

/** The flagged clips, in cut order (orphans and clips left out included: a flag is a reminder). */
export function flaggedShots(st: EpisodeStatus | undefined): string[] {
  return (st?.shots ?? []).filter((s) => s.cut?.flag).map((s) => s.shot);
}

/** The clips marked for the face pass (R, true), in cut order (left out ones too: the mark is a reminder). */
export function faceMarkedShots(st: EpisodeStatus | undefined): string[] {
  return (st?.shots ?? []).filter((s) => s.cut?.refine_faces === true).map((s) => s.shot);
}

/** The clips that get the face pass (marked, or by the series' "every shot" and not kept out), in cut order. */
export function faceShots(st: EpisodeStatus | undefined): string[] {
  return (st?.shots ?? []).filter((s) => facesOn(s)).map((s) => s.shot);
}

type Marks = (st: EpisodeStatus | undefined) => string[];

/**
 * Shift+M / the timeline's flag count: the next flagged clip after the one
 * in hand (under the Play all playhead, else the selected one), wrapping
 * round; `dir` -1 goes back. With Play all open it seeks there (only clips it
 * plays); otherwise the clip is selected. False when nothing is flagged.
 */
export function gotoFlagged(dir: 1 | -1 = 1): boolean {
  return gotoMarked(flaggedShots, dir);
}

/** Shift+R: the next clip marked for the face pass, as gotoFlagged goes to the next flag. */
export function gotoFaceMarked(dir: 1 | -1 = 1): boolean {
  return gotoMarked(faceMarkedShots, dir);
}

function gotoMarked(marked: Marks, dir: 1 | -1): boolean {
  const c = ctx();
  if (!c) return false;
  const s = get();
  if (s.viewer?.kind === "cut") {
    const items = currentPlaylist(s);
    const flagged = new Set(marked(c.st));
    const hits = items.filter((it) => flagged.has(it.shot));
    if (!hits.length) return false;
    const { index } = locate(items, s.cutPlay.pos);
    const next = dir > 0
      ? hits.find((it) => it.index > index) ?? hits[0]
      : [...hits].reverse().find((it) => it.index < index) ?? hits[hits.length - 1];
    seekCut(next.start);
    return true;
  }
  const order = c.st.shots.map((x) => x.shot);
  const hits = marked(c.st);
  if (!hits.length) return false;
  const at = s.shot ? order.indexOf(s.shot) : -1;
  const pos = (sh: string) => order.indexOf(sh);
  const next = dir > 0
    ? hits.find((sh) => pos(sh) > at) ?? hits[0]
    : [...hits].reverse().find((sh) => at < 0 || pos(sh) < at) ?? hits[hits.length - 1];
  select(next);
  return true;
}

/**
 * I / O: trim the clip under the Play all playhead so it starts (I) or ends
 * (O) at the frame on screen. The playhead stays on that frame.
 */
export async function trimAtPlayhead(side: "in" | "out"): Promise<boolean> {
  const s = get();
  const c = ctx();
  if (!c) return false;
  if (s.viewer?.kind !== "cut") {
    host().toast("info", `${side === "in" ? "I" : "O"} trims at the Play all playhead`, "Open Play all (or click the ruler) and stop on the frame first.");
    return false;
  }
  const items = currentPlaylist(s);
  const { index, offset } = locate(items, s.cutPlay.pos);
  const it = items[index];
  if (!it) return false;
  const fps = c.st.fps || 24;
  const frames = Math.round(offset * fps);
  const left = Math.round(it.dur * fps) - frames;
  if (side === "in") {
    if (frames <= 0) return false;
    const ok = await setTrims(it.shot, it.trimIn + frames, it.trimOut, `Trim ${it.shot} in (I)`);
    if (ok) seekCut(currentPlaylist().find((x) => x.shot === it.shot)?.start ?? it.start);
    return ok;
  }
  if (left <= 0) return false;
  return setTrims(it.shot, it.trimIn, it.trimOut + left, `Trim ${it.shot} out (O)`);
}

/**
 * Menu: back to script order and/or no trims (POST /seriesmith/cut/reset), or
 * the other pass's order and/or trims (POST /seriesmith/cut/copy). Undoable like
 * any edit: the change is read back from the refreshed status.
 */
async function serverEdit(label: string, run: (c: Ctx) => Promise<unknown>, fallback: ((list: CutEntry[], st: EpisodeStatus) => CutEntry[] | null) | null): Promise<boolean> {
  const c = ctx();
  if (!c) return false;
  await cutSettled();
  const before = entriesOf(get().status[statusKey(c.ep, c.pass)] ?? c.st);
  try {
    await run(c);
  } catch (e) {
    // an older server without the route: do it here when we can
    if (fallback && e instanceof ApiError && (e.status === 404 || e.status === 405)) return editCut(label, fallback);
    report(`Couldn't ${label.toLowerCase()}`, e);
    return false;
  }
  const st = await refreshEpisode(c.ep, c.pass);
  if (!st) return true;
  const edit = diffEdit(label, before, entriesOf(st));
  if (edit) {
    undoStack(c.ep, c.pass).push(edit);
    syncUndo(c.ep, c.pass);
    host().toast("success", label);
  } else {
    host().toast("info", `${label}: nothing to change`);
  }
  return true;
}

const RESET_LABEL: Record<CutWhat, string> = {
  order: "Reset order",
  trims: "Clear trims",
  audio: "Clear audio sources",
  all: "Reset order, trims and audio",
};

export function resetCut(what: CutWhat): Promise<boolean> {
  return serverEdit(RESET_LABEL[what] ?? "Reset the cut", (c) => api().cutReset(c.ep, c.pass, what), (list, st) => {
    let out = list;
    if (what === "order" || what === "all") {
      const order = scriptOrder(st);
      if (!order) return null;
      const orphans = list.filter((e) => !order.includes(e.shot));
      out = [...order.map((s) => out.find((e) => e.shot === s)!).filter(Boolean), ...orphans];
    }
    if (what === "trims" || what === "all") out = clearTrims(out);
    if (what === "audio" || what === "all") out = clearAudio(out);
    return out;
  });
}

const COPY_LABEL: Record<CutWhat, string> = {
  order: "order",
  trims: "trims",
  audio: "audio sources",
  all: "order, trims and audio",
};

export function copyCut(what: CutWhat): Promise<boolean> {
  const c = ctx();
  if (!c) return Promise.resolve(false);
  const from: Pass = c.pass === "proxy" ? "final" : "proxy";
  const label = `Copy ${COPY_LABEL[what] ?? what} from ${from}`;
  return serverEdit(label, (x) => api().cutCopy(x.ep, from, x.pass, what), null);
}

// ---------------------------------------------------------------------------
// play-through
// ---------------------------------------------------------------------------

/** Seek the cut to `t`; with no Play all open, open it paused there. */
export function seekCutAt(t: number) {
  const s = get();
  if (!s.ep) return;
  const items = currentPlaylist(s);
  if (!items.length) return;
  const c = Math.min(Math.max(0, t), totalDuration(items));
  if (s.viewer?.kind === "cut") {
    seekCut(c);
    return;
  }
  const { index } = locate(items, c);
  set({
    viewer: { kind: "cut", shot: items[index]?.shot ?? items[0].shot, pass: s.pass, a: null, b: null, mode: "single", target: "a" },
    menu: null,
    cutPlay: { playing: false, pos: c, seek: { t: c, n: (s.cutPlay.seek?.n ?? 0) + 1 }, rate: 1 },
  });
}

const SPEEDS = [1, 2, 4];

/** J / K / L: shuttle backwards, stop, forwards; pressing J or L again goes faster. */
/**
 * `n` while Play all is open: note the clip on screen, not the one last
 * clicked. Play stops (so the note is typed over the frame in question), the
 * clip is selected, and the note starts with where in the take it is. False
 * when Play all isn't open (the caller notes the selected clip instead).
 */
export function noteAtPlayhead(): boolean {
  const s = get();
  if (s.viewer?.kind !== "cut") return false;
  const items = currentPlaylist(s);
  const { index, offset } = locate(items, s.cutPlay.pos);
  const it = items[index];
  if (!it) return false;
  setCutPlaying(false);
  select(it.shot, it.take);
  openIssue(it.shot, s.pass, it.take, `at ${(it.inT + offset).toFixed(1)} s: `);
  return true;
}

/**
 * `m` while Play all is open: flag (or unflag) the clip on screen. Play keeps
 * going, so a run through the cut can flag as it goes; a toast says which
 * clip, since the timeline may be under the window. False when Play all isn't
 * open (the caller flags the selected clip instead).
 */
export function flagAtPlayhead(): boolean {
  const it = clipAtPlayhead();
  if (!it) return false;
  const on = !ctx()?.st.shots.find((x) => x.shot === it.shot)?.cut?.flag;
  void toggleFlag(it.shot, on).then((ok) => {
    if (ok) host().toast("info", on ? `Flagged ${it.shot}` : `Unflagged ${it.shot}`, on ? "Shift+M jumps to the next flagged clip." : undefined);
  });
  return true;
}

/** `r` while Play all is open: mark (or unmark) the clip on screen for the face pass, as `m` flags it. */
export function faceMarkAtPlayhead(): boolean {
  const it = clipAtPlayhead();
  if (!it) return false;
  const on = !facesOn(ctx()?.st.shots.find((x) => x.shot === it.shot));
  void toggleRefineFaces(it.shot, on).then((ok) => {
    if (ok) host().toast("info", on ? `Marked ${it.shot} for faces` : `Kept ${it.shot} out of faces`,
                         on ? "Refine faces on marked clips (the cut menu) once they're upscaled; Shift+R jumps to the next." : undefined);
  });
  return true;
}

/** The clip under the Play all playhead, or null when Play all isn't open. */
function clipAtPlayhead() {
  const s = get();
  if (s.viewer?.kind !== "cut") return null;
  const items = currentPlaylist(s);
  return items[locate(items, s.cutPlay.pos).index] ?? null;
}

export function shuttle(key: "j" | "k" | "l") {
  const s = get();
  const open = s.viewer?.kind === "cut";
  const rate = s.cutPlay.rate ?? 1;
  if (key === "k") {
    if (open) set({ cutPlay: { ...s.cutPlay, playing: false, rate: 1 } });
    return;
  }
  const dir = key === "l" ? 1 : -1;
  const playing = open && s.cutPlay.playing;
  let next = dir;
  if (playing && Math.sign(rate) === dir) {
    const i = SPEEDS.indexOf(Math.abs(rate));
    next = dir * SPEEDS[Math.min(SPEEDS.length - 1, (i < 0 ? 0 : i) + 1)];
  }
  if (!open) {
    if (dir > 0) {
      playAll();
      return;
    }
    seekCutAt(s.cutPlay.pos);
  }
  const now = get();
  set({ cutPlay: { ...now.cutPlay, playing: true, rate: next } });
}

export function setCutAudio(cutAudio: CutAudio) {
  set({ cutAudio });
}

// ---------------------------------------------------------------------------
// keys (the timeline and the Play all window share them)
// ---------------------------------------------------------------------------

export interface KeyLike {
  key: string;
  ctrlKey: boolean;
  metaKey: boolean;
  shiftKey: boolean;
  altKey: boolean;
  target: EventTarget | null;
  repeat?: boolean;
}

/** Keys in a text field, a CodeMirror editor or anything editable belong to it. */
export function isTyping(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null;
  if (!el || typeof el !== "object") return false;
  const tag = el.tagName;
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return true;
  if (el.isContentEditable) return true;
  return typeof el.closest === "function" && !!el.closest(".cm-editor, [contenteditable='true']");
}

/**
 * The cut's shortcuts. Returns true when the key was one (the caller then
 * stops it, so ComfyUI's own Ctrl+Z / space don't also fire).
 */
export function cutKey(e: KeyLike): boolean {
  if (isTyping(e.target)) return false;
  const k = e.key.length === 1 ? e.key.toLowerCase() : e.key;
  const mod = e.ctrlKey || e.metaKey;
  if (mod && !e.altKey && (k === "z" || k === "y")) {
    if (k === "y" || e.shiftKey) void redoCut();
    else void undoCut();
    return true;
  }
  if (mod && !e.shiftKey && k === "k") {
    if (!e.repeat) splitHere?.(e.altKey);
    return true;
  }
  if (e.altKey && !mod && (k === "ArrowLeft" || k === "ArrowRight")) {
    const shot = get().shot;
    if (shot) void nudgeClip(shot, k === "ArrowLeft" ? -1 : 1);
    return true;
  }
  if (mod || e.altKey) return false;
  if (k === " ") {
    const s = get();
    if (s.viewer?.kind === "cut") set({ cutPlay: { ...s.cutPlay, rate: 1 } });
    setCutPlaying(!(s.viewer?.kind === "cut" && s.cutPlay.playing));
    return true;
  }
  if (k === "j" || k === "k" || k === "l") {
    shuttle(k);
    return true;
  }
  if (k === "i" || k === "o") {
    if (!e.repeat) void trimAtPlayhead(k === "i" ? "in" : "out");
    return true;
  }
  // `m` flags the clip to come back to (a marker, as in every NLE); Shift+M
  // goes to the next flagged one
  if (k === "m") {
    if (e.repeat) return true;
    if (e.shiftKey) {
      if (!gotoFlagged(1)) host().toast("info", "No flagged clips", "M flags the clip on screen (or the selected one).");
      return true;
    }
    if (flagAtPlayhead()) return true;
    const shot = get().shot;
    if (shot) void toggleFlag(shot);
    return !!shot;
  }
  // `r` marks the clip for the face pass once it's upscaled (Refine faces on
  // marked clips); Shift+R goes to the next marked one. As `m` flags.
  if (k === "r") {
    if (e.repeat) return true;
    if (e.shiftKey) {
      if (!gotoFaceMarked(1)) host().toast("info", "No clips marked for faces", "R marks the clip on screen (or the selected one).");
      return true;
    }
    if (faceMarkAtPlayhead()) return true;
    const shot = get().shot;
    if (shot) void toggleRefineFaces(shot);
    return !!shot;
  }
  // P10: `n` notes what is wrong with the selected clip. Not `i` — that is
  // trim-in at the playhead, which every NLE binds the same way.
  if (k === "n") {
    if (e.repeat) return true;
    if (noteAtPlayhead()) return true;
    const shot = get().shot;
    if (shot) openIssue(shot);
    return !!shot;
  }
  return false;
}

// ---------------------------------------------------------------------------
// waveforms
// ---------------------------------------------------------------------------

export const peaksCache = new PeaksCache((q) => api().peaks(q.ep, q.path, q.bins, q.start, q.end));

/** A pick can't change a locked clip's take: the UI says so before asking. */
export function lockedPickRefusal(shot: string, pass: Pass = get().pass): string | null {
  const s = get();
  if (!s.ep) return null;
  const sh = s.status[statusKey(s.ep, pass)]?.shots.find((x) => x.shot === shot);
  return sh?.cut?.locked ? `${shot} is locked in the ${pass} cut: unlock it (its menu) to change its take` : null;
}

// ---------------------------------------------------------------------------
// the cold open (docs/TITLES_GUIDE.md): the shots before the opening titles
// ---------------------------------------------------------------------------

/** GET /seriesmith/cold-open for the pass open, into the store (the timeline's marker, the menu). */
export async function loadColdOpen(ep = get().ep, pass = get().pass): Promise<void> {
  const fetch = api().getColdOpen;
  if (!ep || !fetch) return;
  try {
    const r = await fetch(ep, pass);
    const key = statusKey(ep, pass);
    if (JSON.stringify(get().coldOpen[key]) !== JSON.stringify(r)) set((s) => ({ coldOpen: { ...s.coldOpen, [key]: r } }));
  } catch {
    // a server without it: no marker
  }
}

/** The cold open as the cut has it: every shot from the cut's first to `end` (null: none), written into
 * the script (`cold_open:`, its old text kept in _history/) and rebuilt. */
export async function setColdOpenEnd(end: string | null): Promise<void> {
  const { ep, pass } = get();
  const put = api().putColdOpen;
  if (!ep || !put) return;
  try {
    const r = await put(ep, pass, end);
    set((s) => ({ coldOpen: { ...s.coldOpen, [statusKey(ep, pass)]: r } }));
    if (r.changed) await refreshEpisode(ep, pass);
    if (r.error) host().toast("warn", "Cold open", r.error);
    else if (r.crossing?.length) host().toast("warn", "Cold open: music across its end",
      `${r.crossing.map((c) => c.label).join(", ")} play${r.crossing.length === 1 ? "s" : ""} across where the intro goes in, and a master cuts ${r.crossing.length === 1 ? "it" : "them"} there.`);
    else if (!r.changed) host().toast("info", "Cold open", end ? `Already ends on ${end}.` : "There's no cold open.");
    else host().toast("success", "Cold open", end
      ? `${r.shots.length} shot${r.shots.length === 1 ? "" : "s"} before the opening titles, through ${end}. The script is saved (the old one kept in _history).`
      : "No cold open: a master opens on the titles. The script is saved (the old one kept in _history).");
  } catch (e) {
    host().toast("error", "Couldn't set the cold open", errText(e));
  }
}
