import unittest
from datetime import timedelta

from quantlab.world_trade_dates import RULES, classify


class TradingDatesTests(unittest.TestCase):
    def test_keeps_last_trading_day_and_excludes_later_bars(self):
        for rule in RULES:
            with self.subTest(rule=rule.code):
                self.assertIsNone(classify(rule.last_trade, rule))
                self.assertEqual(classify(rule.last_trade + timedelta(days=1), rule), "after_last_trade")

    def test_only_verified_start_date_excludes_earlier_bars(self):
        for rule in RULES:
            with self.subTest(rule=rule.code):
                if rule.first_trade is None:
                    self.assertIsNone(classify(rule.last_trade - timedelta(days=100), rule))
                else:
                    self.assertIsNone(classify(rule.first_trade, rule))
                    self.assertEqual(classify(rule.first_trade - timedelta(days=1), rule), "before_first_trade")
