import { memo, useEffect, useMemo, useRef, useState, type MouseEvent } from "react";
import {
  build, openTrackPanel, ensureEpisodes, loadEpisodes, loadIssues, openBrowse, openGallery, openRelight, renderSequence, openDrafts, openFilmPath, openStoryboard, openInspector, openIssues, openMenu, openSeriesForm, openShotForm, openSource, openViewer, pickTake, playAll, refreshEpisode,
  clickShot, openSound, renderStale, requestRender, select, selectEpisode, setPass, toggleExpanded, toggleSequence,
} from "../actions";
import { api, host } from "../host";
import {
  ESTIMATE_TITLE, checkBadges, cutTake, fmtSeconds, fmtWhen, groupBySequence, lengthEstimated, realStale, shotBadges, soundWord, staleTitle, tn,
  upscaleBadge,
} from "../lib/format";
import { missingShots, passProgress, progressLine, progressTitle, staleReasons, staleShots } from "../lib/progress";
import { findTarget, isHosted, listDefaultTarget, seriesDefaultTarget, shotTarget, takeTargetBadge, targetBadges, targetLabel } from "../lib/targets";

import { renderingTakes, statusKey, store, useApp } from "../store";
import { ModeSwitch, SimplePanel } from "./SimplePanel";
import type { EpisodeSummary, Pass, ShotStatus, TakeSummary, TargetList } from "../types";
import { ADD_NEW, PanelHead, TitleSelect } from "./ProjectHead";
import { useView } from "../lib/viewPref";
import { aspectOf, useStatus } from "./hooks";
import { useIssueCount } from "./Issues";
import { MissingRefsSummary } from "./MissingRefs";
import { MultiBar } from "./MultiBar";
import { EpisodeTarget } from "./Readiness";
import { useTargets } from "./Targets";
import { Badges, Progress, Thumb, statusClass } from "./Thumb";
import { TrackLine } from "./Track";
import { QueueBar } from "./Jobs";
import { dragHasFiles, uploadText } from "../lib/lookback";
import { TAKE_MIME, decodeTakeDrag, dragHasTake } from "../lib/takeDrop";
import { dismissTakeUpload, dropFileOnto, dropTakeOnto, pickTakeFile, takeUploadKey } from "../takeActions";

const BROWSE = "__browse__";

export function PassToggle() {
  const pass = useApp((s) => s.pass);
  return (
    <span className="h3-seg" title="Which pass to show and render">
      {(["proxy", "final"] as Pass[]).map((p) => (
        <button key={p} className={pass === p ? "h3-on" : ""} onClick={() => setPass(p)}>
          {p}
        </button>
      ))}
    </span>
  );
}

/**
 * The episode picker: every episode under the project roots, and Browse….
 * Shared by the Shots tab, the Refs tab and the timeline, which all follow
 * the one selected episode. `compact` keeps it to a width that fits a bar.
 */
export function EpisodeSelect({ compact }: { compact?: boolean }) {
  const episodes = useApp((s) => s.episodes);
  const episodesError = useApp((s) => s.episodesError);
  const ep = useApp((s) => s.ep);
  useEffect(() => {
    // the Refs tab or the timeline may be opened before the Shots tab
    if (episodes == null && !episodesError) void ensureEpisodes();
  }, [episodes, episodesError]);
  return (
    <select
      className={compact ? "h3-in" : "h3-in h3-grow"}
      style={compact ? { maxWidth: 280, minWidth: 0 } : undefined}
      value={ep ?? ""}
      onChange={(e) => (e.target.value === BROWSE ? openBrowse({ purpose: "roots" }) : selectEpisode(e.target.value || null))}
      title={ep ? `${ep}
Switch episode (the Shots tab, Refs and the timeline follow it)` : "Pick an episode"}
    >
      {!ep && <option value="">{episodes?.length ? "Pick an episode…" : episodes ? "No episodes found" : "Loading…"}</option>}
      {episodes && <EpisodeOptions episodes={episodes} />}
      <option value={BROWSE}>Browse and add new…</option>
    </select>
  );
}

/** An episode as its dropdown lists it: with its series title, or without when its group says it. */
function episodeLabel(e: EpisodeSummary, grouped = false): string {
  return `${e.series && !grouped ? `${e.series} · ` : ""}${e.name}${e.title && e.title !== e.series ? ` — ${e.title}` : ""}`
    + (!e.built.proxy && !e.built.final ? " (not built)" : "");
}

/** The folder an episode sits in, the show's, by its name ("02_pickett_hollow_1957"). */
export function showFolder(ep: string): string {
  const parts = ep.split(/[\\/]+/).filter(Boolean);
  return parts.length > 1 ? parts[parts.length - 2] : "";
}

/**
 * The episodes by the folder each sits in, when they come from more than one: a show split into
 * folders (an arc each, 500 episodes) carries one series title throughout, so the folder is what
 * tells them apart. One folder (or none found): one group, unlabelled, listed as before.
 */
export function episodeGroups(episodes: EpisodeSummary[]): { label: string | null; items: EpisodeSummary[] }[] {
  const by = new Map<string, EpisodeSummary[]>();
  for (const e of episodes) {
    const k = e.ep.replace(/[\\/]+[^\\/]*[\\/]*$/, "").toLowerCase();
    by.set(k, [...(by.get(k) ?? []), e]);
  }
  if (by.size < 2) return [{ label: null, items: episodes }];
  return [...by.values()].map((items) => {
    const series = items.find((e) => e.series)?.series;
    const folder = showFolder(items[0].ep);
    return { label: series ? `${series} · ${folder}` : folder, items };
  });
}

/** The episodes as a dropdown's options, under their folders when there are several. */
function EpisodeOptions({ episodes }: { episodes: EpisodeSummary[] }) {
  return (
    <>
      {episodeGroups(episodes).map((g) => {
        const options = g.items.map((e) => (
          <option key={e.ep} value={e.ep} title={e.ep}>{episodeLabel(e, g.label != null)}</option>
        ));
        return g.label == null ? options : <optgroup key={g.label + g.items[0].ep} label={g.label}>{options}</optgroup>;
      })}
    </>
  );
}

/** The open episode among the ones found, and its title as a head shows it. */
function useOpenEpisode() {
  const episodes = useApp((s) => s.episodes);
  const episodesError = useApp((s) => s.episodesError);
  const ep = useApp((s) => s.ep);
  useEffect(() => {
    if (episodes == null && !episodesError) void ensureEpisodes();
  }, [episodes, episodesError]);
  const cur = episodes?.find((e) => e.ep === ep);
  const name = cur ? `${cur.name}${cur.title && cur.title !== cur.series ? ` — ${cur.title}` : ""}`
    : episodes?.length ? "Pick an episode" : episodes ? "No episodes yet" : "Loading…";
  return { episodes, ep, cur, name };
}

/**
 * The standalone page's top bar: the open episode, its title whole, every
 * episode in a dropdown over it, and the pass. The one place the page names
 * either (the Shots and Refs tabs and the timeline follow it). Simple mode has
 * its own project in its panel's head, and no pass.
 */
export function TopEpisode() {
  const { episodes, ep, cur, name } = useOpenEpisode();
  const simple = useApp((s) => s.simple);
  if (simple) return null;
  return (
    <>
      <span className="sm-project sm-top-ep" title={ep ? `${ep}
Switch episode (the Shots tab, Refs and the timeline follow it)` : undefined}>
        {cur?.series && <span className="sm-top-series">
          {cur.series}{episodes && episodeGroups(episodes).length > 1 ? ` · ${showFolder(cur.ep)}` : ""}
        </span>}
        <span className="sm-project-name">{name}</span>
        <i className="pi pi-chevron-down sm-caret" />
        <select aria-label="Episode" className="sm-project-select" value={ep ?? ""}
          onChange={(e) => (e.target.value === ADD_NEW ? openBrowse({ purpose: "roots" }) : selectEpisode(e.target.value || null))}>
          {!(episodes ?? []).some((e) => e.ep === ep) && <option value={ep ?? ""}>{name}</option>}
          {episodes && <EpisodeOptions episodes={episodes} />}
          <option value={ADD_NEW}>Browse and add new…</option>
        </select>
      </span>
      {ep && <PassToggle />}
    </>
  );
}

/**
 * The Shots and Refs tabs' head, as Simple mode's: the open episode as the
 * panel's title (its series above it), every episode in a dropdown over it,
 * and Browse and add new… (the project folders: open, New episode, New series).
 */
export function EpisodeHead({ side }: { side?: React.ReactNode }) {
  const { episodes, ep, cur, name } = useOpenEpisode();
  // the page's top bar names the episode (TopEpisode): the head is its buttons only
  if (host().topBar) return side ? <div className="sm-head sm-head-bare">{side}</div> : null;
  return (
    <PanelHead side={side}>
      <TitleSelect kicker={cur?.series || "Episode"} label="Episode" name={name} value={ep ?? ""}
        title={ep ? `${ep}
Switch episode (the Shots tab, Refs and the timeline follow it)` : undefined}
        options={(episodes ?? []).map((e) => ({ value: e.ep, label: episodeLabel(e), title: e.ep }))}
        onPick={(v) => (v === ADD_NEW ? openBrowse({ purpose: "roots" }) : selectEpisode(v || null))} />
    </PanelHead>
  );
}

function EpisodeHeader() {
  const episodes = useApp((s) => s.episodes);
  const episodesError = useApp((s) => s.episodesError);
  const config = useApp((s) => s.config);
  const configError = useApp((s) => s.configError);

  if (configError && !config) {
    return (
      <div className="h3-pad h3-col">
        <div className="h3-note h3-note-err">Can't read the seriesmith config: {configError}</div>
        <button className="h3-btn" onClick={() => void loadEpisodes()}>Retry</button>
      </div>
    );
  }
  if (config && !config.roots.length) {
    return (
      <div className="h3-pad h3-col">
        <div className="h3-title">Welcome to seriesmith</div>
        <div className="h3-muted">
          Tell the editor where your shows live: a folder that holds episode folders (each with a
          <span className="h3-mono"> series.json</span> and a script). Browse to it and add it as a root, or
          double-click an episode to open it straight away.
        </div>
        <div className="h3-row">
          <button className="h3-btn h3-primary" onClick={() => openBrowse({ purpose: "roots" })}>
            <i className="pi pi-folder-open" /> Browse for a folder…
          </button>
        </div>
      </div>
    );
  }
  return (
    (episodesError || (episodes && !episodes.length)) ? <div className="h3-pad h3-col" style={{ gap: 4 }}>
      {episodesError && <div className="h3-note h3-note-err">{episodesError}</div>}
      {episodes && !episodes.length && (
        <div className="h3-muted h3-small">
          No episode folders under {config?.roots.join(", ")}. An episode needs a series.json (here or in its parent) and a script.
        </div>
      )}
    </div> : null
  );
}

const CARD_KEY = "seriesmith.card";

/** The episode's card folded to its one line, as this browser left it. */
function useCardFolded(): [boolean, (on: boolean) => void] {
  const [folded, setFolded] = useState(() => {
    try {
      return localStorage.getItem(CARD_KEY) === "folded";
    } catch {
      return false;
    }
  });
  const set = (on: boolean) => {
    setFolded(on);
    try {
      localStorage.setItem(CARD_KEY, on ? "folded" : "open");
    } catch {
      /* not remembered: fine */
    }
  };
  return [folded, set];
}

function BuildBar() {
  const ep = useApp((s) => s.ep);
  const b = useApp((s) => s.build);
  const pass = useApp((s) => s.pass);
  const st = useStatus();
  const renderBusy = useApp((s) => Object.keys(s.busy).some((k) => k.startsWith("render|")));
  const [open, setOpen] = useState(true);
  const { list: models } = useTargets();
  const [folded, setFolded] = useCardFolded();
  // a build that failed says why under the card: open it
  const buildWrong = !!b.error || (!!b.result && !b.result.ok);
  useEffect(() => {
    if (buildWrong) setFolded(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [buildWrong]);
  if (!ep) return null;
  const missing = missingShots(st?.shots);
  // a model that bills someone: this button doesn't look like the free one
  const paidMissing = (st?.shots ?? []).filter((x) => missing.includes(x.shot)).some((x) => {
    const t = findTarget(models, shotTarget(x, listDefaultTarget(models) ?? ""));
    return !!t && isHosted(t);
  });
  // P2: shots whose newest take is stale for a reason a re-render settles
  const stale = staleShots(st?.shots);
  const why = staleReasons(st?.shots);
  const failed = b.result && !b.result.ok;
  // Seedance drafts the proxy cut uses: their finals can be made (Finals from drafts)
  const drafted = pass === "proxy"
    ? (st?.shots ?? []).filter((x) => x.takes.find((t) => t.take === x.cut?.take)?.draft).length : 0;
  const prog = passProgress(st?.shots);
  const model = st && models ? targetLabel(models, seriesDefaultTarget(models, st)) : "";
  const missingTitle = missing.length ? `Queue a ${pass} take for each shot without one: ${missing.join(", ")}` : "Every shot has a take";
  return (
    <div className="h3-pad h3-col" style={{ gap: 8, paddingTop: 0 }}>
      <div className={`h3-epcard${folded ? " h3-epcard-folded" : ""}`}>
      {/* the card's own line: it stays when the card is folded, with what needs doing */}
      <div className="h3-row h3-epcard-line">
        <button className="h3-btn h3-icon h3-fold" aria-expanded={!folded}
          aria-label={folded ? "Open the episode's card" : "Fold the episode's card"}
          title={folded ? "Open the episode's card: its model, Build, Storyboard, Guide" : "Fold the card to this line, and give the room to the shots"}
          onClick={() => setFolded(!folded)}>
          <i className={`pi pi-chevron-${folded ? "right" : "down"}`} />
        </button>
        {folded && model && host().topBar && <span className="h3-ell h3-small" style={{ minWidth: 0 }} title={`The episode's model: ${model}`}>{model}</span>}
        {st && prog.total > 0 && (
          <span className="h3-small h3-muted h3-nowrap" title={progressTitle(prog)}>
            {folded ? `${prog.done}/${prog.total}${prog.queued ? ` · ${prog.queued}q` : ""}${prog.failed ? ` · ${prog.failed} failed` : ""}` : progressLine(prog)}
          </span>
        )}
        <span className="h3-grow" />
        {folded && missing.length > 0 && (
          <button className={`h3-btn ${paidMissing ? "h3-paid" : "h3-primary"}`} disabled={renderBusy} title={missingTitle}
            onClick={() => requestRender(missing, false, "Generate missing")}>
            {missing.length} missing
          </button>
        )}
        {folded && stale.length > 0 && (
          <button className="h3-btn" disabled={renderBusy}
            title={`Re-render the shots whose newest take is out of date (`
              + Object.entries(why).map(([r, n]) => `${n} ${r}`).join(", ")
              + `), each at its built seed so only the change shows: ${stale.join(", ")}`}
            onClick={() => renderStale()}>
            {stale.length} stale
          </button>
        )}
        {!host().topBar && <PassToggle />}
      </div>
      {!folded && <EpisodeTarget />}
      {!folded && <div className="h3-row h3-wrap">
        <button className="h3-btn" disabled={b.busy} onClick={() => void build()} title="Run build for both passes from the script and series config">
          <i className={b.busy ? "pi pi-spin pi-spinner" : "pi pi-cog"} /> {b.busy ? "Building…" : "Build"}
        </button>
        <button
          className="h3-btn"
          disabled={!stale.length || renderBusy}
          title={stale.length
            ? `Re-render the shots whose newest take is out of date (`
              + Object.entries(why).map(([r, n]) => `${n} ${r}`).join(", ")
              + `), each at its built seed so only the change shows: ${stale.join(", ")}`
            : "No take is out of date"}
          onClick={() => renderStale()}
        >
          <i className="pi pi-refresh" /> Re-render stale{stale.length ? ` (${stale.length})` : ""}
        </button>
        <button className="h3-btn" title="A story structure and a duration as shots: act by act, beat by beat" onClick={() => openStoryboard(true)}>
          <i className="pi pi-th-large" /> Storyboard…
        </button>
        <button id="sm-guide-open" className="h3-btn" title="Where this episode has got to, and what's next" onClick={() => openFilmPath(true)}>
          <i className="pi pi-compass" /> Guide…
        </button>
        {drafted > 0 && (
          <button className="h3-btn" title="Make finals (1080p, paid) from the Seedance drafts the proxy cut uses: choose which"
            onClick={() => openDrafts(true)}>
            <i className="pi pi-forward" /> Finals from drafts ({drafted})…
          </button>
        )}
      </div>}
      {/* the big button is for when there is something to make */}
      {!folded && missing.length > 0 && (
        <button
          className={`h3-btn ${paidMissing ? "h3-paid" : "h3-primary"} h3-wide-btn`}
          disabled={renderBusy}
          title={missingTitle}
          onClick={() => requestRender(missing, false, "Generate missing")}
        >
          Generate missing ({missing.length})
        </button>
      )}
      <MultiBar />
      {st && prog.total > 0 && (
        <div className="h3-meter" title={progressTitle(prog)}><span style={{ width: `${Math.round((prog.done / prog.total) * 100)}%` }} /></div>
      )}
      </div>
      {st && <MissingRefsSummary shots={st.shots} />}
      {!folded && <TrackLine />}
      {(b.result || b.error) && (
        <div className={`h3-note ${failed || b.error ? "h3-note-err" : "h3-note-info"}`}>
          <div className="h3-row">
            <span className="h3-grow">{b.error ? "Build didn't run" : failed ? "Build failed" : "Built"}</span>
            <button className="h3-link" onClick={() => setOpen(!open)}>{open ? "hide" : "show"}</button>
            <button className="h3-link" onClick={() => store.set({ build: { busy: false, result: null, error: null } })}>✕</button>
          </div>
          {open && b.error && <div className="h3-err">{b.error}</div>}
          {open && b.result && (["final", "proxy"] as Pass[]).map((p) => {
            const r = b.result!.passes[p];
            if (!r) return null;
            return (
              <div key={p}>
                <div className="h3-h">{p} {r.ok ? "ok" : "failed"}</div>
                {r.error && <pre className="h3-pre h3-err">{r.error}</pre>}
                {r.report && <pre className="h3-pre" style={{ maxHeight: 140 }}>{r.report}</pre>}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

/** The shot's sound, set in the editor (Sound…) or the script's: click to change it;
 * a dub plays its track. */
function SoundChip({ s }: { s: ShotStatus }) {
  const ep = useApp((st) => st.ep);
  const set = s.sound;
  const name = set ? set.mode : s.audio_policy ?? "";
  const label = set?.mode === "dub" ? `dub · ${set.label ?? "?"}` : soundWord(name);
  if (!label) return null;
  // the script's own name for it, where the chip says it in other words
  const full = label !== name && set?.mode !== "dub" ? ` (${name})` : "";
  const play = (e: MouseEvent) => {
    e.stopPropagation();
    if (ep && set?.file) void new Audio(api().fileUrl(ep, set.file)).play();
  };
  return (
    <span className="h3-row" style={{ gap: 2 }}>
      {set?.mode === "dub" && set.file && (
        <button className="h3-btn h3-icon" title={`Play ${set.label}`} onClick={play}><i className="pi pi-volume-up" /></button>
      )}
      <button className={`h3-badge h3-badge-btn${set ? " h3-b-voice" : ""}`}
        title={set ? `Sound set here: ${label}${full}. Click: change it` : `Sound as the script says (${name}). Click: generate, clone, or dub a track`}
        onClick={(e) => { e.stopPropagation(); openSound([s.shot]); }}>
        {label}
      </button>
    </span>
  );
}

const TakeRow = memo(function TakeRow({ ep, pass, s, t, aspect, selected, rendering, progress, targets, shotCurrent }: {
  ep: string; pass: Pass; s: ShotStatus; t: TakeSummary; aspect: number; selected: boolean; rendering: boolean;
  progress?: { value: number; max: number };
  targets: TargetList | null; shotCurrent: string;
}) {
  const tb = takeTargetBadge(t, shotCurrent, targets);
  const ub = upscaleBadge(t);
  const isCut = !s.cut.placeholder && s.cut.take === t.take;
  const stale = realStale(t);
  const checks = checkBadges(t.checks);
  const usable = t.status === "ok" && t.has_video;
  const pickBusy = useApp((st) => !!st.busy[`pick|${s.shot}`]);
  const onMenu = (e: MouseEvent) => {
    e.preventDefault();
    openMenu(e.clientX, e.clientY, s.shot, t.take, pass);
  };
  return (
    <div
      className={`h3-take${selected ? " h3-sel" : ""}`}
      onClick={() => select(s.shot, t.take)}
      onDoubleClick={() => t.mp4 && openViewer(s.shot, t.take, null, "single", pass)}
      onContextMenu={onMenu}
    >
      <Thumb ep={ep} pass={pass} shot={s.shot} take={t} height={40} aspect={aspect} />
      <div className="h3-take-info">
        <div className="h3-row">
          <span className={`h3-dot ${statusClass(t.status, rendering)}`} />
          <b>{tn(t.take)}</b>
          <span className="h3-muted">{rendering ? "rendering" : t.status}</span>
          {isCut && <span className="h3-badge h3-b-cut" title={s.cut.picked ? "Picked in cut.json" : "The latest usable take"}>{s.cut.picked ? "cut (picked)" : "cut"}</span>}
          {tb && <span className="h3-badge h3-b-target" title={tb.title}>{tb.label}</span>}
          {ub && <span className={`h3-badge h3-b-${ub.kind}`} title={ub.title}>{ub.label}</span>}
          {t.sound?.mode === "dub" && <span className="h3-badge h3-b-voice" title="Rendered dubbed to a track (Sound…)">dubbed</span>}
          {t.source === "imported" && (
            <span className="h3-badge h3-b-imported" title={originTitle(t)}>{t.copied_from ? `from ${t.copied_from.shot} ${tn(t.copied_from.take)}` : "imported"}</span>
          )}
          <span className="h3-grow" />
          {usable && !isCut && (
            <button className="h3-btn" disabled={pickBusy} title="Use this take in the cut" onClick={(e) => { e.stopPropagation(); void pickTake(s.shot, t.take); }}>
              Use
            </button>
          )}
          <button className="h3-btn h3-icon" title="More" onClick={(e) => { e.stopPropagation(); onMenu(e); }}>⋯</button>
        </div>
        {rendering && progress && <Progress value={progress.value} max={progress.max} />}
        {/* its seed, and how it was chosen, are in Details with the rest of its record */}
        {t.seed == null && (
          <div className="h3-row h3-small">
            <span className="h3-mono h3-ell" title={t.source === "imported" ? originTitle(t) : "no sidecar"}>
              {t.source === "imported" ? (t.original_name ?? (t.copied_from ? `a copy of ${t.copied_from.shot} ${tn(t.copied_from.take)}` : "a file")) : "no sidecar"}
            </span>
          </div>
        )}
        {(stale.length > 0 || t.overrides.length > 0 || checks.length > 0) && (
          <div className="h3-badges">
            {checks.map((c) => <span key={c.label} className={`h3-badge ${c.ok ? "h3-b-checked" : "h3-b-check"}`} title={c.title}>{c.ok ? "✓ " : ""}{c.label}</span>)}
            {stale.map((r) => <span key={r} className="h3-badge h3-b-stale" title={staleTitle([r])}>stale: {r}</span>)}
            {t.overrides.length > 0 && <span className="h3-badge h3-b-override" title={`Rendered with an override of: ${t.overrides.join(", ")}`}>{t.overrides.join(", ")} edited</span>}
          </div>
        )}
        {t.note && <div className="h3-small h3-ell" title={t.note}>“{t.note}”</div>}
        {t.status === "failed" && t.save_notes && <div className="h3-small h3-err">{t.save_notes}</div>}
        {t.finished && <div className="h3-small h3-muted">{fmtWhen(t.finished)}</div>}
      </div>
    </div>
  );
});

function ShotRow({ ep, pass, s, aspect, targets, seriesDefault }: {
  ep: string; pass: Pass; s: ShotStatus; aspect: number; targets: TargetList | null; seriesDefault: string;
}) {
  const selected = useApp((st) => st.shot === s.shot || st.multi.includes(s.shot));
  const selTake = useApp((st) => (st.shot === s.shot ? st.take : null));
  const expanded = useApp((st) => !!st.expanded[s.shot]);
  const running = useApp((st) => st.running);
  const prompts = useApp((st) => st.prompts);
  const progress = useApp((st) => st.progress);
  const rendering = useMemo(() => renderingTakes({ running, prompts }, ep, pass, s.shot), [running, prompts, ep, pass, s.shot]);
  const ct = cutTake(s);
  const badges = useMemo(
    () => [...targetBadges(s, targets, seriesDefault, ct), ...shotBadges(s, rendering)],
    [s, rendering, targets, seriesDefault, ct],
  );
  const shotCurrent = shotTarget(s, seriesDefault);
  const runPid = running && prompts[running]?.shot === s.shot && prompts[running]?.pass === pass ? running : null;
  const prog = runPid ? progress[runPid] : undefined;
  const n = s.takes.length;
  const [over, setOver] = useState(false);
  return (
    <div className={`h3-shot${selected ? " h3-sel" : ""}`}>
      <div
        className={`h3-shot-row${over ? " h3-drop-over" : ""}`}
        // a video file, or a take from the gallery, dropped on the row: this shot's take, in the cut
        onDragOver={(e) => {
          if (s.orphan || (!dragHasFiles(e.dataTransfer) && !dragHasTake(e.dataTransfer))) return;
          e.preventDefault();
          e.dataTransfer.dropEffect = "copy";
          setOver(true);
        }}
        onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOver(false); }}
        onDrop={(e) => {
          setOver(false);
          const take = dragHasTake(e.dataTransfer) ? decodeTakeDrag(e.dataTransfer.getData(TAKE_MIME)) : null;
          const file = e.dataTransfer.files?.[0];
          if (!take && !file) return;
          e.preventDefault();
          if (take) void dropTakeOnto(s.shot, take);
          else if (file) void dropFileOnto(s.shot, file);
        }}
        onMouseDown={(e) => e.shiftKey && e.preventDefault() /* no text selection on Shift-click */}
        onClick={(e) => clickShot(s.shot, ct?.take ?? null, e)}
        onDoubleClick={() => (ct ? openViewer(s.shot, ct.take, null, "single", pass) : toggleExpanded(s.shot))}
        onContextMenu={(e) => {
          e.preventDefault();
          openMenu(e.clientX, e.clientY, s.shot, ct?.take ?? null, pass);
        }}
      >
        <span
          className="h3-chev"
          title={expanded ? "Hide takes" : "Show takes"}
          onClick={(e) => {
            e.stopPropagation();
            toggleExpanded(s.shot);
          }}
        >
          {expanded ? "▼" : "▶"}
        </span>
        <Thumb ep={ep} pass={pass} shot={s.shot} take={ct} height={36} aspect={aspect} />
        <div className="h3-col h3-grow" style={{ gap: 1 }}>
          <div className="h3-row">
            {s.cut?.locked && <i className="pi pi-lock h3-lock" title="Locked in the cut: its approved take. It can't be moved, trimmed or given another take until unlocked" />}
            <b>{s.shot}</b>
            <span className="h3-muted h3-small" title={lengthEstimated(s) ? ESTIMATE_TITLE : undefined}>
              {lengthEstimated(s) ? <span className="h3-est">≈</span> : null}{fmtSeconds(s.seconds)}{s.size ? ` · ${s.size}` : ""}
            </span>
            <span className="h3-grow" />
            <SoundChip s={s} />
            <span className="h3-muted h3-small" title={`${n} take(s)${ct ? `; the cut uses ${tn(ct.take)}` : ""}`}>
              {n ? `${n} take${n > 1 ? "s" : ""}` : ""}{ct ? ` · ${tn(ct.take)}` : ""}
            </span>
          </div>
          {badges.length > 0 && <Badges badges={badges} max={expanded ? undefined : 2} />}
          {prog && <Progress value={prog.value} max={prog.max} />}
          <TakeUploadLine shot={s.shot} />
        </div>
      </div>
      {expanded && (
        <div className="h3-takes">
          {!s.takes.length && (
            <div className="h3-row h3-small">
              <span className="h3-muted h3-grow">No takes in {pass}.</span>
              <button className="h3-btn" onClick={() => requestRender([s.shot], false)}>Render</button>
              {!s.orphan && <button className="h3-btn" title="A video file as this shot's take (or drop one on the row)" onClick={() => pickTakeFile(s.shot)}>Import video…</button>}
            </div>
          )}
          {s.takes.length > 0 && !s.orphan && (
            <div className="h3-row h3-small">
              <span className="h3-grow" />
              <button className="h3-link" title="A video file as a new take of this shot, in the cut (or drop one on the row)" onClick={() => pickTakeFile(s.shot)}>Import video…</button>
            </div>
          )}
          {[...s.takes].reverse().map((t) => (
            <TakeRow
              key={t.take}
              ep={ep}
              pass={pass}
              s={s}
              t={t}
              aspect={aspect}
              selected={selected && selTake === t.take}
              rendering={rendering.has(t.take)}
              progress={runPid ? progress[runPid] : undefined}
              targets={targets}
              shotCurrent={shotCurrent}
            />
          ))}
        </div>
      )}
    </div>
  );
}

/** Where an imported take came from, for its badge's title. */
function originTitle(t: TakeSummary): string {
  if (t.copied_from) return `Copied from ${t.copied_from.shot} ${tn(t.copied_from.take)} (${t.copied_from.pass}): not rendered for this shot, so never stale`;
  return `Imported${t.original_name ? ` from ${t.original_name}` : ""}: not rendered by seriesmith, so never stale`;
}

/** A shot's take upload: its progress, or why it failed (with Dismiss). */
function TakeUploadLine({ shot }: { shot: string }) {
  const u = useApp((st) => st.uploads[takeUploadKey(shot)]);
  if (!u) return null;
  if (u.error) {
    return (
      <div className="h3-note h3-note-err h3-small" onClick={(e) => e.stopPropagation()}>
        {u.error} <button className="h3-link" onClick={() => dismissTakeUpload(shot)}>Dismiss</button>
      </div>
    );
  }
  return (
    <div className="h3-col" style={{ gap: 1 }} title={`Importing ${u.name}`}>
      <span className="h3-small h3-muted h3-ell">importing {u.name} · {uploadText(u)}</span>
      <Progress value={u.sent} max={u.total || 1} />
    </div>
  );
}

/** A shot on the board: its cut take's picture (hover scrubs it), its length,
 * how it stands. Click selects, double-click plays, right-click as a row. */
function ShotTile({ ep, pass, s, aspect, targets, seriesDefault }: {
  ep: string; pass: Pass; s: ShotStatus; aspect: number; targets: TargetList | null; seriesDefault: string;
}) {
  const selected = useApp((st) => st.shot === s.shot || st.multi.includes(s.shot));
  const running = useApp((st) => st.running);
  const prompts = useApp((st) => st.prompts);
  const progress = useApp((st) => st.progress);
  const rendering = useMemo(() => renderingTakes({ running, prompts }, ep, pass, s.shot), [running, prompts, ep, pass, s.shot]);
  const ct = cutTake(s);
  const badges = useMemo(
    () => [...targetBadges(s, targets, seriesDefault, ct), ...shotBadges(s, rendering)],
    [s, rendering, targets, seriesDefault, ct],
  );
  const runPid = running && prompts[running]?.shot === s.shot && prompts[running]?.pass === pass ? running : null;
  const prog = runPid ? progress[runPid] : undefined;
  const newest = s.takes[s.takes.length - 1];
  const n = s.takes.length;
  return (
    <div className={`h3-tile${selected ? " h3-sel" : ""}`} onClick={(e) => clickShot(s.shot, ct?.take ?? null, e)}
      onMouseDown={(e) => e.shiftKey && e.preventDefault()}
      onContextMenu={(e) => { e.preventDefault(); openMenu(e.clientX, e.clientY, s.shot, ct?.take ?? null, pass); }}>
      <Thumb ep={ep} pass={pass} shot={s.shot} take={ct} height={0} aspect={aspect} fill
        onDoubleClick={(e) => { e.stopPropagation(); if (ct) openViewer(s.shot, ct.take, null, "single", pass); }}>
        <span className="h3-tile-len">{lengthEstimated(s) ? "≈" : ""}{fmtSeconds(s.seconds)}</span>
        {n > 1 && <span className="h3-tile-n">{n} takes</span>}
      </Thumb>
      <div className="h3-row" style={{ gap: 5 }}>
        <span className={`h3-dot ${statusClass(newest?.status ?? "none", rendering.size > 0)}`} />
        {s.cut?.locked && <i className="pi pi-lock h3-lock" title="Locked in the cut: its approved take" />}
        <b>{s.shot}</b>
        {s.size && <span className="h3-muted h3-small h3-ell">{s.size}</span>}
      </div>
      {s.multishot && s.multishot.length > 1 && (
        <span className="h3-muted h3-small" title="One generation of these script shots (continuous: multishot)">
          <i className="pi pi-clone" /> {s.multishot.map((p) => p.id).join(" · ")}
        </span>
      )}
      {s.action && <span className="h3-tile-action" title={s.action}>{s.action}</span>}
      {badges.length > 0 && <Badges badges={badges} max={2} />}
      {prog && <Progress value={prog.value} max={prog.max} />}
    </div>
  );
}

function ShotBin() {
  const ep = useApp((s) => s.ep);
  const pass = useApp((s) => s.pass);
  const st = useStatus();
  const err = useApp((s) => (s.ep ? s.statusError[statusKey(s.ep, s.pass)] : undefined));
  const loading = useApp((s) => (s.ep ? !!s.statusLoading[statusKey(s.ep, s.pass)] : false));
  const collapsed = useApp((s) => s.collapsedSeq);
  const [filter, setFilter] = useState("");
  const [view, setView] = useView("seriesmith.shotsView");
  const groups = useMemo(() => groupBySequence(st?.shots ?? []), [st]);
  const { list: targets, seriesDefault } = useTargets();
  if (!ep) return null;
  if (err && !st) {
    return (
      <div className="h3-pad h3-col">
        <div className="h3-note h3-note-err">{err}</div>
        <div className="h3-row">
          <button className="h3-btn" onClick={() => void refreshEpisode()}>Retry</button>
          <span className="h3-muted h3-small">If the {pass} pass isn't built yet, press Build.</span>
        </div>
      </div>
    );
  }
  // P5: a new episode lands here with nothing built, so say what comes next
  // rather than showing an empty bin
  if (!st) {
    return (
      <div className="h3-empty-state h3-col" style={{ gap: 6 }}>
        {loading ? "Loading…" : (
          <>
            <div>The {pass} pass isn't built yet.</div>
            <div className="h3-muted h3-small">
              <b>Build</b> turns the script into shots. Then the <b>Refs</b> tab, for the pictures
              every shot needs — nothing renders until its references are there.
            </div>
          </>
        )}
      </div>
    );
  }
  const aspect = aspectOf(st);
  const f = filter.trim().toLowerCase();
  return (
    <>
      <div className="h3-row h3-pad" style={{ paddingTop: 0 }}>
        <input className="h3-in h3-grow" placeholder="Filter shots (id, size, subject)" value={filter} onChange={(e) => setFilter(e.target.value)} />
        {loading && <i className="pi pi-spin pi-spinner h3-muted" />}
        <span className="h3-seg" title="Shots as a list (takes under each) or a board of pictures">
          <button className={view === "list" ? "h3-on" : ""} onClick={() => setView("list")}>List</button>
          <button className={view === "board" ? "h3-on" : ""} onClick={() => setView("board")}>Board</button>
        </span>
        <button className="h3-btn" title="Every take of this episode, large: arrow through them" onClick={() => openGallery({ kind: "shots" })}>
          <i className="pi pi-images" /> Gallery
        </button>
      </div>
      {err && <div className="h3-pad"><div className="h3-note h3-note-err">{err}</div></div>}
      <div className="h3-scroll h3-sep">
        {groups.map((g) => {
          const key = `${g.sequence}@${g.start}`;
          const shots = f
            ? g.shots.filter((s) => [s.shot, s.size ?? "", ...s.subjects, s.sequence ?? ""].some((x) => x.toLowerCase().includes(f)))
            : g.shots;
          if (!shots.length) return null;
          const isCollapsed = !!collapsed[key] && !f;
          return (
            <div key={key} className="h3-seq">
              <div className="h3-seq-head" onClick={() => toggleSequence(key)}
                // two clicks have folded it back; its takes, large
                onDoubleClick={() => openGallery({ kind: "shots", seq: g.sequence })}
                title="Click to fold, double-click to see every take of it in the gallery">
                <span className="h3-chev">{isCollapsed ? "▶" : "▼"}</span>
                <b>{g.sequence}</b>
                <span className="h3-muted h3-small">{g.shots.length} shot{g.shots.length > 1 ? "s" : ""} · {fmtSeconds(g.seconds)}</span>
                <button className="h3-btn h3-btn-sm" style={{ marginLeft: "auto" }}
                  title="Render this sequence's shots again, as new takes with the same seeds (after a relight or a character change): only what changed differs. The takes you have stay."
                  onClick={(e) => { e.stopPropagation(); renderSequence(g.sequence, g.shots.map((s) => s.shot)); }}>
                  Re-render…
                </button>
                <button className="h3-btn h3-btn-sm"
                  title="Relight: every plate this sequence uses at another time, in other weather or light (a flashback, a night version)"
                  onClick={(e) => { e.stopPropagation(); openRelight(g.sequence); }}>
                  Relight…
                </button>
              </div>
              {!isCollapsed && (view === "board" ? (
                <div className="h3-board">
                  {shots.map((s) => <ShotTile key={s.shot} ep={ep} pass={pass} s={s} aspect={aspect} targets={targets} seriesDefault={seriesDefault} />)}
                </div>
              ) : shots.map((s) => <ShotRow key={s.shot} ep={ep} pass={pass} s={s} aspect={aspect} targets={targets} seriesDefault={seriesDefault} />))}
            </div>
          );
        })}
        {!st.shots.length && <div className="h3-empty-state">The {pass} shotlist has no shots.</div>}
      </div>
    </>
  );
}

/**
 * P10: the pass's issue notepad. The count is the open ones — an issue whose
 * shot has been rebuilt or re-rendered reads "addressed" and isn't counted.
 */
/** The toolbar's rest, each by its name: the selected shot as a form and in the
 * Inspector, the series config as text, the recording; in ComfyUI the Refs tab too
 * (a page with a top bar has that tab above the panel). */
function MoreMenu({ selShot }: { selShot: string | null }) {
  const [at, setAt] = useState<{ x: number; y: number } | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const btn = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!at) return;
    const down = (e: PointerEvent) => {
      const t = e.target as Node;
      if (!box.current?.contains(t) && !btn.current?.contains(t)) setAt(null);
    };
    const key = (e: KeyboardEvent) => e.key === "Escape" && setAt(null);
    window.addEventListener("pointerdown", down, true);
    window.addEventListener("keydown", key);
    return () => {
      window.removeEventListener("pointerdown", down, true);
      window.removeEventListener("keydown", key);
    };
  }, [at]);
  const item = (icon: string, label: string, title: string, run: () => void, disabled = false) => (
    <button role="menuitem" disabled={disabled} title={title} onClick={() => { setAt(null); run(); }}>
      <i className={icon} /> {label}
    </button>
  );
  return (
    <>
      <button ref={btn} className={`h3-btn h3-icon${at ? " h3-on" : ""}`} aria-label="More" aria-haspopup="menu" aria-expanded={!!at}
        title="More: the selected shot as a form or in the Inspector, series.json as text, the recording"
        onClick={(e) => {
          const r = e.currentTarget.getBoundingClientRect();
          setAt(at ? null : { x: r.left, y: r.bottom + 2 });
        }}>
        <i className="pi pi-ellipsis-h" />
      </button>
      {at && (
        <div ref={box} className="h3-menu" role="menu" style={{ left: at.x, top: at.y }}>
          {item("pi pi-pencil", selShot ? `Edit ${selShot}…` : "Edit the selected shot…", "Edit the selected shot as a form",
            () => selShot && openShotForm({ shot: selShot, after: null }), !selShot)}
          {item("pi pi-sliders-h", selShot ? `Inspect ${selShot}` : "Inspect the selected shot", "The Inspector: the selected shot's prompt, refs, overrides and takes",
            () => openInspector())}
          {item("pi pi-book", "series.json as text…", "Edit the series config (series.json) as text", () => openSource("series"))}
          {item("pi pi-volume-up", "Recording…", "The dialogue recording: attach one, align the script to it, or clear it", () => openTrackPanel())}
          {!host().topBar && item("h3-ico-images", "Open the Refs tab", "Open the Refs tab", () => host().show("refs"))}
        </div>
      )}
    </>
  );
}

function IssuesButton() {
  const n = useIssueCount();
  const ep = useApp((s) => s.ep);
  const pass = useApp((s) => s.pass);
  useEffect(() => {
    if (ep) void loadIssues(ep, pass);
  }, [ep, pass]);
  return (
    <button
      className={`h3-btn${n ? " h3-on" : ""}`}
      title={n
        ? `${n} issue${n === 1 ? "" : "s"} noted for this pass — open the list, or copy the export`
        : "Issues: what is wrong with this pass (select a clip and press n while you watch)"}
      onClick={() => openIssues(true)}
    >
      <i className="pi pi-comment" /> Issues{n ? <span className="h3-small">&nbsp;{n}</span> : null}
    </button>
  );
}

export function ShotsTab() {
  // inside ComfyUI the queue's controls sit on top of this panel
  const queueHere = useApp((s) => s.queueInPanel);
  if (!queueHere) return <ShotsBody />;
  return (
    <div className="h3-col" style={{ height: "100%", minHeight: 0, gap: 0 }}>
      <QueueBar />
      <div style={{ flex: "1 1 auto", minHeight: 0 }}><ShotsBody /></div>
    </div>
  );
}

function ShotsBody() {
  const ep = useApp((s) => s.ep);
  const selShot = useApp((s) => s.shot);
  const simple = useApp((s) => s.simple);
  if (simple) return <SimplePanel />;
  return (
    <div className="h3-surface">
      <EpisodeHead side={(
        <span className="h3-row" style={{ gap: 4 }}>
          <button className="h3-btn h3-icon" aria-label="Refresh"
            title="Refresh: read the episode again from disk, and rescan the project folders (after adding an episode outside the editor)"
            onClick={() => { void loadEpisodes(); void refreshEpisode(); }}>
            <i className="pi pi-refresh" />
          </button>
          <ModeSwitch />
        </span>
      )} />
      {ep && (
        <div className="h3-toolbar">
          <span className="h3-group">
            <button className="h3-btn" title="Add a shot after the selected one (a form: who, size, length, action, dialogue, camera, sound)"
              onClick={() => openShotForm({ shot: null, after: selShot })}><i className="pi pi-plus" /> Shot</button>
          </span>
          <span className="h3-group" title="The episode's text, and what is wrong with the pass">
            <button className="h3-btn" title="Edit the episode's script" onClick={() => openSource("script")}><i className="pi pi-file-edit" /> Script</button>
            <button className="h3-btn" title="Series settings: the series config as a form" onClick={() => openSeriesForm()}><i className="pi pi-cog" /> Series</button>
            <IssuesButton />
          </span>
          {/* ComfyUI: the timeline is a bottom panel, opened from here. A page with a top
              bar of its own has the timeline, and Play all in its bar, always in view */}
          {!host().topBar && (
            <span className="h3-group" title="Watching it">
              <button className="h3-btn h3-icon" aria-label="Play all" title="Play all: the cut from its takes" onClick={() => playAll()}><i className="pi pi-play" /></button>
              <button className="h3-btn" title="Open the timeline" onClick={() => host().show("timeline")}><i className="h3-ico-film" /> Timeline</button>
            </span>
          )}
          <span className="h3-group">
            <MoreMenu selShot={selShot} />
          </span>
        </div>
      )}
      <EpisodeHeader />
      <BuildBar />
      <ShotBin />
    </div>
  );
}
