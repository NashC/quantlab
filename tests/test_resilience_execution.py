"""P31.2 synthetic date, turnover and execution checks."""

from decimal import Decimal as D, localcontext
import unittest
from unittest.mock import patch

from quantlab import history_accounts, resilience_execution as execution
from quantlab.codec import digest, json_bytes
from quantlab.explore_multi import UNIVERSE
from quantlab.portfolio import Rebalance, _account_marks, ordered_weights


class ExecutionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.days = history_accounts.sessions()
        flat = [dict(date=d, close="100", total_index="1", total_return="0" if i else None,
                     cash="0" if i else None, split="1" if i else None) for i, d in enumerate(cls.days)]
        cls.panel = {s: [r.copy() for r in flat] for s in UNIVERSE}
        # On the second February session a split plus distribution doubles the economic value.
        for row in cls.panel["SPY"]:
            if row["date"] >= "2008-02-04":
                row.update(total_index="2")
            if row["date"] == "2008-02-04":
                row.update(close="50", split="2", cash="50", total_return="1")
            elif row["date"] > "2008-02-04":
                row.update(close="50")
        cls.engine = execution.Engine(cls.panel)
        cls.fills = [d for i, d in enumerate(cls.days) if not i or d[:7] != cls.days[i-1][:7]]
        stocks = dict(dict.fromkeys(UNIVERSE, D(0)), SPY=D(".8"), BIL=D(".2"))
        bills = dict(dict.fromkeys(UNIVERSE, D(0)), BIL=D(1))
        cls.orders = {d: stocks if not i else bills for i, d in enumerate(cls.fills)}

    def test_common_entry_then_delayed_liquidation_and_quarterly_hold(self):
        for mode, sale, gain in (("monthly", "2008-02-01", 1), ("delay", "2008-02-04", D("1.8")),
                                 ("quarterly", "2008-04-01", D("1.8"))):
            with self.subTest(mode=mode), localcontext(prec=50):
                rows = self.engine.ledger(self.orders, 30, mode)
                resets = [r for r in rows if r["action"] != "hold"]
                self.assertEqual(len(resets), 72 if mode == "quarterly" else 216)
                entry = D(10000) / D("1.003")
                self.assertEqual(resets[0]["date"], "2008-01-02")
                self.assertAlmostEqual(D(resets[0]["wealth_usd"]), entry)
                self.assertEqual(resets[1]["date"], sale)
                self.assertAlmostEqual(D(resets[1]["wealth_before_costs_usd"]), entry * gain)
                # Entire SPY sleeve sold, with net proceeds used to buy bills.
                traded = 2 * entry * (gain - D(".2")) / D("1.003")
                self.assertAlmostEqual(D(resets[1]["slippage_usd"]), traded * D(".0025"))
                self.assertAlmostEqual(D(rows[-1]["wealth_usd"]), entry * gain - traded * D(".003"))

    def test_monthly_reproduces_p30_ledger_at_both_costs(self):
        dates, inputs = execution.research_engine._inputs(self.panel, tuple(sorted(UNIVERSE)))
        targets = {d: ordered_weights(self.orders[d.isoformat()])[1] for d in dates if d.isoformat() in self.orders}
        for cost in (5, 15):
            with localcontext(prec=50):
                marks, _ = _account_marks(inputs, tuple(sorted(UNIVERSE)), targets[dates[0]], Rebalance.MONTHLY,
                                          D(10000), D(cost), fill_targets=targets)
                expected = digest(json_bytes([execution.research_engine._entry(m, D(".0005"), D(cost - 5)/10000)
                                              for m in marks]))
                del marks
            with localcontext(prec=5):
                self.assertEqual(digest(json_bytes(self.engine.ledger(self.orders, cost, "monthly"))), expected)

    def test_validate_even_skipped_orders_and_reconcile_fees(self):
        for cost, mode in ((5., "monthly"), (10, "monthly"), (5, "annual")):
            with self.assertRaises(ValueError):
                self.engine.ledger(self.orders, cost, mode)
        for bad in ({}, dict(self.orders, extra={}), dict(self.orders, **{self.fills[1]: {"BIL": D(1)}})):
            with self.assertRaises(ValueError):
                self.engine.ledger(bad, 5, "quarterly")
        original = execution.research_engine._entry

        def corrupt(*args):
            row = original(*args)
            if row["date"] == "2008-02-04":
                row["fees_usd"] = "0"
            return row

        with patch.object(execution.research_engine, "_entry", corrupt), self.assertRaisesRegex(ValueError, "reconciliation"):
            self.engine.ledger(self.orders, 5, "delay")
