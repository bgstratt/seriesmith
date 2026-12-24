"""
seriesmith/core/paths: where an episode's files are, the same for everything.
The series config is the episode folder's, else its parent's (a series folder
every episode shares); align and the stage commands (`seriesmith build`)
didn't look in the parent.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
from seriesmith.core import paths as P  # noqa: E402

STARTER = os.path.join(ROOT, "examples", "starter")


class PathsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.show = os.path.join(self._tmp.name, "Show")
        self.ep = os.path.join(self.show, "ep01")
        os.makedirs(self.ep)

    def touch(self, *parts):
        p = os.path.join(*parts)
        open(p, "w").close()
        return p

    def test_the_episode_folder_then_its_parent(self):
        self.assertIsNone(P.series_config_path(self.ep))
        shared = self.touch(self.show, "series.json")
        self.assertEqual((P.series_home(self.ep), P.series_config_path(self.ep)),
                         (self.show, shared))
        own = self.touch(self.ep, "series.json")
        self.assertEqual(P.series_config_path(self.ep), own)

    def test_a_relative_episode_finds_its_parents_config(self):
        # `seriesmith build ep01` from the show, or `build .` from the episode: the
        # parent was dirname("ep01") == "", found and then read as nothing
        shared = self.touch(self.show, "series.json")
        self.touch(self.ep, "ep01.md")
        here = os.getcwd()
        self.addCleanup(os.chdir, here)
        os.chdir(self.show)
        for rel in ("ep01", os.path.join(".", "ep01")):
            self.assertTrue(os.path.samefile(P.series_config_path(rel), shared), rel)
            self.assertEqual(os.path.basename(P.episode_files(rel)[1]), "ep01.md")
        os.chdir(self.ep)
        self.assertTrue(os.path.samefile(P.series_config_path("."), shared))
        from seriesmith import commands as C
        os.chdir(self.show)
        eps = [p for p in C.episode_folders(".") if P.series_config_path(p)]
        self.assertEqual([os.path.basename(p) for p in eps], ["ep01"])   # build . --each

    def test_each_with_no_episodes_says_so(self):
        from seriesmith import commands as C
        import contextlib
        import io
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc = C.on_episodes("build", [self.show, "--each"])
        self.assertEqual(rc, 1)
        self.assertIn("no episode folders under", err.getvalue())

    def test_the_script(self):
        self.assertIsNone(P.episode_script(self.ep))
        self.touch(self.ep, "refs_todo.md")
        self.touch(self.ep, "notes.md")
        other = self.touch(self.ep, "pilot.md")
        self.assertEqual(P.episode_script(self.ep), other)          # the only real one
        self.touch(self.ep, "draft.md")
        self.assertIsNone(P.episode_script(self.ep))                 # two: can't tell
        named = self.touch(self.ep, "ep01.md")
        self.assertEqual(P.episode_script(self.ep), named)           # its own name wins

    def test_episode_files_say_what_is_missing(self):
        with self.assertRaises(ValueError) as cm:
            P.episode_files(self.ep)
        self.assertIn("no series.json", str(cm.exception))
        self.touch(self.show, "series.json")
        with self.assertRaises(ValueError) as cm:
            P.episode_files(self.ep)
        self.assertIn("no .md found", str(cm.exception))
        self.touch(self.ep, "ep01.md")
        self.assertEqual(P.episode_files(self.ep),
                         (os.path.join(self.show, "series.json"), os.path.join(self.ep, "ep01.md")))

    def test_safe_id(self):
        self.assertEqual(P.safe_id("sh 010/a:b"), "sh_010_a_b")
        self.assertEqual(P.safe_id("", "shot"), "shot")
        self.assertEqual(P.safe_id(""), "")

    def test_one_resolve_resolves_each_path_once(self):
        from unittest import mock
        calls = []
        real = os.path.realpath

        def counted(p, *a, **kw):
            calls.append(p)
            return real(p, *a, **kw)
        with tempfile.TemporaryDirectory() as d, mock.patch.object(os.path, "realpath", counted):
            f = os.path.join(d, "a.png")
            P.real(f), P.real(f)
            self.assertEqual(len(calls), 2)                      # outside it: every time
            calls.clear()
            with P.one_resolve():
                a = P.real(f)
                self.assertEqual(P.real(f), a)
                P.real(f, iter([d]))                             # a generator's roots are kept whole
                with P.one_resolve():                            # nested: the same memo
                    P.real(f)
            self.assertEqual(len(calls), 2)
            calls.clear()
            P.real(f)
            self.assertEqual(len(calls), 1)                      # forgotten after it


class SharedSeriesConfigCommandTest(unittest.TestCase):
    """`seriesmith build <episode>` and `--each` with the series config in the
    series folder, as the editor has always built them."""

    def test_build_and_each(self):
        with tempfile.TemporaryDirectory() as tmp:
            show = os.path.join(tmp, "Show")
            ep = os.path.join(show, "ep01")
            os.makedirs(ep)
            # the starter's config sits in its episode, its refs one up ("../refs/"); moved up
            # into the show it reads the same: a series config's paths are the episode's,
            # wherever the config is (docs/AUTHORING.md)
            shutil.copy(os.path.join(STARTER, "series.json"), show)
            shutil.copy(os.path.join(STARTER, "ep01.md"), ep)
            os.makedirs(os.path.join(show, "refs"))                  # not an episode
            env = dict(os.environ)
            r = subprocess.run([sys.executable, "-m", "seriesmith.commands", "build", ep],
                               capture_output=True, text=True, encoding="utf-8", env=env)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertTrue(os.path.isfile(os.path.join(ep, "shotlist", "shotlist.json")))
            r = subprocess.run([sys.executable, "-m", "seriesmith.commands", "check", show,
                                "--each"], capture_output=True, text=True, encoding="utf-8", env=env)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("=== check: " + ep, r.stdout)
            self.assertNotIn(os.path.join(show, "refs"), r.stdout)

    def test_a_path_outside_the_show_is_said_not_a_traceback(self):
        with tempfile.TemporaryDirectory() as tmp:
            show = os.path.join(tmp, "Show")
            ep = os.path.join(show, "ep01")
            os.makedirs(ep)
            with open(os.path.join(STARTER, "series.json"), encoding="utf-8") as f:
                config = f.read().replace('"../refs/', '"../../refs/')   # above the show
            with open(os.path.join(show, "series.json"), "w", encoding="utf-8") as f:
                f.write(config)
            shutil.copy(os.path.join(STARTER, "ep01.md"), ep)
            r = subprocess.run([sys.executable, "-m", "seriesmith.commands", "check", ep],
                               capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertIn("is outside the show", r.stderr)
            self.assertNotIn("Traceback", r.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
