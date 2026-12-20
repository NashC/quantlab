import unittest
from decimal import localcontext

from quantlab.general_gaps import FULL
from quantlab.missed_losses import summarize


def metric(rate=".05", draw=".20"):
    return dict(cagr=rate, max_drawdown=draw)


class MissedLossTests(unittest.TestCase):
    def setUp(self):
        self.a, self.b = "2011-01-03", "2011-02-01"
        self.paths = {self.b: metric(".06", ".23"), self.a: metric(".04", ".19")}
        self.fixed = {self.a: metric(), self.b: metric(".05", ".21")}
        self.case = dict(paths=self.paths, control=dict(
            baseline=dict(periods={FULL: metric()}), omissions=self.fixed))

    def test_compounds_from_previous_close_and_separates_extremes(self):
        with localcontext(prec=2):
            stats = summarize(self.case)
        self.assertEqual(stats["elapsed_days"], 5479)
        self.assertEqual((stats["total"], stats["behind"], stats["deeper"]), (2, 1, 1))
        self.assertEqual(stats["worst_wealth_date"], self.a)
        self.assertEqual(stats["worst_drawdown_date"], self.b)
        expected = 100 * (1 - 1.04 ** (5479/365.25) / 1.05 ** (5479/365.25))
        self.assertAlmostEqual(float(stats["worst_wealth_pct"]), expected, places=11)
        self.assertEqual(float(stats["worst_drawdown_pp"]), 3)
        self.assertEqual(float(stats["details"][self.a]["fixed_wealth_pct"]), 0)
        self.assertEqual(float(stats["details"][self.b]["fixed_drawdown_pp"]), 1)

    def test_all_better_and_tied(self):
        self.paths[self.a] = self.paths[self.b] = metric(".06", ".19")
        stats = summarize(self.case)
        self.assertEqual((stats["behind"], stats["deeper"]), (0, 0))
        self.assertEqual(stats["worst_wealth_date"], self.a)
        self.assertEqual(stats["worst_drawdown_date"], self.a)
        self.assertLess(float(stats["worst_wealth_pct"]), 0)
        self.assertEqual(float(stats["worst_drawdown_pp"]), -1)

    def test_tolerance_applies_after_compounding(self):
        self.paths[self.a] = metric(".049999999999", ".2000000001")
        self.paths[self.b] = metric(".04999999999", ".20000000011")
        stats = summarize(self.case)
        self.assertEqual((stats["behind"], stats["deeper"]), (1, 1))

    def test_reject_invalid_inputs(self):
        for row in (self.paths[self.a], self.fixed[self.b], self.case["control"]["baseline"]["periods"][FULL]):
            for key, value in (("cagr", "-1"), ("max_drawdown", "NaN")):
                prior = row[key]
                row[key] = value
                with self.assertRaises(ValueError):
                    summarize(self.case)
                row[key] = prior
        self.fixed.pop(self.a)
        with self.assertRaises(ValueError):
            summarize(self.case)
        self.paths.pop(self.a)
        self.case["selected"] = [self.a, self.b]
        with self.assertRaises(ValueError):
            summarize(self.case)
        del self.case["selected"]
        self.paths["2011-02-02"] = self.fixed["2011-02-02"] = metric()
        with self.assertRaises(ValueError):
            summarize(self.case)
