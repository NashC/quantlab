"""Independent portfolio solutions for bounded ETF allocations."""
from unittest import TestCase

import numpy as np

from quantlab.etf_optimize import optimize


class OptimizeTests(TestCase):
    def setUp(self):
        # Orthogonal, zero mean, with standard deviations in ratio 1:2:3.
        self.history = np.zeros((252, 3))
        self.history[:3] = np.diag([.01, .02, .03])
        self.history[3:6] = -self.history[:3]

    def test_uncapped_diagonal(self):
        for method, ratios in (("min_variance", [36,9,4]), ("risk_parity", [6,3,2])):
            np.testing.assert_allclose(optimize(self.history, method, 100), np.array(ratios)/sum(ratios))

    def test_binding_cap_against_one_dimensional_objective(self):
        # First ETF binds. Optimize over the second weight independently by grid search.
        t = np.linspace(.2,.4,20001)
        v = .4**2 + 4*t**2 + 9*(.6-t)**2
        for method, objective in (("min_variance", v),
                                  ("risk_parity", 1.5*np.log(v)-np.log(.4*t*(.6-t)))):
            best = t[objective.argmin()]
            w = optimize(self.history, method, 40)
            np.testing.assert_allclose(w, [.4,best,.6-best], atol=6e-6)

    def test_identical_and_correlated_funds(self):
        r = self.history[:, [0,0,0]]
        for method in ("min_variance", "risk_parity"):
            np.testing.assert_allclose(optimize(r, method, 50), np.full(3,1/3))
        # A perfectly correlated, higher-volatility second fund gets zero.
        r = self.history[:, [0,0]] * [1., 2.]
        np.testing.assert_allclose(optimize(r, "min_variance", 100), [1.,0.], atol=1e-12)
        np.testing.assert_allclose(optimize(r, "min_variance", 60), [.6,.4])
        np.testing.assert_allclose(optimize(r, "risk_parity", 50), [.5,.5])

    def test_independent_risk_contributions(self):
        r = np.random.default_rng(9).normal(0,.01,(252,30)) * np.linspace(.2,1,30)
        r += r[:, :1]
        cov = np.cov(r.T)
        cov = .8*cov + .2*np.diag(cov.diagonal())
        w = optimize(r, "risk_parity", 100)
        rc = w * (cov @ w)
        np.testing.assert_allclose(rc / rc.sum(), np.full(30, 1/30), atol=1e-10)
        for method in ("min_variance", "risk_parity"):
            weights = optimize(r, method, 4)
            self.assertAlmostEqual(weights.sum(), 1)
            self.assertGreaterEqual(weights.min(), 0.)
            self.assertLessEqual(weights.max(), .04+1e-12)
            np.testing.assert_allclose(weights, optimize(r[:, ::-1], method, 4)[::-1], atol=1e-10)

    def test_invalid_histories_methods_and_caps(self):
        for bad in (self.history[:-1], self.history[:, :0], np.tile(self.history,(1,11)),
                    self.history*0+.01, self.history+np.nan):
            with self.assertRaises(ValueError):
                optimize(bad,"risk_parity",100)
        for cap in (0, 33, 100., 101, True):
            with self.assertRaises(ValueError):
                optimize(self.history,"min_variance",cap)
        with self.assertRaises(ValueError):
            optimize(self.history,"equal",100)
