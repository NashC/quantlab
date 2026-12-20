from decimal import Decimal as D
import unittest

from quantlab import band_execution, fee_execution, history_accounts
from quantlab.resilience_execution import Engine


class FeeExecutionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        days = history_accounts.sessions()
        flat = [dict(date=d, close="100", total_index="1", total_return="0" if i else None,
                     cash="0" if i else None, split="1" if i else None) for i,d in enumerate(days)]
        cls.panel = dict.fromkeys((*fee_execution.FUNDS, "BIL"), flat)
        fills = [d for i,d in enumerate(days) if not i or days[i-1][:7] != d[:7]]
        bonds = dict(dict.fromkeys(cls.panel, D(0)), AGG=D(".8"), BIL=D(".2"))
        bills = dict(dict.fromkeys(cls.panel, D(0)), BIL=D(1))
        cls.orders = {d: bonds if i % 2 else bills for i,d in enumerate(fills)}
        cls.selected = {fills[i] for i in (0, 43, 48, 205)}

    def test_legacy_summaries_and_ledger_digests(self):
        for fee in (5, 15, 30):
            args = self.panel, self.orders, self.selected, fee
            expected, rows = band_execution.evaluate(*args)
            del rows
            actual, rows = fee_execution.evaluate(*args)
            self.assertEqual(actual, expected)
            del rows

    def test_lower_costs(self):
        for fee in (0, 1):
            account, rows = fee_execution.evaluate(self.panel, self.orders, self.selected, fee)
            self.assertTrue(all(D(r["slippage_usd"]) == 0 for r in rows))
            self.assertTrue(all(D(r["fees_usd"]) == D(r["cost_usd"]) for r in rows))
            self.assertAlmostEqual(D(rows[0]["wealth_usd"]), D(10000) / (1+D(fee)/10000))
            self.assertEqual(D(account["cost_usd"]) > 0, bool(fee))
            if not fee:
                self.assertEqual(D(rows[-1]["wealth_usd"]), 10000)

    def test_scope_and_opt_in(self):
        engine = Engine(self.panel, universe=self.panel.keys())
        for fee in (0, 1):
            with self.assertRaisesRegex(ValueError, "execution cost"):
                engine.ledger(self.orders, fee, "monthly")
        for fee in (-1, True, 1.0, 2, 31):
            with self.assertRaisesRegex(ValueError, "execution cost"):
                fee_execution.evaluate(self.panel, self.orders, self.selected, fee)
        wrong = self.panel.copy()
        wrong["OTHER"] = wrong.pop("AGG")
        with self.assertRaisesRegex(ValueError, "basket"):
            fee_execution.evaluate(wrong, self.orders, self.selected, 1)
