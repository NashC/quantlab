"""Independent enumeration of every close path in an invented five-session panel."""

import unittest
from unittest.mock import patch
from fractions import Fraction as F
from itertools import product

from quantlab.close_uncertainty import _adjustments, _bp, _cash_review, _drawdown_width, _fund, _summary, _pair, widths


class CloseUncertaintyTests(unittest.TestCase):
    days = [f"2026-01-0{i}" for i in range(5, 10)]

    def test_price_only_adjustment_on_distribution_date(self):
        rows = [dict(date=d, close="100", adjusted_close="100") for d in self.days]
        out = _adjustments(rows, {self.days[1]: F(1)}, {})
        self.assertEqual(out["backward_exceptions_above_one_bp"],
                         [dict(date=self.days[1], backward_gap_bp="101.010102", no_cash_gap_bp="0.000000",
                               adjusted_return_bp="0.000000", price_return_bp="0.000000",
                               issuer_reinvested_return_bp="100.000000")])
        self.assertEqual(out["max_other_backward_gap_bp"], "0.000000")
        self.assertFalse(_adjustments(rows, {}, {})["backward_exceptions_above_one_bp"])

    def test_cash_bound_keeps_offsetting_changes_and_omissions_separate(self):
        a, b, c = self.days[1:4]
        issuer = {a: F(1), b: F(2), c: F(3)}
        prices = dict.fromkeys(self.days, F(100))
        result = _cash_review(issuer, {b: F(1), a: F(2)}, prices)
        self.assertEqual(result["missing_dates"], [c])
        self.assertEqual(result["different_dates"], [a, b])
        self.assertEqual(result["shared_dates_relative_bound_bp"], _bp(F(102, 101)**2 - 1))
        self.assertEqual(_cash_review(issuer, issuer, prices)["shared_dates_relative_bound_bp"], "0.000000")
        self.assertIsNone(_cash_review(issuer, {}, prices)["shared_dates_relative_bound_bp"])
        with self.assertRaisesRegex(ValueError, "Unexpected"):
            _cash_review(issuer, {self.days[-1]: F(10)}, prices)

    def test_pair_rejects_multiple_groups_or_failed_scan(self):
        with patch("quantlab.close_uncertainty._replay") as replay, patch("quantlab.close_uncertainty._inspect") as scan:
            files = {"raw.zip":b"raw","adj.zip":b"adjusted"}
            replay.return_value = files, {"through":self.days[-1]}, {}, {}
            for groups, issues in (([1, 2], []), ([1], ["missing session"])):
                scan.return_value = dict(pairs=groups, issues=issues)
                with self.assertRaisesRegex(ValueError, "Review the paired"):
                    _pair(None, "pair", {}, self.days)
            scan.return_value = dict(pairs=[1], issues=[])
            with self.assertRaisesRegex(ValueError, "Missing paired"):
                _pair(None, "pair", {}, self.days)
            files["another.zip"] = b"extra"
            with self.assertRaisesRegex(ValueError, "exactly two"):
                _pair(None, "pair", {}, self.days)

    def test_all_reinvestment_paths_and_drawdown_bound(self):
        left = dict(zip(self.days, [83, 96, 190, 122, 120]))
        right = dict(zip(self.days, [86, 94, 170, 125, 121]))
        cash = dict(zip(self.days[2:], [5, 1, 3]))
        paths, losses = [], []
        for quotes in product(*zip(left.values(), right.values())):
            marks = [F(1)]
            for i, day in enumerate(self.days[1:], start=1):
                split = F(1, 2) if i == 2 else 1
                marks.append(marks[-1] * split * F(quotes[i] + cash.get(day, 0), quotes[i - 1]))
            paths.append(marks)
            losses.append(max(1 - v / max(marks[:i+1]) for i, v in enumerate(marks)))
        ratios = list(widths(self.days, left, right, cash))
        self.assertEqual(ratios, [max(values) / min(values) for values in zip(*paths)])
        report = _summary(self.days, ratios)
        self.assertGreaterEqual(F(report["drawdown_change_bound_bp"]), 10000 * (max(losses) - min(losses)))
        width = F(_drawdown_width(self.days, left, right, cash, {self.days[2]: F(1, 2)}))
        self.assertGreaterEqual(width, 10000 * (max(losses) - min(losses)))
        self.assertLess(width, F(report["drawdown_change_bound_bp"]))
        self.assertEqual(report["terminal_relative_bp"], _bp(ratios[-1] - 1))

    def test_disputed_intermediate_mark_cannot_move_a_later_deeper_loss(self):
        left = dict(zip(self.days, [100, 96, 150, 75, 85]))
        right = dict(left)
        right[self.days[1]] = 80
        self.assertEqual(_drawdown_width(self.days, left, right, {}, {}), "0.000000")
        right[self.days[3]] = 90
        self.assertEqual(_drawdown_width(self.days, left, right, {}, {}), "666.666667")

    def test_price_only_gap_cancels_but_reinvestment_gap_persists(self):
        base = dict.fromkeys(self.days, 100)
        changed = dict(base)
        changed[self.days[2]] = 200
        self.assertEqual(list(widths(self.days, base, changed, {})), [1, 1, 2, 1, 1])
        self.assertEqual(list(widths(self.days, base, changed, {self.days[2]: 1})),
                         [1, 1, F(201, 101), F(202, 201), F(202, 201)])
        self.assertEqual(_bp(F(1, 10**14)), "0.000001")
        self.assertEqual(_bp(F(1, 10**4)), "1.000000")

    def test_simultaneous_split_cash_and_unavailable_adjustments(self):
        a, b = self.days[:2]
        rows = [dict(date=a, close="100"), dict(date=b, close="198")]
        self.assertIsNone(_adjustments(rows, {b: 4}, {b: F(1, 2)}))
        rows[0]["adjusted_close"] = "196"
        with self.assertRaises(ValueError):
            _adjustments(rows, {b: 4}, {b: F(1, 2)})
        rows[1]["adjusted_close"] = "198"
        result = _adjustments(rows, {b: 4}, {b: F(1, 2)})
        self.assertEqual(result["worst_backward_gap_bp"], "0.000000")
        self.assertEqual(result["worst_reinvested_gap_bp"], "2.040817")
        with self.assertRaises(ValueError):
            _adjustments(rows, {b: 200}, {b: F(1, 2)})

    def test_offsetting_quote_and_missing_cash_with_split(self):
        primary = [dict(date=d, close="100") for d in self.days]
        reference = [dict(r) for r in primary]
        a, b = self.days[:2]
        primary[1]["close"] = "51"
        reference[1]["close"] = "50"
        dividend = {b: F("1.01")}
        _, report = _fund(self.days, primary, reference, dividend, dividend, {}, {b: F(2)})
        self.assertEqual(report["conditional_daily_effects"][b],
                         dict(price_path_with_common_cash_bp="200.000000", omit_cash_on_primary_bp="-202.000000",
                              primary_without_cash_minus_reference_with_cash_bp="-2.000000"))
        for bad in ({a: 2}, {b: 0}, {b: -1}):
            with self.assertRaises(ValueError):
                _fund(self.days, primary, reference, dividend, dividend, {}, bad)
        for bad in ({b: 0}, {b: -1}):
            with self.assertRaises(ValueError):
                _fund(self.days, primary, reference, dividend, bad, {})

    def test_cash_diagnostics_and_rejection_of_partial_price_paths(self):
        rows = [dict(date=d, close="100") for d in self.days]
        cash = {self.days[2]: F("0.1")}
        _, result = _fund(self.days, rows, rows, cash, cash, {})
        self.assertEqual(result["staged_missing_cash_if_omitted_bp"], {self.days[2]: "10.000000"})
        self.assertEqual(result["vendor_cash_only_relative_bp"], "0.000000")
        self.assertIsNone(result["conditional_price_bounds"]["peak_date"])
        for bad in (rows[1:], rows[::-1], rows + rows[-1:]):
            with self.assertRaises(ValueError):
                _fund(self.days, rows, bad, cash, cash, cash)
        for bad in ({self.days[0]: 1}, {self.days[1]: -1}, {"2026-01-10": 1}):
            with self.assertRaises(ValueError):
                _fund(self.days, rows, rows, bad, bad, bad)
        with self.assertRaises(ValueError):
            _fund(self.days, rows, rows, cash, {}, cash)
