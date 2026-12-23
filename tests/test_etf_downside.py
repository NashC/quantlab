"""Check signal timing, uninvested cash, delayed fills and path measurement."""
from unittest import TestCase

import numpy as np

from quantlab import etf_downside as risk


class DownsideTests(TestCase):
    def test_estimate_ends_on_signal_and_uses_sample_variance(self):
        r = np.zeros((70, 2))
        r[0] = 1
        r[63, 0] = .4
        r[64:] = 2
        weights = np.array([.5, .5])
        # One 20% return in 63 observations has sample deviation .2/sqrt(63).
        self.assertAlmostEqual(risk.exposure(r, 64, weights), .375)
        r[63] = 0
        self.assertEqual(risk.exposure(r, 64, weights), 1.)
        with self.assertRaises(ValueError):
            risk.exposure(r, 62, weights)

    def test_partial_purchase_cash_and_final_sale(self):
        r = np.zeros((66, 1))
        r[62] = .15
        r[63] = .9
        r[64] = .1
        fee = .0005
        schedule = [(63,64,np.ones(1)), (65,66,np.zeros(1))]
        marks, cost, scales = risk.account(r, schedule, 66, fee, True)
        self.assertAlmostEqual(scales[0], .5)
        initial = 10000/(1+.5*fee)
        np.testing.assert_allclose(marks,[initial,1.05*initial,(1.05-.55*fee)*initial])
        self.assertAlmostEqual(cost,1.05*initial*fee)

    def test_entry_cost_counts_against_starting_capital(self):
        m = risk.metrics(["2024-01-02","2024-01-03","2024-01-04"],
                         np.array([9995.,8000.,10500.]))
        self.assertAlmostEqual(m["drawdown"], .2)
        self.assertEqual(m["trough"], "2024-01-03")
