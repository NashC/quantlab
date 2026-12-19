from decimal import Decimal as D, localcontext
import unittest

from quantlab import blend_orders, dynamic_walk
from quantlab.explore_multi import UNIVERSE
from quantlab.portfolio import ordered_weights


class BlendOrdersTests(unittest.TestCase):
    def setUp(self):
        self.days = [s["fill_date"] for s in dynamic_walk.schedule(dynamic_walk.sessions())]
        self.grid = {}
        names = sorted(set(UNIVERSE) - {"BIL"})
        for i, n in enumerate((105, 126, 147)):
            picks = {"BIL", *names[2*i:2*i+4]}
            self.grid[f"relative_{n}"] = {
                day: {k: D(".2") if k in picks else D(0) for k in UNIVERSE} for day in self.days}

    def test_exact_sums_and_votes(self):
        with localcontext(prec=4):
            orders = blend_orders.build(self.grid)
        self.assertEqual(set(orders), {"blend", "omit_105", "omit_126", "omit_147"})
        for key, schedule in orders.items():
            self.assertEqual(len(schedule), 216)
            sources = [v for name, v in self.grid.items() if name.replace("relative", "omit") != key]
            for day, row in schedule.items():
                ordered_weights(row)
                self.assertEqual(row["BIL"], D(".2"))
                for k in UNIVERSE:
                    average = sum(s[day][k] for s in sources)/len(sources)
                    self.assertLess(abs(row[k]-average), D("1e-24"))

    def test_later_votes_cannot_change_earlier_orders(self):
        before = blend_orders.build(self.grid)
        day = self.days[-1]
        self.grid["relative_105"][day] = self.grid["relative_126"][day].copy()
        after = blend_orders.build(self.grid)
        self.assertEqual(before["omit_105"], after["omit_105"])
        self.assertNotEqual(before["blend"].pop(day), after["blend"].pop(day))
        self.assertEqual(before["blend"], after["blend"])

    def test_rejects_bad_votes_and_missing_fills(self):
        schedule = self.grid["relative_105"]
        for value in (D(".1"), D("NaN"), 0.2, D(0)):
            schedule[self.days[0]]["BIL"] = value
            with self.assertRaises(ValueError):
                blend_orders.build(self.grid)
        del schedule[self.days[0]]
        with self.assertRaises(ValueError):
            blend_orders.build(self.grid)
