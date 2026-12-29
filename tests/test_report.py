"""Regression coverage for the local CSV report and batch CLI."""
import contextlib
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.report import report


BASE = Path(__file__).resolve().parents[1]


class ReportTests(unittest.TestCase):
    def test_report(self):
        demo = (BASE / "examples/demo.csv").read_text(encoding="utf-8")
        output = self.run_csv(demo, 20)
        self.assertIn("SIGNAL", output)
        self.assertIn("10.00%", output)

    def test_duplicates(self):
        with self.assertRaises(ValueError):
            self.run_csv("period,id,category,minutes\n" + "1,A,ok,0\n" * 2)

    def run_csv(self, lines, baseline=0):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            report(io.StringIO(lines), baseline)
        return stream.getvalue()

    def test_independent_cost(self):
        result = self.run_csv("period,id,category,minutes\n01,a,ok,0\n01,b,input,\n02,c,contract,9\n")
        self.assertIn("Defective / total: 2 / 3", result)
        self.assertIn("01 1/2 50.00%", result)
        self.assertIn("input 1 50.0%", result)
        self.assertNotIn("Rework minutes |", result)
        self.assertIn("missing 1 of 2", result)
        self.assertLess(result.index("period |"), result.index("Tasks |"))

    def test_unresolved(self):
        data = ("period,id,category,minutes,status\n"
                "01,a,ok,0,verified\n01,b,,,conflict\n02,c,,,pending\n"
                "03,d,delivery,0,verified\n03,e,,,unknown\n")
        result = self.run_csv(data, 2)
        self.assertIn("Coverage: verified 2 / 5 pending=1 unknown=1 conflict=1", result)
        self.assertIn("02 n/a", result)
        self.assertIn("Incomplete baseline", result)
        self.assertIn("Defective / total: 1 / 2", result)
        self.assertIn("delivery 0 n/a n/a", result)
        self.assertNotIn("SIGNAL", result)

    def test_no_decisions(self):
        result = self.run_csv("period,id,category,minutes,status\n01,a,,,unknown\n")
        self.assertIn("No verified observations", result)
        self.assertNotIn("Tasks |", result)

    def test_inconsistent(self):
        head = "period,id,category,minutes,status\n"
        for row in ["01,a,ok,0,pending", "01,a,,0,unknown", "01,a,miss,-1,verified",
                    "01,a,ok,,verified", "01,a,,,wrong", "01,a,miss,x,verified",
                    "01,a,,,pending\n02,a,miss,3,verified", "01,a,ok,1,verified"]:
            with self.subTest(row=row), self.assertRaises(ValueError):
                self.run_csv(head + row)

    def test_batch_continues(self):
        with tempfile.TemporaryDirectory() as directory:
            invalid = Path(directory) / "a.csv"
            valid = Path(directory) / "b.csv"
            invalid.write_text("broken\n", encoding="utf-8")
            valid.write_text("period,id,category,minutes\n01,A,ok,0\n", encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-B", BASE / "scripts/report.py", invalid, valid],
                text=True,
                capture_output=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("a.csv", result.stderr)
            self.assertIn("Defective / total: 0 / 1", result.stdout)

    def test_invalid_window_silent(self):
        for extension in ["", ",status"]:
            status = ",verified" if extension else ""
            csv_text = "period,id,category,minutes" + extension + "\n"
            csv_text += "01,a,ok,0" + status + "\n02,b,input,3" + status + "\n"
            if extension:
                csv_text += "01,c,,,pending\n"
            output = io.StringIO()
            with contextlib.redirect_stdout(output), self.assertRaises(ValueError):
                report(io.StringIO(csv_text), 2)
            self.assertEqual(output.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
