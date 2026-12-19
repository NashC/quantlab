from decimal import Decimal as D, localcontext
import unittest

from quantlab import dynamic_walk, mix_targets
from quantlab.portfolio import ordered_weights


class MixTargetsTests(unittest.TestCase):
    def setUp(self):
        self.days = [slot["fill_date"] for slot in dynamic_walk.schedule(dynamic_walk.sessions())]
        self.groups = {}
        for group, symbols in mix_targets.BASKETS.items():
            schedules = self.groups[group] = {}
            for i, name in enumerate((*mix_targets.COMPONENTS, "adaptive", "combined")):
                row = dict.fromkeys(symbols, D(0))
                row[symbols[i]] = D(".8") if i != 2 else D(".4")
                row["BIL"] = 1-row[symbols[i]]
                schedules[name] = dict.fromkeys(self.days, row)

    def test_exact_reserve_and_membership(self):
        with localcontext(prec=4):
            orders = mix_targets.build(self.groups)
        self.assertEqual(len(orders), 9)
        for name, schedule in orders.items():
            self.assertEqual(list(schedule), self.days)
            for day, row in schedule.items():
                self.assertEqual(len(row), 19)
                ordered_weights(row)
                self.assertGreaterEqual(row["BIL"], D(".2"))
                selected = [n for n in mix_targets.COMPONENTS
                            if name in ("mix", n) or name.startswith("omit_") and name != "omit_"+n]
                for group, symbols in mix_targets.BASKETS.items():
                    for symbol in symbols:
                        expected = sum(self.groups[group][n][day][symbol] for n in selected)/(2*len(selected))
                        self.assertLess(abs(row[symbol]-expected), D("1e-24"))
        self.assertEqual(orders["mix"][self.days[0]]["BIL"], D(".30"))

    def test_later_change_is_isolated(self):
        before = mix_targets.build(self.groups)
        last = self.days[-1]
        g = self.groups["countries"]
        g["equal"][last] = g["absolute"][last]
        after = mix_targets.build(self.groups)
        self.assertEqual(before["omit_equal"], after["omit_equal"])
        self.assertNotEqual(before["mix"].pop(last), after["mix"].pop(last))
        self.assertEqual(before["mix"], after["mix"])

    def test_invalid_inputs(self):
        day = self.days[0]
        schedule = self.groups["real_assets"]["equal"]
        row = schedule.pop(day)
        with self.assertRaises(ValueError):
            mix_targets.build(self.groups)
        schedule[day] = dict(row, GLD=D(".9"), BIL=D(".1"))
        with self.assertRaises(ValueError):
            mix_targets.build(self.groups)
        schedule[day] = dict(row, EWA=D(0))
        with self.assertRaises(ValueError):
            mix_targets.build(self.groups)
