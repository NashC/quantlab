from datetime import date
from decimal import Decimal as D
import unittest
from unittest.mock import patch

from quantlab import explore, exposure_cases, momentum_cases, strategy_walk
from test_strategy_walk import fixture


class ExposureCasesTests(unittest.TestCase):
    def setUp(self):
        days = explore.sessions_for(date(2015, 12, 31), date(2017, 3, 31))
        self.enterContext(patch.object(strategy_walk, "sessions", return_value=days))
        self.panel = fixture(days)
        self.panel["QQQ"] = self.panel.pop("SPY")
        self.targets, self.baseline = momentum_cases.evaluate(self.panel, "QQQ")

    def test_replicate_and_delay(self):
        for lag, feb in [(0, "2017-02-01"), (1, "2017-02-02"), (5, "2017-02-08")]:
            for fee in ("5", "15"):
                orders, accounts = exposure_cases.evaluate(self.panel, "QQQ", self.targets, fee, lag)
                if lag == 0:
                    for k in ("strategy", "monthly"):
                        self.assertEqual(accounts[k], self.baseline[fee][k])
                for label, weights in orders.items():
                    self.assertEqual(list(weights)[:2], ["2017-01-03", feb])
                    self.assertEqual([r["date"] for r in accounts[label] if r["action"] != "hold"],
                                     list(weights))
                self.assertEqual(list(orders["strategy"].values()), list(self.targets.values()))
                self.assertEqual(len(set(orders["matched"].values())), 1)

                def actual(label):
                    rows = accounts[label][:-1]
                    return sum(D(r["sleeves"]["QQQ"]["after_usd"]) / D(r["wealth_usd"])
                               for r in rows) / len(rows)

                self.assertLess(abs(actual("strategy") - actual("matched")), D("1e-10"))
                if lag:
                    self.assertNotEqual(actual("strategy"), orders["matched"]["2017-01-03"])

    def test_fixed_and_invalid(self):
        for value in (D(0), D(".8")):
            self.assertEqual(exposure_cases._match([], "QQQ", {"a": value}), value)
        for fee, lag in [("0", 0), ("5", True), ("15", -1)]:
            with self.assertRaises(ValueError):
                exposure_cases.evaluate(self.panel, "QQQ", self.targets, fee, lag)
        self.targets["2017-01-03"] = D(0)
        with self.assertRaisesRegex(ValueError, "targets"):
            exposure_cases.evaluate(self.panel, "QQQ", self.targets, "5", 1)
