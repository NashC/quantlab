from decimal import Decimal as D, localcontext
import unittest

from quantlab import history_accounts, lag_execution, matched_bills, semideviation_orders


def fixture(universe):
    days = history_accounts.sessions()
    panel = {k: [dict(date=d, total_return="0.01" if i else None)
                 for i, d in enumerate(days)] for k in universe}
    months = [i for i, d in enumerate(days) if not i or days[i-1][:7] != d[:7]]
    return days, panel, months


class SemideviationOrdersTests(unittest.TestCase):
    def test_window_edges_prior_close_and_zero_downside(self):
        days, panel, months = fixture(lag_execution.BONDS)
        i = next(j for j in months if j >= 127)
        for k in panel.keys() - {"BIL"}:
            panel[k][i-126]["total_return"] = "-0.02"
        # AGG has four equally sized losses so its risk doubles.
        for j in (i-3, i-2, i-1):
            panel["AGG"][j]["total_return"] = "-0.02"
        panel["AGG"][i-127]["total_return"] = "-0.95"
        panel["AGG"][i]["total_return"] = "-0.95"
        orders = semideviation_orders.build(panel)
        self.assertEqual(list(orders), [days[m] for m in months])
        equal = matched_bills.allocate(panel.keys() - {"BIL"}, D("0.2"))
        for m in months:
            if m != i:
                self.assertEqual(orders[days[m]], equal)
        target = orders[days[i]]
        self.assertEqual(target["BIL"], D("0.2"))
        self.assertEqual(sum(target.values()), 1)
        for symbol in panel.keys() - {"BIL"}:
            expected = D("0.8") * (1 if symbol == "AGG" else 2) / 17
            self.assertLess(abs(target[symbol] - expected), D("1e-24"))

    def test_global_warmup_precision_and_ties(self):
        days, panel, months = fixture(lag_execution.GLOBAL)
        for symbol in panel.keys() - {"BIL"}:
            for row in panel[symbol][1:]:
                row["total_return"] = "-0.02" if symbol == "GLD" else "-0.01"
        with localcontext() as ctx:
            ctx.prec = 6
            orders = semideviation_orders.build(panel)
        equal = matched_bills.allocate(panel.keys() - {"BIL"}, D("0.2"))
        for i in months:
            target = orders[days[i]]
            self.assertEqual(sum(target.values()), 1)
            self.assertEqual(target["BIL"], D("0.2"))
            if i <= 126:
                self.assertEqual(target, equal)
            else:
                self.assertLess(abs(target["GLD"] - D("0.8") / 35), D("1e-24"))
                tied = [target[k] for k in sorted(panel.keys() - {"BIL", "GLD"})]
                self.assertEqual(tied, sorted(tied, reverse=True))

    def test_invalid_inputs(self):
        _, panel, _ = fixture(lag_execution.BONDS)
        for value in (None, "-1", "NaN"):
            panel["AGG"][1]["total_return"] = value
            with self.assertRaises(ValueError):
                semideviation_orders.build(panel)
        panel["AGG"][1]["total_return"] = "0.01"
        panel["BIL"].pop()
        with self.assertRaises(ValueError):
            semideviation_orders.build(panel)
