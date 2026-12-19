import unittest
from decimal import Decimal as D

from quantlab import dynamic_walk, general_orders


class GeneralOrdersTests(unittest.TestCase):
    def setUp(self):
        self.days = dynamic_walk.sessions()
        self.panel = {k:[dict(date=d,total_index="100") for d in self.days] for k in [*"ABCDEFGHI","BIL"]}
        self.fills = [slot["fill_date"] for slot in dynamic_walk.schedule(self.days)]

    def test_tie_rounding_and_fill_close_cannot_change_signal(self):
        first, second = self.fills[:2]
        i = self.days.index(first)
        self.panel["I"][i-1]["total_index"] = "100.00000000004"
        for row in self.panel["I"][i:]:
            row["total_index"] = "200"
        orders = general_orders.build(self.panel)
        for key, schedule in orders.items():
            self.assertEqual(list(schedule), self.fills)
            for row in schedule.values():
                self.assertEqual(sum(row.values()), 1)
                self.assertEqual(row["BIL"], D(".2"))
            if key != "equal":
                self.assertEqual({k for k,v in schedule[first].items() if v}, {"A","B","C","D","BIL"})
                self.assertEqual(schedule[second]["I"], D(".2"))
        self.assertEqual(orders["equal"][first]["A"] - orders["equal"][first]["I"], D("1e-24"))

    def test_blend_votes_and_window_start(self):
        first = self.fills[0]
        i = self.days.index(first)
        self.panel["I"][i-1-126]["total_index"] = "50"
        orders = general_orders.build(self.panel)
        self.assertEqual([orders[f"relative_{n}"][first]["I"] for n in (105,126,147)], [0,D(".2"),0])
        row = orders["blend"][first]
        self.assertEqual(row["I"], D("0.066666666666666666666667"))
        self.assertEqual(row["D"] + row["I"], D(".2"))

    def test_reject_missing_reserve_and_bad_calendar(self):
        with self.assertRaises(ValueError):
            general_orders.build({k:v for k,v in self.panel.items() if k != "BIL"})
        self.panel["I"].pop()
        with self.assertRaises(ValueError):
            general_orders.build(self.panel)
