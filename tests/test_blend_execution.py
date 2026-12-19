"""P34.2 verify the execution matrix and identity of the P32 controls."""

import unittest
from unittest.mock import patch

from quantlab import blend_execution as execution


class BlendExecutionTests(unittest.TestCase):
    def setUp(self):
        self.schedules = {k: {"name": k} for k in execution.ACCOUNTS}
        self.prior = {k: dict(summary=dict(ledger_sha256=k, cost=5, mode="monthly"))
                      for k in execution.CONTROLS}
        self.engine = self.enterContext(patch.object(execution, "Engine")).return_value
        self.engine.ledger.side_effect = lambda orders, cost, mode: (orders["name"], cost, mode)
        self.enterContext(patch.object(execution.history_accounts, "sessions", return_value=["day"]))
        self.enterContext(patch.object(execution.resilience_study, "_summary", self.summary))

    def summary(self, rows, days, cost):
        name, charged, mode = rows
        self.assertEqual(days, ["day"])
        self.assertEqual(charged, cost)
        return dict(ledger_sha256=name, cost=cost, mode=mode)

    def test_all_schedules_run_once_per_case(self):
        result = execution.evaluate({}, self.schedules, self.prior)
        self.assertEqual(self.engine.ledger.call_count, 24)
        self.assertEqual(result.keys(), self.schedules.keys())
        for name, cases in result.items():
            self.assertEqual(cases, {
                "monthly": dict(ledger_sha256=name, cost=5, mode="monthly"),
                "cost15": dict(ledger_sha256=name, cost=15, mode="monthly"),
                "delay": dict(ledger_sha256=name, cost=5, mode="delay"),
            })

    def test_each_original_control_is_required_before_new_results(self):
        for name in execution.CONTROLS:
            with self.subTest(name=name):
                self.engine.ledger.reset_mock()
                stale = {**self.prior, name: dict(summary=dict(self.prior[name]["summary"], ledger_sha256="wrong"))}
                with self.assertRaisesRegex(ValueError, "Different P32 control for " + name):
                    execution.evaluate({}, self.schedules, stale)
                self.assertLessEqual(self.engine.ledger.call_count, 4)

    def test_incomplete_or_extra_accounts_rejected_before_execution(self):
        for bad in ({}, dict(self.schedules, extra={})):
            with self.assertRaisesRegex(ValueError, "schedules"):
                execution.evaluate({}, bad, self.prior)
        with self.assertRaisesRegex(ValueError, "Missing P32"):
            execution.evaluate({}, self.schedules, {})
        self.engine.ledger.assert_not_called()
