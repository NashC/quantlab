"""P30 trend windows, corporate actions and exact target checks."""

from datetime import date
from decimal import Decimal as D, ROUND_DOWN, localcontext
import unittest
from unittest.mock import patch

from quantlab import dynamic_trend, explore
from quantlab.explore_multi import UNIVERSE


class DynamicTrendTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.days = explore.sessions_for(date(2007, 7, 2), date(2007, 12, 31))

    def window(self, n=126):
        return {symbol: [dict(date=day, close="100", cash="0", split="1", total_index="2")
                         for day in self.days[-n-1:]] for symbol in UNIVERSE}

    def test_strict_positive_and_cash_residual(self):
        for n in (126, 63):
            window = self.window(n)
            window["SPY"][0].update(cash="2", split="1")
            for close, level, weight in (("100", "2", 0), ("99", "1.98", 0), ("101", "2.02", D(".8"))):
                window["SPY"][-1].update(close=close, total_index=level)
                with localcontext(prec=2, rounding=ROUND_DOWN):
                    result = dynamic_trend.signal(window, n)
                self.assertEqual(D(result["statistic"]), D(close) / 100 - 1)
                expected = dict.fromkeys(UNIVERSE, 0)
                expected.update(SPY=weight, BIL=1-weight)
                self.assertEqual({s: D(v) for s, v in result["weights"].items()}, expected)

    def test_split_and_distribution_change_price_only_conclusion(self):
        window = self.window()
        window["SPY"][-2].update(close="50", split="2")
        window["SPY"][-1].update(close="49", cash="2", total_index="2.04")
        result = dynamic_trend.signal(window, 126)
        self.assertEqual(D(result["statistic"]), D(".02"))
        self.assertEqual(D(result["weights"]["SPY"]), D(".8"))
        with patch.dict(window["SPY"][-1], cash="0"), self.assertRaisesRegex(ValueError, "trend interval"):
            dynamic_trend.signal(window, 126)

    def test_corrupt_signal_or_target(self):
        window = self.window()
        for output in ((D(".02"), D(0)), (D(0), D(".8"))):
            with patch.object(dynamic_trend.strategy_rules, "signal", return_value=output), self.assertRaises(ValueError):
                dynamic_trend.signal(window, 126)

    def test_incomplete_or_misaligned_window(self):
        window = self.window()
        for n in (True, 126.0, 125, 63):
            with self.assertRaises(ValueError):
                dynamic_trend.signal(window, n)
        for changes in (dict(total_index="2.001"), dict(close="0"), dict(date=self.days[0]), dict(cash=None)):
            with patch.dict(window["SPY"][12], changes), self.assertRaises(ValueError):
                dynamic_trend.signal(window, 126)
        with patch.dict(window["EFA"][2], date=self.days[0]), self.assertRaises(ValueError):
            dynamic_trend.signal(window, 126)
        del window["BIL"]
        with self.assertRaises(ValueError):
            dynamic_trend.signal(window, 126)
