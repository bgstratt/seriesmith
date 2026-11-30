import {
  memo, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState,
  type DragEvent, type KeyboardEvent as RKeyboardEvent, type PointerEvent as RPointerEvent, type RefObject,
} from "react";
import {
  clickShot, closeViewer, currentPlaylist, openInspector, openMenu, openViewer, playAll, refreshEpisode, seekCut, seekToShot, select,
  setZoom, showMissingRefs, toggleCutPlay,
} from "../actions";
import { cutKey, faceMarkedShots, flaggedShots, gotoFaceMarked, gotoFlagged, loadColdOpen, moveClip, redoCut, seekCutAt, setJoin, setTrims, undoCut } from "../cutActions";
import { api, host } from "../host";
import { JOIN_MAX, clampTrim, dropIndex, framesLabel, pxToFrames } from "../lib/cutEdit";
import {
  ESTIMATE_TITLE, fmtClock, fmtSeconds, fmtShotSeconds, groupBySequence, lengthEstimated, shotBadges, shotSeconds, tn, worstLevel,
} from "../lib/format";
import { missingRefsSummary } from "../lib/missingRefs";
import { baseIn, clipTake, locate, totalDuration, type PlayItem } from "../lib/playlist";
import { SNAP_DOWN_PX, SNAP_PX, beatLabel, cutBeats, fixedBeats, snapTrim, type Beat } from "../lib/beats";
import { passProgress, progressLine, progressTitle } from "../lib/progress";
import { seriesDefaultTarget, shotTarget, targetBadges } from "../lib/targets";
import { HOLD_TARGET } from "../lib/takeDrop";
import { ColorDefs, useClipFilter } from "./ColorDefs";
import { JoinCurves, type JoinDrag, type JoinGrab } from "./JoinCurves";
import { LookBadge } from "./LookBadge";
import { MultiBar } from "./MultiBar";
import { ZOOM_MAX, ZOOM_MIN, renderingTakes, statusKey, store, useApp } from "../store";
import type { EpisodeStatus, Pass, ShotStatus, TakeSummary, TargetList } from "../types";
import { aspectOf, trackPointer, useSize, useStatus } from "./hooks";
import { EpisodeSelect, PassToggle } from "./ShotsTab";
import { useTargets } from "./Targets";
import { Badges, Progress, mediaStyle, useScrub } from "./Thumb";
import { AudioBadge } from "./ClipAudio";
import { audioBadgeOf } from "../lib/audioSource";
import { HEAD_W, HITS_H, LANE_DEFAULT, LANE_MAX, LANE_MIN, LaneHeight, SoundLanes, lanesH } from "./SoundLanes";
import { trackList } from "../lib/mix";
import { currentMix, toggleSound } from "../mixActions";
import { openSpotting } from "../spotActions";
import { snapPoints, snapSplit, snaps, splitAtPlayhead, toggleMagnet } from "../splitActions";
import { dragHasFiles } from "../lib/lookback";
import { TAKE_MIME, decodeTakeDrag, dragHasTake, dropAt } from "../lib/takeDrop";
import { HOLD_MAX_SECONDS, dropFileBetween, dropTakeBetween, dropFileOnto, dropTakeOnto, holdLength } from "../takeActions";

const MIN_CLIP = 26;
/** a shot left out of the cut: a stub, there to be put back */
const OUT_CLIP = 16;
/** the ruler band over each clip */
const RULER_H = 12;
/** the shortest a clip gets while the sound lanes are under it: they give way first, then the track scrolls */
const CLIP_MIN = 36;
const LANE_KEY = "seriesmith.laneH";

/** A sound lane's height as this browser left it (the splitter between the clips and the lanes). */
function useLaneWant(): [number, (h: number) => void] {
  const [h, setH] = useState(() => {
    try {
      const n = Number(localStorage.getItem(LANE_KEY));
      return n >= LANE_MIN && n <= LANE_MAX ? n : LANE_DEFAULT;
    } catch {
      return LANE_DEFAULT;
    }
  });
  const set = (n: number) => {
    setH(n);
    try {
      localStorage.setItem(LANE_KEY, String(n));
    } catch {
      /* not remembered: fine */
    }
  };
  return [h, set];
}

/** A clip being dragged to a new place: the insertion point and where its marker goes. */
/** Something from outside held over the track: onto a clip, or between two. */
type ExtDrop = { kind: "onto"; shot: string } | { kind: "between"; gap: number; x: number };

interface DragState {
  shot: string;
  gap: number | null;
  /** the marker's x in the track's coordinates */
  x: number;
}

/** An edge being dragged: the trims it would set, and the pointer (for the tooltip). */
export interface TrimPreview {
  shot: string;
  side: "in" | "out";
  trimIn: number;
  trimOut: number;
  px: number;
  py: number;
  /** the beat of the music the cut was snapped to (Alt held: none), and which one in words */
  beat?: { t: number; down: boolean; label: string } | null;
  /** there are beats it could snap to (the tip says Alt turns it off) */
  beats?: boolean;
  /** a held picture: the edge sets its length (frames), not a trim */
  held?: number;
}

/** The Play all playhead: a line over the clip playing, at its offset. While
 * playing, the track scrolls to keep it in view. */
function Playhead({ trackRef, wrapRef, zoom }: { trackRef: RefObject<HTMLDivElement>; wrapRef: RefObject<HTMLDivElement>; zoom: number }) {
  const on = useApp((s) => s.viewer?.kind === "cut");
  const pos = useApp((s) => s.cutPlay.pos);
  const playing = useApp((s) => s.viewer?.kind === "cut" && s.cutPlay.playing);
  const items = useApp((s) => currentPlaylist(s));
  const [left, setLeft] = useState<number | null>(null);
  useLayoutEffect(() => {
    const track = trackRef.current;
    if (!on || !track) return setLeft(null);
    const { index, offset } = locate(items, pos);
    const it = items[index];
    const el = it ? track.querySelector<HTMLElement>(`[data-shot="${CSS.escape(it.shot)}"]`) : null;
    if (!it || !el) return setLeft(null);
    const tr = track.getBoundingClientRect();
    const r = el.getBoundingClientRect();
    const x = r.left - tr.left + (it.dur > 0 ? (offset / it.dur) * r.width : 0);
    setLeft(x);
    // follow: keep the playhead in view while it plays
    const wrap = wrapRef.current;
    if (playing && wrap) {
      const cx = x + track.offsetLeft;
      if (cx < wrap.scrollLeft + 16 || cx > wrap.scrollLeft + wrap.clientWidth - 32) {
        wrap.scrollLeft = Math.max(0, cx - wrap.clientWidth * 0.25);
      }
    }
  }, [on, pos, items, zoom, trackRef, wrapRef, playing]);
  if (left == null) return null;
  return <div className="h3-playhead" style={{ left }} />;
}

/** Where a split at the playhead could land (docs/SPLITTING.md): with the magnet on and Play all
 * paused, the beats, words and hits inside the clip under it as ticks on the ruler, the one Ctrl+K
 * would take marked. */
function SnapTicks({ trackRef, zoom }: { trackRef: RefObject<HTMLDivElement>; zoom: number }) {
  const on = useApp((s) => s.viewer?.kind === "cut" && !s.cutPlay.playing && s.magnet);
  const pos = useApp((s) => s.cutPlay.pos);
  const items = useApp((s) => currentPlaylist(s));
  // what the points come from: fetched with the episode, so the ticks follow them
  const words = useApp((s) => (s.ep ? s.words[statusKey(s.ep, s.pass)] : undefined));
  const beats = useApp((s) => (s.ep ? s.mixBeats[statusKey(s.ep, s.pass)] : undefined));
  const mix = useApp((s) => (s.ep ? s.mix[statusKey(s.ep, s.pass)]?.mix : undefined));
  const [ticks, setTicks] = useState<{ x: number; what: string; taken: boolean }[]>([]);
  useLayoutEffect(() => {
    const track = trackRef.current;
    if (!on || !track) return setTicks([]);
    const { index } = locate(items, pos);
    const it = items[index];
    const el = it ? track.querySelector<HTMLElement>(`[data-shot="${CSS.escape(it.shot)}"]`) : null;
    if (!it || !el || !(it.dur > 0)) return setTicks([]);
    const tr = track.getBoundingClientRect();
    const r = el.getBoundingClientRect();
    const pts = snapPoints(items).filter((p) => p.t > it.start + 1 / 48 && p.t < it.start + it.dur - 1 / 48);
    const taken = snapSplit(items, pos, pts);
    setTicks(pts.map((p) => ({ x: r.left - tr.left + ((p.t - it.start) / it.dur) * r.width, what: p.what, taken: p === taken })));
  }, [on, pos, items, zoom, trackRef, words, beats, mix]);
  if (!ticks.length) return null;
  return (
    <>
      {ticks.map((t, i) => (
        <div key={i} className={`h3-snap-tick${t.taken ? " h3-on" : ""}${t.what.startsWith("before") ? " h3-snap-word" : ""}`}
          style={{ left: t.x }} title={t.taken ? `Ctrl+K splits here: on ${t.what}` : t.what} />
      ))}
    </>
  );
}

/** The ruler over one clip: a tick per second of the cut, its start time, click or drag to seek. */
const Ruler = memo(function Ruler({ item, width, zoom, onDown }: {
  item: PlayItem | undefined; width: number; zoom: number; onDown: (e: RPointerEvent<HTMLDivElement>) => void;
}) {
  if (!item) return <div className="h3-ruler h3-ruler-off" style={{ width, height: RULER_H }} />;
  const scale = item.dur > 0 ? width / item.dur : zoom;
  // ticks on whole seconds of the cut's clock (every 5 s when zoomed far out)
  const every = scale < 12 ? 5 : 1;
  const first = Math.ceil(item.start / every) * every - item.start;
  const period = every * scale;
  const style = {
    width, height: RULER_H,
    backgroundImage: period >= 3 ? "linear-gradient(to right, var(--h3-muted) 1px, transparent 1px)" : undefined,
    backgroundSize: period >= 3 ? `${period}px 5px` : undefined,
    backgroundPosition: `${first * scale}px 100%`,
    backgroundRepeat: "repeat-x",
  };
  return (
    <div
      className="h3-ruler"
      style={style}
      data-ruler={item.shot}
      data-start={item.start}
      data-dur={item.dur}
      title={`${fmtClock(item.start)} · click or drag to seek (opens Play all paused)`}
      onPointerDown={onDown}
    >
      {width > 44 && <span>{fmtClock(item.start)}</span>}
    </div>
  );
});

/** While an edge is dragged: the whole take as a filmstrip, the trimmed parts dimmed. */
function TrimGhost({ ep, take, item, preview, zoom, fps, height }: {
  ep: string; take: TakeSummary | undefined; item: PlayItem; preview: TrimPreview; zoom: number; fps: number; height: number;
}) {
  const total = item.total ?? 0;
  if (!(total > 0)) return null;
  const px = (frames: number) => (frames / fps) * zoom;
  const full = px(total);
  const head = px(preview.trimIn);
  const tail = px(preview.trimOut);
  const strip = take?.strip ? api().fileUrl(ep, take.strip) : take?.thumb ? api().fileUrl(ep, take.thumb) : null;
  return (
    <div
      className="h3-trim-ghost"
      style={{
        left: -head, width: full, top: RULER_H, height,
        backgroundImage: strip ? `url("${strip}")` : undefined,
        backgroundSize: take?.strip ? `${full}px 100%` : "auto 100%",
      }}
    >
      <div className="h3-trim-dim" style={{ left: 0, width: head }} />
      <div className="h3-trim-keep" style={{ left: head, width: Math.max(1, full - head - tail) }} />
      <div className="h3-trim-dim" style={{ right: 0, width: tail }} />
    </div>
  );
}

const Clip = memo(function Clip({
  ep, pass, s, other, width, height, aspect, selected, multiSelected, rendering, progress, targets, seriesDefault, fps, trimmable, dragging,
  recording, noted, onBodyDown, onEdgeDown, suppress,
}: {
  ep: string; pass: Pass; s: ShotStatus; other: EpisodeStatus | undefined; width: number; height: number;
  aspect: number; selected: boolean;
  /** one of several shots selected */
  multiSelected: boolean;
  rendering: Set<number>; progress?: { value: number; max: number };
  targets: TargetList | null; seriesDefault: string; fps: number; trimmable: boolean; dragging: boolean;
  /** Phase 9d: Play all is on the recording, so per-clip audio is ignored */
  recording: boolean;
  /** open issue notes on this shot (this pass) */
  noted: number;
  onBodyDown: (e: RPointerEvent<HTMLDivElement>, s: ShotStatus) => void;
  onEdgeDown: (e: RPointerEvent<HTMLDivElement>, s: ShotStatus, side: "in" | "out") => void;
  suppress: RefObject<boolean>;
}) {
  const [cell, scrub] = useScrub();
  const take = clipTake(s, other);
  // its colour in the cut, previewed on its pictures
  const colorFilter = useClipFilter(s.shot, "t");
  const takePass: Pass = s.cut.placeholder ? s.cut.pass : pass;
  const secs = shotSeconds(s, fps);
  const mediaW = Math.min(width, Math.round(height * aspect));
  const locked = !!s.cut.locked;
  const flagged = !!s.cut.flag;
  const faceMarked = s.cut.refine_faces === true;
  // kept out (R) where the series or its overrides would refine it
  const faceKeptOut = s.cut.refine_faces === false && !!s.cut.faces_default;
  const trimIn = s.cut.trim_in || 0;
  const trimOut = s.cut.trim_out || 0;
  // a placeholder's take is the other pass's: its target is compared all the same
  const badges = useMemo(
    () => [...targetBadges(s, targets, seriesDefault, take), ...shotBadges(s, rendering)].filter((b) => b.kind !== "locked" && b.kind !== "trimmed"),
    [s, rendering, targets, seriesDefault, take],
  );
  // too narrow for a badge's words: its level as the clip's edge, the words in the tooltip
  const narrow = width < 90;
  const edge = narrow || height <= 36 ? worstLevel(badges) : null;
  const cls = [
    "h3-clip", selected && "h3-sel", s.cut.placeholder && "h3-placeholder", s.orphan && "h3-orphan", locked && "h3-locked",
    s.cut.out && "h3-out", flagged && "h3-flagged",
    dragging && "h3-dragging",
  ].filter(Boolean).join(" ");
  const group = s.multishot && s.multishot.length > 1 ? s.multishot : null;
  const label = group ? `${group[0].id}–${group[group.length - 1].id}` : s.shot;
  // the group's cuts as the script times them, within what the trims leave showing
  const shown = (s.length ?? 0) - trimIn - trimOut;
  const cuts = group && shown > 0
    ? group.slice(1).map((p) => ({ id: p.id, at: (p.start - trimIn) / shown })).filter((c) => c.at > 0 && c.at < 1)
    : [];
  const title = [
    `${label} · ${fmtShotSeconds(s, secs)}${s.size ? ` · ${s.size}` : ""}${lengthEstimated(s) ? `\n≈ ${ESTIMATE_TITLE}` : ""}`,
    group ? `one generation of ${group.length} shots (continuous: multishot): ${group.map((p) => `${p.id} at ${framesLabel(p.start, fps)}`).join(", ")}; the marks are where the script times the cuts, and the model lands near them` : "",
    flagged ? "flagged to come back to (M: unflag · Shift+M: the next flagged clip)" : "",
    faceMarked ? "marked to refine its faces once upscaled (R: unmark · Shift+R: the next marked clip · the cut menu: Refine faces on marked clips)" : "",
    faceKeptOut ? "kept out of the face pass the series gives every shot (R: refine it after all · right-click: Faces as the series says)" : "",
    s.cut.look_off?.length ? `colour out of line with its sequence: ${s.cut.look_off.join(", ")} (its colour in the inspector, or Match the sequence's colour to a clip that looks right)` : "",
    noted ? `${noted} open note${noted > 1 ? "s" : ""} (the Shots tab's Issues list)` : "",
    s.cut.out ? "left out of the cut: Play all, assemble and Master skip it (right-click: Put back in the cut)" : "",
    take ? `${s.cut.placeholder ? `${s.cut.pass} ` : ""}${tn(take.take)} (${take.status})` : "no take in the cut",
    audioBadgeOf(s.cut, s.shot)?.title ?? "",
    trimIn || trimOut ? `trimmed: ${framesLabel(trimIn, fps)} off the head, ${framesLabel(trimOut, fps)} off the tail` : "",
    locked ? "locked: it can't be moved, trimmed or re-picked (unlock from its menu)" : "",
    ...badges.map((b) => b.title),
    `click: select (jumps there while playing all) · Ctrl/Shift-click: select several · double-click: viewer · right-click: menu${locked ? "" : " · drag: move · drag an edge: trim"}`,
  ].filter(Boolean).join("\n");
  return (
    <div
      className={cls}
      style={{ width }}
      title={title}
      onPointerDown={(e) => onBodyDown(e, s)}
      onClick={(e) => {
        if (suppress.current) return;
        // while Play all is open, a click jumps the player there
        if (!e.shiftKey && !e.ctrlKey && !e.metaKey) seekToShot(s.shot);
        clickShot(s.shot, take && !s.cut.placeholder ? take.take : null, e);
      }}
      onDoubleClick={() => take?.mp4 && openViewer(s.shot, take.take, null, "single", takePass)}
      onContextMenu={(e) => {
        e.preventDefault();
        // the clip right-clicked is the one selected (a selection of several it's in
        // stays: the menu queues them), and the timeline has the keys
        (e.currentTarget.closest(".h3-timeline") as HTMLElement | null)?.focus({ preventScroll: true });
        if (!multiSelected) select(s.shot, take && !s.cut.placeholder ? take.take : null);
        openMenu(e.clientX, e.clientY, s.shot, take?.take ?? null, takePass);
      }}
      {...scrub}
    >
      <div
        className={`h3-clip-media${take?.thumb || take?.strip ? "" : " h3-thumb h3-empty"}`}
        style={{ width: mediaW, ...mediaStyle(ep, take, cell), ...(colorFilter ? { filter: colorFilter } : {}) }}
      >
        {!(take?.thumb || take?.strip) && width > 40 && <span>{take ? (take.status === "ok" ? "no thumb" : take.status) : "no take"}</span>}
      </div>
      <div className="h3-clip-fill" />
      {trimIn > 0 && <div className="h3-trimmed-mark h3-l" title={`${framesLabel(trimIn, fps)} trimmed off the head`} />}
      {trimOut > 0 && <div className="h3-trimmed-mark h3-r" title={`${framesLabel(trimOut, fps)} trimmed off the tail`} />}
      {cuts.map((c) => <div key={c.id} className="h3-ms-cut" style={{ left: `${c.at * 100}%` }} title={`${c.id} starts here (as the script times it)`} />)}
      {edge && <div className={`h3-clip-edge h3-lv-${edge}`} />}
      {height > 36 && !narrow && badges.length > 0 && (
        <div className="h3-clip-top">
          <Badges badges={badges} max={width < 150 ? 1 : 2} />
        </div>
      )}
      {flagged && <i className="pi pi-flag-fill h3-flag-mark" />}
      {/* its own mark beside the flag, never folded into the badges' overflow */}
      {faceMarked && <i className={`pi pi-user h3-face-mark${flagged ? " h3-with-flag" : ""}`} />}
      {faceKeptOut && <i className={`pi pi-user-minus h3-face-mark h3-face-out${flagged ? " h3-with-flag" : ""}`} />}
      <div className="h3-clip-bottom">
        {locked && <i className="pi pi-lock" title="Locked in the cut" />}
        {noted > 0 && <i className="pi pi-comment" />}
        {colorFilter && <i className="pi pi-palette" title="Its colour is set (the inspector's cut section): applied when the cut is exported" />}
        {s.cut.look_off && s.cut.look_off.length > 0 && <LookBadge off={s.cut.look_off} shot={s.shot} />}
        <b>{label}</b>
        {lengthEstimated(s) && <span className="h3-est" title={ESTIMATE_TITLE}>≈</span>}
        {take && width > 60 && <span>{tn(take.take)}</span>}
        <span className="h3-grow" />
        {width > 70 && <AudioBadge shot={s.shot} cut={s.cut} dim={recording} />}
      </div>
      {progress && <Progress value={progress.value} max={progress.max} />}
      {trimmable && !locked && (
        <>
          <div className="h3-trim-h h3-l" title="Drag to trim the head (frame by frame; the cut at the clip's end snaps to the music's beats, Alt: no snap)" onPointerDown={(e) => onEdgeDown(e, s, "in")} onClick={(e) => e.stopPropagation()} />
          <div className="h3-trim-h h3-r" title="Drag to trim the tail (frame by frame; the cut snaps to the music's beats, Alt: no snap)" onPointerDown={(e) => onEdgeDown(e, s, "out")} onClick={(e) => e.stopPropagation()} />
        </>
      )}
    </div>
  );
});

/** The Cut menu button (Reset order, Clear trims, Copy from the other pass, undo / redo). */
function CutMenuButton() {
  const open = useApp((s) => !!s.cutMenu);
  return (
    <button
      data-cutmenu-btn=""
      className={`h3-btn${open ? " h3-on" : ""}`}
      title="Cut: reset the order, clear trims, copy from the other pass, undo / redo"
      onClick={(e) => {
        const r = e.currentTarget.getBoundingClientRect();
        store.set({ cutMenu: store.get().cutMenu ? null : { x: r.left, y: r.bottom + 2 } });
      }}
    >
      <i className="pi pi-sort-alt" /> Cut <i className="pi pi-angle-down" style={{ fontSize: 9 }} />
    </button>
  );
}

/** The Export menu button (Export, Titles, the XML, each 2x; Master): what's
 * running says so on it. */
function ExportMenuButton() {
  const ep = useApp((s) => s.ep);
  const open = useApp((s) => !!s.exportMenu);
  const asm = useApp((s) => s.assemble);
  const doing = asm.publish ? "Adding titles…" : asm.xml ? "Writing the XML…" : "Assembling…";
  return (
    <button
      data-exportmenu-btn=""
      className={`h3-btn${open ? " h3-on" : ""}`}
      disabled={!ep}
      title="Export: the cut as an mp4, with the series titles, or as a timeline for Premiere / Resolve (each from the takes or their upscales, 2x); Master"
      onClick={(e) => {
        const r = e.currentTarget.getBoundingClientRect();
        store.set({ exportMenu: store.get().exportMenu ? null : { x: r.left, y: r.bottom + 2 } });
      }}
    >
      <i className={asm.busy ? "pi pi-spin pi-spinner" : "pi pi-download"} /> {asm.busy ? doing : "Export"} <i className="pi pi-angle-down" style={{ fontSize: 9 }} />
    </button>
  );
}

export function Timeline() {
  const ep = useApp((s) => s.ep);
  const pass = useApp((s) => s.pass);
  const zoom = useApp((s) => s.zoom);
  const shot = useApp((s) => s.shot);
  const multi = useApp((s) => s.multi);
  const running = useApp((s) => s.running);
  const prompts = useApp((s) => s.prompts);
  const progress = useApp((s) => s.progress);
  // the sound lanes (the mix) under the clips: the waveforms, each clip's own sound on the dialogue lane
  const sound = useApp((s) => s.sound);
  // the mix's tracks, and a lane's height as the splitter left it
  const tracks = Math.max(1, useApp((s) => trackList(currentMix(s)?.mix).length));
  const [laneWant, setLaneWant] = useLaneWant();
  // Phase 9d: the recording overrides every clip's own audio source
  const recording = useApp((s) => s.cutAudio === "recording");
  const undo = useApp((s) => (s.ep ? s.cutUndo[statusKey(s.ep, s.pass)] : undefined));
  const magnet = useApp((s) => s.magnet);
  const err = useApp((s) => (s.ep ? s.statusError[statusKey(s.ep, s.pass)] : undefined));
  const playing = useApp((s) => s.viewer?.kind === "cut" && s.cutPlay.playing);
  const playerOpen = useApp((s) => s.viewer?.kind === "cut");
  const spotting = useApp((s) => s.viewer?.kind === "cut" && !!s.viewer.spot);
  const pos = useApp((s) => (s.viewer?.kind === "cut" ? s.cutPlay.pos : null));
  const items = useApp((s) => currentPlaylist(s));
  const st = useStatus();
  const other = useStatus(pass === "proxy" ? "final" : "proxy");
  const [trackRef, size] = useSize<HTMLDivElement>();
  const wrapRef = useRef<HTMLDivElement>(null);
  const surfaceRef = useRef<HTMLDivElement>(null);
  const innerRef = useRef<HTMLDivElement>(null);
  const suppress = useRef(false);
  const [drag, setDrag] = useState<DragState | null>(null);
  // a take from the gallery, or a video file, held over the track (takeDrop)
  const [ext, setExt] = useState<ExtDrop | null>(null);
  const [trim, setTrim] = useState<TrimPreview | null>(null);
  // a fade or dissolve's handle being dragged (JoinCurves), and the pointer (for its tip)
  const [join, setJoinDrag] = useState<(JoinDrag & { from: number; px: number; py: number }) | null>(null);
  const groups = useMemo(() => groupBySequence(st?.shots ?? [], st?.fps), [st]);
  const itemBy = useMemo(() => new Map(items.map((i) => [i.shot, i])), [items]);
  // each clip's next in the playlist: a dissolve into it is drawn half on this one
  const nextOf = useMemo(() => new Map(items.slice(0, -1).map((i, k) => [i.shot, items[k + 1].shot])), [items]);
  const { list: targets, seriesDefault } = useTargets();
  const fps = st?.fps || 24;
  // what the clips and the sound lanes share: the track minus padding, the sequence label and the ruler
  const room = (size.height || 150) - 6 - 16 - RULER_H - 2;
  // the lanes give way before the clips do: a lane as tall as asked while a clip keeps CLIP_MIN
  const laneFit = Math.floor((room - 2 - CLIP_MIN - HITS_H - 1) / tracks) - 1;
  const laneH = Math.max(LANE_MIN, Math.min(laneWant, laneFit));
  const LANES_H = lanesH(tracks, laneH);
  const clipH = Math.max(sound ? CLIP_MIN : 24, room - (sound ? LANES_H + 2 : 0));
  // too short for a clip and every lane: the track is as tall as they need and scrolls, so
  // the last lane is never under the panel's edge
  const short = sound && !!size.height && clipH + LANES_H + 2 > room;
  const onSplitDown = (e: RPointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    e.preventDefault();
    e.stopPropagation();
    const y0 = e.clientY;
    const from = laneH;
    const most = Math.max(LANE_MIN, Math.min(LANE_MAX, laneFit));
    trackPointer(
      (m) => setLaneWant(Math.max(LANE_MIN, Math.min(most, Math.round(from + (y0 - m.clientY) / tracks)))),
      (cancelled) => { if (cancelled) setLaneWant(from); },
    );
  };
  const aspect = aspectOf(st);
  const total = items.length ? totalDuration(items) : st?.shots.reduce((n, s) => n + (shotSeconds(s, st.fps) ?? 0), 0) ?? 0;
  const prog = useMemo(() => passProgress(st?.shots), [st]);
  const missing = useMemo(() => missingRefsSummary(st?.shots ?? []), [st]);
  const flagged = useMemo(() => flaggedShots(st), [st]);
  const faceMarked = useMemo(() => faceMarkedShots(st), [st]);
  const issues = useApp((s) => (s.ep ? s.issues[statusKey(s.ep, s.pass)] : undefined));
  const noted = useMemo(() => {
    const m = new Map<string, number>();
    for (const x of issues ?? []) if (!x.addressed) m.set(x.shot, (m.get(x.shot) ?? 0) + 1);
    return m;
  }, [issues]);
  const moved = useMemo(() => (st?.shots ?? []).filter((s) => s.cut?.out_of_order && !s.orphan).length, [st]);
  // the cold open (docs/TITLES_GUIDE.md): where a master puts the series intro, fetched again
  // whenever the cut's order, what's in it or a take in it changes
  const coldOpen = useApp((s) => (s.ep ? s.coldOpen[statusKey(s.ep, s.pass)] : undefined));
  const cutSig = useMemo(() => (st?.shots ?? []).map((s) => `${s.shot}:${s.cut?.out ? 0 : 1}:${s.cut?.take ?? ""}`).join(","), [st]);
  useEffect(() => {
    if (ep && cutSig) void loadColdOpen(ep, pass);
  }, [ep, pass, cutSig]);

  /** a clip's width: its length in the cut (trims applied; the edge being dragged, previewed) */
  const widthOf = useCallback((s: ShotStatus): number => {
    if (s.cut?.out) return OUT_CLIP;
    const it = itemBy.get(s.shot);
    let secs = it ? it.dur : shotSeconds(s, fps) ?? 1;
    if (trim && trim.shot === s.shot && it?.total != null) secs = Math.max(1, it.total - trim.trimIn - trim.trimOut) / fps;
    return Math.max(MIN_CLIP, Math.round(secs * zoom));
  }, [itemBy, trim, fps, zoom]);

  // keep the selected clip in view
  useEffect(() => {
    if (!shot || !wrapRef.current) return;
    const el = wrapRef.current.querySelector<HTMLElement>(`[data-shot="${CSS.escape(shot)}"]`);
    el?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [shot]);

  // the cut's keys, while the timeline has focus (stopped here, so ComfyUI's
  // canvas doesn't also take space or Ctrl+Z)
  const onKeyDown = (e: RKeyboardEvent<HTMLDivElement>) => {
    const tag = (e.target as HTMLElement).tagName;
    if (tag === "BUTTON" && (e.key === " " || e.key === "Enter")) return;
    if (cutKey(e)) {
      e.preventDefault();
      e.stopPropagation();
    }
  };

  // ctrl/cmd + wheel zooms
  useEffect(() => {
    const el = wrapRef.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      if (!(e.ctrlKey || e.metaKey)) return;
      e.preventDefault();
      setZoom(Math.round(Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, zoom * (e.deltaY < 0 ? 1.15 : 1 / 1.15)))));
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [zoom]);

  const focusSurface = () => surfaceRef.current?.focus({ preventScroll: true });

  const track = trackPointer;

  /** Swallow the click that ends a drag. */
  const endDrag = () => {
    suppress.current = true;
    setTimeout(() => (suppress.current = false), 0);
  };

  // ---- reorder: drag a clip between clips ----
  const onBodyDown = useCallback((e: RPointerEvent<HTMLDivElement>, s: ShotStatus) => {
    if (e.button !== 0 || e.pointerType === "touch") return;
    focusSurface();
    const x0 = e.clientX;
    const y0 = e.clientY;
    let active = false;
    let gap: number | null = null;
    track((ev) => {
      if (!active) {
        if (Math.hypot(ev.clientX - x0, ev.clientY - y0) < 6) return;
        active = true;
        if (s.cut.locked) {
          host().toast("warn", `${s.shot} is locked`, "A locked clip can't be moved. Unlock it from its menu first.");
          gap = null;
          return;
        }
      }
      if (s.cut.locked) return;
      const inner = innerRef.current;
      const wrap = wrapRef.current;
      if (!inner) return;
      const els = [...inner.querySelectorAll<HTMLElement>("[data-shot]")];
      const edges = els.map((el) => el.getBoundingClientRect());
      gap = dropIndex(edges, ev.clientX);
      const ir = inner.getBoundingClientRect();
      const at = !edges.length ? 0 : gap === 0 ? edges[0].left : gap === edges.length ? edges[gap - 1].right : (edges[gap - 1].right + edges[gap].left) / 2;
      setDrag({ shot: s.shot, gap, x: at - ir.left });
      // scroll when held near either end
      if (wrap) {
        const wr = wrap.getBoundingClientRect();
        if (ev.clientX < wr.left + 30) wrap.scrollLeft -= 12;
        else if (ev.clientX > wr.right - 30) wrap.scrollLeft += 12;
      }
    }, (cancelled) => {
      setDrag(null);
      if (!active) return;
      endDrag();
      if (!cancelled && gap != null && !s.cut.locked) void moveClip(s.shot, gap);
    });
  }, []);

  // ---- drops from outside: a gallery take or a video file ----
  /** onto the clip under the pointer (its middle), else between two clips */
  const extAt = (clientX: number): ExtDrop | null => {
    const inner = innerRef.current;
    if (!inner) return null;
    const els = [...inner.querySelectorAll<HTMLElement>("[data-shot]")];
    const d = dropAt(els.map((el) => el.getBoundingClientRect()), clientX);
    if (d.kind === "onto") return { kind: "onto", shot: els[d.index].dataset.shot ?? "" };
    return { kind: "between", gap: d.gap, x: d.x - inner.getBoundingClientRect().left };
  };
  const onExtOver = (e: DragEvent<HTMLDivElement>) => {
    if (!ep || !st || (!dragHasTake(e.dataTransfer) && !dragHasFiles(e.dataTransfer))) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "copy";
    const at = extAt(e.clientX);
    setExt((prev) => (JSON.stringify(prev) === JSON.stringify(at) ? prev : at));
  };
  const onExtLeave = (e: DragEvent<HTMLDivElement>) => {
    if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setExt(null);
  };
  const onExtDrop = (e: DragEvent<HTMLDivElement>) => {
    const at = extAt(e.clientX);
    setExt(null);
    if (!at || !ep) return;
    const take = dragHasTake(e.dataTransfer) ? decodeTakeDrag(e.dataTransfer.getData(TAKE_MIME)) : null;
    const files = [...(e.dataTransfer.files ?? [])];
    if (!take && !files.length) return;
    e.preventDefault();
    if (files.length > 1) host().toast("warn", "One video at a time", `${files[0].name} is used; drop the others one by one.`);
    if (at.kind === "onto") {
      if (take) void dropTakeOnto(at.shot, take);
      else void dropFileOnto(at.shot, files[0]);
    } else if (take) void dropTakeBetween(at.gap, take);
    else void dropFileBetween(at.gap, files[0]);
  };

  // ---- trims: drag a clip's edge ----
  const onEdgeDown = useCallback((e: RPointerEvent<HTMLDivElement>, s: ShotStatus, side: "in" | "out") => {
    if (e.button !== 0) return;
    e.stopPropagation();
    e.preventDefault();
    focusSurface();
    const it = currentPlaylist().find((x) => x.shot === s.shot);
    const f = store.get().status[statusKey(store.get().ep ?? "", store.get().pass)]?.fps || 24;
    const z = store.get().zoom;
    if (!it || it.total == null) return;
    const total = it.total;
    const a0 = it.trimIn;
    const b0 = it.trimOut;
    const x0 = e.clientX;
    // a shot on the hold model: either edge sets its length (its `dur:`), held again at that
    const app = store.get();
    const st = app.status[statusKey(app.ep ?? "", app.pass)];
    if (shotTarget(s, seriesDefaultTarget(app.targets, st)) === HOLD_TARGET) {
      const l0 = Math.max(1, total - a0 - b0);
      let l = l0;
      const sizeTo = (ev: { clientX: number; clientY: number }) => {
        const d = pxToFrames(ev.clientX - x0, z, f);
        l = Math.max(1, Math.min(Math.round(HOLD_MAX_SECONDS * f), side === "out" ? l0 + d : l0 - d));
        setTrim({ shot: s.shot, side, trimIn: 0, trimOut: total - l, px: ev.clientX, py: ev.clientY, held: l });
      };
      sizeTo(e);
      track(sizeTo, (cancelled) => {
        setTrim(null);
        endDrag();
        if (!cancelled && (l !== l0 || a0 || b0)) void holdLength(s.shot, l, f, a0 > 0 || b0 > 0);
      });
      return;
    }
    let a = a0;
    let b = b0;
    // the beats of the music in the mix (or the recording) that stay put while this edge
    // moves: the cut at the clip's end snaps to them (docs/SOUND.md phase 5); Alt: no snap
    const key = statusKey(app.ep ?? "", app.pass);
    const list = currentPlaylist();
    const all: Beat[] = cutBeats(list, app.mix[key]?.mix ?? {}, app.mixBeats[key]?.beats, f, baseIn(st));
    const beats = fixedBeats(all, list, s.shot, side);
    const place = (ev: { clientX: number; clientY: number; altKey?: boolean }) => {
      const d = pxToFrames(ev.clientX - x0, z, f);
      if (side === "in") a = clampTrim("in", a0 + d, total, 0, b0);
      else b = clampTrim("out", b0 - d, total, a0, 0);
      let beat: TrimPreview["beat"] = null;
      if (beats.length && snaps(!!ev.altKey) && z > 0) {
        const r = snapTrim({
          it, side, total, a0, b0, a, b, beats, fps: f, tol: SNAP_PX / z, downTol: SNAP_DOWN_PX / z,
          clamp: (sd, want, other) => (sd === "in" ? clampTrim("in", want, total, 0, other) : clampTrim("out", want, total, other, 0)),
        });
        a = r.a;
        b = r.b;
        if (r.beat) beat = { t: r.beat.t, down: r.beat.down, label: beatLabel(r.beat, all) };
      }
      setTrim({ shot: s.shot, side, trimIn: a, trimOut: b, px: ev.clientX, py: ev.clientY, beat, beats: beats.length > 0 });
    };
    place(e);
    track(place, (cancelled) => {
      setTrim(null);
      endDrag();
      if (!cancelled && (a !== a0 || b !== b0)) void setTrims(s.shot, a, b, `Trim ${s.shot} ${side === "in" ? "head" : "tail"}`);
    });
  }, []);

  // ---- fades and dissolves: drag a curve's handle ----
  const onJoinDown = useCallback((e: RPointerEvent<SVGElement>, g: JoinGrab) => {
    if (e.button !== 0) return;
    e.stopPropagation();
    e.preventDefault();
    focusSurface();
    const x0 = e.clientX;
    let n = g.frames;
    const place = (ev: { clientX: number; clientY: number }) => {
      n = Math.max(0, Math.min(JOIN_MAX, g.max, g.frames + Math.round((ev.clientX - x0) * g.per)));
      setJoinDrag({ shot: g.shot, key: g.key, frames: n, from: g.frames, px: ev.clientX, py: ev.clientY });
    };
    place(e);
    track(place, (cancelled) => {
      setJoinDrag(null);
      endDrag();
      if (!cancelled && n !== g.frames) void setJoin(g.shot, g.key, n);
    });
  }, []);

  // ---- the ruler: click or drag to seek ----
  const rulerTime = (clientX: number): number => {
    const inner = innerRef.current;
    const bands = inner ? [...inner.querySelectorAll<HTMLElement>("[data-ruler]")] : [];
    if (!bands.length) return 0;
    for (const b of bands) {
      const r = b.getBoundingClientRect();
      const start = Number(b.dataset.start) || 0;
      const dur = Number(b.dataset.dur) || 0;
      if (clientX < r.left) return start;
      if (clientX <= r.right) return start + (r.width > 0 ? ((clientX - r.left) / r.width) * dur : 0);
    }
    const last = bands[bands.length - 1];
    return (Number(last.dataset.start) || 0) + (Number(last.dataset.dur) || 0);
  };
  const onRulerDown = useCallback((e: RPointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    e.stopPropagation();
    e.preventDefault();
    focusSurface();
    seekCutAt(rulerTime(e.clientX));
    track((ev) => seekCut(rulerTime(ev.clientX)), () => {});
  }, []);

  const dragged = drag?.shot;
  const trimItem = trim ? itemBy.get(trim.shot) : undefined;
  const trimShot = trim ? st?.shots.find((x) => x.shot === trim.shot) : undefined;

  return (
    <div className="h3-surface h3-timeline" tabIndex={-1} ref={surfaceRef} onKeyDown={onKeyDown} style={{ outline: "none" }}>
      <div className="h3-bar">
        {!host().topBar && <EpisodeSelect compact />}
        {st && <span className="h3-muted h3-small">{st.shots.length} shots · {fmtSeconds(total)}</span>}
        {st && prog.queued > 0 && (
          // P1: watching a pass is what this window is for, so the rate and the
          // estimate live here too — only while something is actually queued
          <span className="h3-muted h3-small h3-nowrap" title={progressTitle(prog)}>
            {progressLine(prog)}
          </span>
        )}
        <span className="h3-group">
          <button
            className={`h3-btn${playing ? " h3-on" : ""}`}
            disabled={!st?.shots.length}
            title="Play all: the cut in order from its takes, in the viewer (space: play / pause · J / K / L: back / stop / forward · click a clip to jump · click the ruler to seek)"
            onClick={() => (playerOpen ? toggleCutPlay() : playAll())}
          >
            <i className={playing ? "pi pi-pause" : "pi pi-play"} /> {playing ? "Pause" : playerOpen ? "Play" : "Play all"}
          </button>
          <button className={`h3-btn${sound ? " h3-on" : ""}`} title={sound ? "Fold the sound lanes away" : "Sound: the waveforms and the episode's mix under the clips: hits, then dialogue (each clip's own sound, or the recording's with Play all on it), effects, ambience and music, each with its fader, mute and solo. Drop a sound file on a lane to lay it there; Play all plays the mix"} onClick={() => toggleSound()}>
            <i className="pi pi-volume-up" /> Sound
          </button>
          <button className={`h3-btn${spotting ? " h3-on" : ""}`} disabled={!st?.shots.length}
            title="Scoring, opening on Spotting: the episode's music map (cues, ambience, effects and hits by sequence) under a large picture of the cut with its mix; jump between hits, mark new ones, see each cue's hits, tempo and takes, and play a take against the picture"
            onClick={() => (spotting ? closeViewer() : openSpotting())}>
            <i className="pi pi-map" /> Scoring
          </button>
        </span>
        {pos != null && <span className="h3-mono h3-muted">{fmtClock(pos)}</span>}
        {!host().topBar && <PassToggle />}
        <span className="h3-group">
          <CutMenuButton />
          <button className={`h3-btn h3-icon${magnet ? " h3-on" : ""}`} aria-label="Magnet" aria-pressed={magnet}
            title={magnet ? "Magnet on: trims and splits snap to the music's beats, the recording's words and the hits (hold Alt to land on the frame). Click: off"
              : "Magnet off: trims and splits land on the frame (hold Alt to snap to the beats, words and hits). Click: on"}
            onClick={() => toggleMagnet()}><i className="pi pi-paperclip" /></button>
          <button className="h3-btn h3-icon" aria-label="Split" disabled={pos == null}
            title={pos == null ? "Split: open Play all and stop where the shot should change (Ctrl+K)"
              : `Split the clip at the playhead into two shots (Ctrl+K; ${magnet ? "snaps to a beat, a word or a hit near it, Alt: on the frame" : "on the frame, Alt: snapped"}). Ctrl+Z undoes it`}
            onClick={(e) => void splitAtPlayhead(e.altKey)}><i className="pi pi-arrows-v" /></button>
          <button className="h3-btn h3-icon" aria-label="Undo" disabled={!undo?.undo} title={undo?.undo ? `Undo: ${undo.undo} (Ctrl+Z)` : "Nothing to undo (Ctrl+Z)"} onClick={() => void undoCut()}><i className="pi pi-undo" /></button>
          <button className="h3-btn h3-icon" aria-label="Redo" disabled={!undo?.redo} title={undo?.redo ? `Redo: ${undo.redo} (Ctrl+Shift+Z)` : "Nothing to redo (Ctrl+Shift+Z)"} onClick={() => void redoCut()}><i className="pi pi-refresh" style={{ transform: "scaleX(-1)" }} /></button>
        </span>
        <MultiBar />
        {flagged.length > 0 && (
          <button
            className="h3-badge h3-b-flag h3-badge-btn"
            title={`Flagged to come back to: ${flagged.join(", ")}\nClick (or Shift+M): the next one · M flags or unflags the clip on screen (or the selected one)`}
            onClick={() => gotoFlagged(1)}
          >
            <i className="pi pi-flag-fill" /> {flagged.length} flagged
          </button>
        )}
        {faceMarked.length > 0 && (
          <button
            className="h3-badge h3-b-faces h3-badge-btn"
            title={`Marked to refine their faces once upscaled: ${faceMarked.join(", ")}
Click (or Shift+R): the next one · R marks or unmarks the clip on screen (or the selected one) · the cut menu: Refine faces on marked clips`}
            onClick={() => gotoFaceMarked(1)}
          >
            <i className="pi pi-user" /> {faceMarked.length} for faces
          </button>
        )}
        {!coldOpen?.error && (coldOpen?.crossing?.length ?? 0) > 0 && (
          <span className="h3-badge h3-b-moved" title={`Music plays across the cold open's end, where a master puts the intro in: ${coldOpen!.crossing!.map((c) => c.label).join(", ")}. It's cut there. End it on the cold open's last shot (a button into the titles).`}>
            <i className="pi pi-volume-up" /> across the opening
          </span>
        )}
        {coldOpen?.error && (
          <span className="h3-badge h3-b-missing-refs" title={`${coldOpen.error}
(The cold open: the shots the script marks cold_open: true, played before the opening titles in a master.)`}>
            <i className="pi pi-exclamation-triangle" /> Cold open
          </span>
        )}
        {moved > 0 && (
          <span className="h3-badge h3-b-moved" title={`${moved} shot${moved > 1 ? "s are" : " is"} out of script order (Cut ▸ Reset order puts them back)`}>
            {moved} moved
          </span>
        )}
        {missing.shots.length > 0 && (
          <button className="h3-badge h3-b-missing-refs h3-badge-btn" title={`${missing.text}\n${missing.files.map((f) => f.path).join("\n")}\nClick: show them in the Refs tab`} onClick={() => showMissingRefs(null)}>
            {missing.shots.length} missing refs
          </button>
        )}
        <span className="h3-grow" />
        <span className="h3-row" title="Zoom (ctrl + wheel over the track)">
          <i className="pi pi-search-minus h3-muted" />
          <input type="range" aria-label="Zoom" min={ZOOM_MIN} max={ZOOM_MAX} value={zoom} onChange={(e) => setZoom(Number(e.target.value))} style={{ width: 90 }} />
          <i className="pi pi-search-plus h3-muted" />
        </span>
        <ExportMenuButton />
        <span className="h3-group">
          <button className="h3-btn h3-icon" aria-label="Inspect" title="Inspect the selected shot" onClick={() => openInspector()}><i className="pi pi-sliders-h" /></button>
          <button className="h3-btn h3-icon" aria-label="Shots tab" title="Open the Shots tab" onClick={() => host().show("shots")}><i className="pi pi-list" /></button>
          <button className="h3-btn h3-icon" aria-label="Refresh" title="Refresh" disabled={!ep} onClick={() => void refreshEpisode()}><i className="pi pi-refresh" /></button>
        </span>
      </div>
      <div className={`h3-track-wrap${short ? " h3-track-short" : ""}`} ref={wrapRef} onDragOver={onExtOver} onDragLeave={onExtLeave} onDrop={onExtDrop}>
        <div ref={trackRef} style={{ position: "absolute", inset: 0, pointerEvents: "none" }} />
        {!ep && <div className="h3-empty-state">{host().topBar ? "Open an episode from the top bar." : "Pick an episode in the Shots tab."}</div>}
        {ep && err && !st && <div className="h3-pad"><div className="h3-note h3-note-err">{err}</div></div>}
        {ep && st && (
          <div className={`h3-track${drag ? " h3-track-dragging" : ""}`} ref={innerRef}
            style={sound ? { paddingLeft: HEAD_W + 6, paddingBottom: LANES_H + 4, ...(short ? { height: 6 + 16 + RULER_H + 2 + clipH + LANES_H + 2 } : {}) } : undefined}>
            {groups.map((g) => (
              <div key={`${g.sequence}@${g.start}`} className="h3-tl-seq">
                <div className="h3-tl-seq-label" title={`${g.sequence} · ${fmtSeconds(g.seconds)}`}>{g.sequence}</div>
                <div className="h3-tl-clips">
                  {g.shots.map((s) => {
                    const r = renderingTakes({ running, prompts }, ep, pass, s.shot);
                    const it = itemBy.get(s.shot);
                    const width = widthOf(s);
                    const take = clipTake(s, s.cut.placeholder ? other : undefined);
                    return (
                      <div key={s.shot} data-shot={s.shot} className={`h3-tl-col${ext?.kind === "onto" && ext.shot === s.shot ? " h3-drop-onto" : ""}`} style={{ width }}
                        title={ext?.kind === "onto" && ext.shot === s.shot ? `Drop: a video as a take of ${s.shot}, in the cut; a picture as its first keyframe` : undefined}>
                        <Ruler item={it} width={width} zoom={zoom} onDown={onRulerDown} />
                        <div style={{ height: clipH, position: "relative" }}>
                          <Clip
                            ep={ep}
                            pass={pass}
                            s={s}
                            other={s.cut.placeholder ? other : undefined}
                            width={width}
                            height={clipH}
                            aspect={aspect}
                            selected={shot === s.shot || multi.includes(s.shot)}
                            multiSelected={multi.length > 1 && multi.includes(s.shot)}
                            rendering={r.size ? r : NO_TAKES}
                            progress={r.size && running ? progress[running] : undefined}
                            targets={targets}
                            seriesDefault={seriesDefault}
                            fps={fps}
                            trimmable={!!it && it.total != null && !s.orphan && !s.cut.out}
                            dragging={dragged === s.shot}
                            recording={recording}
                            noted={noted.get(s.shot) ?? 0}
                            onBodyDown={onBodyDown}
                            onEdgeDown={onEdgeDown}
                            suppress={suppress}
                          />
                          {coldOpen?.marked?.includes(s.shot) && !s.cut.out && (
                            <div className={`h3-coldopen-band${coldOpen.gaps.includes(s.shot) ? " h3-coldopen-err" : ""}`}
                              title={coldOpen.gaps.includes(s.shot)
                                ? `${s.shot} is marked cold open but plays after a shot that isn't: ${coldOpen.error ?? ""}`
                                : `${s.shot} is in the cold open: it plays before the opening titles (cold_open: in the script). Right-click a clip › In the cut › Cold open ends here to change where it ends`}>
                              Cold open
                            </div>
                          )}
                          {coldOpen?.end === s.shot && !s.cut.out && (
                            <div className={`h3-coldopen-mark${coldOpen.error ? " h3-coldopen-err" : ""}`}
                              title={coldOpen.error ?? `The cold open ends here: a master puts the series intro in after ${s.shot}${coldOpen.seconds != null ? ` (${fmtSeconds(coldOpen.seconds)} in)` : ""}. Right-click a clip › In the cut to move it${coldOpen.crossing?.length ? `

Music across it, cut there by the intro: ${coldOpen.crossing.map((c) => c.label).join(", ")}` : ""}`}>
                              <span>▸ Opening</span>
                            </div>
                          )}
                          {it && !s.cut.out && (
                            <JoinCurves it={it} next={nextOf.get(s.shot)} width={width} height={clipH} fps={fps}
                              locked={!!s.cut.locked || !!s.orphan} drag={join} onDown={onJoinDown} />
                          )}
                        </div>
                        {trim && trim.shot === s.shot && trim.held == null && trimItem && (
                          <TrimGhost ep={ep} take={take} item={trimItem} preview={trim} zoom={zoom} fps={fps} height={clipH} />
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            ))}
            {!st.shots.length && <div className="h3-empty-state">No shots.</div>}
            {drag && drag.gap != null && <div className="h3-drop-marker" style={{ left: drag.x }} />}
            {ext?.kind === "between" && <div className="h3-drop-marker h3-drop-new" style={{ left: ext.x }} title="Drop: a new shot here" />}
            {sound && (
              <LaneHeight.Provider value={laneH}>
                <SoundLanes ep={ep} st={st} other={other} items={items} innerRef={innerRef} fps={fps} zoom={zoom}
                  measureKey={`${zoom}|${clipH}|${trim?.shot ?? ""}|${trim?.trimIn ?? ""}|${trim?.trimOut ?? ""}|${size.width}`} />
              </LaneHeight.Provider>
            )}
            {sound && (
              <div className="h3-tl-split" style={{ bottom: LANES_H }} role="separator" aria-orientation="horizontal"
                title="Drag: the clips' height against the sound lanes' (remembered) · double-click: as it came"
                onPointerDown={onSplitDown} onClick={(e) => e.stopPropagation()}
                onDoubleClick={(e) => { e.stopPropagation(); setLaneWant(LANE_DEFAULT); }} />
            )}
            <Playhead trackRef={innerRef} wrapRef={wrapRef} zoom={zoom} />
            <SnapTicks trackRef={innerRef} zoom={zoom} />
            <ColorDefs prefix="t" />
          </div>
        )}
      </div>
      {join && (
        <div className="h3-trim-tip" style={{ left: join.px + 14, top: join.py - 34 }}>
          {join.shot} · {{ fade_in: "fade in", fade_out: "fade out", dissolve: "dissolve" }[join.key]}{" "}
          {join.frames ? framesLabel(join.frames, fps) : "off"}
          <br />
          <span className="h3-muted">
            {join.from ? `was ${framesLabel(join.from, fps)}` : "new"}{join.frames >= JOIN_MAX ? ` · at most ${JOIN_MAX} frames` : ""} · Esc cancels
          </span>
        </div>
      )}
      {trim && trimShot && trimItem && (
        <div className="h3-trim-tip" style={{ left: trim.px + 14, top: trim.py - 34 }}>
          {trim.held != null ? `${trim.shot} · held ${framesLabel(trim.held, fps)}`
            : `${trim.shot} · ${trim.side === "in" ? "head" : "tail"} trim ${framesLabel(trim.side === "in" ? trim.trimIn : trim.trimOut, fps)}`}
          {trim.held == null && trim.beat && (
            <span className={`h3-trim-beat${trim.beat.down ? " h3-down" : ""}`}> · cuts on {trim.beat.down ? "the downbeat" : "the beat"}, {trim.beat.label} ({fmtClock(trim.beat.t)})</span>
          )}
          <br />
          <span className="h3-muted">
            {trim.held != null ? `a held picture: as long as you drag it (was ${fmtSeconds((trimItem.total ?? 0) / fps)})`
              : `clip ${fmtSeconds(Math.max(1, (trimItem.total ?? 0) - trim.trimIn - trim.trimOut) / fps)} of ${fmtSeconds((trimItem.total ?? 0) / fps)}`}{trim.held == null && trim.beats ? " · snaps to the music's beats (hold Alt: frame by frame)" : ""} · Esc cancels
          </span>
        </div>
      )}
    </div>
  );
}

const NO_TAKES: Set<number> = new Set();
