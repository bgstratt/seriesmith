"""
seriesmith's queue (seriesmith/queue.py) and the editor rendering through it
(runner.Runner, api.post_render through the standalone server), on the fake
backend.
"""
from __future__ import annotations

import asyncio
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

from seriesmith import takes as T  # noqa: E402
from seriesmith.backends.fake import FakeBackend  # noqa: E402
from seriesmith.queue import Job, Queue  # noqa: E402


def settle_queue_threads(timeout: float = 3.0) -> None:
    """Let the queue's workers (threads named seriesmith-<lane>) finish before a
    test's folder is deleted: a worker marks its job done, then rewrites the
    journal in that folder, and a cleanup racing the write fails with "the
    directory is not empty" (seen under the full suite's load). A worker that
    never ends (HoldRun) is waited on for what's left of `timeout`, no more."""
    import threading
    end = time.time() + timeout
    for t in [t for t in threading.enumerate() if t.name.startswith("seriesmith-")]:
        t.join(max(0.0, end - time.time()))


def wait_for(cond, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    raise AssertionError("timed out")


class Gate:
    """Work that waits until let go, so a test can see a job running."""

    def __init__(self):
        self.go = threading.Event()
        self.started = threading.Event()

    def work(self, status="succeeded"):
        def run(job, report):
            self.started.set()
            report(0.5, 4, 8, "half way")
            while not self.go.wait(0.01):
                if job.cancel_asked:
                    return "canceled"
            return status
        return run


class QueueTest(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.q = Queue(lambda e, d: self.events.append((e, d)))

    def job(self, work, lane="local", **kw):
        return self.q.submit(Job(kind="test", lane=lane, title=kw.pop("title", "a job"),
                                 work=work, **kw))

    def test_your_own_comfyui_runs_one_job_at_a_time(self):
        g = Gate()
        a = self.job(g.work(), title="a")
        b = self.job(g.work(), title="b")
        g.started.wait(5)
        self.assertEqual((a.status, b.status), ("running", "queued"))
        g.go.set()
        wait_for(lambda: b.status == "succeeded")
        self.assertEqual(a.status, "succeeded")

    def test_long_local_work_runs_one_at_a_time_beside_the_renders(self):
        """The cpu lane (a master, align) is serial too, and its own: a render
        on `local` runs while it does."""
        g, r = Gate(), Gate()
        a = self.job(g.work(), lane="cpu", title="master")
        b = self.job(g.work(), lane="cpu", title="align")
        render = self.job(r.work(), title="render")
        g.started.wait(5)
        r.started.wait(5)
        self.assertEqual((a.status, b.status, render.status), ("running", "queued", "running"))
        g.go.set()
        r.go.set()
        wait_for(lambda: b.status == "succeeded" and render.status == "succeeded")

    def test_a_job_waiting_on_a_test_runs_once_it_passes_with_nothing_else_happening(self):
        """A retry step waits for its take's checks, which land after the take's job has ended:
        no job starts or ends then, so the queue looks again by itself (and when nudged)."""
        from unittest import mock
        from seriesmith import queue as QM
        ready = threading.Event()
        with mock.patch.object(QM, "WAIT_POLL", 0.05):
            j = self.job(lambda job, report: "succeeded", lane="steps", wait=lambda: not ready.is_set())
            time.sleep(0.2)
            self.assertEqual(j.status, "queued")
            ready.set()
            wait_for(lambda: j.status == "succeeded")
        ready2 = threading.Event()
        k = self.job(lambda job, report: "succeeded", lane="steps", wait=lambda: not ready2.is_set())
        time.sleep(0.1)
        self.assertEqual(k.status, "queued")
        ready2.set()
        self.q.nudge()                                      # at once, not at the next look
        wait_for(lambda: k.status == "succeeded", 1.0)

    def test_a_cloud_lane_runs_several(self):
        g = Gate()
        jobs = [self.job(g.work(), lane="router") for _ in range(3)]
        wait_for(lambda: all(j.status == "running" for j in jobs))
        g.go.set()
        wait_for(lambda: all(j.status == "succeeded" for j in jobs))

    def test_cancel_a_waiting_job_and_a_running_one(self):
        g = Gate()
        undone = []
        a = self.job(g.work())
        b = self.job(g.work(), on_cancel=lambda j: undone.append(j.id))
        g.started.wait(5)
        self.q.cancel(b.id)
        self.assertEqual((b.status, undone), ("canceled", [b.id]))
        self.q.cancel(a.id)
        wait_for(lambda: a.status == "canceled")

    def test_cancel_all(self):
        g = Gate()
        a = self.job(g.work())
        rest = [self.job(g.work()) for _ in range(3)]
        other = self.job(g.work(), lane="router")
        g.started.wait(5)
        wait_for(lambda: other.status == "running")
        self.assertEqual(self.q.cancel_all("gpu" if a.lane == "gpu" else a.lane), 4)
        wait_for(lambda: a.status == "canceled")
        self.assertTrue(all(j.status == "canceled" for j in rest))
        self.assertEqual(other.status, "running")       # another lane's
        self.assertEqual(self.q.cancel_all(), 1)
        wait_for(lambda: other.status == "canceled")
        self.assertEqual(self.q.cancel_all(), 0)

    def test_a_cancel_asked_while_staging_stops_the_run_once_it_starts(self):
        """Cancel before the work has a run to stop (it's uploading, staging):
        the run is stopped as soon as it starts, not left to render to the end.
        Asked after it started: stopped then. Either way, once."""
        for early in (True, False):
            with self.subTest(early=early):
                staging, armed, stops = threading.Event(), threading.Event(), []

                def work(job, report):
                    staging.set()
                    if early:
                        wait_for(lambda: job.cancel_asked)        # still staging
                    self.q.arm_cancel(job, lambda: stops.append(1))
                    armed.set()
                    wait_for(lambda: job.cancel_asked)
                    return "canceled"
                j = self.job(work)
                staging.wait(5)
                if not early:
                    armed.wait(5)
                self.q.cancel(j.id)
                wait_for(lambda: j.status == "canceled")
                self.assertEqual(stops, [1])

    def test_move_and_pause(self):
        g = Gate()
        self.q.pause("local")
        a, b, c = (self.job(g.work(), title=t) for t in "abc")
        self.q.move(c.id, 0)
        self.assertEqual(self.q.list()["lanes"]["local"]["waiting"], [c.id, a.id, b.id])
        self.assertEqual(a.status, "queued")
        self.q.pause("local", False)
        wait_for(lambda: c.status == "running")
        g.go.set()
        wait_for(lambda: all(j.status == "succeeded" for j in (a, b, c)))
        with self.assertRaises(ValueError):
            self.q.move(a.id, 0)

    def test_a_failure_is_the_jobs_and_says_why(self):
        def boom(job, report):
            raise RuntimeError("CUDA out of memory")
        j = self.job(boom)
        wait_for(lambda: j.status == "failed")
        self.assertIn("CUDA out of memory", j.error)
        self.assertIn(("execution_error", {"prompt_id": j.id,
                                           "exception_message": j.error}), self.events)

    def test_a_lane_whose_backend_doesnt_answer_holds_its_jobs_until_it_does(self):
        import seriesmith.queue as Q
        old, Q.DOWN_POLL = Q.DOWN_POLL, 0.05
        self.addCleanup(setattr, Q, "DOWN_POLL", old)
        down = {"local": "http://127.0.0.1:8188 doesn't answer (refused)"}
        self.q.unreachable = lambda lane: down.get(lane)
        ran = []
        a = self.job(lambda job, r: ran.append("a") or "succeeded", title="a")
        b = self.job(lambda job, r: ran.append("b") or "succeeded", title="b")
        cpu = self.job(lambda job, r: "succeeded", lane="cpu", title="cpu")
        wait_for(lambda: self.q.lanes["local"].down)
        wait_for(lambda: cpu.status == "succeeded")       # another lane goes on
        time.sleep(0.2)
        self.assertEqual(ran, [])
        self.assertEqual((a.status, b.status), ("queued", "queued"))
        self.assertEqual(list(self.q.lanes["local"].waiting), [a, b])   # in their order, unrun
        self.assertIn("doesn't answer", self.q.list()["lanes"]["local"]["down"])
        self.assertIn("waiting: http://127.0.0.1:8188 doesn't answer (refused)", a.log)
        down.clear()                                       # ComfyUI back
        wait_for(lambda: a.status == b.status == "succeeded")
        self.assertEqual(ran, ["a", "b"])
        self.assertEqual(self.q.lanes["local"].down, "")

    def test_a_job_running_when_its_backend_goes_away_fails_once(self):
        import seriesmith.queue as Q
        old, Q.DOWN_POLL = Q.DOWN_POLL, 0.05
        self.addCleanup(setattr, Q, "DOWN_POLL", old)
        down = {}
        self.q.unreachable = lambda lane: down.get(lane)

        def crash(job, report):
            down["local"] = "doesn't answer"               # ComfyUI dies under it
            raise RuntimeError("CUDA error: unknown error")
        a = self.job(crash, title="a")
        b = self.job(lambda job, r: "succeeded", title="b")
        wait_for(lambda: a.status == "failed")
        wait_for(lambda: self.q.lanes["local"].down)
        self.assertIn("CUDA error", a.error)               # the one running fails, once
        self.assertEqual(b.status, "queued")               # the next waits
        down.clear()
        wait_for(lambda: b.status == "succeeded")

    def test_retry_does_it_again(self):
        made = []

        def again():
            made.append(1)
            return Job(kind="test", lane="local", title="again", work=lambda j, r: "succeeded")
        j = self.job(lambda job, r: "failed", retry=again)
        wait_for(lambda: j.status == "failed")
        new = self.q.retry(j.id)
        wait_for(lambda: new.status == "succeeded")
        self.assertEqual(made, [1])

    def test_events_in_comfyuis_shapes_with_the_job_id(self):
        g = Gate()
        j = self.job(g.work())
        g.started.wait(5)
        g.go.set()
        wait_for(lambda: j.status == "succeeded")
        kinds = [e for e, d in self.events if isinstance(d, dict) and d.get("prompt_id") == j.id]
        self.assertEqual(kinds[0], "execution_start")
        self.assertIn("progress", kinds)
        self.assertEqual(kinds[-1], "execution_success")
        self.assertTrue(any(e == "seriesmith.job" and d["log"] == ["half way"]
                            for e, d in self.events))


class EditorRenderTest(unittest.TestCase):
    """The editor's Render, through `seriesmith serve`: the take goes on the
    queue and is rendered on its backend; its record says so."""

    def setUp(self):
        try:
            from aiohttp.test_utils import TestClient, TestServer  # noqa: F401
        except ImportError as e:                          # pragma: no cover
            self.skipTest(f"needs aiohttp: {e}")
        from test_render import FIXTURE, build_episode
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.addCleanup(settle_queue_threads)              # runs first: cleanups are LIFO
        self.shows = os.path.join(self._tmp.name, "Shows")
        self.ep = os.path.join(self.shows, "ks01")
        os.makedirs(self.ep)
        shutil.copy(os.path.join(FIXTURE, "series.json"), self.ep)
        shutil.copy(os.path.join(FIXTURE, "script.md"), os.path.join(self.ep, "ks01.md"))
        build_episode(self.ep)
        os.environ["SERIESMITH_SETTINGS"] = os.path.join(self._tmp.name, "user", "settings.json")
        self.addCleanup(os.environ.pop, "SERIESMITH_SETTINGS", None)
        self.addCleanup(setattr, T, "MANAGED", None)

    def test_render_from_the_editor_goes_through_the_queue(self):
        from aiohttp.test_utils import TestClient, TestServer

        from fakes import saver_outputs
        from seriesmith.server import standalone
        from seriesmith.settings import Settings
        fb = FakeBackend("deployment:minimax_h3_ref2va", "deployment", outputs=saver_outputs)

        async def go():
            app = standalone.make_app([self.shows], Settings(comfyui_url="http://127.0.0.1:0"),
                                      backends={fb.name: fb})
            async with TestClient(TestServer(app)) as client:
                ws = await client.ws_connect("/ws")
                r = await client.post("/seriesmith/render", json={
                    "ep": self.ep, "pass": "proxy", "shots": ["sh010"],
                    "backend": "deployment"})
                res = await r.json()
                self.assertEqual(r.status, 200, res)
                (q,) = res["queued"]
                heard = []
                while True:
                    m = await asyncio.wait_for(ws.receive_json(), 10)
                    heard.append(m["type"])
                    if m["type"] == "seriesmith.take" and m["data"]["status"] == "ok":
                        break
                jobs = await (await client.get("/seriesmith/jobs")).json()
                await ws.close()
                return q, heard, jobs
        q, heard, jobs = asyncio.run(go())
        self.assertEqual(q["backend"], "deployment:minimax_h3_ref2va")
        take = T.get_take(self.ep, "proxy", "sh010", q["take"])
        self.assertEqual(take.status, "ok")
        sc = take.sidecar
        self.assertEqual((sc["queue"], sc["backend"], sc["comfy_prompt_id"]),
                         ("seriesmith", fb.name, q["prompt_id"]))
        self.assertTrue(sc["backend_job"].startswith("fake-"))
        self.assertIn("execution_start", heard)
        self.assertEqual(jobs["jobs"][0]["status"], "succeeded")
        self.assertEqual(len(fb.submitted), 1)


if __name__ == "__main__":
    unittest.main()


class JobPictureTest(unittest.TestCase):
    """What a job made, recorded for the Jobs window (runner.picture): the file's path from
    the episode, only when it's there."""

    def test_recorded_from_the_episode(self):
        from seriesmith import runner as RN
        tmp = tempfile.mkdtemp(prefix="jobpic-")
        try:
            ep = os.path.join(tmp, "show", "ep01")
            os.makedirs(ep)
            pic = os.path.join(tmp, "show", "refs", "_bg", "alcove_left.png")
            os.makedirs(os.path.dirname(pic))
            with open(pic, "wb") as fh:
                fh.write(b"png")
            j = Job(kind="ref", lane="local", title="t", work=lambda job, report: "succeeded",
                    info={"ep": ep})
            RN.picture(j, ep, os.path.join(tmp, "show", "refs", "_bg", "missing.png"))
            self.assertNotIn("picture", j.info)
            RN.picture(j, ep, pic)
            self.assertEqual(j.info["picture"], "../refs/_bg/alcove_left.png")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
