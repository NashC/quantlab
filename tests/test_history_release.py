"""Exercise the dataset approval boundary using invented fund prices and events."""

import json
import tempfile
import unittest
from argparse import ArgumentParser
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from quantlab.cli import main

from quantlab.codec import digest, json_bytes
from quantlab.history import arguments, capture, run
from quantlab.history_coverage import STARTS
from quantlab.history_qualification import qualify
from quantlab.history_release import publish_release, verify_release
from test_history_qualification import DAYS, END, independent, paired


class HistoryReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.home = self.base / "home"
        self.events = independent(self.base / "events")
        self.root = self.home / "history"
        self.approval = "Synthetic owner approval 2007-06-01"

    def _capture(self, symbols=STARTS):
        snapshot, _ = capture(self.home, "Marilux", [paired(self.base / "source", symbols)], END)
        qualified = qualify(self.home, snapshot, evidence=self.events)
        return snapshot, qualified, digest(json_bytes(qualified))

    def _publish(self, snapshot, key):
        return publish_release(self.home, snapshot, evidence=self.events,
                               qualification_sha256=key, approval_reference=self.approval)

    def _cli(self, *words):
        parser = ArgumentParser()
        arguments(parser.add_subparsers(required=True))
        args = parser.parse_args(["history", *words, "--events", str(self.events)])
        with redirect_stdout(StringIO()) as output:
            run(args, self.home)
        return output.getvalue()

    def test_review_publish_and_verify_exact_window_and_identity(self):
        snapshot, qualified, qualification_sha = self._capture()
        self.assertFalse(qualified["research_authorized"])
        self.assertEqual(digest(self._cli("qualify", snapshot).encode()), qualification_sha)
        released = json.loads(self._cli("release", snapshot, "--qualification", qualification_sha,
                                        "--approval-reference", self.approval))
        release_id = released["release_sha256"]
        self.assertEqual(released["purpose"], "historical_dataset_release")
        self.assertEqual(released["status"], "APPROVED")
        self.assertEqual(released["approval_reference"], self.approval)
        self.assertEqual(released["snapshot_sha256"], snapshot)
        self.assertEqual(released["normalized_sha256"], qualified["current_assessment"]["normalized_sha256"])
        self.assertEqual(released["evidence_sha256"], qualified["independent_events"]["evidence_sha256"])
        self.assertEqual(released["qualification_sha256"], qualification_sha)
        self.assertEqual((released["first_session"], released["last_session"]), DAYS)
        self.assertEqual(released["symbols"], sorted(STARTS))
        self.assertEqual(json.loads(self._cli("verify-release", release_id)), released)
        self.assertEqual(self._publish(snapshot, qualification_sha), released)
        self.assertEqual(list((self.root / "releases").iterdir()), [self.root / "releases" / release_id])
        self.assertEqual((self.root / "objects" / qualification_sha).read_bytes(), json_bytes(qualified))

    def test_blocked_snapshot_cannot_be_released_even_with_approval(self):
        snapshot, report, qualification_sha = self._capture(["SPY"])
        self.assertEqual(report["status"], "BLOCKED")
        argv = ["quantlab", "history", "release", snapshot, "--events", str(self.events),
                "--qualification", qualification_sha, "--approval-reference", self.approval]
        with (patch("sys.argv", argv), patch.dict("os.environ", QL_HOME=str(self.home)),
              patch("sys.stderr", new_callable=StringIO) as errors, self.assertRaises(SystemExit) as error):
            main()
        self.assertEqual(error.exception.code, 1)
        self.assertIn("Snapshot is blocked", errors.getvalue())
        self.assertFalse((self.root / "releases").exists())

    def test_requires_review_of_exact_report_and_explicit_approval(self):
        snapshot, _, qualification_sha = self._capture()
        with self.assertRaisesRegex(ValueError, "reviewed report SHA-256"):
            self._publish(snapshot, "0" * 64)
        with self.assertRaisesRegex(ValueError, "owner approval"):
            publish_release(self.home, snapshot, evidence=self.events,
                            qualification_sha256=qualification_sha, approval_reference=" ")
        self.assertFalse((self.root / "releases").exists())

    def test_replay_detects_different_but_still_passing_evidence(self):
        snapshot, _, qualification_sha = self._capture()
        released = self._publish(snapshot, qualification_sha)
        document = self.events / "evidence.json"
        document.write_bytes(document.read_bytes() + b"\n")
        self.assertEqual(qualify(self.home, snapshot, evidence=self.events)["status"], "PASS")
        with self.assertRaisesRegex(ValueError, "differs from the approved qualification"):
            verify_release(self.home, released["release_sha256"], evidence=self.events)

    def test_replay_checks_window_against_report_and_archived_receipt_integrity(self):
        snapshot, _, qualification_sha = self._capture()
        released = self._publish(snapshot, qualification_sha)
        receipt = self.root / "releases" / released.pop("release_sha256")
        altered = json_bytes(dict(released, first_session="2007-05-29"))
        altered_receipt = receipt.with_name(digest(altered))
        altered_receipt.write_bytes(altered)
        with self.assertRaisesRegex(ValueError, "differs from the approved qualification"):
            verify_release(self.home, altered_receipt.name, evidence=self.events)
        receipt.write_bytes(altered)
        with self.assertRaisesRegex(ValueError, "History hash mismatch"):
            verify_release(self.home, receipt.name, evidence=self.events)
        receipt.write_bytes(json_bytes(released))
        report = self.root / "objects" / qualification_sha
        report.write_bytes(report.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "History hash mismatch"):
            verify_release(self.home, receipt.name, evidence=self.events)
