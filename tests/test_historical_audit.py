"""Exercise the ten-ETF audit against three separate tiny reversible receipts."""

import json
import unittest
from unittest.mock import patch
from pathlib import Path

import test_historical_pilot as fixtures
from quantlab.historical_audit import audit
from quantlab.history import capture
from quantlab.history_coverage import STARTS
from quantlab.dashboard.history_audit import render_history_audit


class HistoricalAuditTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.HistoricalPilotTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.home = self.fixture.home
        self.pilot = ("pilot", self.fixture.snapshot())
        self.more = [self.batch("a", ["IWM", "QQQ"]),
                     self.batch("b", ["GLD", "EEM", "EFA", "TLT", "VNQ"])]

    def batch(self, name, symbols):
        result = self.fixture.download(name, len(symbols) * 3, symbols)
        return name, capture(self.home, "EODHD", [Path(result["delivery"])], fixtures.END)[0]

    def run_audit(self, extra):
        return audit(self.home, self.pilot, extra, self.fixture.primary, self.fixture.issuer,
                     fixtures.START, fixtures.END)

    def test_missing_comparisons_never_read_as_agreement_or_approval(self):
        result = self.run_audit(self.more)
        self.assertEqual(result["pilot_status"], "CHECKED")
        self.assertEqual(result["status"], "BLOCKED")
        self.assertFalse(result["research_authorized"])
        self.assertEqual(len(result["captures"]), 3)
        self.assertEqual(result["funds"].keys(), STARTS.keys())
        for symbol, row in result["funds"].items():
            self.assertEqual(row["prices"], 2)
            self.assertEqual(row["compared"], 2 if row["pilot"] else 0)
            self.assertEqual(row["close_gaps"], 0 if row["pilot"] else None)
            self.assertEqual(row["paired_returns"], 1 if row["pilot"] else None)
            self.assertEqual(row["receipt"], result["captures"][row["snapshot"]]["receipt"])
        self.assertTrue(render_history_audit(result))

    def test_one_missing_cash_ledger_does_not_hide_other_funds(self):
        path = self.fixture.issuer / "evidence.json"
        evidence = json.loads(path.read_bytes())
        del evidence["funds"]["SPY"]["dividends"]
        path.write_bytes(fixtures.json_bytes(evidence))
        result = self.run_audit(self.more)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertNotIn("drift", result["funds"]["SPY"])
        self.assertIsNotNone(result["accounting_sha256"])
        for symbol in ("IEF", "BIL"):
            self.assertEqual(result["funds"][symbol]["drift"]["daily_flags"], 0)
            self.assertEqual(result["funds"][symbol]["payment_timing"], "MODELED")
        self.assertIn("Accounting unavailable", render_history_audit(result))

    def test_copied_prices_across_separate_deliveries_are_flagged(self):
        reply = self.fixture.reply

        def copied(request):
            metadata, raw = reply(request.replace(" QQQ eod ", " SPY eod "))
            return dict(metadata, request=request), raw

        with patch.object(self.fixture, "reply", side_effect=copied):
            changed = self.batch("copy", ["IWM", "QQQ"])
        result = self.run_audit([changed, self.more[1]])
        for symbol in ("QQQ", "SPY"):
            self.assertIn("Repeated price and volume history across QQQ, SPY", result["funds"][symbol]["blockers"])

    def test_reject_duplicate_missing_and_crosswired_captures(self):
        with self.assertRaisesRegex(ValueError, "exactly once"):
            self.run_audit(self.more[:1])
        with self.assertRaisesRegex(ValueError, "Repeated snapshot"):
            self.run_audit([self.pilot])
        with self.assertRaisesRegex(ValueError, "Mismatched receipt"):
            self.run_audit([("a", self.more[1][1])])
        with self.assertRaisesRegex(ValueError, "Overlapping"):
            self.run_audit([self.batch("duplicate", ["BIL"])])
