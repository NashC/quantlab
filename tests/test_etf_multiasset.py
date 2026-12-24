"""Checks of configurable multi-asset portfolios."""
from unittest import TestCase

import numpy as np

from quantlab.etf_multiasset import allocate


class PortfolioTests(TestCase):
    def setUp(self):
        self.names = ["TLT", "SPY", "GLD"]
        self.history = np.zeros((252, 3))
        self.weights = {"SPY": 60, "TLT": 40}

    def test_fixed_follows_symbols_without_reordering(self):
        result = allocate(self.names, self.history, self.weights, "fixed")
        np.testing.assert_array_equal(result, [.4, .6, 0.])

    def test_trend_keeps_failed_share_in_cash_and_excludes_ties(self):
        self.history[-200] = [.1, -.5, 0.]
        self.history[-1] = [-.01, .01, .2]
        result = allocate(self.names, self.history, self.weights, "trend")
        np.testing.assert_array_equal(result, [0., .6, 0.])
        self.history[-1, 1] = 0.
        np.testing.assert_array_equal(allocate(self.names, self.history, self.weights, "trend"),
                                      [0., 0., 0.])

    def test_inverse_volatility_uses_weights_and_exact_window(self):
        self.history[-64, 0] = .8
        self.history[-63, :2] = [-.01, -.02]
        self.history[-1, :2] = [.01, .02]
        original = self.history.copy()
        result = allocate(self.names, self.history, self.weights, "inverse_volatility")
        np.testing.assert_allclose(result, [4/7, 3/7, 0.])
        np.testing.assert_array_equal(self.history, original)

    def test_flat_weighted_etf_cannot_be_inverted(self):
        self.history[:, 1] = .01
        self.history[-1, 0] = .03
        with self.assertRaises(ValueError):
            allocate(self.names, self.history, self.weights, "inverse_volatility")

    def test_invalid_portfolios(self):
        for weights in ({"SPY": 99}, {"SPY": 101, "TLT": -1}, {"QQQ": 100},
                        {"TLT": True, "GLD": 99}, {"SPY": 100.}, {}):
            with self.assertRaises(ValueError):
                allocate(self.names, self.history, weights, "fixed")
        for names, history, method in ((["TLT", "SPY", "SPY"], self.history, "fixed"),
                                       (self.names, self.history[:, :2], "trend"),
                                       (self.names, self.history[:-1], "fixed"),
                                       (self.names, self.history-1, "fixed"),
                                       (self.names, self.history, "unknown")):
            with self.assertRaises(ValueError):
                allocate(names, history, self.weights, method)
