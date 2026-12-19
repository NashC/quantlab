from datetime import date
import unittest

import numpy as np

from quantlab import friction_audit as audit
from quantlab.general_gaps import FULL


class FrictionAuditTests(unittest.TestCase):
    def test_calendar_boundaries(self):
        days = list(map(date.fromisoformat, ["2020-12-31", "2021-01-04", "2021-01-05",
                                            "2021-02-01", "2021-03-01", "2021-04-01"]))
        self.assertEqual(audit._resets(days, 3), (0, 1, 5))
        self.assertEqual(audit._resets(days, 1), (0, 1, 3, 4, 5))

    def test_first_trade_of_window_and_drawdown(self):
        levels = np.array([[1., 1.], [1., 1.], [1., 2.], [1., 1.]])
        targets = {0: np.array([1., 0.]), 1: np.array([0., 1.])}
        before = 10000 / 1.003
        factor = .997 / 1.003
        metrics = dict(total_return=factor-1, turnover=1+factor, cagr=factor-1, max_drawdown=.5)
        account = dict(periods={FULL: metrics}, mean_bil=0., cost_usd=before*(1-factor))

        def run():
            audit._account(levels, targets, 30, {FULL: (1, 4, 365.25)}, account)

        run()
        for row, key in [(account, "mean_bil"), (account, "cost_usd"), *((metrics, k) for k in metrics)]:
            row[key] += .01
            with self.assertRaisesRegex(ValueError, "mismatch"):
                run()
            row[key] -= .01
