from decimal import Decimal as D
import unittest

from quantlab import dynamic_walk, general_orders, overlay_absolute


class AbsoluteTests(unittest.TestCase):
    def setUp(self):
        self.days = dynamic_walk.sessions()
        self.panel = {s: [dict(date=d, total_index="100") for d in self.days] for s in [*"ABCDEFGHI", "BIL"]}
        self.first = dynamic_walk.schedule(self.days)[0]["fill_date"]
        self.i = self.days.index(self.first)

    def test_strict_hurdle_and_endpoint(self):
        self.panel["BIL"][self.i-1]["total_index"] = "101"
        self.panel["A"][self.i-127]["total_index"] = "50"
        self.panel["B"][self.i-1]["total_index"] = "101"
        self.panel["C"][self.i-1]["total_index"] = "101.00000000001"
        orders = general_orders.build(self.panel)["relative_126"]
        result = overlay_absolute.build(self.panel, orders)
        row = result[self.first]
        self.assertEqual({s for s in row if row[s]}, {"A", "C", "BIL"})
        self.assertEqual(row["BIL"], D(".6"))
        self.assertEqual(orders[self.first]["BIL"], D(".2"))
        self.assertTrue(all(sum(v.values()) == 1 for v in result.values()))

    def test_future_prices_cannot_change_first_fill(self):
        for r in self.panel["A"][self.i:]:
            r["total_index"] = "300"
        orders = general_orders.build(self.panel)["relative_126"]
        result = overlay_absolute.build(self.panel, orders)
        self.assertEqual(result[self.first]["BIL"], 1)
        self.assertEqual(list(result.values())[1]["BIL"], D(".8"))

    def test_reject_wrong_selection_and_invalid_panel(self):
        orders = general_orders.build(self.panel)["relative_126"]
        orders[self.first].update(A=D(0), I=D(".2"))
        with self.assertRaisesRegex(ValueError, "selection"):
            overlay_absolute.build(self.panel, orders)
        self.panel["BIL"][0]["total_index"] = "0"
        with self.assertRaises(ValueError):
            overlay_absolute.build(self.panel, orders)
