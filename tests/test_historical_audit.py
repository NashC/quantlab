"""Exercise the ten-ETF audit against three separate tiny reversible receipts."""

import unittest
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

    def test_reject_duplicate_missing_and_crosswired_captures(self):
        with self.assertRaisesRegex(ValueError, "exactly once"):
            self.run_audit(self.more[:1])
        with self.assertRaisesRegex(ValueError, "Repeated snapshot"):
            self.run_audit([self.pilot])
        with self.assertRaisesRegex(ValueError, "Mismatched receipt"):
            self.run_audit([("a", self.more[1][1])])
        with self.assertRaisesRegex(ValueError, "Overlapping"):
            self.run_audit([self.batch("duplicate", ["BIL"])])
