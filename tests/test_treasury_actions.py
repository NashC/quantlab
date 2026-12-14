"""Independent small adjustment chains for the retrospective Treasury review."""

import unittest
from fractions import Fraction as F

from quantlab.history_events import _Ledger
from quantlab.treasury_actions import _compare, _invert, _rebuild, _restore, _split_coverage


class TreasuryActionTests(unittest.TestCase):
    def setUp(self):
        self.days = ["2008-03-03", "2008-03-04", "2008-03-05", "2008-03-06"]
        self.ex, self.split = self.days[1:3]
        # The reverse split doubles the quoted price. The earlier dividend
        # was $1 on the old share and is $2 on the new basis.
        self.panel = dict(actions="EODHD reported",
                          dividends=[dict(date=self.ex, amount="1.001")],
                          splits=[dict(date=self.split, ratio="0.5")],
                          bars=[dict(date=d, close=p, adjusted_close=a) for d, (p, a) in zip(
                              self.days, [("50", "98"), ("49", "98"), ("98", "98"), ("99", "99")])])
        self.rows = {self.ex: dict(value="2", paymentDate=self.days[-1])}

    def compare(self):
        return _compare(self.days, self.panel, self.rows, {self.ex: F(1)}, {self.ex: self.days[0]})

    def test_actual_cash_path_reconstructed_without_certifying_payment(self):
        result = self.compare()
        self.assertEqual(result["cash_field_differences"], [self.ex])
        self.assertEqual(result["payment_issues"][self.ex]["reason"], "payment_before_ex_date")
        self.assertEqual(result["reconstruction"]["restored_value"]["outside"], 0)
        self.assertEqual(result["reconstruction"]["unadjusted_value"]["outside"], 1)
        self.assertEqual(result["events"][self.ex]["compatible"],
                         dict(issuer=True, restored_value=True, unadjusted_value=False))
        self.assertFalse(result["events"][self.ex]["zero_cash_compatible"])
        self.assertTrue(result["events"][self.split]["zero_cash_compatible"])
        self.assertFalse(result["events"][self.split]["no_action_compatible"])

    def test_later_splits_only_and_no_implicit_cash(self):
        rows = {d: dict(value="3") for d in self.days}
        self.assertEqual(list(reversed(_restore(rows, {self.ex: F(2), self.split: F(1, 3)}).values())),
                         [F(2), F(1), F(3), F(3)])
        self.rows.clear()
        with self.assertRaisesRegex(ValueError, "missing"):
            self.compare()

    def test_only_confirmed_split_sessions_reduce_the_issuer_gap(self):
        for provisional, count in ((False, 1), (True, 0)):
            ledger = _Ledger(self.split, self.split, "fixture", {self.split: "0.5"}, review=provisional)
            coverage = _split_coverage(self.days, {self.split: F(1, 2)}, ledger, "BIL")
            self.assertEqual(coverage["issuer_split_sessions"], count)
            self.assertEqual(sum(g["sessions"] for g in coverage["issuer_split_gaps"]), 3 - count)
            with self.assertRaisesRegex(ValueError, "Conflicting"):
                _split_coverage(self.days, {}, ledger, "BIL")

    def test_simultaneous_cash_and_split_use_the_new_share(self):
        quotes = [("a", F(100), F(49)), ("b", F(49), F(49))]
        cash, splits = {"b": F(1)}, {"b": F(2)}
        self.assertEqual(_rebuild(quotes, splits, cash)["outside"], 0)
        bounds = _invert(quotes, splits, dict(issuer=cash))["events"]["b"]
        self.assertTrue(bounds["compatible"]["issuer"])
        self.assertFalse(bounds["zero_cash_compatible"])

    def test_drift_inside_a_block_withholds_inversion(self):
        self.panel["bars"][-1]["adjusted_close"] = "99.0002"
        result = self.compare()
        self.assertEqual(result["inconsistent_blocks"], [dict(first=self.split, last=self.days[-1])])
        self.assertEqual(result["events"][self.split], dict(status="INCONSISTENT_ADJACENT_BLOCK"))
        self.assertEqual(result["reconstruction"]["issuer"]["last_outside"], self.days[-1])

    def test_rebuild_propagates_every_discount_to_the_opening_close(self):
        # 100 * 0.99 * 0.98 = 97.02, even if the middle quote is corrupt.
        quotes = [("a", F(100), F("97.02")), ("b", F(100), F(95)), ("c", F(100), F(100))]
        result = _rebuild(quotes, {}, {"b": F(1), "c": F(2)})
        self.assertEqual((result["outside"], result["first_outside"]), (1, "b"))
        with self.assertRaisesRegex(ValueError, "Nonpositive"):
            _rebuild(quotes, {}, {"b": F(100)})

    def test_rounding_tie_inclusive_breach_exact_and_non_grid_rejected(self):
        for gap, count in (("0.00005", 0), ("0.00005000000000000001", 1)):
            quotes = [("a", F(1) + F(gap), F(1))]
            self.assertEqual(_rebuild(quotes, {}, {})["outside"], count)
        with self.assertRaisesRegex(ValueError, "four-place"):
            _invert([("a", F(1), F("1.00001"))], {}, dict(issuer={}))

    def test_reject_incomplete_sessions_and_endpoint_coverage(self):
        self.panel["actions"] = "missing"
        with self.assertRaisesRegex(ValueError, "complete"):
            self.compare()
        self.panel["actions"] = "EODHD reported"
        self.panel["bars"].pop()
        with self.assertRaisesRegex(ValueError, "complete"):
            self.compare()
