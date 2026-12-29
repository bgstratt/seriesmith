"""
Job planning rules (seriesmith.jobs) and graph patching. h3pipe's end-to-end
render tests against a fake ComfyUI stayed behind: seriesmith renders through
a backend (tests/test_render_take.py).
"""
from __future__ import annotations

import json
import os
import random
import subprocess
import sys
import tempfile
import threading
import unittest
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
from seriesmith import jobs as J  # noqa: E402
from seriesmith import takes as T  # noqa: E402
from seriesmith import shotnodes as SN  # noqa: E402
from seriesmith.backends import Progress  # noqa: E402
from seriesmith.backends.fake import FakeBackend, FakeRun  # noqa: E402

FIXTURE = os.path.join(HERE, "fixtures", "kitchen_sink")
WORKFLOW = os.path.join(ROOT, "seriesmith", "targets", "video", "minimax_h3_ref2va", "workflow.json")
ENV = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8",
           PYTHONPATH=os.pathsep.join(filter(None, [ROOT, os.environ.get("PYTHONPATH")])))


def build_episode(root: str, refs: bool = True) -> None:
    for flags in ([], ["--proxy"]):
        subprocess.run([sys.executable, "-m", "seriesmith", "build",
                        os.path.join(FIXTURE, "series.json"),
                        os.path.join(FIXTURE, "script.md"), "-o", root, *flags],
                       check=True, capture_output=True, env=ENV)
    if refs:
        stub_refs(root)


def stub_refs(root: str) -> None:
    """An empty file at every reference path the build asked for, so shots
    aren't blocked for missing refs (these tests are about takes)."""
    for name in ("refs_todo.json", "refs_todo_proxy.json"):
        p = os.path.join(root, name)
        if not os.path.isfile(p):
            continue
        for item in json.load(open(p, encoding="utf-8")):
            f = os.path.join(root, item["path"])
            os.makedirs(os.path.dirname(f), exist_ok=True)
            if not os.path.isfile(f):
                open(f, "wb").close()
    # the dialogue recording dub shots read isn't in refs_todo
    for name in ("shotlist.json", "shotlist_proxy.json"):
        p = os.path.join(root, "shotlist", name)
        track = (json.load(open(p, encoding="utf-8")).get("defaults", {}).get("master_track")
                 if os.path.isfile(p) else None)
        if track:
            f = os.path.join(root, track)
            os.makedirs(os.path.dirname(f), exist_ok=True)
            if not os.path.isfile(f):
                open(f, "wb").close()


def shot_ids(root: str, pass_: str = "final") -> list[str]:
    return [s["id"] for s in J.load_shotlist(root, pass_)["shots"]]


# ---------------------------------------------------------------------------
# planning
# ---------------------------------------------------------------------------

class PlanTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = cls._tmp.name
        build_episode(cls.root)
        cls.doc = J.load_shotlist(cls.root, "final")

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def setUp(self):
        for sub in ("renders", "renders_proxy"):
            d = os.path.join(self.root, sub)
            if os.path.isdir(d):
                import shutil
                shutil.rmtree(d)

    def plan(self, i=0, ov=None, **req):
        sid = self.doc["shots"][i]["id"]
        return J.plan_job(self.root, "final", self.doc, i, J.RenderRequest(sid, **req), ov,
                          rng=random.Random(7))

    def finished_take(self, sid, n=None):
        t = T.reserve_take(self.root, "final", sid, {"status": "queued"}, take=n)
        T.update_sidecar(t.paths.sidecar, status="ok")
        open(t.paths.mp4, "wb").close()
        return t

    def test_first_render_uses_built_seed(self):
        j = self.plan()
        self.assertEqual((j.action, j.take, j.seed_source), ("render", 1, "stable"))
        self.assertEqual(j.seed, self.doc["shots"][0]["seed"])

    def test_skip_then_redo_gets_new_seed(self):
        self.finished_take("sh010")
        self.assertEqual(self.plan().action, "skip")
        j = self.plan(redo=True)
        self.assertEqual((j.action, j.take, j.seed_source), ("redo", 2, "new"))
        self.assertNotEqual(j.seed, self.doc["shots"][0]["seed"])
        self.assertLess(j.seed, 2 ** J.NEW_SEED_BITS)

    def test_seed_modes(self):
        self.finished_take("sh010")
        built = self.doc["shots"][0]["seed"]
        self.assertEqual(self.plan(redo=True, seed_mode="same").seed, built)
        self.assertEqual(self.plan(redo=True, seed=5).seed_source, "typed")
        self.assertEqual(self.plan(seed_mode="new").seed_source, "new")
        ov = T.set_override({}, "sh010", seed=99)
        j = self.plan(redo=True, ov=ov)
        self.assertEqual((j.seed, j.seed_source), (99, "override"))
        self.assertEqual(self.plan(redo=True, ov=ov, seed_mode="new").seed_source, "new")
        self.assertEqual(self.plan(redo=True, ov=ov, seed=5).seed, 5)

    def test_queued_take_is_busy_failed_is_retried_with_built_seed(self):
        T.reserve_take(self.root, "final", "sh010", {"status": "queued"})
        self.assertEqual(self.plan().action, "busy")
        T.update_sidecar(T.take_paths(self.root, "final", "sh010", 1).sidecar, status="failed")
        j = self.plan()
        self.assertEqual((j.action, j.take, j.seed_source), ("retry", 2, "stable"))

    def test_take_asked_while_one_is_queued_gets_its_own_seed(self):
        # the first take has the built seed; a second asked for before it's done
        # gets a new one, else the two render the same
        T.reserve_take(self.root, "final", "sh010", {"status": "queued"})
        j = self.plan(redo=True)
        self.assertEqual((j.action, j.take, j.seed_source), ("retry", 2, "new"))
        self.assertNotEqual(j.seed, self.doc["shots"][0]["seed"])
        self.assertEqual(self.plan(redo=True, seed_mode="same").seed_source, "same")

    def test_forced_take(self):
        self.finished_take("sh010")
        j = self.plan(take=1)
        self.assertEqual((j.action, j.take, j.forced), ("overwrite", 1, True))

    def test_overrides_and_request_precedence(self):
        ov = T.set_override({}, "sh010", "final", prompt="custom", base_hash="stale",
                            steps=11, model="ov_model.safetensors",
                            loras=[{"name": "a", "strength": 0.5}])
        j = self.plan(ov=ov)
        self.assertEqual((j.prompt, j.steps, j.model), ("custom", 11, "ov_model.safetensors"))
        self.assertEqual(j.loras, [{"name": "a", "strength": 0.5}])
        self.assertEqual(j.overridden, ["loras", "model", "prompt", "steps"])
        self.assertTrue(j.override_stale)
        j = self.plan(ov=ov, steps=3, loras=[])
        self.assertEqual((j.steps, j.loras), (3, []))
        T.set_override(ov, "sh010", "final", base_hash=J.story_hash(self.doc["shots"][0]))
        self.assertFalse(self.plan(ov=ov).override_stale)

    def test_size_request_override_and_take(self):
        built = (self.doc["defaults"]["width"], self.doc["defaults"]["height"])
        self.assertNotIn(built, ((1024, 576), (960, 544)))
        self.assertIsNone(self.plan().size)
        # an override renders every take of the pass at its size; a request beats it
        ov = T.set_override({}, "sh010", "final", size="1024x576")
        j = self.plan(ov=ov)
        self.assertEqual((j.size, j.width, j.height), ((1024, 576), 1024, 576))
        self.assertIn("size", j.overridden)
        self.assertEqual(self.plan(ov=ov, size="960x544").size, (960, 544))
        # the shotlist's own size is no override at all
        self.assertIsNone(self.plan(size=f"{built[0]}x{built[1]}").size)
        # off H3's 32 grid: that shot's error, naming the nearest legal sizes
        bad = self.plan(size="1350x768")
        self.assertEqual(bad.action, "error")
        self.assertIn("1344", bad.error)
        # the take renders and records it; a size is how it renders, not what the shot is
        take = J.start_job(j)
        s = T.read_json(take.paths.shotlist)["shots"][0]
        sc = T.read_json(take.paths.sidecar)
        self.assertEqual((s["width"], s["height"], sc["width"], sc["height"]), (1024, 576, 1024, 576))
        self.assertEqual(sc["shot_hash"], J.story_hash(self.doc["shots"][0]))
        self.assertEqual(sc["preset_hash"], J.preset_hash(self.doc, self.doc["shots"][0]))
        self.assertEqual(J.parse_size([960, 544]), (960, 544))
        with self.assertRaises(ValueError):
            J.parse_size("big")

    def test_lora_from_shotlist(self):
        # kitchen_sink sh040 has `lora: none`; others inherit the series LoRA
        idx = {s["id"]: i for i, s in enumerate(self.doc["shots"])}
        self.assertEqual(self.plan(idx["sh040"]).loras, [])
        self.assertEqual(self.plan(idx["sh010"]).loras,
                         [{"name": "series_turbo_8step.safetensors", "strength": 1.0}])
        self.assertEqual(self.plan(idx["sh210"]).loras,
                         [{"name": "seq_lora.safetensors", "strength": 1.0}])

    def test_parse_lora(self):
        self.assertEqual(J.parse_lora("none"), [])
        self.assertEqual(J.parse_lora("a.safetensors:0.6"), [{"name": "a.safetensors", "strength": 0.6}])
        self.assertEqual(J.parse_lora("C:/x/a.safetensors"),
                         [{"name": "C:/x/a.safetensors", "strength": 1.0}])

    def test_start_job_writes_frozen_shotlist_and_sidecar(self):
        ov = T.set_override({}, "sh010", "final", prompt=["one", "two"])
        j = self.plan(ov=ov, seed=42, note="hello")
        take = J.start_job(j)
        frozen = T.read_json(take.paths.shotlist)
        self.assertEqual(len(frozen["shots"]), 1)
        s = frozen["shots"][0]
        self.assertEqual((s["seed"], s["prompt"], s["id"]), (42, ["one", "two"], "sh010"))
        self.assertEqual(frozen["subjects"], self.doc["subjects"])
        sc = T.read_json(take.paths.sidecar)
        self.assertEqual((sc["status"], sc["seed"], sc["seed_source"], sc["note"]),
                         ("queued", 42, "typed", "hello"))
        self.assertEqual(sc["shot_hash"], J.story_hash(self.doc["shots"][0]))
        self.assertEqual([r["slot"] for r in sc["refs"]][-2:], ["Picture 1", "Picture 4"])
        self.assertEqual(sc["refs"][0]["sha1"], T.file_sha1(os.path.join(self.root, sc["refs"][0]["path"])))
        self.assertEqual(sc["missing_refs"], [])


# ---------------------------------------------------------------------------
# graph patching
# ---------------------------------------------------------------------------

class GraphTest(unittest.TestCase):
    def setUp(self):
        self.base = J.load_graph(WORKFLOW)

    def test_lora_chain(self):
        g = json.loads(json.dumps(self.base))
        J.apply_loras(g, [{"name": "a", "strength": 1.0}, {"name": "b", "strength": 0.6},
                          {"name": "c", "strength": 0.3}])
        loras = {k: v for k, v in g.items() if v["class_type"] == J.LORA}
        self.assertEqual(len(loras), 3)
        first = next(k for k, v in loras.items() if v["inputs"]["lora_name"] == "a")
        b = next(k for k, v in loras.items() if v["inputs"]["lora_name"] == "b")
        c = next(k for k, v in loras.items() if v["inputs"]["lora_name"] == "c")
        self.assertEqual(g[b]["inputs"]["model"], [first, 0])
        self.assertEqual(g[c]["inputs"]["model"], [b, 0])
        self.assertEqual(g[c]["inputs"]["strength_model"], 0.3)
        # whatever read the first LoRA now reads the last one, and nothing else does
        readers = [k for k, v in g.items() for x in v["inputs"].values() if x == [c, 0]]
        self.assertEqual(readers, ["3"])
        self.assertFalse([k for k, v in g.items() if k not in (b,)
                          for x in v["inputs"].values() if x == [first, 0]])

    def test_no_lora_is_strength_zero(self):
        g = json.loads(json.dumps(self.base))
        J.apply_loras(g, [])
        self.assertEqual(g["2"]["inputs"]["strength_model"], 0.0)

    def test_graph_for(self):
        with tempfile.TemporaryDirectory() as root:
            build_episode(root)
            doc = J.load_shotlist(root, "proxy")
            j = J.plan_job(root, "proxy", doc, 0, J.RenderRequest("sh010"), {})
            take = J.start_job(j)
            g = J.graph_for(self.base, j, take, review_copy=False)
            li, si = g["11"]["inputs"], g["42"]["inputs"]
            self.assertEqual(li["index"], 0)
            self.assertEqual(os.path.normpath(os.path.join(root, li["shotlist_file"])),
                             os.path.normpath(take.paths.shotlist))
            self.assertEqual(si["take"], 1)
            self.assertEqual(si["subfolder"], "renders_proxy")
            self.assertEqual(os.path.normpath(os.path.join(root, si["sidecar"])),
                             os.path.normpath(take.paths.sidecar))
            self.assertEqual(g["1"]["inputs"]["unet_name"], j.model)
            self.assertEqual(g["2"]["inputs"]["lora_name"], "proxy_turbo_4step.safetensors")
            self.assertFalse([v for v in g.values() if v["class_type"] == "SaveVideo"])

    def test_graph_leaves_lora_alone_when_none_named(self):
        with tempfile.TemporaryDirectory() as root:
            build_episode(root)
            import copy
            doc = copy.deepcopy(J.load_shotlist(root, "final"))   # the loaded doc is shared
            doc["defaults"]["lora"] = ""
            j = J.plan_job(root, "final", doc, 0, J.RenderRequest("sh010"), {})
            self.assertIsNone(j.loras)
            take = T.Take("sh010", 1, "final", T.take_paths(root, "final", "sh010", 1))
            g = J.graph_for(self.base, j, take)
            self.assertEqual(g["2"]["inputs"], self.base["2"]["inputs"])


# ---------------------------------------------------------------------------
# a fake ComfyUI (h3pipe's), for the tests that talk to ComfyUI directly
# ---------------------------------------------------------------------------

def png_bytes(w: int, h: int, rgb=(128, 128, 128)) -> bytes:
    """A flat-colour RGB PNG, stdlib only."""
    import struct
    import zlib

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))
    row = b"\x00" + bytes(rgb) * w
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(row * h, 6)) + chunk(b"IEND", b""))


def wav_bytes(seconds: float = 1.0, rate: int = 48000, freq: float = 220.0) -> bytes:
    """A mono 16-bit PCM wav of a sine tone, stdlib only."""
    import array
    import io
    import math
    import wave

    n = max(1, int(round(seconds * rate)))
    a = array.array("h", (int(12000 * math.sin(2 * math.pi * freq * i / rate))
                          for i in range(n)))
    if sys.byteorder == "big":
        a.byteswap()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(a.tobytes())
    return buf.getvalue()


class FakeComfy:
    """Just enough of ComfyUI's API. Each /prompt runs 'instantly' and does what
    the save node does, according to `mode`: 'node' (writes mp4 and closes the
    sidecar), 'oldnode' (writes the mp4 only), 'error' (execution error),
    'hold' (accepted, and left pending in the queue) or 'reject' (node_errors).
    `running`/`pending` are what /queue reports; other POSTs land in `posts`.

    A reference-image graph (refs) is played too: H3SaveRefTake writes a
    flat PNG (its colour from the seed) beside the sidecar and closes it; a
    graph that kept SaveImage gets its PNG in the job's outputs, served by
    /view. `nodes` is what /object_info knows (drop "H3SaveRefTake" to play a
    ComfyUI whose node pack predates it).

    A voice-reference graph (an audio target) is played the same way:
    H3SaveRefAudio writes a wav of the requested length beside the sidecar
    and closes it; a graph that kept SaveAudio gets a flac in the job's
    outputs (as ComfyUI's own SaveAudio writes), served by /view."""

    def __init__(self):
        self.mode = "node"
        self.nodes = {"H3SaveRefTake", "H3SaveRefAudio", "H3SaveShot", "H3ShotListLoader",
                      "SaveImage", "SaveAudio"}
        self.info: dict[str, dict] = {}           # /object_info/<class> in full, when set
        self.predicted_frames = 199               # what a duration predictor "chooses"
        self.files: dict[str, bytes] = {}         # /view filename -> bytes
        self.userdata: dict[str, dict] = {}       # "workflows/x.json" -> saved workflow
        self.userdata_raw: dict[str, bytes] = {}  # the same, as written (POST /userdata)
        self.graphs: list[dict] = []
        self.history: dict[str, dict] = {}
        self.running: list[str] = []
        self.pending: list[str] = []
        self.posts: list[tuple[str, dict]] = []
        self.uploads: dict[str, bytes] = {}       # /upload/image: "sub/name" -> bytes
        self.backends: dict = {}                  # play_runner's PlayBackends, by name
        fake = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, obj):
                body = json.dumps(obj).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path.startswith("/history/"):
                    pid = self.path.rsplit("/", 1)[1]
                    self._send({pid: fake.history[pid]} if pid in fake.history else {})
                elif self.path.startswith("/api/userdata?"):
                    from urllib.parse import parse_qs, urlparse
                    q = parse_qs(urlparse(self.path).query)
                    folder = (q.get("dir") or [""])[0].strip("/")
                    pre = folder + "/" if folder else ""
                    self._send(sorted(k[len(pre):] for k in fake.userdata if k.startswith(pre)))
                elif self.path.startswith("/api/userdata/"):
                    from urllib.parse import unquote
                    key = unquote(self.path[len("/api/userdata/"):])
                    if key in fake.userdata:
                        self._send(fake.userdata[key])
                    else:
                        self.send_response(404)
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                elif self.path == "/object_info":
                    # everything this ComfyUI knows: `info` when it is set,
                    # else a bare entry per class in `nodes`
                    self._send(dict({c: {"input": {}} for c in fake.nodes}, **fake.info))
                elif self.path.startswith("/object_info/"):
                    from urllib.parse import unquote
                    ct = unquote(self.path[len("/object_info/"):])
                    self._send({ct: fake.info.get(ct, {"input": {}})}
                               if ct in fake.nodes or ct in fake.info else {})
                elif self.path.startswith("/view?"):
                    from urllib.parse import parse_qs, urlparse
                    name = parse_qs(urlparse(self.path).query)["filename"][0]
                    body = fake.files.get(name)
                    self.send_response(200 if body is not None else 404)
                    self.send_header("Content-Length", str(len(body or b"")))
                    self.end_headers()
                    self.wfile.write(body or b"")
                elif self.path == "/queue":
                    self._send({"queue_running": [[0, p] for p in fake.running],
                                "queue_pending": [[1, p] for p in fake.pending]})
                else:
                    self._send({})

            def do_DELETE(self):
                # ComfyUI's DELETE /userdata/<file>: 204, or 404 when it isn't there
                if self.path.startswith("/api/userdata/"):
                    from urllib.parse import unquote, urlparse
                    key = unquote(urlparse(self.path).path[len("/api/userdata/"):])
                    there = key in fake.userdata
                    fake.userdata.pop(key, None)
                    self.send_response(204 if there else 404)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_POST(self):
                raw = self.rfile.read(int(self.headers["Content-Length"]))
                if self.path.startswith("/api/userdata/"):
                    # ComfyUI's POST /userdata/<file>: the raw body is the file,
                    # ?overwrite=false makes an existing one a 409
                    from urllib.parse import parse_qs, unquote, urlparse
                    u = urlparse(self.path)
                    key = unquote(u.path[len("/api/userdata/"):])
                    q = parse_qs(u.query)
                    if q.get("overwrite", ["true"])[0] == "false" and key in fake.userdata:
                        body = b"File already exists"
                        self.send_response(409)
                        self.send_header("Content-Length", str(len(body)))
                        self.end_headers()
                        self.wfile.write(body)
                        return
                    fake.userdata[key] = json.loads(raw)
                    fake.userdata_raw[key] = raw
                    self._send(key)
                    return
                if self.path == "/upload/image":
                    # multipart: keep the fields and the file's bytes
                    import email.parser
                    import email.policy
                    msg = email.parser.BytesParser(policy=email.policy.default).parsebytes(
                        b"Content-Type: " + self.headers["Content-Type"].encode() + b"\r\n\r\n"
                        + raw)
                    form = {p.get_param("name", header="content-disposition"):
                            (p.get_filename(), p.get_payload(decode=True))
                            for p in msg.iter_parts()}
                    name = form["image"][0]
                    sub = form["subfolder"][1].decode()
                    fake.uploads[f"{sub}/{name}"] = form["image"][1]
                    self._send({"name": name, "subfolder": sub, "type": "input"})
                    return
                data = json.loads(raw)
                if self.path == "/prompt" and fake.mode == "reject":
                    self._send({"error": "invalid prompt",
                                "node_errors": {"11": {"errors": ["bad input"]}}})
                elif self.path == "/prompt":
                    self._send({"prompt_id": fake.run(data["prompt"])})
                else:
                    fake.posts.append((self.path, data))
                    self._send({})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def run(self, graph: dict) -> str:
        self.graphs.append(graph)
        pid = uuid.uuid4().hex
        if self.mode == "hold":
            self.pending.append(pid)
            return pid
        if self.mode == "error":
            self.history[pid] = {"status": {"status_str": "error", "completed": False,
                                            "messages": [["execution_error",
                                                          {"exception_message": "boom"}]]}}
            return pid
        if any(v["class_type"] in ("H3SaveRefAudio", "SaveAudio") for v in graph.values()):
            return self.run_audio(graph, pid)
        if any(v["class_type"] == "H3SaveUpscale" for v in graph.values()):
            return self.run_upscale(graph, pid)
        if not any(v["class_type"] == J.SAVER for v in graph.values()):
            return self.run_image(graph, pid)
        si = next(v["inputs"] for v in graph.values() if v["class_type"] == J.SAVER)
        root = si["project_root"]
        loader = next((v["inputs"] for v in graph.values() if v["class_type"] == J.LOADER),
                      None)
        if loader is not None:
            shot = T.read_json(os.path.join(root, loader["shotlist_file"]))["shots"][0]
        else:
            # a loader-less target (ltx2): the saver names the shot, the latent its length
            lat = next(v["inputs"] for v in graph.values()
                       if v["class_type"] == "EmptyLTXVLatentVideo")
            shot = {"id": si["shot_id"], "length": lat["length"]}
            if isinstance(lat["length"], list):
                # linked to LTXVDurationPredictor (`dur: model`): the model's choice
                shot["length"] = self.predicted_frames
        stem = f"{T.safe_id(shot['id'])}_t{si['take']:02d}"
        d = os.path.join(root, si["subfolder"], T.safe_id(shot["id"]))
        open(os.path.join(d, stem + ".mp4"), "wb").close()
        if self.mode == "node":
            T.update_sidecar(os.path.join(root, si["sidecar"]), status="ok",
                             finished=T.now(), frames=shot["length"], mp4=stem + ".mp4",
                             thumb=None, strip=None, save_notes="fake")
        self.history[pid] = {"status": {"status_str": "success", "completed": True},
                             "outputs": {}}
        return pid

    def run_upscale(self, graph: dict, pid: str) -> str:
        """An upscale (Phase 13): what H3SaveUpscale does, at the size the
        loader's resolution_override asks for."""
        si = next(v["inputs"] for v in graph.values() if v["class_type"] == "H3SaveUpscale")
        root = si["project_root"]
        px = next((v["inputs"] for v in graph.values()
                   if v["class_type"] in ("SeriesmithPixelUpscale", "ImageScale")), None)
        loader = next((v["inputs"] for v in graph.values() if v["class_type"] == J.LOADER), None)
        if px is not None:                       # the pixel method: its node says the size
            w, h = px["width"], px["height"]
        elif loader is not None:
            w, h = (int(x) for x in loader["resolution_override"].split("x"))
        else:                                    # a post that only blurs: as queued
            rec = T.read_json(os.path.join(root, si["sidecar"])) or {}
            w, h = rec.get("width"), rec.get("height")
        if si.get("width") and si.get("height"):        # a delivery size: the saver makes it
            w, h = si["width"], si["height"]
        with open(os.path.join(root, si["out_mp4"]), "wb") as fh:
            fh.write(b"upscaled")
        if self.mode == "node":
            # a post: the upscale it's made from stamped as it saves (stamp_source)
            stamp = (T.source_stamp(os.path.join(root, si["source_mp4"]))
                     if si.get("stamp_source") else {})
            T.update_sidecar(os.path.join(root, si["sidecar"]), status="ok",
                             finished=T.now(), width=w, height=h,
                             mp4=os.path.basename(si["out_mp4"]), audio="copied",
                             save_notes="fake", **stamp)
        self.history[pid] = {"status": {"status_str": "success", "completed": True},
                             "outputs": {}}
        return pid

    def run_image(self, graph: dict, pid: str) -> str:
        """A reference-image job: what H3SaveRefTake (or SaveImage) does."""
        lat = next(v["inputs"] for v in graph.values()
                   if v["class_type"] in ("EmptyLatentImage", "EmptySD3LatentImage",
                                      "EmptyFlux2LatentImage"))
        seed = next(v["inputs"].get("seed", v["inputs"].get("noise_seed", 0))
                    for v in graph.values() if v["class_type"].startswith("KSampler"))
        png = png_bytes(lat["width"], lat["height"],
                        (seed % 256, (seed >> 8) % 256, (seed >> 16) % 256))
        outputs = {}
        for nid, v in graph.items():
            if v["class_type"] == "H3SaveRefTake":
                sc = v["inputs"]["sidecar"]
                data = T.read_json(sc) or {}
                name = data.get("image") or os.path.basename(sc)[:-5] + ".png"
                with open(os.path.join(os.path.dirname(sc), name), "wb") as fh:
                    fh.write(png)
                T.update_sidecar(sc, status="ok", finished=T.now(), image=name,
                                 width=lat["width"], height=lat["height"], save_notes="fake")
            elif v["class_type"] == "SaveImage":
                name = f"{v['inputs']['filename_prefix'].replace('/', '_')}_{pid[:8]}.png"
                self.files[name] = png
                outputs[nid] = {"images": [{"filename": name, "subfolder": "",
                                            "type": "output"}]}
        self.history[pid] = {"status": {"status_str": "success", "completed": True},
                             "outputs": outputs}
        return pid

    def run_audio(self, graph: dict, pid: str) -> str:
        """A voice-reference job: what H3SaveRefAudio (or SaveAudio) does."""
        lat = next((v["inputs"] for v in graph.values()
                    if v["class_type"] == "LTXVEmptyLatentAudio"), None)
        seconds = ((lat["frames_number"] / float(lat["frame_rate"] or 24))
                   if lat else 1.0)
        wav = wav_bytes(seconds)
        outputs = {}
        for nid, v in graph.items():
            if v["class_type"] == "H3SaveRefAudio":
                sc = v["inputs"]["sidecar"]
                data = T.read_json(sc) or {}
                name = data.get("image") or os.path.basename(sc)[:-5] + ".wav"
                with open(os.path.join(os.path.dirname(sc), name), "wb") as fh:
                    fh.write(wav)
                T.update_sidecar(sc, status="ok", finished=T.now(), image=name,
                                 duration=round(seconds, 3), sample_rate=48000,
                                 channels=1, save_notes="fake")
            elif v["class_type"] == "SaveAudio":
                # ComfyUI's own SaveAudio writes flac, not wav
                name = f"{v['inputs']['filename_prefix'].replace('/', '_')}_{pid[:8]}.flac"
                self.files[name] = wav
                outputs[nid] = {"audio": [{"filename": name, "subfolder": "",
                                           "type": "output"}]}
        self.history[pid] = {"status": {"status_str": "success", "completed": True},
                             "outputs": outputs}
        return pid

    @property
    def runner(self):
        """seriesmith's queue with a local backend playing this fake's graphs
        (play_runner), made on first use."""
        if getattr(self, "_runner", None) is None:
            self._runner = play_runner(self)
        return self._runner

    def close(self):
        for b in self.backends.values():
            b.release()
        T.MANAGED = None
        self.server.shutdown()


# ---------------------------------------------------------------------------
# a backend that plays portable graphs, as FakeComfy plays h3pipe's
# ---------------------------------------------------------------------------

class PlayRun(FakeRun):
    """A FakeRun whose end follows its FakeComfy's `mode` when it was
    submitted: "error" fails (boom), "hold" waits until cancelled (or the
    backend's release())."""

    def __init__(self, backend, job, mode):
        super().__init__(backend, job)
        self.mode = mode
        self._go = threading.Event()

    def watch(self, on_progress=None, on_status=None) -> str:
        if self.status in ("succeeded", "failed", "canceled"):
            return self.status
        self.status = "running"
        if on_status:
            on_status("running")
        if self.mode == "hold":
            self._fb.held.append(self)
            self._go.wait()
            if self.status == "canceled":
                return self.status
        if on_progress:
            on_progress(Progress(1.0))
        if self.mode == "error":
            self.status, self.error = "failed", "boom"
        else:
            self.status = "succeeded"
        return self.status

    def cancel(self) -> None:
        self.status = "canceled"
        self._go.set()


class PlayBackend(FakeBackend):
    """What a backend gives back for each portable graph seriesmith sends, as
    FakeComfy does for h3pipe's: a shot (SeriesmithSaveTake: an mp4, a record
    at the shot's length), an upscale or post (SeriesmithSaveUpscale: the mp4
    at the size its graph asks for), a reference picture (SaveImage: a flat
    PNG of its latent's size, coloured by its seed), a voice (SaveAudio: a wav
    of the asked length, named .flac as ComfyUI's SaveAudio names it), a tour
    (SaveVideo). Every graph lands in the FakeComfy's `graphs`; its `mode`
    ("reject": refused at submit, "error", "hold") is honoured."""

    def __init__(self, fake, name: str = "local", kind: str = "local"):
        super().__init__(name, kind, outputs=self.play)
        self.fake = fake
        self.held: list[PlayRun] = []

    def submit(self, graph: dict):
        if self.fake.mode == "reject":
            from seriesmith.backends import BackendError
            raise BackendError("invalid prompt: node 11: bad input")
        g = self._upload(graph)
        self.submitted.append(g)
        self.fake.graphs.append(g)
        return PlayRun(self, g, self.fake.mode)

    def release(self) -> None:
        """Let every held run finish."""
        for r in self.held:
            r._go.set()
        self.held = []

    def play(self, g: dict) -> dict:
        kinds = {v["class_type"]: k for k, v in g.items()}
        if J.PORTABLE_SAVER in kinds:
            return self.play_shot(g, kinds[J.PORTABLE_SAVER])
        if "SeriesmithSaveUpscale" in kinds:
            return self.play_upscale(g, kinds["SeriesmithSaveUpscale"])
        if "SaveAudio" in kinds:
            return self.play_audio(g, kinds["SaveAudio"])
        if "SaveVideo" in kinds:
            return {kinds["SaveVideo"]: [("tour_00001_.mp4", "video", b"mp4")]}
        if "SaveImage" in kinds:
            return self.play_image(g, kinds["SaveImage"])
        return {}

    def play_shot(self, g: dict, saver: str) -> dict:
        si = g[saver]["inputs"]
        shot = None
        for v in g.values():
            if v["class_type"] == J.PORTABLE_LOADER:
                shot = json.loads(v["inputs"]["shotlist"])["shots"][0]
        if shot is None:
            # a loader-less target (ltx2): the saver names the shot, the latent its length
            lat = next((v["inputs"] for v in g.values()
                        if v["class_type"] == "EmptyLTXVLatentVideo"), {})
            length = lat.get("length", 73)
            if isinstance(length, list):
                length = self.fake.predicted_frames      # `dur: model`: the model's choice
            shot = {"id": si.get("shot_id") if isinstance(si.get("shot_id"), str)
                    else si["run"].split("_")[-3], "length": length}
        take = si["take"]
        stem = f"{T.safe_id(shot['id'])}_t{take:02d}"
        items = [(f"{stem}.mp4", "video", b"")]
        latent = False          # as FakeComfy: no latent file (tests write one when they need it)
        if si.get("save_frames"):
            items += [(f"{stem}_{i:06d}.png", "file", b"png") for i in range(2)]
        items.append((stem + SN.RECORD_SUFFIX, "file", json.dumps({
            "shot": shot["id"], "take": take, "status": "ok", "finished": T.now(),
            "frames": shot.get("length"), "mp4": f"{stem}.mp4", "thumb": None, "strip": None,
            **({"latent": f"{stem}.latent.safetensors"} if latent else {}),
            "save_notes": "fake"}).encode()))
        return {saver: items}

    def play_upscale(self, g: dict, saver: str) -> dict:
        si = g[saver]["inputs"]
        px = next((v["inputs"] for v in g.values()
                   if v["class_type"] in ("SeriesmithPixelUpscale", "ImageScale")), None)
        loader = next((v["inputs"] for v in g.values() if v["class_type"] == J.PORTABLE_LOADER),
                      None)
        w = h = None
        if px is not None:                       # the pixel method: its node says the size
            w, h = px["width"], px["height"]
        elif loader is not None and loader.get("resolution_override"):
            w, h = (int(x) for x in loader["resolution_override"].split("x"))
        if si.get("width") and si.get("height"):  # a delivery size: the saver makes it
            w, h = si["width"], si["height"]
        name = si["name"]
        items = [(f"{name}.mp4", "video", b"upscaled")]
        if si.get("last_frame"):
            items.append((f"{name}_last.png", "image", b"last"))
        if "latent" in si:
            items.append((f"{name}.latent.safetensors", "latent", b"uplatent"))
        rec = {"status": "ok", "finished": T.now(), "audio": "copied", "save_notes": "fake"}
        if w and h:
            rec.update(width=w, height=h)
        if "chain_hold" in si:
            rec["chain_hold"] = {"held": True}
        items.append((name + SN.RECORD_SUFFIX, "file", json.dumps(rec).encode()))
        return {saver: items}

    def play_image(self, g: dict, saver: str) -> dict:
        lat = next((v["inputs"] for v in g.values()
                    if v["class_type"] in ("EmptyLatentImage", "EmptySD3LatentImage",
                                           "EmptyFlux2LatentImage")), {"width": 64, "height": 64})
        seed = next((v["inputs"].get("seed", v["inputs"].get("noise_seed", 0))
                     for v in g.values() if v["class_type"].startswith("KSampler")), 0)
        if not isinstance(seed, int):
            seed = 0
        png = png_bytes(lat["width"], lat["height"],
                        (seed % 256, (seed >> 8) % 256, (seed >> 16) % 256))
        return {saver: [("ComfyUI_00001_.png", "image", png)]}

    def play_audio(self, g: dict, saver: str) -> dict:
        lat = next((v["inputs"] for v in g.values()
                    if v["class_type"] == "LTXVEmptyLatentAudio"), None)
        seconds = (lat["frames_number"] / float(lat["frame_rate"] or 24)) if lat else 1.0
        return {saver: [("ComfyUI_00001_.flac", "audio", wav_bytes(seconds))]}


def play_runner(fake, emit=None, name: str = "local"):
    """A Runner whose `name` backend plays portable graphs for `fake`
    (FakeComfy): what the editor's and the command line's queue use in tests."""
    from seriesmith.queue import Queue
    from seriesmith.runner import Runner
    pb = PlayBackend(fake, name, "local" if name == "local" else J.backend_kind(name))
    fake.backends[name] = pb
    return Runner(Queue(emit), {name: pb}, emit=emit)


def settle(runner, timeout: float = 20.0) -> None:
    """Wait until every job of `runner`'s queue has ended, except those its
    held runs keep (FakeComfy mode "hold")."""
    import time as _t
    from seriesmith.queue import DONE
    end = _t.time() + timeout
    while _t.time() < end:
        busy = [j for j in runner.queue.jobs.values() if j.status not in DONE]
        if not busy:
            return
        backends = list(runner.backends.values())
        holding = sum(len(getattr(b, "held", [])) for b in backends)
        running = sum(1 for j in busy if j.status == "running")
        if holding and holding >= running and all(
                getattr(b, "fake", None) is not None and b.fake.mode == "hold" for b in backends):
            return
        _t.sleep(0.02)
    raise AssertionError("the queue didn't settle: " + ", ".join(
        f"{j.title} {j.status}" for j in runner.queue.jobs.values() if j.status not in DONE))



def queue_generate(fake, *args, **kw):
    """refs.queue_generate on `fake`'s queue (FakeComfy.runner), waited for."""
    from seriesmith import refs as R
    out = R.queue_generate(*args, runner=fake.runner, **kw)
    settle(fake.runner)
    return out

# ---------------------------------------------------------------------------
# `seriesmith render` and a `continuous: first` chain
# ---------------------------------------------------------------------------

class CommandLineChainTest(unittest.TestCase):
    """`seriesmith render` plans the episode first, then its continuity: the
    shots that run are the batch, so a `continuous: first` shot after one
    rendering in this run opens on that new take (its first frame cut as its
    render starts), and one after a shot that doesn't run opens on the take
    the cut uses. On the continuous fixture (sh010 H3 Ref2VA, sh020 and sh030
    H3 FL2VA, each continuing the one before), a fake backend whose takes are
    real mp4s of a colour of their own."""

    COLOURS = ("red", "lime", "blue", "yellow", "cyan", "magenta", "white", "orange")

    def setUp(self):
        from seriesmith import ff as FF
        if not (FF.have("ffmpeg") and FF.have("ffprobe")):
            self.skipTest("needs ffmpeg and ffprobe")
        import shutil
        from seriesmith import edit as E
        if HERE not in sys.path:
            sys.path.insert(0, HERE)
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.ep = os.path.join(self._tmp.name, "ct01")
        os.makedirs(self.ep)
        fx = os.path.join(HERE, "fixtures", "continuous")
        shutil.copy(os.path.join(fx, "series.json"), self.ep)
        shutil.copy(os.path.join(fx, "script.md"), os.path.join(self.ep, "ct01.md"))
        self.assertTrue(E.build_episode(self.ep)["ok"])
        stub_refs(self.ep)
        self.addCleanup(setattr, T, "MANAGED", None)
        self.addCleanup(setattr, T, "QUEUE", None)
        self.made = 0

    def render(self, *args, outputs=None):
        """`seriesmith render <ep> *args` on the fake backend: (exit code, what
        it printed, the backend)."""
        from fakes import render_fake, saver_outputs
        from seriesmith import ff as FF

        def coloured(g):
            colour = self.COLOURS[self.made % len(self.COLOURS)]
            self.made += 1
            with tempfile.TemporaryDirectory() as d:
                p = os.path.join(d, "t.mp4")
                subprocess.run([*FF.tool("ffmpeg"), "-y", "-v", "error", "-f", "lavfi", "-i",
                                f"color=c={colour}:size=64x48:rate=24", "-frames:v", "5",
                                "-c:v", "libx264", "-pix_fmt", "yuv420p", p],
                               check=True, capture_output=True)
                with open(p, "rb") as fh:
                    return saver_outputs(g, mp4=fh.read())
        return render_fake(self.ep, *args, backend=FakeBackend(
            "deployment", "deployment", outputs=outputs or coloured))

    def opens_on(self, shot: str) -> tuple[str, int]:
        """The take `shot`'s live first frame was cut from, checked against
        that take's last frame, pixel for pixel."""
        from seriesmith import ff as FF
        from seriesmith import refs as R
        src = R.keyframe_freshness(R.load_series(self.ep), shot, "first", "final")["cut_from"]
        live = os.path.join(self.ep, "refs", "shots", shot, "first.png")

        def rgb(path, last=False):
            r = subprocess.run([*FF.tool("ffmpeg"), "-v", "error", "-i", path, "-f", "rawvideo",
                                "-pix_fmt", "rgb24", "-"], check=True, capture_output=True)
            n = 64 * 48 * 3
            return r.stdout[-n:] if last else r.stdout[:n]
        t = T.get_take(self.ep, "final", src["shot"], src["take"])
        self.assertEqual(rgb(live), rgb(t.paths.mp4, last=True))
        return src["shot"], src["take"]

    CHAIN = ("--only", "sh010,sh020,sh030")

    def test_a_new_chain_and_a_redo_each_open_on_the_take_before(self):
        rc, out, _ = self.render(*self.CHAIN, "--list")
        self.assertEqual(rc, 0, out)
        self.assertIn("sh020: opens on sh010's new take in this run", out)
        self.assertIn("sh030: opens on sh020's new take in this run", out)
        self.assertNotIn("!!", out)
        # nothing rendered yet: the whole chain in one run, each after the one before
        rc, out, _ = self.render(*self.CHAIN)
        self.assertEqual(rc, 0, out)
        self.assertEqual((self.opens_on("sh020"), self.opens_on("sh030")),
                         (("sh010", 1), ("sh020", 1)))
        # --redo: each opens on the new take of the shot before, not its old one
        rc, out, _ = self.render(*self.CHAIN, "--redo", "--dry-run")
        self.assertIn("sh030: opens on sh020's new take in this run", out)
        self.assertNotIn("would cut", out)
        rc, out, _ = self.render(*self.CHAIN, "--redo")
        self.assertEqual(rc, 0, out)
        self.assertEqual((self.opens_on("sh020"), self.opens_on("sh030")),
                         (("sh010", 2), ("sh020", 2)))
        self.assertIn("first frame cut from sh010 final t02", out)
        sc = T.get_take(self.ep, "final", "sh030", 2).sidecar
        self.assertEqual(sc["continuity"], {"shot": "sh020", "take": 2, "pass": "final"})

    def test_without_redo_only_the_shot_with_no_take_renders(self):
        rc, out, _ = self.render(*self.CHAIN)
        self.assertEqual(rc, 0, out)
        T.update_sidecar(T.get_take(self.ep, "final", "sh020", 1).paths.sidecar, status="failed")
        rc, out, _ = self.render(*self.CHAIN, "--list")
        self.assertIn("1 to render, 2 done", out)
        self.assertNotIn("new take in this run", out)
        rc, out, fb = self.render(*self.CHAIN)
        self.assertEqual((rc, len(fb.submitted)), (0, 1), out)
        # sh020 opens on its finished neighbour; nothing else renders again
        self.assertEqual(self.opens_on("sh020"), ("sh010", 1))
        self.assertEqual([t.take for t in T.list_takes(self.ep, "final", "sh010")], [1])
        self.assertEqual([t.take for t in T.list_takes(self.ep, "final", "sh030")], [1])

    def test_only_and_a_picked_take_start_from_the_cut(self):
        from seriesmith import edit as E
        rc, out, _ = self.render(*self.CHAIN)
        self.assertEqual(rc, 0, out)
        rc, out, _ = self.render("--only", "sh020", "--redo")
        self.assertEqual(rc, 0, out)
        # --only sh030: it opens on sh020's take the cut uses (its latest, t02)
        rc, out, _ = self.render("--only", "sh030", "--redo")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.opens_on("sh030"), ("sh020", 2))
        # the cut picks sh020 t01: --only sh030 opens on that
        E.pick_take(self.ep, "final", "sh020", 1)
        rc, out, _ = self.render("--only", "sh030", "--redo")
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.opens_on("sh030"), ("sh020", 1))
        self.assertIn("sh030: opens on sh020 final t01, the take its cut entry is picked on", out)
        # ... and so in a run that renders sh020 again: the pick, said so
        rc, out, _ = self.render("--only", "sh020,sh030", "--redo", "--list")
        self.assertIn("sh030: opens on sh020 final t01, the take its cut entry is picked on "
                      "(not this run's new take)", out)
        self.assertNotIn("sh020's new take", out)

    def test_a_shot_after_one_that_failed_isnt_rendered(self):
        from fakes import saver_outputs
        rc, out, fb = self.render(*self.CHAIN,
                                  outputs=lambda g: saver_outputs(g, status="failed"))
        self.assertEqual(rc, 1, out)
        self.assertIn("ct01/sh020: not rendered: it continues sh010, which failed", out)
        self.assertIn("ct01/sh030: not rendered: it continues sh020, which failed", out)
        self.assertEqual(len(fb.submitted), 1)


class WorkflowLookupTest(unittest.TestCase):
    def test_order(self):
        comfy = FakeComfy()
        try:
            saved = J.load_graph(WORKFLOW)
            saved["2"]["inputs"]["lora_name"] = "from_comfy.safetensors"
            comfy.userdata["workflows/" + J.WORKFLOW_NAME] = saved   # an API graph is fine too
            g, where = J.resolve_workflow(None, J.WORKFLOW_NAME, comfy.url)
            self.assertEqual(g["2"]["inputs"]["lora_name"], "from_comfy.safetensors")
            self.assertIn("user workflows", where)
            # explicit beats ComfyUI
            g, where = J.resolve_workflow(WORKFLOW, J.WORKFLOW_NAME, comfy.url)
            self.assertEqual(where, WORKFLOW)
            # not saved in ComfyUI, or no ComfyUI at all: the repo copy
            comfy.userdata.clear()
            for url in (comfy.url, "http://127.0.0.1:0", None):
                g, where = J.resolve_workflow(None, J.WORKFLOW_NAME, url)
                self.assertEqual(os.path.normcase(where), os.path.normcase(WORKFLOW))
            self.assertEqual(J.resolve_workflow(None, "nope.json", None, required=False),
                             (None, ""))
            with self.assertRaises(FileNotFoundError):
                J.resolve_workflow(None, "nope.json", None)
        finally:
            comfy.close()

    def test_prefer_repo_beats_comfyui_path(self):
        with tempfile.TemporaryDirectory() as comfy_root:
            d = os.path.join(comfy_root, "user", "default", "workflows")
            os.makedirs(d)
            with open(os.path.join(d, J.WORKFLOW_NAME), "w", encoding="utf-8") as fh:
                fh.write(open(WORKFLOW, encoding="utf-8").read())
            old = os.environ.get("COMFYUI_PATH")
            os.environ["COMFYUI_PATH"] = comfy_root
            try:
                _, where = J.resolve_workflow(None, J.WORKFLOW_NAME)
                self.assertTrue(where.startswith(comfy_root), where)
                _, where = J.resolve_workflow(None, J.WORKFLOW_NAME, prefer_repo=True)
                self.assertFalse(where.startswith(comfy_root), where)
            finally:
                if old is None:
                    del os.environ["COMFYUI_PATH"]
                else:
                    os.environ["COMFYUI_PATH"] = old

if __name__ == "__main__":
    unittest.main()
