from decimal import Decimal as D, localcontext
import unittest

from quantlab import fixed_grid, history_accounts, lag_execution


class FixedGridTests(unittest.TestCase):
    def setUp(self):
        self.days = history_accounts.sessions()
        self.rows = [{"date": day} for day in self.days]

    def test_monthly_targets_for_both_baskets(self):
        fills = [day for i, day in enumerate(self.days) if not i or day[:7] != self.days[i-1][:7]]
        self.assertEqual(len(fills), 216)
        for basket in (lag_execution.BONDS, lag_execution.GLOBAL):
            names = sorted(basket - {"BIL"})
            with localcontext() as ctx:
                ctx.prec = 3
                grid = fixed_grid.build(dict.fromkeys(basket, self.rows))
            self.assertEqual(list(grid), ["20", "30", "40", "50", "60"])
            for percent, schedule in grid.items():
                self.assertEqual(list(schedule), fills)
                units, extra = divmod((100 - int(percent)) * 10**22, len(names))
                expected = {k: D(units + (i < extra)).scaleb(-24) for i, k in enumerate(names)}
                expected["BIL"] = D(percent) / 100
                for target in schedule.values():
                    self.assertEqual(target, expected)
                    self.assertEqual(sum(target.values()), 1)
                schedule[fills[0]].clear()
                self.assertEqual(schedule[fills[1]], expected)

    def test_reject_substituted_fund_and_calendar_changes(self):
        panel = dict.fromkeys(lag_execution.BONDS, self.rows)
        panel["OTHER"] = panel.pop("AGG")
        with self.assertRaisesRegex(ValueError, "basket"):
            fixed_grid.build(panel)
        panel["AGG"] = panel.pop("OTHER")
        for rows in (self.rows[:-1], self.rows[1:3] + self.rows[2:], [None] + self.rows[1:]):
            panel["AGG"] = rows
            with self.assertRaisesRegex(ValueError, "calendar"):
                fixed_grid.build(panel)
