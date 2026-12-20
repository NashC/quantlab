from decimal import Decimal as D
import unittest

from quantlab import bond_omit, fee_trades, history_accounts
from quantlab.resilience_execution import Engine


class FeeTradesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        days = history_accounts.sessions()
        flat = [dict(date=d, close="100", total_index="1", total_return="0" if i else None,
                     cash="0" if i else None, split="1" if i else None) for i,d in enumerate(days)]
        panel = dict.fromkeys((*bond_omit.FUNDS, "BIL"), flat)
        fills = [d for i,d in enumerate(days) if not i or days[i-1][:7] != d[:7]]
        bills = dict(dict.fromkeys(panel, D(0)), BIL=D(1))
        bonds = dict(dict.fromkeys(panel, D(0)), AGG=D(1))
        orders = {d:bills if d < "2011" else bonds for d in fills}
        cls.rows = Engine(panel, universe=panel.keys()).ledger(orders, 5, "monthly")

    def test_volume_excludes_entry_and_counts_both_sides(self):
        summary = fee_trades.evaluate(self.rows, 5)
        sold = D(10000) / D("1.0005")
        bought = sold * D(".9995") / D("1.0005")
        self.assertEqual(summary["tickets"], 2)
        self.assertAlmostEqual(D(summary["by_symbol"]["BIL"]), sold)
        self.assertAlmostEqual(D(summary["by_symbol"]["AGG"]), bought)
        self.assertAlmostEqual(D(summary["max_ticket"]), sold)
        self.assertAlmostEqual(D(summary["traded"]), sold + bought)

    def test_reject_changed_ledger(self):
        for change in (dict(cost_usd="1"),dict(fees_usd="2"),dict(traded_usd="1"),
                       dict(sleeves={}), dict(date="2020-01-01")):
            with self.assertRaises(ValueError):
                fee_trades.evaluate([dict(self.rows[0], **change), *self.rows[1:]], 5)
        for fee in (0, 1, 15, 30, True):
            with self.assertRaises(ValueError):
                fee_trades.evaluate(self.rows, fee)
