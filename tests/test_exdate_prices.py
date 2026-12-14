import unittest
from decimal import Decimal

from quantlab.exdate_prices import FIRST, LAST, _check_splits, _fund


def _bars(days, prices):
    return [dict(date=d, close=p) for d, p in zip(days, prices, strict=True)]


class ExDatePricesTests(unittest.TestCase):
    def test_split_basis_rejects_missing_unexpected_and_changed_terms(self):
        cover = dict(first=FIRST, through=LAST)
        row = dict(date="2017-11-30", ratio="0.5")
        panel = dict(actions="EODHD reported", splits=[row])
        _check_splits("BIL", panel, cover)
        for symbol, splits in (("BIL", []), ("BIL", [row, row]), ("BIL", [dict(row, ratio="2")]),
                               ("SPY", [row]), ("IEF", [row])):
            with self.assertRaisesRegex(ValueError, "split basis"):
                _check_splits(symbol, dict(panel, splits=splits), cover)
        with self.assertRaisesRegex(ValueError, "split basis"):
            _check_splits("BIL", panel, dict(cover, through="2026-12-14"))

    def test_cent_quote_cannot_distinguish_subcent_values(self):
        days = ["2015-12-17", "2015-12-18", "2015-12-21"]
        left = _bars(days, ["202", "200.02", "202"])
        for observed in ("200.0208", "200.025"):
            right = _bars(days, ["202", observed, "202"])
            report = _fund("SPY", days, left, right, {days[1]: "1"}, {})
            row, = report["ex_date_disputes"]
            self.assertEqual([q["compatible"] for q in row["observations"]], [["eodhd", "marilux"]] * 2)
            self.assertGreater(Decimal(row["units_eodhd_over_marilux_bp"]), 0)

    def test_disagreement_after_transfer_and_cost_per_unit(self):
        days = ["2007-08-31", "2007-09-04", "2007-09-05"]
        left = _bars(days, ["84.14", "83.65", "83.00"])
        right = _bars(days, ["84.14", "84", "83.05"])
        report = _fund("IEF", days, left, right, {days[1]: "0.333602"}, {days[1]: {"close": "83.650001"}})
        row, = report["ex_date_disputes"]
        self.assertEqual(report["different_closes"], 2)
        self.assertEqual(report["disputed_endpoints"], [days[2]])
        self.assertEqual(report["first_disagreement"], report["next_session"])
        self.assertEqual([q["compatible"] for q in row["observations"]], [["eodhd"], ["eodhd"]])
        self.assertAlmostEqual(float(row["units_eodhd_over_marilux_bp"]), 0.1655122317415574, places=12)

    def test_unobserved_cash_date_is_retained_and_non_cash_gap_is_excluded(self):
        days = ["2015-12-17", "2015-12-18", "2015-12-21"]
        left = _bars(days, ["10", "9", "11"])
        right = _bars(days, ["10", "9.01", "10"])
        row, = _fund("SPY", days, left, right, {days[2]: "1"}, {})["ex_date_disputes"]
        self.assertEqual(row["observations"], [])
        self.assertLess(Decimal(row["units_eodhd_over_marilux_bp"]), 0)

    def test_calendar_resets_include_holidays_and_preserve_ex_date_overlap(self):
        days = ["2025-12-31", "2026-01-02", "2026-01-05", "2026-02-02", "2026-04-01"]
        left = _bars(days, ["100"] * len(days))
        right = _bars(days, ["110", "101", "103", "98", "100"])
        report = _fund("SPY", days, left, right, {days[3]: "1"}, {})
        resets = report["reset_disputes"]
        self.assertEqual(resets["buy_and_hold"], [])
        self.assertEqual([row["date"] for row in resets["monthly"]], [days[3], days[1]])
        self.assertTrue(resets["monthly"][0]["ex_date"])
        for frequency in ("annual", "quarterly"):
            self.assertEqual([row["date"] for row in resets[frequency]], [days[1]])

    def test_unmatched_calendar_and_invalid_cash_rejected(self):
        days = ["2015-12-17", "2015-12-18", "2015-12-21"]
        left = _bars(days, ["10", "9", "11"])
        right = _bars(days, ["10", "9.01", "10"])
        for rows, cash in ((right[:-1], {}), (right, {days[0]: "1"}), (right, {days[1]: "0"}), (right, {days[2]: "0"})):
            with self.assertRaises(ValueError):
                _fund("SPY", days, left, rows, cash, {})
