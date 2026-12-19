"""Verify the cost grid and continuity with the matched benchmark study."""

from decimal import Decimal as D
import unittest
from unittest.mock import patch

from quantlab import friction_execution, history_accounts, matched_execution, mix_execution


class FrictionExecutionTests(unittest.TestCase):
    def setUp(self):
        self.schedules = {n: {"name": n} for n in ("mix", "bills", "fixed")}
        self.engine = self.enterContext(patch.object(mix_execution, "Engine"))
        self.days = [f"{y}-12-30" for y in range(2010, 2026)]
        self.enterContext(patch.object(history_accounts, "sessions", return_value=self.days))
        self.engine.return_value.ledger.side_effect = self.ledger

    def ledger(self, schedule, bp, mode):
        # Gross gains offset fees. The first large transaction precedes scoring.
        rows = []
        for i, day in enumerate(self.days):
            trade = 5000 if not i else 100 if mode == "quarterly" else 300
            fee = D(trade) * bp / 10000
            rows.append(dict(date=day, wealth_usd="10000", wealth_before_costs_usd=str(10000+fee),
                             cost_usd=str(fee), traded_usd=str(trade), turnover=str(D(trade)/(10000+fee)),
                             net_return="0", sleeves={"BIL": dict(weight=".3" if i else "1")}))
        return rows

    def test_costs_and_previous_monthly_results(self):
        for count in (9, 18):
            panel = dict.fromkeys(["BIL", *range(count)])
            previous = matched_execution.evaluate(panel, dict(self.schedules, equal={}, risk={}))
            self.engine.reset_mock()
            accounts = friction_execution.evaluate(panel, self.schedules)
            self.assertEqual(self.engine.return_value.ledger.call_count, 18)
            self.assertEqual(accounts.keys(), self.schedules.keys())
            for name, cases in accounts.items():
                self.assertEqual(cases["monthly5"], previous[name]["monthly"])
                self.assertEqual(cases["monthly15"], previous[name]["cost15"])
                self.assertEqual(len(cases), 6)
                for mode, trade in (("monthly", 300), ("quarterly", 100)):
                    for bp in (5, 15, 30):
                        row = cases[f"{mode}{bp}"]
                        self.assertEqual(D(row["cost_usd"]), D(15 * trade * bp) / 10000)
                        self.assertEqual(D(row["mean_bil"]), D(".3"))

    def test_invalid_scope(self):
        for panel in (dict.fromkeys(range(10)), {"BIL": []}):
            with self.assertRaisesRegex(ValueError, "plus BIL"):
                friction_execution.evaluate(panel, self.schedules)
        with self.assertRaisesRegex(ValueError, "controls"):
            friction_execution.evaluate(dict.fromkeys(["BIL", *range(9)]), dict(self.schedules, risk={}))
        self.engine.assert_not_called()
