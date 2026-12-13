"""Historical coverage is measured by session, never by the source's row count."""

import json
import unittest
from datetime import date, datetime

from quantlab.history_coverage import STARTS, coverage, panel_coverage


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

    def test_irregular_closures_and_early_closes(self):
        # September 11–14 closures, Hurricane Sandy, two national days of mourning.
        closed = ["2001-09-11", "2001-09-12", "2001-09-13", "2001-09-14",
                  "2012-10-29", "2012-10-30", "2018-12-05", "2025-01-09"]
        open_days = ["2001-09-10", "2001-09-17", "2012-10-26", "2012-10-31",
                     "2018-12-24", "2025-01-10", "2025-11-28"]
        report = coverage("SPY", map(date.fromisoformat, closed + open_days), through=date(2025, 11, 28))
        self.assertEqual(report["unexpected"], dict.fromkeys(closed, 1))
        self.assertEqual(report["observed_sessions"], len(open_days))


class PanelCoverageTests(unittest.TestCase):
    days = [date(2007, 5, 30), date(2007, 5, 31), date(2007, 6, 1), date(2007, 6, 4),
            date(2007, 6, 5), date(2007, 6, 6), date(2007, 6, 7)]

    def test_common_window_excludes_earlier_history_and_counts_across_weekends(self):
        panel = {symbol: reversed(self.days) for symbol in STARTS}
        panel["SPY"] = [date(2007, 5, 29), *self.days]
        result = panel_coverage(panel, through=self.days[-1])
        self.assertEqual(json.loads(json.dumps(result)), result)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["expected_sessions"], 7)
        self.assertEqual(result["expected_returns"], 6)
        self.assertEqual(result["common_sessions"], 7)
        self.assertEqual(result["common_returns"], 6)
        self.assertEqual(result["longest_run"], dict(first="2007-05-30", last="2007-06-07", sessions=7))
        self.assertEqual(result["gaps"], [])

    def test_gaps_do_not_bridge_or_double_count_and_equal_runs_choose_earliest(self):
        panel = dict.fromkeys(STARTS, self.days)
        panel["SPY"] = self.days[:2] + self.days[4:]
        panel["EFA"] = self.days[:3] + self.days[5:]
        result = panel_coverage(panel, through=self.days[-1])
        self.assertEqual(result["status"], "REVIEW")
        self.assertEqual(result["common_sessions"], 4)
        self.assertEqual(result["common_returns"], 2)
        self.assertEqual(result["longest_run"], dict(first="2007-05-30", last="2007-05-31", sessions=2))
        self.assertEqual(result["gaps"], [dict(kind="internal", first="2007-06-01", last="2007-06-05", sessions=3)])
        self.assertEqual(result["gaps_by_symbol"]["SPY"][0]["sessions"], 2)
        self.assertEqual(result["gaps_by_symbol"]["EFA"][0]["sessions"], 2)
        self.assertEqual(result["gaps_by_symbol"]["QQQ"], [])

    def test_duplicate_blocks_both_adjacent_intervals_and_absent_fund_blocks_panel(self):
        panel = dict.fromkeys(STARTS, self.days)
        panel["TLT"] = [*self.days, self.days[3]]
        result = panel_coverage(panel, through=self.days[-1])
        self.assertEqual(result["common_sessions"], 6)
        self.assertEqual(result["common_returns"], 4)
        self.assertEqual(result["gaps_by_symbol"]["TLT"][0]["first"], "2007-06-04")
        del panel["IEF"]
        result = panel_coverage(panel, through=self.days[-1])
        self.assertEqual(result["common_sessions"], 0)
        self.assertEqual(result["common_returns"], 0)
        self.assertIsNone(result["longest_run"])
        self.assertIsNone(result["common_first"])
        self.assertIsNone(result["common_last"])
        self.assertEqual(result["gaps"][0]["kind"], "entire")
        self.assertEqual(result["gaps_by_symbol"]["IEF"], result["gaps"])

    def test_reject_bad_boundaries_and_unsupported_symbols(self):
        for cutoff in (date.max, date(2007, 5, 29), datetime(2024, 1, 1)):
            with self.assertRaises(ValueError):
                panel_coverage({}, through=cutoff)
        with self.assertRaises(ValueError):
            panel_coverage({"QQQQ": self.days}, through=self.days[-1])
