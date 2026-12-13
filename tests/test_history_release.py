"""Exercise the dataset approval boundary using invented fund prices and events."""

import json
import tempfile
import unittest
from argparse import ArgumentParser
from contextlib import redirect_stdout
from datetime import UTC, date, datetime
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
        self.approval = self.base / "approval.json"

    def _capture(self, symbols=STARTS):
        snapshot, _ = capture(self.home, "Marilux", [paired(self.base / "source", symbols)], END)
        qualified = qualify(self.home, snapshot, evidence=self.events)
        sha = digest(json_bytes(qualified))
        self.approval.write_bytes(json_bytes(dict(
            schema_version=1, decision="approve", approved_at_utc=datetime.now(UTC),
            snapshot_sha256=snapshot, qualification_sha256=sha,
        )))
        return snapshot, qualified, sha

    def _publish(self, snapshot):
        return publish_release(self.home, snapshot, evidence=self.events, approval=self.approval)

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
        released = json.loads(self._cli("release", snapshot, "--approval", str(self.approval)))
        release_id = released["release_sha256"]
        self.assertEqual(released["purpose"], "historical_dataset_release")
        self.assertEqual(released["status"], "APPROVED")
        approval = self.approval.read_bytes()
        self.assertEqual(released["approval_sha256"], digest(approval))
        self.assertEqual((self.root / "objects" / digest(approval)).read_bytes(), approval)
        self.assertEqual(released["snapshot_sha256"], snapshot)
        self.assertEqual(released["normalized_sha256"], qualified["current_assessment"]["normalized_sha256"])
        self.assertEqual(released["evidence_sha256"], qualified["independent_events"]["evidence_sha256"])
        self.assertEqual(released["qualification_sha256"], qualification_sha)
        self.assertEqual((released["first_session"], released["last_session"]), DAYS)
        self.assertEqual(released["symbols"], sorted(STARTS))
        self.assertEqual(self._publish(snapshot), released)
        self.approval.unlink()
        self.assertEqual(json.loads(self._cli("verify-release", release_id)), released)
        self.assertEqual(list((self.root / "releases").iterdir()), [self.root / "releases" / release_id])
        self.assertEqual((self.root / "objects" / qualification_sha).read_bytes(), json_bytes(qualified))

    def test_blocked_snapshot_cannot_be_released_even_with_approval(self):
        snapshot, report, _ = self._capture(["SPY"])
        self.assertEqual(report["status"], "BLOCKED")
        argv = ["quantlab", "history", "release", snapshot, "--events", str(self.events),
                "--approval", str(self.approval)]
        with (patch("sys.argv", argv), patch.dict("os.environ", QL_HOME=str(self.home)),
              patch("sys.stderr", new_callable=StringIO) as errors, self.assertRaises(SystemExit) as error):
            main()
        self.assertEqual(error.exception.code, 1)
        self.assertIn("Snapshot is blocked", errors.getvalue())
        self.assertFalse((self.root / "releases").exists())

    def test_new_decision_blocks_publication_but_keeps_prior_release_replayable(self):
        snapshot, _, _ = self._capture()
        old = self._publish(snapshot)
        revision = dict(symbol="IEF", snapshot_sha256=snapshot, decided_at_utc=datetime.now(UTC).isoformat(), entries=[
            dict(kind="cash", date=DAYS[-1], status="OPEN")])
        with patch("quantlab.action_corrections.tips", return_value={(snapshot, "IEF"): "a" * 64}), \
                patch("quantlab.action_corrections.replay", return_value=revision):
            with self.assertRaisesRegex(ValueError, "blocks release"):
                self._publish(snapshot)
            revision["entries"][0]["status"] = "CONFIRMED"
            with self.assertRaisesRegex(ValueError, "predates the latest"):
                self._publish(snapshot)
            self.assertEqual(verify_release(self.home, old["release_sha256"], evidence=self.events), old)
            approval = json.loads(self.approval.read_bytes())
            self.approval.write_bytes(json_bytes(dict(approval, approved_at_utc=datetime.now(UTC))))
            current = self._publish(snapshot)
            self.assertEqual(current["schema_version"], 3)
            self.assertEqual(current["correction_sha256"], {"IEF": "a" * 64})
            with patch("quantlab.action_corrections.tips", side_effect=AssertionError):
                self.assertEqual(verify_release(self.home, current["release_sha256"], evidence=self.events), current)
            revision.update(symbol="BIL")
            with self.assertRaisesRegex(ValueError, "different capture or fund"):
                verify_release(self.home, current["release_sha256"], evidence=self.events)
        with self.assertRaises(ValueError):
            verify_release(self.home, current["release_sha256"], evidence=self.events)

    def test_scoped_qualification_pins_exact_subset_and_window_across_cli_replay(self):
        folder = paired(self.base / "source", ["SPY", "BIL", "IEF"], days=("2007-05-29", *DAYS))
        snapshot, _ = capture(self.home, "Marilux", [folder], END)
        full = qualify(self.home, snapshot, evidence=self.events)
        self.assertEqual(full["status"], "BLOCKED")
        scope = ["--symbols", "SPY", "BIL", "IEF", "--start", DAYS[0], "--through", DAYS[1]]
        raw = self._cli("qualify", snapshot, *scope).encode()
        report = json.loads(raw)
        self.assertEqual(report["status"], "PASS")
        self.assertFalse(report["research_authorized"])
        self.assertEqual(report["funds_passing"], 3)
        self.assertEqual(report["current_assessment"], full["current_assessment"])
        for fields in (report["panel"]["gaps_by_symbol"], report["funds"], report["independent_events"]["funds"]):
            self.assertEqual(sorted(fields), ["BIL", "IEF", "SPY"])
        self.approval.write_bytes(json_bytes(dict(
            schema_version=1, decision="approve", approved_at_utc=datetime.now(UTC),
            snapshot_sha256=snapshot, qualification_sha256=digest(raw),
        )))
        args = ["release", snapshot, "--approval", str(self.approval)]
        with self.assertRaisesRegex(ValueError, "exact snapshot and qualification"):
            self._cli(*args, "--symbols", "SPY", "IEF")
        released = json.loads(self._cli(*args, *scope))
        self.assertEqual(released["symbols"], ["BIL", "IEF", "SPY"])
        self.assertEqual((released["first_session"], released["last_session"]), DAYS)
        self.assertEqual(json.loads(self._cli("verify-release", released["release_sha256"])), released)

    def test_scoped_end_before_later_split_retains_terminal_anchor_and_split_volume_basis(self):
        cutoff = date(2007, 6, 1)
        when = "2007-06-01T22:00:00Z"
        folder = paired(self.base / "source", ["SPY"], days=(*DAYS, "2007-06-01"), retrieved=when)
        path = folder / "adj.csv"
        data = path.read_text().replace(",100,100,100,100,10", ",50,50,50,50,20", 2)
        raw = folder / "raw.csv"
        raw.write_text(raw.read_text().replace("2007-06-01,SPY,100,100,100,100", "2007-06-01,SPY,50,50,50,50"))
        data = data.replace("2007-06-01,SPY,100,100,100,100", "2007-06-01,SPY,50,50,50,50")
        path.write_text(data)
        snapshot, _ = capture(self.home, "Marilux", [folder], cutoff)
        scope = dict(evidence=self.events, symbols=["SPY"], through=END)
        blocked = qualify(self.home, snapshot, **scope)
        self.assertEqual(blocked["status"], "BLOCKED")
        self.assertFalse(blocked["independent_events"]["funds"]["SPY"]["splits_verified"])
        record = self.events / "evidence.json"
        entries = json.loads(record.read_bytes())
        entries["funds"]["SPY"]["splits"].update(
            through="2007-06-01", received=when, rows=[dict(date="2007-06-01", ratio="2")])
        record.write_bytes(json_bytes(entries))
        report = qualify(self.home, snapshot, **scope)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["through"], DAYS[1])
        self.assertEqual(report["panel"]["common_returns"], 1)
        self.assertEqual(report["funds"]["SPY"]["volume"]["sessions_checked"], 2)
        evidence = report["independent_events"]["funds"]["SPY"]
        self.assertEqual(evidence["splits"], 0)
        self.assertEqual(evidence["later_split_ratios"], {"2007-06-01": "2"})
        self.approval.write_bytes(json_bytes(dict(
            schema_version=1, decision="approve", approved_at_utc=datetime.now(UTC),
            snapshot_sha256=snapshot, qualification_sha256=digest(json_bytes(report)),
        )))
        released = publish_release(self.home, snapshot, approval=self.approval, **scope)
        self.assertEqual(released["last_session"], DAYS[1])
        self.assertEqual(verify_release(self.home, released["release_sha256"], evidence=self.events), released)
        path.write_text(data.replace("2007-06-01,SPY,50,50,50,50", "2007-06-01,SPY,49,49,49,49"))
        changed, _ = capture(self.home, "Marilux", [folder], cutoff)
        blocked = qualify(self.home, changed, **scope)
        self.assertEqual(blocked["status"], "BLOCKED")
        self.assertEqual(blocked["funds"]["SPY"]["price_flags"][0]["reason"], "terminal_anchor_mismatch")

    def test_requires_review_of_exact_report_and_explicit_approval(self):
        snapshot, _, _ = self._capture()
        original = json.loads(self.approval.read_bytes())
        for changed, error in (
            (dict(qualification_sha256="0" * 64), "exact snapshot and qualification"),
            (dict(snapshot_sha256="0" * 64), "exact snapshot and qualification"),
            (dict(decision="reject"), "explicit dataset approval"),
            (dict(approved_at_utc="2007-05-29T00:00:00Z"), "between the snapshot"),
            (dict(approved_at_utc="2999-01-01T00:00:00Z"), "between the snapshot"),
            (dict(approved_at_utc="2026-12-13T06:00:00"), "between the snapshot"),
        ):
            with self.subTest(changed=changed):
                self.approval.write_bytes(json_bytes(dict(original, **changed)))
                with self.assertRaisesRegex(ValueError, error):
                    self._publish(snapshot)
        self.approval.write_bytes(b'{"decision":"reject",' + json_bytes(original)[1:])
        with self.assertRaisesRegex(ValueError, "duplicate JSON fields"):
            self._publish(snapshot)
        self.assertFalse((self.root / "releases").exists())

    def test_replay_detects_different_but_still_passing_evidence(self):
        snapshot, _, _ = self._capture()
        released = self._publish(snapshot)
        document = self.events / "evidence.json"
        document.write_bytes(document.read_bytes() + b"\n")
        self.assertEqual(qualify(self.home, snapshot, evidence=self.events)["status"], "PASS")
        with self.assertRaisesRegex(ValueError, "differs from the approved qualification"):
            verify_release(self.home, released["release_sha256"], evidence=self.events)

    def test_approval_cannot_precede_independent_evidence_even_with_matching_hashes(self):
        snapshot, _, _ = self._capture()
        path = self.events / "evidence.json"
        evidence = json.loads(path.read_bytes())
        evidence["funds"]["SPY"]["splits"]["received"] = datetime.now(UTC).isoformat()
        path.write_bytes(json_bytes(evidence))
        report = qualify(self.home, snapshot, evidence=self.events, symbols=["SPY"])
        owner = json.loads(self.approval.read_bytes())
        owner["qualification_sha256"] = digest(json_bytes(report))
        self.approval.write_bytes(json_bytes(owner))
        with self.assertRaisesRegex(ValueError, "predates receipt"):
            publish_release(self.home, snapshot, evidence=self.events, approval=self.approval, symbols=["SPY"])
        self.assertFalse((self.root / "releases").exists())

    def test_replay_checks_window_against_report_and_archived_receipt_integrity(self):
        snapshot, _, qualification_sha = self._capture()
        released = self._publish(snapshot)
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
        original_report = report.read_bytes()
        report.write_bytes(original_report + b"\n")
        with self.assertRaisesRegex(ValueError, "History hash mismatch"):
            verify_release(self.home, receipt.name, evidence=self.events)
        report.write_bytes(original_report)
        approval = self.root / "objects" / released["approval_sha256"]
        approval.write_bytes(approval.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "History hash mismatch"):
            verify_release(self.home, receipt.name, evidence=self.events)
