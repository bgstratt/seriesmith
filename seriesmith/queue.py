"""
seriesmith's job queue (docs/DESIGN.md, "The queue"): the server's list of
work, sent to backends. One lane per backend: your own ComfyUI renders one
job at a time (the proxy can't reorder ComfyUI's queue, so the order is ours),
a cloud backend several at once. A queued job can be cancelled, moved, or a
lane paused; a running one cancelled; a finished one retried.

A job is a description (what it is, for the Jobs window) and a `work`
function that does it: work(job, report) -> "succeeded" | "failed" |
"canceled", where report(...) updates its progress and log, and
job.cancel_run, given by the work once it has something to cancel (arm_cancel), stops it.

Every change goes out as the event "seriesmith.job" (the job's to_json());
progress also goes out in ComfyUI's shapes ("progress", "execution_start",
"execution_success", "execution_error"), with the job's id as the prompt id,
which is how the editor's thumbnails already follow a render.

Resilience (docs/PLAN.md, step 11):
- a job with a `limit` (seconds) that runs past it is stopped and failed,
  saying so (a hung ComfyUI otherwise holds its lane for good);
- with a `journal` file, every job that isn't done and has a `record` (the
  file its result goes into) is listed there with its `resume` (what
  recover.py needs to find and collect its run again after a restart), and
  so is a step of seriesmith's own with a `resume` naming it (`step`), to be
  made again from its parameters, and long local work (`kind` "local": a
  master, align), queued again or listed as stopped;
- paid runs are counted (`charge`), and refused past `paid_limit`;
- a lane whose backend doesn't answer (`unreachable`: your ComfyUI stopped or crashed) holds
  its jobs rather than failing them one after another: a job about to start goes back to the
  head of its lane, unrun, and the lane waits (`down`, the reason), asking again every
  DOWN_POLL seconds, and carries on when it answers. A job running when the backend went
  away fails as it does, once: what was running then may be why.
"""
from __future__ import annotations

import itertools
import os
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from typing import Callable
from seriesmith.core import fileio as F

STATUSES = ("queued", "running", "succeeded", "failed", "canceled")
DONE = ("succeeded", "failed", "canceled")
PARALLEL = 4                     # jobs at once on a backend that isn't your own ComfyUI
# lanes that run one job at a time: your own ComfyUI, and long work of
# seriesmith's own on this machine (a master, align: ffmpeg, Whisper)
SERIAL = ("local", "cpu")
LOG_LINES = 200
KEEP_DONE = 200                  # finished jobs kept in the list


# seconds between looks at a job waiting on a test (Job.wait) while nothing else wakes the queue
WAIT_POLL = 5.0
# seconds between asking a lane's backend again while it doesn't answer (Lane.down)
DOWN_POLL = 15.0

class PaidLimit(ValueError):
    """A paid run refused: this session has made as many as Settings allows."""


def now() -> float:
    return time.time()


@dataclass
class Job:
    kind: str                                    # "render", ...
    lane: str                                    # the backend's name
    title: str                                   # "ep02 sh180 t03"
    work: Callable = field(repr=False)
    info: dict = field(default_factory=dict)     # ep, pass, shot, take, target, ...
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    status: str = "queued"
    progress: float = 0.0                        # 0..1
    step: int | None = None
    steps: int | None = None
    created: float = field(default_factory=now)
    started: float | None = None
    finished: float | None = None
    error: str = ""
    log: list[str] = field(default_factory=list)
    cancel_run: Callable | None = field(default=None, repr=False)
    cancel_asked: bool = False
    retry: Callable | None = field(default=None, repr=False)   # () -> new Job or None
    # a queued job cancelled before it ran: what to undo (a render: its take)
    on_cancel: Callable | None = field(default=None, repr=False)
    # the job it waits for (a continuity shot: the one it continues), on any
    # lane; or several (a clip's renders wait for all its pictures)
    after: str | list | None = None
    # or a test: waits while wait() is true (a step waiting on pictures: their
    # takes still queued, whichever job they are on, across a restart too)
    wait: Callable[[], bool] | None = field(default=None, repr=False)
    # stopped and failed past this many seconds of running (None: no limit)
    limit: float | None = None
    # the file its result goes into, and what finding its run again needs
    record: str | None = None
    resume: dict | None = None
    # set when the queue stops it (its time limit): what the record should say
    stop_note: str = ""
    # what it answers, for the page (a master's or align's result), as it goes
    result: dict | None = None

    def to_json(self) -> dict:
        return {"id": self.id, "kind": self.kind, "lane": self.lane, "title": self.title,
                "after": self.after, "limit": self.limit,
                "info": self.info, "status": self.status, "progress": self.progress,
                "step": self.step, "steps": self.steps, "created": self.created,
                "started": self.started, "finished": self.finished, "error": self.error,
                "log": self.log[-20:], "can_retry": self.retry is not None,
                "result": self.result}


class Lane:
    def __init__(self, name: str, parallel: int):
        self.name = name
        self.parallel = parallel
        self.waiting: deque[Job] = deque()
        self.running: set[str] = set()
        self.paused = False
        self.down = ""                 # why its backend doesn't answer: its jobs wait ("" answers)


class Queue:
    def __init__(self, emit: Callable[[str, object], None] | None = None,
                 serial: Callable[[str], bool] | None = None, journal: str | None = None,
                 name: str = "seriesmith"):
        """`emit(event, data)` sends to the page; `serial(lane)` says whether a
        lane runs one job at a time (default: the lanes in SERIAL);
        `journal` is the file the live jobs are listed in (none: not kept).
        `name` is what a take this queue runs records as its `queue`: the
        server's "seriesmith", ComfyUI's host its own, the command line "cli",
        so each sweeps only its own takes (takes.sweep_queued)."""
        self.name = name
        self._emit = emit or (lambda e, d: None)
        self._serial = serial or (lambda lane: lane in SERIAL)
        # how many at once a lane takes, when its backend says (a provider's own limit)
        self.lane_limit: Callable[[str], int | None] = lambda lane: None
        # why a lane's backend can't be reached (None: it answers, or the lane has none to ask):
        # asked before each job starts there (the runner sets it)
        self.unreachable: Callable[[str], str | None] = lambda lane: None
        self._down_timers: dict[str, threading.Timer] = {}
        self.journal = journal
        # the last session's jobs, read now: the host recovers them only once its
        # backends answer, and a job submitted or finished before then rewrites the
        # journal from this queue's own jobs, which lost them (2026-11-14: a ComfyUI
        # restart dropped 10 queued song takes). Written back with the live jobs
        # until recovery takes them (take_last_session).
        self._carried: dict = F.read_json_or(journal, {}, want=dict) if journal else {}
        self.paid_count = 0
        self.paid_limit: int | None = None
        self._lock = threading.RLock()
        self._wake = threading.Condition(self._lock)
        self._recheck: threading.Timer | None = None    # _recheck_later's timer
        self.lanes: dict[str, Lane] = {}
        self.jobs: dict[str, Job] = {}
        self._order = itertools.count()
        self._last_progress: dict[str, float] = {}

    # -- what the page sees -------------------------------------------------

    def list(self) -> dict:
        with self._lock:
            jobs = sorted(self.jobs.values(), key=lambda j: (j.status in DONE, -j.created
                                                             if j.status in DONE else j.created))
            return {"jobs": [j.to_json() for j in jobs], "paid": self.paid(),
                    "lanes": {n: {"paused": l.paused, "parallel": l.parallel, "down": l.down,
                                  "waiting": [j.id for j in l.waiting],
                                  "running": sorted(l.running)} for n, l in self.lanes.items()}}

    def alive(self) -> set[str]:
        """Ids of the jobs queued or running (a take's sweep asks)."""
        with self._lock:
            return {i for i, j in self.jobs.items() if j.status not in DONE}

    def _changed(self, job: Job) -> None:
        self._emit("seriesmith.job", job.to_json())

    # -- paid runs ----------------------------------------------------------

    def charge(self, what: str) -> None:
        """One paid run (`what`: the backend) about to be queued: counted, or
        PaidLimit when this session has had `paid_limit` already. Asked before
        anything is reserved, so a refusal leaves nothing behind."""
        with self._lock:
            if self.paid_limit is not None and self.paid_count >= self.paid_limit:
                raise PaidLimit(f"not queued on {what}: this session has sent {self.paid_count} "
                                f"paid run{'s' if self.paid_count != 1 else ''}, the limit in "
                                "Settings (raise it, or reset the count in Jobs)")
            self.paid_count += 1
        self._emit("seriesmith.queue", self.list()["lanes"])

    def paid(self) -> dict:
        return {"count": self.paid_count, "limit": self.paid_limit}

    # -- the journal --------------------------------------------------------

    def write_journal(self) -> None:
        """The live jobs that have a record, for recover.py after a restart."""
        if not self.journal:
            return
        with self._lock:
            live = {j.id: {"kind": j.kind, "lane": j.lane, "title": j.title, "info": j.info,
                           "record": j.record, "resume": j.resume,
                           "status": j.status, "created": j.created}
                    for j in self.jobs.values()
                    if j.status not in DONE and (j.record or (j.resume or {}).get("step")
                                                 or (j.resume or {}).get("kind") == "local")}
            live = {**self._carried, **live}
        if not live and not os.path.exists(self.journal):
            return                                        # nothing to keep: no file made for it
        try:
            F.write_json(self.journal, live, indent=1, end="", ensure_ascii=True, default=str)
        except OSError:
            pass                                          # best effort: never fail a job for it

    def close(self, stop_lanes=("cpu",)) -> None:
        """The server stopping: the journal written as the jobs stand and kept
        so (a job running now is listed running, for the next start to say so),
        and the runs on `stop_lanes` (work on this machine: a master, align)
        stopped rather than left going with no server to follow them. A render
        runs in its backend and is found again; it is left alone."""
        self.write_journal()
        with self._lock:
            self.journal = None
            stop = [j for j in self.jobs.values()
                    if j.status == "running" and j.lane in stop_lanes and j.cancel_run]
            for j in stop:
                j.cancel_asked = True
        for j in stop:
            try:
                j.cancel_run()
            except Exception:                            # noqa: BLE001  best effort
                pass

    def read_journal(self) -> dict:
        """What the journal lists now ({} if none)."""
        if not self.journal:
            return {}
        return F.read_json_or(self.journal, {}, want=dict)

    def take_last_session(self) -> dict:
        """The jobs the journal listed when this queue was made (the last session's),
        handed to recovery once: after this, the journal is this queue's own jobs."""
        with self._lock:
            out, self._carried = self._carried, {}
        return out

    def arm_cancel(self, job: Job, cancel: Callable[[], None]) -> None:
        """What stops a running job, given once the work has started its run. A
        cancel (or the time limit) asked before then, while it was still
        staging, is carried out now; it was lost before, and the run went on to
        the end. Under the lock with cancel(): exactly one of them calls it."""
        with self._lock:
            job.cancel_run = cancel
            asked = job.cancel_asked
        if asked:
            try:
                cancel()
            except Exception as e:                       # noqa: BLE001  best effort
                job.log.append(f"cancel: {e}")

    # -- time limits --------------------------------------------------------

    def _overtime(self, job_id: str) -> None:
        with self._lock:
            job = self.jobs.get(job_id)
            if job is None or job.status != "running":
                return
            mins = round((job.limit or 0) / 60)
            job.stop_note = (f"stopped: it ran past its time limit ({mins} min), so it was "
                             "taken as hung")
            job.cancel_asked = True
            job.log.append(job.stop_note)
            cancel = job.cancel_run
        if cancel is not None:
            try:
                cancel()
            except Exception as e:                       # noqa: BLE001  best effort
                job.log.append(f"cancel: {e}")

    # -- adding and running -------------------------------------------------

    def _lane(self, name: str) -> Lane:
        if name not in self.lanes:
            self.lanes[name] = Lane(name, 1 if self._serial(name) else (self.lane_limit(name) or PARALLEL))
        return self.lanes[name]

    def submit(self, job: Job) -> Job:
        with self._lock:
            self.jobs[job.id] = job
            self._lane(job.lane).waiting.append(job)
            self._trim()
        self.write_journal()
        self._changed(job)
        self._dispatch()
        return job

    def add_done(self, job: Job) -> Job:
        """A job that ended before this queue started (one the server was
        running when it stopped), listed as it ended, for the page to see and
        retry."""
        job.finished = job.finished or now()
        with self._lock:
            self.jobs[job.id] = job
            self._trim()
        self._changed(job)
        return job

    def _trim(self) -> None:
        done = sorted((j for j in self.jobs.values() if j.status in DONE),
                      key=lambda j: j.finished or 0)
        for j in done[:max(0, len(done) - KEEP_DONE)]:
            del self.jobs[j.id]

    def nudge(self) -> None:
        """Look at the waiting jobs again now: something a job's wait() reads has changed (a
        take's checks recorded: its retry step)."""
        self._dispatch()

    def _recheck_later(self) -> None:
        """While a job waits on a test (wait()), look again every WAIT_POLL seconds: what it
        waits for may change without any job of this queue starting or ending."""
        with self._lock:
            if self._recheck is not None or not any(
                    j.wait is not None for lane in self.lanes.values() for j in lane.waiting):
                return
            t = self._recheck = threading.Timer(WAIT_POLL, self._rechecked)
        t.daemon = True
        t.start()

    def _rechecked(self) -> None:
        with self._lock:
            self._recheck = None
        self._dispatch()

    def _dispatch(self) -> None:
        start = []
        with self._lock:
            for lane in self.lanes.values():
                while not lane.paused and not lane.down and len(lane.running) < lane.parallel:
                    # the first waiting job whose `after` is done (or gone)
                    job = next((j for j in lane.waiting if not self._waits(j)), None)
                    if job is None:
                        break
                    lane.waiting.remove(job)
                    lane.running.add(job.id)
                    job.status, job.started = "running", now()
                    start.append(job)
        for job in start:
            self._changed(job)
            threading.Thread(target=self._run, args=(job,), daemon=True,
                             name=f"seriesmith-{job.lane}").start()
        if start:
            self.write_journal()
        self._recheck_later()

    def _waits(self, job: Job) -> bool:
        """Still waiting for the job (or any of the jobs) it comes after."""
        ids = job.after if isinstance(job.after, list) else [job.after] if job.after else []
        if any((b := self.jobs.get(i)) is not None and b.status not in DONE for i in ids):
            return True
        if job.wait is not None:
            try:
                return bool(job.wait())
            except Exception:                            # noqa: BLE001  can't tell: run it
                return False
        return False

    def _why_down(self, lane: str) -> str | None:
        try:
            return self.unreachable(lane) or None
        except Exception:                                # noqa: BLE001  can't tell: run it
            return None

    def _hold(self, job: Job, why: str) -> None:
        """A job about to start on a lane whose backend doesn't answer: back at the head of
        the lane, unrun, and the lane waits until the backend answers again."""
        with self._lock:
            lane = self.lanes[job.lane]
            lane.running.discard(job.id)
            job.status, job.started = "queued", None
            lane.waiting.appendleft(job)
            was, lane.down = lane.down, why
            job.log.append(f"waiting: {why}")
            del job.log[:-LOG_LINES]
        self.write_journal()
        self._changed(job)
        if not was:
            self._emit("seriesmith.queue", self.list()["lanes"])
        self._ask_later(job.lane)

    def _ask_later(self, lane: str) -> None:
        with self._lock:
            if lane in self._down_timers:
                return
            t = self._down_timers[lane] = threading.Timer(DOWN_POLL, self._ask_again, args=(lane,))
        t.daemon = True
        t.start()

    def _ask_again(self, lane: str) -> None:
        """A lane that was down: its backend asked again; it carries on once it answers."""
        why = self._why_down(lane)
        with self._lock:
            self._down_timers.pop(lane, None)
            l = self.lanes.get(lane)
            if l is None or not l.down:
                return
            l.down = why or ""
        if why:
            self._ask_later(lane)
            return
        self._emit("seriesmith.queue", self.list()["lanes"])
        self._dispatch()

    def _run(self, job: Job) -> None:
        why = self._why_down(job.lane)
        if why:
            self._hold(job, why)
            return
        self._emit("execution_start", {"prompt_id": job.id})
        if job.limit:
            t = threading.Timer(job.limit, self._overtime, args=(job.id,))
            t.daemon = True
            t.start()

        def report(progress: float | None = None, step: int | None = None,
                   steps: int | None = None, line: str | None = None) -> None:
            with self._lock:
                if progress is not None:
                    job.progress = max(0.0, min(1.0, float(progress)))
                if step is not None:
                    job.step, job.steps = step, steps
                if line:
                    job.log.append(line)
                    del job.log[:-LOG_LINES]
            t = now()
            if line or t - self._last_progress.get(job.id, 0) >= 0.25:
                self._last_progress[job.id] = t
                self._emit("progress", {"prompt_id": job.id, "value": round(job.progress * 100),
                                        "max": 100})
                self._changed(job)

        try:
            status = job.work(job, report)
            if job.cancel_asked and status != "succeeded":
                status = "canceled"
        except Exception as e:                           # noqa: BLE001  the job fails, not us
            status, job.error = "failed", f"{type(e).__name__}: {e}"
        if job.stop_note and status != "succeeded":
            status, job.error = "failed", job.stop_note   # its time limit, not the user
        with self._lock:
            job.status = status if status in DONE else "failed"
            job.finished = now()
            if job.status == "succeeded":
                job.progress = 1.0
            self.lanes[job.lane].running.discard(job.id)
            self._last_progress.pop(job.id, None)
        self.write_journal()
        if job.status == "failed":
            self._emit("execution_error", {"prompt_id": job.id, "exception_message": job.error})
        elif job.status == "canceled":
            self._emit("execution_interrupted", {"prompt_id": job.id})
        else:
            self._emit("execution_success", {"prompt_id": job.id})
        self._changed(job)
        self._dispatch()

    # -- what the page can do -----------------------------------------------

    def cancel(self, job_id: str) -> Job:
        """A queued job leaves the queue; a running one is asked to stop."""
        with self._lock:
            job = self.jobs[job_id]
            if job.status == "queued":
                self._lane(job.lane).waiting.remove(job)
                job.status, job.finished = "canceled", now()
                cancelled_waiting = True
            elif job.status == "running":
                job.cancel_asked = True
                cancelled_waiting = False
            else:
                return job
            # read under the lock, as arm_cancel sets it: one of the two calls it
            cancel = job.cancel_run
        if cancelled_waiting:
            self.write_journal()
            if job.on_cancel is not None:
                job.on_cancel(job)
            self._emit("execution_interrupted", {"prompt_id": job.id})
            self._changed(job)
        elif cancel is not None:
            try:
                cancel()
            except Exception as e:                       # noqa: BLE001  best effort
                job.log.append(f"cancel: {e}")
        return job

    def cancel_all(self, lane: str | None = None) -> int:
        """Every queued and running job (of one lane, or all): the waiting ones first, so none
        starts as the running ones stop, then the running ones asked to. How many."""
        with self._lock:
            mine = [j for j in self.jobs.values()
                    if j.status in ("queued", "running") and (lane is None or j.lane == lane)]
        mine.sort(key=lambda j: j.status != "queued")
        n = 0
        for j in mine:
            try:
                if self.cancel(j.id).status in ("canceled", "running"):
                    n += 1
            except KeyError:
                pass
        return n

    def move(self, job_id: str, index: int) -> Job:
        """A queued job to `index` in its lane's waiting line (0: next)."""
        with self._lock:
            job = self.jobs[job_id]
            if job.status != "queued":
                raise ValueError(f"{job.title} is {job.status}; only a queued job moves")
            lane = self._lane(job.lane)
            lane.waiting.remove(job)
            lane.waiting.insert(max(0, min(index, len(lane.waiting))), job)
        self._emit("seriesmith.queue", self.list()["lanes"])
        return job

    def pause(self, lane: str, paused: bool = True) -> None:
        with self._lock:
            self._lane(lane).paused = paused
        self._emit("seriesmith.queue", self.list()["lanes"])
        if not paused:
            self._dispatch()

    def retry(self, job_id: str) -> Job | None:
        """A finished job done again (a render: a new take with its settings)."""
        with self._lock:
            job = self.jobs[job_id]
            if job.status not in DONE or job.retry is None:
                raise ValueError(f"{job.title} can't be retried ({job.status})")
        new = job.retry()
        return self.submit(new) if new is not None else None
