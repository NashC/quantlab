"""Historical coverage is measured by session, never by the source's row count."""

import json
import unittest
from datetime import date, datetime

from quantlab.history_coverage import STARTS, coverage


class HistoryCoverageTests(unittest.TestCase):
    def test_all_ten_starts_are_sessions_and_empty_history_is_visible(self):
        self.assertEqual(set(STARTS), set("SPY BIL QQQ IWM EFA EEM TLT IEF GLD VNQ".split()))
        for symbol, start in STARTS.items():
            with self.subTest(symbol=symbol):
                report = coverage(symbol, [], through=date(2026, 12, 12))
                self.assertEqual(json.loads(json.dumps(report)), report)
                self.assertEqual(report["status"], "REVIEW")
                self.assertIsNone(report["observed_first"])
                self.assertIsNone(report["observed_last"])
                self.assertEqual(report["expected_first"], start.isoformat())
                self.assertEqual(report["expected_last"], "2026-12-11")
                self.assertEqual(report["observed_sessions"], 0)
                self.assertEqual(report["gaps"], [{
                    "kind": "entire", "first": start.isoformat(), "last": "2026-12-11",
                    "sessions": report["expected_sessions"],
                }])
                self.assertEqual(report["expected_sessions"], report["missing_sessions"])

    def test_complete_unordered_dates_and_weekend_cutoff(self):
        days = [date(2007, 5, 30), date(2007, 5, 31), date(2007, 6, 1)]
        report = coverage("BIL", reversed(days), through=date(2007, 6, 3))
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["expected_sessions"], 3)
        self.assertEqual(report["observed_sessions"], 3)
        self.assertEqual(report["observed_last"], "2007-06-01")
        self.assertEqual(report["gaps"], [])

    def test_runs_count_trading_sessions_and_distinguish_stale_tail(self):
        days = [date(2004, 11, 23), date(2004, 11, 30)]
        report = coverage("GLD", days, through=date(2004, 12, 1))
        self.assertEqual(report["status"], "REVIEW")
        # Thanksgiving is closed. The shortened Friday still needs a bar.
        self.assertEqual(report["gaps"], [
            {"kind": "leading", "first": "2004-11-18", "last": "2004-11-22", "sessions": 3},
            {"kind": "internal", "first": "2004-11-24", "last": "2004-11-29", "sessions": 3},
            {"kind": "trailing", "first": "2004-12-01", "last": "2004-12-01", "sessions": 1},
        ])
        self.assertEqual(report["missing_sessions"], 7)

    def test_duplicate_extra_rows_cannot_hide_missing_closes(self):
        start = STARTS["SPY"]
        report = coverage("SPY", [start, start, start], through=date(1993, 2, 2))
        self.assertEqual(report["status"], "REVIEW")
        self.assertEqual(report["rows"], report["expected_sessions"])
        self.assertEqual(report["observed_sessions"], 1)
        self.assertEqual(report["missing_sessions"], 2)
        self.assertEqual(report["duplicate_rows"], 2)
        self.assertEqual(report["duplicates"], {"1993-01-29": 3})
        self.assertEqual(coverage("SPY", [start, start], through=start)["status"], "REVIEW")

    def test_unexpected_rows_before_start_after_cutoff_and_during_closure(self):
        start = STARTS["IWM"]
        days = [date(2000, 5, 25), start, date(2000, 5, 29), date(2000, 5, 29), date(2000, 5, 30)]
        report = coverage("IWM", days, through=date(2000, 5, 29))
        self.assertEqual(report["status"], "REVIEW")
        self.assertEqual(report["unexpected"], {"2000-05-25": 1, "2000-05-29": 2, "2000-05-30": 1})
        self.assertEqual(report["unexpected_rows"], 4)
        self.assertEqual(report["duplicate_rows"], 1)
        self.assertEqual(report["missing_sessions"], 0)
        self.assertEqual(report["observed_first"], report["observed_last"])
        self.assertEqual(coverage("IWM", days[:2], through=start)["status"], "REVIEW")

    def test_reject_bad_boundaries_and_timestamps(self):
        with self.assertRaises(ValueError):
            coverage("NDX", [], through=date(2025, 1, 1))
        with self.assertRaises(ValueError):
            coverage("BIL", [], through=date(2007, 5, 29))
        with self.assertRaises(ValueError):
            coverage("BIL", [datetime(2007, 5, 30)], through=STARTS["BIL"])
        with self.assertRaises(ValueError):
            coverage("BIL", [], through=datetime(2007, 5, 30))
