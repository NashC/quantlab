"""P31.1 full-calendar sensitivity with a first-interval gain and a fill-day shock."""

from decimal import Decimal as D, ROUND_DOWN, localcontext
import unittest
from unittest.mock import patch

from quantlab import dynamic_walk, resilience_grid
from test_dynamic_walk import panel


class GridTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.days = dynamic_walk.sessions()
        cls.data = panel(cls.days)
        for i, row in enumerate(cls.data["SPY"]):
            if i:
                # A distribution in the oldest eligible interval doubles the economic index.
                row.update(total_index="2", total_return="1" if i == 1 else "0", cash="100" if i == 1 else "0")
            if row["date"] >= "2008-01-02":
                row.update(total_index="4", close="200", total_return="1" if row["date"] == "2008-01-02" else "0")
        with localcontext(prec=4, rounding=ROUND_DOWN):
            cls.result = resilience_grid.orders(cls.data, cls.days)

    def test_matched_calendar_and_weights(self):
        self.assertEqual(len(self.result), 9)
        fills = [slot["fill_date"] for slot in dynamic_walk.schedule(self.days)]
        for orders in self.result.values():
            self.assertEqual(list(orders), fills)
            for target in orders.values():
                self.assertEqual(list(target), sorted(self.data))
                self.assertTrue(all(type(v) is D and v >= 0 for v in target.values()))
                self.assertEqual(sum(target.values()), 1)
                self.assertGreaterEqual(target["BIL"], D(".2"))

    def test_prior_close_and_oldest_interval(self):
        for family, weight in (("trend", ".8"), ("relative", ".2")):
            for n in (105, 126, 147):
                orders = self.result[f"{family}_{n}"]
                self.assertEqual(orders["2008-01-02"]["SPY"], D(weight) if n == 147 else D(0))
                self.assertEqual(orders["2008-02-01"]["SPY"], D(weight))
        for n in (42, 63, 84):
            orders = self.result[f"volatility_{n}"]
            self.assertEqual(str(orders["2008-01-02"]["SPY"]), "0.800000000000")
            self.assertLess(orders["2008-02-01"]["SPY"], D(".8"))

    def test_bad_calendar_and_terms(self):
        with self.assertRaises(ValueError):
            resilience_grid.orders(self.data, self.days[1:])
        with patch.dict(self.data["SPY"][1], cash="0"), self.assertRaises(ValueError):
            resilience_grid.orders(self.data, self.days)
        with patch.dict(self.data, extra=[]), self.assertRaises(ValueError):
            resilience_grid.orders(self.data, self.days)
