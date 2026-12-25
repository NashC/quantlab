import unittest

import numpy as np
from quantlab.gold_weights import allocate


class RiskWeights(unittest.TestCase):
    def test_diagonal(self):
        x = np.zeros((2,63))
        x[0,:2] = [.1,-.1]
        x[1,2:4] = [.2,-.2]
        for method in ("inverse_volatility","risk_parity"):
            np.testing.assert_allclose(allocate(x,method),[2/3,1/3])

    def test_correlated(self):
        x=np.random.default_rng(21).normal(0,.01,(7,63))
        x[1]+=x[0]
        w=np.array(allocate(x,"risk_parity"))
        cov=np.cov(x)
        contributions=w*((.9*cov+.1*np.diag(cov.diagonal()))@w)
        np.testing.assert_allclose(contributions/contributions.sum(),np.ones(7)/7)
        self.assertAlmostEqual(w.sum(),1)
        self.assertTrue((w>0).all())

    def test_no_silent_fallback(self):
        for shape in ((3,62),(51,63),(2,63)):
            with self.assertRaises(ValueError):
                allocate(np.zeros(shape),"risk_parity")
