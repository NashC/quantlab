"""Reference cash flows for execution with a tradable reserve."""
from unittest import TestCase

import numpy as np

from quantlab.etf_reserve import invest, simulate


class ReserveTests(TestCase):
    def setUp(self):
        self.days = ["2024-01-02", "2024-01-03", "2025-01-02"]
        self.r = np.array([[.10, .01], [-.05, .02]])

    def test_combine_with_existing_bil_without_mutating(self):
        w = np.array([.4, .2])
        np.testing.assert_allclose(invest(w, 1), [.4,.6])
        np.testing.assert_array_equal(w, [.4,.2])
        np.testing.assert_array_equal(invest(np.zeros(2), 1), [0.,1.])

    def test_reserve_vs_cash_drifts_between_fills(self):
        plan = {0:np.array([.4,.2])}
        for reserve, bil, idle in [(None, 2000, 4000), (1, 6000, 0)]:
            account = simulate(self.days, self.r, plan, 0, reserve)
            end = 4400*.95 + bil*1.01*1.02 + idle
            np.testing.assert_allclose(account["wealth"], [10000,4400+bil*1.01+idle,end])
            self.assertAlmostEqual(account["ending_wealth"], end)
            self.assertAlmostEqual(account["cagr"], (end/10000)**(365.25/366)-1)

    def test_bil_fees_and_complete_switch(self):
        fee = .001
        plan = {0:np.zeros(2), 1:np.array([1.,0.])}
        account = simulate(self.days, self.r, plan, 10, 1)
        first = 10000/(1+fee)
        sale = first*1.01
        purchase = sale*(1-fee)/(1+fee)
        np.testing.assert_allclose(account["wealth"], [first,purchase,purchase*.95])
        self.assertAlmostEqual(account["cost"], (first+sale+purchase)*fee)
        self.assertAlmostEqual(account["turnover"], first/10000+(sale+purchase)/sale)
        self.assertAlmostEqual(account["max_drawdown"], .05)

    def test_net_bil_orders_and_entry_drawdown(self):
        account = simulate(self.days, self.r*0, {0:np.zeros(2), 2:np.array([0.,.5])}, 5, 1)
        self.assertAlmostEqual(account["cost"], 10000*.0005/1.0005)
        self.assertAlmostEqual(account["max_drawdown"], 1-1/1.0005)

    def test_invalid_inputs(self):
        for w in ([-.1, .5], [.5,.6], [np.nan,0.], [[0.,1.]]):
            with self.assertRaises(ValueError):
                invest(np.array(w), 1)
        for idx in (-1, 2, True, .5):
            with self.assertRaises(ValueError):
                invest(np.zeros(2), idx)
        for plan in ({1:np.ones(2)}, {0:np.zeros(1)}, {0:np.zeros(2),3:np.zeros(2)}):
            with self.assertRaises(ValueError):
                simulate(self.days, self.r, plan, 0)
        with self.assertRaises(ValueError):
            simulate(self.days, self.r[:1], {0:np.zeros(2)}, 0)
