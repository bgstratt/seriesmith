// seriesmith's queue, on the standalone page (docs/DESIGN.md, "The queue"):
// the top bar's jobs button (running and queued counts, the current job's
// progress) and "Render on" choice, and the Jobs window -- every job by
// backend, with cancel, retry, move and pause, and each job's log.
//
// The queue lives in the server (GET /seriesmith/jobs); "seriesmith.job" and
// "seriesmith.queue" events keep this copy current.

import { useEffect, useState, useSyncExternalStore } from "react";
import { focusRef, openJobs, openSettings, select, selectEpisode, setRenderBackend } from "../actions";
import { cutTake } from "../lib/format";
import { api, host } from "../host";
import { statusKey, store, useApp } from "../store";
import { FloatingWindow } from "./FloatingWindow";
import { SettingsWindow } from "./SettingsWindow";

export interface QJob {
  id: string;
  kind: string;
  lane: string;
  title: string;
  info: Record<string, unknown>;
  status: "queued" | "running" | "succeeded" | "failed" | "canceled";
  progress: number;
  step: number | null;
  steps: number | null;
  created: number;
  started: number | null;
  finished: number | null;
  error: string;
  log: string[];
  can_retry: boolean;
}

interface Lane { paused: boolean; parallel: number; waiting: string[]; running: string[]; down?: string }
interface Snapshot { jobs: QJob[]; lanes: Record<string, Lane>; paid?: { count: number; limit: number | null } }

// ---- a copy of the server's queue -------------------------------------------

let snap: Snapshot = { jobs: [], lanes: {} };
const subs = new Set<() => void>();
const notify = () => subs.forEach((f) => f());
let wired = false;

async function refresh() {
  try {
    const r = await api().fetch("/seriesmith/jobs");
    if (r.ok) {
      snap = (await r.json()) as Snapshot;
      notify();
    }
  } catch {
    /* the server is away: the dot in the top bar says so */
  }
}

function wire() {
  if (wired) return;
  wired = true;
  host().on("seriesmith.job", (d) => {
    const j = d as QJob;
    const jobs = snap.jobs.some((x) => x.id === j.id)
      ? snap.jobs.map((x) => (x.id === j.id ? j : x))
      : [j, ...snap.jobs];
    snap = { ...snap, jobs };
    notify();
    if (j.status === "queued" || j.status === "running") return;
    void refresh(); // a lane's lists moved
  });
  host().on("seriesmith.queue", () => void refresh());
  void refresh();
}

function useQueue(): Snapshot {
  wire();
  return useSyncExternalStore(
    (f) => {
      subs.add(f);
      return () => subs.delete(f);
    },
    () => snap,
  );
}

async function act(action: string, body: Record<string, unknown>) {
  try {
    const r = await api().fetch(`/seriesmith/jobs/${action}`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    const data = await r.json();
    if (!r.ok) host().toast("error", `Couldn't ${action} that job`, String(data.error ?? r.statusText));
    else {
      snap = data as Snapshot;
      notify();
    }
  } catch (e) {
    host().toast("error", `Couldn't ${action} that job`, String(e));
  }
}

function fmt(sec: number): string {
  const s = Math.max(0, Math.round(sec));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

function elapsed(j: QJob, now: number): string {
  if (!j.started) return "";
  return fmt((j.finished ?? now) - j.started);
}

/** A job's picture: what it made (`info.picture`, set by the server as it succeeds: a take's
 * thumbnail, a ref's picture, an upscaled crop), else for a shot job its take's thumbnail when
 * the episode's status is loaded (the take it makes once it has one, else the one in the cut). */
function useJobThumb(j: QJob): string | null {
  const ep = typeof j.info?.ep === "string" ? j.info.ep : null;
  const shot = typeof j.info?.shot === "string" ? j.info.shot : null;
  const pass = j.info?.pass === "final" ? "final" : "proxy";
  const s = useApp((st) => (ep && shot ? st.status[statusKey(ep, pass)]?.shots.find((x) => x.shot === shot) : undefined));
  if (!ep) return null;
  if (typeof j.info?.picture === "string") return api().thumbUrl(ep, j.info.picture, 128, String(j.finished ?? ""));
  if (!s) return null;
  const t = s.takes.find((x) => x.take === j.info?.take && x.thumb) ?? cutTake(s);
  return t?.thumb ? api().thumbUrl(ep, t.thumb, 128) : null;
}

/** What a job is for, opened: its shot in the Shots tab (on the take it made) or its ref in
 * the Refs tab, in its episode. Null when it's for neither (a master, a cue). */
function jobTarget(j: QJob): { label: string; open: () => void } | null {
  const ep = typeof j.info?.ep === "string" ? j.info.ep : null;
  if (!ep) return null;
  const goTo = () => { if (store.get().ep !== ep) selectEpisode(ep); };
  const ref = typeof j.info?.ref === "string" ? j.info.ref : null;
  if (ref) {
    return { label: `Open ${ref} in Refs`, open: () => { goTo(); focusRef(ref); } };
  }
  const shot = typeof j.info?.shot === "string" ? j.info.shot : null;
  if (shot) {
    const take = typeof j.info?.take === "number" ? j.info.take : null;
    return {
      label: `Open ${shot}${take ? ` t${String(take).padStart(2, "0")}` : ""} in Shots`,
      open: () => { goTo(); host().show("shots"); select(shot, j.status === "succeeded" ? take : null); },
    };
  }
  return null;
}

const ORDINAL = ["1st", "2nd", "3rd"];

function JobThumb({ j, place }: { j: QJob; place: number }) {
  const url = useJobThumb(j);
  const to = jobTarget(j);
  return (
    <div className={`sm-job-thumb${to ? " sm-job-link" : ""}`} style={url ? { backgroundImage: `url("${url}")` } : undefined}
      title={to?.label} onClick={to?.open}>
      {!url && (j.status === "queued" && place >= 0 ? ORDINAL[place] ?? `${place + 1}th` : "")}
    </div>
  );
}

// ---- the top bar -------------------------------------------------------------

/** The jobs button: what is running and waiting, the current job's progress. */
export function JobsButton() {
  const q = useQueue();
  const running = q.jobs.filter((j) => j.status === "running");
  const queued = q.jobs.filter((j) => j.status === "queued").length;
  const failed = q.jobs.filter((j) => j.status === "failed").length;
  const cur = running[0];
  const label = running.length || queued
    ? `${running.length} running · ${queued} queued`
    : failed ? `${failed} failed` : "Jobs";
  return (
    <button className="sm-jobs-btn" onClick={() => openJobs(!store.get().jobsOpen)} title="seriesmith's queue">
      <i className={running.length ? "pi pi-spin pi-spinner" : "pi pi-list"} />
      <span>{label}</span>
      {cur && (
        <span className="sm-bar" title={`${cur.title}: ${Math.round(cur.progress * 100)}%`}>
          <span style={{ width: `${Math.round(cur.progress * 100)}%` }} />
        </span>
      )}
    </button>
  );
}

/** Where renders go this session, for the whole page. */
export function BackendChoice() {
  const backends = useApp((s) => s.backends);
  const chosen = useApp((s) => s.renderBackend);
  if (!backends || !backends.length) return null;
  return (
    <label className="sm-backend" title="Where renders from this page go (each shot's own: its target decides)">
      Render on
      <select value={chosen} onChange={(e) => setRenderBackend(e.target.value)}>
        <option value="">each shot's own</option>
        {backends.map((b) => (
          <option key={b.name} value={b.name} disabled={!!b.down} title={b.down ?? b.where}>
            {b.name}{b.down ? " (not answering)" : ""}
          </option>
        ))}
      </select>
    </label>
  );
}

/** Inside ComfyUI: Render on, the Jobs button and Settings, on top of the
 * Shots panel (the standalone page has them in its top bar). */
export function QueueBar() {
  const on = useApp((s) => s.queueInPanel);
  if (!on) return null;
  return (
    <div className="sm-queue-bar">
      <BackendChoice />
      <JobsButton />
      <button className="sm-jobs-btn" title="This machine's settings: the Comfy API key, ComfyUI, deployments, the paid-run cap"
        onClick={() => openSettings(!store.get().settingsOpen)}>
        <i className="pi pi-cog" /> Settings
      </button>
    </div>
  );
}

/** The Jobs and Settings windows, in ComfyUI's overlay (the standalone page
 * mounts its own). */
export function PanelQueueWindows() {
  const on = useApp((s) => s.queueInPanel);
  if (!on) return null;
  return (
    <>
      <JobsWindow />
      <SettingsWindow />
    </>
  );
}

// ---- the window --------------------------------------------------------------

export function JobsWindow() {
  const open = useApp((s) => s.jobsOpen);
  if (!open) return null;
  return <JobsBody />;
}

function JobsBody() {
  const q = useQueue();
  const [now, setNow] = useState(Date.now() / 1000);
  const [openLog, setOpenLog] = useState<string | null>(null);
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => clearInterval(t);
  }, []);
  const lanes = [...new Set([...Object.keys(q.lanes), ...q.jobs.map((j) => j.lane)])].sort();
  const paid = q.paid;
  const running = q.jobs.filter((j) => j.status === "running").length;
  const waitingN = q.jobs.filter((j) => j.status === "queued").length;
  const live = running + waitingN;
  const head = (
    <>
      <div className="h3-head-text">
        <span className="h3-win-title">Jobs</span>
        <span className="h3-small h3-muted">
          {q.jobs.filter((j) => j.status === "running").length} running · {q.jobs.filter((j) => j.status === "queued").length} waiting
        </span>
      </div>
      {paid && (paid.count > 0 || paid.limit != null) && (
        <span className={`h3-small ${paid.limit != null && paid.count >= paid.limit ? "h3-warn" : "h3-muted"}`}
          title="Runs sent to a paid backend (Comfy Cloud, Router, a deployment) since the server started; the limit is in Settings">
          paid runs {paid.count}{paid.limit != null ? ` of ${paid.limit}` : ""}
          {paid.count > 0 && (
            <button className="h3-link" style={{ marginLeft: 6 }} title="Start the count again"
              onClick={() => void act("paid-reset", {})}>reset</button>
          )}
        </span>
      )}
      {live > 0 && (
        <button className="h3-btn" title="Cancel every waiting and running job: the waiting ones leave the queue, the running ones are asked to stop"
          onClick={() => {
            if (confirm(`Cancel all ${live} job${live === 1 ? "" : "s"}? ${running} running ${running === 1 ? "is" : "are"} stopped, ${waitingN} waiting leave the queue.`)) {
              void act("cancel-all", {});
            }
          }}>
          <i className="pi pi-ban" /> Cancel all
        </button>
      )}
      <button className="h3-btn h3-icon" onClick={() => void refresh()} title="Refresh"><i className="pi pi-refresh" /></button>
      <button className="h3-btn h3-icon" onClick={() => openJobs(false)} title="Close"><i className="pi pi-times" /></button>
    </>
  );
  return (
    <FloatingWindow storageKey="seriesmith.jobs.rect" head={head}
                    defaultRect={() => ({ x: Math.max(0, window.innerWidth - 480), y: 48, w: 460, h: 520 })}>
      <div className="sm-jobs">
        {!q.jobs.length && <div className="h3-empty-state">No jobs yet. What you generate from this page waits here.</div>}
        {lanes.map((name) => {
          const lane = q.lanes[name];
          const waiting = lane?.waiting ?? [];
          // in the lane's order: running, then waiting as it will run (a move shows where it went), then the rest
          const order = (j: (typeof q.jobs)[number]) => (j.status === "running" ? -1 : waiting.indexOf(j.id) >= 0 ? waiting.indexOf(j.id) : waiting.length);
          const jobs = q.jobs.filter((j) => j.lane === name).map((j, i) => ({ j, i }))
            .sort((a, b) => order(a.j) - order(b.j) || a.i - b.i).map((x) => x.j);
          return (
            <section key={name} className="sm-lane">
              <header>
                <b>{name}</b>
                <span className="h3-muted h3-small">
                  {lane ? (lane.parallel === 1 ? "one at a time" : `${lane.parallel} at once`) : ""}
                  {lane?.paused ? " · paused" : ""}
                  {lane?.down ? ` · waiting for its backend: ${lane.down}` : ""}
                  {waiting.length > 0 ? ` · ${waiting.length} waiting` : ""}
                </span>
                <span className="h3-grow" />
                {lane && (
                  <button className="h3-btn" onClick={() => void act("pause", { lane: name, paused: !lane.paused })}>
                    <i className={lane.paused ? "pi pi-play" : "pi pi-pause"} /> {lane.paused ? "Resume" : "Pause"}
                  </button>
                )}
              </header>
              {jobs.map((j) => {
                const w = waiting.indexOf(j.id);
                const place = w >= 0 ? w + (lane?.running.length ?? 0) : -1;
                const busy = j.status === "queued" || j.status === "running";
                return (
                  <div key={j.id} className={`sm-job sm-${j.status}`}>
                    <div className="sm-job-row">
                      <JobThumb j={j} place={place} />
                      <div className="sm-job-main">
                        <div className="h3-row" style={{ alignItems: "baseline" }}>
                          {(() => {
                            const to = jobTarget(j);
                            return to
                              ? <button className="h3-link sm-job-title h3-ell" title={`${to.label} (${j.id})`} onClick={to.open}>{j.title}</button>
                              : <span className="sm-job-title h3-ell" title={j.id}>{j.title}</span>;
                          })()}
                          <span className="h3-muted h3-small h3-nowrap">
                            {j.status}{j.status === "running" && j.step && j.steps ? ` · step ${j.step}/${j.steps}` : ""}
                            {j.started ? ` · ${elapsed(j, now)}` : ""}
                          </span>
                        </div>
                        {/* where a backend that runs requests in turn has it (Router) */}
                        {j.status === "running" && typeof j.info?.remote === "string" && (
                          <span className="h3-small h3-muted">{j.info.remote}</span>
                        )}
                        {j.status === "running" && (
                          <div className="sm-bar wide"><span style={{ width: `${Math.round(j.progress * 100)}%` }} /></div>
                        )}
                        {j.error && <div className="h3-small" style={{ color: "var(--h3-failed)" }}>{j.error}</div>}
                      </div>
                      {j.status === "queued" && w > 1 && (
                        <button className="h3-btn h3-icon" title="To the front: next to run" onClick={() => void act("move", { id: j.id, index: 0 })}><i className="pi pi-angle-double-up" /></button>
                      )}
                      {j.status === "queued" && w > 0 && (
                        <button className="h3-btn h3-icon" title="Earlier" onClick={() => void act("move", { id: j.id, index: w - 1 })}><i className="pi pi-arrow-up" /></button>
                      )}
                      {j.status === "queued" && w >= 0 && w < waiting.length - 1 && (
                        <button className="h3-btn h3-icon" title="Later" onClick={() => void act("move", { id: j.id, index: w + 1 })}><i className="pi pi-arrow-down" /></button>
                      )}
                      {busy && (
                        <button className="h3-btn h3-icon" title="Cancel" onClick={() => void act("cancel", { id: j.id })}><i className="pi pi-times" /></button>
                      )}
                      {(j.status === "failed" || j.status === "canceled") && j.can_retry && (
                        <button className="h3-btn h3-again" title="Again, as a new take" onClick={() => void act("retry", { id: j.id })}>Again</button>
                      )}
                      <button className="h3-link h3-small" title="Its log" onClick={() => setOpenLog(openLog === j.id ? null : j.id)}>log</button>
                    </div>
                    {openLog === j.id && (
                      <pre className="sm-log">{j.log.length ? j.log.join("\n") : "(nothing logged)"}</pre>
                    )}
                  </div>
                );
              })}
            </section>
          );
        })}
      </div>
    </FloatingWindow>
  );
}
