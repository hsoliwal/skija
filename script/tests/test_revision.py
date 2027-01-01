# SPDX-License-Identifier: Apache-2.0
"""Exercise current scripts on temporary Git histories. All packaging commands are intercepted."""
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock
import contextlib
import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest

SCRIPTS = Path(__file__).resolve().parents[1]


def load(name, root):
    spec = importlib.util.spec_from_file_location(name, root / "script" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Packaging(unittest.TestCase):
    def git(self, *args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
             "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false", *args],
            cwd=self.root, stderr=subprocess.PIPE, text=True).strip()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        self.root = Path(tmp.name)
        scripts = self.root / "script"
        scripts.mkdir()
        for name in ["revision", "deploy_shared", "deploy_platform", "common"]:
            shutil.copyfile(SCRIPTS / (name + ".py"), scripts / (name + ".py"))
        self.git("init", "-q")
        self.git("commit", "-q", "--allow-empty", "-m", "first")
        with mock.patch.object(sys, "argv", ["test"]):
            self.common = load("common", self.root)
        with mock.patch.dict(sys.modules, common=self.common):
            self.version = load("revision", self.root)
        self.common.deps = lambda: ["fixture.jar"]
        self.builds = []
        self.commands = []

    def package(self, kind, dry):
        name = "deploy_" + kind
        stub = types.SimpleNamespace(main=lambda: self.builds.append(kind))
        module = "build_shared" if kind == "shared" else "build"
        with mock.patch.dict(sys.modules, {module: stub, "common": self.common,
                                          "revision": self.version, "clean": types.SimpleNamespace()}):
            caller = load(name, self.root)
        artifact = "skija-" + ("shared" if kind == "shared" else self.common.classifier)
        location = self.root / kind
        folder = location / "deploy/META-INF/maven/org.jetbrains.skija" / artifact
        folder.mkdir(parents=True, exist_ok=True)
        (location / "target/classes/org/jetbrains/skija" / self.common.classifier.replace("-", "/")).mkdir(
            parents=True, exist_ok=True)
        files = [folder / "pom.xml", folder / "pom.properties"]
        for path in files:
            path.write_text("${version}")
        def observe(command):
            self.commands.append((command, [p.read_text() for p in files]))
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(subprocess, "check_call", side_effect=observe))
            stack.enter_context(mock.patch.object(sys, "argv", [name]+(["--dry-run"] if dry else [])))
            stack.enter_context(mock.patch.dict(os.environ, USER_NAME="fixture", SPACE_TOKEN="unused"))
            stack.enter_context(redirect_stdout(io.StringIO()))
            self.assertEqual(caller.main(), 0)
        self.assertEqual([p.read_text() for p in files], ["${version}"] * 2)

    def test_missing_tags_on_both_dry_paths(self):
        self.git("config", "core.abbrev", "5")
        expected = "0.0.0-local.g" + self.git("rev-parse", "HEAD")
        for kind in ("shared", "platform"):
            with self.subTest(kind=kind):
                self.package(kind, True)
        self.assertEqual(self.builds, ["shared", "platform"])
        self.assertEqual([c[0] for c, _ in self.commands], ["jar", "java", "jar", "jar"])
        for command, versions in self.commands:
            self.assertEqual(versions, [expected, expected])
            if command[0] == "jar":
                self.assertIn(expected, command[command.index("--file") + 1])

    def test_missing_tag_cannot_publish(self):
        for kind in ("shared", "platform"):
            with self.assertRaises(subprocess.CalledProcessError):
                self.package(kind, False)
        self.assertEqual(self.commands, [])

    def test_tag_and_first_parent_distance(self):
        self.git("tag", "4.12.0")
        self.assertEqual(self.version.revision(), "4.12.0")
        self.git("commit", "--allow-empty", "-m", "one")
        self.assertEqual(self.version.revision(), "4.12.1")
        self.git("commit", "--allow-empty", "-m", "two")
        for kind in ("shared", "platform"):
            self.package(kind, True)
        self.assertTrue(all(v == ["4.12.2"] * 2 for _,v in self.commands))

    def test_malformed_tag_is_not_a_release(self):
        self.git("tag", "4.12.0.8.0")
        with self.assertRaises(ValueError):
            self.version.revision()

    def test_deploy_arguments_intercepted(self):
        self.git("tag", "4.12.0")
        for kind in ("shared", "platform"):
            self.package(kind, False)
        invocations = [c for c,v in self.commands if "deploy:deploy-file" in c]
        self.assertEqual(len(invocations), 3)
        self.assertTrue(all("-Dspace.username=fixture" in c for c in invocations))


if __name__ == "__main__":
    unittest.main(verbosity=2)
