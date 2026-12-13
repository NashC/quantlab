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

    def test_stale_snapshot_is_verified_and_blocked_without_shortening_the_window(self):
        home = self.base / "archive"
        exports = paired(self.base / "source", ("SPY", "IEF", "BIL"))
        key, snapshot = capture(home, "Marilux", [exports], END)
        report = readiness.assess(home, snapshot=key)
        self.assertEqual(report["treasury"]["checks"]["qualification"], "Blocked")
        self.assertIn("Capture ends 2007-05-31", readiness.render(report))
        self.assertIn(key, readiness.render(report))
        (home / "history" / "objects" / snapshot["normalized_sha256"]).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            readiness.assess(home, snapshot=key)

    def test_later_split_coverage_is_counted_separately_from_cash(self):
        from datetime import date
        from quantlab.codec import digest
        from test_history_qualification import independent
        home = self.base / "archive"
        exports = paired(self.base / "source", ("SPY", "IEF", "BIL"),
                         retrieved="2007-06-01T22:00:00Z", days=(*DAYS, "2007-06-01"))
        key, _ = capture(home, "Marilux", [exports], date(2007, 6, 1))
        events = independent(self.base / "events")
        with patch.object(study_registration, "LAST", DAYS[-1]):
            study = readiness.assess(home, snapshot=key, events=events)["treasury"]
        self.assertEqual(study["pins"]["evidence"], digest((events / "evidence.json").read_bytes()))
        self.assertEqual(study["funds"]["IEF"]["uncovered_sessions"], {"dividends": 0, "splits": 1})
        self.assertEqual(study["status"], "Blocked")
