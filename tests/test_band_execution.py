"""Exercise selected trade dates and compare boundary cases to P40."""

from decimal import Decimal as D
import unittest
from unittest.mock import patch

from quantlab import band_execution, history_accounts, mix_execution, resilience_execution


class BandExecutionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        days = history_accounts.sessions()
        flat = [dict(date=d, close="100", total_index="1", total_return="0" if i else None,
                     cash="0" if i else None, split="1" if i else None) for i,d in enumerate(days)]
        cls.panel = dict.fromkeys("BIL A B C D E F G H I".split(), flat)
        cls.fills = [d for i,d in enumerate(days) if not i or days[i-1][:7] != d[:7]]
        stocks = dict(dict.fromkeys(cls.panel, D(0)), A=D(".8"), BIL=D(".2"))
        bills = dict(dict.fromkeys(cls.panel, D(0)), BIL=D(1))
        cls.orders = {d: stocks if i % 2 else bills for i,d in enumerate(cls.fills)}

    def test_match_p40(self):
        cases = {"monthly5": (5, "monthly"), "quarterly15": (15, "quarterly")}
        expected, _ = mix_execution._execute(self.panel, {"mix":self.orders}, ["mix"], cases=cases)
        for key, stride in (("monthly5",1), ("quarterly15",3)):
            selected = set(self.fills[::stride])
            actual, rows = band_execution.evaluate(self.panel, self.orders, selected, cases[key][0])
            self.assertEqual(actual, expected["mix"][key])
            self.assertEqual([r["date"] for r in rows if r["action"] != "hold"], sorted(selected))
            del rows

    def test_irregular(self):
        selected = {self.fills[i] for i in (0, 43, 48, 205)}
        account, rows = band_execution.evaluate(self.panel, self.orders, selected, 30)
        self.assertGreater(D(account["cost_usd"]), 0)
        self.assertEqual([r["date"] for r in rows if D(r["traded_usd"])], sorted(selected))

    def test_reject_invalid_selection_or_skipped_target(self):
        engine = resilience_execution.Engine(self.panel, universe=self.panel.keys())
        for selected in (set(), {self.fills[1]}, {self.fills[0], "2008-01-03"}):
            with self.assertRaisesRegex(ValueError, "selected"):
                engine.ledger(self.orders, 5, "monthly", selected=selected)
        with self.assertRaisesRegex(ValueError, "Decimal"):
            engine.ledger(dict(self.orders, **{self.fills[1]:{}}), 5, "monthly", selected={self.fills[0]})
        with patch.object(band_execution, "Engine") as mock:
            mock.return_value.ledger.return_value = []
            with self.assertRaisesRegex(ValueError, "execution dates"):
                band_execution.evaluate(self.panel, self.orders, {self.fills[0]}, 5)
