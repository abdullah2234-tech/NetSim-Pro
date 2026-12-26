"""Integration checks for the public command line and documented example."""

import json
import subprocess
import sys
import unittest
from pathlib import Path

from engine import SCENARIOS

ROOT = Path(__file__).resolve().parent


class CompareTests(unittest.TestCase):
    def cli(self, *args):
        return subprocess.run(
            [sys.executable, str(ROOT / "compare.py"), *args],
            capture_output=True,
            text=True,
            cwd=ROOT,
        )

    def test_readme_results(self):
        result = self.cli("--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = json.loads(result.stdout)
        self.assertEqual(
            [(r["protocol"], r["retries"], r["time_ms"], r["exact"]) for r in rows],
            [
                ("UDP", 0, 73, False),
                ("RDT 3.0", 1, 1085, True),
                ("Go-Back-N", 5, 365, True),
                ("Selective Repeat", 1, 285, True),
                ("TCP", 1, 885, True),
            ],
        )

    def test_presets(self):
        for name in SCENARIOS:
            with self.subTest(scenario=name):
                result = self.cli("--scenario", name)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(name, result.stdout)
                self.assertEqual(len(result.stdout.splitlines()), 7)

    def test_example(self):
        result = self.cli("--project", "examples/lost-packet.json", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = json.loads(result.stdout)
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[3]["bytes"], 15)
        self.assertTrue(rows[3]["exact"])
        self.assertNotIn("NetSim workshop", result.stdout)

    def test_bad_inputs(self):
        for args in [
            ("--project", "missing.json"),
            ("--scenario", "No such scenario"),
            ("--project", "engine.py"),
            ("--scenario", "Clean link", "--project", "foo"),
        ]:
            with self.subTest(args=args):
                result = self.cli(*args)
                self.assertEqual(result.returncode, 2)
                self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
