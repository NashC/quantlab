"""Cash matching controls checked by direct share and fee arithmetic."""
from unittest import TestCase

import numpy as np

from quantlab.etf_cash_match import match


class CashMatchTests(TestCase):
    def setUp(self):
        self.days = ["2024-01-02", "2024-04-01", "2024-07-01", "2025-01-02"]
        self.returns = np.array([[.2, -.1], [-.5, .2], [.9, .8]])
        self.a, self.b = np.eye(2)

    def test_entry_switch_sale_and_idle_cash(self):
        schedule = [(0, self.a, .5), (1, self.b, .25), (2, self.b, 0.)]
        result = match(self.days, self.returns, schedule, 5)
        rate = .0005
        opening = 10000/(1+.5*rate)
        # A earns 20% before selling. Buy B with 25% of net post-trade value.
        switched = (1.1*opening - .6*opening*rate)/(1+.25*rate)
        final = 1.05*switched - .3*switched*rate
        trades = [.5*opening, .6*opening+.25*switched, .3*switched]
        self.assertAlmostEqual(result["ending_wealth"], final)
        self.assertAlmostEqual(result["max_drawdown"], 1-opening/10000)
        self.assertAlmostEqual(result["cost"], sum(trades)*rate)
        self.assertAlmostEqual(result["turnover"], trades[0]/10000+
                               trades[1]/(1.1*opening)+trades[2]/(1.05*switched))
        self.assertAlmostEqual(result["cagr"], (final/10000)**(365.25/366)-1)

    def test_drift_and_final_close(self):
        result = match(self.days, self.returns, [(0, self.a, .5), (3, self.b, 0.)], 0)
        self.assertAlmostEqual(result["ending_wealth"], 5000+5000*1.2*.5*1.9)
        self.assertAlmostEqual(result["max_drawdown"], 1-8000/11000)
        self.assertAlmostEqual(result["turnover"], .5+5700/10700)

    def test_cash_only(self):
        result = match(self.days, self.returns, [(0, self.a, 0.)], 5)
        self.assertEqual(result, dict(ending_wealth=10000., cagr=0., max_drawdown=0.,
                                      cost=0., turnover=0.))

    def test_reject_invalid_targets_and_schedule(self):
        for schedule in ([], [(1,self.a,.5)], [(0,self.a,1.)]*2, [(0,self.a,1.1)],
                         [(0,self.a,-.01)], [(0,self.a*.9,1.)], [(0,self.a,1.),(4,self.a,0.)]):
            with self.assertRaises(ValueError):
                match(self.days, self.returns, schedule, 5)

    def test_reject_malformed_interior_date(self):
        self.days[1] = "2024-02-31"
        with self.assertRaises(ValueError):
            match(self.days, self.returns, [(0,self.a,1.)], 5)
