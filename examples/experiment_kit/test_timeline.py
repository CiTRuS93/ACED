"""Run beside check_timeline.py in the repository or extracted experiment kit."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

EXAMPLES = Path(__file__).resolve().parent
SAMPLE = json.loads((EXAMPLES / "timeline.json").read_text(encoding="utf-8"))


class TimelineTest(unittest.TestCase):
    def run_cli(self, raw, expected_code):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "input.json"
            path.write_text(raw, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-I", str(EXAMPLES / "check_timeline.py"), str(path)],
                capture_output=True,
                text=True,
                timeout=10,
            )
            self.assertEqual(result.returncode, expected_code, result.stderr)
            if expected_code:
                self.assertNotIn("timeline is consistent", result.stdout)
                self.assertNotIn("Traceback", result.stderr)
            return result

    def test_sample_and_utc_offset(self):
        result = self.run_cli(json.dumps(SAMPLE), 0)
        self.assertIn("canary_zero to main_start: 61.903594 s", result.stdout)
        self.assertIn("outcome_cutoff to readout: 13.362668 s", result.stdout)
        self.run_cli(json.dumps(SAMPLE).replace("Z", "+00:00"), 0)

    def test_inconsistent_record(self):
        for field, value, reason in (
            ("main_id", SAMPLE["canary_id"], "must differ"),
            ("canary_seconds", 1799, "canary_deadline"),
            ("main_seconds", 259201, "main_deadline"),
            ("canary_zero", SAMPLE["canary_start"], "canary_zero"),
            ("canary_zero", SAMPLE["main_start"], "main_start"),
            ("main_zero", SAMPLE["main_start"], "main_zero"),
            ("main_zero", SAMPLE["disposition"], "readout"),
            ("maturity_seconds", 1801, "outcome_cutoff"),
            ("readout", SAMPLE["main_zero"], "outcome_cutoff"),
            ("disposition", SAMPLE["outcome_cutoff"], "disposition"),
        ):
            with self.subTest(field=field, value=value):
                result = self.run_cli(json.dumps({**SAMPLE, field: value}), 1)
                self.assertIn(reason, result.stderr)

    def test_bad_input(self):
        for raw in (
            "[]",
            "{}",
            '{"x": 1, "x": 2}',
            json.dumps({**SAMPLE, "main_id": " "}),
            json.dumps({**SAMPLE, "main_seconds": True}),
            json.dumps({**SAMPLE, "main_start": "2026-10-24T05:27:41.057222"}),
            json.dumps({**SAMPLE, "readout": "2026-10-27T05:57:54.4198901Z"}),
        ):
            with self.subTest(raw=raw):
                self.run_cli(raw, 2)
