import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from quantlab import treasury_readiness as t
from quantlab.codec import digest, json_bytes
from quantlab.contracts import DataKind


class TreasuryRehearsal(unittest.TestCase):
    def test_full_protocol_rehearsal_never_reads_private_data_or_publishes(self):
        with patch.object(t.readiness, "assess_treasury", side_effect=AssertionError), \
                patch.object(t.market_study, "_market_dataset", side_effect=AssertionError), \
                patch.object(t.market_study, "_publish", side_effect=AssertionError), \
                patch.object(t, "_provenance", side_effect=AssertionError):
            report = t.report(Path("/unused"), rehearsal_only=True)
        self.assertEqual(report["status"], "SYNTHETIC_ONLY")
        self.assertIsNone(report["historical_decision"])
        self.assertFalse(report["research_authorized"])
        run = report["rehearsal"]
        self.assertEqual(run["ledgers"], 8)
        self.assertEqual(run["closes_verified"], 39336)
        self.assertEqual(run["common_window_returns_verified"], 32)
        self.assertEqual(run["crisis_attributions_verified"], 24)
        self.assertEqual(run["rolling_windows_verified"], 37320)
        self.assertEqual(run["data_kind"], "synthetic")
        self.assertEqual(run["example_decision"]["status"], "worth_observation")

    def test_no_market_inputs_in_rehearsal(self):
        fake = SimpleNamespace(manifest=SimpleNamespace(data_kind=DataKind.MARKET))
        with patch.object(t, "_fixture", return_value=(fake, [])), \
                patch.object(t.market_study, "_comparison", side_effect=AssertionError), \
                self.assertRaisesRegex(ValueError, "synthetic inputs"):
            t.rehearse()
        with patch.object(t, "rehearse", side_effect=AssertionError), self.assertRaises(ValueError):
            t.report(Path("/unused"), rehearsal_only=True, snapshot="e" * 64)

    def test_reference_rejects_changed_opening_balance_and_boolean(self):
        for balance in ("10000", True):
            rows = json_bytes([dict(wealth_after_fees_usd=balance)])
            with self.assertRaisesRegex(ValueError, "independent calculation"):
                t._reference([t.date(2007, 5, 30)], 5, "candidate", {}, {}, rows)

    def test_private_preflight_stages_keep_result_unscored(self):
        example = dict(protocol_sha256=digest(json_bytes(t.study_registration.protocol())), status="PASS")
        with patch.object(t, "rehearse", return_value=example), \
                patch.object(t.readiness, "assess_treasury") as preflight, patch.object(t, "_provenance") as revision:
            for passed, approved, registered, dirty, status in (
                (False, False, False, False, "BLOCKED"),
                (True, False, False, False, "AWAITING_APPROVAL"),
                (True, True, False, False, "AWAITING_REGISTRATION"),
                (True, True, True, True, "BLOCKED"),
                (True, True, True, False, "READY_FOR_OWNER_REVIEW"),
            ):
                revision.return_value = dict(commit="commit", code_sha256="code", lock_sha256="lock", dirty=dirty)
                checks = dict(qualification="Passed" if passed else "Blocked",
                              approval="Verified" if approved else "Waiting",
                              registration="Verified" if registered else "Waiting")
                preflight.return_value = dict(status="Ready" if registered else "Blocked", action="Next", checks=checks)
                pin = "registration" if registered else "release" if approved else "snapshot"
                selection = {pin: "e" * 64, "events": Path("issuer")}
                result = t.report(Path("home"), **selection)
                preflight.assert_called_with(Path("home"), **selection)
                self.assertEqual(result["status"], status)
                self.assertFalse(result["research_authorized"])
                self.assertIsNone(result["historical_decision"])
                if dirty:
                    self.assertIn("clean revision", result["next_step"])

    def test_cli_rejects_mixed_inputs_and_withholds_failed_output(self):
        with patch.object(t, "report", side_effect=ValueError("verification failed")) as report, \
                redirect_stderr(StringIO()), redirect_stdout(StringIO()) as output:
            for args in (["--rehearsal-only", "--events", "."], ["--snapshot", "x"],
                         ["--snapshot", "x", "--registration", "y", "--events", "."]):
                with self.assertRaises(SystemExit) as caught:
                    t.main(args)
                self.assertEqual(caught.exception.code, 2)
            report.assert_not_called()
            with self.assertRaises(SystemExit) as caught:
                t.main(["--rehearsal-only"])
            self.assertEqual(caught.exception.code, 1)
            self.assertEqual(output.getvalue(), "")
