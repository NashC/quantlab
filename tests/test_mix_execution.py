from decimal import Decimal as D
import unittest
from unittest.mock import patch

from quantlab import mix_execution as execution


class MixExecutionTests(unittest.TestCase):
    def setUp(self):
        self.panel = dict.fromkeys(["BIL", *(str(k) for k in range(18))])
        self.schedules = {k: {"target": k} for k in execution.NAMES}
        self.engine = self.enterContext(patch.object(execution, "Engine"))
        self.engine.return_value.ledger.side_effect = self.ledger
        self.days = [f"{y}-12-30" for y in range(2010, 2026)]
        self.enterContext(patch.object(execution.chrono_metrics.history_accounts, "sessions",
                                       return_value=self.days))

    def ledger(self, schedule, bp, mode):
        rows = []
        for i, day in enumerate(self.days):
            trade = 2000 if not i else 1000 if i == (2 if mode == "delay" else 1) else 0
            fee = D(trade) * bp / 10000
            rows.append(dict(date=day, wealth_usd="10000", wealth_before_costs_usd=str(10000+fee),
                             cost_usd=str(fee), traded_usd=str(trade), turnover=str(D(trade)/(10000+fee)), net_return="0",
                             sleeves={"BIL":dict(weight="1" if not i else ".3" if i <= 5 else ".6")}))
        return rows

    def test_pooled_costs_and_realized_weights(self):
        # This fixture offsets trades with gross gains and isolates scored costs.
        with patch.object(execution.chrono_audit, "periods", wraps=execution.chrono_audit.periods) as check:
            accounts, changes = execution.evaluate(self.panel, self.schedules)
            self.assertEqual(check.call_count, 27)
        self.engine.assert_called_once_with(self.panel, universe=self.panel.keys())
        self.assertEqual(accounts.keys(), self.schedules.keys())
        for name, cases in accounts.items():
            self.assertEqual(changes[name], [D(0)]*15)
            self.assertEqual(set(cases), {"monthly","cost15","delay"})
            self.assertEqual(len({row["ledger_sha256"] for row in cases.values()}), 3)
            for case, row in cases.items():
                self.assertEqual(D(row["mean_bil"]), D(".5"))
                self.assertEqual(D(row["cost_usd"]), D("1.5" if case == "cost15" else ".5"))

    def test_invalid_scope(self):
        with self.assertRaisesRegex(ValueError, "shared BIL"):
            execution.evaluate(dict(self.panel, EXTRA=[]), self.schedules)
        with self.assertRaisesRegex(ValueError, "nine"):
            execution.evaluate(self.panel, {})
        self.engine.assert_not_called()
