"""Synthetic P30.2 volatility signals on month-end windows."""

from datetime import date
from decimal import Decimal as D, ROUND_DOWN, localcontext
import unittest
from unittest.mock import patch

from quantlab import dynamic_volatility as vol, explore


class DynamicVolatilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.days = explore.sessions_for(date(2024, 9, 3), date(2024, 12, 31))

    def window(self, n):
        return {s: [dict(date=day, total_index="5", close="100", cash="0", split="1")
                    for day in self.days[-n-1:]] for s in vol.UNIVERSE}

    def test_both_windows_include_first_and_last_intervals(self):
        for n in (63, 21):
            # One jump among n otherwise flat days gives sample variance r² / n.
            sigma = D(".30") * (D(252) / n).sqrt()
            expected = (D(".10") / sigma).quantize(D("1e-12"))
            for jump in (1, n):
                window = self.window(n)
                for row in window["SPY"][jump:]:
                    row.update(total_index="6.5", close="130")
                with localcontext(prec=4, rounding=ROUND_DOWN):
                    result = vol.signal(window, n)
                self.assertAlmostEqual(D(result["statistic"]), sigma, delta=D("1e-26"))
                weights = dict.fromkeys(vol.UNIVERSE, "0")
                weights.update(SPY=str(expected), BIL=str(1 - expected))
                self.assertEqual(result["weights"], weights)

    def test_split_distribution_and_tampering(self):
        window = self.window(63)
        rows = window["SPY"]
        rows[-2].update(close="50", split="2")
        rows[-1].update(close="50", cash="5", total_index="5.5")
        result = vol.signal(window, 63)
        self.assertEqual(D(result["statistic"]), D(".2"))
        self.assertEqual(result["weights"]["SPY"], "0.500000000000")
        for i, field in ((-2, "split"), (-1, "cash")):
            with patch.dict(rows[i], {field: "1"}), self.assertRaisesRegex(ValueError, "gross return"):
                vol.signal(window, 63)

    def test_cap_and_independent_validation(self):
        window = self.window(21)
        for i, row in enumerate(window["SPY"]):
            row.update(close=str(100 * 2**i), total_index=str(2**i))
        result = vol.signal(window, 21)
        self.assertEqual(D(result["statistic"]), 0)
        self.assertEqual(result["weights"]["SPY"], "0.800000000000")
        for invalid in ((D(".01"), D(".8")), (D(0), D(".7"))):
            with patch.object(vol.strategy_rules, "signal", return_value=invalid), self.assertRaises(ValueError):
                vol.signal(window, 21)
        # A constant price index is also riskless, but disagrees with the raw path.
        for row in window["SPY"]:
            row["total_index"] = "1"
        with self.assertRaisesRegex(ValueError, "gross return"):
            vol.signal(window, 21)

    def test_invalid_window(self):
        window = self.window(63)
        for n in (True, 63.0, 62, 21):
            with self.assertRaises(ValueError):
                vol.signal(window, n)
        with patch.dict(window["BIL"][0], date=window["SPY"][1]["date"]), self.assertRaises(ValueError):
            vol.signal(window, 63)
        for field in ("total_index", "close", "split", "cash"):
            with patch.dict(window["SPY"][1], {field: None}), self.assertRaises(ValueError):
                vol.signal(window, 63)
        del window["GLD"]
        with self.assertRaises(ValueError):
            vol.signal(window, 63)
