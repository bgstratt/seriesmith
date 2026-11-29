// docs/SPLITTING.md: a shot split in two at the Play all playhead (or a word), two shots merged,
// each one step of the timeline's undo; the words for the hits lane (the recording's, else each
// take's own as the take checks heard them); the magnet.
// Each edit is the server's (POST /seriesmith/shot/split, /merge): the script, the takes, the
// cut and the mix change together, so they're read back afterwards rather than shown first.

import { errText } from "./api";
import { currentPlaylist, onStatusLoaded, refreshEpisode } from "./actions";
import { cutSettled, pushEdit, setSplitHere, setSplitUndo } from "./cutActions";
import { api, host } from "./host";
import { cutBeats } from "./lib/beats";
import { anchorTime, timeAnchor } from "./lib/mix";
import { baseIn, locate, type PlayItem } from "./lib/playlist";
import { statusKey, store } from "./store";
import type { Anchor, CutWord, Pass } from "./types";

const set = store.set;
const get = store.get;

/** how far (seconds) the magnet reaches from the playhead to a beat, a word or a hit */
export const SNAP_SECONDS = 0.25;

export function toggleMagnet(on?: boolean) {
  set((s) => ({ magnet: on ?? !s.magnet }));
}

/** Whether a drag or a split snaps: the magnet, Alt doing the other. */
export const snaps = (altKey: boolean) => get().magnet !== altKey;

// ---------------------------------------------------------------------------
// the recording's words
// ---------------------------------------------------------------------------

const wordsAsked = new Map<string, string>();

/** What the words are fetched for: the recording and whether it's been heard, each shot's length,
 * its take in the cut and how many it has (a finished take is heard by the take checks). */
function wordsSig(ep: string, pass: Pass): string | null {
  const st = get().status[statusKey(ep, pass)];
  if (!st?.shots.length) return null;
  const tr = st.track;
  return JSON.stringify([tr?.path, tr?.words, tr?.vocals_words,
    st.shots.map((s) => [s.shot, s.seconds, s.cut.take ?? null, s.takes.length])]);
}

/** The recording's words as the cut plays them, fetched when the cut or the recording changed. */
export async function loadWords(ep: string, pass: Pass): Promise<void> {
  const key = statusKey(ep, pass);
  const sig = wordsSig(ep, pass);
  if (sig == null) {
    if (get().words[key]) set((s) => ({ words: { ...s.words, [key]: [] } }));
    return;
  }
  if (wordsAsked.get(key) === sig) return;
  wordsAsked.set(key, sig);
  try {
    const r = await api().words?.(ep, pass);
    if (r) set((s) => ({ words: { ...s.words, [key]: r.words } }));
  } catch (e) {
    wordsAsked.delete(key);
    console.warn("seriesmith: no words", e);
  }
}

onStatusLoaded((ep, pass) => {
  const s = get();
  if (s.ep === ep && s.pass === pass) void loadWords(ep, pass);
});

// ---------------------------------------------------------------------------
// where a split lands
// ---------------------------------------------------------------------------

export interface SnapPoint {
  t: number;
  /** what it is, for the tip: "the downbeat, bar 12", "before “night”", "hit h3" */
  what: string;
}

/** What the magnet can snap a split to, on the cut's clock. */
export function snapPoints(items: PlayItem[] = currentPlaylist()): SnapPoint[] {
  const s = get();
  if (!s.ep) return [];
  const key = statusKey(s.ep, s.pass);
  const st = s.status[key];
  const fps = st?.fps || 24;
  const mix = s.mix[key]?.mix ?? {};
  const out: SnapPoint[] = [];
  for (const b of cutBeats(items, mix, s.mixBeats[key]?.beats, fps, st ? baseIn(st) : 0)) {
    out.push({ t: b.t, what: b.down ? "a downbeat" : "a beat" });
  }
  for (const w of s.words[key] ?? []) {
    const t = anchorTime(items, w.at, fps);
    if (t != null) out.push({ t, what: `before “${w.word}”` });
  }
  for (const h of mix.hits ?? []) {
    const t = anchorTime(items, h.at, fps);
    if (t != null) out.push({ t, what: `the hit ${h.name || h.id}` });
  }
  return out;
}

/** The nearest snap point to `t` inside the clip playing then (not its own edges), or null. */
export function snapSplit(items: PlayItem[], t: number, points: SnapPoint[], reach = SNAP_SECONDS): SnapPoint | null {
  const { index } = locate(items, t);
  const it = items[index];
  if (!it) return null;
  const eps = 1 / 48;
  let best: SnapPoint | null = null;
  for (const p of points) {
    if (p.t <= it.start + eps || p.t >= it.start + it.dur - eps) continue;
    const d = Math.abs(p.t - t);
    // a word wins a tie: between two words is where a line divides cleanly
    if (d <= reach && (!best || d < Math.abs(best.t - t) - 1e-6
        || (Math.abs(d - Math.abs(best.t - t)) < 1e-6 && p.what.startsWith("before")))) best = p;
  }
  return best;
}

// ---------------------------------------------------------------------------
// the edits
// ---------------------------------------------------------------------------

function where(): { ep: string; pass: Pass } | null {
  const s = get();
  return s.ep ? { ep: s.ep, pass: s.pass } : null;
}

async function scriptHash(ep: string): Promise<string> {
  return (await api().sourceHash(ep, "script")).hash;
}

/** Split the clip at the Play all playhead (snapped by the magnet; Alt the other way). */
export async function splitAtPlayhead(altKey = false): Promise<boolean> {
  const s = get();
  if (s.viewer?.kind !== "cut") {
    host().toast("info", "Split splits at the Play all playhead", "Open Play all (or click the ruler) and stop where the shot should change.");
    return false;
  }
  const items = currentPlaylist(s);
  let t = s.cutPlay.pos;
  let how = "";
  if (snaps(altKey)) {
    const p = snapSplit(items, t, snapPoints(items));
    if (p) {
      t = p.t;
      how = `on ${p.what}`;
    }
  }
  const st = s.ep ? s.status[statusKey(s.ep, s.pass)] : undefined;
  const at = timeAnchor(items, t, st?.fps || 24);
  if (!at) return false;
  return splitShotAt(at, how);
}

/** Split right before a word of the recording (the hits lane's menu). */
export function splitBeforeWord(w: CutWord): Promise<boolean> {
  return splitShotAt(w.at, `before “${w.word}”`);
}

export async function splitShotAt(at: Anchor, how = ""): Promise<boolean> {
  const w = where();
  const split = api().splitShot;
  if (!w || !split) return false;
  const st = get().status[statusKey(w.ep, w.pass)];
  const shot = st?.shots.find((x) => x.shot === at.shot);
  if (shot?.cut.locked) {
    host().toast("warn", `${at.shot} is locked`, "A locked clip can't be split. Unlock it from its menu first.");
    return false;
  }
  await cutSettled();
  try {
    const r = await split({ ep: w.ep, pass: w.pass, shot: at.shot, frame: at.frame, base_hash: await scriptHash(w.ep) });
    pushEdit(w.ep, w.pass, { label: `Split ${at.shot}`, order: null, fields: {}, split: { token: r.undo } });
    await refreshEpisode(w.ep, w.pass);
    const cut = r.takes[w.pass];
    const said = [
      how && `Split ${how}.`,
      cut ? `Both keep the picture: ${at.shot} t${String(cut.left).padStart(2, "0")} and ${r.made} t${String(cut.right).padStart(2, "0")} are cut from t${String(cut.from).padStart(2, "0")}.` : "",
      r.lines ? (r.lines_moved ? `${r.lines_moved} of its ${r.lines} line${r.lines === 1 ? "" : "s"} went to ${r.made}.` : "") : "",
      r.note,
      `Give ${r.made} its own action in Edit shot. Ctrl+Z undoes it.`,
    ].filter(Boolean).join(" ");
    host().toast(r.note ? "warn" : "success", `${at.shot} split: ${r.made} after it`, said);
    return true;
  } catch (e) {
    host().toast("error", `Couldn't split ${at.shot}`, errText(e));
    return false;
  }
}

/** Merge a shot with the one after it (asks first when the second has an action of its own). */
export async function mergeWithNext(shotId: string): Promise<boolean> {
  const w = where();
  const merge = api().mergeShot;
  if (!w || !merge) return false;
  const st = get().status[statusKey(w.ep, w.pass)];
  const order = st?.shots.filter((s) => !s.orphan) ?? [];
  const i = order.findIndex((s) => s.shot === shotId);
  const a = order[i];
  const b = order[i + 1];
  if (b?.action && a?.action !== b.action
      && !confirm(`Merge ${b.shot} into ${shotId}? ${shotId}'s action stays, and ${b.shot}'s goes:\n\n“${b.action}”\n\nIts lines move to ${shotId}; its takes stay on disk.`)) return false;
  await cutSettled();
  try {
    const r = await merge({ ep: w.ep, pass: w.pass, shot: shotId, base_hash: await scriptHash(w.ep), ...(b ? { next: b.shot } : {}) });
    pushEdit(w.ep, w.pass, { label: `Merge ${shotId} and ${r.gone}`, order: null, fields: {}, split: { token: r.undo } });
    await refreshEpisode(w.ep, w.pass);
    const joined = r.takes[w.pass];
    host().toast("success", `${r.gone} merged into ${shotId}`,
      (joined ? `It plays as it did: t${String(joined.take).padStart(2, "0")} is the two takes joined. ` : "Its take plays its own length until it's rendered again. ")
      + "Ctrl+Z undoes it.");
    return true;
  } catch (e) {
    host().toast("error", `Couldn't merge ${shotId}`, errText(e));
    return false;
  }
}

setSplitUndo(async (ep, _pass, token, dir, what) => {
  const undo = api().splitUndo;
  if (!undo) return null;
  try {
    const r = await undo({ ep, token, ...(dir === "redo" ? { redo: true } : {}) });
    await refreshEpisode(ep, get().pass);
    return "undo" in r ? r.undo : token;
  } catch (e) {
    host().toast("error", `Couldn't ${what}`, errText(e));
    return null;
  }
});

setSplitHere((altKey) => void splitAtPlayhead(altKey));
