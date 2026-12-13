"""Hand-reconciled daily prices and events, independent of the import pipeline."""

import json
import unittest
from decimal import ROUND_UP, Decimal, Inexact, localcontext
from fractions import Fraction

from quantlab.history_validation import validate_history

A, B, C, D = "2024-01-12", "2024-01-16", "2024-01-17", "2024-01-18"


def bar(day, close="100", adjusted="50"):
    return dict(date=day, open=close, high=close, low=close, close=close,
                adjusted_close=adjusted, volume="100.5")


def reasons(result):
    return [(f["date"], f["reason"]) for f in result["flags"]]


class HistoryValidationTests(unittest.TestCase):
    def test_simultaneous_actions_reverse_split_holiday_and_rebased_closes(self):
        # 1 share worth $200 becomes two worth $99 each plus $2 cash.
        # The next reverse split undoes the share count, then prices rise 5%.
        bars = (bar(A, "200"), bar(B, "99"), bar(C, "198"), bar(D, "207.90", "52.5"))
        dividends = (dict(date=B, amount="1"),)
        splits = (dict(date=B, ratio="2"), dict(date=C, ratio=".5"))
        result = validate_history(bars, dividends, splits)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual((result["dividends"], result["splits"], result["returns_checked"]), (1, 2, 3))
        for field in ("max_return_gap_bp", "max_factor_gap_bp"):
            self.assertEqual(Decimal(result[field]), 0)
        self.assertEqual(json.loads(json.dumps(result)), result)
        omitted = validate_history(bars, (), splits)
        self.assertEqual(reasons(omitted), [(B, "return_gap"), (B, "factor_gap")])
        self.assertEqual(Decimal(omitted["max_return_gap_bp"]), 100)
        inverted = validate_history(bars, dividends, (splits[0], dict(date=C, ratio="2")))
        self.assertEqual(reasons(inverted), [(C, "return_gap"), (C, "large_move"), (C, "factor_gap")])

    def test_factor_convention_is_separate_from_economic_return(self):
        # $100 becomes $101 plus $1. Economic return 2%, backward adjusted 101/99 - 1.
        div = (dict(date=B, amount="1"),)
        economic = validate_history((bar(A, "100", "100"), bar(B, "101", "102")), div, ())
        backward = validate_history((bar(A, "100", "99"), bar(B, "101", "101")), div, ())
        self.assertEqual(reasons(economic), [(B, "factor_gap")])
        self.assertEqual(reasons(backward), [(B, "return_gap")])
        self.assertAlmostEqual(float(backward["max_return_gap_bp"]), 200 / 99)
        invalid = validate_history((bar(A), bar(B)), (dict(date=B, amount="100"),), ())
        self.assertIn((B, "nonpositive_factor"), reasons(invalid))
        self.assertIsNone(invalid["max_factor_gap_bp"])

    def test_exact_thresholds_and_tiny_excess(self):
        # Return exactly one bp higher than raw, inverse factor slightly below.
        with localcontext(prec=5):
            exact = validate_history((bar(A, adjusted="3"), bar(B, adjusted="3.0003")), (), ())
            above = validate_history((bar(A, adjusted="3"), bar(B, adjusted="3.0003000000000001")), (), ())
            reverse = validate_history((bar(A, adjusted="3.0003"), bar(B, adjusted="3")), (), ())
        self.assertEqual((exact["status"], reverse["status"]), ("PASS", "PASS"))
        self.assertEqual(Decimal(exact["max_return_gap_bp"]), 1)
        self.assertEqual(Decimal(reverse["max_factor_gap_bp"]), 1)
        self.assertEqual(reasons(above), [(B, "return_gap")])
        self.assertEqual(above["status"], "REVIEW")

    def test_replay_ignores_caller_decimal_context(self):
        bars = (bar(A, "97", "33"), bar(B, "94", "34"))
        cash = (dict(date=B, amount=".71"),)
        expected = validate_history(bars, cash, ())
        with localcontext(prec=3, rounding=ROUND_UP, Emin=-2, Emax=2) as context:
            context.traps[Inexact] = True
            self.assertEqual(validate_history(bars, cash, ()), expected)
            self.assertTrue(context.traps[Inexact])

    def test_report_preserves_which_side_of_one_bp(self):
        for value, breach in (("1.00009999999999999999999999999999999", False),
                              ("1.00010000000000000000000000000000001", True)):
            for kind, pair in (("return", ("1", value)), ("factor", (value, "1"))):
                with self.subTest(kind=kind, value=value):
                    result = validate_history((bar(A, adjusted=pair[0]), bar(B, adjusted=pair[1])), (), ())
                    maximum = Decimal(result[f"max_{kind}_gap_bp"])
                    self.assertNotEqual(maximum, 1)
                    self.assertEqual(maximum > 1, breach)
                    self.assertEqual(reasons(result), [(B, f"{kind}_gap")] if breach else [])
                    if breach:
                        self.assertEqual(Decimal(result["flags"][0]["gap_bp"]), maximum)

    def test_events_agree_with_exact_rational_cash_and_share_values(self):
        # One old share becomes s shares. Cash is in new-share dollars.
        for ratio, amount, price, adjusted in (
            ("1.5", ".01", "62.57", "58.67"),
            (".125", ".00625", "805.77", "60.004"),
            ("2", ".125", "49.875", "60.006"),
            ("2", ".125", "49.875", "60.006000000000000000000000000000001"),
        ):
            with self.subTest(ratio=ratio, adjusted=adjusted):
                s, d, p, a = map(Fraction, (ratio, amount, price, adjusted))
                gross = a / 60
                cash_gap = abs(gross - s * (p + d) / 100) * 10000
                implied = Fraction(60, 100) / (a / p)
                factor_gap = abs(implied / (1 / s - d / 100) - 1) * 10000
                output = validate_history(
                    (bar(A, adjusted="60"), bar(B, price, adjusted)),
                    (dict(date=B, amount=amount),), (dict(date=B, ratio=ratio),),
                )
                for kind, gap in (("return", cash_gap), ("factor", factor_gap)):
                    self.assertEqual((B, f"{kind}_gap") in reasons(output), gap > 1)
                    self.assertAlmostEqual(float(output[f"max_{kind}_gap_bp"]), float(gap), places=11)

    def test_closed_date_action_is_unchecked_even_with_a_spurious_bar(self):
        holiday = "2024-01-15"
        result = validate_history((bar(A), bar(holiday), bar(B)), (dict(date=holiday, amount="1"),), ())
        self.assertEqual(result["returns_checked"], 1)
        self.assertEqual(reasons(result), [(holiday, "non_session"), (holiday, "action_on_non_session")])
        for day in ("0001-01-01", "2500-01-01", "9999-12-31"):
            with self.subTest(day=day), self.assertRaisesRegex(ValueError, "Unsupported historical date range"):
                validate_history((bar(day),), (), ())

    def test_consistent_large_move_still_needs_review(self):
        for price in ("70", "130", "50"):
            result = validate_history((bar(A, adjusted="100"), bar(B, price, price)), (), ())
            self.assertEqual(reasons(result), [(B, "large_move")])
            self.assertEqual(result["status"], "REVIEW")

    def test_do_not_bridge_missing_session_or_invent_prior_close(self):
        holiday = "2024-01-15"
        bars = (bar(A), bar(holiday), bar(C), bar(D))
        result = validate_history(bars, (dict(date=A, amount="1"), dict(date=C, amount="1")),
                                  (dict(date=B, ratio="2"), dict(date="2024-02-01", ratio=".5")))
        self.assertEqual(result["returns_checked"], 1)
        self.assertCountEqual(reasons(result), [
            (holiday, "non_session"), (B, "missing_session"), (B, "action_without_bar"),
            ("2024-02-01", "action_without_bar"), (A, "action_without_prior_close"),
            (C, "action_without_prior_close"),
        ])
        single = validate_history((bar(A),), (), ())
        self.assertEqual(reasons(single), [(A, "no_adjacent_sessions")])
        self.assertEqual(single["status"], "REVIEW")
        self.assertIsNone(single["max_return_gap_bp"])

    def test_reject_ambiguous_or_malformed_inputs(self):
        bars = (bar(A), bar(B))
        div = dict(date=B, amount="1")
        split = dict(date=B, ratio="2")
        for rows, cash, splits in (
            ((), (), ()), (bars[::-1], (), ()), (bars * 2, (), ()),
            (bars, None, ()), (bars, (), None), (bars, [div, div], ()),
            (bars, (), [split, split]), (bars, [dict(div, amount="0")], ()),
            (bars, (), [dict(split, ratio="1.00")]), (bars, (), [dict(split, ratio="-1")]),
            ((bar("20240112"),), (), ()), ((dict(bar(A), high="99"),), (), ()),
            ((dict(bar(A), volume=0),), (), ()), ((dict(bar(A), open=True),), (), ()),
            ((dict(bar(A), extra="field"),), (), ()), (({},), (), ()),
            *(([bar(A, adjusted=value)], (), ()) for value in ("NaN", "1e999", "∞", "0", "1" * 39)),
        ):
            with self.subTest(rows=rows, cash=cash, splits=splits), self.assertRaises(ValueError):
                validate_history(rows, cash, splits)
