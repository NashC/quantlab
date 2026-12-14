"""Independent conditional checks for rounded adjusted prices."""

import unittest
from fractions import Fraction as F

from quantlab.paired_actions import _compare


class PairedActionTests(unittest.TestCase):
    def setUp(self):
        self.days = ["a", "b", "c"]
        self.bars = [dict(date=d, close=p, adjusted_close=a) for d, p, a in
                     [("a", "100", "99"), ("b", "100", "99"), ("c", "99", "99")]]
        self.cash = {"b": F(2), "c": F(1)}

    def test_missing_row_explains_path_but_does_not_verify_payment(self):
        result = _compare(self.days, self.bars, self.cash, {"c": F(1)}, {})
        self.assertEqual(result["staged_missing"], ["b"])
        missing = result["cash_findings"]["b"]
        self.assertIsNone(missing["staged"])
        self.assertIsNone(missing["staged_compatible"])
        self.assertTrue(missing["supports_omitted_adjustment"])
        self.assertEqual(result["unchanged_factor_possible"], ["b"])
        self.assertEqual(result["issuer_cash_excluded"], ["b"])
        self.assertEqual(result["ratio_screen_with_issuer_cash"]["incompatible_sessions"], ["b"])
        self.assertEqual(result["reconstruction"]["staged_omitting_absent"]["outside"], 0)
        self.assertEqual(result["reconstruction"]["issuer"]["outside"], 1)

    def test_missing_row_is_inconclusive_when_staged_series_cannot_fit(self):
        result = _compare(self.days, self.bars, self.cash, {"c": F(2)}, {})
        missing, different = result["cash_findings"].values()
        self.assertFalse(missing["supports_omitted_adjustment"])
        self.assertEqual(different["staged"], "2")
        self.assertFalse(different["staged_compatible"])
        self.assertTrue(different["issuer_compatible"])

    def test_close_amounts_can_both_be_compatible(self):
        result = _compare(self.days, self.bars, {"c": F(1)}, {"c": F(1000001, 1000000)}, {})
        row = result["cash_findings"]["c"]
        self.assertTrue(row["issuer_compatible"])
        self.assertTrue(row["staged_compatible"])
        self.assertFalse(row["supports_omitted_adjustment"])

    def test_reverse_split_with_cash_and_unsplit_interval(self):
        # $100 * (2 - 2/100) * (1 - 1/198) = $197.
        self.bars = [dict(date=d, close=p, adjusted_close="197")
                     for d, p in zip(self.days, ["100", "198", "197"])]
        result = _compare(self.days, self.bars, self.cash, self.cash, {"b": F(1, 2)})
        self.assertEqual(result["reconstruction"]["issuer"]["outside"], 0)
        ratios = result["ratio_screen_with_issuer_cash"]
        self.assertEqual(ratios["incompatible_sessions"], [])
        self.assertEqual(ratios["assumed_unsplit_sessions"], 1)
        self.assertTrue(F(ratios["smallest_lower_ratio"]) < 1 < F(ratios["largest_upper_ratio"]))
        self.assertEqual(_compare(self.days, self.bars, self.cash, self.cash, {})[
            "ratio_screen_with_issuer_cash"]["incompatible_sessions"], ["b"])

    def test_inconsistent_block_is_not_negative_evidence(self):
        self.bars[0]["adjusted_close"] = "98"
        result = _compare(self.days, self.bars, {"c": F(1)}, {"c": F(1)}, {})
        self.assertEqual(result["inconsistent_blocks"], [dict(first="a", last="b")])
        self.assertEqual(result["issuer_cash_excluded"], [])
        self.assertEqual(result["events"]["c"]["status"], "INCONSISTENT_ADJACENT_BLOCK")

    def test_missing_series_or_extra_terms_fail_closed(self):
        for staged in ({}, {"b": F(-1)}, {"a": F(1)}, {"d": F(1)}):
            with self.assertRaises(ValueError):
                _compare(self.days, self.bars, self.cash, staged, {})
        with self.assertRaises(ValueError):
            _compare(self.days, self.bars[:-1], self.cash, self.cash, {})
