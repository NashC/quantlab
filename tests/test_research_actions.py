"""Independent share accounting for a selected window of invented prices."""

import unittest
from datetime import date
from decimal import Decimal, Inexact, localcontext
from fractions import Fraction

from quantlab.calendar import xnys
from quantlab.history_events import _Ledger
from quantlab.research_actions import decimal_text, growth, reconstruct

START, EX, NEXT, END = DAYS = ["2007-05-30", "2007-05-31", "2007-06-01", "2007-06-04"]


def prices(raw, adjusted=None, days=DAYS):
    adjusted = raw if adjusted is None else adjusted
    return [dict(date=day, open=c, high=c, low=c, close=c, adjusted_close=a, volume="1")
            for day, c, a in zip(days[:len(raw)], raw, adjusted, strict=True)]


def evidence(cash=None, splits=None, days=DAYS):
    return dict(dividends=_Ledger(days[0], days[-1], "a" * 64, cash or {}),
                splits=_Ledger(days[0], days[-1], "b" * 64, splits or {}))


def reference(cash=None, splits=None):
    return dict(actions="EODHD reported", dividends=[dict(date=d, amount=c) for d, c in (cash or {}).items()],
                splits=[dict(date=d, ratio=r) for d, r in (splits or {}).items()])


class ResearchActionTests(unittest.TestCase):
    def test_reinvest_on_new_share_basis_and_ignore_opening_distribution(self):
        ledgers = evidence({START: "4", EX: "2", NEXT: "1"}, {EX: "0.5"})
        bars = prices(["100", "198", "197", "216.7"], ["197", "197", "197", "216.7"])
        with localcontext() as ctx:
            ctx.prec = 6
            ctx.traps[Inexact] = True
            result = reconstruct("IEF", bars, ledgers)
        self.assertEqual(result["blockers"], [])
        rows = result["rows"]
        self.assertEqual([r["total_index"] for r in rows], ["1", "1", "1", "1.1"])
        self.assertEqual([r["total_return"] for r in rows], [None, "0", "0", "0.1"])
        self.assertEqual([r["cash"] for r in rows], [None, "2", "1", "0"])
        self.assertEqual([r["split"] for r in rows], [None, "0.5", "1", "1"])

    def test_exact_single_rounding_for_many_digit_growth(self):
        self.assertEqual(growth("99", "50", "1", "2"), Fraction(102, 99))
        self.assertEqual(decimal_text(Fraction(1, 3)), "0." + "3" * 50)
        bars = prices(["99", "100", "99"])
        rows = reconstruct("IEF", bars, evidence())["rows"]
        self.assertEqual(rows[1]["total_return"], decimal_text(Fraction(1, 99)))
        self.assertEqual(rows[2]["total_index"], "1")

    def test_missing_price_is_not_bridged(self):
        bars = prices(["100", "102", "103"], days=[START, NEXT, END])
        report = reconstruct("SPY", bars, evidence())
        self.assertTrue(report["blockers"])
        self.assertEqual(report["diagnostics"]["missing_intervals"]["raw_pair"], 2)
        self.assertIsNone(report["rows"][1]["total_return"])
        self.assertIsNotNone(report["rows"][2]["total_return"])
        self.assertIsNone(report["rows"][2]["total_index"])

    def test_missing_adjusted_bar_cannot_supply_vendor_comparison(self):
        bars = prices(["100"] * 3, ["100", None, "100"])
        report = reconstruct("SPY", bars, evidence())
        self.assertTrue(report["blockers"])
        self.assertEqual(report["diagnostics"]["compared"], 0)
        self.assertEqual(report["rows"][-1]["total_index"], "1")

    def test_unsupported_terms_and_provisional_action_stop_growth(self):
        bars = prices(["100"] * 3)
        ledgers = evidence()
        del ledgers["splits"]
        report = reconstruct("IEF", bars, ledgers, reported=reference())
        self.assertTrue(report["blockers"])
        self.assertIsNone(report["rows"][1]["split"])
        self.assertIsNone(report["rows"][2]["total_return"])
        self.assertIsNone(report["rows"][2]["total_index"])
        ledgers = evidence()
        ledgers["dividends"] = _Ledger(START, NEXT, "c" * 64, {EX: "1"}, review=True,
                                       documents=("d" * 64,), scheduled_dates=(EX,))
        report = reconstruct("IEF", bars, ledgers)
        self.assertTrue(report["blockers"])
        self.assertIsNone(report["rows"][1]["cash"])
        self.assertEqual(report["rows"][2]["total_return"], "0")
        self.assertIsNone(report["rows"][2]["total_index"])

    def test_split_phantom_and_known_omission_both_block(self):
        days = ["2017-11-29", "2017-11-30"]
        bars = prices(["100", "100"], days=days)
        result = reconstruct("BIL", bars, evidence(days=days))
        self.assertTrue(result["blockers"])
        self.assertIsNone(result["rows"][1]["split"])
        self.assertIsNone(result["rows"][1]["total_index"])
        result = reconstruct("SPY", bars, evidence(days=days), reported=reference(splits={days[1]: "2"}))
        self.assertIn("2017-11-30 split_mismatch", result["blockers"])

    def test_cash_rounding_preserves_independent_terms_and_audit(self):
        bars = prices(["100", "99"], ["99", "99"])
        for amount, allowed in [("1.000005", True), ("1.000006", False)]:
            report = reconstruct("IEF", bars, evidence({EX: amount}), reported=reference({EX: "1.00000"}))
            self.assertEqual(report["rows"][1]["cash"], amount)
            self.assertEqual(bool(report["blockers"]), not allowed)
            if allowed:
                self.assertTrue(report["warnings"])
                self.assertEqual(report["diagnostics"]["rounding_abs_sum_bp"], "0.0005")
                self.assertEqual(report["diagnostics"]["events"][EX]["cash_sensitivity_bp"], "-0.0005")
        missing = reconstruct("IEF", bars, evidence({EX: "1"}), reported=reference())
        self.assertIn(EX + " dividend_mismatch", missing["blockers"])

    def test_cash_precision_keeps_ties_visible_in_both_directions(self):
        bars = prices(["100", "99.95"], ["99.95", "99.95"])
        for reported, amount, allowed in [
            ("0.05", "0.050001", True),
            ("0.05000", "0.050001", True),
            ("0.05000", "0.050005", True),
            ("0.05001", "0.050005", True),
            ("0.050000", "0.050001", False),  # six places printed on both sides
            ("0.05", "0.050006", False),
        ]:
            with self.subTest(reported=reported, amount=amount):
                result = reconstruct("BIL", bars, evidence({EX: amount}), reported=reference({EX: reported}))
                self.assertEqual(bool(result["blockers"]), not allowed)
                self.assertEqual(bool(result["warnings"]), allowed)
        # Even half of the final printed digit can exceed the daily sensitivity limit.
        result = reconstruct("BIL", prices(["4", "3.95"], ["3.95"] * 2), evidence({EX: "0.050005"}),
                             reported=reference({EX: "0.05"}))
        self.assertIn(EX + " dividend_mismatch", result["blockers"])

    def test_rounding_budget_uses_absolute_sum_even_if_signs_cancel(self):
        start, through = date(2023, 1, 3), date(2023, 6, 30)
        days = [d.date().isoformat() for d in xnys(start, through).sessions_in_range(start, through)][:102]
        raw = [str(5 + Decimal("0.000015") * i) for i in reversed(range(len(days)))]
        bars = prices(raw, ["5"] * len(days), days)
        events = evidence(dict.fromkeys(days[1:], "0.000015"), days=days)
        reported = reference({day: "0.00001" if i % 2 else "0.00002" for i, day in enumerate(days[1:])})
        self.assertEqual(reconstruct("BIL", bars[:-1], events, reported=reported)["blockers"], [])
        result = reconstruct("BIL", bars, events, reported=reported)
        self.assertEqual(result["blockers"], ["Sum of absolute rounding effects exceeds 1 bp"])

    def test_cash_discount_factor_warning_does_not_obscure_economic_return(self):
        bars = prices(["100", "99"], ["90", "99"])
        # A 1.10 growth factor is consistent with 11 USD cash per share.
        result = reconstruct("SPY", bars, evidence({EX: "11"}))
        self.assertEqual(result["blockers"], [])
        self.assertIn("backward cash discount", result["warnings"][0])
        self.assertEqual(result["rows"][1]["total_return"], "0.1")

    def test_vendor_compounding_drift_can_reverse_before_cutoff(self):
        bars = prices(["100"] * 4, ["100", "100.007", "100.012", "100.003"])
        result = reconstruct("SPY", bars, evidence())
        self.assertTrue(result["blockers"])
        self.assertEqual(result["diagnostics"]["daily_gaps_over_one_bp"], [])
        self.assertEqual(result["diagnostics"]["peak_relative_gap"]["date"], NEXT)

    def test_exact_boundary_and_price_only_discrepancy(self):
        for value, exceeds in [("100.01", False), ("100.01000000000000001", True)]:
            result = reconstruct("SPY", prices(["100", "100"], ["100", value]), evidence())
            self.assertEqual(bool(result["blockers"]), exceeds)
        result = reconstruct("SPY", prices(["100", "99"]), evidence({EX: "1"}))
        self.assertTrue(result["blockers"])
        self.assertEqual(result["rows"][1]["total_index"], "1")
        self.assertEqual(result["diagnostics"]["daily_gaps_over_one_bp"], [EX])

    def test_invalid_bars_and_unusable_scope(self):
        for bars in ([], prices(["100"]), prices(["100", "100"], days=[NEXT, "2007-06-02"])):
            self.assertTrue(reconstruct("IEF", bars, evidence())["blockers"])
        for bars in (prices(["100", "100"], days=[EX, EX]), prices(["100", "0"])):
            with self.assertRaises(ValueError):
                reconstruct("IEF", bars, evidence())

    def test_partial_endpoint_silence_only_conflicts_within_its_own_span(self):
        bars = prices(["100", "99", "99"], ["99", "99", "99"])
        reported = dict(reference(), actions="missing")
        for first, blocked in [(EX, True), (NEXT, False)]:
            windows = dict(dividends=dict(first=first, through=END), splits=None)
            result = reconstruct("SPY", bars, evidence({EX: "1"}), reported=reported, reported_windows=windows)
            self.assertEqual(bool(result["blockers"]), blocked)
