from decimal import localcontext
import unittest

from quantlab.general_gaps import FULL
from quantlab.missed_metrics import summarize


def metric(rate):
    return dict(cagr=rate, max_drawdown=".15")


class MissedMetricsTests(unittest.TestCase):
    def setUp(self):
        entry, self.a, self.b, self.c = "2008-01-02", "2011-01-03", "2011-03-01", "2011-04-01"
        self.selected = {entry, self.a, self.b, self.c}
        self.scenarios = {d:self.selected-{d} for d in (self.a,self.b,self.c)}
        self.scenarios[self.a].add("2011-02-01")
        self.scenarios[self.b].remove(self.c)
        self.paths = {self.a:metric(".045"),self.b:metric(".01"),self.c:metric(".0300000001")}
        self.case = dict(monthly=dict(periods={FULL:metric(".03")}), omissions={
            self.a:metric(".02"),self.b:metric(".04"),self.c:metric(".03")})

    def report(self):
        return summarize(self.selected,self.scenarios,self.paths,self.case)

    def test_fixed_and_revised_and_tolerance(self):
        with localcontext(prec=2):
            self.assertEqual(self.report(), dict(total=3,changed=2,rejoined=1,ahead=1,fixed_ahead=1,
                                                 improved=1,worsened=1,low=self.b,high=self.a))

    def test_changed_history_or_post_rejoin(self):
        for d in (self.a,self.c):
            self.scenarios[self.a].symmetric_difference_update({d})
            with self.assertRaises(ValueError):
                self.report()
            self.scenarios[self.a].symmetric_difference_update({d})
        self.scenarios[self.b].remove(self.a)
        with self.assertRaises(ValueError):
            self.report()

    def test_mismatched_loss_and_missing_results(self):
        self.paths[self.c]["max_drawdown"] = ".151"
        with self.assertRaisesRegex(ValueError, "Unchanged"):
            self.report()
        self.paths.pop(self.c)
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            self.report()
