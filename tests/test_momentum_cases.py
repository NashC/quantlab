"""P56.2–3 reproduce the P19 reference and check transferred trades."""

from datetime import date
from decimal import Decimal as D
import unittest
from unittest.mock import patch

from quantlab import explore, momentum_cases, strategy_walk
from test_strategy_walk import fixture


class MomentumCasesTests(unittest.TestCase):
    def setUp(self):
        self.days = explore.sessions_for(date(2015, 12, 31), date(2017, 3, 31))
        self.enterContext(patch.object(strategy_walk, "sessions", return_value=self.days))
        self.panel = fixture(self.days)

    def test_reference_ledgers(self):
        original = strategy_walk.evaluate(self.panel, strategy_walk.policy("momentum", "a"*64))
        _, accounts = momentum_cases.evaluate(self.panel, "SPY")
        for name, rows in original["ledgers"].items():
            self.assertEqual(rows, accounts["5"][name])

    def test_transferred_entry_signal_and_drift(self):
        self.panel["QQQ"] = self.panel.pop("SPY")
        targets, accounts = momentum_cases.evaluate(self.panel, "QQQ")
        self.assertEqual(targets, {"2017-01-03": D(".8"), "2017-02-01": D(0), "2017-03-01": D(0)})
        for fee in ("5", "15"):
            ledgers = accounts[fee]
            row = {r["date"]:r for r in ledgers["strategy"]}["2017-02-01"]
            self.assertAlmostEqual(D(row["gross_return"]), D("-.4"))
            self.assertEqual(D(row["sleeves"]["QQQ"]["weight"]), 0)
            self.assertAlmostEqual(D(ledgers["monthly"][-1]["sleeves"]["QQQ"]["weight"]), D(".8"))
            self.assertLess(D(ledgers["benchmark"][-1]["sleeves"]["QQQ"]["weight"]), D(".8"))
        self.assertGreater(D(accounts["15"]["strategy"][0]["cost_usd"]),
                           D(accounts["5"]["strategy"][0]["cost_usd"]))

        # Raise QQQ at the February fill. The March decision can change, February cannot.
        for row in self.panel["QQQ"]:
            if row["date"] >= "2017-02-01":
                row.update(close="200", total_index="2", total_return="1" if row["date"] == "2017-02-01" else "0")
        changed, _ = momentum_cases.evaluate(self.panel, "QQQ")
        self.assertEqual(changed["2017-02-01"], D(0))
        self.assertEqual(changed["2017-03-01"], D(".8"))

    def test_reject_wrong_basket_or_missing_warmup(self):
        with self.assertRaises(ValueError):
            momentum_cases.evaluate(self.panel, "BIL")
        self.panel["BIL"].pop(0)
        with self.assertRaises(ValueError):
            momentum_cases.evaluate(self.panel, "SPY")
