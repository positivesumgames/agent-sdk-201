"""A retry must be free, and a quiz must not open the next module."""
import io
import json
import tempfile
import unittest
from argparse import Namespace
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import lab
from _lab import checks, common, modules, quiz


class Guidance(unittest.TestCase):
    def test_prediction_retry(self):
        for cmd, expected in [("run", "run 1 --offline"), ("incident", "incident")]:
            with self.subTest(cmd=cmd), patch.object(lab, "prediction", return_value=""):
                with self.assertRaises(SystemExit) as error:
                    lab.require_prediction(1, Namespace(cmd=cmd, offline=True))
                self.assertTrue(str(error.exception).endswith(f"python lab.py {expected} --no-predict"))

    def test_missing_or_stale_run(self):
        for record in (None, {"code": "old"}):
            with self.subTest(record=record), patch.object(checks, "_record", return_value=record):
                report = checks.Report(1)
                checks._need_run(report, "part1", 1)
                self.assertIn("python lab.py run 1 --offline", report.items[0]["detail"])

    def test_failed_run_suggests_replay_before_check(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(common, "RUNS", Path(folder)):
            (common.RUNS / "part1.json").write_text(json.dumps({"verify": {"tests_pass": False}}))
            self.assertRegex(lab.next_step(1), r"run 1 --offline.*check 1")

    def test_manifest_recommends_offline(self):
        for part in (1, 2, 4, 5, 6):
            self.assertIn(f"python lab.py run {part} --offline", " ".join(modules.entry(part)["steps"]))

    def test_quiz_after_failed_check_does_not_advance(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(common, "STATE_DIR", Path(folder)), \
                patch.object(common, "PROGRESS", Path(folder) / "progress.json"), \
                patch.object(quiz, "finished", return_value=True), patch("sys.stdin.isatty", return_value=True), \
                redirect_stdout(io.StringIO()):
            common.mark(1, "check_fail")
            quiz.run(1, "quiz")
            parts = common.load_progress()["parts"]
            self.assertNotIn("completed", parts["1"])
            self.assertNotIn("2", parts)
