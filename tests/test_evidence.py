"""Regression tests for the documented packet, model projections and CLI."""
from copy import deepcopy
from itertools import product
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

from scripts.check_evidence import check

BASE = Path(__file__).resolve().parents[1]
LEVELS = ("requirements", "model", "mutations", "replay", "review")


def example():
    docs = (BASE / "references/templates/evidence.md").read_text(encoding="utf-8")
    return [json.loads(s) for s in re.findall(r"~~~json\n(.*?)\n~~~", docs, re.S)]


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.plan, self.packet = example()

    def test_contract(self):
        self.assertEqual(check(self.plan, self.packet, "R7"), [])
        self.assertTrue(check(self.plan, self.packet, "R8"))
        for key in self.plan:
            incomplete = dict(self.plan)
            del incomplete[key]
            self.assertTrue(check(incomplete, self.packet, "R7"), key)
        for key in LEVELS:
            incomplete = dict(self.packet)
            del incomplete[key]
            self.assertTrue(check(self.plan, incomplete, "R7"), key)

    def test_all_level_states(self):
        # Every level independently valid, stale, failed or missing a reference.
        for states in product(("valid", "stale", "failed", "missing"), repeat=5):
            packet = deepcopy(self.packet)
            for level, state in zip(LEVELS, states):
                if state == "stale":
                    packet[level]["revision"] = "R6"
                if state == "failed":
                    packet[level]["passed"] = False
                if state == "missing":
                    del packet[level]["ref"]
            expected = [k for k, v in zip(LEVELS, states) if v != "valid"]
            self.assertEqual(check(self.plan, packet, "R7"), expected)

    def test_one_difference(self):
        for level, key, value in [
            ("requirements", "negative", "permit"),
            ("requirements", "contract", "old"),
            ("model", "actions", []),
            ("model", "skipped", ["submit"]),
            ("model", "warnings", ["timeout"]),
            ("model", "complete", 1),
            ("model", "bounds", "narrower"),
            ("model", "properties", ["onlyAuthorized"]),
            ("model", "witnessed", ["onlyAuthorized"]),
            ("mutations", "control", False),
            ("mutations", "killed", ["ignorePermit"]),
            ("mutations", "survived", ["neverSubmit"]),
            ("review", "reviewer", "DEVELOPER"),
            ("review", "independent", False),
            ("review", "holdout", False),
            ("review", "agreements_checked", False),
            ("review", "critical", ["open"]),
        ]:
            with self.subTest(level=level, key=key):
                packet = deepcopy(self.packet)
                packet[level][key] = value
                self.assertEqual(check(self.plan, packet, "R7"), [level])

    def test_unexpected_fields(self):
        for level in LEVELS:
            packet = deepcopy(self.packet)
            packet[level]["timed_out"] = True
            self.assertEqual(check(self.plan, packet, "R7"), [level])
        self.plan["more_actions"] = ["import"]
        self.assertEqual(check(self.plan, self.packet, "R7"), ["plan"])

    def test_duplicate_effect(self):
        self.packet["replay"]["actual"]["allow"]["effects"].append("send")
        self.assertEqual(check(self.plan, self.packet, "R7"), ["replay"])

    def test_zero_with_skipped_action(self):
        self.plan["actions"].append("import")
        self.assertEqual(check(self.plan, self.packet, "R7"), ["model"])
        self.packet["model"]["actions"].append("import")
        self.assertEqual(check(self.plan, self.packet, "R7"), [])

    def test_installed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            subprocess.run(
                [sys.executable, "-B", BASE / "aicif.py", "install", root, "--apply"],
                check=True,
                capture_output=True,
            )
            kit = root / ".aicif"
            for relative in ["verification.md", "templates/evidence.md"]:
                source = BASE / "references" / relative
                self.assertEqual((kit / relative).read_bytes(), source.read_bytes())
            checker = kit / "check_evidence.py"
            self.assertEqual(checker.read_bytes(), (BASE / "scripts/check_evidence.py").read_bytes())

            plan = root / "plan.json"
            packet = root / "packet.json"
            plan.write_text(json.dumps(self.plan), encoding="utf-8")
            packet.write_text(json.dumps(self.packet), encoding="utf-8")

            def status(revision):
                command = [sys.executable, "-B", checker, plan, packet, "--revision", revision]
                return subprocess.run(command, capture_output=True).returncode

            self.assertEqual(status("R7"), 0)
            self.assertEqual(status("R8"), 1)
            packet.write_text('{"review":false,"review":true}', encoding="utf-8")
            self.assertEqual(status("R7"), 2)
            packet.write_text('{"review": null}', encoding="utf-8")
            self.assertEqual(status("R7"), 1)


if __name__ == "__main__":
    unittest.main()
