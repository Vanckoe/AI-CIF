"""Exercise preview, install, verification and removal in temporary projects."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


BASE = Path(__file__).resolve().parents[1]
FLOWS = ("map", "work", "review", "improve", "release")


class InstallerTests(unittest.TestCase):
    def setUp(self):
        project = tempfile.TemporaryDirectory()
        self.addCleanup(project.cleanup)
        self.root = Path(project.name)

    def cli(self, action, *args, fail=False):
        result = subprocess.run(
            [sys.executable, "-B", BASE / "aicif.py", action, self.root, *args],
            capture_output=True,
            text=True,
        )
        if fail:
            self.assertNotEqual(result.returncode, 0, result.stdout)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)

    def files(self):
        return {
            path.relative_to(self.root).as_posix(): path.read_bytes()
            for path in self.root.rglob("*")
            if path.is_file()
        }

    def test_cycle(self):
        original = {"AGENTS.md": b"my\r\nrules", "CLAUDE.md": b"", "src.txt": b"abc"}
        for name, data in original.items():
            (self.root / name).write_bytes(data)

        self.cli("install", "--auto")
        self.assertEqual(self.files(), original)
        self.cli("install", "--auto", "--apply")
        installed = self.files()
        self.assertEqual(sum(name.endswith("/SKILL.md") for name in installed), 12)
        self.cli("check")
        self.cli("install", "--auto", "--apply")
        self.assertEqual(self.files(), installed)

        self.cli("remove")
        self.assertEqual(self.files(), installed)
        self.cli("remove", "--apply")
        self.assertEqual(self.files(), original)

    def test_removal_preserves_local_edits(self):
        self.cli("install", "--auto", "--apply")
        with (self.root / "AGENTS.md").open("ab") as file:
            file.write(b"extra")
        (self.root / ".aicif/local.md").write_bytes(b"keep")
        self.cli("remove", "--apply")
        self.assertEqual(self.files(), {"AGENTS.md": b"extra", ".aicif/local.md": b"keep"})

    def test_collision_stops_before_writing(self):
        skill = self.root / ".claude/skills/aicif-work/SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_bytes(b"mine")
        original = self.files()
        self.cli("install", "--apply", fail=True)
        self.assertEqual(self.files(), original)

    def test_modified_managed_file_blocks_removal(self):
        self.cli("install", "--apply")
        (self.root / ".aicif/core.md").write_bytes(b"mine")
        original = self.files()
        self.cli("remove", "--apply", fail=True)
        self.assertEqual(self.files(), original)

    def test_single_client_modes(self):
        for client, excluded in [("claude", ".agents/"), ("codex", ".claude/")]:
            with self.subTest(client=client):
                self.cli("install", "--agent", client, "--apply")
                files = self.files()
                self.assertFalse(any(name.startswith(excluded) for name in files))
                self.assertNotIn("AGENTS.md", files)
                self.assertNotIn("CLAUDE.md", files)
                self.cli("check")
                self.cli("remove", "--apply")
                self.assertEqual(self.files(), {})

    def test_adapters(self):
        self.cli("install", "--apply")
        for name in ["aicif", *(f"aicif-{flow}" for flow in FLOWS)]:
            with self.subTest(name=name):
                claude = self.root / ".claude/skills" / name / "SKILL.md"
                codex = self.root / ".agents/skills" / name / "SKILL.md"
                self.assertEqual(claude.read_bytes(), codex.read_bytes())
                _, header, body = claude.read_text(encoding="utf-8").split("---\n", 2)
                self.assertIn(f"name: {name}\n", header)
                self.assertIn("description: ", header)
                flows = FLOWS if name == "aicif" else [name.removeprefix("aicif-")]
                paths = ["core.md"] + [f"flows/{flow}.md" for flow in flows]
                for relative in paths:
                    link = f"../../../.aicif/{relative}"
                    self.assertIn(f"]({link})", body)
                    self.assertTrue((claude.parent / link).is_file())

    def test_link(self):
        (self.root / ".claude").symlink_to(self.root, target_is_directory=True)
        self.cli("install", "--apply", fail=True)
        self.assertEqual(self.files(), {})

    def test_override(self):
        (self.root / "AGENTS.override.md").touch()
        self.cli("install", "--auto", "--apply", fail=True)

    def test_installed_protocol(self):
        self.cli("install", "--apply")
        kit = self.root / ".aicif"
        for name in ["core.md", "flows/improve.md", "continuous-improvement.md", "templates/experiment.md"]:
            with self.subTest(name=name):
                self.assertIn("1 000", (kit / name).read_text(encoding="utf-8"))
        self.assertEqual((kit / "report.py").read_bytes(), (BASE / "scripts/report.py").read_bytes())
        self.cli("check")
        self.cli("remove", "--apply")
        self.assertEqual(self.files(), {})


if __name__ == "__main__":
    unittest.main()
