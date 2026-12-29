"""
The script-writing skill's bundled checker runs on its own.

The skill carries a copy of the build inside one file (scripts/check.py: the build's
files as text, written to a temporary folder when it runs) so an assistant can validate
a script where seriesmith isn't installed (Claude's sandbox). These build that bundle
into a temporary folder and run it there with no site-packages: a check that reaches for
a module the file doesn't carry fails here, not in a user's chat.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import make_prompts as P  # noqa: E402

DEMO = os.path.join(ROOT, "examples", "demo")


class SkillBundleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="sm-skill-")
        P.bundle(P.body(), out=cls.tmp)
        cls.check = os.path.join(cls.tmp, P.NAME, "scripts", "check.py")
        # the build is written under the temporary folder: this run's own, so nothing is left behind
        cls.env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
        cls.env["TMP"] = cls.env["TEMP"] = cls.env["TMPDIR"] = os.path.join(cls.tmp, "t")
        os.makedirs(cls.env["TMP"])
        cls.pkg_parent = subprocess.run([sys.executable, "-I", "-S", cls.check, "--where"], capture_output=True,
                                        text=True, env=cls.env, cwd=cls.tmp, timeout=120).stdout.strip()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_check(self, series: str, script: str) -> subprocess.CompletedProcess:
        # -I -S: no site-packages, so not this venv's seriesmith either (as in an assistant's sandbox)
        return subprocess.run([sys.executable, "-I", "-S", self.check, series, script, "--check"],
                              capture_output=True, text=True, encoding="utf-8", env=self.env,
                              cwd=self.tmp, timeout=120)

    def test_claude_ai_takes_its_front_matter(self):
        # claude.ai refuses a SKILL.md whose description is over 1024 characters
        with open(os.path.join(self.tmp, P.NAME, "SKILL.md"), encoding="utf-8") as fh:
            head = fh.read().split("---")[1]
        desc = next(ln for ln in head.splitlines() if ln.startswith("description: "))
        self.assertLessEqual(len(desc[len("description: "):]), 1024)
        self.assertIn(f"name: {P.NAME}", head)

    def test_the_bundle_carries_what_a_check_imports(self):
        self.assertTrue(os.path.isdir(self.pkg_parent), self.pkg_parent)
        pkg = os.path.join(self.pkg_parent, "seriesmith")
        for f in P.BUNDLE_FILES:
            self.assertTrue(os.path.isfile(os.path.join(pkg, f)), f)
        self.assertFalse(os.path.exists(os.path.join(pkg, "upscale.py")))
        # a model's folder goes without its docstring-only __init__.py (a namespace package)
        self.assertFalse(os.path.exists(os.path.join(pkg, "targets", "video", "minimax_h3_ref2va", "__init__.py")))
        self.assertTrue(os.path.isfile(os.path.join(pkg, "targets", "video", "__init__.py")))

    def test_it_carries_the_build_as_it_is(self):
        """What check.py writes out is the repo's own files (line ends as git has them): the
        check is the build, not a copy kept by hand."""
        for name, data in P.carried():
            with open(os.path.join(self.pkg_parent, *name.split("/")), "rb") as fh:
                self.assertEqual(fh.read(), data, name)

    def test_claude_ai_takes_its_file_count(self):
        """claude.ai refuses a skill of over 200 files, and an archive inside one: the build
        is inside check.py as text, so the skill is a handful of files and none is a zip, by
        name or by what it holds."""
        with zipfile.ZipFile(os.path.join(self.tmp, f"{P.NAME}.zip")) as zf:
            names = zf.namelist()
            heads = {n: zf.read(n)[:4] for n in names}
        self.assertLessEqual(len(names), 12)
        self.assertEqual([n for n in names if n.startswith(f"{P.NAME}/scripts/")], [f"{P.NAME}/scripts/check.py"])
        self.assertFalse(any(n.endswith(".zip") for n in names))
        self.assertFalse([n for n, h in heads.items() if h[:2] in (b"PK", b"\x1f\x8b")])

    def test_every_model_compiles_from_the_bundle(self):
        """Each shipped model's code imports from the bundle, with no __init__.py beside it."""
        code = ("import sys; sys.path.insert(0, sys.argv[1]); from seriesmith import targets as T\n"
                "bad = []\n"
                "for kind in T.KINDS:\n"
                "    for t in T.list_targets(kind):\n"
                "        if t.custom or t.spec.get('code', '').startswith('builtin:'): continue\n"
                "        try: t.module\n"
                "        except Exception as e: bad.append(f'{kind}/{t.id}: {e}')\n"
                "print('\\n'.join(bad)); sys.exit(1 if bad else 0)\n")
        r = subprocess.run([sys.executable, "-I", "-S", "-c", code, self.pkg_parent],
                           capture_output=True, text=True, encoding="utf-8", env=self.env, cwd=self.tmp, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def write_demo(self, **changes) -> tuple[str, str]:
        """The demo's series config with `changes` over its top-level blocks, and its script."""
        with open(os.path.join(DEMO, "series.json"), encoding="utf-8") as f:
            cfg = json.load(f)
        for k, v in changes.items():
            if k == "target":
                cfg["series"]["target"] = v
            else:
                cfg[k] = v
        series = os.path.join(self.tmp, "series.json")
        with open(series, "w", encoding="utf-8") as f:
            json.dump(cfg, f)
        script = os.path.join(self.tmp, "ep01.md")
        shutil.copy(os.path.join(DEMO, "ep01.md"), script)
        return series, script

    def test_the_demo_checks_with_its_recipe(self):
        """The demo's series config (as the skill wrote it) has an upscale recipe: checked
        here as `seriesmith check` checks it (its checks are core's), and it's clean."""
        r = self.run_check(os.path.join(DEMO, "series.json"), os.path.join(DEMO, "ep01.md"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("27 shots", r.stdout)
        self.assertNotIn("isn't checked", r.stdout)
        self.assertNotIn("upscale.master", r.stdout)
        self.assertNotIn("Traceback", r.stderr)

    def test_a_wrong_recipe_is_caught_by_the_bundle(self):
        series, script = self.write_demo(
            upscale={"master": {"deliver": "5k", "targets": {"*": {"method": "seedvr2"}}}},
            post={"master": {"enhance": "production", "motion_blur": 3}})
        r = self.run_check(series, script)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("upscale.master: deliver '5k'", r.stdout)
        self.assertIn("post.master: motion_blur 3", r.stdout)

    def test_a_good_post_recipe_checks_clean(self):
        series, script = self.write_demo(post={"master": {"enhance": "production", "motion_blur": 0.3}})
        r = self.run_check(series, script)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("post.master", r.stdout)

    def test_a_model_with_a_prompt_profile_checks(self):
        """LTX, Wan and the hosted models compile through presets/prompt.json: the bundle
        carries it, so their scripts check rather than stop on a missing file."""
        for target in ("ltx2", "seedance_2_5"):
            series, script = self.write_demo(target=target)
            r = self.run_check(series, script)
            self.assertEqual(r.returncode, 0, target + r.stdout + r.stderr)
            self.assertIn("27 shots", r.stdout, target)
            self.assertNotIn("No such file", r.stdout + r.stderr, target)

    def test_the_starter_checks(self):
        starter = os.path.join(ROOT, "examples", "starter")
        r = self.run_check(os.path.join(starter, "series.json"), os.path.join(starter, "ep01.md"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("isn't checked by this copy", r.stdout)


if __name__ == "__main__":
    unittest.main()
