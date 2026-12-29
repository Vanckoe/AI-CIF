"""Check project isolation, resource boundaries and repeatable installs."""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import aicif


def files(root):
    return {
        item.relative_to(root): item.read_bytes()
        for item in root.rglob("*")
        if item.is_file()
    }


class PortabilityTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.workspace = Path(temp.name).resolve()
        self.project = self.workspace / "Example project"
        self.project.mkdir()

    def run_cli(self, project, action, *options, installer=None, error=None):
        script = installer or aicif.BASE / "aicif.py"
        result = subprocess.run(
            [sys.executable, "-B", script, action, project, *options],
            cwd=self.workspace, capture_output=True, text=True,
        )
        if error is None:
            self.assertEqual(result.returncode, 0, result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertIn(error, result.stderr)

    def test_two_independent_projects_and_reinstall(self):
        other = self.workspace / "Second"
        other.mkdir()
        originals = {}
        installed = {}
        for project, marker in [(self.project, "alpha-only"), (other, "beta-only")]:
            (project / ".aicif").mkdir()
            for path in ["AGENTS.md", "CLAUDE.md", ".aicif/local.md", ".aicif/results.csv"]:
                (project / path).write_text(f"{path} {marker}", encoding="utf-8")
            originals[project] = files(project)
            self.run_cli(project, "install", "--apply")
            self.run_cli(project, "check")
            snapshot = files(project)
            self.assertEqual({key: snapshot[key] for key in originals[project]}, originals[project])
            installed[project] = {k: v for k, v in snapshot.items() if k not in originals[project]}

        self.assertEqual(installed[self.project], installed[other])
        for content in installed[other].values():
            self.assertNotIn(str(self.workspace).encode(), content)
            self.assertNotIn(b"alpha-only", content)
            self.assertNotIn(b"beta-only", content)

        other_before = files(other)
        self.run_cli(self.project, "remove", "--apply")
        self.assertEqual(files(self.project), originals[self.project])
        self.run_cli(self.project, "install", "--apply")
        self.assertEqual(files(self.project), {**originals[self.project], **installed[self.project]})
        self.assertEqual(files(other), other_before)

    def test_allowlist_and_standalone_installation(self):
        source = self.workspace / "Portable kit"
        source.mkdir()
        for directory in ["skills", "references", "scripts"]:
            shutil.copytree(aicif.BASE / directory, source / directory)
        installer = source / "aicif.py"
        shutil.copyfile(aicif.BASE / "aicif.py", installer)
        for extra in ["references/local.md", "references/flows/incident.md",
                      "scripts/draft.py", "skills/aicif/notes.md"]:
            (source / extra).write_text("private-example", encoding="utf-8")
        self.run_cli(self.project, "install", "--apply", installer=installer)
        shutil.rmtree(source)
        self.assertEqual(
            set(files(self.project)),
            {Path(key) for key in aicif.payload(aicif.TARGETS)} | {Path(aicif.STATE)},
        )
        for path, content in files(self.project).items():
            self.assertNotIn(b"private-example", content)
            self.assertNotIn("aicif-development", str(path))
            self.assertNotIn("aicif_critic", str(path))
        self.check_links(self.project)
        self.run_cli(self.project, "check")

    def test_no_profile_links_before_or_after_install(self):
        other_profile = self.workspace / "other.md"
        other_profile.write_bytes(b"private")
        profile = self.project / ".aicif/local.md"
        profile.parent.mkdir()
        profile.symlink_to(other_profile)
        self.run_cli(self.project, "install", "--apply", error="Symbolic link")
        self.assertEqual(set(self.project.rglob("*")), {profile.parent, profile})
        profile.unlink()
        self.run_cli(self.project, "install", "--apply")
        profile.symlink_to(other_profile)
        self.run_cli(self.project, "check", error="Symbolic link")
        self.run_cli(self.project, "remove", "--apply")
        self.assertTrue(profile.is_symlink())
        profile.unlink()
        os.link(other_profile, profile)
        self.run_cli(self.project, "install", "--apply", error="hard link")
        self.assertEqual(other_profile.read_bytes(), b"private")

    def test_linked_shared_source_rejected(self):
        source = self.workspace / "kit"
        source.mkdir()
        (source / "references").symlink_to(aicif.BASE / "references", target_is_directory=True)
        with patch.object(aicif, "BASE", source):
            with self.assertRaisesRegex(ValueError, "Symbolic link"):
                aicif.payload(["codex"])

    def test_legacy_installation_keeps_its_own_files(self):
        state = self.project / aicif.STATE
        state.parent.mkdir()
        state.write_text(json.dumps({"version": 1, "agents": ["codex"], "auto": False, "headers": {}}))
        (state.parent / "local.md").write_bytes(b"local rules")
        original = files(self.project)
        for action in ["check", "install", "remove"]:
            self.run_cli(self.project, action, "--apply", error="original installer")
            self.assertEqual(files(self.project), original)

    def test_concurrent_edit_rolls_back_earlier_write(self):
        (self.project / "second.md").write_bytes(b"newer")
        changes = [("first.md", None, b"new"), ("second.md", b"old", b"change")]
        with self.assertRaisesRegex(ValueError, "Concurrent edit"):
            aicif.apply_changes(self.project, changes)
        self.assertEqual(files(self.project), {Path("second.md"): b"newer"})

    def check_links(self, root):
        for document in root.rglob("*.md"):
            links = re.findall(r"\]\(([^)]+)\)", document.read_text(encoding="utf-8"))
            for link in links:
                if link.startswith(("https://", "http://", "#")):
                    continue
                with self.subTest(document=document, link=link):
                    target = (document.parent / link.split("#", 1)[0]).resolve()
                    self.assertTrue(target.is_relative_to(root))
                    self.assertTrue(target.is_dir() if link.endswith("/") else target.is_file(), target)

    def test_documentation_links(self):
        self.check_links(aicif.BASE)


if __name__ == "__main__":
    unittest.main()
