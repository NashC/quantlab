"""Offline readiness, including a partially restored journal and missing fund."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from fixtures.registry_archive import make_archive
from quantlab import readiness, study_registration
from quantlab.cli import main
from quantlab.dashboard.demo import demo_files
from quantlab.history import capture
from test_history_qualification import DAYS, END, paired


def partial_report(base):
    home = base / "private"
    directory = paired(base / "export", ("BIL", "SPY"), retrieved=None)
    key, _ = capture(home, "Marilux", [directory], END)
    with patch.object(study_registration, "LAST", DAYS[-1]):
        return readiness.assess(home, snapshot=key)


class ReadinessTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_partial_snapshot_requires_real_evidence(self):
        report = partial_report(self.base)
        treasury = report["treasury"]
        self.assertEqual(treasury["status"], "Blocked")
        self.assertEqual(treasury["funds"]["IEF"]["gaps"][0]["sessions"], 2)
        page = readiness.render(report)
        self.assertIn("Actual retrieval time unknown", page)
        self.assertIn("Missing independent dividends", page)
        self.assertIn("Missing price history", page)
        self.assertNotIn(str(self.base), page)
        self.assertNotIn("<script", page)
        self.assertEqual(report["trend"]["status"], "Unknown")

    def test_cli_uses_journal_without_leaking_notes_or_opening_pending_result(self):
        home = self.base / "home"
        run = make_archive(home, demo_files())
        with (patch.dict("os.environ", QL_HOME=str(home)), patch("sys.argv", ["quantlab", "readiness", "--json"]),
              redirect_stdout(io.StringIO()) as output, self.assertRaises(SystemExit) as code):
            main()
        self.assertEqual(code.exception.code, 2)
        self.assertEqual(json.loads(output.getvalue())["trend"]["status"], "Archived")
        self.assertNotIn("Private note", output.getvalue())
        decision = run / "03-decision.json"
        replay = home / "runs" / json.loads(decision.read_bytes())["replay_run_id"]
        replay.rename(self.base / "removed")
        decision.unlink()
        with patch.object(readiness, "archived", side_effect=AssertionError):
            self.assertEqual(readiness.assess(home)["trend"]["status"], "Pending replay")

    def test_requires_single_pinned_input(self):
        with self.assertRaisesRegex(ValueError, "one snapshot"):
            readiness.assess(self.base, snapshot="a", release="b")
        with self.assertRaisesRegex(ValueError, "events"):
            readiness.assess(self.base, registration="a")
