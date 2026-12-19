from decimal import Decimal as D, localcontext
from math import log
import unittest

from quantlab import history_accounts, overlay_regimes


class OverlayRegimesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.days = history_accounts.sessions()
        cls.first = cls.days.index("2011-01-03")
        cls.count = len(cls.days) - cls.first

    def ledger(self, changes):
        wealth = D(10000)
        rows = []
        for i, day in enumerate(self.days):
            move = changes.get(i - self.first, "0")
            wealth *= 1 + D(move)
            rows.append(dict(date=day, net_return=str(D(move)), wealth_usd=str(wealth)))
        return rows

    def test_shock_only_classifies_next_126_sessions(self):
        # The control shock itself and the gain on day 127 both belong to up.
        control = self.ledger({0:"-.5"})
        strategy = self.ledger({-1:"1", 126:".25", 127:".5"})
        with localcontext(prec=4):
            result = overlay_regimes.evaluate(strategy, control)
        self.assertEqual(result["down"]["sessions"], 126)
        self.assertEqual(result["up"]["sessions"], self.count - 126)
        self.assertAlmostEqual(float(result["down"]["growth_gap"]), 2 * log(1.25))
        self.assertAlmostEqual(float(result["up"]["growth_gap"]), 252 * log(3) / (self.count - 126))

    def test_last_day_loss_cannot_change_label_and_ties_are_up(self):
        result = overlay_regimes.evaluate(self.ledger({}), self.ledger({self.count-1:"-0.2"}))
        self.assertEqual(result["down"], dict(sessions=0, growth_gap=None))
        self.assertEqual(result["up"]["sessions"], self.count)
        self.assertAlmostEqual(float(result["up"]["growth_gap"]), 252 * log(1.25) / self.count)

    def test_malformed_ledgers(self):
        rows = self.ledger({})
        for field, value in (("date","2020-01-01"), ("net_return","-0.2"), ("wealth_usd","0")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                overlay_regimes.evaluate(rows, [dict(rows[0], **{field:value}), *rows[1:]])
        with self.assertRaises(ValueError):
            overlay_regimes.evaluate(rows[1:], rows)
