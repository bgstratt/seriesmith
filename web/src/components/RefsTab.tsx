// The Refs sidebar tab (Phase 5): every ref in the series config, grouped, with its live
// file, its candidates (takes), pick / generate / import / compare, and the
// ref's prompt and settings override.

import { Fragment, memo, useEffect, useMemo, useRef, useState, type CSSProperties, type MouseEvent } from "react";
import {
  clearRef, copyText, discardRefTake, dismissMissingResult, dropFilesFromDrag, focusRef, generateMissing, generateRef, keyframeFromTake, loadRefs, loadRefsAfterShots, openBrowse,
  openFrameUse, openGallery, openImageCompare, openRefFile, openSeriesForm, openSubjectCard, pickRef, revertRefOverride, saveRefOverride, selectRefTake, setRefDefault, setRefsFilter, toggleRefOpen,
  openTrackPanel, saveOwnPreset,
} from "../actions";
import { CARD_KINDS, type CardKind } from "../lib/seriesForm";
import { useView } from "../lib/viewPref";
import { addFromFiles, fileDrop } from "../dropAdd";
import { LazyBg } from "./LazyBg";
import {
  cutNeighbour, isKeyframeRef, keyframeBlocks, keyframeGroups, keyframeOf, keyframePlan, keyframeSource, methodLabel, methodTitle,
  needLabel,
} from "../lib/keyframes";
import { errText } from "../api";
import { api, host } from "../host";
import { shortName, tn } from "../lib/format";
import {
  defaultOf, editRefsFor, editRefsText, imageModeText, imageTargets, isEditTarget, refDefaultSourceLabel,
  refTargetKind, refTargetOf, refsSnippet, type RefTargetKind,
} from "../lib/imageTargets";
import { TURN_ANGLES_LABEL, TURN_TARGET, turnPlan } from "../lib/turn";
import { voiceCapNotes, voiceModeText, voiceSampleTargets } from "../lib/voice";
import { ProviderVoices } from "./ProviderVoices";
import { VoiceCandidate, VoiceGenerateBar, VoiceLive } from "./VoiceRef";
import { dragHasFiles, missingResultText } from "../lib/lookback";
import { keptAt, readDraft, useDraft } from "../lib/drafts";
import { formFromDetail, isDirty, overrideFields, type OverrideForm, type OverrideSource } from "../lib/overrideForm";
import { pickWarning, readinessBadge, targetOptionText } from "../lib/readiness";
import { ownsLive, sharedNote } from "../lib/shared";
import {
  MEDIUM_VIEW, SHEET_VIEW, VIEWS, blockedShots, canGenerate, groupRefs, hasSeparateViews, hasViews, viewMade, missingPlan, isAudioRef, pickedOf, pickedTake, refCounts, takeFile, takeUsable, takesOf,
  unpickedViews, usedBy, viewLabel, viewOf, type RefFilter,
} from "../lib/refs";
import type { GalleryGroup } from "../lib/gallery";
import { findTarget, isHosted, targetLabel, targetShort } from "../lib/targets";
import { store, useApp } from "../store";
import { TUNABLE_PARAMS, type OverrideFields as OverrideFieldValues, type Ref, type RefEffective, type RefParams, type OwnerTake, type RefTake, type SeedMode, type Target } from "../types";
import { sizeCheck, sizeRule } from "../lib/size";
import { knobFields, knobsOf, takeSettings, type Knobs } from "../lib/refSettings";
import { useRefDefaults, useStatus } from "./hooks";
import { ModelOptions, ModelsButton, useTargets } from "./Targets";
import { OverrideFields } from "./OverrideFields";
import { EpisodeHead, PassToggle } from "./ShotsTab";
import { Progress } from "./Thumb";
import { DropSlot, SupplyPicker, UploadButton } from "./Upload";
import { EditForm, editSourceText } from "./RefEdit";
import { PanoSection } from "./PanoViewer";
import { TourSection } from "./TourSection";
import { voicesMissing } from "../lib/refs";
import { DubTracksSection } from "./DubTracks";
import { SoundRefsSections } from "./SoundRefs";

const FILTERS: { id: RefFilter; label: string; title: string }[] = [
  { id: "episode", label: "this episode", title: "Refs used by this episode's shots (this pass)" },
  { id: "all", label: "all", title: "Everything in the series config, used or not" },
  { id: "missing", label: "missing", title: "Refs whose file isn't on disk" },
];

export const KEYFRAMES_EMPTY = "No shot's target reads keyframes. Use a previous shot's frame (right-click a shot) or import one";
const NO_FILE = "series.json names no file for this (e.g. a voice-only character has no sheet)";

/**
 * "Refs render with: Krea 2 ✓ · Keyframes with: Flux 2 Klein edit ✓ · Edits
 * with: …". Each is a picker over the image targets (Edits: only those that can
 * edit). A choice is the episode's (PUT
 * /seriesmith/refs/defaults, kept in overrides.json); the first option goes back to
 * the series config's (or the built-in) default. An episode choice offers the
 * series.json snippet that makes it permanent.
 */

/** A crop's picture upscaled: queued (plates.py); the row updates as the job ends. */
async function upscaleCrop(ep: string, id: string, how: CropHow): Promise<void> {
  try {
    const res = await api().refsUpscaleCrop({ ep, crops: [id], ...how });
    if (res.queued.length) host().toast("success", `${id}: upscale queued`, "Its picture is replaced when the job ends.");
    else host().toast("warn", `${id} wasn't upscaled`, res.skipped.map((x) => x.why).join("; "));
  } catch (e) {
    host().toast("error", `${id} wasn't upscaled`, errText(e));
  }
}

/** What upscales a crop: Kandinsky ImageSR at a creativity, or one of Steppe's (plates.STEPPE). */
type CropHow = { creativity: number; model?: string };
const STEPPE: Record<string, string> = {
  "steppe_ayvae_2d_500M_base.safetensors": "Steppe 2x",
  "steppe_ayvae_2d_500M_1step.safetensors": "Steppe 4x",
};
const howKey = (h: CropHow) => (h.model ? h.model : `k${h.creativity}`);
const keyHow = (k: string): CropHow => (k in STEPPE ? { creativity: 0, model: k } : { creativity: Number(k.slice(1)) });

/** A crop's Upscale and what it runs on: what its picture was made with, else Kandinsky at 0. */
function CropUpscale({ ep, r }: { ep: string; r: Ref }) {
  const [how, setHow] = useState<CropHow>(
    r.upscaled && r.upscaled in STEPPE ? { creativity: 0, model: r.upscaled } : { creativity: r.creativity ?? 0 });
  const made = r.upscaled ? (STEPPE[r.upscaled] ?? r.upscaled) + (r.creativity != null ? `, creativity ${r.creativity}` : "") : "";
  const runsOn = how.model ? STEPPE[how.model] : "Kandinsky ImageSR";
  return (
    <>
      <button className="h3-btn h3-small"
        title={r.upscaled
          ? `Upscaled with ${made}. Upscale again: queue its part of ${r.of}'s plate through ${runsOn} once more.`
          : `Stretched from ${r.of}'s plate. Upscale: queue its part of that plate through ${runsOn} (Features, Upscaling) on this machine's ComfyUI, for the detail a stretch can't give. ${r.of} itself isn't touched.`}
        onClick={(e) => { e.stopPropagation(); void upscaleCrop(ep, r.id.replace(/^location:/, ""), how); }}>
        {r.upscaled ? "Upscale again" : "Upscale"}
      </button>
      <select className="h3-in h3-small" value={howKey(how)} aria-label="Upscaler"
        title="What upscales it. Kandinsky's creativity, 0 to 8: how much detail of its own it adds; 0 keeps closest to the plate, higher draws in more that isn't there, and a shot copies what its plate shows. Steppe 2x and 4x: Steppe 2.0 (Features, Upscaling)."
        onClick={(e) => e.stopPropagation()} onChange={(e) => setHow(keyHow(e.target.value))}>
        {Array.from(new Set([0, 1, 2, 3, 4, 5, 6, 7, 8, how.model ? 0 : how.creativity])).sort((a, b) => a - b)
          .map((n) => <option key={n} value={`k${n}`}>Kandinsky, creativity {n}</option>)}
        {Object.entries(STEPPE).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
      </select>
    </>
  );
}

export function ImageModelBar({ open0 = false }: { open0?: boolean }) {
  const { list } = useTargets();
  const defaults = useRefDefaults();
  const busy = useApp((s) => s.busy);
  const [open, setOpen] = useState(open0);
  const images = imageTargets(list);
  const voices = voiceSampleTargets(list);
  if (!list || (!images.length && !voices.length)) return null;
  const voiceModel = findTarget(list, defaultOf(defaults, "voices").target);
  const row = (kind: RefTargetKind, label: string) => {
    const choices = kind === "voices" ? voices : kind === "edits" || kind === "turns" ? images.filter(isEditTarget) : images;
    if (!choices.length) return null;
    const { target: cur, source: src } = defaultOf(defaults, kind);
    const t = findTarget(list, cur);
    const warn = pickWarning(targetLabel(list, cur), t?.readiness);
    const badge = readinessBadge(t?.readiness);
    const editor = src === "editor";
    const what = kind === "voices" ? voiceModeText(t) || "audio model"
      : kind === "edits" ? `The model that edits a picture: Edit, Relight, Turn (on Automatic, when Qwen 2.1 + angles isn't installed), an angle (of:) from its place.${defaults.editsPerson !== cur ? ` Characters use ${targetLabel(list, defaults.editsPerson)} unless you choose a model here.` : ""} ${imageModeText(t) || ""}`.trim()
      : kind === "turns" ? `The model ↻ Turn draws a character's view on. ${TURN_ANGLES_LABEL} turns a figure best (the multiple-angles LoRA); any other edit model is told the turn in words. Automatic: ${TURN_ANGLES_LABEL} when it's installed, else the Edits model.`
      : imageModeText(t) || "image model";
    // what the voice model can and can't do, kept on the label's mouseover
    const notes = kind === "voices" && t ? `${targetLabel(list, t.id)}: ${voiceModeText(t)}.\n${voiceCapNotes(t).join("\n")}` : "";
    return (
      <span className="h3-row" style={{ gap: 4 }}>
        <span className="h3-muted h3-small" title={notes || undefined} style={notes ? { cursor: "help", textDecoration: "underline dotted" } : undefined}>{label}</span>
        <select
          className="h3-in"
          value={editor ? cur : ""}
          disabled={!!busy[`refdefaults|${kind}`]}
          title={`${what}${badge ? ` · ${badge.title}` : ""}\nNow: ${targetLabel(list, cur)} (${refDefaultSourceLabel(src)}). A choice here is this episode's; a ref with its own model keeps it.`}
          onChange={(e) => void setRefDefault(kind, e.target.value || null)}
        >
          <option value="">{editor ? "(back to the series config's default)"
            : kind === "turns" && !cur ? `Automatic: ${TURN_ANGLES_LABEL} if installed, else the Edits model`
            : `${cur ? targetLabel(list, cur) : "none can edit"} (${refDefaultSourceLabel(src)})`}</option>
          <ModelOptions targets={choices} text={(x) => kind === "turns" && x.id === TURN_TARGET
            ? `${targetOptionText({ ...x, label: TURN_ANGLES_LABEL })} (best for turning)`
            : `${targetOptionText(x)}${kind === "voices" ? (x.kind === "video" ? " (sound only)" : "") : kind === "edits" || kind === "turns" ? "" : isEditTarget(x) ? " · edit" : ""}`} />
        </select>
        <ModelsButton />
        {warn && <span className={warn.severity === "err" ? "h3-err h3-small" : "h3-warn h3-small"} title={warn.text}>{warn.severity === "err" ? "not ready" : "degraded"}</span>}
      </span>
    );
  };
  const ALL: RefTargetKind[] = ["refs", "keyframes", "edits", "turns", "voices"];
  const custom = ALL.filter((k) => defaultOf(defaults, k).source === "editor");
  const WHAT: Record<RefTargetKind, string> = { refs: "refs", keyframes: "keyframes", edits: "edits", turns: "turns", voices: "voice samples" };
  // folded: the models in a line, and whether one isn't ready
  const kinds = ALL.filter((k) => (k === "voices" ? voices : k === "edits" || k === "turns" ? images.filter(isEditTarget) : images).length > 0);
  const names = kinds.map((k) => {
    const id = defaultOf(defaults, k).target;
    if (k === "turns") return id === TURN_TARGET ? TURN_ANGLES_LABEL : id ? targetLabel(list, id) : "turns: automatic";
    return targetLabel(list, id) || "none";
  });
  const warns = kinds.map((k) => {
    const cur = defaultOf(defaults, k).target;
    return pickWarning(targetLabel(list, cur), findTarget(list, cur)?.readiness);
  }).filter(Boolean);
  return (
    <div className="h3-col" style={{ gap: 6 }}>
      <div className="h3-row" style={{ gap: 6 }}>
        <span className="h3-muted h3-small h3-nowrap">Made with</span>
        <span className="h3-small h3-ell h3-grow" title={kinds.map((k, i) => {
          const t = findTarget(list, defaultOf(defaults, k).target);
          return `${WHAT[k]}: ${names[i]}` + (k === "voices" && t ? `\n  ${voiceCapNotes(t).join("\n  ")}` : "");
        }).join("\n")}>{names.join(" · ")}</span>
        {warns.length > 0 && !open && (
          <span className={warns.some((w) => w!.severity === "err") ? "h3-err h3-small" : "h3-warn h3-small"}
            title={warns.map((w) => w!.text).join("\n")}>{warns.some((w) => w!.severity === "err") ? "not ready" : "degraded"}</span>
        )}
        <button className="h3-link h3-small h3-nowrap" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? "Done" : "Change"} <i className={`pi pi-chevron-${open ? "up" : "down"}`} style={{ fontSize: 9 }} />
        </button>
      </div>
      {open && (
        <div className="h3-col" style={{ gap: 6 }}>
          {row("refs", "Refs render with:")}
          {row("keyframes", "Keyframes with:")}
          {row("edits", "Edits with:")}
          {row("turns", "Turns with:")}
          {row("voices", "Voices with:")}
        </div>
      )}
      {voiceModel?.service && voiceModel.service_voices && (
        <details className="h3-small">
          <summary style={{ cursor: "pointer" }}>Listen to {voiceModel.service_label ?? voiceModel.service}'s voices</summary>
          <div style={{ marginTop: 4 }}><ProviderVoices service={voiceModel.service} /></div>
        </details>
      )}
      {custom.map((k) => {
        const id = defaultOf(defaults, k).target;
        return (
          <div key={k} className="h3-note h3-note-info h3-small">
            This episode generates {WHAT[k]} with {targetLabel(list, id)} (kept in overrides.json; series.json isn't changed).
            To make it the series default, add to series.json:{" "}
            <code className="h3-mono">{refsSnippet(k, id)}</code>{" "}
            <button className="h3-link" onClick={() => void copyText(refsSnippet(k, id), "Snippet")}>copy</button>{" "}
            <button className="h3-link" onClick={() => void setRefDefault(k, null)}>back to the series default</button>
          </div>
        );
      })}
    </div>
  );
}

/**
 * P8: where a character's live sheet came from -- one supplied as a take, the
 * four views stitched, or (no take at all) a file put in the folder by hand,
 * which is a perfectly good way to supply one and is left alone.
 */
function SheetLine({ r, ep }: { r: Ref; ep: string }) {
  if (hasSeparateViews(r)) {
    const none = VIEWS.filter((v) => v.sent && !v.sent.startsWith("only") && !viewOf(r, v.view)?.file?.exists).map((v) => v.label);
    return (
      <div className="h3-small h3-muted">
        Separate pictures: each shot sends the one its size asks for, or the one its <code>view:</code> line names.
        {none.length > 0 && ` No ${none.join(" or ")} yet: the nearest one is sent instead.`}
      </div>
    );
  }
  if (!r.exists) return null;
  if (r.live_from === SHEET_VIEW) {
    const t = r.picked;
    return (
      <div className="h3-small h3-muted">
        The live sheet is a supplied one{t ? ` (${tn(t)})` : ""}. Picking all four views stitches over it.
      </div>
    );
  }
  if (r.live_from === "views") {
    return <div className="h3-small h3-muted">The live sheet is stitched from the four picked views.</div>;
  }
  if (r.live_owner && !ownsLive(r, ep)) {
    // a shared sheet another episode picked: say so, its candidates are below
    return (
      <div className="h3-small h3-muted">
        The live {r.panels === 1 ? "picture" : "sheet"} is {r.live_owner}'s pick, shared with this episode: its
        candidates are {r.live_owner}'s, below. A pick here replaces it for every episode that reads it.
      </div>
    );
  }
  return (
    <div className="h3-small h3-muted">
      The live sheet was put there outside the editor — it is used as it is. Drop one here to
      keep it as a candidate instead.
    </div>
  );
}

/** A keyframe's actions: continuity, a generated still, import, clear. */
function KeyframeActions({ r }: { r: Ref }) {
  const k = keyframeOf(r);
  const pass = useApp((s) => s.pass);
  const st = useStatus();
  const refs = useApp((s) => (s.ep ? s.refs[s.ep] : undefined));
  const defaults = useRefDefaults();
  const { list } = useTargets();
  const busyFrame = useApp((s) => !!k && !!s.busy[`keyframe|${k.shot}|${k.which}`]);
  const busyGen = useApp((s) => !!s.busy[`refgen|${r.id}`] || !!s.busy[`refimport|${r.id}`]);
  const busyClear = useApp((s) => !!s.busy[`refclear|${r.id}`]);
  if (!k) return null;
  const src = cutNeighbour(st, k.shot, k.which === "first" ? -1 : 1);
  const srcSt = src ? st?.shots.find((x) => x.shot === src) : undefined;
  const srcOk = !!srcSt && srcSt.cut.take != null && srcSt.cut.usable;
  const tg = refTargetOf(r, defaults);
  const target = findTarget(list, tg.target);
  const plan = editRefsFor(r, target, refs ?? []);
  const gen = canGenerate(r);
  const cont = k.which === "first" ? "From previous shot" : "From next shot";
  return (
    <div className="h3-col" style={{ gap: 2 }} onClick={(e) => e.stopPropagation()}>
      <div className="h3-row h3-wrap" style={{ gap: 4 }}>
        <button
          className="h3-btn"
          disabled={busyFrame || !src}
          title={src
            ? `A new candidate: ${src}'s ${k.which === "first" ? "last" : "first"} frame, from the take the ${pass} cut uses${srcOk ? "" : ` (${src} has no usable take yet)`}. It goes live if ${k.shot} has no ${k.which} keyframe yet.`
            : `${k.shot} has no ${k.which === "first" ? "previous" : "next"} shot in the ${pass} cut`}
          onClick={() => void keyframeFromTake({ shot: k.shot, which: k.which })}
        >
          <i className={busyFrame ? "pi pi-spin pi-spinner" : "pi pi-link"} /> {cont}{src ? ` (${src})` : ""}
        </button>
        <button
          className="h3-btn"
          disabled={busyGen || !gen}
          title={gen
            ? `A still of ${k.shot}'s ${k.which === "first" ? "opening" : "closing"} moment, made with ${editRefsText(list, tg.target, plan)}`
            : r.why_not || "This server doesn't generate keyframes"}
          onClick={() => void generateRef({ ref: r.id, view: null, count: 1, seed_mode: "auto", seed: null, prompt: null, model: null, loras: null, steps: null, note: "" })}
        >
          <i className={busyGen ? "pi pi-spin pi-spinner" : "pi pi-sparkles"} /> Generate
        </button>
        <UploadButton refId={r.id} view={null} kind="image" title={`Upload an image from this computer as ${k.shot}'s ${k.which} keyframe, live at once (or drop one on this row)`} />
        <button
          className="h3-btn"
          disabled={busyGen}
          title="Import an image from the ComfyUI machine as a new candidate"
          onClick={() => openBrowse({ purpose: "import", ref: r.id, view: null, files: "image" })}
        >
          <i className="pi pi-download" /> Import…
        </button>
        <button
          className="h3-btn h3-danger"
          disabled={busyClear || !r.exists}
          title={r.exists
            ? `Remove the live ${k.which} keyframe (the candidates stay). ${r.need === "required" ? `${k.shot} can't render without one.` : `${k.shot} then renders without it.`}`
            : "No live keyframe to clear"}
          onClick={() => void clearRef(r.id)}
        >
          <i className="pi pi-times" /> Clear
        </button>
      </div>
      {gen && isEditTarget(target) && (
        <span className="h3-small h3-muted" title="An edit model keeps the characters' look: it gets their picked views and the plate as reference images">
          Generate uses {editRefsText(list, tg.target, plan)}
        </span>
      )}
    </div>
  );
}

/** A character's face for its thumbnail: the face view's live pick, else the
 * three-quarter view's, else the sheet's last panel (the face) cropped. null
 * for anything else, or a character with no picture yet. */
function faceOf(ep: string, r: Ref): { style: CSSProperties; what: string } | null {
  if (!hasViews(r)) return null;
  // one whole picture of them (`sheet_panels: 1`): that, not a crop of it
  if (r.panels === 1 && !r.panels_conflict && r.exists && r.path && !viewMade(r, "04_face")) {
    return { what: "its picture", style: {
      backgroundImage: `url("${api().thumbUrl(ep, r.path, 512, r.sha1)}")`, backgroundSize: "cover", backgroundPosition: "center top",
    } };
  }
  for (const [tag, what] of [["04_face", "its face"], ["01_threequarter", "its three-quarter view"]] as const) {
    const v = r.views!.find((x) => x.view === tag);
    const t = v?.picked != null ? v.takes.find((x) => x.take === v.picked) : undefined;
    const file = (t ? takeFile(t) : null) ?? (v?.file?.exists ? v.file.path : null);
    if (file) {
      return { what, style: { backgroundImage: `url("${api().thumbUrl(ep, file, 512)}")`, backgroundSize: "cover", backgroundPosition: "center top" } };
    }
  }
  if (r.exists && r.path) {
    return { what: "its face, from the sheet", style: {
      backgroundImage: `url("${api().thumbUrl(ep, r.path, 1024, r.sha1)}")`, backgroundSize: "400% auto", backgroundPosition: "100% 25%",
    } };
  }
  return null;
}

/** A character marked one whole picture whose picture is a sheet of panels. */
const PANELS_TITLE = "Its picture is a four-panel sheet, but series.json marks it one whole picture (sheet_panels: 1), "
  + "so renders send the whole strip as one picture. Open it (the pencil) and set Picture layout to the four-panel sheet.";

/** A ref's live file (the one renders read), or a "missing" placeholder. */
function LiveThumb({ ep, r, size, fill }: { ep: string; r: Ref; size: number; fill?: string }) {
  // a board tile: the tile's width, at `fill`'s aspect ratio
  const box = fill ? { width: "100%", height: "auto", aspectRatio: fill } : { width: size, height: size };
  if (!r.path && isAudioRef(r)) {
    // Phase 9c-B: a character the series config gives no `voice_sample`; a
    // pick writes refs/voices/<id>.wav and that line
    return (
      <div className="h3-refthumb h3-thumb h3-empty" style={box} title="No voice sample yet: generate one (or take a line from a take) and pick it, and series.json gains the voice_sample line.">
        <i className="pi pi-volume-off" style={{ fontSize: size / 2.6 }} />
        <span className="h3-thumb-label">no sample</span>
      </div>
    );
  }
  if (!r.path) {
    // the series config names no file for it (a voice-only character has no sheet)
    return (
      <div className="h3-refthumb h3-thumb h3-empty" style={box} title={NO_FILE}>
        <span className="h3-thumb-label">no file</span>
      </div>
    );
  }
  if (isAudioRef(r)) {
    return (
      <div className={`h3-refthumb h3-thumb${r.exists ? "" : " h3-empty h3-missing"}`} style={box} title={r.exists ? r.path : `${r.path} isn't on disk: drop an audio file here, or Upload…`}>
        <i className="pi pi-volume-up" style={{ fontSize: size / 2.6 }} />
        {!r.exists && <span className="h3-thumb-label">missing</span>}
      </div>
    );
  }
  // a character: its face, which reads at this size where the four-panel sheet
  // doesn't (the sheet is in the open row, and double-click opens it)
  const face = faceOf(ep, r);
  if (face) {
    return (
      <LazyBg className="h3-refthumb h3-thumb h3-face" style={{ ...box, ...face.style }}
        title={`${r.name}: ${face.what}${r.exists ? ` (the sheet: ${r.path})` : ""}`} />
    );
  }
  if (!r.exists) {
    return (
      <div className="h3-refthumb h3-thumb h3-empty h3-missing" style={box} title={`${r.path} isn't on disk${hasViews(r) ? "" : ": drop an image here, or Upload…"}`}>
        <span>missing</span>
      </div>
    );
  }
  return (
    <LazyBg
      className="h3-refthumb h3-thumb"
      style={{ ...box, backgroundImage: `url("${api().thumbUrl(ep, r.path, fill ? 512 : 128, r.sha1)}")`, backgroundSize: "contain" }}
      title={r.path}
    />
  );
}

/** Progress of a queued candidate, if ComfyUI is running it now. */
function useCandidateProgress(ref: string, view: string | null, take: number): { value: number; max: number } | undefined {
  return useApp((s) => {
    const pid = s.running;
    if (!pid) return undefined;
    const r = s.refPrompts[pid];
    if (!r || r.ref !== ref || (r.view ?? null) !== view || r.take !== take) return undefined;
    return s.progress[pid];
  });
}

const Candidate = memo(function Candidate({ ep, r, view, t, live, selected }: {
  ep: string; r: Ref; view: string | null; t: RefTake; live: boolean; selected: boolean;
}) {
  const prog = useCandidateProgress(r.id, view, t.take);
  // a voice's candidate is `audio` (its `image` is null)
  const file = takeFile(t);
  // a voice's is played whole; a picture's shown small (the viewer opens it whole)
  const url = file ? (isAudioRef(r) ? api().refFileUrl(ep, file) : api().thumbUrl(ep, file, 256)) : null;
  const click = (e: MouseEvent) => {
    // read at click time, so candidates don't all re-render on every selection
    const sel = store.get().refSel;
    if ((e.ctrlKey || e.metaKey) && sel && sel.ref === r.id && sel.view === view && sel.take !== t.take) {
      openImageCompare(r.id, view, sel.take, t.take);
      return;
    }
    selectRefTake(r.id, view, selected ? null : t.take);
  };
  const title = [
    `${tn(t.take)} · ${t.status}${live ? " · live" : ""} · ${t.source}${t.original_name ? ` (${t.original_name})` : ""}`,
    keyframeSource(t) ? `from ${keyframeSource(t)}` : "",
    t.seed ? `seed ${t.seed}` : "",
    t.note ? `“${t.note}”` : "",
    t.save_notes && t.status === "failed" ? t.save_notes : "",
    "click: select · ctrl/⌘-click: compare with the selected · double-click: open in the viewer",
  ].filter(Boolean).join("\n");
  // Phase 9c-B: a voice candidate plays, and draws its waveform
  if (isAudioRef(r)) return <VoiceCandidate ep={ep} r={r} t={t} live={live} selected={selected} onClick={click} />;
  return (
    <div
      className={`h3-cand${selected ? " h3-sel" : ""}${live ? " h3-live" : ""}`}
      onClick={click}
      onDoubleClick={() => openImageCompare(r.id, view, t.take, live ? null : pickedOf(r, view))}
      title={title}
    >
      <LazyBg
        className={`h3-cand-img h3-thumb${url && t.status === "ok" ? "" : " h3-empty"}`}
        style={{
          ...(url && t.status === "ok" ? { backgroundImage: `url("${url}")` } : {}),
          // a single-image ref shows each candidate whole, at its own shape
          // (a 16:9 plate isn't cropped to a square); the view columns stay square
          ...(!view ? { aspectRatio: t.width && t.height ? `${t.width} / ${t.height}` : r.kind === "location" ? "16 / 9" : "1", backgroundSize: "contain" } : {}),
        }}
      >
        {!(url && t.status === "ok") && <span className={t.status === "failed" ? "h3-err" : ""}>{t.status}</span>}
        <span className="h3-thumb-label">{tn(t.take)}{t.source === "imported" ? " ⤓" : t.source === "edited" ? ` ✎${t.edit?.take != null ? ` ← ${tn(t.edit.take)}` : ""}` : t.source === "frame" && t.from ? ` ← ${t.from.shot}` : ""}</span>
        {live && <span className="h3-cand-live">live</span>}
      </LazyBg>
      {prog && <Progress value={prog.value} max={prog.max} />}
    </div>
  );
});

function CandidateGrid({ ep, r, view, cols }: { ep: string; r: Ref; view: string | null; cols?: boolean }) {
  const sel = useApp((s) => s.refSel);
  const takes = takesOf(r, view);
  const picked = pickedOf(r, view);
  return (
    <div className={cols ? "h3-cand-col" : isAudioRef(r) ? "h3-col" : `h3-cand-grid h3-cand-single${r.kind === "location" ? " h3-cand-wide" : ""}`}>
      {[...takes].reverse().map((t) => (
        <Candidate
          key={t.take}
          ep={ep}
          r={r}
          view={view}
          t={t}
          live={picked === t.take}
          selected={!!sel && sel.ref === r.id && sel.view === view && sel.take === t.take}
        />
      ))}
      {!takes.length && <div className="h3-muted h3-small h3-cand-none">no candidates</div>}
    </div>
  );
}

/** The selected candidate's actions: pick, compare, discard, details. */
/** A candidate's prompt: its start, and the whole of it in a box to select
 * (a click selects it all) or Copy, to run it elsewhere. */
function PromptText({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  const short = text.length > 180 ? text.slice(0, 179) + "…" : text;
  return (
    <span className="h3-col" style={{ gap: 4, minWidth: 0 }}>
      <span className="h3-small">
        {open ? null : short}{" "}
        <button className="h3-link h3-small" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "hide" : "show all"}</button>
        {" · "}
        <button className="h3-link h3-small" onClick={() => void copyText(text, "Prompt")}>copy</button>
      </span>
      {open && (
        <textarea className="h3-in h3-prompt-box" readOnly value={text} rows={Math.min(14, Math.max(4, Math.ceil(text.length / 70)))}
          aria-label="The prompt" onFocus={(e) => e.currentTarget.select()} />
      )}
    </span>
  );
}

function Selection({ r }: { r: Ref }) {
  const sel = useApp((s) => (s.refSel && s.refSel.ref === r.id ? s.refSel : null));
  const busy = useApp((s) => !!s.busy[`refpick|${r.id}`]);
  const busyDiscard = useApp((s) => !!sel && !!s.busy[`refdiscard|${r.id}|${sel.view ?? ""}|${sel.take}`]);
  const [editing, setEditing] = useState<string | null>(null);
  const busySettings = useApp((s) => !!s.busy[`refoverride|${r.id}`]);
  if (!sel) return null;
  const t = takesOf(r, sel.view).find((x) => x.take === sel.take);
  if (!t) return null;
  const picked = pickedOf(r, sel.view);
  const live = picked === t.take;
  const usable = takeUsable(t);
  return (
    <div className="h3-ref-sel">
      <div className="h3-row h3-wrap">
        <b>{tn(t.take)}</b>
        {sel.view && <span className="h3-muted">{viewLabel(sel.view)}</span>}
        <span className="h3-muted h3-small">{t.status} · {t.source}{t.seed ? ` · seed ${t.seed}` : ""}</span>
        <span className="h3-grow" />
        <button className="h3-btn h3-primary" disabled={!usable || live || busy} title={live ? "Already the live file" : `Copy ${tn(t.take)} to ${r.path}${sel.view ? " (and stitch the sheet once all four views are picked)" : ""}`} onClick={() => void pickRef(r.id, sel.view, t.take)}>
          <i className="pi pi-check" /> {live ? "Live" : "Pick"}
        </button>
        {!isAudioRef(r) && (
          <button
            className="h3-btn"
            disabled={!usable}
            title={picked != null && !live ? `Open ${tn(t.take)} (A) against the live ${tn(picked)} (B)` : "Open in the viewer"}
            onClick={() => openImageCompare(r.id, sel.view, t.take, picked != null && !live ? picked : null)}
          >
            <i className="pi pi-clone" /> {picked != null && !live ? "Compare with live" : "View"}
          </button>
        )}
        {!isAudioRef(r) && (t.source === "generated" || t.source === "edited") && t.status === "ok" && (
          <button
            className="h3-btn"
            disabled={busySettings}
            title={`Make ${tn(t.take)}'s seed, model, LoRAs, steps, cfg, sampler and size ${sel.view ? `${viewLabel(sel.view)}'s` : "this ref's"} settings, for the next Generate (the prompt stays as it is)`}
            onClick={() => void saveRefOverride(r.id, takeSettings(t, isKeyframeRef(r)), sel.view)}
          >
            <i className="pi pi-replay" /> Use these settings
          </button>
        )}
        {!isAudioRef(r) && sel.view !== SHEET_VIEW && (
          <button
            className={`h3-btn${editing === `${sel.view}|${t.take}` ? " h3-on" : ""}`}
            disabled={!usable}
            title={`Change ${tn(t.take)} with an edit model (“remove the people”, “a red coat”): the result is a new candidate`}
            onClick={() => setEditing(editing === `${sel.view}|${t.take}` ? null : `${sel.view}|${t.take}`)}
          >
            <i className="pi pi-pencil" /> Edit…
          </button>
        )}
        {live && (
          <button
            className="h3-btn h3-danger"
            title={isKeyframeRef(r)
              ? "Clear: remove the live keyframe (the candidates stay); the shot renders without one"
              : "Remove the live file (the candidates stay). The shots that use it are blocked until you pick one again."}
            onClick={() => void clearRef(r.id, sel.view)}
          >
            <i className="pi pi-times" /> {isKeyframeRef(r) ? "Clear" : "Unpick"}
          </button>
        )}
        <button
          className="h3-btn h3-danger"
          disabled={t.status === "queued" || busyDiscard}
          title={t.status === "queued"
            ? "Still queued: it can be discarded once it has finished or failed"
            : `Move ${tn(t.take)} to refs/_takes/_trash (nothing is deleted)${live ? "; it is live, so the ref is cleared too" : ""}`}
          onClick={() => void discardRefTake(r.id, sel.view, t.take)}
        >
          <i className={busyDiscard ? "pi pi-spin pi-spinner" : "pi pi-trash"} /> Discard
        </button>
      </div>
      {editing === `${sel.view}|${t.take}` && <EditForm r={r} view={sel.view} take={t.take} onDone={() => setEditing(null)} />}
      {(t.prompt || t.model || t.note || t.original_name || keyframeSource(t) || (t.source === "generated") || (t.status === "failed" && t.save_notes)) && (
        <div className="h3-kv">
          {t.source === "edited" && t.edit && (
            <>
              <span>edited</span>
              <span title={t.edit.wrap === false ? "Sent as typed" : "The instruction, with the rest of the picture named as fixed"}>
                {editSourceText(t.edit)}: “{t.edit.instruction}”
                {t.edit.with?.length ? ` · with ${t.edit.with.map((w) => `${w.ref}${w.view ? ` (${viewLabel(w.view)})` : ""}`).join(", ")}` : ""}
                {t.status === "ok" && !isAudioRef(r) && (
                  <>
                    {" "}
                    <button type="button" className="h3-link h3-small"
                      title="Keep this instruction as a relight of yours, with this picture as its tile, offered in every show under Yours"
                      onClick={() => void saveOwnPreset({ kind: "relight", [r.kind === "location" ? "place" : "subject"]: t.edit!.instruction },
                        "", { ref: r.id, view: sel.view, take: t.take })}>
                      <i className="pi pi-bookmark" /> save as a relight…
                    </button>
                  </>
                )}
              </span>
            </>
          )}
          {keyframeSource(t) && <><span>from</span><span>{keyframeSource(t)}</span></>}
          {t.source === "generated" && (
            <>
              <span>drawn</span>
              <span title={(t.references || []).length
                ? "An edit: these pictures were fed to the model as references"
                : "Text to image: the model was given the prompt and nothing else"}>
                {(t.references || []).length
                  ? `edited from ${(t.references || []).map((x) =>
                      `${x.name || x.id || "a reference"}${x.view ? ` (${viewLabel(x.view)})` : ""}`).join(", ")}`
                  : "from the prompt alone"}
              </span>
            </>
          )}
          {t.original_name && <><span>file</span><span>{t.original_name}</span></>}
          {t.target && <><span>model</span><span>{t.target}</span></>}
          {t.note && <><span>note</span><span>{t.note}</span></>}
          {t.model && <><span>file</span><span title={t.model}>{shortName(t.model, 40)}</span></>}
          {t.steps != null && <><span>steps</span><span>{t.steps}{t.cfg != null ? ` · cfg ${t.cfg}` : ""}{t.params && Object.keys(t.params).length ? ` · ${Object.entries(t.params).map(([k, v]) => `${k} ${v}`).join(" · ")}` : ""}{t.width && t.height ? ` · ${t.width}x${t.height}` : ""}</span></>}
          {t.status === "failed" && t.save_notes && <><span>error</span><span className="h3-err">{t.save_notes}</span></>}
          {t.prompt && <><span>prompt</span><PromptText text={t.prompt} /></>}
        </div>
      )}
      <div className="h3-muted h3-small">Ctrl/⌘-click another candidate to compare the two.</div>
    </div>
  );
}

/** Sizes a picture can be generated at (the model snaps them to its grid). */
export const PICTURE_SIZES = ["1344x768", "1536x864", "1920x1088", "2048x1152", "2688x1536", "1024x1024", "1536x1536", "2048x2048", "768x1344"];

/** A picture's size: its own (""), one of PICTURE_SIZES, or one typed ("custom…"). */
export function SizePick({ value, set, own }: { value: string; set: (v: string) => void; own?: string | null }) {
  const [custom, setCustom] = useState(false);
  const bad = custom && value ? sizeCheck(value, { multiple: 1, snap: false }) : null;
  return (
    <>
      <select className="h3-in" value={custom ? "custom" : value} title="The picture's size (the model snaps it to its own grid). The show's own sizes are in Series settings, Models."
        onChange={(e) => { const c = e.target.value === "custom"; setCustom(c); set(c ? value || own || "" : e.target.value); }}>
        <option value="">{own ? `${own.replace("x", "×")} (its own)` : "its own size"}</option>
        {PICTURE_SIZES.filter((x) => x !== own).map((x) => <option key={x} value={x}>{x.replace("x", "×")}</option>)}
        <option value="custom">custom…</option>
      </select>
      {custom && (
        <input className="h3-in" style={{ width: 96, ...(bad?.level === "err" ? { borderColor: "#e5534b" } : {}) }} value={value} placeholder="2048x2048"
          title={bad?.text ?? "Width x height, 256 to 4096 pixels a side"} onChange={(e) => set(e.target.value)} />
      )}
    </>
  );
}

function GenerateBar({ r }: { r: Ref }) {
  const busy = useApp((s) => !!s.busy[`refgen|${r.id}`] || !!s.busy[`refimport|${r.id}`]);
  const isChar = hasViews(r);
  const [view, setView] = useState<string>(isChar ? "" : "");
  const [count, setCount] = useState(1);
  // "" is the model's own size for this ref (its effective width x height)
  const [size, setSize] = useState("");
  const ownSize = r.effective?.width && r.effective?.height ? `${r.effective.width}x${r.effective.height}` : null;
  const [seedMode, setSeedMode] = useState<SeedMode>("auto");
  // a voice generates through its own bar (count, seconds and the line)
  const gen = canGenerate(r) && !isAudioRef(r);
  const importView = isChar ? view || null : null;
  const kind = isAudioRef(r) ? "audio" : "image";
  const [editing, setEditing] = useState(false);
  // the live picture: a character's picked views (the form picks which;
  // the view chosen here first), else the ref's file (one dropped in by hand
  // has no take to select, and this is how it gets edited)
  const pickedViews = isChar ? VIEWS.map((v) => v.view).filter((v) => viewMade(r, v)) : [];
  const live = isChar ? pickedViews.length > 0 : r.exists;
  const editView = isChar ? (view && pickedViews.includes(view) ? view : pickedViews[0] ?? null) : null;
  return (
    <>
    <div className="h3-row h3-wrap h3-genbar">
      {isChar && (
        <select className="h3-in" value={view} onChange={(e) => setView(e.target.value)} title="Which view to generate or import into">
          <option value="">all five views</option>
          {VIEWS.map((v) => <option key={v.view} value={v.view}>{v.label}</option>)}
        </select>
      )}
      {gen && (
        <>
          <select className="h3-in" value={count} onChange={(e) => setCount(Number(e.target.value))} title="How many candidates (each with its own seed)">
            {[1, 2, 3, 4].map((n) => <option key={n} value={n}>{n}×</option>)}
          </select>
          {!isAudioRef(r) && (
            <SizePick value={size} set={setSize} own={ownSize} />
          )}
          <span className="h3-seg" title="Seed: auto (the ref's pinned or stable seed for a first candidate, new after), new, or same as the last">
            {(["auto", "new", "same"] as SeedMode[]).map((m) => (
              <button key={m} className={seedMode === m ? "h3-on" : ""} onClick={() => setSeedMode(m)}>{m}</button>
            ))}
          </span>
          <button
            className="h3-btn h3-primary"
            disabled={busy}
            title={isChar && !view ? "Queue all five views, sharing one seed per candidate" : "Queue new candidates"}
            onClick={() => void generateRef({
              ref: r.id, view: isChar ? view || null : null, count, seed_mode: seedMode, seed: null,
              prompt: null, model: null, loras: null, steps: null, note: "", ...(size ? { size } : {}),
            })}
          >
            <i className={busy ? "pi pi-spin pi-spinner" : "pi pi-sparkles"} /> Generate {count > 1 ? `${count} takes` : "a take"}
          </button>
        </>
      )}
      <button
        className="h3-btn"
        disabled={busy || (isChar && !view)}
        title={isChar && !view ? "Choose a view to import into" : `Import ${isAudioRef(r) ? "an audio file" : "an image"} from the ComfyUI machine as a new candidate`}
        onClick={() => openBrowse({ purpose: "import", ref: r.id, view: importView, files: kind })}
      >
        <i className="pi pi-download" /> Import…
      </button>
      {!isAudioRef(r) && (
        <button
          className={`h3-btn${editing ? " h3-on" : ""}`}
          disabled={!live}
          title={live ? "Change the live picture with an edit model: the result is a new candidate" : isChar ? "No view is picked yet: pick or import one first" : "Nothing is live yet: pick or import a picture first"}
          onClick={() => setEditing(!editing)}
        >
          <i className="pi pi-pencil" /> Edit live…
        </button>
      )}
      {!isChar ? (
        <UploadButton refId={r.id} view={null} kind={kind} title={`Upload ${kind === "audio" ? "an audio file" : "an image"} from this computer as a new candidate, live at once (or drop one on this row)`} />
      ) : (
        // P8: a finished 4-panel sheet, instead of generating four views
        <UploadButton
          refId={r.id}
          view={SHEET_VIEW}
          kind="image"
          label="Upload sheet…"
          title="Upload a finished 4-panel sheet from this computer: it becomes a candidate and goes live, without stitching"
        />
      )}
    </div>
    {editing && live && <EditForm r={r} view={editView} take={null} viewChoices={isChar ? pickedViews : undefined} onDone={() => setEditing(false)} />}
    </>
  );
}

/** The ref's own image model (`target` in refs/_overrides.json), saved at once. */
function RefTargetOverride({ r }: { r: Ref }) {
  const { list } = useTargets();
  const defaults = useRefDefaults();
  const busy = useApp((s) => !!s.busy[`refoverride|${r.id}`]);
  const kind: RefTargetKind = refTargetKind(r);
  // a voice's own target must be an audio one, an image ref's an image one
  const choices = kind === "voices" ? voiceSampleTargets(list) : imageTargets(list);
  if (!choices.length) return null;
  const own = r.override_values?.target ?? "";
  const { target: fallback, source: src } = defaultOf(defaults, kind);
  const cur = refTargetOf(r, defaults);
  const t = findTarget(list, cur.target);
  const what = kind === "voices" ? "Voice model" : "Image model";
  const mode = (x: typeof t) => (kind === "voices" ? voiceModeText(x) : imageModeText(x));
  return (
    <div className="h3-col" style={{ gap: 2 }}>
      <div className="h3-row">
        <span className="h3-h">{what}</span>
        <select
          className="h3-in h3-grow"
          value={own}
          disabled={busy}
          title={`This ref's own model (kept in refs/_overrides.json). Empty: the ${kind === "keyframes" ? "keyframes'" : kind === "voices" ? "voices'" : "refs'"} model above.`}
          onChange={(e) => void saveRefOverride(r.id, { target: e.target.value || null })}
        >
          <option value="">{`(${refDefaultSourceLabel(src)}: ${targetLabel(list, fallback)})`}</option>
          <ModelOptions targets={choices} text={(x) => `${targetOptionText(x)}${kind === "voices" ? (x.kind === "video" ? " (sound only)" : "") : isEditTarget(x) ? " · edit" : ""}`} />
        </select>
        <ModelsButton />
      </div>
      {t && <span className="h3-small h3-muted">{targetLabel(list, cur.target)}{mode(t) ? `: ${mode(t)}` : ""}{cur.source === "override" ? " (this ref's own)" : ""}</span>}
    </div>
  );
}

/**
 * The ref's prompt/seed/model/LoRA/steps override, with the inspector's form.
 * A character's settings are per view (each view generates with its own
 * prompt); "all views" holds what they share (seed, model, LoRAs, steps), and
 * its prompt is per view only.
 */
function RefOverrideEditor({ r }: { r: Ref }) {
  const chars = hasViews(r);
  const [view, setView] = useState<string | null>(chars ? r.views![0].view : null);
  return (
    <div className="h3-col">
      <RefTargetOverride r={r} />
      {chars && (
        <div className="h3-row h3-wrap">
          <span className="h3-seg" title="Each view generates with its own prompt and settings; all views share the character's">
            {r.views!.map((v) => (
              <button key={v.view} className={view === v.view ? "h3-on" : ""} onClick={() => setView(v.view)}>
                {viewLabel(v.view)}{v.override?.fields.some((f) => f !== "target") ? " •" : ""}
              </button>
            ))}
            <button className={view == null ? "h3-on" : ""} title="Settings every view shares (no prompt: that is per view)" onClick={() => setView(null)}>
              all views{r.override.fields.some((f) => f !== "target") ? " •" : ""}
            </button>
          </span>
        </div>
      )}
      <RefSettingsForm key={`${r.id}|${view ?? ""}`} r={r} view={chars ? view : null} />
    </div>
  );
}

/** The override form for a ref, or for one of a character's views. */
function RefSettingsForm({ r, view }: { r: Ref; view: string | null }) {
  const busy = useApp((s) => !!s.busy[`refoverride|${r.id}`]);
  const chars = hasViews(r);
  // a character's own level has no prompt (a prompt override is per view)
  const noPrompt = chars && !view;
  // everything from `r`, so a refetch (a new `r`) is the only thing that rebases the form
  const { ovInfo, eff, ovFields, src, inherited } = useMemo(() => {
    const v = view ? viewOf(r, view) : undefined;
    const ovInfo = v ? v.override : r.override;
    const values = (v ? v.override?.values : r.override_values ?? r.override.values) ?? {};
    const eff = v ? v.effective ?? null : hasViews(r) ? null : r.effective ?? null;
    const ovFields = ovInfo?.fields ?? [];
    const prompt = v ? v.prompt ?? eff?.prompt ?? "" : eff?.prompt ?? r.prompt ?? "";
    const overridden = ovFields.includes("prompt");
    const src: OverrideSource = {
      override: values,
      effective: { prompt },
      // P9: a view now carries the series config's wording for itself, so an
      // overridden view prompt can be diffed and put back. (It used to send ""
      // here, which left Diff and Series config with nothing to work from.)
      built_prompt: v
        ? v.built_prompt ?? (overridden ? "" : prompt)
        : r.built_prompt ?? (overridden ? "" : prompt),
    };
    // P9: which of the fields on show are this view's own; the rest come from
    // the character and are changed on its row
    const inherited = v ? ovFields.filter((f) => !(ovInfo?.own ?? ovFields).includes(f)) : [];
    return { ovInfo, eff, ovFields, src, inherited };
  }, [r, view]);
  const initial = useMemo(() => formFromDetail(src), [src]);
  // unsaved edits from before a reload (lib/drafts) open where they were left
  const ep = useApp((s) => s.ep);
  const draftKey = `ref|${ep}|${r.id}|${view ?? ""}`;
  const [kept] = useState(() => readDraft<{ form: OverrideForm; knobs: Knobs }>(draftKey));
  const [form, setForm] = useState<OverrideForm>(() => (kept ? { ...initial, ...kept.value.form } : initial));
  const [base, setBase] = useState<OverrideForm>(initial);
  // P4: cfg and the sampler knobs, where the image target has them
  const { list: targetList } = useTargets();
  const refDefaultsNow = useRefDefaults();
  const tgt = findTarget(targetList, eff?.target ?? refTargetOf(r, refDefaultsNow).target);
  // a hosted model: no file, no LoRAs, no steps of its own to set here
  const hostedHere = !!tgt && isHosted(tgt);
  const initialKnobs = useMemo(() => knobsOf(src.override), [src]);
  const [knobs, setKnobs] = useState<Knobs>(() => (kept ? { ...initialKnobs, ...kept.value.knobs } : initialKnobs));
  const [baseKnobs, setBaseKnobs] = useState<Knobs>(initialKnobs);
  const [showDiff, setShowDiff] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const knobsDirty = JSON.stringify(knobs) !== JSON.stringify(baseKnobs);
  const dirty = isDirty(form, base) || knobsDirty;
  const dirtyRef = useRef(dirty);
  dirtyRef.current = dirty;
  useDraft(draftKey, useMemo(() => ({ form, knobs }), [form, knobs]), dirty);
  useEffect(() => {
    if (!dirtyRef.current) {
      setForm(initial);
      setKnobs(initialKnobs);
    }
    setBase(initial);
    setBaseKnobs(initialKnobs);
  }, [initial, initialKnobs]);
  const set = (p: Partial<OverrideForm>) => {
    setErr(null);
    setForm((f) => ({ ...f, ...p }));
  };
  const save = async () => {
    let fields: OverrideFieldValues;
    try {
      fields = { ...overrideFields(form, base, src), ...knobFields(knobs, baseKnobs) };
    } catch (e) {
      setErr(errText(e));
      return;
    }
    await saveRefOverride(r.id, fields, view);
  };
  const ov = src.override;
  // the image target is its own picker (and per ref, never per view)
  const has = ovFields.some((f) => f !== "target");
  const who = view ? `${r.name} (${viewLabel(view)})` : r.name;
  const promptOverridden = ovFields.includes("prompt");
  return (
    <div className="h3-col">
      {ovInfo?.stale && <div className="h3-note"><b>Override stale.</b> The series config's text for {view ? "this view" : "this ref"} changed since the override was written.</div>}
      {view && (
        <div className="h3-small h3-muted">
          What {viewLabel(view)} generates with.{" "}
          {inherited.length
            ? <>Its {inherited.join(", ")} {inherited.length > 1 ? "come" : "comes"} from {r.name} and {inherited.length > 1 ? "are" : "is"} shared by all five views — changing {inherited.length > 1 ? "them" : "it"} here makes {inherited.length > 1 ? "them" : "it"} this view's own.</>
            : <>A change here is this view's own; {r.name}'s row sets what all four share.</>}
          {promptOverridden && " The series config's text is under Diff, and Series config puts it back."}
        </div>
      )}
      <OverrideFields
        form={form}
        set={set}
        builtPrompt={src.built_prompt}
        builtLabel="series config"
        hosted={hostedHere}
        noSteps={hostedHere}
        {...(hostedHere ? { loraChoices: null } : {})}
        {...(hostedHere && isAudioRef(r) ? { promptName: "The words it says" } : {})}
        promptOverridden={promptOverridden}
        promptLocked={noPrompt ? { label: "the sheet's description, read-only", note: "A character's prompt is per view: pick a view above to change what it generates.", text: r.built_prompt ?? r.prompt ?? "" } : null}
        showDiff={showDiff}
        setShowDiff={setShowDiff}
        rows={7}
        seedPlaceholder={`${eff?.seed ?? (eff?.seed_source === "new" ? "new each time" : "")} (series config)`}
        modelPlaceholder={`(series config) ${ov.model == null && eff?.model ? shortName(eff.model, 40) : ""}`}
        stepsPlaceholder={`${ov.steps == null && eff?.steps != null ? eff.steps : ""} (series config)`}
        effLoras={eff?.loras ?? null}
        lorasOverridden={ov.loras != null || ovFields.includes("loras")}
        negative={tgt?.widgets?.negative && !isAudioRef(r) ? { effective: eff?.negative ?? "", source: eff?.negative_source ?? "" } : null}
        size={isAudioRef(r) || isKeyframeRef(r) || noPrompt ? null : {
          built: ov.size == null && eff?.width && eff?.height ? `${eff.width}x${eff.height}` : "",
          rule: sizeRule(tgt?.template),
        }}
      />
      {!isAudioRef(r) && !noPrompt && <KnobFields knobs={knobs} set={(k) => setKnobs((x) => ({ ...x, ...k }))} eff={eff} target={tgt} />}
      {err && <div className="h3-note h3-note-err">{err}</div>}
      <div className="h3-row h3-wrap">
        <button className="h3-btn h3-primary" disabled={!dirty || busy} onClick={() => void save()}>{busy ? "Saving…" : "Save"}</button>
        <button className="h3-btn" disabled={!dirty || busy} onClick={() => { setForm(base); setKnobs(baseKnobs); }}>Discard edits</button>
        <span className="h3-grow" />
        <button
          className="h3-btn h3-danger"
          disabled={!has || busy}
          title={view ? `Remove ${viewLabel(view)}'s own settings (the ones for all views stay)` : "Remove this ref's settings (its image model stays)"}
          onClick={() => confirm(`Put ${who} back to the series config's settings?`) && void revertRefOverride(r.id, view)}
        >
          Revert
        </button>
      </div>
      {dirty && (
        <div className="h3-muted h3-small">
          Unsaved edits{kept ? ` (from ${keptAt(kept.at)})` : ""}, kept in this browser until you save or discard them.
        </div>
      )}
      <div className="h3-muted h3-small">Used by the next Generate. Candidates already made keep their settings.</div>
    </div>
  );
}

const KNOB_TITLES: Record<string, string> = {
  cfg: "Guidance scale. 1 on a distilled or turbo model (the negative prompt is inert there); higher follows the prompt harder",
  sampler: "The sampler (ComfyUI's sampler_name), e.g. euler, er_sde, euler_ancestral",
  scheduler: "The noise schedule, e.g. simple, beta, karras",
  denoise: "How much of the picture is redrawn, 0 to 1 (1: all of it)",
  shift: "The model's sampling shift (flow models)",
  guidance: "Flux-style distilled guidance",
};

/** P4: cfg and the image target's sampler knobs, each only if it has that widget. */
function KnobFields({ knobs, set, eff, target }: { knobs: Knobs; set: (k: Partial<Knobs>) => void; eff: RefEffective | null; target: Target | undefined }) {
  const shown = (["cfg", ...TUNABLE_PARAMS] as const).filter((k) => !!target?.widgets?.[k]);
  if (!shown.length) return null;
  const now = (k: string) => (k === "cfg" ? eff?.cfg : eff?.params?.[k as keyof RefParams]);
  return (
    <div className="h3-field">
      {shown.map((k) => (
        <Fragment key={k}>
          <label title={KNOB_TITLES[k]}>{k === "cfg" ? "CFG" : k[0].toUpperCase() + k.slice(1)}</label>
          <div className="h3-row">
            <input
              className="h3-in h3-grow h3-mono"
              value={knobs[k]}
              inputMode={k === "sampler" || k === "scheduler" ? "text" : "decimal"}
              placeholder={`${now(k) ?? ""} (${target?.short ?? "the target"}'s)`}
              title={KNOB_TITLES[k]}
              onChange={(e) => set({ [k]: e.target.value } as Partial<Knobs>)}
            />
            {knobs[k] && <button className="h3-btn h3-icon" title="Clear" onClick={() => set({ [k]: "" } as Partial<Knobs>)}>✕</button>}
          </div>
        </Fragment>
      ))}
    </div>
  );
}

/**
 * P5: draw a character's view from another view it has, by turning the camera
 * round it: the three-quarter body if that is picked, else the first picked
 * view. A new candidate, not picked. It runs on Qwen 2.1 + the multi-angle LoRA
 * when that is installed, else the episode's Edits model told the turn in
 * words, or on the model chosen in the ▾ beside it (this viewer's choice, kept
 * in this browser, for every Turn button).
 */
export function TurnButton({ r, view, label }: { r: Ref; view: string; label: string }) {
  const busy = useApp((s) => !!s.busy[`refgen|${r.id}`]);
  const { list } = useTargets();
  const defaults = useRefDefaults();
  const picked = VIEWS.map((v) => v.view).filter((v) => v !== view && viewMade(r, v));
  const from = picked.includes("01_threequarter") ? "01_threequarter" : picked[0];
  const plan = turnPlan(list, defaults.turns, defaults.edits);
  return (
    <button
      className={`h3-btn${plan.warn ? plan.warn.severity === "err" ? " h3-err" : " h3-warn" : ""}`}
      disabled={!from || busy}
      title={from
        ? `${view === MEDIUM_VIEW ? `Closer: draw ${r.name} from the waist up from the ${viewLabel(from)} view, their face from the face view when there is one` : `Turn: draw ${label} from the ${viewLabel(from)} view by turning the camera round ${r.name}`}, on ${plan.uses}: a new candidate. The model is Made with's Turns with (above).${plan.warn ? `
${plan.warn.text}` : ""}`
        : "Pick another view first: this one is drawn from it"}
      onClick={() => from && void generateRef({
        ref: r.id, view, count: 1, seed_mode: "new", seed: null, prompt: null, model: null,
        loras: null, steps: null, note: `turned from ${viewLabel(from)}`,
        edit: { take: null, from_view: from, turn: true },
      })}
    >
      {view === MEDIUM_VIEW ? "⊕ Closer" : "↻ Turn"}
    </button>
  );
}

/**
 * "↻ Turn with: [model]" above a character's views: the episode's Turn model
 * (the same choice as Made with's Turns with), where the Turn buttons are.
 */
export function TurnModelPick() {
  const { list } = useTargets();
  const defaults = useRefDefaults();
  const busy = useApp((s) => !!s.busy["refdefaults|turns"]);
  const choices = imageTargets(list).filter(isEditTarget);
  if (!choices.length) return null;
  const { target: cur } = defaultOf(defaults, "turns");
  const plan = turnPlan(list, defaults.turns, defaults.edits);
  return (
    <div className="h3-row h3-small" style={{ gap: 6 }}>
      <span className="h3-muted h3-nowrap">↻ Turn with</span>
      <select id="sm-turn-model" className="h3-in" value={cur} disabled={busy}
        title={`The model ↻ Turn draws a view on, for this episode: ${plan.uses}. ${TURN_ANGLES_LABEL} turns a figure best; any other edit model is told the turn in words.`}
        onChange={(e) => void setRefDefault("turns", e.target.value || null)}>
        <option value="">Automatic: {TURN_ANGLES_LABEL} if installed, else the Edits model{defaults.edits ? ` (${targetLabel(list, defaults.edits)})` : ""}</option>
        <ModelOptions targets={choices} text={(x) => x.id === TURN_TARGET
          ? `${targetOptionText({ ...x, label: TURN_ANGLES_LABEL })} (best for turning)` : targetOptionText(x)} />
      </select>
      {plan.warn && <span className={plan.warn.severity === "err" ? "h3-err" : "h3-warn"} title={plan.warn.text}>{plan.warn.severity === "err" ? "not ready" : "degraded"}</span>}
    </div>
  );
}

/** The kind a group's + adds. */
/** The last "Refs this shot uses" ask the tab has scrolled to (RefsTab). */
let focusDone: unknown = null;

/** + Add at the top of the tab: a new character, group, prop, vehicle, location
 * or voice, on its card (the same as a group's +, without finding the group). */
function AddRefButton({ disabled }: { disabled: boolean }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: globalThis.MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    window.addEventListener("mousedown", close);
    window.addEventListener("keydown", esc);
    return () => { window.removeEventListener("mousedown", close); window.removeEventListener("keydown", esc); };
  }, [open]);
  return (
    <span ref={box} style={{ position: "relative" }}>
      <button className="h3-btn" disabled={disabled} aria-expanded={open}
        title="Add someone or something to the series config: a character, group, prop, vehicle, location or voice"
        onClick={() => setOpen(!open)}><i className="pi pi-plus" /> Add</button>
      {open && (
        <div className="h3-col sm-add-menu" style={{
          position: "absolute", top: "100%", left: 0, marginTop: 4, zIndex: 50, minWidth: 170, padding: 4, gap: 2,
          background: "var(--h3-bg2)", border: "1px solid var(--h3-border)", borderRadius: 4, boxShadow: "0 6px 18px rgba(0,0,0,0.35)",
        }}>
          {CARD_KINDS.map((k) => (
            <button key={k.kind} className="h3-btn" style={{ justifyContent: "flex-start" }}
              onClick={() => { setOpen(false); openSubjectCard({ kind: k.kind, id: null }); }}>
              {k.label}
            </button>
          ))}
          <div style={{ borderTop: "1px solid var(--h3-border)", margin: "2px 0" }} />
          <button className="h3-btn" style={{ justifyContent: "flex-start" }}
            title="A character or a place from a frame of any video: an actor's clip, a location scout, a take from elsewhere"
            onClick={() => { setOpen(false); openFrameUse({ video: null }); }}>
            <i className="pi pi-video" /> From a video…
          </button>
        </div>
      )}
    </span>
  );
}

const ADD_KIND: Partial<Record<string, CardKind>> = {
  characters: "character", props: "prop", locations: "location", voices: "voice",
};

/** The cast card a ref row opens: its series config entry. */
function cardOf(r: Ref): { kind: CardKind; id: string } | null {
  const [scope, id] = r.id.split(":");
  if (scope === "location") return { kind: "location", id };
  if (scope === "subject") return { kind: r.kind === "prop" || r.kind === "vehicle" ? r.kind : "character", id };
  if (scope === "voice") return { kind: "voice", id: r.subject ?? id };
  return null;
}

/** The episode that picked a shared ref's live file: its candidates, read-only
 * (each episode keeps its own), the picked one first and marked live. A
 * double-click opens one in the viewer. */
function OwnerTakes({ ep, r }: { ep: string; r: Ref }) {
  // asked for when the row opens: the listing doesn't read every sibling's
  const [got, setGot] = useState<OwnerTake[] | null>(null);
  useEffect(() => {
    let gone = false;
    api().refsOwnerTakes(ep, r.id).then((x) => !gone && setGot(x.takes)).catch(() => !gone && setGot([]));
    return () => { gone = true; };
  }, [ep, r.id, r.sha1]);
  if (got && !got.length) return null;
  const takes = [...(got ?? [])].sort((a, b) => Number(b.picked) - Number(a.picked));
  const label = (v: string | null | undefined) => (v === SHEET_VIEW ? (r.panels === 1 ? "picture" : "sheet") : v ? viewLabel(v) : "");
  return (
    <div className="h3-col" style={{ gap: 4 }}>
      <div className="h3-h h3-small">From {r.live_owner}</div>
      <div className="h3-owner-takes">
        {takes.map((t) => {
          const file = takeFile(t);
          return (
            <div key={`${t.view}|${t.take}`} className={`h3-cand${t.picked ? " h3-live" : ""}`}
              title={`${r.live_owner}'s ${label(t.view)} ${tn(t.take)}${t.picked ? " · live" : ""} · ${t.source}\ndouble-click: open in the viewer`}
              onDoubleClick={() => { if (file && !isAudioRef(r)) openRefFile(r.id, file); }}>
              {isAudioRef(r) ? (
                file && <audio controls preload="none" src={api().refFileUrl(ep, file)} style={{ width: "100%" }} />
              ) : (
                <LazyBg className="h3-cand-img h3-thumb" style={file ? { backgroundImage: `url("${api().thumbUrl(ep, file, 256)}")` } : undefined} />
              )}
              <div className="h3-small h3-muted h3-ell">{label(t.view)} {tn(t.take)}{t.picked ? " · live" : ""}</div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

export function RefDetail({ ep, r }: { ep: string; r: Ref }) {
  const pass = useApp((s) => s.pass);
  const st = useStatus();
  const blocked = blockedShots(r, st, pass);
  const missingViews = unpickedViews(r);
  const used = usedBy(r, pass);
  return (
    <div className="h3-ref-detail">
      <div className="h3-row h3-small">
        <span className="h3-mono h3-ell h3-grow" title={r.path ?? NO_FILE}>{r.path ?? NO_FILE}</span>
        {r.path && <button className="h3-link" onClick={() => void copyText(r.path!, "Path")}>copy</button>}
      </div>
      {blocked.length > 0 && (
        <div className="h3-small h3-err">Blocks {blocked.length} shot{blocked.length > 1 ? "s" : ""}: {blocked.slice(0, 12).join(", ")}{blocked.length > 12 ? "…" : ""}</div>
      )}
      {used.length > 0 && !blocked.length && <div className="h3-small h3-muted">Used by {used.slice(0, 12).join(", ")}{used.length > 12 ? "…" : ""}</div>}
      {isAudioRef(r) && <VoiceLive ep={ep} r={r} />}
      {r.live_owner && !ownsLive(r, ep) && !hasViews(r) && (
        <div className="h3-small h3-muted">The live file is {r.live_owner}'s pick, shared with this episode: its candidates are below.</div>
      )}
      {r.live_owner && !ownsLive(r, ep) && <OwnerTakes ep={ep} r={r} />}
      {hasViews(r) ? (
        <>
          <SheetLine r={r} ep={ep} />
          {r.takes.length > 0 && (
            <div className="h3-col" style={{ gap: 2 }}>
              <div className="h3-h h3-small">Supplied sheets</div>
              <CandidateGrid ep={ep} r={r} view={SHEET_VIEW} />
            </div>
          )}
          {missingViews.length > 0 && missingViews.length < 4 && (
            <div className="h3-small h3-muted">The sheet is stitched when every view has a pick: {missingViews.map(viewLabel).join(", ")} still to pick.</div>
          )}
          <TurnModelPick />
          <div className="h3-views">
            {VIEWS.map((v) => {
              const rv = viewOf(r, v.view);
              const live = rv ? pickedTake(rv) : undefined;
              return (
                <DropSlot key={v.view} refId={r.id} view={v.view} kind="image" className="h3-view-col" title={`Drop an image on ${v.label}: it becomes a new candidate and goes live`}>
                  <div className="h3-view-head" title={`${v.view}: sent for ${v.sent}${rv?.file ? ` (${rv.file.path})` : ""}`}>
                    {v.label}
                    <span className={live || rv?.file?.exists || v.view === MEDIUM_VIEW ? "h3-muted" : "h3-err"}>{live ? ` ${tn(live.take)}` : rv?.file?.exists ? " its file" : rv?.cleared ? " cleared" : " —"}</span>
                    <span className="h3-grow" />
                    <TurnButton r={r} view={v.view} label={v.label} />
                    <UploadButton refId={r.id} view={v.view} kind="image" label="" title={`Upload an image from this computer as ${r.name}'s ${v.label} view, live at once (or drop one on this column)`} />
                  </div>
                  <CandidateGrid ep={ep} r={r} view={v.view} cols />
                </DropSlot>
              );
            })}
          </div>
        </>
      ) : (
        <CandidateGrid ep={ep} r={r} view={null} />
      )}
      <Selection r={r} />
      {/* a keyframe's continuity / generate / import / clear sit on its row (KeyframeActions) */}
      {r.can_generate === false && r.why_not && (
        <div className="h3-small h3-muted">Can't generate: {r.why_not}. {isKeyframeRef(r) ? "Use a neighbouring shot's frame or import one." : "Import a file instead."}</div>
      )}
      {isAudioRef(r) && canGenerate(r) && <VoiceGenerateBar r={r} />}
      {isAudioRef(r) && !canGenerate(r) && (
        <div className="h3-small h3-muted">
          This server doesn't generate voices{r.why_not ? `: ${r.why_not}` : ""}. Import a recording, or take a line from a take.
        </div>
      )}
      {!isKeyframeRef(r) && <GenerateBar r={r} />}
      {r.kind === "location" && <PanoSection ep={ep} r={r} />}
      {r.kind === "location" && <TourSection ep={ep} r={r} />}
      {canGenerate(r) && (
        <details className="h3-ref-settings">
          <summary title="The whole prompt this picture is made from (the series look, then the words), and its model, seed and steps">What the model is told, and settings{r.override.fields.length ? ` (override: ${r.override.fields.join(", ")})` : ""}</summary>
          <RefOverrideEditor r={r} />
        </details>
      )}
    </div>
  );
}

function RefRow({ ep, r }: { ep: string; r: Ref }) {
  const open = useApp((s) => !!s.refOpen[r.id]);
  const pass = useApp((s) => s.pass);
  const st = useStatus();
  const blocked = blockedShots(r, st, pass);
  const used = usedBy(r, pass);
  const all = hasViews(r) ? r.views!.flatMap((v) => v.takes) : r.takes;
  const queued = all.filter((t) => t.status === "queued").length;
  const live = hasViews(r) ? null : r.picked;
  const picks = hasViews(r) ? VIEWS.filter((v) => viewMade(r, v.view)).length : null;
  const kf = isKeyframeRef(r) ? keyframeOf(r) : null;
  const { list } = useTargets();
  const need = needLabel(r.need);
  const method = kf ? methodLabel(r.method, kf.which) : "";
  // an optional keyframe with no file isn't "missing": the shot renders without it
  const showMissing = !r.exists && !!r.path && (!kf || r.need !== "optional" || !!r.requested) && r.method !== "none";
  const chars = hasViews(r);
  const note = sharedNote(r, ep);
  return (
    <DropSlot
      refId={r.id}
      // P8: a character's row takes a ready-made 4-panel sheet, on the reserved
      // `sheet` view -- the file it names IS a sheet, so dropping one there is
      // the obvious thing to try. Its four views are still below.
      view={chars ? SHEET_VIEW : null}
      kind={isAudioRef(r) ? "audio" : "image"}
      refuse={!r.path && !isAudioRef(r)
        // a voice with no sample yet still takes one: picking it writes the series config
        ? "The series config names no file for this ref"
        : null}
      title={chars
        ? "Drop a finished 4-panel sheet here, or open the row and drop one picture per view"
        : undefined}
      className={`h3-ref${open ? " h3-open" : ""}`}
      dataRef={r.id}
    >

      <div
        className="h3-ref-row"
        onClick={() => toggleRefOpen(r.id)}
        onDoubleClick={() => {
          // the two clicks of a double-click have already toggled it twice, so
          // the row is where it started; open its pictures in the gallery on top
          if (!isAudioRef(r)) openGallery({ ref: r.id });
        }}
        title={isAudioRef(r) ? undefined : "Click to expand, double-click to see its pictures in the gallery"}
      >
        <span className="h3-chev">{open ? "▼" : "▶"}</span>
        <LiveThumb ep={ep} r={r} size={40} />
        <div className="h3-col h3-grow" style={{ gap: 1 }}>
          <div className="h3-row">
            <b className="h3-ell">{kf ? `${kf.which} frame` : r.name}</b>
            {r.of && (
              <span
                className="h3-muted h3-small h3-ell"
                title={r.kind === "location" && r.crop
                  ? `The ${r.crop} part of ${r.of}'s plate, ${r.zoom ?? 1.6}× closer: cut from it when the series config is saved, and again when that plate changes. A picture of yours put here instead is kept. Generate asks the edit model for the same part, if the cut looks soft.`
                  : r.kind === "location"
                  ? `An angle of ${r.of}: the same place from another camera, with its own plate. An edit model generates it from ${r.of}'s plate.`
                  : `A wardrobe variant of ${r.of}: same character, own sheet. Its views are generated from ${r.of}'s, and it shares ${r.of}'s voice.`}
              >
                {r.kind === "location" && r.crop ? `↳ ${r.crop} of ${r.of}, ${r.zoom ?? 1.6}×${r.upscaled ? " · upscaled" : ""}`
                  : r.kind === "location" ? `↳ angle of ${r.of}` : `variant of ${r.of}`}
              </span>
            )}
            {r.kind === "location" && r.crop && <CropUpscale ep={ep} r={r} />}
            <span className="h3-muted h3-small h3-ell">{r.id}</span>
            {cardOf(r) && (
              <button className="h3-btn h3-icon h3-ref-edit" title={`Edit ${r.name} (name, design, voice, ...)`}
                onClick={(e) => { e.stopPropagation(); openSubjectCard(cardOf(r)); }}>
                <i className="pi pi-pencil" />
              </button>
            )}
          </div>
          {kf ? (
            <div className="h3-row h3-small h3-muted h3-wrap">
              {method && <span title={methodTitle(r.method, kf.which)}>{method}</span>}
              {r.continuity?.[pass]?.state === "stale" && (
                <span className="h3-warn" title={`${r.continuity[pass]!.why}. The next render of ${kf.shot} cuts it again from that take.`}>· out of date</span>
              )}
              {r.target && <span title={`${targetLabel(list, r.target)} reads this keyframe`}>· read by {targetShort(list, r.target)}</span>}
              <span>· {all.length} take{all.length === 1 ? "" : "s"}</span>
              {live != null && <span>· live {tn(live)}</span>}
            </div>
          ) : (
            <div className="h3-row h3-small h3-muted">
              <span title={used.join(", ")}>used by {used.length} shot{used.length === 1 ? "" : "s"}</span>
              <span>· {all.length} take{all.length === 1 ? "" : "s"}</span>
              {picks != null && <span>· {picks}/{VIEWS.length} views</span>}
              {live != null && <span>· live {tn(live)}</span>}
            </div>
          )}
          <span className="h3-badges">
            {need && (
              <span
                className={`h3-badge ${need === "required" ? "h3-b-kf-required" : "h3-b-kf-optional"}`}
                title={need === "required" ? `${targetLabel(list, r.target)} can't render ${kf?.shot ?? "the shot"} without it` : "The target can use it; the shot renders without one"}
              >
                {need}
              </span>
            )}
            {showMissing && <span className="h3-badge h3-b-failed" title={`${r.path} isn't on disk`}>missing</span>}
            {(r.uncropped?.length ?? 0) > 0 && (
              <span className="h3-badge h3-b-stale"
                title={`Medium and close shots on this place's whole plate, which come out as wide as it:\n${r.uncropped!.map(([s, z]) => `${s} (${z})`).join(", ")}\n\nGive them a crop of the part they play in (a place of its own with Crop, under Angle of), or, if this plate is already that close, mark it so (framing: medium or close in series.json).`}>
                uncropped {r.uncropped!.length}
              </span>
            )}
            {(r.undescribed?.length ?? 0) > 0 && (
              <span className="h3-badge h3-b-stale"
                title={`Close shots of a thing on this crop, with no one named in them:\n${r.undescribed!.map(([s, z]) => `${s} (${z})`).join(", ")}\n\nThis crop has no description of its own, so they name it by its master's first clause: the room, not the thing. Give it a short description that starts with the thing itself ("close on the cracked dashboard of an old pickup truck, ...").`}>
                no description {r.undescribed!.length}
              </span>
            )}
            {r.panels_conflict && <span className="h3-badge h3-b-stale" title={PANELS_TITLE}>sheet marked one picture</span>}
            {/* P9: the live file isn't this episode's own pick, and others read it */}
            {note && <span className={`h3-badge ${note.label === "not from here" ? "h3-b-override-stale" : "h3-b-override"}`} title={note.title}>{note.label}</span>}
            {blocked.length > 0 && <span className="h3-badge h3-b-missing-refs" title={`Renders of these shots are skipped until this ref exists:\n${blocked.join(", ")}`}>blocks {blocked.length}</span>}
            {queued > 0 && <span className="h3-badge h3-b-queued">queued ×{queued}</span>}
            {r.override.fields.length > 0 && <span className="h3-badge h3-b-override" title={`Override: ${r.override.fields.join(", ")}`}>override</span>}
            {r.override.stale && <span className="h3-badge h3-b-override-stale">override stale</span>}
          </span>
          {kf && <KeyframeActions r={r} />}
          {kf && keyframeBlocks(r) && (
            <div className="h3-small h3-err">Missing: {targetLabel(list, r.target)} can't render {kf.shot} without a {kf.which} frame (not even with Render anyway).</div>
          )}
        </div>
      </div>
      {open && <RefDetail ep={ep} r={r} />}
    </DropSlot>
  );
}

/** A ref on the board: its live picture, its name, how it stands. A click
 * opens it in the list (its candidates, Generate, Import), as the inspector's
 * "Refs this shot uses" does. */
function RefTile({ ep, r, wide, onOpen }: { ep: string; r: Ref; wide: boolean; onOpen: () => void }) {
  const pass = useApp((s) => s.pass);
  const st = useStatus();
  const blocked = blockedShots(r, st, pass);
  const used = usedBy(r, pass);
  const all = hasViews(r) ? r.views!.flatMap((v) => v.takes) : r.takes;
  const queued = all.filter((t) => t.status === "queued").length;
  const picks = hasViews(r) ? VIEWS.filter((v) => viewMade(r, v.view)).length : null;
  const kf = isKeyframeRef(r) ? keyframeOf(r) : null;
  const missing = !r.exists && !!r.path && r.method !== "none";
  return (
    <div className="h3-tile" data-ref={r.id} onClick={onOpen}
      onDoubleClick={(e) => { e.stopPropagation(); if (!isAudioRef(r)) openGallery({ ref: r.id }); }}
      title={`${kf ? `${kf.shot} ${kf.which} frame` : r.name}: click to open it in the list${isAudioRef(r) ? "" : ", double-click to see its pictures in the gallery"}`}>
      <LiveThumb ep={ep} r={r} size={0} fill={wide ? "16 / 9" : "1"} />
      <b className="h3-ell">{kf ? `${kf.which} frame` : r.name}</b>
      <span className="h3-small h3-muted h3-ell">
        {[
          kf ? kf.shot : `${used.length} shot${used.length === 1 ? "" : "s"}`,
          picks != null ? `${picks}/${VIEWS.length} views` : "",
          queued ? `${queued} on the way` : "",
        ].filter(Boolean).join(" · ")}
      </span>
      {(missing || blocked.length > 0 || r.panels_conflict) && (
        <span className="h3-badges">
          {missing && <span className="h3-badge h3-b-failed">missing</span>}
          {r.panels_conflict && <span className="h3-badge h3-b-stale" title={PANELS_TITLE}>marked one picture</span>}
          {blocked.length > 0 && <span className="h3-badge h3-b-missing-refs">blocks {blocked.length}</span>}
        </span>
      )}
    </div>
  );
}

/** The board's head: how many of the refs listed have their picture (a
 * ring), and chips that show one group at a time. */
function BoardHead({ groups, only, setOnly, missing, shots }: {
  groups: { id: string; label: string; refs: Ref[] }[]; only: string; setOnly: (id: string) => void;
  missing: number; shots: number;
}) {
  const all = groups.flatMap((g) => g.refs);
  const made = all.filter((r) => r.exists).length;
  const pct = all.length ? Math.round((made / all.length) * 100) : 100;
  return (
    <div className="h3-board-head">
      <div className="h3-row" style={{ gap: 10 }}>
        <div className="h3-ring" style={{ background: `conic-gradient(var(--h3-primary) 0 ${pct}%, var(--h3-bg3) ${pct}% 100%)` }}
          role="img" aria-label={`${made} of ${all.length} refs have their picture`}>
          <span>{made}/{all.length}</span>
        </div>
        <div className="h3-col" style={{ gap: 1 }}>
          <b>{missing ? `${missing} still to make` : "Every picture is made"}</b>
          {missing > 0 && <span className="h3-small h3-muted">{shots ? `${shots} shot${shots > 1 ? "s" : ""} wait for them` : "no shot of this episode waits for them"}</span>}
        </div>
      </div>
      <div className="h3-row h3-wrap" style={{ gap: 6 }}>
        <button className={`h3-chip${only ? "" : " h3-on"}`} onClick={() => setOnly("")}>Everything</button>
        {groups.filter((g) => g.refs.length).map((g) => (
          <button key={g.id} className={`h3-chip${only === g.id ? " h3-on" : ""}`} onClick={() => setOnly(only === g.id ? "" : g.id)}>
            {g.label} <span className="h3-muted">{g.refs.length}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

/** A group's add button: "+ Character", "+ Place", ... */
const ADD_LABEL: Partial<Record<string, string>> = {
  characters: "Character", props: "Prop", locations: "Place", voices: "Voice",
};

/** A voice sample for each voice ref with none (lib/refs voicesMissing), one at a time. */
function generateMissingVoices(refs: Ref[], paid: boolean) {
  const n = voicesMissing(refs).length;
  if (paid && !confirm(`This queues ${n} paid ${n === 1 ? "sample" : "samples"} on the voice model, billed to your account. Go ahead?`)) return;
  void (async () => {
    for (const r of voicesMissing(refs)) {
      await generateRef({ ref: r.id, view: null, count: 1, seed_mode: "auto", seed: null, prompt: null,
                          model: null, loras: null, steps: null, note: "" });
    }
  })();
}

export function RefsTab() {
  const ep = useApp((s) => s.ep);
  const pass = useApp((s) => s.pass);
  const { list: modelList } = useTargets();
  const modelDefaults = useRefDefaults();
  // a model that bills someone: its buttons don't look like the free ones
  const paidKind = (k: RefTargetKind) => {
    const t = findTarget(modelList, defaultOf(modelDefaults, k).target);
    return !!t && isHosted(t);
  };
  const paidVoice = (r: Ref) => {
    const t = findTarget(modelList, refTargetOf(r, modelDefaults).target);
    return !!t && isHosted(t);
  };
  const refs = useApp((s) => (s.ep ? s.refs[s.ep] : undefined));
  const err = useApp((s) => (s.ep ? s.refsError[s.ep] : undefined));
  const loading = useApp((s) => (s.ep ? !!s.refsLoading[s.ep] : false));
  const filter = useApp((s) => s.refsFilter);
  const st = useStatus();
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({});
  const [view, setView] = useView("seriesmith.refsView");
  // the board: one group at a time ("" every group), and how far along they are
  const [only, setOnly] = useState("");
  const { list: targetsList } = useTargets();

  useEffect(() => {
    // after the shots: the page's first answer, which refs slowed when asked beside it
    if (ep) void loadRefsAfterShots(ep);
  }, [ep]);

  const groups = useMemo(() => groupRefs(refs ?? [], filter, pass), [refs, filter, pass]);
  const counts = useMemo(() => refCounts(refs ?? [], st, pass), [refs, st, pass]);
  const plan = useMemo(() => missingPlan(refs ?? [], pass), [refs, pass]);
  const kplan = useMemo(() => keyframePlan(refs ?? [], st), [refs, st]);
  const planLabels = [...plan.map((p) => p.label), ...kplan.map((k) => k.label)];
  const genBusy = useApp((s) => !!s.busy["refgen|missing"]);
  const lastMissing = useApp((s) => (s.ep ? s.missingResult[s.ep] : undefined));
  const focus = useApp((s) => s.refFocus);
  const scrollRef = useRef<HTMLDivElement>(null);
  // P8: the tab itself takes a bulk drop (a folder, or a pile of files)
  const [bulkOver, setBulkOver] = useState(false);
  const bulkDepth = useRef(0);

  // the inspector's "Refs this shot uses": scroll to the ref (its group opened), once per
  // ask: the refs reload as each render finishes, and scrolling again on each pulled the
  // list back to that ref while the person browsed elsewhere (kept outside the component:
  // coming back to the tab is no new ask either)
  useEffect(() => {
    if (!focus || !refs || focusDone === focus) return;
    const r = refs.find((x) => x.id === focus.id);
    if (r) {
      const gid = isKeyframeRef(r) ? "keyframes" : groupRefs([r], "all", pass).find((g) => g.refs.length)?.id;
      if (gid) setCollapsed((c) => (c[gid] ? { ...c, [gid]: false } : c));
    }
    const t = setTimeout(() => {
      const box = scrollRef.current;
      const el = box?.querySelector<HTMLElement>(`[data-ref="${CSS.escape(focus.id)}"]`);
      if (box && el) {
        focusDone = focus;
        // below the sticky group header
        const head = el.closest(".h3-seq")?.querySelector<HTMLElement>(".h3-seq-head")?.offsetHeight ?? 0;
        box.scrollTop += el.getBoundingClientRect().top - box.getBoundingClientRect().top - head - 4;
      }
      el?.classList.add("h3-flash");
      setTimeout(() => el?.classList.remove("h3-flash"), 1200);
    }, 50);
    return () => clearTimeout(t);
  }, [focus, refs, pass]);

  return (
    <div className="h3-surface">
      <EpisodeHead />
      <div className="h3-bar">
        {refs && <span className="h3-muted h3-small h3-nowrap">{refs.length} refs</span>}
        <span className="h3-grow" />
        {loading && <i className="pi pi-spin pi-spinner h3-muted" />}
        {!host().topBar && <PassToggle />}
        <AddRefButton disabled={!ep} />
        <button className="h3-btn" title="The series' settings: title, size, look, sound, models, finishing" disabled={!ep}
          onClick={() => openSeriesForm()}><i className="pi pi-cog" /> Series</button>
        <button className="h3-btn h3-icon" title="Refresh" disabled={!ep} onClick={() => void loadRefs()}><i className="pi pi-refresh" /></button>
      </div>
      {!ep && <div className="h3-empty-state">Pick an episode above.</div>}
      {ep && (
        <>
          <div className="h3-pad h3-col" style={{ gap: 4 }}>
            <ImageModelBar />
            <div className="h3-row h3-wrap">
              <span className="h3-seg" title="Which refs to list">
                {FILTERS.map((f) => (
                  <button key={f.id} className={filter === f.id ? "h3-on" : ""} title={f.title} onClick={() => setRefsFilter(f.id)}>{f.label}</button>
                ))}
              </span>
              <span className="h3-seg" title="Refs as a list (each opens to its candidates) or a board of pictures">
                <button className={view === "list" ? "h3-on" : ""} onClick={() => setView("list")}>List</button>
                <button className={view === "board" ? "h3-on" : ""} onClick={() => setView("board")}>Board</button>
              </span>
              <button className="h3-btn" title="Every picture of this episode's refs, large: arrow through them" onClick={() => openGallery()}>
                <i className="pi pi-images" /> Gallery
              </button>
              <span className="h3-grow" />
              <SupplyPicker />
              {(planLabels.length > 0 || counts.missing > 0) && (
                <button
                  className={`h3-btn ${(["refs", "keyframes", "voices"] as RefTargetKind[]).some(paidKind) ? "h3-paid" : "h3-primary"}`}
                  disabled={genBusy}
                  title={`Queue one candidate for each ref this episode is missing (${pass}); each goes live when it finishes.
Keyframes: required ones, and optional ones the script asks for (continuity from the neighbouring take when it has one, else a still; a file the script names is imported).
It lists what it will do first.${planLabels.length ? `\n${planLabels.join(", ")}` : ""}`}
                  onClick={() => void generateMissing()}
                >
                  <i className={genBusy ? "pi pi-spin pi-spinner" : "pi pi-sparkles"} /> Generate missing{planLabels.length ? ` (${planLabels.length})` : ""}
                </button>
              )}
            </div>
            {lastMissing && lastMissing.pass === pass && (
              <div className="h3-note h3-note-info h3-small">
                {missingResultText(lastMissing).summary}.
                {lastMissing.skipped.length > 0 && (
                  <span title={lastMissing.skipped.map((x) => `${x.ref}${x.view ? ` (${x.view})` : ""}: ${x.reason}`).join("\n")}> (hover for the skipped)</span>
                )}{" "}
                <button className="h3-link" onClick={dismissMissingResult}>dismiss</button>
              </div>
            )}

            {counts.missing > 0 && view !== "board" && (
              <div className="h3-note">
                <b>{counts.missing} ref{counts.missing > 1 ? "s" : ""} missing</b>
                {counts.shots > 0 ? `, blocking ${counts.shots} shot${counts.shots > 1 ? "s" : ""} of this episode (${pass})` : ", none used by this episode"}.
              </div>
            )}
            {err && <div className="h3-note h3-note-err">{err} <button className="h3-link" onClick={() => void loadRefs()}>Retry</button></div>}
          </div>
          <div
            className={`h3-scroll h3-sep${bulkOver ? " h3-drop-over" : ""}`}
            ref={scrollRef}
            onDragEnter={(e) => { if (dragHasFiles(e.dataTransfer)) { e.preventDefault(); bulkDepth.current++; setBulkOver(true); } }}
            onDragLeave={(e) => { if (dragHasFiles(e.dataTransfer) && --bulkDepth.current <= 0) { bulkDepth.current = 0; setBulkOver(false); } }}
            onDragOver={(e) => { if (dragHasFiles(e.dataTransfer)) { e.preventDefault(); e.dataTransfer.dropEffect = "copy"; } }}
            onDrop={(e) => {
              // a drop that a ref row handled has already stopped propagating;
              // this is the bulk path -- files matched to slots by name (P8)
              if (!dragHasFiles(e.dataTransfer)) return;
              e.preventDefault();
              bulkDepth.current = 0;
              setBulkOver(false);
              void dropFilesFromDrag(e.dataTransfer);
            }}
          >
            {bulkOver && (
              <div className="h3-note h3-note-info h3-small">
                Drop pictures and voice samples here: each is matched to a ref by its file name,
                and you see the table before anything is sent.
              </div>
            )}
            {!refs && !err && <div className="h3-empty-state">{loading ? "Loading…" : ""}</div>}
            {refs && view === "board" && <BoardHead groups={groups} only={only} setOnly={setOnly} missing={counts.missing} shots={counts.shots} />}
            {refs && groups.filter((g) => view !== "board" || !only || g.id === only).map((g) => {
              const isCollapsed = !!collapsed[g.id];
              return (
                <div key={g.id} className="h3-seq">
                  <div className="h3-seq-head" onClick={() => setCollapsed((c) => ({ ...c, [g.id]: !c[g.id] }))}
                    // two clicks have toggled it back; voices open the gallery's Sound tab on its Voices chip
                    onDoubleClick={() => g.id === "voices"
                      ? openGallery({ kind: "sound", sound: "voices" })
                      : openGallery({ group: g.id as GalleryGroup })}
                    title={g.id === "voices"
                      ? "Click to fold, double-click to hear every voice take in the gallery"
                      : `Click to fold, double-click to see every ${g.label.toLowerCase()} picture in the gallery`}>
                    <span className="h3-chev">{isCollapsed ? "▶" : "▼"}</span>
                    <b>{g.label}</b>
                    <span className="h3-muted h3-small">{g.refs.length}{g.refs.length !== g.total ? ` of ${g.total}` : ""}</span>
                    {g.id === "voices" && (
                      <>
                        <span className="h3-grow" />
                        <button className="h3-btn" title="The episode's dialogue: make each character's lines, bring a file of them, or attach a recording, then align"
                          onClick={(e) => { e.stopPropagation(); openTrackPanel(); }}>
                          <i className="pi pi-volume-up" /> Lines & recording…
                        </button>
                      </>
                    )}
                    {g.id === "voices" && voicesMissing(g.refs).length > 0 && (
                      <>
                        <button className={`h3-btn ${voicesMissing(g.refs).some(paidVoice) ? "h3-paid" : "h3-primary"}`}
                          title={`On ${[...new Set(voicesMissing(g.refs).map((r) => targetLabel(modelList, refTargetOf(r, modelDefaults).target)))].join(", ")}${voicesMissing(g.refs).some(paidVoice) ? " (paid)" : ""}. A voice sample for each character with none (what Clone speaks in): ${voicesMissing(g.refs).map((r) => r.name).join(", ")}. Each is a candidate to listen to and pick.`}
                          onClick={(e) => { e.stopPropagation(); generateMissingVoices(g.refs, voicesMissing(g.refs).some(paidVoice)); }}>
                          <i className="pi pi-microphone" /> Generate missing ({voicesMissing(g.refs).length})
                        </button>
                      </>
                    )}
                    {ADD_KIND[g.id] && (
                      <>
                        <span className="h3-grow" />
                        <button className="h3-btn h3-add" title={`Add a new ${ADD_KIND[g.id]} to the series config, or drop ${ADD_KIND[g.id] === "voice" ? "sound files" : "pictures"} here for a new one each`}
                          {...fileDrop((f) => void addFromFiles(ADD_KIND[g.id]!, f))}
                          onClick={(e) => { e.stopPropagation(); openSubjectCard({ kind: ADD_KIND[g.id]!, id: null }); }}>
                          <i className="pi pi-plus" /> {ADD_LABEL[g.id]}
                        </button>
                      </>
                    )}
                  </div>
                  {!isCollapsed && view === "board" && (
                    <div className={`h3-board${g.id === "locations" || g.id === "keyframes" ? "" : " h3-board-sm"}`}>
                      {g.refs.map((r) => (
                        <RefTile key={r.id} ep={ep} r={r} wide={g.id === "locations" || g.id === "keyframes"}
                          onOpen={() => { setView("list"); focusRef(r.id); }} />
                      ))}
                      {ADD_KIND[g.id] && (
                        <button className="h3-add-tile" {...fileDrop((f) => void addFromFiles(ADD_KIND[g.id]!, f))}
                          onClick={() => openSubjectCard({ kind: ADD_KIND[g.id]!, id: null })}>
                          <i className="pi pi-plus" /> {ADD_LABEL[g.id]}
                        </button>
                      )}
                    </div>
                  )}
                  {!isCollapsed && view === "list" && g.id !== "keyframes" && g.refs.map((r) => <RefRow key={r.id} ep={ep} r={r} />)}
                  {!isCollapsed && view === "list" && g.id === "keyframes" && keyframeGroups(g.refs, st).map((kg) => (
                    <div key={kg.shot} className="h3-kf-shot">
                      <div className="h3-kf-shot-head h3-row h3-small">
                        <b>{kg.shot}</b>
                        {kg.target && <span className="h3-muted">on {targetLabel(targetsList, kg.target)}</span>}
                      </div>
                      {kg.refs.map((r) => <RefRow key={r.id} ep={ep} r={r} />)}
                    </div>
                  ))}
                  {!isCollapsed && !g.refs.length && (
                    <div className="h3-muted h3-small h3-pad">
                      {g.id === "keyframes" && !g.total ? KEYFRAMES_EMPTY : g.total ? `None match “${FILTERS.find((f) => f.id === filter)?.label}”.` : "None in the series config."}
                    </div>
                  )}
                </div>
              );
            })}
            {refs && view !== "board" && <DubTracksSection st={st} />}
            {refs && view !== "board" && ep && <SoundRefsSections ep={ep} />}
          </div>
        </>
      )}
    </div>
  );
}
