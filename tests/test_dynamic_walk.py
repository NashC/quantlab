"""Cross-rule checks on all 216 monthly dates and a synthetic fill-day shock."""

from copy import deepcopy
from decimal import Decimal as D
import unittest
from unittest.mock import patch

from quantlab import dynamic_walk as walk


def panel(days):
    flat = [dict(date=day, close="100", total_index="1", total_return="0" if i else None,
                 split="1" if i else None, cash="0" if i else None) for i, day in enumerate(days)]
    return {s: [row.copy() for row in flat] for s in walk.UNIVERSE}


class WalkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.days = walk.sessions()
        cls.fills = walk.schedule(cls.days)
        cls.panel = panel(cls.days)
        for row in cls.panel["SPY"]:
            if row["date"] >= "2008-01-02":
                row.update(close="200", total_index="2", total_return="1" if row["date"] == "2008-01-02" else "0")
        cls.orders = walk.decisions(cls.panel, cls.days, cls.fills)

    def test_next_close_first_month_cannot_see_shock(self):
        self.assertEqual(len(self.orders), 216)
        first, second = self.orders[:2]
        self.assertEqual(first["starts"]["126"], "2007-07-02")
        self.assertEqual((first["signal_date"], first["fill_date"]), ("2007-12-31", "2008-01-02"))
        self.assertEqual(second["signal_date"], "2008-01-31")
        for n in (63, 126):
            self.assertEqual(D(first["choices"][f"trend_{n}"]["weights"]["SPY"]), 0)
            self.assertEqual(D(second["choices"][f"trend_{n}"]["weights"]["SPY"]), D(".8"))
            self.assertNotIn("SPY", first["choices"][f"relative_{n}"]["selected"])
            self.assertIn("SPY", second["choices"][f"relative_{n}"]["selected"])
        self.assertEqual(D(first["choices"]["volatility_63"]["statistic"]), 0)
        self.assertGreater(D(second["choices"]["volatility_63"]["statistic"]), 0)

    def test_audit_rejects_internally_consistent_future_signals(self):
        # Copy all figures and weights from the month after the shock, preserving the dates.
        for name in ("trend_126", "volatility_63", "relative_126"):
            future = self.orders[1]["choices"][name]
            with self.subTest(name=name), patch.dict(self.orders[0]["choices"], {name: future}):
                with self.assertRaises(ValueError):
                    walk.audit_signals(self.panel, self.orders)

    def test_changed_decision_or_calendar_is_rejected(self):
        days = walk.history_accounts.sessions()
        walk._orders(self.orders, days)
        order = self.orders[0]
        for change in ({"fill_date": "2008-01-03"}, {"signal_date": "2008-01-02"}, {"choices": {}}):
            with patch.dict(order, change), self.assertRaises(ValueError):
                walk._orders(self.orders, days)
        choice = deepcopy(order["choices"])
        choice["trend_63"]["weights"].update(SPY="0.8", BIL="0.2")
        with patch.dict(order, choices=choice), self.assertRaisesRegex(ValueError, "SPY"):
            walk._orders(self.orders, days)
        with self.assertRaises(ValueError):
            walk.decisions(self.panel, self.days, self.fills[1:])
        with self.assertRaises(ValueError):
            walk.schedule(self.days[:-1])
