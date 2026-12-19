"""Matched accounts must use the same execution assumptions as the P38 mix."""

from decimal import Decimal as D
import unittest
from unittest.mock import call, patch

from quantlab import history_accounts, matched_execution, mix_execution


class MatchedExecutionTests(unittest.TestCase):
    def setUp(self):
        self.panel = dict.fromkeys(["BIL", *(str(k) for k in range(9))])
        self.schedules = {name: {"target": name} for name in matched_execution.NAMES}
        self.engine = self.enterContext(patch.object(mix_execution, "Engine"))

    def test_same_accounting_for_both_scopes_and_every_control(self):
        days = [f"{y}-12-30" for y in range(2010, 2026)]
        self.enterContext(patch.object(history_accounts, "sessions", return_value=days))

        def ledger(schedule, bp, mode):
            # Gross gains offset costs. Exclude the large warmup trade in all cases.
            rows = []
            for i, day in enumerate(days):
                trade = 5000 if not i else 200 if i == (2 if mode == "delay" else 1) else 0
                fee = D(trade) * bp / 10000
                rows.append(dict(date=day, wealth_usd="10000", wealth_before_costs_usd=str(10000+fee),
                                 cost_usd=str(fee), traded_usd=str(trade), turnover=str(D(trade)/(10000+fee)),
                                 net_return="0", sleeves={"BIL": dict(weight=".2" if i else "1")}))
            return rows

        self.engine.return_value.ledger.side_effect = ledger
        for panel in (self.panel, dict(self.panel, **dict.fromkeys(str(k) for k in range(9, 18)))):
            self.engine.reset_mock()
            with patch.object(mix_execution.chrono_audit, "periods", wraps=mix_execution.chrono_audit.periods) as audit:
                accounts = matched_execution.evaluate(panel, self.schedules)
            self.assertEqual(audit.call_count, 15)
            self.engine.assert_called_once_with(panel, universe=panel.keys())
            self.assertEqual(self.engine.return_value.ledger.call_args_list,
                             [call(order, cost, mode) for order in self.schedules.values()
                              for cost, mode in ((5, "monthly"), (15, "monthly"), (5, "delay"))])
            self.assertEqual(accounts.keys(), self.schedules.keys())
            for cases in accounts.values():
                self.assertEqual(set(cases), {"monthly", "cost15", "delay"})
                self.assertEqual(len({row["ledger_sha256"] for row in cases.values()}), 3)
                for case, row in cases.items():
                    self.assertEqual(D(row["mean_bil"]), D(".2"))
                    self.assertEqual(D(row["cost_usd"]), D(".3" if case == "cost15" else ".1"))
                    self.assertEqual(len(row["periods"]), 6)

    def test_invalid_scope_and_controls(self):
        for panel in (dict(self.panel, EXTRA=[]), dict.fromkeys(range(10))):
            with self.assertRaisesRegex(ValueError, "BIL"):
                matched_execution.evaluate(panel, self.schedules)
        with self.assertRaisesRegex(ValueError, "five"):
            matched_execution.evaluate(self.panel, dict(self.schedules, extra={}))
        with self.assertRaisesRegex(ValueError, "nine"):
            mix_execution.evaluate(dict.fromkeys(["BIL", *range(18)]), self.schedules)
        self.engine.assert_not_called()
