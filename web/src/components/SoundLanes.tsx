// The episode's mix under the timeline's clips (docs/SOUND.md): a hits lane,
// then dialogue, effects, ambience and music, inside the scrolling track so
// they scroll with the clips. Each lane's head sticks to the left (its fader,
// mute, solo); its items are blocks placed from their anchors, measured
// against the clips' boxes (lib/mix: the timeline isn't one time axis), with
// their file's waveform and their gain line (the volume points, dB at anchors:
// drag a point, double-click the line for one, right-click one to delete it).
// Drag a block to move it, an edge to trim it, Esc cancels; right-click for its
// gain, fades, loop, label. A sound file dropped
// on a lane is imported and laid where it fell. Every edit is one PUT of the
// pass's mix (mixActions), undone with the cut's Ctrl+Z. A music cue's block
// opens the cue window on a double-click; right-click the music or hits lane
// for a new cue there (cueActions). The Ambience lane also shows the places'
// ambience beds the server lays from the cut (GET /seriesmith/mix `beds`):
// read-only blocks, each with a menu for its level, mute and its ref. The
// Effects lane shows each shot's picked effects at its clip (`fx`): blocks that
// stay where the clip is (the shot, the model, a stale mark); drag an edge to
// trim it (the trimmed end hatched and silent, the block not moving), its gain
// line takes volume points as an item's does; its menu sets the level, the
// trims and fades (and resets them), mute, keeps a stale one, plays and picks
// its takes (fetched when the menu opens), and makes them again. The lanes are the mix's tracks (docs/SOUND.md phase 6): the four
// by default, and any of its own; each lane head's menu (⋮, or right-click the head)
// renames it, adds a track, moves it up or down, and deletes it (its items moved to
// another track or deleted with it, asked there). An item moves to another lane by
// dragging it up or down, or from its menu. An item's or a shot's effects' fades
// have handles at the block's top corners, white squares as the picture clips'
// fade handles are white circles (the volume points are pink dots): drag one in
// to set the fade, Esc cancels. Duck regions (mix.py's `regions`: score forward,
// or a dip of their own) are tinted spans across the lanes with a tab on the hits
// lane: right-click a lane for one over the shot (or the shots selected), or
// Shift+drag on the hits lane; drag a tab's edge to move that edge, right-click
// or double-click the tab for its mode and Delete.

import {
  Fragment, memo, useCallback, useEffect, useLayoutEffect, useRef, useState,
  type DragEvent, type MouseEvent as RMouseEvent, type PointerEvent as RPointerEvent, type RefObject, createContext, useContext
} from "react";
import { createPortal } from "react-dom";
import { errText } from "../api";
import { seekCutAt } from "../cutActions";
import { framesLabel } from "../lib/cutEdit";
import { fmtClock } from "../lib/format";
import { dragHasFiles } from "../lib/lookback";
import {
  GAIN_MAX, GAIN_MIN, HIT_KINDS, KINDS, MAX_TRACKS, bedSettings, bedSpan, canDeleteTrack, firstOf, fxAnchor, fxHeard, fxKept, fxSettings, fxSpan, trimFx, HIT_KIND_TITLE, TRACK_LABEL, anchorTime, clampDb, dbY, defaultGain, fileName,
  itemSpan, itemToTrack, itemsOn, kindOf, labelOf, layout, moveItem, movePoint, patchHit, pointsDb, snapDb, timeX, timedPoints, trackList, trackState, trimItem, xAnchor, xTime,
  voiceBadge, voicePlays, voicesOnly, type ClipBox, type Lay, type TrackDef,
  DEEPER_DIP_DB, FADE_MAX, FORWARD_DIALOGUE_DB, REGION_DIP_MIN, addRegion, moveRegionEdge, patchItem, regionLabel, regionMode, regionShort, setFx, shotsSpan, regionAt,
  type RegionMode,
} from "../lib/mix";
import { binsFor } from "../lib/peaks";
import { baseIn, clipTake, type PlayItem } from "../lib/playlist";
import { cutBeats, type Beat } from "../lib/beats";
import {
  addMixHit, addMixPoint, addMixTrack, clearMixPoints, currentMix, deleteMixHit, deleteMixItem, deleteMixPoint, deleteMixTrack, dropOnLane, layTakeSound, moveItemToTrack, moveMixHit, moveMixItem, moveMixTrack, renameMixTrack,
  makeBed, makeEffects, moveMixPoint, resetMixFx, trimMixFx, openBedRef, openSoundAdd, pickMixFx, pickSoundFile, setMixBed, setMixFx, setMixHit, setMixItem, setTrackMix, trimMixItem,
  loadMix, makeVoiceStems, setLevelLinesMix, setShotVoicesMix, setVoicesOnlyMix,
  setMixItemMute,
  addMixRegion, deleteMixRegion, moveMixRegionEdge, setMixRegion,
} from "../mixActions";
import { onFxEvent } from "../actions";
import { tn } from "../lib/format";
import { useTargets } from "./Targets";
import { api, host } from "../host";
import { generateDubTracks, openSound } from "../actions";
import { dubTrackBlock } from "../lib/readiness";
import { loadCues, newCue, openCue } from "../cueActions";
import { cueTitle } from "../lib/cue";
import { statusKey, store, useApp } from "../store";
import { openSpotting } from "../spotActions";
import { splitBeforeWord } from "../splitActions";
import type { Anchor, CutWord, DubSources, CueKind, EpisodeStatus, FxShot, FxTake, HitKind, Mix, MixBed, MixFx, MixHit, MixItem, MixPoint, MixRegion, MixTrack, MixVoices, TrackKind } from "../types";
import { trackPointer } from "./hooks";
import { PeaksCanvas, WaveLane, usePeaks, useSeen } from "./Waveform";

/** the hits lane */
export const HITS_H = 16;
/** each track's lane: as it comes, and how short and tall the timeline's splitter makes it */
export const LANE_DEFAULT = 22;
export const LANE_MIN = 18;
export const LANE_MAX = 72;
/** the lanes' heads (sticky, on the left) */
export const HEAD_W = 184;
/** all of it, gaps included, for a mix of `tracks` tracks (four by default) at a lane's height */
export const lanesH = (tracks = 4, lane = LANE_DEFAULT) => HITS_H + tracks * (lane + 1) + 1;
/** A lane's height, set by the timeline (its splitter trades it against the clips'). A
 * block's inside, where its waveform and gain line are drawn, is 6 px less. */
export const LaneHeight = createContext(LANE_DEFAULT);
const useLaneH = () => useContext(LaneHeight);
/** px from a volume point that pick it up; from the gain line that a double-click adds one */
const POINT_HIT = 5;
const LINE_HIT = 4;
/** dB per px of a point dragged up or down (the block is too short to put it where the pointer is) */
const DB_PER_PX = 0.5;
/** a fade handle: its square's side (px), and where a corner's sits from the block's edge (clear of the trim handle) */
const FADE_SQ = 6;
const FADE_CORNER = 11;
/** a block narrower than this (px) has no fade handles: its menu's numbers */
const FADE_MIN_W = 28;

const EMPTY: number[] = [];

/** A sound file, by its type or its name (the server checks it too). */
export function isSoundFile(f: { name: string; type?: string }): boolean {
  return (f.type ?? "").startsWith("audio/") || /\.(wav|mp3|flac|ogg|oga|m4a|aac|opus|aiff?|caf|mp4|mov|webm)$/i.test(f.name);
}

/** What is being dragged, and the mix it would make (drawn instead of the stored one). */
interface Drag {
  what: "move" | "in" | "out" | "hit" | "point" | "fxin" | "fxout" | "fxpoint"
    | "fadein" | "fadeout" | "fxfadein" | "fxfadeout" | "regfrom" | "regto" | "regnew";
  id: string;
  at: Anchor;
  mix: Mix;
  /** a block dragged onto another lane: that track */
  track?: MixTrack;
  px: number;
  py: number;
  /** a volume point's level */
  db?: number;
  /** a fade's frames now, and before the drag */
  frames?: number;
  was?: number;
}

/** What a fade handle hands the lanes: whose fade (an item's id, or a shot's effects), which end,
 * its frames now, frames per px of drag, and its most. */
export interface FadeGrab {
  of: { item: string } | { fx: string };
  side: "in" | "out";
  frames: number;
  per: number;
  max: number;
}

/** The item or hit menu, at the pointer. */
type Pop = { kind: "item" | "hit"; id: string; x: number; y: number };
/** A bed's menu, at the pointer. */
type BedPop = { bed: MixBed; x: number; y: number };
/** A shot's effects menu, at the pointer. */
type FxPop = { fx: MixFx; x: number; y: number };
/** A duck region's menu (`i`: its index in the mix's regions), at the pointer. */
type RegionPop = { i: number; x: number; y: number };
/** A word's right-click: the word, and where. */
type WordPop = { w: CutWord; x: number; y: number };

/** The lane menu (a new cue), at the pointer: `at` where it was asked. */
/** A lane's right-click: where, the lane (null: the hits lane) and the anchor under it. */
type LaneMenu = { x: number; y: number; track: MixTrack | null; at: Anchor | null };
/** A lane head's menu (the track itself: rename, add, move, delete), at the pointer. */
type TrackPop = { track: TrackDef; x: number; y: number };
/** "Add a take's sound here": the lane and the place right-clicked, the menu's corner */
type TakePop = { track: MixTrack; at: Anchor; x: number; y: number };

const NO_CUES: [string, string][] = [];

export const SoundLanes = memo(function SoundLanes({ ep, st, other, items, innerRef, fps, zoom, measureKey }: {
  ep: string; st: EpisodeStatus; other: EpisodeStatus | undefined; items: PlayItem[];
  innerRef: RefObject<HTMLDivElement>; fps: number; zoom: number;
  /** changes whenever the clips may have moved (zoom, the cut, a trim preview) */
  measureKey: unknown;
}) {
  const LANE_H = useLaneH();
  const res = useApp((s) => currentMix(s));
  const err = useApp((s) => s.mixError[statusKey(ep, s.pass)]);
  // the music's beats (GET /seriesmith/mix/beats, fetched when its files change): faint ticks on the Music lane
  const mixBeats = useApp((s) => s.mixBeats[statusKey(ep, s.pass)]?.beats);
  const [boxes, setBoxes] = useState<ClipBox[]>([]);
  const [drag, setDrag] = useState<Drag | null>(null);
  const [pop, setPop] = useState<Pop | null>(null);
  const [over, setOver] = useState<MixTrack | null>(null);
  const [laneMenu, setLaneMenu] = useState<LaneMenu | null>(null);
  const [bedPop, setBedPop] = useState<BedPop | null>(null);
  const [fxPop, setFxPop] = useState<FxPop | null>(null);
  const [trackPop, setTrackPop] = useState<TrackPop | null>(null);
  const [takePop, setTakePop] = useState<TakePop | null>(null);
  const [regionPop, setRegionPop] = useState<RegionPop | null>(null);
  const [wordPop, setWordPop] = useState<WordPop | null>(null);
  // the words heard (GET /seriesmith/words: the recording's, else each take's own): grey ticks along the hits lane, to cut by
  const words = useApp((s) => s.words[statusKey(ep, s.pass)]);
  const suppress = useRef(false);
  // the episode's cues: which music blocks open the cue window (fetched again with the mix)
  const cueIds = useApp((s) => s.cues[ep]?.map((c) => `${c.spec.id}:${c.spec.kind ?? "score"}`).join(" ") ?? "");
  const cueKinds = new Map(cueIds ? cueIds.split(" ").map((x) => x.split(":") as [string, string]) : NO_CUES);
  useEffect(() => {
    void loadCues(ep);
  }, [ep, res?.mix]);

  // the clips' boxes, in the track's coordinates
  const measure = useCallback(() => {
    const inner = innerRef.current;
    if (!inner) return;
    const ir = inner.getBoundingClientRect();
    const next = [...inner.querySelectorAll<HTMLElement>("[data-shot]")].map((el) => {
      const r = el.getBoundingClientRect();
      return { shot: el.dataset.shot ?? "", left: r.left - ir.left, width: r.width };
    });
    setBoxes((b) => (JSON.stringify(b) === JSON.stringify(next) ? b : next));
  }, [innerRef]);
  useLayoutEffect(measure, [measure, measureKey, items, st]);
  useEffect(() => {
    const inner = innerRef.current;
    if (!inner || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => measure());
    ro.observe(inner);
    return () => ro.disconnect();
  }, [innerRef, measure]);

  const lay = layout(boxes, items);
  const mix = drag?.mix ?? res?.mix ?? {};
  const xOf = (clientX: number) => clientX - (innerRef.current?.getBoundingClientRect().left ?? 0);
  const endDrag = () => {
    suppress.current = true;
    setTimeout(() => (suppress.current = false), 0);
  };
  const focusSurface = () => (innerRef.current?.closest(".h3-timeline") as HTMLElement | null)?.focus({ preventScroll: true });

  // ---- items: move, trim ----
  const onItemDown = (e: RPointerEvent<HTMLElement>, it: MixItem, what: "move" | "in" | "out", fileSecs: number | null) => {
    if (e.button !== 0 || !res) return;
    e.stopPropagation();
    e.preventDefault();
    focusSurface();
    const base = res.mix;
    const span = itemSpan(items, it, fps, fileSecs);
    if (!span) return;
    const x0 = e.clientX;
    const from = what === "out" ? timeX(lay, span.end ?? span.start) : timeX(lay, span.start);
    let at: Anchor | null = null;
    let moved = false;
    // dragged up or down onto another lane: the track under the pointer
    let onto: MixTrack | undefined;
    const y0 = e.clientY;
    trackPointer((ev) => {
      if (!moved && Math.abs(ev.clientX - x0) < 3 && Math.abs(ev.clientY - y0) < 6) return;
      moved = true;
      at = xAnchor(lay, from + ev.clientX - x0, fps);
      if (!at) return;
      if (what === "move") {
        const lane = (document.elementsFromPoint?.(ev.clientX, ev.clientY) ?? [])
          .map((el) => (el as HTMLElement).dataset?.track).find((x) => !!x);
        onto = lane && lane !== it.track ? lane : undefined;
      }
      let next = what === "move" ? moveItem(base, it.id, at, items, fps) ?? base : trimItem(base, it.id, what, at, items, fps, fileSecs) ?? base;
      if (onto) next = itemToTrack(next, it.id, onto) ?? next;
      setDrag({ what, id: it.id, at, mix: next, px: ev.clientX, py: ev.clientY, track: onto });
    }, (cancelled) => {
      setDrag(null);
      if (!moved) return;
      endDrag();
      if (cancelled || !at) return;
      if (what === "move") void moveMixItem(it.id, at, onto);
      else void trimMixItem(it.id, what, at, fileSecs);
    });
  };

  // ---- hits: move ----
  const onHitDown = (e: RPointerEvent<HTMLElement>, h: MixHit) => {
    if (e.button !== 0 || !res) return;
    e.stopPropagation();
    e.preventDefault();
    focusSurface();
    const base = res.mix;
    const t = anchorTime(items, h.at, fps);
    if (t == null) return;
    const from = timeX(lay, t);
    const x0 = e.clientX;
    let at: Anchor | null = null;
    trackPointer((ev) => {
      if (!at && Math.abs(ev.clientX - x0) < 3) return;
      at = xAnchor(lay, from + ev.clientX - x0, fps);
      if (at) setDrag({ what: "hit", id: h.id, at, mix: patchHit(base, h.id, { at }) ?? base, px: ev.clientX, py: ev.clientY });
    }, (cancelled) => {
      setDrag(null);
      if (!at) return;
      endDrag();
      if (!cancelled) void moveMixHit(h.id, at);
    });
  };

  // ---- volume points: dragged up and down (dB) and along (re-anchored), added, deleted ----
  const onPointDown = (e: RPointerEvent<Element>, it: MixItem, i: number, fileSecs: number | null) => {
    if (e.button !== 0 || !res) return;
    e.stopPropagation();
    e.preventDefault();
    focusSurface();
    const base = res.mix;
    const p = it.points?.[i];
    const t = p ? anchorTime(items, p.at, fps) : null;
    const span = itemSpan(items, it, fps, fileSecs);
    if (!p || t == null || !span) return;
    const x0 = e.clientX;
    const y0 = e.clientY;
    const from = timeX(lay, t);
    const lo = timeX(lay, span.start);
    const hi = timeX(lay, span.end ?? span.start);
    let at: Anchor = p.at;
    let db = p.db;
    let moved = false;
    trackPointer((ev) => {
      if (!moved && Math.abs(ev.clientX - x0) < 3 && Math.abs(ev.clientY - y0) < 3) return;
      moved = true;
      // along: the shot and frame under it, kept on the block (a nudge leaves it where it was)
      at = Math.abs(ev.clientX - x0) < 3 ? p.at : xAnchor(lay, Math.min(hi, Math.max(lo, from + ev.clientX - x0)), fps) ?? p.at;
      db = snapDb(p.db - (ev.clientY - y0) * DB_PER_PX);
      setDrag({ what: "point", id: it.id, at, db, mix: movePoint(base, it.id, i, at, db, items, fps) ?? base, px: ev.clientX, py: ev.clientY });
    }, (cancelled) => {
      setDrag(null);
      if (!moved) return;
      endDrag();
      if (!cancelled) void moveMixPoint(it.id, i, at, db);
    });
  };
  const onAddPoint = (e: RMouseEvent<HTMLElement>, it: MixItem) => {
    const at = lay.length ? xAnchor(lay, xOf(e.clientX), fps) : null;    if (at) void addMixPoint(it.id, at);
  };

  // ---- a shot's effects: its edges trimmed (the block stays put), its volume points as an item's ----
  const onFxTrim = (e: RPointerEvent<HTMLElement>, f: MixFx, side: "in" | "out") => {
    if (e.button !== 0 || !res) return;
    e.stopPropagation();
    e.preventDefault();
    focusSurface();
    const base = res.mix;
    const kept = fxKept(items, f, base, fps);
    const from = timeX(lay, side === "in" ? kept.start : kept.end);
    const x0 = e.clientX;
    let t: number | null = null;
    let moved = false;
    trackPointer((ev) => {
      if (!moved && Math.abs(ev.clientX - x0) < 3) return;
      moved = true;
      t = xTime(lay, from + ev.clientX - x0);
      const next = trimFx(base, f.shot, side, t, items, f, fps) ?? base;
      const k = fxKept(items, f, next, fps);
      setDrag({ what: side === "in" ? "fxin" : "fxout", id: f.shot, at: fxAnchor(items, f, side === "in" ? k.start : k.end, fps), mix: next, px: ev.clientX, py: ev.clientY });
    }, (cancelled) => {
      setDrag(null);
      if (!moved) return;
      endDrag();
      if (!cancelled && t != null) void trimMixFx(f.shot, side, t, f);
    });
  };
  const onFxPointDown = (e: RPointerEvent<Element>, f: MixFx, i: number) => {
    if (e.button !== 0 || !res) return;
    e.stopPropagation();
    e.preventDefault();
    focusSurface();
    const base = res.mix;
    const p = base.fx?.[f.shot]?.points?.[i];
    const t = p ? anchorTime(items, p.at, fps) : null;
    if (!p || t == null) return;
    const kept = fxKept(items, f, base, fps);
    const x0 = e.clientX;
    const y0 = e.clientY;
    const from = timeX(lay, t);
    const lo = timeX(lay, kept.start);
    const hi = timeX(lay, Math.max(kept.start, kept.end));
    const of = { fx: f.shot };
    let at: Anchor = p.at;
    let db = p.db;
    let moved = false;
    trackPointer((ev) => {
      if (!moved && Math.abs(ev.clientX - x0) < 3 && Math.abs(ev.clientY - y0) < 3) return;
      moved = true;
      // along: the frame of its shot under it, kept on the heard span (a nudge leaves it where it was)
      at = Math.abs(ev.clientX - x0) < 3 ? p.at : fxAnchor(items, f, xTime(lay, Math.min(hi, Math.max(lo, from + ev.clientX - x0))), fps);
      db = snapDb(p.db - (ev.clientY - y0) * DB_PER_PX);
      setDrag({ what: "fxpoint", id: f.shot, at, db, mix: movePoint(base, of, i, at, db, items, fps) ?? base, px: ev.clientX, py: ev.clientY });
    }, (cancelled) => {
      setDrag(null);
      if (!moved) return;
      endDrag();
      if (!cancelled) void moveMixPoint(of, i, at, db);
    });
  };
  const onFxAddPoint = (e: RMouseEvent<HTMLElement>, f: MixFx) => {
    if (lay.length) void addMixPoint({ fx: f.shot }, fxAnchor(items, f, xTime(lay, xOf(e.clientX)), fps));
  };

  // ---- fades: a handle at a block's top corner dragged in (an item's, or a shot's effects' at its kept span) ----
  const onFadeDown = (e: RPointerEvent<Element>, g: FadeGrab) => {
    if (e.button !== 0 || !res) return;
    e.stopPropagation();
    e.preventDefault();
    focusSurface();
    const base = res.mix;
    const key = g.side === "in" ? "fade_in" : "fade_out";
    const id = "item" in g.of ? g.of.item : g.of.fx;
    const make = (n: number) => ("item" in g.of ? patchItem(base, g.of.item, { [key]: n }) : setFx(base, g.of.fx, { [key]: n }));
    const anchor = "item" in g.of ? base.items?.find((x) => x.id === id)?.in : { shot: id, frame: 0 };
    if (!anchor) return;
    const what: Drag["what"] = "item" in g.of ? (g.side === "in" ? "fadein" : "fadeout") : (g.side === "in" ? "fxfadein" : "fxfadeout");
    const x0 = e.clientX;
    let n = g.frames;
    let moved = false;
    trackPointer((ev) => {
      if (!moved && Math.abs(ev.clientX - x0) < 2) return;
      moved = true;
      // inward from its own end: right for a fade in, left for a fade out
      const dx = (ev.clientX - x0) * (g.side === "in" ? 1 : -1);
      n = Math.max(0, Math.min(g.max, FADE_MAX, Math.round(g.frames + dx * g.per)));
      setDrag({ what, id, at: anchor, mix: make(n) ?? base, px: ev.clientX, py: ev.clientY, frames: n, was: g.frames });
    }, (cancelled) => {
      setDrag(null);
      if (!moved) return;
      endDrag();
      if (cancelled || n === g.frames) return;
      const how = `${g.side === "in" ? "fade in" : "fade out"}${n ? "" : " taken off"}`;
      if ("item" in g.of) void setMixItem(g.of.item, { [key]: n }, `${id} ${how}`);
      else void setMixFx(g.of.fx, { [key]: n }, `${id}'s effects ${how}`);
    });
  };

  // ---- duck regions: an edge dragged (on the hits lane), or a new one Shift+dragged there ----
  const onRegionEdgeDown = (e: RPointerEvent<HTMLElement>, i: number, side: "from" | "to") => {
    if (e.button !== 0 || !res) return;
    e.stopPropagation();
    e.preventDefault();
    focusSurface();
    const base = res.mix;
    const r = base.regions?.[i];
    const t = r ? anchorTime(items, r[side], fps) : null;
    if (t == null) return;
    const from = timeX(lay, t);
    const x0 = e.clientX;
    let at: Anchor | null = null;
    trackPointer((ev) => {
      if (!at && Math.abs(ev.clientX - x0) < 3) return;
      at = xAnchor(lay, from + ev.clientX - x0, fps);
      if (at) setDrag({ what: side === "from" ? "regfrom" : "regto", id: String(i), at, mix: moveRegionEdge(base, i, side, at, items, fps) ?? base, px: ev.clientX, py: ev.clientY });
    }, (cancelled) => {
      setDrag(null);
      if (!at) return;
      endDrag();
      if (!cancelled) void moveMixRegionEdge(i, side, at);
    });
  };
  const onHitsDown = (e: RPointerEvent<HTMLElement>) => {
    if (e.button !== 0 || !e.shiftKey || !res || !lay.length) return;
    const a0 = xAnchor(lay, xOf(e.clientX), fps);
    const t0 = a0 ? anchorTime(items, a0, fps) : null;
    if (!a0 || t0 == null) return;
    e.stopPropagation();
    e.preventDefault();
    focusSurface();
    const base = res.mix;
    const x0 = e.clientX;
    let span: { from: Anchor; to: Anchor } | null = null;
    let px = x0;
    let py = e.clientY;
    trackPointer((ev) => {
      if (!span && Math.abs(ev.clientX - x0) < 3) return;
      const a1 = xAnchor(lay, xOf(ev.clientX), fps);
      const t1 = a1 ? anchorTime(items, a1, fps) : null;
      if (!a1 || t1 == null) return;
      span = t1 >= t0 ? { from: a0, to: a1 } : { from: a1, to: a0 };
      px = ev.clientX;
      py = ev.clientY;
      const long = Math.abs(t1 - t0) >= 1 / (fps || 24);
      setDrag({ what: "regnew", id: "", at: a1, mix: long ? addRegion(base, span).mix : base, px, py });
    }, (cancelled) => {
      setDrag(null);
      const s = span as { from: Anchor; to: Anchor } | null;
      if (!s) return;
      endDrag();
      const a = anchorTime(items, s.from, fps) ?? 0;
      const b = anchorTime(items, s.to, fps) ?? 0;
      if (cancelled || b - a < 1 / (fps || 24)) return;
      void addMixRegion(s.from, s.to).then((i) => i != null && setRegionPop({ i, x: px, y: py }));
    });
  };

  // ---- a click on a lane seeks; a double-click on the hits lane adds a hit there ----
  const onLaneClick = (e: RMouseEvent<HTMLElement>) => {
    if (suppress.current || !lay.length) return;
    seekCutAt(xTime(lay, xOf(e.clientX)));
  };
  const onLaneMenu = (e: RMouseEvent<HTMLElement>, track: MixTrack | null) => {
    e.preventDefault();
    e.stopPropagation();
    setLaneMenu({ x: e.clientX, y: e.clientY, track, at: lay.length ? xAnchor(lay, xOf(e.clientX), fps) : null });
  };
  const onHitsDouble = async (e: RMouseEvent<HTMLElement>) => {
    const at = lay.length ? xAnchor(lay, xOf(e.clientX), fps) : null;
    const x = e.clientX;
    const y = e.clientY;
    const id = at ? await addMixHit(at) : null;
    if (id) setPop({ kind: "hit", id, x, y });
  };

  // ---- a sound file from the desktop onto a lane ----
  const onDragOver = (e: DragEvent<HTMLElement>, track: MixTrack) => {
    if (!dragHasFiles(e.dataTransfer)) return;
    e.preventDefault();
    e.stopPropagation();
    e.dataTransfer.dropEffect = "copy";
    if (over !== track) setOver(track);
  };
  const onDrop = (e: DragEvent<HTMLElement>, track: MixTrack) => {
    if (!dragHasFiles(e.dataTransfer)) return;
    e.preventDefault();
    e.stopPropagation();
    setOver(null);
    const files = [...(e.dataTransfer.files ?? [])];
    const file = files.find(isSoundFile);
    if (!file) {
      host().toast("warn", "Not a sound file", `${files.map((f) => f.name).join(", ")}: drop a wav, mp3, flac, ogg or m4a on a lane.`);
      return;
    }
    if (files.length > 1) host().toast("warn", "One file at a time", `${file.name} is used; drop the others one by one.`);
    const at = lay.length ? xAnchor(lay, xOf(e.clientX), fps) : null;
    if (at) void dropOnLane(track, file, at);
  };

  const hits = mix.hits ?? [];
  const hitXs = hits.map((h) => {
    const t = anchorTime(items, h.at, fps);
    return { h, x: t == null ? null : timeX(lay, t) };
  });
  // each word's x, and whether there's room for it written out before the next one
  const wordXs = (words ?? []).flatMap((w) => {
    const t = anchorTime(items, w.at, fps);
    return t == null ? [] : [{ w, x: timeX(lay, t) }];
  }).map((p, i, all) => ({ ...p, room: (all[i + 1]?.x ?? Infinity) - p.x }));
  // the lanes: the mix's tracks (the one being dragged onto shows the block there)
  const lanes = trackList(mix);
  const soloed = lanes.some((t) => trackState(res, t.id).solo);
  const bedOn = firstOf(mix, "ambience");
  const fxOn = firstOf(mix, "effects");
  const beats = mixBeats && lay.length ? cutBeats(items, mix, mixBeats, fps, baseIn(st)) : [];
  // the duck regions on the track (one whose shots aren't in the cut, or that ends before it starts, not drawn)
  const regs = lay.length ? (mix.regions ?? []).flatMap((r, i) => {
    const a = anchorTime(items, r.from, fps);
    const b = anchorTime(items, r.to, fps);
    return a == null || b == null || b <= a ? [] : [{ r, i, x0: timeX(lay, a), x1: timeX(lay, b) }];
  }) : [];
  const regionOn = (i: number) => regionPop?.i === i || ((drag?.what === "regfrom" || drag?.what === "regto") && drag.id === String(i));

  return (
    <div className="h3-snd" style={{ height: lanesH(lanes.length, LANE_H) }}>
      <div className="h3-snd-lane h3-snd-hits" style={{ height: HITS_H }} onClick={onLaneClick} onDoubleClick={(e) => void onHitsDouble(e)}
        onPointerDown={onHitsDown}
        onContextMenu={(e) => onLaneMenu(e, null)}
        title="Hits: the moments a cue lands on. Double-click: a hit here · the + adds one at the Play all playhead · drag a hit to move it · right-click or double-click it: name, kind, delete · right-click the lane: a new cue, a duck region · Shift+drag: a duck region over that stretch">
        <div className="h3-snd-head" style={{ width: HEAD_W }}>
          <span>Hits</span>
          {err && <i className="pi pi-exclamation-triangle h3-err" title={`The mix didn't load: ${err}`} />}
          <span className="h3-grow" />
          <button className="h3-snd-btn" title="Add a hit at the Play all playhead" onClick={(e) => {
            e.stopPropagation();
            const x = e.clientX;
            const y = e.clientY;
            void addMixHit().then((id) => id && setPop({ kind: "hit", id, x, y }));
          }}><i className="pi pi-plus" /></button>
        </div>
        {regs.map(({ r, i, x0, x1 }) => (
          <Fragment key={`rg${i}`}>
            <div className={`h3-snd-region-tab h3-snd-region-${regionMode(r)}${regionOn(i) ? " h3-on" : ""}`} data-region-tab={i}
              style={{ left: x0, width: Math.max(0, x1 - x0) }}
              title={`${regionLabel(r)}\nfrom ${r.from.shot} frame ${r.from.frame} to ${r.to.shot} frame ${r.to.frame}: anchored to those shots, it moves with the cut\ndrag an edge: move it · right-click or double-click: score forward or its own dip, delete`}
              onDoubleClick={(e) => {
                e.stopPropagation();
                setRegionPop({ i, x: e.clientX, y: e.clientY });
              }}
              onContextMenu={(e) => {
                e.preventDefault();
                e.stopPropagation();
                setRegionPop({ i, x: e.clientX, y: e.clientY });
              }}>
              {x1 - x0 > 30 ? regionShort(r) : ""}
            </div>
            <div className={`h3-snd-region-edge h3-snd-region-${regionMode(r)}`} style={{ left: x0 - 3 }} data-region-edge={`${i}:from`} title="Drag: where the duck region starts (Esc cancels)"
              onPointerDown={(e) => onRegionEdgeDown(e, i, "from")} onClick={(e) => e.stopPropagation()} onDoubleClick={(e) => e.stopPropagation()} />
            <div className={`h3-snd-region-edge h3-snd-region-${regionMode(r)}`} style={{ left: x1 - 3 }} data-region-edge={`${i}:to`} title="Drag: where the duck region ends (Esc cancels)"
              onPointerDown={(e) => onRegionEdgeDown(e, i, "to")} onClick={(e) => e.stopPropagation()} onDoubleClick={(e) => e.stopPropagation()} />
          </Fragment>
        ))}
        {wordXs.map(({ w, x, room }, i) => (
          <div key={`w${i}`} className={`h3-snd-word${w.script ? " h3-snd-word-script" : ""}`} style={{ left: x, maxWidth: Math.max(2, room - 2) }}
            title={w.script
              ? `“${w.word}” · ${w.at.shot} frame ${w.at.frame}: where the script's timing puts it (grey: nothing heard in ${w.at.shot} yet; the model times it when it renders)
right-click: split before this word`
              : `“${w.word}” · ${w.at.shot} frame ${w.at.frame}: heard (the recording's, or the take's own), to cut by (not hits)
right-click: split before this word`}
            onClick={(e) => e.stopPropagation()}
            onContextMenu={(e) => {
              e.preventDefault();
              e.stopPropagation();
              setWordPop({ w, x: e.clientX, y: e.clientY });
            }}>
            {room > w.word.length * 5 + 6 ? w.word : ""}
          </div>
        ))}
        {hitXs.map(({ h, x }) => x != null && (
          <div key={h.id} className={`h3-snd-hit h3-hit-${h.kind ?? "accent"}${h.must === false ? " h3-hit-may" : ""}${drag?.what === "hit" && drag.id === h.id ? " h3-on" : ""}`}
            style={{ left: x }}
            title={`${h.name || h.id} · ${h.at.shot} frame ${h.at.frame} · ${h.kind ?? "accent"}: ${HIT_KIND_TITLE[h.kind ?? "accent"]}${h.must === false ? " · may miss" : ""}\ndrag: move · double-click or right-click: name, kind, delete`}
            onPointerDown={(e) => onHitDown(e, h)}
            onClick={(e) => e.stopPropagation()}
            onDoubleClick={(e) => {
              e.stopPropagation();
              setPop({ kind: "hit", id: h.id, x: e.clientX, y: e.clientY });
            }}
            onContextMenu={(e) => {
              e.preventDefault();
              e.stopPropagation();
              setPop({ kind: "hit", id: h.id, x: e.clientX, y: e.clientY });
            }}>
            <span>{h.name || h.id}</span>
          </div>
        ))}
      </div>
      {lanes.map((def) => {
        const track = def.id;
        const kind = def.kind;
        const ts = trackState(res, track);
        const silent = ts.mute || (soloed && !ts.solo);
        return (
          <div key={track} data-track={track}
            className={`h3-snd-lane${over === track || (drag?.track === track) ? " h3-drop-onto" : ""}${silent ? " h3-snd-silent" : ""}`} style={{ height: LANE_H }}
            onClick={onLaneClick}
            onDragOver={(e) => onDragOver(e, track)}
            onDragLeave={(e) => !e.currentTarget.contains(e.relatedTarget as Node | null) && setOver(null)}
            onDrop={(e) => onDrop(e, track)}
            onContextMenu={(e) => onLaneMenu(e, track)}
            onDoubleClick={(e) => {
              // on the lane itself or a dialogue clip's wave (blocks, beds and effects have their own)
              const t = e.target as HTMLElement;
              if (t === e.currentTarget || t.closest(".h3-snd-own")) openSpotting();
            }}
            title={`${def.label}${def.label !== TRACK_LABEL[kind] ? ` (${kind})` : ""}: drop a sound file here to lay it from where it falls · click: seek · double-click: Scoring · right-click: ${kind === "music" ? "a new cue here" : track === "dialogue" ? "the shot's sound, voices only" : kind === "effects" ? "make effects" : "this place's bed"}, a sound file, a duck region, Scoring · its head's ⋮: rename, add a track, move, delete`}>
            <LaneHead track={def} gain={ts.gain_db} mute={ts.mute} solo={ts.solo} ready={!!res}
              series={res?.series?.tracks?.[track]?.gain_db ?? null} fallback={defaultGain(res, track)}
              own={res?.mix.tracks?.[track]?.gain_db != null}
              onMenu={(x, y) => setTrackPop({ track: def, x, y })} />
            {track === "dialogue" && lay.map((l) => {
              const s = st.shots.find((x) => x.shot === l.shot);
              const it = items.find((x) => x.shot === l.shot);
              // voices only: what this clip plays (its stem, nothing), or why it can't
              const v = res?.voices?.shots.find((x) => x.shot === l.shot);
              const how = v ? voicePlays(mix, v) : "whole";
              const badge = voiceBadge(mix, v);
              return s && (
                <div key={l.shot} className={`h3-snd-own${how === "silence" ? " h3-snd-voice-silent" : ""}`} style={{ left: l.left, width: l.width }}
                  title={how === "voice" ? `${l.shot}: its voice stem (the model's music and room tone split off)`
                    : how === "silence" ? `${l.shot}: silent on the Dialogue track: the script gives it no lines (Sound ▸ Voices only plays its stem)`
                    : badge ? `${l.shot}: ${badge}` : undefined}>
                  <WaveLane ep={ep} s={s} item={it} take={clipTake(s, s.cut.placeholder ? other : undefined)} st={st} width={l.width} height={LANE_H - 4} zoom={zoom} />
                  {how === "voice" && <span className="h3-snd-voice-mark" data-voice="voice"><i className="pi pi-user" /></span>}
                  {badge && <span className="h3-snd-voice-mark h3-snd-voice-warn" data-voice="badge"><i className={v?.state === "queued" ? "pi pi-spin pi-spinner" : "pi pi-exclamation-triangle"} /></span>}
                </div>
              );
            })}
            {track === bedOn && (res?.beds ?? []).map((b, i) => (
              <BedBlock key={`${b.place}:${i}`} ep={ep} bed={b} mix={mix} lay={lay} items={items} fps={fps}
                onMenu={(e) => setBedPop({ bed: b, x: e.clientX, y: e.clientY })} />
            ))}
            {track === fxOn && (res?.fx ?? []).map((f) => (
              <FxBlock key={f.shot} ep={ep} fx={f} mix={mix} lay={lay} items={items} fps={fps}
                onMenu={(e) => setFxPop({ fx: f, x: e.clientX, y: e.clientY })}
                onTrim={onFxTrim} onPointDown={onFxPointDown} onAddPoint={onFxAddPoint} onFade={onFadeDown}
                fading={drag?.what === "fxfadein" && drag.id === f.shot ? "in" : drag?.what === "fxfadeout" && drag.id === f.shot ? "out" : null}
                onPointMenu={(fx, i) => void deleteMixPoint({ fx: fx.shot }, i)} />
            ))}
            {kind === "music" && beats.length > 0 && <BeatTicks beats={beats} lay={lay} />}
            {(mix.items ?? []).filter((it) => it.track === track).map((it) => (
              <Block key={it.id} ep={ep} it={it} lay={lay} items={items} fps={fps} cue={kind === "music" ? (cueKinds.get(it.id) as CueKind | undefined) ?? null : null}
                dragging={!!drag && (drag.what === "move" || drag.what === "in" || drag.what === "out") && drag.id === it.id}
                onDown={onItemDown} onPointDown={onPointDown} onAddPoint={onAddPoint} onFade={onFadeDown}
                fading={drag?.what === "fadein" && drag.id === it.id ? "in" : drag?.what === "fadeout" && drag.id === it.id ? "out" : null}
                onPointMenu={(i) => void deleteMixPoint(it.id, i)}
                onMenu={(e) => setPop({ kind: "item", id: it.id, x: e.clientX, y: e.clientY })} />
            ))}
          </div>
        );
      })}
      {regs.map(({ r, i, x0, x1 }) => (
        <div key={`rgo${i}`} className={`h3-snd-region h3-snd-region-${regionMode(r)}${regionOn(i) ? " h3-on" : ""}`} data-region={i}
          style={{ left: x0, width: Math.max(2, x1 - x0) }} aria-hidden="true" />
      ))}
      {hitXs.map(({ h, x }) => x != null && (
        <div key={h.id} className={`h3-snd-hitline h3-hit-${h.kind ?? "accent"}`} style={{ left: x, top: HITS_H }} />
      ))}
      {drag && drag.frames != null && (
        <div className="h3-trim-tip" style={{ left: drag.px + 14, top: drag.py - 34 }}>
          {drag.what === "fxfadein" || drag.what === "fxfadeout" ? `${drag.id}'s effects` : drag.id} · {drag.what.endsWith("in") ? "fade in" : "fade out"}{" "}
          {drag.frames ? framesLabel(drag.frames, fps) : "off"}
          <br />
          <span className="h3-muted">{drag.was ? `was ${framesLabel(drag.was, fps)}` : "new"} · Esc cancels</span>
        </div>
      )}
      {drag && (drag.what === "regfrom" || drag.what === "regto" || drag.what === "regnew") && (
        <div className="h3-trim-tip" style={{ left: drag.px + 14, top: drag.py - 34 }}>
          {drag.what === "regnew" ? "a new duck region" : `the duck region's ${drag.what === "regfrom" ? "start" : "end"}`} · {drag.at.shot} frame {drag.at.frame}
          {(() => {
            const t = anchorTime(items, drag.at, fps);
            return t == null ? null : <> · {fmtClock(t)}</>;
          })()}
          <br />
          <span className="h3-muted">{drag.what === "regnew" ? "score forward when let go (its menu changes it)" : "anchored to the shot: it moves with the cut"} · Esc cancels</span>
        </div>
      )}
      {drag && drag.frames == null && drag.what !== "regfrom" && drag.what !== "regto" && drag.what !== "regnew" && (
        <div className="h3-trim-tip" style={{ left: drag.px + 14, top: drag.py - 34 }}>
          {drag.what === "hit" ? `hit ${drag.id}` : drag.what === "point" ? `${drag.id} volume point ${(drag.db ?? 0) > 0 ? "+" : ""}${drag.db ?? 0} dB`
            : drag.what === "fxpoint" ? `${drag.id}'s effects volume point ${(drag.db ?? 0) > 0 ? "+" : ""}${drag.db ?? 0} dB`
            : drag.what === "fxin" || drag.what === "fxout" ? `${drag.id}'s effects ${drag.what === "fxin" ? "head" : "tail"} trimmed ${drag.mix.fx?.[drag.id]?.[drag.what === "fxin" ? "trim_in" : "trim_out"] ?? 0} frames`
            : `${drag.id} ${drag.what === "move" ? "start" : drag.what === "in" ? "head" : "tail"}`} · {drag.at.shot} frame {drag.at.frame}
          {(() => {
            const t = anchorTime(items, drag.at, fps);
            return t == null ? null : <> · {fmtClock(t)}</>;
          })()}
          <br />
          <span className="h3-muted">{drag.what === "fxin" || drag.what === "fxout" ? "the block stays where it is: what's trimmed is silent · Esc cancels"
            : <>{drag.track ? `onto ${labelOf(mix, drag.track)} · ` : ""}anchored to {drag.at.shot}: it moves with the shot · Esc cancels</>}</span>
        </div>
      )}
      {/* the menus on the page itself, over the timeline's splitter (the lanes are a layer under it) */}
      {createPortal(
        <div className="h3-root h3-snd-menus">
          {pop && <MixPopover pop={pop} mix={res?.mix ?? {}} fps={fps} onClose={() => setPop(null)} />}
          {laneMenu && <LaneMenu menu={laneMenu} items={items} fps={fps} onTake={(track, at) => setTakePop({ track, at, x: laneMenu.x, y: laneMenu.y })} onRegion={(i, x, y) => setRegionPop({ i, x, y })} onClose={() => setLaneMenu(null)} />}
          {regionPop && res?.mix.regions?.[regionPop.i] && (
            <RegionMenu key={`${regionPop.i}:${regionPop.x}:${regionPop.y}`} pop={regionPop} region={res.mix.regions[regionPop.i]} onClose={() => setRegionPop(null)} />
          )}
          {bedPop && <BedMenu pop={bedPop} mix={res?.mix ?? {}} onClose={() => setBedPop(null)} />}
          {wordPop && <WordMenu pop={wordPop} onClose={() => setWordPop(null)} />}
          {fxPop && <FxMenu ep={ep} pop={fxPop} mix={res?.mix ?? {}} onClose={() => setFxPop(null)} />}
          {trackPop && <TrackMenu pop={trackPop} mix={res?.mix ?? {}} voices={res?.voices} onClose={() => setTrackPop(null)} />}
          {takePop && <TakeSoundMenu ep={ep} st={st} pop={takePop} onClose={() => setTakePop(null)} />}
        </div>,
        document.body,
      )}
    </div>
  );
});

/** A word's menu: split the shot right before it. */
function WordMenu({ pop, onClose }: { pop: WordPop; onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  const [pos, setPos] = useState({ left: pop.x, top: pop.y });
  useLayoutEffect(() => {
    const r = ref.current?.getBoundingClientRect();
    if (r) setPos(onScreen(pop.x, pop.y, r));
  }, [pop]);
  useEffect(() => {
    const down = (e: Event) => ref.current && !ref.current.contains(e.target as Node) && onClose();
    const key = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.stopPropagation();
      onClose();
    };
    window.addEventListener("pointerdown", down, true);
    window.addEventListener("keydown", key, true);
    return () => {
      window.removeEventListener("pointerdown", down, true);
      window.removeEventListener("keydown", key, true);
    };
  }, [onClose]);
  const { w } = pop;
  return (
    <div ref={ref} className="h3-menu h3-snd-pop" style={pos} onClick={(e) => e.stopPropagation()} onPointerDown={(e) => e.stopPropagation()}>
      <div className="h3-menu-head">“{w.word}” · {w.at.shot} frame {w.at.frame}</div>
      <button disabled={w.at.frame < 1}
        title={w.at.frame < 1 ? `“${w.word}” is where ${w.at.shot} starts already` : `${w.at.shot} in two right before “${w.word}”: the lines from here go to the new shot; a picked take is cut in two. Ctrl+Z undoes it`}
        onClick={() => {
          onClose();
          void splitBeforeWord(w);
        }}>
        <i className="pi pi-arrows-v" /> Split before “{w.word}”
      </button>
    </div>
  );
}

/** the closest ticks are drawn: beats closer than this (px) leave only the downbeats, downbeats closer leave none */
const TICK_GAP = 5;

/**
 * The music's beats as faint ticks across the Music lane (downbeats stronger), under
 * its blocks: where a trim's cut snaps to (docs/SOUND.md phase 5). Thinned out when
 * zoomed out: the beats go first, then the downbeats.
 */
const BeatTicks = memo(function BeatTicks({ beats, lay }: { beats: Beat[]; lay: Lay[] }) {
  const LANE_H = useLaneH();
  const xs = beats.map((b) => ({ x: timeX(lay, b.t), down: b.down }));
  const gap = (list: { x: number }[]) => {
    let m = Infinity;
    for (let k = 1; k < list.length; k++) m = Math.min(m, list[k].x - list[k - 1].x);
    return m;
  };
  const downs = xs.filter((b) => b.down);
  const shown = gap(xs) >= TICK_GAP ? xs : gap(downs) >= TICK_GAP ? downs : [];
  if (!shown.length) return null;
  const w = Math.ceil(Math.max(...shown.map((b) => b.x))) + 2;
  return (
    <svg className="h3-snd-beats" width={w} height={LANE_H} aria-hidden="true">
      {shown.map((b, k) => <line key={k} className={b.down ? "h3-snd-downbeat" : "h3-snd-beat"} x1={b.x + 0.5} x2={b.x + 0.5} y1={b.down ? 0 : LANE_H * 0.55} y2={LANE_H} />)}
    </svg>
  );
});

/**
 * A lane's head: the name, the fader (dB), mute and solo. A level set here is
 * the mix's own, kept as given (0 on music too: its default is -12); a
 * double-click drops it, back to the series config's or the default.
 */
function LaneHead({ track: def, gain, mute, solo, ready, series, fallback, own, onMenu }: {
  track: TrackDef; gain: number; mute: boolean; solo: boolean; ready: boolean;
  /** the series config's level (null: none), and the default under it */
  series: number | null; fallback: number;
  /** the mix sets its own */
  own: boolean;
  /** the track's menu, at the pointer */
  onMenu: (x: number, y: number) => void;
}) {
  const track = def.id;
  const name = def.label;
  const under = series ?? fallback;
  const db = (x: number) => `${x > 0 ? "+" : ""}${x} dB`;
  const [v, setV] = useState(gain);
  const held = useRef(false);
  useEffect(() => {
    if (!held.current) setV(gain);
  }, [gain]);
  const commit = (x: number) => {
    held.current = false;
    const db = clampDb(x);
    if (db !== gain) void setTrackMix(track, { gain_db: db });
  };
  return (
    <div className="h3-snd-head" style={{ width: HEAD_W }} onClick={(e) => e.stopPropagation()}
      onPointerDown={(e) => e.stopPropagation()}
      onContextMenu={(e) => {
        e.preventDefault();
        e.stopPropagation();
        onMenu(e.clientX, e.clientY);
      }}>
      <span className="h3-snd-name" title={`${name}: a ${def.kind} track${def.id !== def.kind ? "" : " (a default)"} · double-click: Scoring · right-click or ⋮: rename, add a track, move, delete${def.kind === "dialogue" ? ", voices only" : ""}`}
        onDoubleClick={() => openSpotting()}>{name}</span>
      <input type="range" className="h3-snd-fader" min={GAIN_MIN} max={GAIN_MAX} step={0.5} value={v} disabled={!ready}
        aria-label={`${name} fader`}
        title={`${name}: ${db(v)}${own ? "" : series != null ? " (the series config's)" : " (the default)"} · double-click: ${db(under)}, ${series != null ? "the series config's" : "the default"}${track === "dialogue" ? "\nThe clips' own sound, and anything put on this lane" : ""}`}
        onPointerDown={() => (held.current = true)}
        onChange={(e) => {
          setV(Number(e.target.value));
          // a key press changes it at once; a drag when the pointer comes up
          if (!held.current) commit(Number(e.target.value));
        }}
        onPointerUp={(e) => commit(Number((e.target as HTMLInputElement).value))}
        onDoubleClick={() => {
          held.current = false;
          setV(under);
          // (no level of its own: nothing to change, and no edit)
          void setTrackMix(track, { gain_db: null });
        }} />
      <span className={`h3-snd-db h3-mono${own ? "" : " h3-muted"}`} title={own ? "the mix's own level" : series != null ? "the series config's level" : "the default level"}>{v <= GAIN_MIN ? "-∞" : `${v > 0 ? "+" : ""}${v}`}</span>
      <button className={`h3-snd-btn${mute ? " h3-on h3-snd-mute" : ""}`} disabled={!ready} title={mute ? "Unmute" : "Mute"}
        onClick={() => void setTrackMix(track, { mute: !mute })}>M</button>
      <button className={`h3-snd-btn${solo ? " h3-on h3-snd-solo" : ""}`} disabled={!ready} title={solo ? "Unsolo" : "Solo: hear only the soloed tracks"}
        onClick={() => void setTrackMix(track, { solo: !solo })}>S</button>
      <button className="h3-snd-btn" disabled={!ready} title={`${name}: rename, add a track, move it, delete it`} aria-label={`${name} track menu`}
        onClick={(e) => onMenu(e.clientX, e.clientY)}>⋮</button>
    </div>
  );
}

/**
 * A lane head's menu: the track renamed (Enter or Apply), a new track added below the
 * lanes (its kind and name), moved up or down, or deleted; a track with items asks here
 * where they go: onto another track (one of its kind first), or deleted with it. The
 * dialogue track (the takes' own sound) can't be deleted.
 */
function TrackMenu({ pop, mix, voices, onClose }: { pop: TrackPop; mix: Mix; voices?: MixVoices; onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  const def = pop.track;
  const list = trackList(mix);
  const others = list.filter((t) => t.id !== def.id);
  const n = itemsOn(mix, def.id).length;
  const [name, setName] = useState(def.label);
  const [kind, setKind] = useState<TrackKind>(def.kind === "dialogue" ? "music" : def.kind);
  const [newName, setNewName] = useState("");
  const [moveTo, setMoveTo] = useState<string>(() => (others.find((t) => t.kind === def.kind) ?? others[0])?.id ?? "");
  const [asking, setAsking] = useState(false);
  const [pos, setPos] = useState({ left: pop.x, top: pop.y });
  useLayoutEffect(() => {
    const r = ref.current?.getBoundingClientRect();
    if (r) setPos(onScreen(pop.x, pop.y, r));
  }, [pop, asking]);
  useEffect(() => {
    const down = (e: Event) => ref.current && !ref.current.contains(e.target as Node) && onClose();
    const key = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.stopPropagation();
      onClose();
    };
    window.addEventListener("pointerdown", down, true);
    window.addEventListener("keydown", key, true);
    return () => {
      window.removeEventListener("pointerdown", down, true);
      window.removeEventListener("keydown", key, true);
    };
  }, [onClose]);
  const i = list.findIndex((t) => t.id === def.id);
  const run = (fn: () => void) => () => {
    onClose();
    fn();
  };
  const rename = () => {
    if (name.trim() !== def.label) void renameMixTrack(def.id, name);
    onClose();
  };
  const add = () => {
    void addMixTrack(kind, newName.trim());
    onClose();
  };
  return (
    <div ref={ref} className="h3-menu h3-snd-pop h3-snd-trackmenu" style={pos} onClick={(e) => e.stopPropagation()} onPointerDown={(e) => e.stopPropagation()}
      onKeyDown={(e) => e.stopPropagation()}>
      <div className="h3-menu-head">{def.label} · a {def.kind} track{n ? ` · ${n} item${n === 1 ? "" : "s"}` : ""}</div>
      <label className="h3-snd-field" title={`Its name on the lane (empty: ${TRACK_LABEL[def.id as TrackKind] ?? def.id}). Its id, ${def.id}, names its stem: ${def.id}.wav`}>
        <span>Name</span>
        <input className="h3-in" autoFocus value={name} maxLength={40} onChange={(e) => setName(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && rename()} />
        <button className="h3-btn" style={{ width: "auto" }} disabled={name.trim() === def.label} onClick={rename}>Rename</button>
      </label>
      <div className="h3-row" style={{ gap: 4, padding: "2px 8px" }}>
        <button className="h3-btn" style={{ width: "auto" }} disabled={i <= 0} title="One lane up (and one pair earlier in the XML)" onClick={run(() => void moveMixTrack(def.id, -1))}>
          <i className="pi pi-arrow-up" /> Up
        </button>
        <button className="h3-btn" style={{ width: "auto" }} disabled={i >= list.length - 1} title="One lane down" onClick={run(() => void moveMixTrack(def.id, 1))}>
          <i className="pi pi-arrow-down" /> Down
        </button>
      </div>
      {def.id === "dialogue" && <VoicesSection mix={mix} voices={voices} onClose={onClose} />}
      <div className="h3-menu-sep" />
      <div className="h3-menu-head">A new track, below the lanes</div>
      <label className="h3-snd-field" title="Its kind: its default level and how far it dips under speech (music -12 dB and -9 dB, ambience -6 dB), what a region reaches, and whether it joins the M&E stem (all but dialogue)">
        <span>Kind</span>
        <select className="h3-in" value={kind} onChange={(e) => setKind(e.target.value as TrackKind)}>
          {KINDS.map((k) => <option key={k} value={k}>{TRACK_LABEL[k]}</option>)}
        </select>
      </label>
      <label className="h3-snd-field" title="Its name: a song under the score, walla, ADR…">
        <span>Name</span>
        <input className="h3-in" value={newName} maxLength={40} placeholder={`${TRACK_LABEL[kind]} ${list.filter((t) => t.kind === kind).length + 1}`}
          onChange={(e) => setNewName(e.target.value)} onKeyDown={(e) => e.key === "Enter" && add()} />
        <button className="h3-btn" style={{ width: "auto" }} disabled={list.length >= MAX_TRACKS} title={list.length >= MAX_TRACKS ? `A mix has at most ${MAX_TRACKS} tracks` : "Add it"} onClick={add}>
          <i className="pi pi-plus" /> Add
        </button>
      </label>
      <div className="h3-menu-sep" />
      {!canDeleteTrack(def.id) ? (
        <div className="h3-muted" style={{ padding: "2px 8px", maxWidth: 300 }}>The dialogue track is the takes' own sound: it can be renamed, not deleted.</div>
      ) : !asking ? (
        <button title={n ? `Asks where its ${n} item${n === 1 ? "" : "s"} go` : "Take the track out of the mix"}
          onClick={() => (n ? setAsking(true) : run(() => void deleteMixTrack(def.id, null))())}>
          <i className="pi pi-trash" /> Delete {def.label}…
        </button>
      ) : (
        <div className="h3-col" style={{ gap: 4, padding: "2px 8px" }}>
          <span>{def.label} has {n} item{n === 1 ? "" : "s"} on it.</span>
          {others.length > 0 && (
            <div className="h3-row" style={{ gap: 4 }}>
              <button className="h3-btn" style={{ width: "auto" }} disabled={!moveTo} onClick={run(() => void deleteMixTrack(def.id, moveTo))}>
                Move {n === 1 ? "it" : "them"} to
              </button>
              <select className="h3-in" value={moveTo} onChange={(e) => setMoveTo(e.target.value)}>
                {others.map((t) => <option key={t.id} value={t.id}>{t.label}{t.kind !== def.kind ? ` (${t.kind})` : ""}</option>)}
              </select>
            </div>
          )}
          <div className="h3-row" style={{ gap: 4 }}>
            <button className="h3-btn" style={{ width: "auto" }} onClick={run(() => void deleteMixTrack(def.id, null))}>
              <i className="pi pi-trash" /> Delete {n === 1 ? "it" : "them"} with the track
            </button>
            <button className="h3-btn" style={{ width: "auto" }} onClick={() => setAsking(false)}>Keep the track</button>
          </div>
        </div>
      )}
    </div>
  );
}

/**
 * The Dialogue lane head's voices only (voices.py): the toggle, and the voice stems made for
 * the whole pass with how many are there ("8/10 shots split"), from GET /seriesmith/mix.
 */
export function VoicesSection({ mix, voices, onClose }: { mix: Mix; voices?: MixVoices; onClose: () => void }) {
  const on = voicesOnly(mix);
  if (!voices) {
    return (
      <>
        <div className="h3-menu-sep" />
        <div className="h3-muted" style={{ padding: "2px 8px", maxWidth: 300 }}>Voices only needs a newer seriesmith server (restart it).</div>
      </>
    );
  }
  const left = voices.of - voices.split;
  const silent = voices.shots.filter((v) => voicePlays(mix, v) === "silence").length;
  const whole = voices.shots.filter((v) => voiceBadge(mix, v)).length;
  return (
    <>
      <div className="h3-menu-sep" />
      <label className="h3-snd-field" data-voices="toggle"
        title={"Each clip plays its take's voice stem: the model's own music and room tone split off (Hybrid Demucs), so beds, effects and score don't fight it. "
          + "A shot whose stem isn't made (or is stale) plays its whole sound; a shot the script gives no lines is silent here. A shot's own way: right-click it, Sound."}>
        <input type="checkbox" checked={on} onChange={(e) => { onClose(); void setVoicesOnlyMix(e.target.checked); }} />
        <span>Voices only</span>
      </label>
      <label className="h3-snd-field" data-voices="level"
        title={"Each speaking shot's lines brought to the same level as the others (the middle of them, at most 9 dB up or down), "
          + "so a quiet take and a loud one sit together. Shots with no lines are left as they are. The export says what moved."}>
        <input type="checkbox" checked={(mix.level?.limit_db ?? 0) > 0}
          onChange={(e) => { onClose(); void setLevelLinesMix(e.target.checked); }} />
        <span>Level the lines</span>
      </label>
      <div className="h3-row" style={{ gap: 6, padding: "2px 8px", alignItems: "center" }}>
        <button className="h3-btn" style={{ width: "auto" }} data-voices="make" disabled={!voices.of}
          title={left ? `Split the ${left} take${left === 1 ? "" : "s"} not split yet, each a job on local ComfyUI (about a second each)` : "Every take the cut plays is split: this makes them again"}
          onClick={() => { onClose(); void makeVoiceStems(undefined, !left); }}>
          <i className="pi pi-user" /> {left ? "Make voice stems" : "Make them again"}
        </button>
        <span className="h3-muted h3-small" data-voices="count">
          {voices.split}/{voices.of} shots split{voices.queued ? ` · ${voices.queued} queued` : ""}
        </span>
      </div>
      {on && (silent > 0 || whole > 0) && (
        <div className="h3-muted h3-small" style={{ padding: "0 8px", maxWidth: 300 }}>
          {[silent ? `${silent} with no lines silent` : "", whole ? `${whole} play${whole === 1 ? "s" : ""} whole (no stem yet)` : ""].filter(Boolean).join(" · ")}
        </div>
      )}
    </>
  );
}

/**
 * A block's gain line (an item's, or a shot's effects'): the 0 dB line across it, its volume
 * points (`pts`: x in the block, dB, index into `points`) joined over `x0`..`x1`, the first
 * held to x0 and the last to x1; drag a point, right-click one to delete it.
 */
function GainLine({ width, x0, x1, pts, points, onPointDown, onPointMenu }: {
  width: number; x0: number; x1: number; pts: { x: number; db: number; i: number }[]; points: MixPoint[];
  onPointDown: (e: RPointerEvent<Element>, i: number) => void;
  onPointMenu: (i: number) => void;
}) {
  const BLOCK_H = useLaneH() - 6;
  return (
    <svg className="h3-snd-gain" width={width} height={BLOCK_H}>
      <line className="h3-snd-zero" x1={0} x2={width} y1={dbY(0, BLOCK_H)} y2={dbY(0, BLOCK_H)} />
      {pts.length > 0 && (
        <>
          <polyline className="h3-snd-gainline"
            points={[`${x0},${dbY(pts[0].db, BLOCK_H)}`, ...pts.map((p) => `${p.x},${dbY(p.db, BLOCK_H)}`), `${x1},${dbY(pts[pts.length - 1].db, BLOCK_H)}`].join(" ")} />
          {pts.map((p) => (
            <g key={p.i}>
              <circle className="h3-snd-pt" cx={p.x} cy={dbY(p.db, BLOCK_H)} r={2.5} />
              <circle className="h3-snd-pt-hit" cx={p.x} cy={dbY(p.db, BLOCK_H)} r={POINT_HIT}
                onPointerDown={(e) => onPointDown(e, p.i)}
                onDoubleClick={(e) => e.stopPropagation()}
                onContextMenu={(e) => {
                  e.preventDefault();
                  e.stopPropagation();
                  onPointMenu(p.i);
                }}>
                <title>{`${p.db > 0 ? "+" : ""}${p.db} dB at ${points[p.i]?.at.shot} frame ${points[p.i]?.at.frame} · drag: its level and place · right-click: delete`}</title>
              </circle>
            </g>
          ))}
        </>
      )}
    </svg>
  );
}

/** An item: a block from its in to its out (or its file's end), with its waveform. */
const Block = memo(function Block({ ep, it, lay, items, fps, cue, dragging, onDown, onMenu, onPointDown, onAddPoint, onPointMenu, onFade, fading }: {
  ep: string; it: MixItem; lay: Lay[]; items: PlayItem[]; fps: number; dragging: boolean;
  /** a fade handle picked up */
  onFade: (e: RPointerEvent<Element>, g: FadeGrab) => void;
  /** its fade being dragged (that end) */
  fading: "in" | "out" | null;
  /** a music cue's kind (null: not a cue): a double-click opens its window */
  cue: CueKind | null;
  onDown: (e: RPointerEvent<HTMLElement>, it: MixItem, what: "move" | "in" | "out", fileSecs: number | null) => void;
  onMenu: (e: RMouseEvent<HTMLElement>) => void;
  /** a volume point picked up (`i`: its index in the item's points) */
  onPointDown: (e: RPointerEvent<Element>, it: MixItem, i: number, fileSecs: number | null) => void;
  /** a double-click on the gain line: a point there */
  onAddPoint: (e: RMouseEvent<HTMLElement>, it: MixItem) => void;
  /** a right-click on a point: delete it */
  onPointMenu: (i: number) => void;
}) {
  const LANE_H = useLaneH();
  const BLOCK_H = LANE_H - 6;
  const box = useRef<HTMLDivElement>(null);
  const seen = useSeen(box);
  // the file's length first (one bin), then its waveform over what plays
  const info = usePeaks({ ep, path: it.path, bins: 1 }, seen);
  const fileSecs = info?.ok ? info.data.duration : null;
  const span = itemSpan(items, it, fps, fileSecs);
  const start = span ? timeX(lay, span.start) : 0;
  const endT = span ? span.end ?? span.start + 1 : 0;
  const end = span ? timeX(lay, endT) : 0;
  const width = Math.max(4, end - start);
  const offset = it.offset ?? 0;
  const secs = Math.max(0, endT - (span?.start ?? 0));
  const fileEnd = fileSecs != null && !it.loop ? Math.min(fileSecs, offset + secs) : offset + secs;
  const q = span && fileEnd > offset ? { ep, path: it.path, bins: binsFor(fileEnd - offset, width / Math.max(0.01, secs)), start: offset, end: fileEnd } : null;
  const peaks = usePeaks(q, seen && fileSecs != null);
  if (!span) {
    return null;
  }
  const label = it.label || fileName(it.path);
  const fadeW = (frames: number | undefined) => (frames ? Math.min(width, (frames / fps) * (width / Math.max(0.01, secs))) : 0);
  const title = [
    `${label} (${it.id}) · ${it.path}${it.mute ? " · muted: silent in the mix (right-click: plays in the mix)" : ""}`,
    `from ${it.in.shot} frame ${it.in.frame}${it.out ? ` to ${it.out.shot} frame ${it.out.frame}` : ", to the file's end"}${offset ? ` · ${offset.toFixed(2)} s into the file` : ""}`,
    [it.gain_db ? `${it.gain_db > 0 ? "+" : ""}${it.gain_db} dB` : "", it.fade_in ? `fade in ${framesLabel(it.fade_in, fps)}` : "",
     it.fade_out ? `fade out ${framesLabel(it.fade_out, fps)}` : "", it.loop ? "loops" : "", it.points?.length ? `${it.points.length} level points` : ""].filter(Boolean).join(" · "),
    info && !info.ok ? `can't read it: ${info.error}` : "",
    `${cue ? `music cue ${it.id}: double-click opens it (its sections, arc and takes) · ` : ""}drag: move (it stays on the shot it starts in) · drag an edge: trim · right-click: gain, fades, loop, label, delete`,
    "the line: its volume points (dB on its gain) · double-click on the line: a point · drag a point: up and down its dB, along its shot and frame · right-click a point: delete it",
    "the white squares at its top corners: its fades, dragged in",
  ].filter(Boolean).join("\n");
  // the gain line: its points over the block, the first held to its head, the last to its tail
  const pts = timedPoints(items, it, fps).map((p) => ({ ...p, x: timeX(lay, p.t) - start }));
  const lineY = (x: number) => dbY(pointsDb(pts.map((p) => ({ t: p.x, db: p.db })), x), BLOCK_H);
  return (
    <div ref={box} className={`h3-snd-item h3-snd-${it.track}${dragging ? " h3-on" : ""}${it.mute ? " h3-snd-silent" : ""}`} style={{ left: start, width }} title={title}
      onPointerDown={(e) => onDown(e, it, "move", fileSecs)}
      onClick={(e) => e.stopPropagation()}
      onDoubleClick={(e) => {
        e.stopPropagation();
        // on the gain line: a point there; elsewhere a cue's block opens its window
        const r = e.currentTarget.getBoundingClientRect();
        if (Math.abs(e.clientY - r.top - 1 - lineY(e.clientX - r.left - 1)) <= LINE_HIT) onAddPoint(e, it);
        else if (cue) openCue(it.id);
      }}
      onContextMenu={(e) => {
        e.preventDefault();
        e.stopPropagation();
        onMenu(e);
      }}>
      {q && <PeaksCanvas peaks={peaks?.ok ? peaks.data.peaks : EMPTY} width={Math.max(1, (Math.min(fileEnd, offset + secs) - offset) / Math.max(0.01, secs) * width)} height={LANE_H - 6} />}
      {fadeW(it.fade_in) > 0 && <div className="h3-snd-fade h3-l" style={{ width: fadeW(it.fade_in) }} />}
      {fadeW(it.fade_out) > 0 && <div className="h3-snd-fade h3-r" style={{ width: fadeW(it.fade_out) }} />}
      <GainLine width={width} x0={0} x1={width} pts={pts} points={it.points ?? []}
        onPointDown={(e, i) => onPointDown(e, it, i, fileSecs)} onPointMenu={onPointMenu} />
      <FadeHandles name={it.label || it.id} x0={0} x1={width} wIn={fadeW(it.fade_in)} wOut={fadeW(it.fade_out)} fadeIn={it.fade_in ?? 0} fadeOut={it.fade_out ?? 0}
        fps={fps} active={fading} onDown={(e, side) => onFade(e, {
          of: { item: it.id }, side, frames: (side === "in" ? it.fade_in : it.fade_out) ?? 0,
          per: (fps || 24) * Math.max(0.01, secs) / Math.max(1, width), max: Math.max(0, Math.round(secs * (fps || 24))),
        })} />
      {width > 30 && <span className="h3-snd-label">{it.loop && <i className="pi pi-replay" />}{cue && <i className="pi pi-volume-up" />} {cue ? cueTitle({ id: it.id, kind: cue, label: it.label }) : label}</span>}
      <div className="h3-trim-h h3-l" title="Drag: where it starts (the sound stays where it was)" onPointerDown={(e) => onDown(e, it, "in", fileSecs)} />
      <div className="h3-trim-h h3-r" title="Drag: where it stops" onPointerDown={(e) => onDown(e, it, "out", fileSecs)} />
    </div>
  );
});

/**
 * A place's ambience bed under a run of shots: laid by the server from the cut and the
 * series config, so it can't be dragged; its waveform (one loop, repeated), the place's
 * name, and a menu (right-click) for its level, mute and its ref; a double-click opens
 * the ref. One not made yet is drawn hollow.
 */
const BedBlock = memo(function BedBlock({ ep, bed, mix, lay, items, fps, onMenu }: {
  ep: string; bed: MixBed; mix: Mix; lay: Lay[]; items: PlayItem[]; fps: number;
  onMenu: (e: RMouseEvent<HTMLElement>) => void;
}) {
  const LANE_H = useLaneH();
  const box = useRef<HTMLDivElement>(null);
  const seen = useSeen(box);
  const { start: t0, end: t1 } = bedSpan(items, bed, fps);
  const left = timeX(lay, t0);
  const width = Math.max(4, timeX(lay, t1) - left);
  const info = usePeaks(bed.exists ? { ep, path: bed.path, bins: 1 } : null, seen);
  const fileSecs = info?.ok ? info.data.duration : null;
  const pps = width / Math.max(0.01, t1 - t0);
  const q = bed.exists && fileSecs ? { ep, path: bed.path, bins: binsFor(fileSecs, pps), start: 0, end: fileSecs } : null;
  const peaks = usePeaks(q, seen && fileSecs != null);
  const own = bedSettings(mix, bed.place);
  const loopW = fileSecs ? Math.max(1, fileSecs * pps) : width;
  const title = [
    `${bed.label}'s ambience bed · ${bed.path}${bed.exists ? "" : " (not made yet: open its ref to make it)"}`,
    `under ${bed.shots.length} shot${bed.shots.length === 1 ? "" : "s"}: ${bed.shots[0]} to ${bed.shots[bed.shots.length - 1]} · looped, crossfaded into the next place's`,
    bed.words ? `“${bed.words}”` : "",
    [own.gain_db ? `${own.gain_db > 0 ? "+" : ""}${own.gain_db} dB` : "", own.mute ? "muted" : ""].filter(Boolean).join(" · "),
    "laid from the cut and the series config: it follows the shots · right-click: level, mute, its ref · double-click: its ref",
  ].filter(Boolean).join("\n");
  return (
    <div ref={box} className={`h3-snd-item h3-snd-ambience h3-snd-bed${bed.exists ? "" : " h3-snd-bed-missing"}${own.mute ? " h3-snd-silent" : ""}`}
      style={{ left, width }} title={title}
      onClick={(e) => e.stopPropagation()}
      onDoubleClick={(e) => {
        e.stopPropagation();
        openBedRef(bed.place);
      }}
      onContextMenu={(e) => {
        e.preventDefault();
        e.stopPropagation();
        onMenu(e);
      }}>
      {q && peaks?.ok && Array.from({ length: Math.min(200, Math.ceil(width / loopW)) }, (_, k) => (
        <div key={k} style={{ position: "absolute", left: k * loopW, top: 0 }}>
          <PeaksCanvas peaks={peaks.data.peaks} width={Math.max(1, Math.min(loopW, width - k * loopW))} height={LANE_H - 6} />
        </div>
      ))}
      {width > 30 && <span className="h3-snd-label"><i className="pi pi-cloud" /> {bed.label}{own.gain_db ? ` ${own.gain_db > 0 ? "+" : ""}${own.gain_db} dB` : ""}</span>}
    </div>
  );
});

/** A bed's menu: the place's level (one edit on Apply or Enter), mute, and its ref. */
function BedMenu({ pop, mix, onClose }: { pop: BedPop; mix: Mix; onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  const own = bedSettings(mix, pop.bed.place);
  const [gain, setGain] = useState(String(own.gain_db));
  const [pos, setPos] = useState({ left: pop.x, top: pop.y });
  useLayoutEffect(() => {
    const r = ref.current?.getBoundingClientRect();
    if (r) setPos(onScreen(pop.x, pop.y, r));
  }, [pop]);
  useEffect(() => {
    const down = (e: Event) => ref.current && !ref.current.contains(e.target as Node) && onClose();
    const key = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.stopPropagation();
      onClose();
    };
    window.addEventListener("pointerdown", down, true);
    window.addEventListener("keydown", key, true);
    return () => {
      window.removeEventListener("pointerdown", down, true);
      window.removeEventListener("keydown", key, true);
    };
  }, [onClose]);
  const place = pop.bed.place;
  const apply = () => {
    void setMixBed(place, { gain_db: clampDb(Number(gain)) }, `Change ${pop.bed.label}'s ambience level`);
    onClose();
  };
  return (
    <div ref={ref} className="h3-menu h3-snd-pop" style={pos} onClick={(e) => e.stopPropagation()} onPointerDown={(e) => e.stopPropagation()}
      onKeyDown={(e) => {
        e.stopPropagation();
        if (e.key === "Enter") apply();
      }}>
      <div className="h3-menu-head">{pop.bed.label} · ambience bed · {pop.bed.shots[0]} to {pop.bed.shots[pop.bed.shots.length - 1]}</div>
      <label className="h3-snd-field" title="The place's level in this pass's mix, on the Ambience fader (every run of this place)">
        <span>Level dB</span>
        <input className="h3-in" autoFocus type="number" step={0.5} min={GAIN_MIN} max={GAIN_MAX} value={gain} onChange={(e) => setGain(e.target.value)} />
      </label>
      <button title={own.mute ? "Hear this place's bed again" : "Silence this place's bed (every run of it) in this pass's mix"}
        onClick={() => {
          void setMixBed(place, { mute: !own.mute }, `${own.mute ? "Unmute" : "Mute"} ${pop.bed.label}'s ambience`);
          onClose();
        }}>
        <i className={own.mute ? "pi pi-volume-up" : "pi pi-volume-off"} /> {own.mute ? "Unmute this place" : "Mute this place"}
      </button>
      <button title="The Refs tab's Ambience section: its words, its takes, render again, pick another"
        onClick={() => {
          onClose();
          openBedRef(place);
        }}>
        <i className="pi pi-cloud" /> Open its ref…
      </button>
      <div className="h3-row" style={{ gap: 6, padding: "4px 8px" }}>
        <button className="h3-btn h3-primary" style={{ width: "auto" }} onClick={apply}>Apply</button>
      </div>
    </div>
  );
}

/**
 * A shot's picked effects at its clip: laid by the server from the cut and the mix's `fx`,
 * so it can't be moved (it follows the clip and its trims); its waveform from the clip's
 * first frame of the take, the shot and the model, a stale mark when the cut's picture has
 * changed under it (left out of the mix unless kept). Its edges drag its own trims (the
 * trimmed ends hatched and silent, the block where it was), its fades drawn at the kept
 * span's edges, its gain line and points as an item's. Right-click: level, trims, fades,
 * reset, mute, keep, its takes, make again.
 */
const FxBlock = memo(function FxBlock({ ep, fx, mix, lay, items, fps, onMenu, onTrim, onPointDown, onAddPoint, onPointMenu, onFade, fading }: {
  ep: string; fx: MixFx; mix: Mix; lay: Lay[]; items: PlayItem[]; fps: number;
  /** a fade handle picked up */
  onFade: (e: RPointerEvent<Element>, g: FadeGrab) => void;
  /** its fade being dragged (that end) */
  fading: "in" | "out" | null;
  onMenu: (e: RMouseEvent<HTMLElement>) => void;
  /** an edge picked up: its trim */
  onTrim: (e: RPointerEvent<HTMLElement>, fx: MixFx, side: "in" | "out") => void;
  /** a volume point picked up (`i`: its index in the shot's effects' points) */
  onPointDown: (e: RPointerEvent<Element>, fx: MixFx, i: number) => void;
  /** a double-click on the gain line: a point there */
  onAddPoint: (e: RMouseEvent<HTMLElement>, fx: MixFx) => void;
  onPointMenu: (fx: MixFx, i: number) => void;
}) {
  const LANE_H = useLaneH();
  const BLOCK_H = LANE_H - 6;
  const box = useRef<HTMLDivElement>(null);
  const seen = useSeen(box);
  const { start: t0, end: t1 } = fxSpan(items, fx, fps);
  const left = timeX(lay, t0);
  const width = Math.max(4, timeX(lay, t1) - left);
  const pps = width / Math.max(0.01, t1 - t0);
  const from = fx.in.frame / (fps || 24);
  const q = fx.exists ? { ep, path: fx.path, bins: binsFor(t1 - t0, pps), start: from, end: from + (t1 - t0) } : null;
  const peaks = usePeaks(q, seen);
  const own = fxSettings(mix, fx.shot);
  const heard = fxHeard(mix, fx);
  const stale = !!fx.stale;
  // what's heard: the clip less its trims (the block keeps its place; the trimmed ends are drawn hatched, silent)
  const kept = fxKept(items, fx, mix, fps);
  const kx0 = Math.min(width, Math.max(0, timeX(lay, Math.min(t1, kept.start)) - left));
  const kx1 = Math.max(kx0, Math.min(width, timeX(lay, Math.max(kept.start, Math.min(t1, kept.end))) - left));
  const fadeW = (frames: number) => (frames ? Math.min(kx1 - kx0, (frames / (fps || 24)) * pps) : 0);
  const pts = own ? timedPoints(items, own, fps).map((p) => ({ ...p, x: timeX(lay, p.t) - left })) : [];
  const lineY = (x: number) => dbY(pointsDb(pts.map((p) => ({ t: p.x, db: p.db })), x), BLOCK_H);
  const title = [
    `${fx.shot}'s effects · ${tn(fx.take)} on ${fx.model || "?"} · ${fx.path}${fx.exists ? "" : " (not there)"}`,
    stale ? `stale: ${fx.stale}. ${own?.keep_stale ? "Kept as it is: it plays." : "Left out of the mix until made again, or kept as it is."}` : "",
    [own?.gain_db ? `${own.gain_db > 0 ? "+" : ""}${own.gain_db} dB` : "", own?.mute ? "muted" : "",
     own?.trim_in ? `head trimmed ${framesLabel(own.trim_in, fps)}` : "", own?.trim_out ? `tail trimmed ${framesLabel(own.trim_out, fps)}` : "",
     own?.fade_in ? `fade in ${framesLabel(own.fade_in, fps)}` : "", own?.fade_out ? `fade out ${framesLabel(own.fade_out, fps)}` : "",
     own?.points.length ? `${own.points.length} level points` : ""].filter(Boolean).join(" · "),
    "made from the take the cut plays; laid at its clip, trimmed with it · drag an edge: trim it (the block stays put, what's trimmed is silent) · right-click: level, fades, trims, mute, its takes, make again",
    "the line: its volume points (dB on its level) · double-click on the line: a point · drag a point: up and down its dB, along its frame · right-click a point: delete it",
    "the white squares at its top corners: its fades, dragged in (at the edges of what's heard)",
  ].filter(Boolean).join("\n");
  return (
    <div ref={box} className={`h3-snd-item h3-snd-effects h3-snd-fx${heard ? "" : " h3-snd-silent"}${stale ? " h3-snd-fx-stale" : ""}`}
      style={{ left, width }} title={title}
      onClick={(e) => e.stopPropagation()}
      onDoubleClick={(e) => {
        e.stopPropagation();
        const r = e.currentTarget.getBoundingClientRect();
        const x = e.clientX - r.left - 1;
        if (own && x >= kx0 && x <= kx1 && Math.abs(e.clientY - r.top - 1 - lineY(x)) <= LINE_HIT) onAddPoint(e, fx);
      }}
      onContextMenu={(e) => {
        e.preventDefault();
        e.stopPropagation();
        onMenu(e);
      }}>
      {q && peaks?.ok && <PeaksCanvas peaks={peaks.data.peaks} width={width} height={LANE_H - 6} />}
      {kx0 > 0 && <div className="h3-snd-fx-cut h3-l" style={{ left: 0, width: kx0 }} data-trim="in" />}
      {kx1 < width && <div className="h3-snd-fx-cut h3-r" style={{ left: kx1, width: width - kx1 }} data-trim="out" />}
      {own && fadeW(own.fade_in) > 0 && <div className="h3-snd-fade h3-l" style={{ left: kx0, width: fadeW(own.fade_in) }} />}
      {own && fadeW(own.fade_out) > 0 && <div className="h3-snd-fade h3-r" style={{ left: kx1 - fadeW(own.fade_out), right: "auto", width: fadeW(own.fade_out) }} />}
      {own && (
        <GainLine width={width} x0={kx0} x1={kx1} pts={pts} points={own.points}
          onPointDown={(e, i) => onPointDown(e, fx, i)} onPointMenu={(i) => onPointMenu(fx, i)} />
      )}
      {own && (
        <FadeHandles name={`${fx.shot}'s effects`} x0={kx0} x1={kx1} wIn={fadeW(own.fade_in)} wOut={fadeW(own.fade_out)} fadeIn={own.fade_in} fadeOut={own.fade_out}
          fps={fps} active={fading} onDown={(e, side) => onFade(e, {
            of: { fx: fx.shot }, side, frames: side === "in" ? own.fade_in : own.fade_out,
            per: (fps || 24) / Math.max(0.01, pps), max: Math.max(0, Math.round((kept.end - kept.start) * (fps || 24))),
          })} />
      )}
      {width > 30 && (
        <span className="h3-snd-label">
          {stale && <i className="pi pi-exclamation-triangle" />} {fx.shot} · {fx.model.replace(/_foley$/, "")}{own?.gain_db ? ` ${own.gain_db > 0 ? "+" : ""}${own.gain_db} dB` : ""}
        </span>
      )}
      {own && (
        <>
          <div className="h3-trim-h h3-l" style={{ left: kx0 }} title="Drag: trim its head (the block stays put; what's trimmed is silent)" onPointerDown={(e) => onTrim(e, fx, "in")} />
          <div className="h3-trim-h h3-r" style={{ left: Math.max(0, kx1 - 7), right: "auto" }} title="Drag: trim its tail (the block stays put; what's trimmed is silent)" onPointerDown={(e) => onTrim(e, fx, "out")} />
        </>
      )}
    </div>
  );
});

/** A shot's effects menu: its level (Apply or Enter), mute, keep as it is when stale, its takes
 * (fetched when it opens: play, pick) and make again on a model. */
function FxMenu({ ep, pop, mix, onClose }: { ep: string; pop: FxPop; mix: Mix; onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  const shot = pop.fx.shot;
  const own = fxSettings(mix, shot);
  const [gain, setGain] = useState(String(own?.gain_db ?? 0));
  // its trims and fades, frames (Apply or Enter, with the level: one edit)
  const [shape, setShape] = useState(() => ({
    trim_in: String(own?.trim_in ?? 0), trim_out: String(own?.trim_out ?? 0), fade_in: String(own?.fade_in ?? 0), fade_out: String(own?.fade_out ?? 0),
  }));
  const shaped = !!own && (own.trim_in > 0 || own.trim_out > 0 || own.fade_in > 0 || own.fade_out > 0 || own.points.length > 0);
  const fps = useApp((s) => (s.ep ? s.status[statusKey(s.ep, s.pass)]?.fps : 0) || 24);
  const [pos, setPos] = useState({ left: pop.x, top: pop.y });
  const [info, setInfo] = useState<FxShot | null>(null);
  const [why, setWhy] = useState<string | null>(null);
  const [model, setModel] = useState<string>(pop.fx.model || "");
  const [playing, setPlaying] = useState<number | null>(null);
  const audio = useRef<HTMLAudioElement | null>(null);
  const pass = useApp((s) => s.pass);
  const { list } = useTargets();
  const models = (list?.targets ?? []).filter((t) => t.kind === "foley");
  useLayoutEffect(() => {
    const r = ref.current?.getBoundingClientRect();
    if (r) setPos(onScreen(pop.x, pop.y, r));
  }, [pop, info]);
  // the shot's takes, fetched when the menu opens and again as one lands
  useEffect(() => {
    let live = true;
    const load = () => {
      const fn = api().fxTakes;
      if (!fn) return;
      void fn(ep, pass, shot).then((r) => live && setInfo(r)).catch((e) => live && setWhy(String((e as Error)?.message ?? e)));
    };
    load();
    const off = onFxEvent((d) => d.shot === shot && load());
    return () => {
      live = false;
      off();
      audio.current?.pause();
    };
  }, [ep, pass, shot]);
  useEffect(() => {
    const down = (e: Event) => ref.current && !ref.current.contains(e.target as Node) && onClose();
    const key = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.stopPropagation();
      onClose();
    };
    window.addEventListener("pointerdown", down, true);
    window.addEventListener("keydown", key, true);
    return () => {
      window.removeEventListener("pointerdown", down, true);
      window.removeEventListener("keydown", key, true);
    };
  }, [onClose]);
  const apply = () => {
    const n = (v: string) => Math.max(0, Math.round(Number(v) || 0));
    // the trims kept a frame clear of each other on the clip (as a drag keeps them)
    const frames = Math.max(1, Math.round((pop.fx.end - pop.fx.start) * fps));
    const trim_in = Math.min(n(shape.trim_in), frames - 1);
    const trim_out = Math.min(n(shape.trim_out), frames - 1 - trim_in);
    const patch = { gain_db: clampDb(Number(gain)), trim_in, trim_out, fade_in: n(shape.fade_in), fade_out: n(shape.fade_out) };
    const onlyLevel = own && trim_in === own.trim_in && trim_out === own.trim_out && patch.fade_in === own.fade_in && patch.fade_out === own.fade_out;
    void setMixFx(shot, patch, onlyLevel ? `Change ${shot}'s effects level` : `Change ${shot}'s effects`);
    onClose();
  };
  const frameField = (label: string, key: keyof typeof shape, title: string) => (
    <label className="h3-snd-field" title={`${title} (${framesLabel(Math.max(0, Math.round(Number(shape[key]) || 0)), fps)})`}>
      <span>{label}</span>
      <input className="h3-in" type="number" min={0} max={2400} step={1} data-fx-field={key} value={shape[key]} onChange={(e) => setShape({ ...shape, [key]: e.target.value })} />
    </label>
  );
  const play = (t: FxTake) => {
    const a = audio.current ?? (audio.current = new Audio());
    if (playing === t.take) {
      a.pause();
      setPlaying(null);
      return;
    }
    a.src = api().fileUrl(ep, t.path);
    a.onended = () => setPlaying(null);
    void a.play().catch(() => setPlaying(null));
    setPlaying(t.take);
  };
  return (
    <div ref={ref} className="h3-menu h3-snd-pop h3-snd-fxmenu" style={pos} onClick={(e) => e.stopPropagation()} onPointerDown={(e) => e.stopPropagation()}
      onKeyDown={(e) => {
        e.stopPropagation();
        if (e.key === "Enter" && (e.target as HTMLElement).tagName === "INPUT") apply();
      }}>
      <div className="h3-menu-head">{shot} · effects · {tn(pop.fx.take)} on {pop.fx.model || "?"}</div>
      {pop.fx.stale && (
        <div className="h3-muted" style={{ padding: "2px 8px", maxWidth: 320 }}>
          <i className="pi pi-exclamation-triangle" /> Stale: {pop.fx.stale}. {own?.keep_stale ? "Kept as it is." : "Left out of the mix."}
        </div>
      )}
      <label className="h3-snd-field" title="The shot's effects level in this pass's mix, on the Effects fader">
        <span>Level dB</span>
        <input className="h3-in" autoFocus type="number" step={0.5} min={GAIN_MIN} max={GAIN_MAX} value={gain} onChange={(e) => setGain(e.target.value)} />
      </label>
      {frameField("Trim head", "trim_in", "Frames silent from the clip's start: the block stays where it is, only less of it is heard (or drag its left edge)")}
      {frameField("Trim tail", "trim_out", "Frames silent before the clip's end (voices creeping in at the end): the block stays where it is (or drag its right edge)")}
      {frameField("Fade in", "fade_in", "Frames it fades in over, from where it's heard")}
      {frameField("Fade out", "fade_out", "Frames it fades out over, to where it stops")}
      {shaped && (
        <button title="Its whole clip heard again at its level: the trims, fades and volume points taken out (its level and mute stay)"
          onClick={() => {
            void resetMixFx(shot);
            onClose();
          }}>
          <i className="pi pi-eraser" /> Reset trims and levels
        </button>
      )}
      <button title={own?.mute ? "Hear the shot's effects again" : "Silence the shot's effects in this pass's mix"}
        onClick={() => {
          void setMixFx(shot, { mute: !own?.mute }, `${own?.mute ? "Unmute" : "Mute"} ${shot}'s effects`);
          onClose();
        }}>
        <i className={own?.mute ? "pi pi-volume-up" : "pi pi-volume-off"} /> {own?.mute ? "Unmute" : "Mute"}
      </button>
      {pop.fx.stale && (
        <button title={own?.keep_stale ? "Leave them out of the mix while they don't match the picture" : "Play them though the picture changed under them"}
          onClick={() => {
            void setMixFx(shot, { keep_stale: !own?.keep_stale }, own?.keep_stale ? `Leave ${shot}'s stale effects out` : `Keep ${shot}'s effects as they are`);
            onClose();
          }}>
          <i className={own?.keep_stale ? "pi pi-times" : "pi pi-check"} /> {own?.keep_stale ? "Leave out while stale" : "Keep as it is"}
        </button>
      )}
      <button title="Take the shot's effects out of this pass's mix (its takes are kept)"
        onClick={() => {
          void pickMixFx(shot, null);
          onClose();
        }}>
        <i className="pi pi-times" /> No effects for {shot}
      </button>
      <div className="h3-menu-sep" />
      <div className="h3-menu-head">Its takes{info ? ` · the cut plays ${info.cut_take ? tn(info.cut_take.take) : "nothing"}` : ""}</div>
      {!info && !why && <div className="h3-muted" style={{ padding: "2px 8px" }}>…</div>}
      {why && <div className="h3-muted" style={{ padding: "2px 8px" }}>{why}</div>}
      {info?.takes.map((t) => (
        <div key={t.take} className="h3-row h3-snd-fxtake" style={{ gap: 4, padding: "1px 8px" }}
          title={[t.prompt ?? "", t.stale ? `stale: ${t.stale}` : "", t.error ?? ""].filter(Boolean).join("\n")}>
          <button style={{ width: "auto" }} disabled={t.status !== "ok"} onClick={() => play(t)} title="Hear it alone">
            <i className={`pi ${playing === t.take ? "pi-pause" : "pi-play"}`} />
          </button>
          <span className="h3-mono">{tn(t.take)}</span>
          <span className="h3-muted">{t.target.replace(/_foley$/, "")}</span>
          {t.status !== "ok" && <span className="h3-muted">{t.status}</span>}
          {t.stale && <i className="pi pi-exclamation-triangle" title={`stale: ${t.stale}`} />}
          <span style={{ flex: 1 }} />
          {t.picked ? <span className="h3-muted">in the mix</span> : (
            <button style={{ width: "auto" }} disabled={t.status !== "ok"} title="Play this take in the mix"
              onClick={() => {
                void pickMixFx(shot, t.take);
                onClose();
              }}>Pick</button>
          )}
        </div>
      ))}
      <div className="h3-menu-sep" />
      <div className="h3-row" style={{ gap: 6, padding: "4px 8px" }}>
        <select className="h3-in" value={model} onChange={(e) => setModel(e.target.value)} title="The model the effects are made on">
          {models.length === 0 && <option value={model}>{model || "the default"}</option>}
          {models.map((t) => <option key={t.id} value={t.id}>{t.short ?? t.label}</option>)}
        </select>
        <button className="h3-btn" style={{ width: "auto" }} title="A new take from the frames of the take the cut plays now"
          onClick={() => {
            void makeEffects([shot], model || null);
            onClose();
          }}>
          <i className="pi pi-refresh" /> Make again
        </button>
      </div>
      <div className="h3-row" style={{ gap: 6, padding: "4px 8px" }}>
        <button className="h3-btn h3-primary" style={{ width: "auto" }} onClick={apply}>Apply</button>
      </div>
    </div>
  );
}

/** An item's or a hit's settings, at the pointer: Enter or Apply saves (one edit), Esc closes. */
function MixPopover({ pop, mix, fps, onClose }: { pop: Pop; mix: Mix; fps: number; onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  const item = pop.kind === "item" ? mix.items?.find((x) => x.id === pop.id) : undefined;
  const hit = pop.kind === "hit" ? mix.hits?.find((x) => x.id === pop.id) : undefined;
  const [f, setF] = useState(() => ({
    label: item?.label ?? hit?.name ?? "",
    gain: String(item?.gain_db ?? 0),
    fadeIn: String(item?.fade_in ?? 0),
    fadeOut: String(item?.fade_out ?? 0),
    loop: !!item?.loop,
    kind: (hit?.kind ?? "accent") as HitKind,
    must: hit?.must !== false,
  }));
  const [pos, setPos] = useState({ left: pop.x, top: pop.y });
  useLayoutEffect(() => {
    const r = ref.current?.getBoundingClientRect();
    if (r) setPos(onScreen(pop.x, pop.y, r));
  }, [pop]);
  useEffect(() => {
    const down = (e: Event) => ref.current && !ref.current.contains(e.target as Node) && onClose();
    const key = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.stopPropagation();
      onClose();
    };
    window.addEventListener("pointerdown", down, true);
    window.addEventListener("keydown", key, true);
    return () => {
      window.removeEventListener("pointerdown", down, true);
      window.removeEventListener("keydown", key, true);
    };
  }, [onClose]);
  if (!item && !hit) return null;
  const frames = (s: string) => Math.max(0, Math.round(Number(s) || 0));
  const apply = () => {
    if (item) {
      void setMixItem(item.id, {
        label: f.label, gain_db: clampDb(Number(f.gain)), fade_in: frames(f.fadeIn), fade_out: frames(f.fadeOut), loop: f.loop,
      }, `Change ${item.id}`);
    } else if (hit) {
      void setMixHit(hit.id, { name: f.label, kind: f.kind, must: f.must }, `Change hit ${hit.id}`);
    }
    onClose();
  };
  const field = (label: string, el: JSX.Element, title?: string) => (
    <label className="h3-snd-field" title={title}><span>{label}</span>{el}</label>
  );
  return (
    <div ref={ref} className="h3-menu h3-snd-pop" style={pos} onClick={(e) => e.stopPropagation()} onPointerDown={(e) => e.stopPropagation()}
      onKeyDown={(e) => {
        e.stopPropagation();
        if (e.key === "Enter") apply();
      }}>
      <div className="h3-menu-head">
        {item ? `${item.id} · ${fileName(item.path)}` : `hit ${hit!.id} · ${hit!.at.shot} frame ${hit!.at.frame}`}
      </div>
      {field(item ? "Label" : "Name", <input className="h3-in" autoFocus value={f.label} onChange={(e) => setF({ ...f, label: e.target.value })} />)}
      {item && (
        <>
          {field("Gain dB", <input className="h3-in" type="number" step={0.5} min={GAIN_MIN} max={GAIN_MAX} value={f.gain} onChange={(e) => setF({ ...f, gain: e.target.value })} />)}
          {field("Fade in", <input className="h3-in" type="number" min={0} max={2400} value={f.fadeIn} onChange={(e) => setF({ ...f, fadeIn: e.target.value })} />, `frames (${framesLabel(frames(f.fadeIn), fps)})`)}
          {field("Fade out", <input className="h3-in" type="number" min={0} max={2400} value={f.fadeOut} onChange={(e) => setF({ ...f, fadeOut: e.target.value })} />, `frames (${framesLabel(frames(f.fadeOut), fps)})`)}
          {field("Loop", <input type="checkbox" checked={f.loop} onChange={(e) => setF({ ...f, loop: e.target.checked })} />, "Play the file again, crossfaded, until its out")}
          {field("Plays in the mix", <input type="checkbox" data-item-plays={item.id} checked={!item.mute} onChange={(e) => void setMixItemMute(item.id, !e.target.checked)} />,
            "Untick: silent where it is (the render, its stem, the loudness, Play all), kept to hear again; saved at once (undo: Ctrl+Z)")}
          {field("Track", (
            <select className="h3-in" value={item.track} onChange={(e) => {
              void moveItemToTrack(item.id, e.target.value);
              onClose();
            }}>
              {trackList(mix).map((t) => <option key={t.id} value={t.id}>{t.label}{t.label !== TRACK_LABEL[t.kind] ? ` (${t.kind})` : ""}</option>)}
            </select>
          ), "Move it to another lane (or drag it up or down there): that track's fader, ducking and stem")}
          {!!item.points?.length && (
            <button title={`Its ${item.points.length} volume point${item.points.length === 1 ? "" : "s"} taken out: it plays at its gain throughout`}
              onClick={() => {
                void clearMixPoints(item.id);
                onClose();
              }}>
              <i className="pi pi-eraser" /> Clear the volume points
            </button>
          )}
        </>
      )}
      {hit && (
        <>
          {field("Kind", (
            <select className="h3-in" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value as HitKind })}>
              {HIT_KINDS.map((k) => <option key={k} value={k} title={HIT_KIND_TITLE[k]}>{k}</option>)}
            </select>
          ), HIT_KIND_TITLE[f.kind])}
          {field("Must land", <input type="checkbox" checked={f.must} onChange={(e) => setF({ ...f, must: e.target.checked })} />,
            "Off: it may miss when one tempo can't land every hit")}
        </>
      )}
      <div className="h3-row" style={{ gap: 6, padding: "4px 8px" }}>
        <button className="h3-btn h3-primary" style={{ width: "auto" }} onClick={apply}>Apply</button>
        <span className="h3-grow" />
        <button className="h3-btn" style={{ width: "auto" }} onClick={() => {
          void (item ? deleteMixItem(item.id) : deleteMixHit(hit!.id));
          onClose();
        }}><i className="pi pi-trash" /> Delete</button>
      </div>
    </div>
  );
}

/** A lane's menu at the pointer (kept on screen: the lanes sit at the window's foot): a sound
 * file from this computer onto it; on music and hits, a new cue; on dialogue, the shot's own
 * sound (its Sound card, Replace audio); on effects and ambience, what will make them. */
/** One sound the take picker offers: a take of the shot, a dub track, a line's take. */
type TakeSound = { file: string; label: string; kind: "take" | "dub" | "line" };

/** What a shot's sound sources offer to lay on a lane (GET /seriesmith/dubs, finished ones only). */
function takeSounds(src: DubSources): TakeSound[] {
  const out: TakeSound[] = [];
  for (const t of src.takes) if (t.status === "ok" && t.file) out.push({ file: t.file, label: `${src.shot} ${tn(t.take)}${t.pass === "proxy" ? " (proxy)" : ""}`, kind: "take" });
  for (const d of src.dubs) if (d.status === "ok" && d.file) out.push({ file: d.file, label: `${src.shot} dub track ${tn(d.take)}`, kind: "dub" });
  for (const ln of src.lines ?? []) for (const t of ln.takes) if (t.file) out.push({ file: t.file, label: `${src.shot} ${ln.name || ln.who} line ${tn(t.take)}`, kind: "line" });
  return out;
}

/**
 * "Add a take's sound here…": a shot's take, dub track or line take laid on the lane as an item
 * of its own, so it moves, trims and fades as a dropped file does (a J or L cut, a held picture's
 * voice slid). The shot's own clip gets it in sync (at its first frame, from its trim); another
 * shot's sound goes where the lane was right-clicked. Its sources are fetched as it opens and when
 * the shot changes. By default the shot's own sound is silenced in the cut, so it isn't heard twice.
 */
function TakeSoundMenu({ ep, st, pop, onClose }: { ep: string; st: EpisodeStatus; pop: TakePop; onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  const [pos, setPos] = useState({ left: pop.x, top: pop.y });
  useLayoutEffect(() => {
    const r = ref.current?.getBoundingClientRect();
    if (r) setPos(onScreen(pop.x, pop.y, r));
  }, [pop]);
  useEffect(() => {
    const down = (e: Event) => ref.current && !ref.current.contains(e.target as Node) && onClose();
    const key = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.stopPropagation();
      onClose();
    };
    window.addEventListener("pointerdown", down, true);
    window.addEventListener("keydown", key, true);
    return () => {
      window.removeEventListener("pointerdown", down, true);
      window.removeEventListener("keydown", key, true);
    };
  }, [onClose]);
  const inCut = st.shots.filter((s) => s.cut.take != null && !s.cut.out);
  const [shot, setShot] = useState(pop.at.shot);
  const [src, setSrc] = useState<DubSources | null>(null);
  const [err, setErr] = useState("");
  const [file, setFile] = useState<string | null>(null);
  const s = st.shots.find((x) => x.shot === shot);
  const own = shot === pop.at.shot;
  const [silence, setSilence] = useState(true);
  useEffect(() => {
    let live = true;
    setSrc(null);
    setErr("");
    setFile(null);
    api().dubs(ep, shot).then((d) => {
      if (!live) return;
      setSrc(d);
      const list = takeSounds(d);
      // what the clip plays now, else the cut's take, else the newest
      const cutTake = list.find((o) => o.kind === "take" && s?.cut.take != null && o.file.endsWith(`_${tn(s.cut.take)}.mp4`));
      setFile((list.find((o) => o.file === s?.cut.audio_file) ?? cutTake ?? list[list.length - 1])?.file ?? null);
    }, (e) => live && setErr(errText(e)));
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ep, shot]);
  const list = src ? takeSounds(src) : [];
  const picked = list.find((o) => o.file === file) ?? null;
  const fps = s?.cut.fps || 24;
  const trim = s?.cut.trim_in ?? 0;
  const lane = labelOf(currentMix()?.mix, pop.track);
  const add = () => {
    if (!picked) return;
    // its own clip: from the clip's first frame, a take from where the clip's trim starts it (in
    // sync); the sound the clip plays now as the cut plays it (its start); else from its start
    const cutAudio = s?.cut.audio && s.cut.audio.source !== "none" ? s.cut.audio : null;
    const at = own ? { shot, frame: trim } : pop.at;
    const offset = !own ? 0 : picked.kind === "take" ? trim / fps : picked.file === s?.cut.audio_file ? cutAudio?.start ?? 0 : 0;
    onClose();
    void layTakeSound(pop.track, at, picked.file, picked.label, offset, silence && s?.cut.take != null ? shot : null);
  };
  return (
    <div ref={ref} className="h3-menu h3-snd-pop h3-snd-takepop" style={pos} onClick={(e) => e.stopPropagation()} onPointerDown={(e) => e.stopPropagation()}>
      <div className="h3-menu-head">A take's sound on {lane} · {own ? `in sync with ${shot}` : `from ${pop.at.shot} frame ${pop.at.frame}`}</div>
      <div className="h3-col" style={{ gap: 6, padding: "4px 8px 6px" }}>
        <label className="h3-snd-field">
          <span>Shot</span>
          <select className="h3-in" value={shot} onChange={(e) => setShot(e.target.value)} aria-label="The shot whose sound">
            {!inCut.some((x) => x.shot === shot) && <option value={shot}>{shot}</option>}
            {inCut.map((x) => <option key={x.shot} value={x.shot}>{x.shot}{x.shot === pop.at.shot ? " (here)" : ""}</option>)}
          </select>
        </label>
        <label className="h3-snd-field">
          <span>Sound</span>
          <select className="h3-in" value={file ?? ""} disabled={!list.length} onChange={(e) => setFile(e.target.value)} aria-label="Which take, dub track or line">
            {!src && !err && <option value="">loading…</option>}
            {src && !list.length && <option value="">no finished takes</option>}
            {list.map((o) => <option key={o.file} value={o.file}>{o.label}{o.file === s?.cut.audio_file || (o.kind === "take" && o.file.endsWith(`_${tn(s?.cut.take ?? 0)}.mp4`) && !s?.cut.audio_file) ? " (the cut plays it)" : ""}</option>)}
          </select>
        </label>
        {err && <span className="h3-small" style={{ color: "var(--h3-error)" }}>{err}</span>}
        {s?.cut.take != null && (
          <label className="h3-row" style={{ gap: 6 }} title={`${shot}'s clip plays nothing of its own in the cut (its audio source set to silent), so this sound isn't heard twice. Sound… › Replace audio gives it back.`}>
            <input type="checkbox" checked={silence} onChange={(e) => setSilence(e.target.checked)} />
            <span>Silence {shot}'s own sound in the cut</span>
          </label>
        )}
        <span className="h3-small h3-muted">A block of its own: drag it to slide it against the picture, drag an edge to trim it.</span>
        <span className="h3-row" style={{ gap: 6, justifyContent: "flex-end" }}>
          <button className="h3-btn" onClick={onClose}>Cancel</button>
          <button className="h3-btn h3-primary" disabled={!picked} onClick={add}>Add</button>
        </span>
      </div>
    </div>
  );
}

function LaneMenu({ menu, items, fps, onRegion, onTake, onClose }: {
  menu: LaneMenu; items: PlayItem[]; fps: number;
  /** "Add a take's sound here…" picked: its picker, on this lane from here */
  onTake: (track: MixTrack, at: Anchor) => void;
  /** a duck region's menu opened (`i`: its index), at the pointer */
  onRegion: (i: number, x: number, y: number) => void;
  onClose: () => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  // a mix fetched from an older server (the page loaded before it restarted) has no places for
  // the Ambience lane's bed items: fetched again as the menu opens
  useEffect(() => {
    const m = currentMix();
    if (m && !m.places) void loadMix();
  }, []);
  const multi = useApp((s) => s.multi);
  const [pos, setPos] = useState({ left: menu.x, top: menu.y });
  useLayoutEffect(() => {
    const r = ref.current?.getBoundingClientRect();
    if (r) setPos(onScreen(menu.x, menu.y, r));
  }, [menu]);
  useEffect(() => {
    const down = (e: Event) => ref.current && !ref.current.contains(e.target as Node) && onClose();
    const key = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.stopPropagation();
      onClose();
    };
    window.addEventListener("pointerdown", down, true);
    window.addEventListener("keydown", key, true);
    return () => {
      window.removeEventListener("pointerdown", down, true);
      window.removeEventListener("keydown", key, true);
    };
  }, [onClose]);
  const over = multi.length > 1;
  const at = menu.at;
  const track = menu.track;
  const lanesRes = useApp((s) => currentMix(s));
  const lanesMix = lanesRes?.mix;
  const kind = track ? kindOf(lanesMix, track) : null;
  const { list: targets } = useTargets();
  // the shots it acts on: the selection when the clip under the pointer is one of several, else that clip
  const shots = at ? (over && multi.includes(at.shot) ? multi : [at.shot]) : [];
  const many = shots.length > 1 ? ` (${shots.length} shots)` : "";
  const fxModels = (targets?.targets ?? []).filter((t) => t.kind === "foley");
  const fxDefault = targets?.default?.foley ?? "h3_foley";
  const noVoice = dubTrackBlock(targets);
  const name = track ? labelOf(lanesMix, track) : "Hits";
  const run = (fn: () => void) => () => {
    onClose();
    fn();
  };
  return (
    <div ref={ref} className="h3-menu h3-snd-pop" style={pos} onClick={(e) => e.stopPropagation()} onPointerDown={(e) => e.stopPropagation()}>
      <div className="h3-menu-head">{name} · {at ? `${at.shot} frame ${at.frame}` : "outside the cut"} · {store.get().pass}</div>
      {(kind === "music" || !track) && (
        <button disabled={!over && !at} title="A cue: its sections, arc and takes in the cue window, written to the hits in its span"
          onClick={run(() => void newCue(at))}>
          <i className="pi pi-volume-up" /> {over ? `New cue over the ${multi.length} shots selected…` : `New cue here (to the end of ${at?.shot ?? "the shot"})…`}
        </button>
      )}
      {track === "dialogue" && at && (
        <>
          <button title={`How ${at.shot}'s sound is made: generate, clone, or dub a track (its voices and dub tracks)`} onClick={run(() => openSound([at.shot]))}>
            <i className="pi pi-microphone" /> {at.shot}'s sound…
          </button>
          <button title={noVoice ?? "Queue a dub track now: the shot rendered for its sound only, its voices cloned; pick it in Sound… to dub the shot with"}
            onClick={run(() => generateDubTracks(shots))}>
            <i className={noVoice ? "pi pi-exclamation-triangle" : "pi pi-microphone"} /> Generate a dub track{many}
          </button>
          <button title={`${at.shot}'s picture with another take's (or a file's) sound under it`} onClick={run(() => openSound([at.shot], "cut"))}>
            <i className="pi pi-volume-up" /> Replace {at.shot}'s audio…
          </button>
        </>
      )}
      {track === "dialogue" && lanesRes && (
        <>
          <VoicesSection mix={lanesMix ?? {}} voices={lanesRes.voices} onClose={onClose} />
          {at && lanesRes.voices && (() => {
            const own = lanesMix?.voices?.[at.shot]?.voices_only;
            return (
              <>
                <button data-voices="whole" title={`${shots.length > 1 ? "These shots play" : `${at.shot} plays`} the take's whole sound, the model's music and room tone with it, whatever the track says`}
                  onClick={run(() => void setShotVoicesMix(shots, own === false ? null : false))}>
                  <i className={own === false ? "pi pi-check" : "pi pi-volume-up"} /> {at.shot}: keep its whole sound{many}
                </button>
                <button data-voices="only" title={`${shots.length > 1 ? "These shots play" : `${at.shot} plays`} the voice stem alone, even with no lines in the script`}
                  onClick={run(() => void setShotVoicesMix(shots, own === true ? null : true))}>
                  <i className={own === true ? "pi pi-check" : "pi pi-user"} /> {at.shot}: voices only{many}
                </button>
              </>
            );
          })()}
        </>
      )}
      {kind === "effects" && (
        <>
          <button disabled={!at} title={`Sync sound made from the frames of the take the cut plays${many ? ` for each of the ${shots.length} shots selected` : ""}`}
            onClick={run(() => void makeEffects(shots))}>
            <i className="pi pi-bolt" /> Make effects{at ? ` for ${shots.length > 1 ? `${shots.length} shots` : at.shot}` : ""}
          </button>
          {fxModels.filter((t) => t.id !== fxDefault).map((t) => (
            <button key={t.id} disabled={!at} title={`The same on ${t.label}`} onClick={run(() => void makeEffects(shots, t.id))}>
              <i className="pi pi-bolt" /> Make effects on {t.short ?? t.label}{many}
            </button>
          ))}
          <button title="Every shot's effects takes: play, pick, mute (the Refs tab's Effects)" onClick={run(() => host().show("refs"))}>
            <i className="pi pi-list" /> The effects takes…
          </button>
        </>
      )}
      {kind === "ambience" && (() => {
        // the shot's place's bed: laid (it has words), else the place the server says it's at
        const laid = at ? lanesRes?.beds?.find((b) => b.shots.includes(at.shot)) : undefined;
        const place = at ? lanesRes?.places?.[at.shot] : undefined;
        return (
          <>
            {laid && (
              <>
                <button data-bed="make" title={laid.exists ? `A new take of ${laid.label}'s bed from its words (“${laid.words}”); pick it in the Refs tab's Ambience`
                  : `Make ${laid.label}'s bed from its words (“${laid.words}”): its first take is picked, and it plays under every shot set there`}
                  onClick={run(() => void makeBed(laid.place))}>
                  <i className="pi pi-sparkles" /> {laid.exists ? `Make ${laid.label}'s bed again` : `Make ${laid.label}'s ambience bed`}
                </button>
                <button data-bed="open" title="The Refs tab's Ambience section on it: its words, its takes, render again, pick another"
                  onClick={run(() => openBedRef(laid.place))}>
                  <i className="pi pi-cloud" /> Open the bed…
                </button>
              </>
            )}
            {!laid && at && (
              <button data-bed="add" title={place ? `${place.name} has no ambience words yet: say what's heard there, and make its bed` : "Make a place's ambience bed: pick the place, say what's heard there"}
                onClick={run(() => openSoundAdd(place ? { kind: "bed", place: place.place } : { kind: "bed" }))}>
                <i className="pi pi-cloud" /> {place ? `Make ${place.name}'s ambience bed…` : "Make an ambience bed…"}
              </button>
            )}
            <button title="The places' ambience beds (the Refs tab's Ambience): a location's room tone or air, made once from its `ambience` words and looped under its shots"
              onClick={run(() => host().show("refs"))}>
              <i className="pi pi-list" /> The places' ambience beds…
            </button>
          </>
        );
      })()}
      {track && (
        <button disabled={!at} title={`A wav, mp3, flac, ogg or m4a from this computer, laid on ${name} from here (or drop one on the lane)`}
          onClick={run(() => at && pickSoundFile(track, at))}>
          <i className="pi pi-upload" /> Add a sound file here…
        </button>
      )}
      {track && (
        <button disabled={!at} title={`A take's sound (or a dub track's, or a line's) laid on ${name} as a block of its own: drag it to slide it against the picture, drag an edge to trim it`}
          onClick={run(() => at && onTake(track, at))}>
          <i className="pi pi-video" /> Add a take's sound here…
        </button>
      )}
      {at && (() => {
        // a duck region over the shot under the pointer (or the shots selected), and the one already here
        const span = shotsSpan(items, shots, fps);
        const t = anchorTime(items, at, fps);
        const here = t == null || !lanesMix ? -1 : regionAt(items, lanesMix, t, fps);
        const r = here >= 0 ? lanesMix?.regions?.[here] : undefined;
        return (
          <>
            {r && (
              <button data-region="edit" title={`${regionLabel(r)}: its mode, its dips, delete it`}
                onClick={run(() => onRegion(here, menu.x, menu.y))}>
                <i className="pi pi-sliders-h" /> Duck region here: {regionShort(r)}…
              </button>
            )}
            <button data-region="add" disabled={!span}
              title={`A stretch where the ducking changes, ${shots.length > 1 ? `over the ${shots.length} shots selected` : `over ${at.shot} to its end`}: score forward (the music doesn't dip under the lines; the dialogue is lowered instead), or a dip of its own. It moves with the shots`}
              onClick={run(() => span && void addMixRegion(span.from, span.to).then((i) => i != null && onRegion(i, menu.x, menu.y)))}>
              <i className="pi pi-sliders-h" /> {shots.length > 1 ? `Duck region over the ${shots.length} shots selected…` : `Duck region here (${at.shot})…`}
            </button>
          </>
        );
      })()}
      <div className="h3-menu-sep" />
      <button title="Scoring, on its Spotting tab: the episode's music map, every cue, bed, effect and hit by sequence, with the cut playing above it (or double-click an empty spot on a lane)"
        onClick={run(() => openSpotting())}>
        <i className="pi pi-map" /> Scoring (spotting)…
      </button>
    </div>
  );
}

/**
 * A block's fade handles: a white square at each top corner of what's heard (`x0`..`x1`),
 * at the inner end of its fade when it has one (the ramp drawn white over the block, as a
 * picture clip's fade curve), else tucked in from the corner and shown on hover. Dragged
 * in, it sets the fade (the lanes' onFadeDown). Squares, not the volume points' pink dots,
 * and above the gain line, so the line's points never grab one.
 */
function FadeHandles({ name, x0, x1, wIn, wOut, fadeIn, fadeOut, fps, active, onDown }: {
  name: string; x0: number; x1: number;
  /** each fade's width (px) and frames */
  wIn: number; wOut: number; fadeIn: number; fadeOut: number;
  fps: number; active: "in" | "out" | null;
  onDown: (e: RPointerEvent<Element>, side: "in" | "out") => void;
}) {
  const BLOCK_H = useLaneH() - 6;
  if (x1 - x0 < FADE_MIN_W) return null;
  const h = BLOCK_H + 1;
  const half = FADE_SQ / 2;
  const handle = (side: "in" | "out") => {
    const frames = side === "in" ? fadeIn : fadeOut;
    const w = side === "in" ? wIn : wOut;
    const corner = !frames && active !== side;
    const raw = side === "in" ? x0 + (frames ? w : FADE_CORNER) : x1 - (frames ? w : FADE_CORNER);
    const x = Math.max(x0 + half, Math.min(x1 - half, raw));
    const what = side === "in" ? "fade in" : "fade out";
    return (
      <rect key={side} data-fade={side} className={`h3-snd-fadeh${corner ? " h3-snd-fadeh-corner" : ""}${active === side ? " h3-on" : ""}`}
        x={x - half} y={0} width={FADE_SQ} height={FADE_SQ}
        onPointerDown={(e) => onDown(e, side)}
        onClick={(e) => e.stopPropagation()}
        onDoubleClick={(e) => e.stopPropagation()}>
        <title>{frames ? `${name}: ${what} ${framesLabel(frames, fps)} · drag to change, to the ${side === "in" ? "start" : "end"} to take it off`
          : `${name}: drag ${side === "in" ? "right" : "left"} for a ${what}`}</title>
      </rect>
    );
  };
  return (
    <svg className="h3-snd-fades" width={x1} height={h}>
      {wIn > 0 && <path className="h3-snd-fadeline" d={`M${x0},${h} L${x0 + wIn},0`} />}
      {wOut > 0 && <path className="h3-snd-fadeline" d={`M${x1 - wOut},0 L${x1},${h}`} />}
      {handle("in")}
      {handle("out")}
    </svg>
  );
}

/**
 * A duck region's menu: score forward (the music doesn't dip under the lines here; the
 * dialogue lowered instead, by how much) or a dip of its own (music, ambience: empty is the
 * track's own), its dialogue level; Apply (or Enter) is one edit, Delete another.
 */
function RegionMenu({ pop, region, onClose }: { pop: RegionPop; region: MixRegion; onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  const [mode, setMode] = useState<RegionMode>(regionMode(region));
  const str = (v: number | undefined) => (v == null ? "" : String(v));
  const [music, setMusic] = useState(str(regionMode(region) === "forward" ? DEEPER_DIP_DB : region.music_duck_db));
  const [amb, setAmb] = useState(str(region.ambience_duck_db));
  const [dial, setDial] = useState(str(region.dialogue_db ?? (regionMode(region) === "forward" ? FORWARD_DIALOGUE_DB : undefined)));
  const [pos, setPos] = useState({ left: pop.x, top: pop.y });
  useLayoutEffect(() => {
    const r = ref.current?.getBoundingClientRect();
    if (r) setPos(onScreen(pop.x, pop.y, r));
  }, [pop, mode]);
  useEffect(() => {
    const down = (e: Event) => ref.current && !ref.current.contains(e.target as Node) && onClose();
    const key = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.stopPropagation();
      onClose();
    };
    window.addEventListener("pointerdown", down, true);
    window.addEventListener("keydown", key, true);
    return () => {
      window.removeEventListener("pointerdown", down, true);
      window.removeEventListener("keydown", key, true);
    };
  }, [onClose]);
  const num = (v: string) => (v.trim() === "" || !Number.isFinite(Number(v)) ? undefined : Math.min(0, Number(v)));
  const apply = () => {
    const patch: Partial<MixRegion> = mode === "forward"
      ? { music_duck_db: 0, ambience_duck_db: num(amb), dialogue_db: num(dial) }
      : { music_duck_db: num(music) ?? DEEPER_DIP_DB, ambience_duck_db: num(amb), dialogue_db: num(dial) };
    const label = mode !== regionMode(region) ? (mode === "forward" ? "Make a duck region score forward" : "Give a duck region its own dip") : "Change a duck region";
    void setMixRegion(pop.i, patch, label);
    onClose();
  };
  const field = (label: string, key: string, v: string, set: (v: string) => void, title: string, lo: number, placeholder = "") => (
    <label className="h3-snd-field" title={title}>
      <span>{label}</span>
      <input className="h3-in" type="number" step={0.5} min={lo} max={0} value={v} placeholder={placeholder} data-region-field={key} onChange={(e) => set(e.target.value)} />
    </label>
  );
  const t = (a: { shot: string; frame: number }) => `${a.shot} frame ${a.frame}`;
  return (
    <div ref={ref} className="h3-menu h3-snd-pop h3-snd-regionmenu" style={pos} onClick={(e) => e.stopPropagation()} onPointerDown={(e) => e.stopPropagation()}
      onKeyDown={(e) => {
        e.stopPropagation();
        if (e.key === "Enter" && (e.target as HTMLElement).tagName === "INPUT" && (e.target as HTMLInputElement).type !== "radio") apply();
      }}>
      <div className="h3-menu-head">Duck region · {t(region.from)} to {t(region.to)}</div>
      <div className="h3-muted h3-small" style={{ padding: "0 8px 4px", maxWidth: 320 }}>
        Under the lines the music and ambience dip (the Music fader's duck, -9 dB by default). Here they do this instead; it moves with its shots.
      </div>
      <label className="h3-snd-field h3-snd-region-mode" title="The music doesn't dip under the lines here: it carries the scene, and the dialogue is lowered instead">
        <input type="radio" name="h3-region-mode" data-region-mode="forward" checked={mode === "forward"} onChange={() => setMode("forward")} />
        <span><b>Score forward</b>: the music doesn't dip under the lines here</span>
      </label>
      <label className="h3-snd-field h3-snd-region-mode" title="The music (and the ambience) dip by as much as you say under the lines here: deeper than the track's, or less">
        <input type="radio" name="h3-region-mode" data-region-mode="custom" checked={mode === "custom"} onChange={() => setMode("custom")} />
        <span><b>Its own dip</b>: how far the music and ambience dip here</span>
      </label>
      {mode === "custom" && field("Music dip dB", "music", music, setMusic, `How far the music tracks dip under the lines here (0: not at all, ${REGION_DIP_MIN} at most)`, REGION_DIP_MIN)}
      {field("Ambience dip dB", "ambience", amb, setAmb, `How far the ambience tracks dip under the lines here (empty: the track's own, -6 dB by default; ${REGION_DIP_MIN} at most)`, REGION_DIP_MIN, "the track's")}
      {field("Dialogue dB", "dialogue", dial, setDial, mode === "forward" ? "The dialogue lowered here, so the score sits over it (empty or 0: as it is)" : "The dialogue lowered here (empty or 0: as it is)", -60, "as it is")}
      <div className="h3-row" style={{ gap: 6, padding: "4px 8px" }}>
        <button className="h3-btn h3-primary" style={{ width: "auto" }} onClick={apply}>Apply</button>
        <span className="h3-grow" />
        <button className="h3-btn" style={{ width: "auto" }} data-region="delete" onClick={() => {
          void deleteMixRegion(pop.i);
          onClose();
        }}><i className="pi pi-trash" /> Delete</button>
      </div>
      <div className="h3-muted h3-small" style={{ padding: "0 8px 4px" }}>Play all and the export both follow it.</div>
    </div>
  );
}

/** Where a menu of `r`'s size goes for a click at (x, y): there, moved in from the window's
 * right and bottom edges (above the click when there's no room below). */
export function onScreen(x: number, y: number, r: { width: number; height: number }): { left: number; top: number } {
  const W = window.innerWidth || 1280;
  const H = window.innerHeight || 800;
  const top = y + r.height > H - 4 ? Math.max(4, y - r.height) : y;
  return { left: Math.max(4, Math.min(x, W - r.width - 4)), top };
}
